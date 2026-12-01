"""Read-only staging V2 consumer. Operational overlays are outside the freeze manifest."""
from contextlib import closing
from datetime import date, datetime
from functools import lru_cache
import json
import os
from pathlib import Path
import sqlite3
from time import time

from data_acquisition_v4 import hose_audit as audit, topic14_refinement as freeze
from mvp.academic_full import files as full_files, full_mode
from mvp import final_analysis as indicators, final_store as legacy, refined_analysis as engine

def academic_mode():
    return os.environ.get("F0_MENTOR_MODE", "academic")=="academic"


def academic_folder():
    folder=os.environ.get("F0_MENTOR_ACADEMIC_DIR")
    if not folder:
        raise FileNotFoundError("Academic fixture is not initialized")
    return Path(folder).resolve()


_RUNTIME=academic_folder() if academic_mode() and os.environ.get("F0_MENTOR_ACADEMIC_DIR") else freeze.OUT
EOD=full_files()[0] if full_mode() and os.getenv("F0_MENTOR_FULL_PACK") else _RUNTIME/"incremental.sqlite3"
LIVE=EOD if full_mode() else _RUNTIME/"live.sqlite3"
STATUS=_RUNTIME/"EOD_AUTOMATION_STATUS.json"
WATCH=_RUNTIME/"live_selection.txt"
ABT_REVISION="8ed22b26bfef332cc5a1"
BASE_REVISION="3a550d49893fa8e58e25"
ABT_DATE="2024-01-30"
ABT_LIMITATION="ABT_VALUE_PRICE_BASIS_UNVERIFIED"
ABT_PRICE_VALUE_CHECK={"code":ABT_LIMITATION,"date":ABT_DATE,"value_volume_ratio":35600,
                       "low":29980,"high":30100,"price_basis":"UNVERIFIED","execution_use":False}


class SnapshotManifestError(ValueError):
    """The snapshot manifest or active revision pointer is invalid."""


class SnapshotIntegrityError(ValueError):
    """The snapshot does not match its recorded seal."""


def read_snapshot_json(path, *required):
    try:
        item=json.loads(path.read_bytes())
    except (UnicodeError, json.JSONDecodeError) as error:
        raise SnapshotManifestError(f"Invalid JSON in {path.name}") from error
    if (not isinstance(item,dict)
            or any(not isinstance(item.get(key),str) or not item[key] for key in required)):
        raise SnapshotManifestError(f"Invalid fields in {path.name}")
    if "db_sha256" in required:
        seal=item["db_sha256"]
        if len(seal)!=64 or any(char not in "0123456789abcdef" for char in seal):
            raise SnapshotManifestError(f"Invalid SHA-256 in {path.name}")
    return item


def read_manifest(path):
    manifest=read_snapshot_json(path,"version","db_sha256","end")
    try:
        if date.fromisoformat(manifest["end"]).isoformat()!=manifest["end"]:
            raise ValueError
    except ValueError as error:
        raise SnapshotManifestError(f"Invalid cutoff in {path.name}") from error
    return manifest


def operational_files():
    if full_mode():
        return full_files()
    if academic_mode():
        return academic_folder()/"analytical.sqlite3",academic_folder()/"manifest.json"
    pointer=freeze.OUT/"ACTIVE_REVIEW_REVISION.json"
    try:
        ref=read_snapshot_json(pointer,"version","parent","db_sha256")
    except FileNotFoundError:
        return freeze.DB,freeze.MANIFEST
    if ref.get("version")!=ABT_REVISION or ref.get("parent")!=BASE_REVISION:
        raise SnapshotManifestError("Invalid active V2 revision")
    lane=freeze.OUT.with_name("stt14_final_v2_abt_review")
    manifest=lane/"FINAL_DATA_MANIFEST_V2_ABT.json"
    recorded=read_manifest(manifest)
    if ref.get("db_sha256")!=recorded["db_sha256"] or recorded.get("version")!=ABT_REVISION:
        raise SnapshotIntegrityError("Active V2 revision seal mismatch")
    return lane/"analytical.sqlite3",manifest


def snapshot_database(snapshot):
    if academic_mode() or full_mode():
        return operational_files()[0]
    if snapshot.version==ABT_REVISION:
        return freeze.OUT.with_name("stt14_final_v2_abt_review")/"analytical.sqlite3"
    return freeze.DB


def discovery_version(snapshot):
    # SSI checkpoint rows are source observations. Their attestations stay in the original namespace.
    return BASE_REVISION if snapshot.version==ABT_REVISION else snapshot.version


def with_data_quality(packet):
    if (packet["dataset_version"]==ABT_REVISION and packet["symbol"]=="ABT"
            and ABT_DATE in packet.get("manual_repair_dates",())):
        return {**packet,"quality":{**packet["quality"],"manual_price_value_check":dict(ABT_PRICE_VALUE_CHECK)},
            "limitations":list(dict.fromkeys([*packet["limitations"],ABT_LIMITATION]))}
    return packet


def load_snapshot():
    db_path,manifest_path=operational_files()
    manifest=read_manifest(manifest_path)
    if academic_mode() and (manifest.get("source")!="INDEPENDENT_SYNTHETIC" or
                            manifest["version"]!="academic-synthetic-v1"):
        raise SnapshotManifestError("Academic mode requires the independent synthetic fixture")
    if full_mode() and manifest.get("source")!="ACADEMIC_SSI_PUBLISHED":
        raise SnapshotManifestError("Academic Full requires a sealed published pack")
    if freeze.v1.digest(db_path)!=manifest["db_sha256"]:
        raise SnapshotIntegrityError("V2 snapshot digest mismatch")
    with closing(audit.readonly(db_path)) as db:
        version_row=db.execute("SELECT value FROM metadata WHERE key='version'").fetchone()
        if version_row!=(manifest["version"],):
            raise SnapshotIntegrityError("V2 snapshot version mismatch")
        version=version_row[0]
        symbols=tuple(s for s, in db.execute("SELECT symbol FROM symbols ORDER BY symbol"))
        if full_mode():
            released=db.execute("SELECT max(date) FROM market_records WHERE parent_version=?",(version,)).fetchone()[0]
            if (manifest.get("schema")!=1 or manifest.get("symbols")!=len(symbols)
                    or manifest.get("published_cutoff")!=(released or manifest["end"])):
                raise SnapshotIntegrityError("Academic publication manifest mismatch")
        return legacy.Snapshot(version,manifest["end"],symbols)


def last_eod(snapshot):
    if academic_mode():
        return snapshot.cutoff
    try:
        with closing(legacy.optional_db(EOD)) as db:
            day=db.execute("SELECT max(date) FROM market_records WHERE parent_version=?",(snapshot.version,)).fetchone()[0]
            return day or snapshot.cutoff
    except sqlite3.Error:
        return snapshot.cutoff


def runtime_metadata(snapshot):
    cutoff=last_eod(snapshot)
    generation=None
    if cutoff>snapshot.cutoff:
        with closing(legacy.optional_db(EOD)) as db:
            row=db.execute("SELECT max(id) FROM eod_publication_revisions WHERE parent_version=?",
                           (snapshot.version,)).fetchone()
            generation=row[0]
    return dict(base_snapshot_cutoff=snapshot.cutoff,published_market_cutoff=cutoff,
                overlay_generation=generation,active_revision=snapshot.version,
                checkpoint_namespace=discovery_version(snapshot))


@lru_cache(maxsize=4)
def validated_history_cache(root, version, base_sha256, files_stamp):
    from mvp.historical_market import VERSION

    database,manifest=Path(root)/"academic_full.sqlite3",Path(root)/"manifest.json"
    item=read_manifest(manifest)
    if (item.get("historical_market_version")!=VERSION or item["version"]!=version
            or item.get("base_snapshot_sha256")!=base_sha256):
        return None
    return database if freeze.v1.digest(database)==item["db_sha256"] else None


def history_cache(snapshot):
    if full_mode():
        from mvp.historical_market import VERSION

        files=operational_files()
        return files[0] if read_manifest(files[1]).get("historical_market_version")==VERSION else None
    root=os.getenv("F0_MENTOR_HISTORY_CACHE")
    if not root:
        return None
    folder=Path(root).resolve()
    try:
        stamp=tuple(p.stat().st_mtime_ns for p in (folder/"academic_full.sqlite3",folder/"manifest.json"))
        base_sha=read_manifest(operational_files()[1])["db_sha256"]
        return validated_history_cache(str(folder),snapshot.version,base_sha,stamp)
    except (OSError,ValueError):
        return None


def nearest_market_day(snapshot, asof):
    from bisect import bisect_left

    with closing(audit.readonly(snapshot_database(snapshot))) as db:
        dates = [d for d, in db.execute("SELECT DISTINCT date FROM bars ORDER BY date")]
    if not academic_mode():
        with closing(legacy.optional_db(EOD)) as db:
            dates.extend(d for d, in db.execute(
                "SELECT date FROM market_records WHERE parent_version=? AND date>? ORDER BY date",
                (snapshot.version,snapshot.cutoff)))
    i = bisect_left(dates,asof)
    candidates=dates[max(0,i-1):i+2]
    return min((d for d in candidates if d!=asof),
               key=lambda d:abs((date.fromisoformat(d)-date.fromisoformat(asof)).days),default=None)


def overview(snapshot, asof, mode):
    if academic_mode():
        from mvp.academic_fixture import cached_overview
        result=cached_overview(snapshot_database(snapshot),snapshot,asof)
        if result:
            return {**result,"metrics":{**result["metrics"],"trend_distribution":result["trend_modes"][mode]}}
        return None
    if asof>last_eod(snapshot):
        return None
    source="EOD_CONFIRMED" if asof>snapshot.cutoff else "HISTORICAL_SNAPSHOT"
    if source=="HISTORICAL_SNAPSHOT" and os.getenv("F0_MENTOR_DISTRIBUTION")=="full-connected":
        manifest=read_manifest(operational_files()[1])
        if asof in manifest.get("published_sessions_imported",()):
            source="EOD_CONFIRMED"
    if asof>snapshot.cutoff:
        with closing(legacy.optional_db(EOD)) as db:
            row=db.execute("SELECT json FROM market_records WHERE parent_version=? AND date=?",(snapshot.version,asof)).fetchone()
    else:
        with closing(audit.readonly(snapshot_database(snapshot))) as db:
            row=db.execute("SELECT json FROM market WHERE date=?",(asof,)).fetchone()
            if not row:
                from mvp.historical_market import reconstruct

                cache=history_cache(snapshot)
                if cache:
                    with closing(audit.readonly(cache)) as history:
                        row=history.execute("SELECT json FROM historical_market WHERE date=?",(asof,)).fetchone()
                result=json.loads(row[0]) if row else next((value for _,value in reconstruct(db,snapshot,asof,asof)),None)
                if result is None:
                    return None
                result["metrics"]["trend_distribution"]=result["trend_modes"][mode]
                return result
    if not row:
        return None
    result=json.loads(row[0])
    result["evaluation_status"]=source
    result["metrics"]["trend_distribution"]=result["trend_modes"][mode]
    return result


def raw_packet(snapshot,symbol,asof):
    if (symbol not in snapshot.symbols or date.fromisoformat(asof).isoformat()!=asof or asof<freeze.v1.START):
        raise ValueError("Invalid V2 analysis selection")
    if asof>snapshot.cutoff:
        with closing(legacy.optional_db(EOD)) as db:
            row=db.execute("SELECT packet FROM packet_records WHERE parent_version=? AND date=? AND symbol=?",
                           (snapshot.version,asof,symbol)).fetchone()
        if not row:
            raise ValueError("No published V2 overlay packet")
        return with_data_quality(json.loads(row[0]))
    with closing(audit.readonly(snapshot_database(snapshot))) as db:
        found=db.execute("SELECT json FROM packets WHERE symbol=? AND date=?",(symbol,asof)).fetchone()
        if found:
            return with_data_quality(json.loads(found[0]))
        calendar=[d for d, in db.execute("SELECT date FROM calendar ORDER BY date")]
        return with_data_quality(freeze.enriched(db,snapshot,symbol,asof,calendar))


def selected_packet(raw,snapshot,mode,method=None):
    item=engine.select(raw,mode,method)
    ids=dict(item["evidence_ids"])
    for area in ("trend","conflicts"):
        ids[area]=f"{item['symbol']}:{item['as_of']}:{area}:{mode}:v2"
    item["evidence_ids"]=ids
    market=overview(snapshot,item["as_of"],mode) if academic_mode() or full_mode() else None
    if not market and not academic_mode() and not full_mode():
        # Stock pages attach existing evidence only. The market tab owns expensive reconstruction.
        with closing(audit.readonly(snapshot_database(snapshot))) as db:
            has_base=db.execute("SELECT 1 FROM market WHERE date=?",(item["as_of"],)).fetchone()
        if has_base or item["as_of"]>snapshot.cutoff:
            market=overview(snapshot,item["as_of"],mode)
    if market:
        item["market_breadth_context"]={k:market["metrics"][k] for k in ("above_sma_50","advance","decline")}
    return item


def chart_features(snapshot,symbol,asof,*,limit=120):
    with closing(audit.readonly(snapshot_database(snapshot))) as db:
        rows=db.execute("SELECT date,open,high,low,close,volume FROM bars WHERE symbol=? AND date<=? ORDER BY date",
                        (symbol,asof)).fetchall()
    if asof>snapshot.cutoff:
        with closing(legacy.optional_db(EOD)) as db:
            rows+=db.execute("""SELECT date,open,high,low,close,volume FROM additions WHERE parent_version=?
                         AND symbol=? AND date<=? AND kind='stock' ORDER BY date""",
                             (snapshot.version,symbol,asof)).fetchall()
    features=indicators.features(indicators.frame(rows))
    return features if limit is None else features.tail(limit)


def operation_status():
    try:
        return json.loads(STATUS.read_bytes())
    except (OSError,ValueError):
        return {"status":"NO_UPDATE_ATTEMPT"}


def request_watch(symbol):
    if not symbol.isascii() or not symbol.isalnum():
        raise ValueError("Invalid watch symbol")
    from tempfile import NamedTemporaryFile
    with NamedTemporaryFile(mode="w",encoding="ascii",dir=WATCH.parent,delete=False) as handle:
        handle.write(symbol)
        temporary=Path(handle.name)
    try:
        temporary.replace(WATCH)
    finally:
        temporary.unlink(missing_ok=True)


def cached_tick(symbol,now=None):
    from ssi_websocket_v3 import VN
    result=legacy.live_context(symbol,now,LIVE)
    result["status"]={"LAST_KNOWN_PRICE":"LAST_KNOWN"}.get(result["status"],result["status"])
    if result.get("event_at"):
        stamp=datetime.fromisoformat(result["event_at"])
        current=now or datetime.now(VN)
        age=(current-stamp).total_seconds()
        if result["status"]=="LAST_KNOWN" and stamp.date()==current.date() and age>120 and result.get("connection")=="SUBSCRIBED":
            result["status"]="STALE"
        result.update(age_seconds=age,unit="VND",comparison_status="BASIS_UNVERIFIED")
    return result


def price_context(packet,tick,attestation=None):
    result=dict(tick)
    if not tick.get("price") or not attestation:
        return result
    from urllib.parse import urlsplit
    source=urlsplit(attestation.get("evidence",""))
    if (source.scheme!="https" or source.hostname not in {"www.hsx.vn","developers.ssi.com.vn","staticfile.hsx.vn"} or
        attestation.get("status")!="COMPATIBLE_VND" or attestation.get("symbol")!=packet["symbol"] or
        attestation.get("dataset_version")!=packet["dataset_version"] or attestation.get("eod_date")!=packet["eod_date"] or
        attestation.get("tick_date")!=tick["event_at"][:10] or tick.get("unit")!="VND"):
        return result
    price=tick["price"]
    atr=packet["indicators"]["atr_14"]
    distance=lambda level:dict(level=level,percent=100*(price/level-1),atr=(price-level)/atr if atr else None)
    averages={k:distance(packet["indicators"][k]) for k in ("sma_20","sma_50","sma_200") if packet["indicators"][k]}
    zones=[dict(lower=z["lower"],upper=z["upper"],position="BELOW" if price<z["lower"] else
                "ABOVE" if price>z["upper"] else "WITHIN",center_distance=distance(z["center"]))
           for z in packet["zones"].get("zones",[])]
    return {**result,"comparison_status":"SCOPED_BASIS_VERIFIED","averages":averages,"zones":zones,
            "comparison_evidence":attestation["evidence"]}


def contextual_tick(packet):
    if academic_mode():
        return {"status":"UNAVAILABLE"}
    tick=cached_tick(packet["symbol"])
    if full_mode():
        from mvp.academic_online import can_read_live, lane
        if can_read_live():
            quote=legacy.live_context(packet["symbol"],path=lane()/"academic_quotes.sqlite3")
            if quote.get("event_at") and quote["event_at"] >= (tick.get("event_at") or ""):
                # A one-shot worker closes before returning to the UI.
                tick=quote
        return {**tick,"status":"LAST_KNOWN" if tick.get("event_at") else "UNAVAILABLE"}
    try:
        evidence=json.loads((freeze.OUT/"LIVE_BASIS_ATTESTATIONS.json").read_bytes())
    except (OSError,ValueError):
        return tick
    for row in evidence if isinstance(evidence,list) else ():
        if isinstance(row,dict):
            selected=price_context(packet,tick,row)
            if selected.get("comparison_status")=="SCOPED_BASIS_VERIFIED":
                return selected
    return tick
