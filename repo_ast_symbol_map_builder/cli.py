"""CLI entrypoint for repo-ast-symbol-map-builder."""
import argparse
import json
import sys
from pathlib import Path
from typing import Dict, List, Optional

from .core import RepoMapConfig, RepoMapError, build_repo_symbol_map, build_repo_symbol_map_from_dir


def _demo_files() -> Dict[str, str]:
    return {
        "core/types.py": (
            "class Document:\n"
            "    def __init__(self, doc_id: str, text: str) -> None:\n"
            "        self.doc_id = doc_id\n"
            "        self.text = text\n"
        ),
        "core/indexer.py": (
            "from core.types import Document\n\n"
            "def index_document(doc: Document) -> int:\n"
            "    return len(doc.text)\n"
        ),
        "core/api.py": (
            "from core.types import Document\n"
            "from core.indexer import index_document\n\n"
            "def ingest(doc_id: str, text: str) -> int:\n"
            "    return index_document(Document(doc_id, text))\n"
        ),
        "scripts/unused.py": "def legacy_helper() -> None:\n    pass\n",
    }


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(
        prog="repo-ast-symbol-map-builder",
        description="Build PageRank-weighted AST symbol maps for Python repositories within token caps.",
    )
    parser.add_argument("--demo", action="store_true", help="Run built-in multi-module Python repo map demo")
    parser.add_argument("--input", type=str, help="Path to repo directory or JSON mapping {rel_path: source}")
    parser.add_argument("--max-tokens", type=int, default=600, help="Maximum output token budget")
    args = parser.parse_args(argv)

    try:
        cfg = RepoMapConfig(max_tokens=args.max_tokens)
        if args.demo:
            res = build_repo_symbol_map(_demo_files(), config=cfg)
            print(json.dumps({"demo": True, "repo_map": res.to_dict()}, indent=2))
            return 0

        if not args.input:
            parser.error("Provide --input <dir|files.json> or --demo")

        target = Path(args.input)
        if target.is_dir():
            res = build_repo_symbol_map_from_dir(str(target), config=cfg)
        else:
            raw = json.loads(target.read_text(encoding="utf-8"))
            files = raw["files"] if isinstance(raw, dict) and "files" in raw else raw
            res = build_repo_symbol_map(files, config=cfg)
    except (OSError, KeyError, json.JSONDecodeError, RepoMapError) as exc:
        print(json.dumps({"error": str(exc)}, indent=2), file=sys.stderr)
        return 1

    print(json.dumps(res.to_dict(), indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
