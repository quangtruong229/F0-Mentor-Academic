"""Scheduled SSI corporate-event and overlap review in the EOD transaction lane."""
from datetime import date, timedelta
from hashlib import sha256
import json

from data_acquisition_v4 import campaign, topic14_eod as eod
from scripts.topic14_restatement_review import assess_restatement, event_windows

EVENT_ROUTE="data/corporateActions"
OVERLAP_COHORT=8
PRIORITY_SLOTS=2
REVIEW_INTERVAL=timedelta(days=70)
QUARANTINE_INTERVAL=timedelta(days=7)


def schema(db):
    db.executescript("""
        CREATE TABLE IF NOT EXISTS history_review_jobs(
            revision TEXT, job TEXT, started_at TEXT, status TEXT,
            failures INTEGER, retry_at TEXT, result TEXT, PRIMARY KEY(revision,job));
        CREATE TABLE IF NOT EXISTS history_event_versions(
            revision TEXT, identity TEXT, digest TEXT, symbol TEXT, retrieved_at TEXT,
            source_hash TEXT, review_status TEXT, event TEXT, PRIMARY KEY(revision,identity,digest));
        CREATE TABLE IF NOT EXISTS history_overlap_reviews(
            revision TEXT, session TEXT, symbol TEXT, observed_at TEXT, decision TEXT,
            detail TEXT, PRIMARY KEY(revision,session,symbol));
    """)


def due(db, version, job, now):
    row=db.execute("SELECT status,retry_at FROM history_review_jobs WHERE revision=? AND job=?",
                   (version,job)).fetchone()
    return not row or row[0]!="DONE" and (not row[1] or row[1]<=now.isoformat())


def record(db, version, job, now, *, result=None, error=None, delays):
    failure=db.execute("SELECT failures FROM history_review_jobs WHERE revision=? AND job=?",
                       (version,job)).fetchone()
    count=((failure[0] if failure else 0)+1) if error else 0
    delay=delays[min(count-1,len(delays)-1)] if count else 0
    with db:
        db.execute("INSERT OR REPLACE INTO history_review_jobs VALUES (?,?,?,?,?,?,?)",
                   (version,job,now.isoformat(),"RETRY_PENDING" if error else "DONE",count,
                    (now+timedelta(minutes=delay)).isoformat() if count else None,
                    campaign.encode({"error":error} if error else result)))


def fresh_pages(client, api, endpoint, selector):
    meta=None
    pages=[]
    for page in range(1,51):
        params={**selector,"pageIndex":page,"pageSize":100 if endpoint==EVENT_ROUTE else 250}
        api.queries.add(("GET",endpoint,campaign.encode(params)))
        response=client.request(endpoint,query=params)
        raw=response.content
        rows,current=campaign.validate(json.loads(raw) if response.status_code==200 else None,
                                       params,response.status_code,endpoint)
        if current is None or meta is not None and current!=meta:
            raise ValueError("Inconsistent review pagination")
        meta=current
        pages.append((rows,sha256(raw).hexdigest()))
        if page>=max(meta[0],1):
            return pages
    raise ValueError("Review pagination limit")


def event_history(db, snapshot, pages, now):
    universe=set(snapshot.symbols)
    values=[]
    for rows,source_hash in pages:
        for raw in rows:
            symbol=raw.get("symbol")
            if symbol not in universe:
                continue
            event={key:raw.get(key) for key in
                   ("symbol","eventTitle","exrightDate","recordDate","issueDate","exchange","ratio")}
            if not event["eventTitle"]:
                raise ValueError("Missing event identity")
            identity=sha256(campaign.encode([symbol,event["eventTitle"],event["exchange"],
                event["recordDate"] or event["exrightDate"] or event["issueDate"]]).encode()).hexdigest()
            body=campaign.encode(event)
            digest=sha256(body.encode()).hexdigest()
            status="EVENT_METADATA_REVIEW" if not event["exrightDate"] or not event["ratio"] else "OVERLAP_REVIEW"
            values.append((snapshot.version,identity,digest,symbol,now.isoformat(),source_hash,status,body))
    with db:
        before=db.total_changes
        db.executemany("INSERT OR IGNORE INTO history_event_versions VALUES (?,?,?,?,?,?,?,?)",values)
        return db.total_changes-before


def overlap_plan(db, snapshot, session, now):
    reviewed={}
    for symbol,checked_at,decision,detail in db.execute("""SELECT symbol,observed_at,decision,detail
        FROM history_overlap_reviews WHERE revision=? ORDER BY session,observed_at""",(snapshot.version,)):
        reviewed[symbol]=(checked_at,decision,json.loads(detail).get("next_due"))
    checked={s for s, in db.execute("SELECT symbol FROM history_overlap_reviews WHERE revision=? AND session=?",
                                   (snapshot.version,session))}
    events=dict(db.execute("""SELECT symbol,max(retrieved_at) FROM history_event_versions
                              WHERE revision=? GROUP BY symbol""",(snapshot.version,)))
    stamp=now.isoformat()
    reasons={}
    for symbol in snapshot.symbols:
        if symbol in checked:
            continue
        last,status,next_due=reviewed.get(symbol,("",None,None))
        if events.get(symbol,"")>last:
            reasons[symbol]="UNREVIEWED_EVENT_VERSION"
        elif not next_due or next_due<=stamp:
            reasons[symbol]="QUARANTINED_RECHECK" if status=="QUARANTINED_REVIEW" else "ROLLING_REVIEW"
    order=sorted(reasons,key=lambda s:(reviewed.get(s,("",))[0],s))
    urgent=[s for s in order if reasons[s]!="ROLLING_REVIEW"]
    reserve=max(0,OVERLAP_COHORT-len(checked))
    symbols=list(dict.fromkeys([*urgent[:min(reserve,PRIORITY_SLOTS)],*order]))[:reserve]
    return [(s,reasons[s]) for s in symbols]


def original_rows(db, base, snapshot, symbol, cutoff, reviewed):
    latest=db.execute("""SELECT date,open,high,low,close,volume,value FROM additions
                         WHERE parent_version=? AND symbol=? AND kind='stock' AND date<=?
                         ORDER BY date DESC LIMIT 5""",(snapshot.version,symbol,cutoff)).fetchall()
    if len(latest)>=5 and reviewed%4!=3:
        return list(reversed(latest))
    # Rotate archived windows as well as comparing the live tail, independently of event metadata.
    count=base.execute("SELECT count(*) FROM bars WHERE symbol=?",(symbol,)).fetchone()[0]
    span=max(count-4,1)
    offset=(reviewed*61)%span
    return base.execute("""SELECT date,open,high,low,close,volume,value FROM bars
        WHERE symbol=? ORDER BY date LIMIT 5 OFFSET ?""",(symbol,offset)).fetchall()


def compare_overlap(db, base, snapshot, cutoff, symbol, client, api, now):
    reviewed,=db.execute("SELECT count(*) FROM history_overlap_reviews WHERE revision=? AND symbol=?",
                         (snapshot.version,symbol)).fetchone()
    previous=original_rows(db,base,snapshot,symbol,cutoff,reviewed)
    if not previous:
        return {"decision":"NO_REFERENCE_ROWS"}
    first,last=(date.fromisoformat(previous[i][0]) for i in (0,-1))
    pages=fresh_pages(client,api,eod.SUMMARY,{"symbol":symbol,**campaign.date_query(first,last)})
    reference={d:tuple(map(float,values[:5])) for d,*values in previous}
    candidate={}
    hashes=[]
    for rows,digest in pages:
        hashes.append(digest)
        for row in rows:
            day=row["tradingDate"][:10].replace("/","-")
            if not first.isoformat()<=day<=last.isoformat() or day in candidate:
                raise ValueError("Unexpected review session")
            normalized=eod.admitted_row(eod.SUMMARY,{"symbol":symbol},day,row,digest)
            candidate[day]=tuple(map(float,normalized[:5]))
    changes=sorted(d for d in reference.keys() & candidate.keys() if reference[d]!=candidate[d])
    missing=sorted(reference.keys()-candidate.keys())
    extras=sorted(candidate.keys()-reference.keys())
    comparison=assess_restatement(reference,candidate,[],previous_basis="UNKNOWN",candidate_basis="UNKNOWN",unit_matches=True)
    review=bool(changes or missing or extras)
    return dict(decision="QUARANTINED_REVIEW" if review else "OBSERVED_OVERLAP_MATCH",basis_gate=comparison["decision"],
                changed=changes,missing=missing,extra=extras,source_hashes=hashes,
                candidate={day:candidate[day] for day in changes+extras},first=first.isoformat(),last=last.isoformat())


def run(db, base, snapshot, cutoff, client, api, now, *, delays, session=None):
    schema(db)
    session=session or cutoff
    day=date.fromisoformat(session)
    windows=[(f"eod:{session}",day-timedelta(days=4),day)]
    week=day-timedelta(days=day.weekday())
    weekly_start=week-timedelta(days=30)
    windows.extend((f"late:{week}:{i}",left,right) for i,(left,right) in
                   enumerate(event_windows(weekly_start,weekly_start+timedelta(days=19))))
    result={"new_event_versions":0,"reviewed":0,"quarantined":0,"errors":0}
    for job,left,right in windows:
        if not due(db,snapshot.version,job,now):
            continue
        try:
            pages=fresh_pages(client,api,EVENT_ROUTE,campaign.date_query(left,right))
            count=event_history(db,snapshot,pages,now)
            record(db,snapshot.version,job,now,result={"added":count,"hashes":[digest for _,digest in pages]},delays=delays)
            result["new_event_versions"]+=count
        except (ValueError,TypeError,KeyError,ArithmeticError,campaign.RequestError) as exc:
            record(db,snapshot.version,job,now,error=type(exc).__name__,delays=delays)
            result["errors"]+=1
            if isinstance(exc,campaign.RequestError):
                return result
    for symbol,reason in overlap_plan(db,snapshot,session,now):
        job=f"overlap:{session}:{symbol}"
        if not due(db,snapshot.version,job,now):
            continue
        try:
            detail=compare_overlap(db,base,snapshot,cutoff,symbol,client,api,now)
            interval=QUARANTINE_INTERVAL if detail["decision"]=="QUARANTINED_REVIEW" else REVIEW_INTERVAL
            detail.update(last_checked=now.isoformat(),next_due=(now+interval).isoformat(),review_reason=reason)
            with db:
                db.execute("INSERT OR REPLACE INTO history_overlap_reviews VALUES (?,?,?,?,?,?)",
                           (snapshot.version,session,symbol,now.isoformat(),detail["decision"],campaign.encode(detail)))
            record(db,snapshot.version,job,now,result={"decision":detail["decision"]},delays=delays)
            result["reviewed"]+=1
            result["quarantined"]+=detail["decision"]=="QUARANTINED_REVIEW"
        except (ValueError,TypeError,KeyError,ArithmeticError,campaign.RequestError) as exc:
            record(db,snapshot.version,job,now,error=type(exc).__name__,delays=delays)
            result["errors"]+=1
            if isinstance(exc,campaign.RequestError):
                break
    return result


def diagnostics(db, snapshot, now):
    """Inspect existing review tables without initiating a job or creating schema."""
    version=snapshot.version
    latest={}
    retries=[]
    history=[]
    tables={name for name, in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    for table, query in (
        ("history_overlap_reviews", """SELECT symbol,observed_at,decision,detail FROM history_overlap_reviews
                                      WHERE revision=? ORDER BY session,observed_at"""),
        ("history_review_jobs", """SELECT job,retry_at,result FROM history_review_jobs
                                  WHERE revision=? AND status='RETRY_PENDING' ORDER BY retry_at,job"""),
        ("history_event_versions", """SELECT symbol,retrieved_at,source_hash,review_status,digest
                                    FROM history_event_versions WHERE revision=? ORDER BY retrieved_at,symbol"""),
    ):
        if table not in tables:
            continue
        for row in db.execute(query,(version,)):
            if table=="history_overlap_reviews":
                symbol,checked,decision,body=row
                detail=json.loads(body)
                latest[symbol]=dict(last_checked=checked,next_due=detail.get("next_due"),
                    decision=decision,review_reason=detail.get("review_reason"),
                    candidate_state="QUARANTINED_BASIS_REVIEW" if decision=="QUARANTINED_REVIEW" else "NO_CANDIDATE")
            elif table=="history_review_jobs":
                job,retry_at,body=row
                retries.append(dict(job=job,retry_at=retry_at,reason=json.loads(body).get("error")))
            else:
                symbol,retrieved,source,status,digest=row
                history.append(dict(symbol=symbol,retrieved_at=retrieved,source_hash=source,
                                    review_status=status,event_version=digest))
    unchecked=sorted(set(snapshot.symbols)-latest.keys())
    overdue=sorted(s for s,r in latest.items() if r["next_due"] and r["next_due"]<=now.isoformat())
    first_observed=(min(r["last_checked"] for r in latest.values()) if latest else None)
    if "history_overlap_reviews" in tables:
        first_observed=db.execute("SELECT min(observed_at) FROM history_overlap_reviews WHERE revision=?",
                                  (version,)).fetchone()[0]
    oldest_unchecked_age=(now.date()-date.fromisoformat(first_observed[:10])).days if unchecked and first_observed else None
    backlog={*unchecked,*overdue}
    for event in history:
        if event["retrieved_at"]>latest.get(event["symbol"],{}).get("last_checked",""):
            backlog.add(event["symbol"])
    return dict(revision=version,unchecked=unchecked,oldest_unchecked_age_lower_bound_days=oldest_unchecked_age,
                overdue=overdue,review_backlog=sorted(backlog),symbols=latest,retry_pending=retries,
                last_successful_review=max((r["last_checked"] for r in latest.values()
                    if r["decision"]=="OBSERVED_OVERLAP_MATCH"),default=None),source_revision_history=history)
