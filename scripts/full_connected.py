"""Launch the shipped Personal runtime using a sealed seed and user-local configuration."""
import argparse
from contextlib import closing
from hashlib import file_digest
from pathlib import Path
import json
import os
import shutil
import socket
import sqlite3
import tempfile
from threading import Thread
import time
from urllib.request import build_opener, ProxyHandler
import webbrowser

from dotenv import dotenv_values

SOURCE = Path(__file__).resolve().parents[1]
REST = ("SSI_API_KEY", "SSI_API_SECRET")
STREAM = ("SSI_WS_API_KEY", "SSI_WS_API_SECRET")
SETTINGS = {"F0_EOD_LIVE_APPROVED", "F0_EOD_DAILY_HTTP_BUDGET", "F0_EOD_BACKLOG_HTTP_BUDGET",
            "AI_MENTOR_ENABLED", "AI_EXTERNAL_DATA_ALLOWED", "GEMINI_FREE_TIER_VERIFIED", "GEMINI_API_KEY"}
PREFIXES = ("F0_MENTOR_", "F0_EOD_", "SSI_", "AI_", "GEMINI_")


def product_home():
    return Path(os.environ["LOCALAPPDATA"]).resolve() / "F0-Mentor-Full-Connected"


def digest(path):
    with path.open("rb") as stream:
        return file_digest(stream, "sha256").hexdigest()


def verify(root):
    manifest = json.loads((root / "seed_manifest.json").read_bytes())
    expected = {"history/academic_full.sqlite3", "history/manifest.json", "historical_ticks.sqlite3",
                "stt14_final_v2/ACTIVE_REVIEW_REVISION.json",
                "stt14_final_v2_abt_review/analytical.sqlite3",
                "stt14_final_v2_abt_review/FINAL_DATA_MANIFEST_V2_ABT.json"}
    if (manifest["schema"] != 1 or set(manifest["files"]) != expected
            or any(digest(root / name) != value for name, value in manifest["files"].items())):
        raise ValueError("Invalid Full Connected data seed or snapshot checksum")
    return manifest


def initialize(home, bundle_seed):
    root = home / "runtime"
    if root.exists():
        return root, verify(root)
    manifest = verify(bundle_seed)
    with tempfile.TemporaryDirectory(prefix="seed-", dir=home) as workspace:
        prepared = Path(workspace) / "runtime"
        shutil.copytree(bundle_seed, prepared)
        verify(prepared)
        from data_acquisition_v4.topic14_automatic import schema as eod_schema
        # Imported trades retain their dates, payloads and lineage. The connection and attempts start empty.
        from data_acquisition_v4.topic14_live import schema
        with closing(sqlite3.connect(prepared / "stt14_final_v2/incremental.sqlite3")) as overlay:
            eod_schema(overlay)
        ticks = prepared / "historical_ticks.sqlite3"
        with closing(sqlite3.connect((prepared / "stt14_final_v2/live.sqlite3").as_uri(), uri=True)) as live:
            schema(live)
            live.execute("ATTACH DATABASE ? AS seed", (ticks.as_uri() + "?mode=ro&immutable=1",))
            with live:
                live.execute("INSERT INTO ticks SELECT * FROM seed.ticks")
        try:
            prepared.rename(root)
        except FileExistsError:
            verify(root)
    return root, manifest


def placeholder(value):
    normalized = value.strip().upper()
    return normalized.startswith(("YOUR_", "REPLACE_", "<")) or normalized in {
        "CHANGEME", "CONSUMERID", "CONSUMERSECRET", "API_KEY", "API_SECRET"
    }


def credential_status(values, keys, file_status):
    if file_status != "LOADED":
        return file_status
    entries = [(values.get(key) or "").strip() for key in keys]
    if any(placeholder(value) for value in entries):
        return "PLACEHOLDER"
    return "CONFIGURED" if all(entries) else "MISSING_FIELDS"


def configure(home):
    env_path = home / "config" / ".env"
    env_path.parent.mkdir(parents=True, exist_ok=True)
    values = {}
    file_status = "MISSING_ENV"
    if env_path.is_file():
        try:
            values = dotenv_values(env_path, interpolate=False, encoding="utf-8-sig")
            file_status = "LOADED" if not set(values).difference((*REST, *STREAM, *SETTINGS)) else "INVALID_ENV"
        except (OSError, UnicodeError):
            file_status = "INVALID_ENV"
    elif env_path.with_name(".env.txt").is_file():
        file_status = "MISNAMED_ENV"
    elif env_path.exists():
        file_status = "INVALID_ENV"
    for key in tuple(os.environ):
        if key.upper().startswith(PREFIXES):
            os.environ.pop(key)
    os.environ.pop("PYTHONPATH", None)
    os.environ["PYTHONNOUSERSITE"] = "1"
    rest_status = credential_status(values, REST, file_status)
    stream_status = credential_status(values, STREAM, file_status)
    if (rest_status == stream_status == "CONFIGURED"
            and values[REST[0]].strip() == values[STREAM[0]].strip()):
        stream_status = "DUPLICATE_REST_ID"
    rest, stream = rest_status == "CONFIGURED", stream_status == "CONFIGURED"
    if file_status == "LOADED":
        os.environ.update({key: values[key] or "" for key in SETTINGS.intersection(values)})
    for enabled, keys in ((rest, REST), (stream, STREAM)):
        os.environ.update({key: values[key].strip() if enabled else "" for key in keys})
    os.environ.setdefault("AI_MENTOR_ENABLED", "false")
    os.environ.setdefault("AI_EXTERNAL_DATA_ALLOWED", "false")
    os.environ.update(F0_MENTOR_MODE="personal", F0_MENTOR_DISTRIBUTION="full-connected",
                      F0_MENTOR_ENV_FILE=str(env_path) if file_status == "LOADED" else "",
                      F0_MENTOR_ENABLE_OPERATIONS="1" if rest or stream else "0",
                      F0_MENTOR_ENV_STATUS=file_status, F0_MENTOR_REST_STATUS=rest_status,
                      F0_MENTOR_STREAM_STATUS=stream_status,
                      F0_MENTOR_REST_AVAILABLE="1" if rest else "0",
                      F0_MENTOR_STREAM_AVAILABLE="1" if stream else "0",
                      F0_MENTOR_MENTOR_STATE=str(home / "mentor" / "gemini.sqlite3"),
                      F0_MENTOR_DATA_ROOT=str(home / "runtime"), F0_MENTOR_HISTORY_CACHE=str(home / "runtime/history"))
    return file_status == "LOADED", rest, stream


def open_when_ready(url):
    opener = build_opener(ProxyHandler({}))
    for _ in range(60):
        try:
            with opener.open(url + "/_stcore/health", timeout=1) as health:
                if health.read().strip() == b"ok":
                    webbrowser.open(url)
                    return
        except OSError:
            time.sleep(1)


def first_port():
    for port in range(8501, 8521):
        with socket.socket() as candidate:
            try:
                candidate.bind(("127.0.0.1", port))
                return port
            except OSError:
                continue
    raise OSError("No available localhost port in 8501-8520")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("app", "check", "scheduled", "eod", "live"))
    parser.add_argument("--no-browser", action="store_true")
    parser.add_argument("--symbols", default="FPT,HPG")
    args = parser.parse_args()
    try:
        home = product_home()
        loaded, rest, stream = configure(home)
        root, manifest = initialize(home, SOURCE.parent / "data-seed")
        from data_acquisition_v4 import topic14_launcher as launcher
        from mvp import refined_store as store
        snapshot = store.load_snapshot()
        if (root != store.freeze.OUT.parent or not store.snapshot_database(snapshot).is_relative_to(root)
                or len(snapshot.symbols) != manifest["symbols"] or snapshot.cutoff != manifest["end"]):
            raise ValueError("Personal runtime did not resolve the Full Connected seed")
        print(json.dumps({
            "external_env_loaded": loaded, "rest_credentials_configured": rest,
            "websocket_credentials_configured": stream, "manual_eod_approved": os.getenv("F0_EOD_LIVE_APPROVED") == "1",
            "env_status": os.getenv("F0_MENTOR_ENV_STATUS"), "rest_status": os.getenv("F0_MENTOR_REST_STATUS"),
            "websocket_status": os.getenv("F0_MENTOR_STREAM_STATUS"),
            "revision": snapshot.version, "symbols": len(snapshot.symbols), "base_cutoff": snapshot.cutoff,
            "published_cutoff": store.last_eod(snapshot),
        }), flush=True)
        if args.action == "check":
            return 0
        if args.action == "app":
            for label, available in (("REST DATA (EOD)", rest), ("WebSocket DATA (Realtime)", stream)):
                if not available:
                    print(f"Chua cau hinh SSI {label}. Chay CONFIGURE_SSI.bat, luu roi mo lai START_FULL.bat.")
            if rest or stream:
                print("Cau hinh da doc. SSI chi xac thuc khi gui yeu cau.")
        if args.action == "live":
            if not stream:
                print("SSI WebSocket DATA is unavailable until both WebSocket credentials are configured.")
                return 1
            print(json.dumps(launcher.run_live(args.symbols.split(","), seconds=90), ensure_ascii=True))
            return 0
        if args.action in {"eod", "scheduled"}:
            if not rest:
                print("EOD is unavailable until both SSI REST DATA credentials are configured.")
                return 1
            outcome = launcher.log_update("all", "scheduled" if args.action == "scheduled" else "manual", None)
            print(json.dumps(outcome, ensure_ascii=True))
            return int(outcome["state"] in {"FAILED", "LIVE_APPROVAL_REQUIRED"})
        port = first_port()
        url = f"http://127.0.0.1:{port}"
        print(f"Dashboard: {url}", flush=True)
        if not args.no_browser:
            Thread(target=open_when_ready, args=(url,), daemon=True).start()
        return launcher.serve(False, False, True, "personal", port)
    except (KeyError, OSError, TypeError, ValueError, sqlite3.Error):
        # Do not echo the external .env content or SSI responses on startup failure.
        parser.exit(1, "Full Connected could not start. Check the extracted data seed, local runtime and external .env.\n")


if __name__ == "__main__":
    raise SystemExit(main())
