"""Separate Academic Online UI authorization and bounded DATA-only worker."""
from contextlib import contextmanager
import json
import os
from subprocess import DEVNULL, PIPE, TimeoutExpired, run
import sys
from time import time

from data_acquisition_v4.runtime_paths import configured_path

ROLES={"OWNER", "LECTURER", "LECTURER_LIVE"}


def online():
    return os.environ.get("F0_MENTOR_ACADEMIC_ONLINE")=="1"


def role(user, grants, now=None):
    """Match the signed OIDC issuer and subject, and re-read grants before each request."""
    now=time() if now is None else now
    issuer,subject,expiry=user.get("iss"),user.get("sub"),user.get("exp")
    if not isinstance(issuer,str) or not isinstance(subject,str) or type(expiry) not in (int,float) or not now<expiry:
        return None
    for grant in grants:
        if grant.get("issuer")==issuer and grant.get("subject")==subject and grant.get("role") in ROLES:
            return grant["role"]
    return None


def current_role():
    import streamlit as st

    if not st.user.is_logged_in:
        return None
    try:
        path=configured_path("F0_MENTOR_ONLINE_GRANTS")
        grants=json.loads(path.read_bytes()) if path else st.secrets.get("academic",{}).get("grants",[])
        return role(st.user,grants)
    except (OSError,ValueError,AttributeError,TypeError):
        return None


def lane():
    path=configured_path("F0_MENTOR_ONLINE_LIVE_DIR")
    if path is None or not path.is_dir() or not (path/"ACADEMIC_ONLINE_LANE").is_file():
        return None
    return path


def can_read_live():
    return online() and lane() is not None and current_role() in ROLES


def can_request():
    return (online() and lane() is not None
            and os.getenv("F0_MENTOR_ONLINE_DATA_ENABLED")=="1"
            and current_role() in {"OWNER","LECTURER_LIVE"})


def request_quote(symbol,snapshot):
    from datetime import datetime
    from data_acquisition_v4.topic14_automatic import calendar_state
    from data_acquisition_v4.topic14_live import VN,trading_hours

    if not can_request() or symbol not in snapshot.symbols:
        return "ACCESS_DENIED"
    now=datetime.now(VN)
    if calendar_state(now.date())!="HOSE_EXPECTED_SESSION" or not trading_hours(now):
        return "OUTSIDE_MARKET_HOURS"
    try:
        result=run([sys.executable,"-B","-m","mvp.academic_online",symbol],stdin=DEVNULL,
                   stdout=PIPE,stderr=DEVNULL,timeout=42,check=False,text=True)
    except (OSError,TimeoutExpired):
        return "SERVICE_UNAVAILABLE"
    value=result.stdout.strip()
    labels={"TICK_PERSISTED","BUSY","COOLDOWN","NO_VERIFIED_TICK","RATE_LIMITED",
            "OUTSIDE_MARKET_HOURS","SERVICE_UNAVAILABLE","ACCESS_DENIED"}
    return value if result.returncode==0 and value in labels else "SERVICE_UNAVAILABLE"


@contextmanager
def online_lock(name, wait, *, lane):
    from data_acquisition_v4.campaign import worker_lock, RequestError

    if os.name=="nt":
        with worker_lock(name,wait,lane=lane):
            yield
        return
    import fcntl

    with (lane/name).open("a+b") as lock:
        try:
            fcntl.flock(lock,fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError as exc:
            raise RequestError("Another worker owns this Academic lane") from exc
        yield


def worker(symbol):
    from datetime import datetime
    from data_acquisition_v4 import campaign,topic14_live
    from data_acquisition_v4.topic14_automatic import calendar_state
    from mvp.refined_store import load_snapshot

    path=lane()
    if not online() or os.getenv("F0_MENTOR_ONLINE_DATA_ENABLED")!="1" or not path:
        return "ACCESS_DENIED"
    now=datetime.now(topic14_live.VN)
    if calendar_state(now.date())!="HOSE_EXPECTED_SESSION" or not topic14_live.trading_hours(now):
        return "OUTSIDE_MARKET_HOURS"
    snapshot=load_snapshot()
    if symbol not in snapshot.symbols:
        return "ACCESS_DENIED"
    os.environ.update(F0_MENTOR_MODE="personal",F0_MENTOR_DATA_ROOT=str(path),F0_MENTOR_ENABLE_OPERATIONS="1")
    try:
        env=configured_path("F0_MENTOR_ONLINE_SSI_ENV")
        result=topic14_live.run([symbol],None,15,env,snapshot=snapshot,lane=path,
                                 db_path=path/"academic_quotes.sqlite3",benchmarks=False,on_demand=True,cooldown=10,lock_factory=online_lock,rate_limit_cooldown=120)
        return result["state"]
    except campaign.RequestError:
        return "BUSY"
    except (OSError,ValueError):
        return "SERVICE_UNAVAILABLE"


if __name__=="__main__":
    print(worker(sys.argv[1]))
