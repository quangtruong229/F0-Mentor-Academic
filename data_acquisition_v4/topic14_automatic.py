"""Bounded SSI EOD discovery, evidence receipts and versioned V2 publication."""
import argparse
from collections import Counter, deque
from contextlib import closing
from datetime import date, datetime, time, timedelta, timezone
import json
import os
import sqlite3
import subprocess
from time import monotonic
from urllib.parse import urlsplit

import requests
from data_acquisition_v4.runtime_paths import load_personal_environment, require_operations

from data_acquisition_v4 import campaign, hose_audit as audit, hose_pilot, topic14_eod as transport, topic14_refinement as freeze
from mvp import final_analysis as indicators, refined_analysis as engine, refined_store as store

VN=transport.VN
CORE=("ACB","FPT","HPG","MSN","VHM")
CALENDAR_SOURCE="https://www.hsx.vn/vi/tin-tuc/hose-thong-bao-lich-nghi-giao-dich-nam-2026/2437411"
CALENDAR_YEAR=2026
HOLIDAYS={(1,1),(1,2),*( (2,d) for d in range(16,21)),(4,27),(4,30),(5,1),(8,31),(9,1),(9,2)}
SUPPLEMENTAL_CLOSURES={
    date(2026,11,24):"https://vsdc.vn/vi/ad1/202680",  # HOSE notice 2215/TB-SGDHCM
}
CHECK_AFTER=time(16)
RUN_BUDGET=None
MIN_COVERAGE=.89
CONFIRMED_STOCK_STATES={"SUSPENDED_CONFIRMED","NO_TRADE_CONFIRMED"}
TERMINAL_STATES={"VALIDATED","STATUS_CONFLICT",*CONFIRMED_STOCK_STATES}


ROUTINE_TASK="F0Mentor-STT14-EOD-V2"
ROUTINE_POLICY="stt14-sequential-eod-v2"
CONNECTED_TASK="F0Mentor-Full-Connected-EOD"


def routine_task():
    return CONNECTED_TASK if os.getenv("F0_MENTOR_DISTRIBUTION")=="full-connected" else ROUTINE_TASK


def routine_principal():
    if os.name!="nt":
        return None
    import ctypes
    from ctypes import wintypes

    name=ctypes.create_unicode_buffer(512)
    size=wintypes.DWORD(len(name))
    return name.value if ctypes.windll.secur32.GetUserNameExW(2,name,ctypes.byref(size)) else None


def routine_approval_path():
    if os.name!="nt":
        return None
    import ctypes
    from pathlib import Path

    folder=ctypes.create_unicode_buffer(32768)
    if ctypes.windll.shell32.SHGetFolderPathW(None,28,None,0,folder)!=0:
        return None
    connected=routine_task()==CONNECTED_TASK
    directory=Path(folder.value)/"F0-Mentor-Full-Connected"/"config" if connected else Path(folder.value)/"F0-Mentor-EOD"
    path=directory/"EOD_ROUTINE_AUTHORIZATION.json"
    if not path.is_file():
        return None
    check=freeze.v1.ROOT/"scripts"/"topic14_routine_lane.ps1"
    arguments=["powershell.exe","-NoProfile","-NonInteractive","-ExecutionPolicy","Bypass","-File",str(check),"-Action","Verify"]
    if connected:
        arguments.append("-FullConnected")
    result=subprocess.run(arguments,
                          capture_output=True,timeout=20,check=False,creationflags=getattr(subprocess,"CREATE_NO_WINDOW",0))
    return path if result.returncode==0 else None


def live_authorization(snapshot, source, scope, audit_day, now):
    """Use owner-managed local configuration for routine scheduled operation."""
    if source=="manual" and os.environ.get("F0_EOD_LIVE_APPROVED")=="1":
        return {"mode":"ONE_TIME_MANUAL"}
    if source!="scheduled" or scope!="all" or audit_day:
        return None
    try:
        path=routine_approval_path()
        if path is None:
            return None
        approval=json.loads(path.read_bytes())
        if (approval["enabled"] is not True or approval["task"]!=routine_task()
                or approval["policy"]!=ROUTINE_POLICY or approval["revision"]!=snapshot.version
                or any(not isinstance(approval[key],str) or not approval[key].strip()
                       for key in ("approved_by","approval_id"))):
            return None
        principal=routine_principal()
        if not principal or approval["principal"].casefold()!=principal.casefold():
            return None
        approved_at=datetime.fromisoformat(approval["approved_at"])
        if approved_at.utcoffset() is None or approved_at>now:
            return None
    except (AttributeError,OSError,ValueError,KeyError,TypeError,subprocess.SubprocessError):
        return None
    return {"mode":"ROUTINE_SCHEDULED","approval_id":approval["approval_id"],"task":routine_task(),
            "maintenance":approval.get("maintenance") is True}


class BudgetExhausted(campaign.RequestError):
    pass


def policy_number(name, default):
    value=int(os.environ.get(name,str(default)))
    if value<0:
        raise ValueError(f"Invalid {name}")
    return value


def retry_minutes():
    delays=tuple(int(part) for part in os.environ.get("F0_EOD_RETRY_MINUTES","15,60,360").split(","))
    if len(delays)!=3 or not 0<delays[0]<=delays[1]<=delays[2]:
        raise ValueError("Invalid F0_EOD_RETRY_MINUTES")
    return delays


def ledger_counts(db, now):
    new_day=now.astimezone(VN).date().isoformat()
    since=now.astimezone(VN).replace(hour=0,minute=0,second=0,microsecond=0).astimezone(timezone.utc).isoformat()
    if not existence(db,"pilot_http"):
        return 0,0
    rows=db.execute("SELECT endpoint,query FROM pilot_http WHERE started_utc>=?",(since,)).fetchall()
    backlog=0
    for endpoint,query in rows:
        if endpoint=="auth/token":
            continue
        args=json.loads(query or "null") or {}
        backlog+=args.get("from","").replace("/","-")[:10]!=new_day
    return len(rows),backlog


class IncrementalTransport(hose_pilot.PilotTransport):
    """Share the allowlist, process budget and HTTP ledger for this EOD worker."""
    def __init__(self,*args,**kwargs):
        super().__init__(*args,**kwargs)
    def request(self, method, url, **options):
        if getattr(self,"daily_budget",0) or getattr(self,"backlog_budget",0):
            current=datetime.now(VN)
            total,backlog=ledger_counts(self.db,current)
            if self.daily_budget and total>=self.daily_budget:
                raise BudgetExhausted("daily HTTP budget")
            if self.backlog_budget and self.backlog_job and method=="GET" and backlog>=self.backlog_budget:
                raise BudgetExhausted("backlog HTTP budget")
        options["timeout"]=(10,15)
        return super().request(method,url,**options)


def calendar_state(day):
    if day.year!=CALENDAR_YEAR:
        return "UNVERIFIED_YEAR"
    if day.weekday()>=5:
        return "WEEKEND"
    if day in SUPPLEMENTAL_CLOSURES or (day.month,day.day) in HOLIDAYS:
        return "MARKET_CLOSED"
    return "HOSE_EXPECTED_SESSION"


def candidates(cutoff, now):
    local=now.astimezone(VN)
    result=[]
    day=date.fromisoformat(cutoff)+timedelta(days=1)
    while day<=local.date():
        if calendar_state(day)=="HOSE_EXPECTED_SESSION" and (day<local.date() or local.time()>=CHECK_AFTER):
            result.append(day.isoformat())
        day+=timedelta(days=1)
    return result


def planned_days(wanted,incomplete,max_days,now):
    pool=sorted(set(incomplete[:max_days-1]+wanted[:max_days]))
    current=now.astimezone(VN).date().isoformat()
    if max_days>1 and current in wanted and current not in pool[:max_days]:
        return pool[:max_days-1]+[current]
    return pool[:max_days]


def schema(db):
    transport.schema(db)
    db.executescript("""CREATE TABLE IF NOT EXISTS auto_discovery (
        parent_version TEXT,date TEXT,symbol TEXT,endpoint TEXT,qualified TEXT,row_json TEXT,evidence TEXT,
        PRIMARY KEY(parent_version,date,symbol));
    CREATE TABLE IF NOT EXISTS auto_receipts (
        parent_version TEXT,date TEXT,receipt TEXT,PRIMARY KEY(parent_version,date));
    CREATE TABLE IF NOT EXISTS source_revisions (
        parent_version TEXT,date TEXT,symbol TEXT,observed_at TEXT,previous_digest TEXT,new_digest TEXT,state TEXT,
        PRIMARY KEY(parent_version,date,symbol,observed_at));
    CREATE TABLE IF NOT EXISTS eod_publication_revisions (
        id INTEGER PRIMARY KEY,parent_version TEXT,date TEXT,published_at TEXT,kind TEXT);""")


def item_query(endpoint,symbol,day):
    args={"symbol":symbol}
    if endpoint==transport.INDEX_ROUTE:
        args["timeFrame"]="1d"
    return args,transport.daily_query(endpoint,args,day)


def ordered_symbols(selected):
    return tuple(dict.fromkeys((*freeze.v1.INDEX,*(s for s in CORE if s in selected),*selected)))


def received(db, snapshot, day):
    return {s:(status,json.loads(row) if row else None,json.loads(proof)) for s,status,row,proof in db.execute("""
        SELECT symbol,qualified,row_json,evidence FROM auto_discovery WHERE parent_version=? AND date=?""",
        (store.discovery_version(snapshot),day))}


def confirmed_stock_status(snapshot, day):
    path=freeze.OUT/"EOD_TRADING_STATUS_EVIDENCE.json"
    if not path.is_file():
        return {}
    entries=json.loads(path.read_bytes())
    selected={}
    for entry in entries:
        if entry.get("dataset_version")!=snapshot.version or not entry["start"]<=day<=entry["end"]:
            continue
        start,end=date.fromisoformat(entry["start"]),date.fromisoformat(entry["end"])
        parsed=urlsplit(entry["evidence"])
        host=parsed.hostname or ""
        official=any(host==d or host.endswith("."+d) for d in transport.OFFICIAL)
        symbol,status=entry["symbol"],entry["status"]
        if (symbol not in snapshot.symbols or symbol in selected or status not in CONFIRMED_STOCK_STATES|{"MISSING_DATA"} or
            parsed.scheme!="https" or not official or start>end or status!="SUSPENDED_CONFIRMED" and start!=end):
            raise ValueError("Invalid or conflicting scoped stock-status evidence")
        required=("observed_at","verified_at","reason","source_sha256","reviewer","correction_history")
        if any(key not in entry for key in required):
            raise ValueError("Incomplete scoped stock-status evidence")
        for key in ("observed_at","verified_at"):
            if datetime.fromisoformat(entry[key]).utcoffset() is None:
                raise ValueError("Stock-status evidence timestamp requires timezone")
        if (len(entry["source_sha256"])!=64 or any(c not in "0123456789abcdef" for c in entry["source_sha256"])
                or not entry["reason"] or not entry["reviewer"] or not isinstance(entry["correction_history"],list)
                or datetime.fromisoformat(entry["verified_at"])<datetime.fromisoformat(entry["observed_at"])
                or status=="NO_TRADE_CONFIRMED" and entry.get("scope")!="MATCH_AND_NEGOTIATED"):
            raise ValueError("Invalid stock-status evidence metadata")
        selected[symbol]=(status,None,{**entry,"source_endpoint":"OFFICIAL_STOCK_STATUS"})
    return selected


def readiness(found, day, snapshot, attempted, observed_at):
    available={s for s,(status,_,_) in found.items() if status=="VALIDATED"}
    confirmed={s for s,(status,_,_) in found.items() if status in CONFIRMED_STOCK_STATES}
    covered=(available|confirmed).intersection(snapshot.symbols)
    core=sum(s in available and float(found[s][1][4])>0 for s in CORE if s in snapshot.symbols)
    core_required=min(4,len(set(CORE).intersection(snapshot.symbols)))
    benchmarks=set(freeze.v1.INDEX)<=available
    probed=set(snapshot.symbols)<=found.keys()
    coverage=len(covered)/len(snapshot.symbols)
    conflicts=sorted(s for s,(status,_,_) in found.items() if status=="STATUS_CONFLICT")
    ready=benchmarks and core>=core_required and probed and coverage>=MIN_COVERAGE and not conflicts
    status="EOD_CONFIRMED" if ready else "PARTIAL" if benchmarks and core>=core_required else "SSI_NOT_READY"
    metadata={s:{"validation":v[0],**v[2]} for s,v in found.items()}
    return dict(publication_policy=ROUTINE_POLICY,trading_date=day,exchange_calendar_status=calendar_state(date.fromisoformat(day)),
                calendar_source=CALENDAR_SOURCE,local_phase="AFTER_EOD_CHECK_WINDOW",queried_at=observed_at,
                session_completion_check={"dated_benchmarks":benchmarks,"active_core":core,"active_core_required":core_required,
                    "universe_scanned":probed,"coverage":coverage,"coverage_required":MIN_COVERAGE,
                    "stock_status_conflicts":conflicts},
                source_endpoints=[transport.INDEX_ROUTE,transport.SUMMARY],source_response_metadata=metadata,
                observed_data_date=day if benchmarks else None,failed_or_missing_symbols=sorted(set(snapshot.symbols)-covered),
                attempts=attempted,dataset_version=snapshot.version,validation_outcome=status,receipt_status=status)


def materialize(db,base,snapshot,day):
    """Build an evaluation day from the published prefix using the unchanged formula history."""
    generation=db.execute("SELECT max(id) FROM eod_publication_revisions WHERE parent_version=?",
                          (snapshot.version,)).fetchone()[0]
    base_calendar=[d for d, in base.execute("SELECT date FROM calendar ORDER BY date")]
    published=[d for d, in db.execute("SELECT date FROM eod_sessions WHERE parent_version=? AND date<=? ORDER BY date",
                                    (snapshot.version,day))]
    all_days=base_calendar+published
    next_day=date.fromisoformat(day)+timedelta(days=1)
    future=[(next_day+timedelta(days=i)).isoformat() for i in range(7)
            if calendar_state(next_day+timedelta(days=i))=="HOSE_EXPECTED_SESSION"]
    week_calendar=all_days+future
    prior=all_days[-2]
    benchmarks={}
    indices={}
    for ticker in freeze.v1.INDEX:
        series=dict(base.execute("SELECT date,close FROM indices WHERE symbol=?",(ticker,)))
        series.update((d,float(c)) for d,c in db.execute("""
            SELECT date,close FROM additions WHERE parent_version=? AND symbol=? AND kind='index' AND date<=?""",
            (snapshot.version,ticker,day)))
        benchmarks[ticker]=series
        indices[ticker]=dict(close=series[day],change=series[day]/series[prior]-1,
                              indicators=freeze.v1.index_indicators(series),atr=None)
    packets,movement=[],{}
    for symbol in snapshot.symbols:
        start,venue=base.execute("SELECT start,venue FROM symbols WHERE symbol=?",(symbol,)).fetchone()
        historical,states,repaired=freeze.symbol_data(base,symbol,snapshot.cutoff)
        later=db.execute("""SELECT date,open,high,low,close,volume,value FROM additions
                         WHERE parent_version=? AND symbol=? AND kind='stock' AND date<=? ORDER BY date""",
                         (snapshot.version,symbol,day)).fetchall()
        extra={row[0]:row for row in later}
        anomalies=dict(db.execute("SELECT date,status FROM eod_anomalies WHERE parent_version=? AND symbol=? AND date<=?",
                                  (snapshot.version,symbol,day)))
        for d in published:
            states[d]=("TRADED_VALID" if float(extra[d][5])>0 else "ZERO_VOLUME_VALID") if d in extra else anomalies.get(d,"MISSING_UNEXPLAINED")
        rows=historical+later
        frame=indicators.frame(row[:6] for row in rows)
        raw=freeze.v1.make_packet(symbol,frame,week_calendar,list(states.items()),day,snapshot.version,venue,start,benchmarks)
        raw["latest_close"]=float(rows[-1][4]) if rows else None
        raw["evaluation_session_status"]=states[day]
        raw["overlay_revision"]=f"{day}:{generation}"
        previous_jump=base.execute("SELECT date,prior,missing,change FROM jumps WHERE symbol=? ORDER BY date DESC LIMIT 1",(symbol,)).fetchone()
        if len(rows)>1 and rows[-1][0]>snapshot.cutoff:
            a,b=rows[-2:]
            change=float(b[4])/float(a[4])-1
            if abs(change)>=.30:
                previous_jump=(b[0],a[0],all_days.index(b[0])-all_days.index(a[0])-1,change)
        if previous_jump:
            raw["price_discontinuity"]=dict(zip(("date","previous","missing","change"),previous_jump))
            raw["limitations"].append("PRICE_DISCONTINUITY_OBSERVED")
        packet=store.with_data_quality(engine.add_evidence(raw,states,rows,all_days,repaired))
        if states[day]=="TRADED_VALID":
            prices={r[0]:float(r[4]) for r in rows}
            movement[symbol]=prices[day]/prices[prior]-1 if prior in prices else "INVALID_BASELINE"
        packets.append(packet)
        db.execute("INSERT INTO packet_records VALUES (?,?,?,?)",
                   (snapshot.version,symbol,day,json.dumps(packet,allow_nan=False,separators=(",",":"))))
    result=freeze.market(packets,day,indices,movement)
    db.execute("INSERT INTO market_records VALUES (?,?,?)",(snapshot.version,day,json.dumps(result,allow_nan=False)))


def publish(db,base,snapshot,day,found,receipt):
    if receipt["receipt_status"]!="EOD_CONFIRMED":
        raise ValueError("Cannot publish an unconfirmed session")
    keys=snapshot.version,day
    existing=db.execute("SELECT 1 FROM eod_sessions WHERE parent_version=? AND date=?",keys).fetchone()
    dirty=not existing
    with db:
        for symbol,(state,row,_) in found.items():
            if state=="VALIDATED":
                inserted=db.execute("INSERT OR IGNORE INTO additions VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                           (snapshot.version,symbol,day,"index" if symbol in freeze.v1.INDEX else "stock",*row)).rowcount
                if inserted:
                    dirty=True
                    db.execute("DELETE FROM eod_anomalies WHERE parent_version=? AND date=? AND symbol=?",(*keys,symbol))
            elif symbol in snapshot.symbols:
                normalized=(state if state in CONFIRMED_STOCK_STATES else
                            "INVALID_OHLCV" if state=="INVALID_RESPONSE" else "MISSING_UNEXPLAINED")
                if db.execute("SELECT 1 FROM additions WHERE parent_version=? AND date=? AND symbol=?",(*keys,symbol)).fetchone():
                    continue
                changed=db.execute("""INSERT INTO eod_anomalies VALUES (?,?,?,?)
                    ON CONFLICT(parent_version,symbol,date) DO UPDATE SET status=excluded.status
                    WHERE excluded.status IN ('SUSPENDED_CONFIRMED','NO_TRADE_CONFIRMED')
                    AND eod_anomalies.status NOT IN ('SUSPENDED_CONFIRMED','NO_TRADE_CONFIRMED')""",
                    (snapshot.version,symbol,day,normalized)).rowcount
                dirty=dirty or bool(changed)
        if not dirty:
            return False
        kind="SUPPLEMENT" if existing else "INITIAL"
        generation=db.execute("""INSERT INTO eod_publication_revisions(parent_version,date,published_at,kind)
           VALUES (?,?,?,?)""",(*keys,datetime.now(VN).isoformat(),kind)).lastrowid
        receipt.update(overlay_generation=generation,publication_kind=kind)
        db.execute("INSERT OR REPLACE INTO eod_sessions VALUES (?,?,?)",(*keys,campaign.encode(receipt)))
        db.execute("INSERT OR REPLACE INTO auto_receipts VALUES (?,?,?)",(*keys,campaign.encode(receipt)))
        affected=[d for d, in db.execute("SELECT date FROM eod_sessions WHERE parent_version=? AND date>=? ORDER BY date",keys)]
        for later in affected:
            for table in ("packet_records","market_records"):
                db.execute(f"DELETE FROM {table} WHERE parent_version=? AND date=?",(snapshot.version,later))
            materialize(db,base,snapshot,later)
    return True


def scoped_observations(db,snapshot,day):
    found=received(db,snapshot,day)
    for symbol,entry in confirmed_stock_status(snapshot,day).items():
        state,_,prior=found.get(symbol,(None,None,{}))
        if entry[0]=="MISSING_DATA":
            if state!="VALIDATED":
                proof={**prior,"status_evidence":entry[2]}
                if prior.get("reviewed_status_evidence")!=entry[2]["verified_at"]:
                    proof.pop("next_retry_at",None)
                found[symbol]=("MISSING_DATA",None,proof)
        elif state=="VALIDATED":
            found[symbol]=("STATUS_CONFLICT",None,{**entry[2],"ssi_response":found[symbol][2]})
        else:
            found[symbol]=entry
    return found


def complete(found,snapshot):
    return all(found.get(symbol,(None,))[0] in {"VALIDATED",*CONFIRMED_STOCK_STATES}
               for symbol in ordered_symbols(snapshot.symbols))


def published_dates(db,snapshot):
    return {d for d, in db.execute("SELECT date FROM eod_sessions WHERE parent_version=?",(snapshot.version,))}


def publication_complete(db,snapshot,day):
    keys=(snapshot.version,day)
    receipt=db.execute("SELECT receipt FROM eod_sessions WHERE parent_version=? AND date=?",keys).fetchone()
    if not receipt:
        return False
    recorded=json.loads(receipt[0]).get("completion_status")
    if recorded is not None:
        return recorded=="COMPLETE"
    committed={s for s, in db.execute("""SELECT symbol FROM additions WHERE parent_version=? AND date=?
        UNION SELECT symbol FROM eod_anomalies WHERE parent_version=? AND date=?
        AND status IN ('SUSPENDED_CONFIRMED','NO_TRADE_CONFIRMED')""",(*keys,*keys))}
    return set(ordered_symbols(snapshot.symbols))<=committed


def multiday_admitted(snapshot):
    try:
        proof=json.loads((freeze.OUT/"EOD_MULTIDAY_CANARY.json").read_bytes())
    except (OSError,ValueError):
        return False
    try:
        cohort=set(ordered_symbols(CORE))
        days=proof.get("dates",())
        checks=proof.get("checks",())
        return (proof.get("revision")==snapshot.version and proof.get("approved") is True and len(set(days))==2
                and len(checks)==len(cohort)*2
                and {(x["symbol"],x["day"]) for x in checks if x["status"]=="MATCH"}=={(s,d) for s in cohort for d in days})
    except (AttributeError,KeyError,TypeError):
        return False


def retry_reason(entry, now):
    state,_,proof=entry
    if state in TERMINAL_STATES:
        return f"SKIP_{state}"
    if proof and proof.get("next_retry_at"):
        try:
            if now<datetime.fromisoformat(proof["next_retry_at"]):
                return "DEFER_COOLDOWN"
        except (TypeError,ValueError):
            pass
    return "RETRY_"+state if state else "UNCHECKED"


def acquisition_jobs(symbols,days,found,multi,*,now=None):
    now=now or datetime.now(VN)
    per_date=[[] for _ in days]
    for symbol in symbols:
        endpoint=transport.INDEX_ROUTE if symbol in freeze.v1.INDEX else transport.SUMMARY
        i=0
        while i<len(days):
            reason=retry_reason(found[days[i]].get(symbol,(None,None,{})),now)
            if reason.startswith(("SKIP_","DEFER_")):
                i+=1
                continue
            pair=(multi and i+1<len(days)
                  and not retry_reason(found[days[i+1]].get(symbol,(None,None,{})),now).startswith(("SKIP_","DEFER_"))
                  and (days[i]==now.date().isoformat())==(days[i+1]==now.date().isoformat())
                  and candidates(days[i],datetime.fromisoformat(days[i+1]+"T16:00:00+07:00"))==[days[i+1]])
            window=tuple(days[i:i+(2 if pair else 1)])
            selector,_=item_query(endpoint,symbol,window[0])
            per_date[i].append((symbol,endpoint,selector,window))
            i+=len(window)
    # Keep the oldest publication moving while every due date gets acquisition slots.
    remaining=[deque(sorted(group,key=lambda job: (job[0] not in freeze.v1.INDEX,
                    found[job[3][0]].get(job[0],(None,))[0] not in {"MISSING_DATA",None}))) for group in per_date if group]
    while remaining:
        for index,group in enumerate(remaining):
            for _ in range(min(len(group),9 if index==0 else 1)):
                yield group.popleft()
        remaining=[group for group in remaining if group]


def stage_observation(db,snapshot,day,symbol,endpoint,state,row,proof):
    with db:
        old=db.execute("SELECT evidence FROM auto_discovery WHERE parent_version=? AND date=? AND symbol=?",
                       (store.discovery_version(snapshot),day,symbol)).fetchone()
        prior=json.loads(old[0]) if old else {}
        count=prior.get("logical_attempts",int(bool(prior.get("next_retry_at"))))+1
        now=datetime.now(VN)
        entry={key:proof[key] for key in ("http_status","sha256","pages","observed_dates","archived") if key in proof}
        history=[*prior.get("observation_history",[]),{"observed_at":now.isoformat(),"status":state,**entry}]
        proof={**proof,"logical_attempts":count,"observation_history":history}
        if state in {"EMPTY_UNCONFIRMED","MISSING_DATA"}:
            delays=retry_minutes()
            retry=(now+timedelta(minutes=delays[count-1]) if count<=len(delays) else
                   datetime.combine(now.date()+timedelta(days=1),CHECK_AFTER,tzinfo=VN))
            proof["next_retry_at"]=retry.isoformat()
        db.execute("""INSERT INTO auto_discovery VALUES (?,?,?,?,?,?,?)
                      ON CONFLICT(parent_version,date,symbol) DO UPDATE SET endpoint=excluded.endpoint,
                      qualified=excluded.qualified,row_json=excluded.row_json,evidence=excluded.evidence
                      WHERE auto_discovery.qualified!='VALIDATED'""",
                   (store.discovery_version(snapshot),day,symbol,endpoint,state,json.dumps(row),campaign.encode(proof)))


def day_status(found,snapshot,day,receipt,was_published,is_complete=False):
    counts={key:sum(found.get(s,(None,))[0]==key for s in snapshot.symbols)
            for key in ("VALIDATED","EMPTY_UNCONFIRMED","INVALID_RESPONSE","MISSING_DATA","STATUS_CONFLICT",*sorted(CONFIRMED_STOCK_STATES))}
    return dict(date=day,stocks=counts,unchecked=len(snapshot.symbols)-sum(counts.values()),
                benchmarks={i:found.get(i,("UNCHECKED",))[0] for i in freeze.v1.INDEX},
                bar_coverage=counts["VALIDATED"]/len(snapshot.symbols),
                verified_coverage=receipt["session_completion_check"]["coverage"],
                coverage=receipt["session_completion_check"]["coverage"],gate=receipt["receipt_status"],
                state="COMPLETE" if was_published and is_complete else "PUBLISHED" if was_published else "PARTIAL",
                published=was_published)


def safe_error(exc):
    message=str(exc)
    if isinstance(exc,campaign.RequestError):
        terms=("Another worker","Missing SSI","HTTP 401","HTTP 403","HTTP 429","exhausted (429)",
               "AC power","Available RAM","RSS","Disk","wait exceeding","budget","scope")
        return next((term for term in terms if term in message),type(exc).__name__)
    return type(exc).__name__


def publish_staged(now=None):
    """Advance at most one due trading session from the checkpoint without SSI."""
    now=now or datetime.now(VN)
    with campaign.worker_lock("incremental.lock",False,lane=freeze.OUT):
        snapshot=store.load_snapshot()
        previous=store.last_eod(snapshot)
        days=candidates(previous,now)
        state=dict(status="NO_DUE_SESSION",dataset_version=snapshot.version,attempts=0,
                   publication_policy=ROUTINE_POLICY,publication_mode="LOCAL_STAGED",
                   attempted_at=now.isoformat(),latest_completed_session=previous,missing_sessions=days)
        if not days:
            return state
        day=days[0]
        with closing(campaign.open_db(store.EOD)) as db, closing(audit.readonly(store.snapshot_database(snapshot))) as base:
            found=scoped_observations(db,snapshot,day)
            receipt=readiness(found,day,snapshot,0,now.isoformat())
            state["daily"]={day:day_status(found,snapshot,day,receipt,False)}
            if receipt["receipt_status"]!="EOD_CONFIRMED":
                return {**state,"status":receipt["receipt_status"],"receipt":receipt["session_completion_check"]}
            finished=complete(found,snapshot)
            receipt.update(completion_status="COMPLETE" if finished else "PUBLISHED",
                           publication_mode="LOCAL_STAGED")
            if not publish(db,base,snapshot,day,found,receipt):
                raise RuntimeError("Expected a new staged publication")
            freeze.atomic_json(freeze.OUT/"EOD_UPDATE_RECEIPT.json",receipt)
            state.update(status="EOD_LOCAL_PUBLICATION_VERIFIED",latest_completed_session=day,
                         latest_success_at=datetime.now(VN).isoformat(),missing_sessions=days[1:],
                         overlay_generation=receipt["overlay_generation"],
                         daily={day:day_status(found,snapshot,day,receipt,True,finished)})
            freeze.atomic_json(store.STATUS,state)
            return state


def run(*, live=False, scope="core", attempts=None,max_days=5,now=None, transport_factory=IncrementalTransport, audit_day=None, source="manual"):
    if attempts is not None and type(attempts) is not int:
        raise ValueError("Invalid legacy EOD attempt hint")
    if not 1<=max_days<=5:
        raise ValueError("Invalid EOD batch")
    snapshot=store.load_snapshot()
    now=now or datetime.now(VN)
    previous=store.last_eod(snapshot)
    wanted=candidates(previous,now)
    days=wanted[:max_days]
    state=dict(status="DRY_RUN",dataset_version=snapshot.version,attempted_at=now.isoformat(),
               latest_completed_session=previous,missing_sessions=wanted,calendar_status=calendar_state(now.astimezone(VN).date()),
               plan=days,scope=scope,attempt_cap=None,attempts=0)
    if not live:
        return state
    if transport_factory is IncrementalTransport:
        require_operations()
        authorization=live_authorization(snapshot,source,scope,audit_day,now)
        if authorization is None:
            return {**state,"status":"LIVE_APPROVAL_REQUIRED"}
        state["authorization"]=authorization
    local=now.astimezone(VN)
    maintain=(state.get("authorization",{}).get("maintenance") is True
              and calendar_state(local.date())=="HOSE_EXPECTED_SESSION" and local.time()>=CHECK_AFTER)
    selected=tuple(s for s in CORE if s in snapshot.symbols) if scope=="core" else snapshot.symbols
    if state["calendar_status"]=="UNVERIFIED_YEAR" and not days:
        return {**state,"status":"CALENDAR_UPDATE_REQUIRED"}
    if audit_day and (audit_day!=previous or previous<=snapshot.cutoff or days):
        raise ValueError("Recheck is limited to the last published overlay day with no pending catch-up")
    load_personal_environment()
    try:
        with campaign.worker_lock("incremental.lock",False,lane=freeze.OUT), requests.Session() as session, \
                closing(campaign.open_db(store.EOD)) as db,closing(audit.readonly(store.snapshot_database(snapshot))) as base:
            if store.load_snapshot().version!=snapshot.version:
                return {**state,"status":"REVISION_CHANGED_RETRY"}
            schema(db)
            state["latest_completed_session"]=previous=store.last_eod(snapshot)
            state["latest_success_at"]=store.operation_status().get("latest_success_at")
            published=published_dates(db,snapshot)
            wanted=candidates(previous,now)
            incomplete=[d for d in sorted(published) if not publication_complete(db,snapshot,d)]
            days=planned_days(wanted,incomplete,max_days,now)
            if not days and not audit_day and not maintain:
                return {**state,"status":"MARKET_CLOSED" if state["calendar_status"]=="MARKET_CLOSED"
                        else "NO_DUE_SESSION"}
            state["plan"]=days
            session.trust_env=False
            total=db.execute("SELECT count(*) FROM pilot_http").fetchone()[0] if existence(db,"pilot_http") else 0
            since=now.astimezone(VN).replace(hour=0,minute=0,second=0,microsecond=0).astimezone(timezone.utc).isoformat()
            today=db.execute("SELECT count(*) FROM pilot_http WHERE started_utc>=?",(since,)).fetchone()[0] if existence(db,"pilot_http") else 0
            found={day:scoped_observations(db,snapshot,day) for day in days}
            multi=multiday_admitted(snapshot)
            jobs=list(acquisition_jobs(ordered_symbols(selected),days,found,multi,now=now))
            state["logical_jobs_started"]=0
            state["planning_reasons"]=dict(Counter(retry_reason(found[day].get(s,(None,None,{})),now)
                for day in days for s in ordered_symbols(selected)))
            allowed={("GET",ep,campaign.encode(transport.window_query(ep,sel,window)))
                     for _,ep,sel,window in jobs}
            if audit_day:
                allowed.add(("GET",transport.SUMMARY,campaign.encode(
                            transport.daily_query(transport.SUMMARY,{"symbol":"FPT"},audit_day))))
            api=transport_factory(db,session,allowed,lane=freeze.OUT,max_attempts=False)
            if isinstance(api,IncrementalTransport):
                api.daily_budget=policy_number("F0_EOD_DAILY_HTTP_BUDGET",0)
                api.backlog_budget=policy_number("F0_EOD_BACKLOG_HTTP_BUDGET",0)
                api.backlog_job=True
            client=campaign.Client(db,api,shared_pacing=True)
            client.restore_pacing()
            state["multiday_admitted"]=multi
            if audit_day:
                state.update(recheck=recheck(db,client,snapshot,audit_day),status="RECHECKED")
            for symbol,endpoint,selector,window in jobs:
                api.backlog_job=window[0]!=now.astimezone(VN).date().isoformat()
                if isinstance(api,IncrementalTransport) and (api.daily_budget or api.backlog_budget):
                    used,backlog_used=ledger_counts(db,datetime.now(VN))
                    if api.daily_budget and used>=api.daily_budget:
                        state["budget_stop"]="daily HTTP budget"
                        break
                    if api.backlog_budget and api.backlog_job and backlog_used>=api.backlog_budget:
                        state["budget_stop"]="backlog HTTP budget"
                        continue
                state["logical_jobs_started"]+=1
                proof={"query_at":datetime.now(VN).isoformat(),"source_endpoint":endpoint}
                try:
                    if len(window)==1:
                        row=transport.fetch(db,client,endpoint,selector,window[0],evidence=proof)
                        observations={window[0]:(row,proof,None)} if row else {}
                    else:
                        observations,pages=transport.fetch_window(db,client,endpoint,selector,window)
                        proof["pages"]=pages
                        proof["observed_dates"]=sorted(observations)
                    for day in window:
                        row,evidence,_=observations.get(day,(None,proof,None))
                        kind="VALIDATED" if row is not None else "EMPTY_UNCONFIRMED"
                        reviewed=found[day].get(symbol,(None,None,{}))[2].get("status_evidence")
                        if reviewed:
                            evidence={**evidence,"reviewed_status_evidence":reviewed["verified_at"]}
                        stage_observation(db,snapshot,day,symbol,endpoint,kind,row,{**proof,**evidence})
                except (ValueError,TypeError,KeyError,ArithmeticError):
                    for day in window:
                        stage_observation(db,snapshot,day,symbol,endpoint,"INVALID_RESPONSE",None,proof)
                except BudgetExhausted as exc:
                    state["budget_stop"]=str(exc)
                    if str(exc)=="backlog HTTP budget":
                        continue
                    break
                except campaign.RequestError as exc:
                    state["error"]=safe_error(exc)
                    break
            count=db.execute("SELECT count(*) FROM pilot_http").fetchone()[0]-total
            state["attempts"]=count
            state["daily"]={}
            emitted=False
            waiting=None
            first=wanted[0] if wanted else None
            for day in days:
                found_day=scoped_observations(db,snapshot,day)
                receipt=readiness(found_day,day,snapshot,count,datetime.now(VN).isoformat())
                if state.get("error"):
                    receipt["attempt_error"]=state["error"]
                ready=receipt["receipt_status"]=="EOD_CONFIRMED"
                allowed_to_publish=ready and scope=="all" and (day in published or day==first)
                if allowed_to_publish:
                    receipt["completion_status"]="COMPLETE" if complete(found_day,snapshot) else "PUBLISHED"
                    changed=publish(db,base,snapshot,day,found_day,receipt)
                    if changed:
                        freeze.atomic_json(freeze.OUT/"EOD_UPDATE_RECEIPT.json",receipt)
                        state["latest_success_at"]=datetime.now(VN).isoformat()
                        emitted=True
                    if day not in published:
                        published.add(day)
                        state["latest_completed_session"]=day
                        first=None
                elif day not in published:
                    if waiting is None:
                        waiting="PARTIAL" if ready else receipt["receipt_status"]
                    receipt["completion_status"]="PARTIAL"
                    if ready:
                        receipt.update(receipt_status="PARTIAL",validation_outcome="PARTIAL",
                                       publication_block="PRIOR_SESSION_OR_SCOPE")
                    with db:
                        db.execute("INSERT OR REPLACE INTO auto_receipts VALUES (?,?,?)",
                                   (snapshot.version,day,campaign.encode(receipt)))
                    freeze.atomic_json(freeze.OUT/"EOD_DISCOVERY_EVIDENCE.json",receipt)
                state["daily"][day]=day_status(found_day,snapshot,day,receipt,day in published,
                                               publication_complete(db,snapshot,day))
            if maintain and not state.get("error") and not state.get("budget_stop"):
                from data_acquisition_v4 import topic14_maintenance
                api.backlog_job=True
                try:
                    state["maintenance"]=topic14_maintenance.run(
                        db,base,snapshot,state["latest_completed_session"],client,api,now,
                        delays=retry_minutes(),session=local.date().isoformat())
                except sqlite3.Error:
                    state["maintenance"]={"status":"SQLITE_REVIEW_REQUIRED"}
                state["maintenance_attempts"]=db.execute("SELECT count(*) FROM pilot_http").fetchone()[0]-total-count
                state["attempts"]+=state["maintenance_attempts"]
            if not audit_day:
                state["status"]="EOD_LIVE_UPDATE_VERIFIED" if emitted else waiting or ("PARTIAL" if days else "NO_DUE_SESSION")
            state["missing_sessions"]=candidates(state["latest_completed_session"],now)
            freeze.atomic_json(store.STATUS,state)
    except (OSError,campaign.RequestError) as exc:
        state.update(status="BUSY_OR_UNAVAILABLE",error=safe_error(exc))
    return state


def existence(db, name):
    return db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?",(name,)).fetchone() is not None


def recheck(db,client,snapshot,day):
    original=db.execute("SELECT open,high,low,close,volume,value,source_sha256 FROM additions WHERE parent_version=? AND symbol='FPT' AND date=?",
                        (snapshot.version,day)).fetchone()
    if not original:
        return "NO_BASELINE_FPT"
    row=transport.fetch(db,client,transport.SUMMARY,{"symbol":"FPT"},day,recheck=True)
    if not row:
        return "SSI_NO_OBSERVATION"
    state="NO_SEMANTIC_CHANGE" if row[:6]==original[:6] else "SOURCE_REVISION_REVIEW"
    with db:
        db.execute("INSERT INTO source_revisions VALUES (?,?,?,?,?,?,?)",
                   (snapshot.version,day,"FPT",datetime.now(VN).isoformat(),original[-1],row[-1],state))
    return state
