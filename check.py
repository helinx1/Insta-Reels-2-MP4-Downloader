"""Run the project's constraint checks.

Usage:
    python check.py fast   # ruff + mypy + detect-secrets (seconds)
    python check.py task   # fast + pytest with coverage (<= 90s)
    python check.py full   # task + bandit + pip-audit (CI)
"""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
VENV_PY = ROOT / ".venv" / "Scripts" / "python.exe"
PYTHON = str(VENV_PY) if VENV_PY.exists() else sys.executable


def run(label: str, cmd: list[str]) -> int:
    print(f"\n=== {label} ===")
    print("$ " + " ".join(cmd))
    result = subprocess.run(cmd, cwd=ROOT)
    if result.returncode != 0:
        print(f"FAILED: {label} (exit {result.returncode})")
    return result.returncode


def fast() -> int:
    rc = 0
    rc |= run("ruff", [PYTHON, "-m", "ruff", "check", "backend", "tests"])
    rc |= run("mypy", [PYTHON, "-m", "mypy", "backend"])
    rc |= run("detect-secrets", [PYTHON, "-m", "detect_secrets", "scan", "--baseline", ".secrets.baseline"])
    return rc


def task() -> int:
    rc = fast()
    if rc:
        return rc
    rc |= run("pytest", [PYTHON, "-m", "pytest", "--cov=backend", "--cov-report=term"])
    return rc


def full() -> int:
    rc = task()
    if rc:
        return rc
    rc |= run("bandit", [PYTHON, "-m", "bandit", "-r", "backend", "--severity-level", "high", "-q"])
    rc |= run("pip-audit", [PYTHON, "-m", "pip_audit", "-r", "requirements.txt"])
    return rc


def main() -> int:
    mode = (sys.argv[1] if len(sys.argv) > 1 else "fast").lower()
    if mode == "fast":
        return fast()
    if mode == "task":
        return task()
    if mode == "full":
        return full()
    print(f"Unknown mode: {mode}. Use fast|task|full.")
    return 2


if __name__ == "__main__":
    sys.exit(main())