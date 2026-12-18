"""Smoke tests for Phase 0 scaffold."""

import solver


def test_package_imports() -> None:
    assert solver.__version__ == "0.1.0"
