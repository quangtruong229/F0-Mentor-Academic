"""Check and repair the pinned packages in the Windows Academic venv."""
from importlib import metadata
from pathlib import Path
import re
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
LOCK = ROOT / "requirements.txt"
SMOKE = """
from importlib import import_module

for module in (
    'streamlit', 'plotly.graph_objects', 'numpy', 'pandas', 'requests',
    'dotenv', 'websockets.sync.client', 'authlib', 'pyarrow', 'altair', 'tzdata',
):
    import_module(module)

from zoneinfo import ZoneInfo
ZoneInfo('Asia/Ho_Chi_Minh')
from streamlit.web import cli
"""


def pins():
    return dict(
        line.split("==", 1)
        for line in LOCK.read_text(encoding="utf-8").splitlines()
        if line and not line.startswith("#")
    )


def needs_install(packages):
    pending = []
    for package, expected in packages.items():
        try:
            found = metadata.version(package)
        except metadata.PackageNotFoundError:
            found = "missing"
        if found != expected:
            pending.append(f"{package} ({found}, expected {expected})")
    return pending


def python(*args, quiet=False):
    return subprocess.run(
        [sys.executable, "-I", "-X", "utf8", "-B", *args],
        stdout=subprocess.DEVNULL if quiet else None,
        stderr=subprocess.DEVNULL if quiet else None,
        check=False,
    ).returncode == 0


def health():
    return python("-m", "pip", "--disable-pip-version-check", "check") and python("-c", SMOKE)


def install(*flags):
    return python(
        "-m", "pip", "--disable-pip-version-check", "install", "--no-deps",
        "--no-compile", "--retries", "2", "--timeout", "12", *flags, "-r", str(LOCK),
    )


def main():
    if sys.version_info[:2] != (3, 12) or Path(sys.prefix).resolve() != (ROOT / ".venv").resolve():
        raise RuntimeError("Use the product's Python 3.12 .venv.")
    packages = pins()
    if not packages or any(not re.fullmatch(r"[\w.-]+", name) or not version for name, version in packages.items()):
        raise RuntimeError("The pinned requirements file is invalid.")
    pending = needs_install(packages)
    if not pending and health():
        print(f"Dependency check PASS: {len(packages)} pinned packages. No download.", flush=True)
        return

    if not python("-m", "pip", "--version", quiet=True) and not python("-m", "ensurepip", "--upgrade"):
        raise RuntimeError("Could not restore pip in the product environment.")
    print("Installing or repairing pinned packages. Internet might be required.", flush=True)
    if pending:
        print("Missing or mismatched: " + ", ".join(pending), flush=True)
        if not install():
            raise RuntimeError("Could not install pinned packages. Check Internet and disk space.")
    if not pending or not health():
        print("Repairing unreadable or inconsistent packages at their pinned versions.", flush=True)
        if not install("--force-reinstall") or not health():
            raise RuntimeError("Dependency recovery failed. Check Internet and use INSTALL_REQUIREMENTS.bat again.")
    if needs_install(packages):
        raise RuntimeError("Installed package versions differ from requirements.txt.")
    print(f"Dependency check PASS after install or repair: {len(packages)} pinned packages.", flush=True)


if __name__ == "__main__":
    try:
        main()
    except (OSError, RuntimeError, ValueError) as error:
        print(f"ERROR: {error}", file=sys.stderr, flush=True)
        sys.exit(1)
