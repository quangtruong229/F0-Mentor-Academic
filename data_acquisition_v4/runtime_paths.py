"""Resolve the explicitly configured Personal data and credential locations."""
import os
from pathlib import Path

SOURCE = Path(__file__).resolve().parents[1]


def configured_path(name, default=None):
    value = os.environ.get(name)
    if not value:
        return default
    path = Path(value).expanduser()
    if not path.is_absolute():
        raise ValueError(f"{name} requires an absolute path")
    path = path.resolve()
    if path.is_relative_to(SOURCE):
        raise ValueError(f"{name} must be outside the source tree")
    return path


def data_root(required=False):
    path = configured_path("F0_MENTOR_DATA_ROOT")
    if required and (path is None or not path.is_dir()):
        raise ValueError("Personal requires F0_MENTOR_DATA_ROOT pointing to an existing data directory")
    return path


def environment_file():
    return configured_path("F0_MENTOR_ENV_FILE")


def load_personal_environment():
    path = environment_file()
    if path is not None:
        from dotenv import load_dotenv
        load_dotenv(path)


def operations_enabled():
    return (os.environ.get("F0_MENTOR_MODE") == "personal"
            and data_root() is not None
            and os.environ.get("F0_MENTOR_ENABLE_OPERATIONS") == "1")


def require_operations():
    data_root(required=True)
    if not operations_enabled():
        raise ValueError("Personal SSI operations require F0_MENTOR_ENABLE_OPERATIONS=1")
