"""Populate .aws-sam/build/* with Linux manylinux x86_64 wheels and solver/ package."""

from __future__ import annotations

import shutil
import subprocess
import sys
from pathlib import Path

BUILD_ROOT = Path(".aws-sam/build")


def _install_linux_wheels(target_dir: Path, req_file: Path) -> None:
    # Remove any Windows-native binaries or packages installed by sam build on Windows
    for item in list(target_dir.iterdir()):
        if item.name in ("handler.py", "requirements.txt", "Makefile", "Dockerfile"):
            continue
        if item.is_dir():
            shutil.rmtree(item)
        else:
            item.unlink()

    subprocess.run(
        [
            sys.executable,
            "-m",
            "pip",
            "install",
            "--quiet",
            "--platform",
            "manylinux2014_x86_64",
            "--platform",
            "manylinux_2_27_x86_64",
            "--platform",
            "manylinux_2_28_x86_64",
            "--python-version",
            "3.12",
            "--implementation",
            "cp",
            "--only-binary=:all:",
            "--no-deps",
            "-r",
            str(req_file),
            "-t",
            str(target_dir),
        ],
        check=True,
    )
    # Install transitive dependencies cleanly for Linux x86_64
    subprocess.run(
        [
            sys.executable,
            "-m",
            "pip",
            "install",
            "--quiet",
            "--platform",
            "manylinux2014_x86_64",
            "--platform",
            "manylinux_2_27_x86_64",
            "--platform",
            "manylinux_2_28_x86_64",
            "--python-version",
            "3.12",
            "--implementation",
            "cp",
            "--only-binary=:all:",
            "-r",
            str(req_file),
            "-t",
            str(target_dir),
        ],
        check=True,
    )


def _copy_solver(target_dir: Path) -> None:
    dest = target_dir / "solver"
    if dest.exists():
        shutil.rmtree(dest)
    shutil.copytree("solver", dest, ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))


def _inspect_dir(name: str, target_dir: Path) -> None:
    win_artifacts = [
        p.name
        for p in target_dir.rglob("*")
        if p.is_file() and p.suffix.lower() in (".pyd", ".dll", ".exe")
    ]
    total_bytes = sum(p.stat().st_size for p in target_dir.rglob("*") if p.is_file())
    dist_infos = sorted(p.name for p in target_dir.glob("*.dist-info"))
    print(
        f"[{name}] size_mb={total_bytes / (1024 * 1024):.2f} MB, "
        f"win_artifacts={len(win_artifacts)} ({win_artifacts[:5]}), "
        f"packages={dist_infos}"
    )


def main() -> None:
    for fn, req, needs_solver in (
        ("SolveFunction", Path("lambdas/solve/requirements.txt"), True),
        ("ApiFunction", Path("lambdas/api/requirements.txt"), True),
        ("SelectBestFunction", Path("lambdas/select_best/requirements.txt"), False),
    ):
        tdir = BUILD_ROOT / fn
        _install_linux_wheels(tdir, req)
        if needs_solver:
            _copy_solver(tdir)
        _inspect_dir(fn, tdir)


if __name__ == "__main__":
    main()
