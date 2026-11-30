"""STT 14 V2 snapshot and shared analytical read functions."""
from collections import Counter
import json

from data_acquisition_v4 import hose_full as full, topic14_final as v1
from mvp import final_analysis as engine, final_store, refined_analysis as v2


OUT=full.LANE/"stt14_final_v2"


DB=OUT/"analytical.sqlite3"


MANIFEST=OUT/"FINAL_DATA_MANIFEST_V2.json"


def atomic_json(path, data):
    text=json.dumps(data,indent=2,ensure_ascii=False,allow_nan=False)+"\n"
    temporary=path.with_suffix(path.suffix+".tmp")
    temporary.write_text(text,encoding="utf-8")
    temporary.replace(path)


def symbol_data(db, symbol, asof):
    rows=db.execute("SELECT date,open,high,low,close,volume,value FROM bars WHERE symbol=? AND date<=? ORDER BY date",
                    (symbol,asof)).fetchall()
    states=dict(db.execute("SELECT date,status FROM session_status WHERE symbol=? AND date<=? ORDER BY date",(symbol,asof)))
    repairs=[d for d, in db.execute("SELECT date FROM repair_registry WHERE symbol=? AND status LIKE 'ADMITTED%' ORDER BY date",(symbol,))]
    return rows,states,repairs


def enriched(db,snapshot,symbol,asof,calendar, original=None):
    rows,states,repairs=symbol_data(db,symbol,asof)
    item=original if original is not None and not any(d<=asof for d in repairs) else final_store.historical(db,snapshot,symbol,asof)
    item={**item,"dataset_version":snapshot.version,"latest_close":float(rows[-1][4]) if rows else None}
    return v2.add_evidence(item,states,rows,calendar,repairs)


def market(packets, day, indices, moves):
    output=v1.overview([v2.select(p,v2.DEFAULT) for p in packets],day,indices,moves)
    output["trend_modes"]={}
    for mode,threshold in v2.MODES.items():
        def exclusion(p):
            if p["eod_date"]!=day: return "OBSERVATION_NOT_CURRENT"
            if p["evaluation_session_status"]!="TRADED_VALID": return "NO_SAME_DAY_MATCHED_TRADE"
            if p["analytical_readiness"]!="READY": return "READINESS_"+p["analytical_readiness"]
            if p["trend_modes"][mode]["state"]=="UNKNOWN": return "INSUFFICIENT_TREND_FEATURES"
            return None
        reasons=Counter(exclusion(p) for p in packets)
        counts=Counter(p["trend_modes"][mode]["state"] for p in packets if not exclusion(p))
        eligible=reasons.pop(None,0)
        output["trend_modes"][mode]=dict(value=dict(counts) if eligible else None,eligible=eligible,
            excluded=len(packets)-eligible,exclusions=dict(reasons),mode=mode,threshold=threshold,as_of=day)
    output["metrics"]["trend_distribution"]=output["trend_modes"][v2.DEFAULT]
    return output
