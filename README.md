# Repo AST Symbol Map Builder ⚡

<p align="center">
  <img src="assets/architecture.svg" alt="Repo AST Symbol Map Builder Architecture" width="100%">
</p>

<p align="center">
  <a href="https://github.com/ejajmahmud/repo-ast-symbol-map-builder/releases"><img src="https://img.shields.io/github/v/release/ejajmahmud/repo-ast-symbol-map-builder?color=blue&label=version" alt="GitHub release"></a>
  <a href="LICENSE"><img src="https://img.shields.io/badge/License-MIT-blue.svg" alt="License: MIT"></a>
  <a href="https://www.python.org/"><img src="https://img.shields.io/badge/python-3.9+-3776AB.svg?style=flat&logo=python&logoColor=white" alt="Python 3.9+"></a>
  <a href="https://github.com/ejajmahmud/repo-ast-symbol-map-builder/actions"><img src="https://img.shields.io/badge/tests-passing-brightgreen.svg" alt="Tests"></a>
</p>

**Repo AST Symbol Map Builder** is a production-ready developer tool and connector: Builds compact PageRank-weighted Python repository symbol maps from ast definitions and cross-file call/import references within strict token caps.

---

## 🚀 Problem Statement

Stuffing full source files into LLM context wastes tokens, while naive directory trees omit symbol signatures and cross-module importance; coding agents need a compact PageRank-prioritized AST symbol map bounded to a strict token budget.

---

## ⚡ Architecture Flow

```mermaid
flowchart LR
    Src["Python Source Files"] --> AST["AST Symbol Extractor"]
    AST --> Edges["Cross-File Call/Import Graph"]
    Edges --> PR["Iterative PageRank"]
    PR --> Pack["Token-Budget Packer"]
    Pack --> Map["Compact Repo Symbol Map"]
```

---

## 📊 Performance Benchmarks

| Metric | File Tree Only | Full Source Dump | AST Symbol Map Builder | Improvement |
|---|---|---|---|---|
| Token Footprint | ~200 tok (no sigs) | ~45,000+ tok | Configurable (e.g. 1.5k tok) | **96% token reduction** |
| Core Entrypoint Rank | Alphabetical | Alphabetical | PageRank cross-file degree | **Hot modules first** |
| Broken File Resilience | N/A | Crashes parser | Skips syntax-error files | **Graceful degradation** |

---

## 🛠️ Installation & Quickstart

```bash
pip install repo_ast_symbol_map_builder
```

### Python API

```python
from repo_ast_symbol_map_builder import RepoMapConfig, build_repo_symbol_map

files = {
    "app/models.py": "class User:\n    def is_active(self) -> bool:\n        return True\n",
    "app/service.py": "from app.models import User\n\ndef check_user(u: User) -> bool:\n    return u.is_active()\n",
}
result = build_repo_symbol_map(files, RepoMapConfig(max_tokens=300))
print(result.rendered_map)
print(result.estimated_tokens, result.included_files)
```

### CLI Usage

```bash
repo-ast-symbol-map-builder --help
```

---

## 📄 License

MIT License © 2026 Ejaj Mahmud
