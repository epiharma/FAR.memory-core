# Validation record

Validated on Windows with CPython 3.14.2 against FAR Memory design revision 3. The target Git repository is on an unborn `main` branch. The package version is `0.1.0.dev0`. The uncommitted package sources have SHA-256 `b7d1a316a635e4f2bc93f530ce8c0e4ff8e742ad19b3be7dc883ada7ed60f550`. This digest covers each immediate file in `src/far_memory_core`, sorted by filename, concatenating UTF-8 filename, NUL, LF-normalized content, and NUL.

## Commands and observed results

All commands ran from `FAR.memory-core`. In the table, `$toolsPy` and `$ruff` refer to the neighboring audio package's existing development tools, and `$packagePy` is the project-local virtual environment. The neighboring project's interpreter provided pytest 9.2.0 and build 1.6.1. The local environment provided mypy 2.4.1 and the installed Memory wheel.

```powershell
$toolsPy = "../FAR.audio-salience-detector/.venv/Scripts/python.exe"
$ruff = "../FAR.audio-salience-detector/.venv/Scripts/ruff.exe"
$packagePy = ".venv/Scripts/python.exe"
```

| Command | Observed result |
|---|---|
| `python -m unittest discover -v` before implementation | Zero tests discovered in the empty repository. Exit 1 on this Python version. |
| `& $toolsPy -m pytest -q` | 34 passed in 3.62 s |
| `& $toolsPy -m pytest -q tests/test_concurrency.py tests/test_indexing.py tests/test_failure_recovery.py` | 11 passed on a separate run |
| `& $ruff check src tests examples` | All checks passed with Ruff 0.17.6 |
| `& $ruff format --check src tests examples` | All 31 Python files formatted |
| `& $packagePy -m mypy src examples/smoke.py` | Strict check passed for 15 source files with Python 3.11 as the target |
| `python -m compileall -q src tests examples` | Exit 0 |
| `& $toolsPy -m build --no-isolation` | Source archive and universal Python wheel built successfully |
| `& $packagePy -m pip install --no-index --no-deps dist/far_memory_core-0.1.0.dev0-py3-none-any.whl` | Installed the local wheel |
| `& $packagePy -I examples/smoke.py` | All six public operations, snapshot restore, and exact expiration passed |
| `& $packagePy -I -c "import far_memory_core; print(far_memory_core.__file__)"` | Resolved the package from the project virtual environment's installed `site-packages` |

## Evidence and readiness

The suite includes all 24 permutations of a four-type batch, generated cyclic graphs checked against Floyd–Warshall distances, and 45 generated write/expiration steps checked against an independent live-weight calculation and snapshot round trips. Controlled-clock tests check exact expiration and stale heap entries. Barriers and events force both orderings of a retrieval/expiration race and hold multiple readers on one generation while a writer commits. Failure injection covers write, retrieval, expiration, physical cleanup, index publication/reset, and restore. The [traceability matrix](implementation.md) identifies the validating modules.

The installed wheel is ready for local integration with an upstream caller that supplies appropriately selected experience, a shared clock, and explicit configuration. Runtime testing used CPython 3.14.2. Full-agent integration, media-specific strategies, sustained-load behavior, other interpreter versions, and production storage have no validation results in this handoff.
