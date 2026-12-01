"""Launch STT 14 V2 and explicit EOD or receive-only SSI DATA operations."""
import argparse
from contextlib import closing
from datetime import datetime
from tempfile import TemporaryDirectory
import json
import logging
from logging.handlers import RotatingFileHandler
import os
import sqlite3
import subprocess
import sys

from data_acquisition_v4.runtime_paths import SOURCE, data_root, environment_file, require_operations

def tick_count(path):
    if not path.is_file():
        return 0
    try:
        with closing(sqlite3.connect(path.as_uri()+"?mode=ro",uri=True,timeout=2)) as db:
            return db.execute("SELECT count(*) FROM ticks").fetchone()[0]
    except sqlite3.Error:
        return 0


def run_live(symbols,seconds=120,*, stop=None, benchmarks=False, summary=False, diagnostic=False):
    require_operations()
    from data_acquisition_v4 import topic14_automatic as eod, topic14_live as live, topic14_refinement as freeze
    from mvp import refined_store as store

    now=datetime.now(live.VN)
    if eod.calendar_state(now.date())!="HOSE_EXPECTED_SESSION" or not live.trading_hours(now):
        return {"state":"LIVE_ACCEPTANCE_PENDING","reason":"OUTSIDE_CONFIRMED_CALENDAR_WINDOW","new_ticks":0}
    snapshot=store.load_snapshot()
    before=tick_count(store.LIVE)
    result=live.run(symbols,None,seconds,environment_file(),summary,
        snapshot=snapshot,lane=freeze.OUT,db_path=store.LIVE,stop=stop,benchmarks=benchmarks,diagnostic=diagnostic)
    after=tick_count(store.LIVE)
    receipt={**result,"dataset_version":snapshot.version,"checkpoint":store.LIVE.name,"started_at":now.isoformat(),
             "new_ticks":max(0,after-before),"symbols":symbols,
             "transport":"SSI_FASTCONNECT_V3_DATA","price_unit":"VND_ON_TRADE_TOPIC_ONLY"}
    if after>before:
        freeze.atomic_json(freeze.OUT/"LIVE_TICK_RECEIPT.json",receipt)
    if diagnostic:
        freeze.atomic_json(freeze.OUT/"REALTIME_DIAGNOSTIC_LATEST.json",receipt)
        if result["diagnostic"]["persisted_by_symbol"]:
            freeze.atomic_json(freeze.OUT/"REALTIME_LIVE_RECEIPT.json",receipt)
    return receipt


def request_price(symbol,snapshot):
    require_operations()
    if os.getenv("F0_MENTOR_DISTRIBUTION") == "full-connected" and os.getenv("F0_MENTOR_STREAM_AVAILABLE") != "1":
        return "SERVICE_UNAVAILABLE"
    from data_acquisition_v4 import campaign, topic14_automatic as eod, topic14_live as live, topic14_refinement as freeze
    from mvp import refined_store as store

    now=datetime.now(live.VN)
    if eod.calendar_state(now.date())!="HOSE_EXPECTED_SESSION" or not live.trading_hours(now):
        return "OUTSIDE_MARKET_HOURS"
    if symbol not in snapshot.symbols:
        return "SERVICE_UNAVAILABLE"
    try:
        seconds=int(os.getenv("F0_MENTOR_LIVE_TIMEOUT_SECONDS","15"))
        cooldown=int(os.getenv("F0_MENTOR_LIVE_COOLDOWN_SECONDS","5"))
        if not 1<=seconds<=60 or not 1<=cooldown<=120:
            return "SERVICE_UNAVAILABLE"
        result=live.run([symbol],None,seconds,environment_file(),snapshot=snapshot,
                        lane=freeze.OUT,db_path=store.LIVE,benchmarks=False,on_demand=True,cooldown=cooldown)
        return result["state"]
    except (OSError,ValueError,sqlite3.Error,campaign.RequestError) as exc:
        return "BUSY" if isinstance(exc,campaign.RequestError) and "Another worker" in str(exc) else "SERVICE_UNAVAILABLE"


def serve(with_live,benchmarks,headless,mode="academic",port=None):
    if mode == "personal":
        data_root(required=True)
    env={**os.environ,"F0_MENTOR_MODE":mode,"PYTHONDONTWRITEBYTECODE":"1",
         "STREAMLIT_BROWSER_GATHER_USAGE_STATS":"false"}
    if with_live or benchmarks:
        print("Realtime app uses the price button. Use the live command for a diagnostic.",file=sys.stderr)
    cmd=[sys.executable,"-m","streamlit","run","streamlit_topic14.py","--server.address","127.0.0.1"]
    if headless:
        cmd.extend(("--server.headless","true"))
    if port is not None:
        cmd.append(f"--server.port={port}")
    try:
        if mode=="academic":
            with TemporaryDirectory(prefix="f0_mentor_academic_") as directory:
                for key in ("F0_MENTOR_DATA_ROOT", "F0_MENTOR_ENV_FILE", "F0_MENTOR_MENTOR_STATE"):
                    env.pop(key, None)
                env.update(F0_MENTOR_ACADEMIC_DIR=directory,F0_MENTOR_ENABLE_OPERATIONS="0",AI_MENTOR_ENABLED="false",
                           AI_EXTERNAL_DATA_ALLOWED="false",AI_FREE_ONLY="true")
                fixture = [sys.executable, "-B", "-c",
                           "import os; from mvp.academic_fixture import build; build(os.environ['F0_MENTOR_ACADEMIC_DIR'])"]
                subprocess.run(fixture, env=env, cwd=SOURCE, check=True)
                return subprocess.call(cmd,env=env,cwd=SOURCE)
        return subprocess.call(cmd,env=env,cwd=SOURCE)
    except KeyboardInterrupt:
        return 130


def request_eod():
    require_operations()
    if os.getenv("F0_MENTOR_DISTRIBUTION") == "full-connected":
        if os.getenv("F0_MENTOR_REST_AVAILABLE") != "1":
            return "Chưa khai báo đủ thông tin SSI REST DATA."
        if os.getenv("F0_EOD_LIVE_APPROVED") != "1":
            return "EOD chưa được cấp quyền. Đặt F0_EOD_LIVE_APPROVED=1 trong tệp .env riêng và khởi động lại."
    from data_acquisition_v4 import campaign, topic14_refinement as freeze

    try:
        with campaign.worker_lock("incremental.lock",False,lane=freeze.OUT):
            pass
        subprocess.Popen([sys.executable,"-B","-m","data_acquisition_v4.topic14_launcher","eod","--scope","all"],
                         cwd=SOURCE,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,
                         creationflags=getattr(subprocess,"CREATE_NO_WINDOW",0))
    except (OSError,campaign.RequestError):
        return "Tác vụ EOD đang bận hoặc chưa khả dụng."
    return "Đã gửi yêu cầu tới pipeline EOD. Xem trạng thái sau khi chạy."


def log_update(scope,source,attempts):
    require_operations()
    from data_acquisition_v4 import campaign, topic14_automatic as eod, topic14_refinement as freeze

    logger=logging.getLogger("f0_stt14_eod")
    logger.setLevel(logging.INFO)
    handler=RotatingFileHandler(freeze.OUT/"eod_automation.log",maxBytes=256*1024,backupCount=4,encoding="utf-8")
    logger.addHandler(handler)
    try:
        result=eod.run(live=True,scope=scope,attempts=attempts,source=source)
        event=dict(source=source,started=result.get("attempted_at"),state=result["status"],attempts=result.get("attempts"),
                   latest=result.get("latest_completed_session"),error=result.get("error"),
                   authorization=result.get("authorization"),maintenance=result.get("maintenance"),
                   maintenance_attempts=result.get("maintenance_attempts",0))
        logger.info(json.dumps(event,ensure_ascii=True))
        return event
    except (OSError,ValueError,sqlite3.Error,campaign.RequestError) as exc:
        event={"source":source,"state":"FAILED","error":eod.safe_error(exc)}
        logger.info(json.dumps(event))
        return event
    finally:
        logger.removeHandler(handler)
        handler.close()


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    choices=parser.add_subparsers(dest="action",required=True)
    app=choices.add_parser("app")
    app.add_argument("--live",action="store_true")
    app.add_argument("--benchmarks",action="store_true")
    app.add_argument("--headless",action="store_true")
    app.add_argument("--mode",choices=("personal","academic"),default="academic")
    app.add_argument("--port",type=int)
    probe=choices.add_parser("live")
    probe.add_argument("--symbols",default="FPT,HPG")
    probe.add_argument("--seconds",type=int,default=120)
    probe.add_argument("--benchmarks",action="store_true")
    probe.add_argument("--index-summary",action="store_true")
    probe.add_argument("--diagnostic",action="store_true")
    update=choices.add_parser("eod")
    update.add_argument("--scope",choices=("core","all"),default="core")
    update.add_argument("--source",choices=("manual","scheduled"),default="manual")
    update.add_argument("--attempts",type=int,default=None,help="Compatibility hint only; SSI quota controls stopping")
    args=parser.parse_args()
    try:
        if args.action=="app":
            return serve(args.live,args.benchmarks,args.headless,args.mode,args.port)
        os.environ.setdefault("F0_MENTOR_MODE","personal")
        require_operations()
    except ValueError as error:
        parser.error(str(error))
    if args.action=="live":
        result=run_live(args.symbols.split(","),args.seconds,benchmarks=args.benchmarks,summary=args.index_summary,
                        diagnostic=args.diagnostic)
    else:
        result=log_update(args.scope,args.source,args.attempts)
    print(json.dumps(result,ensure_ascii=True),flush=True)
    return int(result.get("state")=="FAILED")


if __name__=="__main__":
    raise SystemExit(main())
