"""Unit tests for repo-ast-symbol-map-builder."""
import io
import json
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path

from repo_ast_symbol_map_builder import (
    RepoMapConfig,
    build_repo_symbol_map,
    build_repo_symbol_map_from_dir,
    compute_pagerank,
)
from repo_ast_symbol_map_builder.cli import main as cli_main


class TestRepoAstSymbolMapBuilder(unittest.TestCase):
    def test_pagerank_favors_referenced_hub_module(self) -> None:
        files = {
            "pkg/hub.py": "class HubModel:\n    def id(self) -> str:\n        return '1'\n",
            "pkg/a.py": "from pkg.hub import HubModel\n\ndef run_a() -> HubModel:\n    return HubModel()\n",
            "pkg/b.py": "from pkg.hub import HubModel\n\ndef run_b() -> HubModel:\n    return HubModel()\n",
            "pkg/leaf.py": "def helper() -> int:\n    return 42\n",
        }
        res = build_repo_symbol_map(files, RepoMapConfig(max_tokens=1000))
        self.assertGreater(res.file_ranks["pkg/hub.py"], res.file_ranks["pkg/leaf.py"])
        self.assertEqual(res.included_files[0], "pkg/hub.py")

    def test_respects_strict_max_tokens_budget(self) -> None:
        files = {
            f"mod_{i}.py": "\n".join(f"def func_{i}_{j}(x: int) -> int:\n    return x" for j in range(15))
            for i in range(6)
        }
        res = build_repo_symbol_map(files, RepoMapConfig(max_tokens=140))
        self.assertLessEqual(res.estimated_tokens, 140)
        self.assertGreater(len(res.omitted_files), 0)

    def test_captures_syntax_errors_without_crashing(self) -> None:
        files = {
            "good.py": "def ok(a: int) -> int:\n    return a\n",
            "broken.py": "def bad(:\n    pass\n",
        }
        res = build_repo_symbol_map(files)
        self.assertIn("broken.py", res.syntax_errors)
        self.assertIn("good.py", res.included_files)

    def test_extracts_async_methods_and_annotations(self) -> None:
        files = {
            "svc.py": (
                "class Client:\n"
                "    async def fetch(self, url: str) -> dict:\n"
                "        return {}\n"
            )
        }
        res = build_repo_symbol_map(files)
        self.assertIn("async def fetch(self, url: str) -> dict", res.rendered_map)

    def test_compute_pagerank_sums_to_one(self) -> None:
        ranks = compute_pagerank(["a", "b", "c"], {"a": {"b": 1.0}, "b": {"c": 2.0}, "c": {}})
        self.assertAlmostEqual(sum(ranks.values()), 1.0, places=4)

    def test_from_dir_and_cli_demo_and_input(self) -> None:
        buf = io.StringIO()
        with redirect_stdout(buf):
            rc = cli_main(["--demo", "--max-tokens", "500"])
        self.assertEqual(rc, 0)
        parsed = json.loads(buf.getvalue())
        self.assertTrue(parsed["demo"])
        self.assertLessEqual(parsed["repo_map"]["estimated_tokens"], 500)

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "a.py").write_text("def alpha() -> int:\n    return 1\n", encoding="utf-8")
            (root / "b.py").write_text("from a import alpha\n\ndef beta() -> int:\n    return alpha()\n", encoding="utf-8")
            dir_res = build_repo_symbol_map_from_dir(str(root), RepoMapConfig(max_tokens=400))
            self.assertIn("a.py", dir_res.included_files)

            json_in = root / "files.json"
            json_in.write_text(json.dumps({"files": {"x.py": "def x() -> None:\n    pass\n"}}), encoding="utf-8")
            out = io.StringIO()
            with redirect_stdout(out):
                rc2 = cli_main(["--input", str(json_in)])
            self.assertEqual(rc2, 0)
            self.assertIn("x.py", json.loads(out.getvalue())["included_files"])
