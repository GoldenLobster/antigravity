#!/usr/bin/env python3
"""Zero-dependency fallback test runner when pytest is not installed for the active Python."""

from __future__ import annotations

import importlib
import inspect
from pathlib import Path
import sys
import tempfile
import traceback

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))


def _make_tarball_fixture(base: Path) -> Path:
    import tarfile
    from tests.conftest import create_synthetic_antigravity_tree

    src = create_synthetic_antigravity_tree(base / "src", version="2.42.0")
    tar_path = base / "Antigravity-2.42.0-x64.tar.gz"
    with tarfile.open(tar_path, "w:gz") as tf:
        tf.add(src, arcname=src.name)
    return tar_path


def main() -> int:
    # Provide minimal pytest shim if pytest isn't importable
    try:
        import pytest  # type: ignore

        return int(pytest.main(["-v", "tests"]))
    except ImportError:
        import types

        shim = types.ModuleType("pytest")

        class _RaisesCtx:
            def __init__(self, exc_type, match=None):
                self.exc_type = exc_type
                self.match = match

            def __enter__(self):
                return self

            def __exit__(self, exc_type, exc_val, tb):
                import re

                if exc_type is None:
                    raise AssertionError(f"Expected {self.exc_type} to be raised")
                if not issubclass(exc_type, self.exc_type):
                    return False
                if self.match and not re.search(self.match, str(exc_val)):
                    raise AssertionError(
                        f"Exception {exc_val!r} did not match pattern {self.match!r}"
                    )
                return True

        class _Mark:
            @staticmethod
            def skipif(cond, reason=""):
                def deco(fn):
                    fn._skip = bool(cond)
                    fn._skip_reason = reason
                    return fn

                return deco

        shim.raises = lambda exc, match=None: _RaisesCtx(exc, match)  # type: ignore
        shim.mark = _Mark()  # type: ignore
        shim.fixture = lambda *a, **kw: (lambda fn: fn)  # type: ignore
        sys.modules["pytest"] = shim

    test_files = sorted((REPO_ROOT / "tests").glob("test_*.py"))
    passed = 0
    skipped = 0
    failed = 0

    for tf in test_files:
        mod_name = f"tests.{tf.stem}"
        mod = importlib.import_module(mod_name)
        for name, fn in inspect.getmembers(mod, inspect.isfunction):
            if not name.startswith("test_"):
                continue
            if getattr(fn, "_skip", False):
                print(f"SKIP {tf.name}::{name} ({getattr(fn, '_skip_reason', '')})")
                skipped += 1
                continue
            sig = inspect.signature(fn)
            try:
                with tempfile.TemporaryDirectory(prefix="ag-test-") as td:
                    td_path = Path(td)
                    kwargs = {}
                    for pname in sig.parameters:
                        if pname == "tmp_path":
                            kwargs[pname] = td_path
                        elif pname == "synthetic_antigravity_tarball":
                            kwargs[pname] = _make_tarball_fixture(td_path / "fixture")
                    fn(**kwargs)
                print(f"PASS {tf.name}::{name}")
                passed += 1
            except Exception:
                print(f"FAIL {tf.name}::{name}")
                traceback.print_exc()
                failed += 1

    print(f"\nSummary: {passed} passed, {skipped} skipped, {failed} failed")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
