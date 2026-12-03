"""Wheel-only validation with copied tests and borrowed pytest tooling."""

import json
import os
import shutil
import sys
import sysconfig
from pathlib import Path

import far_clock
import far_contracts

import far_memory_core


def wheel_origins():
    site = Path(sysconfig.get_paths()["purelib"]).resolve()
    origins = {}
    for package in (far_memory_core, far_contracts, far_clock):
        path = Path(package.__file__).resolve()
        assert path.is_relative_to(site), path
        origins[package.__name__] = str(path)
    print(json.dumps(origins, indent=2))


if __name__ == "__main__":
    assert sys.flags.isolated
    wheel_origins()
    tool_site, source_root, destination = map(Path, sys.argv[1:])
    destination.mkdir(parents=True, exist_ok=True)
    for name in ("tests", "examples"):
        shutil.copytree(
            source_root / name,
            destination / name,
            dirs_exist_ok=True,
            ignore=shutil.ignore_patterns("__pycache__", "*.pyc"),
        )
    config = destination / "pytest-isolated.ini"
    config.write_text("[pytest]\n", encoding="utf-8")
    sys.path.extend((str(destination), str(tool_site)))
    os.environ["PYTEST_DISABLE_PLUGIN_AUTOLOAD"] = "1"
    import pytest

    class Guard:
        def pytest_sessionfinish(self):
            wheel_origins()

    raise SystemExit(
        pytest.main(
            [
                str(destination / "tests"),
                "-c",
                str(config),
                "--import-mode=importlib",
                "-q",
                "-p",
                "no:cacheprovider",
            ],
            plugins=[Guard()],
        )
    )
