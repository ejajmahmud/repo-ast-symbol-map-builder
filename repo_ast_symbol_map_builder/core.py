"""Core AST symbol extraction, cross-file PageRank, and token-capped map rendering."""
import ast
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, List, Mapping, Optional, Set, Tuple


class RepoMapError(ValueError):
    """Raised on invalid configuration for repo map construction."""


@dataclass(frozen=True)
class RepoMapConfig:
    """Configuration for AST symbol extraction, PageRank, and budget packing."""

    max_tokens: int = 1200
    damping: float = 0.85
    pagerank_iterations: int = 40
    chars_per_token: float = 4.0
    include_methods: bool = True
    max_symbols_per_file: int = 40

    def __post_init__(self) -> None:
        if self.max_tokens <= 0:
            raise RepoMapError("max_tokens must be > 0")
        if not (0.0 < self.damping < 1.0):
            raise RepoMapError("damping must be between 0 and 1")
        if self.chars_per_token <= 0:
            raise RepoMapError("chars_per_token must be > 0")


@dataclass(frozen=True)
class SymbolDef:
    """Extracted class, function, or method definition."""

    name: str
    kind: str  # "class" | "function" | "method"
    signature: str
    lineno: int
    parent_class: Optional[str] = None
    score: float = 0.0

    def to_dict(self) -> Dict[str, Any]:
        return {
            "name": self.name,
            "kind": self.kind,
            "signature": self.signature,
            "lineno": self.lineno,
            "parent_class": self.parent_class,
            "score": round(self.score, 6),
        }


@dataclass(frozen=True)
class FileSymbols:
    """Extracted definitions, imports, and identifier references for a file."""

    path: str
    module_name: str
    symbols: Tuple[SymbolDef, ...]
    imported_modules: Tuple[str, ...]
    referenced_names: Tuple[str, ...]
    rank_score: float = 0.0
    syntax_error: Optional[str] = None


@dataclass(frozen=True)
class RepoSymbolMap:
    """Token-bounded rendered repository map and ranking metadata."""

    rendered_map: str
    estimated_tokens: int
    max_tokens: int
    included_files: Tuple[str, ...]
    omitted_files: Tuple[str, ...]
    file_ranks: Dict[str, float]
    syntax_errors: Dict[str, str]
    file_symbols: Tuple[FileSymbols, ...]

    def to_dict(self) -> Dict[str, Any]:
        return {
            "rendered_map": self.rendered_map,
            "estimated_tokens": self.estimated_tokens,
            "max_tokens": self.max_tokens,
            "included_files": list(self.included_files),
            "omitted_files": list(self.omitted_files),
            "file_ranks": {k: round(v, 6) for k, v in self.file_ranks.items()},
            "syntax_errors": dict(self.syntax_errors),
        }


def _path_to_module(rel_path: str) -> str:
    norm = rel_path.replace("\\", "/")
    while norm.startswith("./"):
        norm = norm[2:]
    if norm.endswith("/__init__.py"):
        norm = norm[: -len("/__init__.py")]
    elif norm.endswith(".py"):
        norm = norm[:-3]
    return norm.replace("/", ".")


def _unparse_expr(node: Optional[ast.AST]) -> str:
    if node is None:
        return ""
    if hasattr(ast, "unparse"):
        try:
            return ast.unparse(node)
        except Exception:
            return "..."
    if isinstance(node, ast.Name):
        return node.id
    if isinstance(node, ast.Attribute):
        return f"{_unparse_expr(node.value)}.{node.attr}"
    return "..."


def _format_fn_sig(node: ast.AST, is_async: bool = False) -> str:
    assert isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
    args = node.args
    parts: List[str] = []
    for arg in args.posonlyargs:
        ann = f": {_unparse_expr(arg.annotation)}" if arg.annotation else ""
        parts.append(f"{arg.arg}{ann}")
    if args.posonlyargs:
        parts.append("/")
    for arg in args.args:
        ann = f": {_unparse_expr(arg.annotation)}" if arg.annotation else ""
        parts.append(f"{arg.arg}{ann}")
    if args.vararg:
        parts.append(f"*{args.vararg.arg}")
    elif args.kwonlyargs:
        parts.append("*")
    for arg in args.kwonlyargs:
        ann = f": {_unparse_expr(arg.annotation)}" if arg.annotation else ""
        parts.append(f"{arg.arg}{ann}")
    if args.kwarg:
        parts.append(f"**{args.kwarg.arg}")
    ret = f" -> {_unparse_expr(node.returns)}" if node.returns else ""
    prefix = "async def " if is_async else "def "
    return f"{prefix}{node.name}({', '.join(parts)}){ret}"


def _extract_file(rel_path: str, source: str, include_methods: bool) -> FileSymbols:
    module_name = _path_to_module(rel_path)
    try:
        tree = ast.parse(source, filename=rel_path)
    except SyntaxError as exc:
        return FileSymbols(
            path=rel_path,
            module_name=module_name,
            symbols=(),
            imported_modules=(),
            referenced_names=(),
            syntax_error=f"line {exc.lineno}: {exc.msg}",
        )

    symbols: List[SymbolDef] = []
    imports: List[str] = []
    refs: Set[str] = set()

    for node in tree.body:
        if isinstance(node, ast.ClassDef):
            bases = ", ".join(_unparse_expr(b) for b in node.bases)
            cls_sig = f"class {node.name}({bases})" if bases else f"class {node.name}"
            symbols.append(SymbolDef(name=node.name, kind="class", signature=cls_sig, lineno=node.lineno))
            if include_methods:
                for child in node.body:
                    if isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef)):
                        is_async = isinstance(child, ast.AsyncFunctionDef)
                        symbols.append(
                            SymbolDef(
                                name=child.name,
                                kind="method",
                                signature=_format_fn_sig(child, is_async=is_async),
                                lineno=child.lineno,
                                parent_class=node.name,
                            )
                        )
        elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            is_async = isinstance(node, ast.AsyncFunctionDef)
            symbols.append(
                SymbolDef(
                    name=node.name,
                    kind="function",
                    signature=_format_fn_sig(node, is_async=is_async),
                    lineno=node.lineno,
                )
            )

    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                imports.append(alias.name)
                refs.add(alias.name.split(".")[0])
        elif isinstance(node, ast.ImportFrom):
            if node.module:
                imports.append(node.module)
            for alias in node.names:
                if alias.name != "*":
                    refs.add(alias.name)
                    if node.module:
                        imports.append(f"{node.module}.{alias.name}")
        elif isinstance(node, ast.Name):
            refs.add(node.id)
        elif isinstance(node, ast.Attribute):
            refs.add(node.attr)

    return FileSymbols(
        path=rel_path,
        module_name=module_name,
        symbols=tuple(symbols),
        imported_modules=tuple(dict.fromkeys(imports)),
        referenced_names=tuple(sorted(refs)),
    )


def compute_pagerank(
    nodes: List[str],
    edges: Dict[str, Dict[str, float]],
    damping: float = 0.85,
    iterations: int = 40,
) -> Dict[str, float]:
    """Compute weighted iterative PageRank over a directed file-reference graph."""
    n = len(nodes)
    if n == 0:
        return {}
    ranks: Dict[str, float] = {node: 1.0 / n for node in nodes}
    base = (1.0 - damping) / n

    for _ in range(iterations):
        new_ranks: Dict[str, float] = {node: base for node in nodes}
        dangling_sum = 0.0
        for src in nodes:
            out = edges.get(src, {})
            total_w = sum(out.values())
            if total_w <= 0.0:
                dangling_sum += ranks[src]
                continue
            for dst, weight in out.items():
                if dst in new_ranks:
                    new_ranks[dst] += damping * ranks[src] * (weight / total_w)
        if dangling_sum > 0.0:
            share = damping * dangling_sum / n
            for node in nodes:
                new_ranks[node] += share
        ranks = new_ranks
    return ranks


def _estimate_tokens(text: str, chars_per_token: float) -> int:
    if not text:
        return 0
    return max(1, int((len(text) + chars_per_token - 1) // chars_per_token))


def build_repo_symbol_map(
    files: Mapping[str, str],
    config: Optional[RepoMapConfig] = None,
) -> RepoSymbolMap:
    """Parse Python files, rank cross-file symbols with PageRank, and pack within max_tokens."""
    cfg = config or RepoMapConfig()
    extracted: List[FileSymbols] = [
        _extract_file(path, src, cfg.include_methods)
        for path, src in sorted(files.items())
    ]

    module_to_path: Dict[str, str] = {}
    symbol_owners: Dict[str, Set[str]] = {}
    for fs in extracted:
        if fs.module_name:
            module_to_path[fs.module_name] = fs.path
        for sym in fs.symbols:
            symbol_owners.setdefault(sym.name, set()).add(fs.path)

    nodes = [fs.path for fs in extracted if fs.syntax_error is None]
    edges: Dict[str, Dict[str, float]] = {p: {} for p in nodes}

    for fs in extracted:
        if fs.syntax_error is not None:
            continue
        out = edges[fs.path]
        for imp in fs.imported_modules:
            target = module_to_path.get(imp)
            if target and target != fs.path:
                out[target] = out.get(target, 0.0) + 2.0
        for ref in fs.referenced_names:
            for owner in symbol_owners.get(ref, ()):
                if owner != fs.path:
                    out[owner] = out.get(owner, 0.0) + 1.0

    ranks = compute_pagerank(nodes, edges, damping=cfg.damping, iterations=cfg.pagerank_iterations)

    # Score symbols by file PageRank + cross-file reference count
    cross_ref_counts: Dict[str, int] = {}
    for fs in extracted:
        for ref in fs.referenced_names:
            cross_ref_counts[ref] = cross_ref_counts.get(ref, 0) + 1

    ranked_files: List[FileSymbols] = []
    syntax_errors: Dict[str, str] = {}
    for fs in extracted:
        if fs.syntax_error is not None:
            syntax_errors[fs.path] = fs.syntax_error
            continue
        file_rank = ranks.get(fs.path, 0.0)
        scored_syms = tuple(
            SymbolDef(
                name=s.name,
                kind=s.kind,
                signature=s.signature,
                lineno=s.lineno,
                parent_class=s.parent_class,
                score=file_rank * (1.0 + 0.15 * cross_ref_counts.get(s.name, 0)),
            )
            for s in fs.symbols[: cfg.max_symbols_per_file]
        )
        ranked_files.append(
            FileSymbols(
                path=fs.path,
                module_name=fs.module_name,
                symbols=scored_syms,
                imported_modules=fs.imported_modules,
                referenced_names=fs.referenced_names,
                rank_score=file_rank,
            )
        )

    ranked_files.sort(key=lambda f: (-f.rank_score, f.path))

    # Render deterministically within max_tokens
    blocks: List[str] = []
    included: List[str] = []
    omitted: List[str] = []
    current_tokens = 0

    for fs in ranked_files:
        header = f"{fs.path} (rank={fs.rank_score:.3f}):"
        full_lines = [header]
        for sym in fs.symbols:
            indent = "    " if sym.kind == "method" else "  "
            full_lines.append(f"{indent}{sym.signature}  # L{sym.lineno}")
        full_block = "\n".join(full_lines)
        block_tokens = _estimate_tokens(full_block + "\n", cfg.chars_per_token)

        if current_tokens + block_tokens <= cfg.max_tokens:
            blocks.append(full_block)
            included.append(fs.path)
            current_tokens += block_tokens
            continue

        # Try compact names-only representation for tight token budgets
        compact_lines = [header]
        for sym in fs.symbols:
            if sym.kind != "method":
                compact_lines.append(f"  {sym.kind} {sym.name}")
        compact_block = "\n".join(compact_lines)
        compact_tokens = _estimate_tokens(compact_block + "\n", cfg.chars_per_token)
        if len(compact_lines) > 1 and current_tokens + compact_tokens <= cfg.max_tokens:
            blocks.append(compact_block)
            included.append(fs.path)
            current_tokens += compact_tokens
        elif current_tokens + _estimate_tokens(header + "\n", cfg.chars_per_token) <= cfg.max_tokens and not fs.symbols:
            blocks.append(header)
            included.append(fs.path)
            current_tokens += _estimate_tokens(header + "\n", cfg.chars_per_token)
        else:
            omitted.append(fs.path)

    rendered = "\n\n".join(blocks)
    est_tokens = _estimate_tokens(rendered, cfg.chars_per_token) if rendered else 0

    return RepoSymbolMap(
        rendered_map=rendered,
        estimated_tokens=est_tokens,
        max_tokens=cfg.max_tokens,
        included_files=tuple(included),
        omitted_files=tuple(omitted),
        file_ranks=ranks,
        syntax_errors=syntax_errors,
        file_symbols=tuple(ranked_files),
    )


def build_repo_symbol_map_from_dir(
    root_dir: str,
    config: Optional[RepoMapConfig] = None,
) -> RepoSymbolMap:
    """Walk a directory for .py files and build its PageRank AST symbol map."""
    root = Path(root_dir)
    if not root.is_dir():
        raise RepoMapError(f"Directory does not exist: {root_dir}")
    py_files: Dict[str, str] = {}
    for p in sorted(root.rglob("*.py")):
        if any(part.startswith(".") or part in ("__pycache__", "venv", ".venv") for part in p.parts):
            continue
        py_files[p.relative_to(root).as_posix()] = p.read_text(encoding="utf-8")
    return build_repo_symbol_map(py_files, config=config)
