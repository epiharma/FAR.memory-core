> Historical seconds-based implementation record. Current API and migration results are in [clock-migration.md](clock-migration.md) and [clock-migration-validation.md](clock-migration-validation.md).

# Storage adapter integration validation

The baseline was clean at `d785b606b00d0780803ce38fc42357e81d1ce05f`. Both previously recorded hashes matched and 59 tests passed in 6.41 s before edits. The same digest recipe below gives **`8bdf56171df451c9e1662a6a4a2b3760f0421bd77a7fba4c48f6c24daf615d80`** for the final 47 non-documentation files and `bf1e01582bbeef368cb14a8b8ae49ec13a2d3f709db23755c9462a9684329527` for the 15 package files. Installed wheel SHA-256 is `a0b35583e232a8ba904d431251a46cfc19640d6fd3f105c8317a6c908222ce8a`.

Run from the repository root on Windows with CPython 3.14.2 and the tool aliases in the historical record below. Each check exited 0 except the explicitly unavailable interpreter check.

| Command | Observed result |
|---|---|
| `& $tools -m pytest -q` | 74 passed in 6.81 s |
| `& $tools -m pytest -q tests/test_backend_contract.py` | 15 passed, seven cases per backend and one demonstration |
| `& $tools -m pytest -q tests/test_concurrency.py tests/test_failure_recovery.py tests/test_audit_failures.py tests/test_backend_contract.py` | Three runs, 32 passed each |
| `& $ruff check src tests examples` and `& $ruff format --check src tests examples` | Clean, 38 files formatted |
| `& $types -m mypy --no-incremental src examples` | Strict checking passed for 17 files |
| `python -m compileall -q -f src tests examples` | Compilation succeeded |
| `& $tools -m build --no-isolation --outdir dist/adapters` | Built sdist and wheel with SOURCE_DATE_EPOCH=1796071254 |
| `python -m venv dist/adapters/env` then `& dist/adapters/env/Scripts/python -m pip install --no-index --no-deps dist/adapters/far_memory_core-0.1.0.dev0-py3-none-any.whl` | Installed the local wheel |
| `& dist/adapters/env/Scripts/python -I examples/smoke.py` and `& dist/adapters/env/Scripts/python -I examples/custom_storage.py` | Both examples passed against the installed package |
| Documentation check below | Both README Python blocks and the adapter guide composition passed. Import resolved under the new environment's Lib/site-packages. |
| `py -3.11 -V` | Exit 1, no suitable runtime. CPython 3.11 execution remains UNVERIFIED. |

```powershell
@'
import re, sys
from pathlib import Path
import far_memory_core
assert Path(far_memory_core.__file__).resolve().is_relative_to(Path(sys.prefix) / "Lib/site-packages")
print(far_memory_core.__file__)
sys.path.append(str(Path.cwd()))
for path in ("README.md", "docs/storage-adapters.md"):
    for block in re.findall(r"```python\n(.*?)```", Path(path).read_text(encoding="utf-8"), re.S):
        exec(block, {})
        print(path, "example passed")
'@ | & dist/adapters/env/Scripts/python -I -
```

Controlled local integration is READY for the tested compositions. Existing architecture regression PASS, public contracts COMPLETE, injection VERIFIED, conformance PASS, independent demonstration PASS and documentation examples VERIFIED. Production persistent storage is NOT IMPLEMENTED. Distributed correctness and full-agent integration are NOT VALIDATED. Production readiness is NOT ASSESSED. The previous performance measurements and CPython 3.12 results below apply to the audited baseline.

# Historical independent validation record

**59 tests passed on both CPython 3.14.2 and CPython 3.12.14.** The 25 added cases include nine that fail against the archived baseline and pass on the hardened checkout. Ten repeated runs of the concurrency, maintenance and failure suites also passed. The installed wheel passed the public API smoke on 3.14.2.

## Environment and source identity

Validation ran on Windows 11 x64 build 26300 on 2026-11-30. The review began on clean `main` at commit `68a0f8e989e03d0a15cab61b608b6934ee2a1225`, tree `4dfcefc55a6357f89570662e11a0d1b3d900b8a6`. The external design was Revision 3, SHA-256 `8ec0761a47c3dc0f7fb27591ad1ebc1b995c621087568eb7305862f52917499b`, checked before and after the code changes. The implementation and validation changes are in the working tree.

| Final material | Identity |
|---|---|
| 44 non-documentation repository files, including all code, tests, examples, build and CI inputs | SHA-256 `1efaf420142b4e5931b02656971a4ca2a26f005196db229f66529520e5c900bc` |
| 15 immediate package files under `src/far_memory_core` | SHA-256 `2a16e2d07ca98f9c0d17d3113ec09336198e6c4f1f8d36b4b4d6eb33279df8f6` |
| Installed `far_memory_core-0.1.0.dev0-py3-none-any.whl` | SHA-256 `6564a9941f444638e6f2c6c91b444cc310169c9e3dcb9a307b22a5e3420f6382` |

For each source digest, sort by name and concatenate UTF-8 name, NUL, LF-normalized file contents, NUL. The first uses repository-relative paths from Git, including nonignored untracked files, excluding `docs/`. The second uses package filenames. This command reproduces both from the repository root.

```powershell
@'
from hashlib import sha256
from pathlib import Path
from subprocess import check_output
paths = sorted(set(check_output(["git", "ls-files", "-co", "--exclude-standard"], text=True).splitlines()))
def digest(entries):
    h = sha256()
    for name, path in entries:
        h.update(name.encode() + b"\0" + path.read_bytes().replace(b"\r\n", b"\n") + b"\0")
    return h.hexdigest()
code = [p for p in paths if not p.startswith("docs/")]
package = sorted(p for p in Path("src/far_memory_core").iterdir() if p.is_file())
print(len(code), digest((p, Path(p)) for p in code))
print(len(package), digest((p.name, p) for p in package))
'@ | python -
```

Local tools were pytest 9.2.0, Ruff 0.17.6, mypy 2.4.1, build 1.6.1, setuptools 84.2.1, wheel 0.48.0 and pip 25.3. The pre-existing project environment contained mypy and an older installed build of Memory. The neighboring project's environment contained pytest, Ruff and build. The wheel check used a newly created environment. The documented split-tool workflow was reproducible on this host. The repository declares version ranges for its development tools.

```powershell
$tools = "../FAR.audio-salience-detector/.venv/Scripts/python.exe"
$ruff = "../FAR.audio-salience-detector/.venv/Scripts/ruff.exe"
$types = ".venv/Scripts/python.exe"
$base = "dist/audit-baseline"
$final = "dist/audit-final"
$wheel = "far_memory_core-0.1.0.dev0-py3-none-any.whl"
```

## Baseline before source edits

Each row ran from `FAR.memory-core`. The historical empty-repository unittest discovery applied to a different source state. The clean baseline contained 34 pytest cases. Git history and the tree object made a separate unborn-branch manifest unnecessary.

| Command | Exit | Observation |
|---|---:|---|
| `git status --short --branch`, `git log -5 --oneline --decorate`, `git rev-parse HEAD 'HEAD^{tree}'` | 0 each | Clean main tracking origin/main, two commits, identities above |
| `Get-FileHash -LiteralPath '../FAR.intellectual-artifacts/FAR.memory-core/docs/design/FAR-memory-design.md'` | 0 | SHA-256 as above |
| `& $tools -m pytest -q` | 0 | 34 passed in 3.72 s |
| `& $tools -m pytest -q tests/test_concurrency.py tests/test_indexing.py tests/test_failure_recovery.py` | 0 | 11 passed in 0.13 s |
| `& $ruff check src tests examples` and `& $ruff format --check src tests examples` | 0 each | Clean, 31 files formatted |
| `& $types -m mypy src examples/smoke.py` | 0 | Strict configuration, 15 files |
| `python -m compileall -q src tests examples` | 0 | Compilation succeeded |
| `& $tools -m build --no-isolation --outdir dist/audit-baseline` | 0 | Built sdist and wheel |
| `python -m venv dist/audit-baseline/env` then `& "$base/env/Scripts/python" -m pip install --no-index --no-deps "$base/$wheel"` | 0 each | Fresh baseline wheel installation |
| `& "$base/env/Scripts/python" -I examples/smoke.py` and isolated import-origin assertion | 0 each | Six operations, restore and exact expiry passed. Import resolved under the baseline environment's Lib/site-packages. |

## Defect reproduction

Eight initially failing cases in `test_audit_failures.py` exited 1 on unmodified production code. The missing zero-gap predecessor check also failed before changing the decoder. To check source attribution after hardening, the final regression files were copied into a separate archive of the original commit. **All nine cases failed there in 0.44 s (exit 1).** The [finding register](architecture-audit.md) gives the individual expected and observed behavior, cause, remediation and severity.

```powershell
$runner = (Resolve-Path $tools).Path
git archive --format=zip --output=dist/audit-baseline/source.zip 68a0f8e
Expand-Archive -LiteralPath "$base/source.zip" -DestinationPath "$base/source"
Copy-Item -LiteralPath tests/test_audit_failures.py,tests/test_audit_boundaries.py -Destination "$base/source/tests"
Push-Location "$base/source"
& $runner -m pytest -q --tb=line tests/test_audit_failures.py tests/test_audit_boundaries.py::test_missing_last_zero_gap_transition_is_impossible_under_any_config
Pop-Location
```

Use a fresh destination for archive extraction. The setup commands succeeded. The pytest failures were two changed authoritative snapshots after heap faults, a partially replaced snapshot after clock failure, two scheduler exceptions, premature admission of restore after interrupted shutdown, a missing live node after a nonfinite clock sample, duplicate zero-credit heap entries and acceptance of an impossible snapshot.

## Final checks

| Command | Exit | Observation |
|---|---:|---|
| `& $tools -m pytest -q` | 0 | 59 passed in 6.08 s on CPython 3.14.2 |
| `& $tools -m pytest -q tests/test_audit_boundaries.py tests/test_audit_failures.py tests/test_audit_histories.py` | 0 | 25 passed in 2.05 s |
| Repetition command below | 0 on all ten runs | 32 passed per run, 320 executions, 0.21–0.36 s per run |
| CPython 3.12 command below | 0 | 59 passed in 5.89 s on 3.12.14 |
| `& $ruff check src tests examples` | 0 | All checks passed. An intermediate run found an unsorted benchmark import and exited 1. |
| `& $ruff format --check src tests examples` | 0 | 35 files already formatted |
| `& $types -m mypy --no-incremental src examples` | 0 | Strict, Python 3.11 target, 16 files, including the benchmark |
| `python -m compileall -q -f src tests examples` | 0 | Forced byte compilation succeeded |
| Finite-configuration probe below | 0 | All 24 nonfinite values rejected at initialization |
| Nine synthetic trials at 96, 384 and 1,536 nodes | 0 each | Measurements and workload parameters in [benchmarks](benchmarks.md) |
| `& $tools -m build --no-isolation --outdir dist/audit-final` with SOURCE_DATE_EPOCH=1796071254 | 0 | Built sdist and universal Python wheel using the local backend |
| `python -m venv dist/audit-final/env` then `& "$final/env/Scripts/python" -m pip install --no-index --no-deps "$final/$wheel"` | 0 each | Installed the audited wheel in a fresh environment |
| `& "$final/env/Scripts/python" -I examples/smoke.py` | 0 | Public write, batch, search, neighbor, metadata, retrieve, offline restore and exact expiration passed |
| Isolated wheel-origin and content check below | 0 | All 15 installed files match the archive bytes and the audited package source after line-ending normalization |
| `py -3.11 -V` | 1 | No suitable 3.11 runtime on this host. Runtime compatibility with the declared minimum remains UNVERIFIED. |

```powershell
foreach ($iteration in 1..10) {
    & $tools -m pytest -q tests/test_concurrency.py tests/test_indexing.py tests/test_failure_recovery.py tests/test_audit_failures.py tests/test_audit_boundaries.py
    if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
}
```

The bundled CPython 3.12 interpreter did not include pytest. Its suite used the available pure-Python pytest tools with third-party plugin autoload disabled. Test discovery used the checkout's `pythonpath = ["src"]`. The launcher listed only the system 3.14.2 interpreter. No hosted CI run was used as evidence.

```powershell
$env:PYTEST_DISABLE_PLUGIN_AUTOLOAD = '1'
& 'C:/Users/xarma/.cache/codex-runtimes/codex-primary-runtime/dependencies/python/python.exe' -I -c "import sys; from pathlib import Path; sys.path.append(str(Path('../FAR.audio-salience-detector/.venv/Lib/site-packages').resolve())); import pytest; raise SystemExit(pytest.main(['-q']))"
```

```powershell
$env:PYTHONPATH = 'src'
@'
from dataclasses import fields, replace
from far_memory_core import MemoryConfig
cfg = MemoryConfig.from_toml('examples/experimental.toml')
count = 0
for field in fields(cfg):
    for value in (float('nan'), float('inf'), -float('inf')):
        try:
            replace(cfg, **{field.name: value})
        except ValueError:
            count += 1
        else:
            raise AssertionError((field.name, value))
print(count, 'nonfinite field values rejected')
'@ | python -
```

The isolated wheel check explicitly verifies the import root and every package member. The smoke imports from the environment even when launched inside the checkout.

```powershell
@'
from hashlib import sha256
from pathlib import Path
import sys
from zipfile import ZipFile
import far_memory_core
pkg = Path(far_memory_core.__file__).resolve().parent
assert pkg.parent == Path(sys.prefix).resolve() / "Lib" / "site-packages"
wheel = next(Path("dist/audit-final").glob("*.whl"))
with ZipFile(wheel) as archive:
    entries = [p for p in archive.namelist() if p.startswith("far_memory_core/")]
    for entry in entries:
        data = archive.read(entry)
        assert (pkg.parent / entry).read_bytes() == data
        assert (Path("src") / entry).read_bytes().replace(b"\r\n", b"\n") == data.replace(b"\r\n", b"\n")
print(pkg, len(entries), sha256(wheel.read_bytes()).hexdigest())
'@ | & "$final/env/Scripts/python" -I -
```

The [architecture audit](architecture-audit.md) gives the integration gate and the assumptions exercised here. Full-agent integration remains unvalidated and production readiness remains unassessed.
