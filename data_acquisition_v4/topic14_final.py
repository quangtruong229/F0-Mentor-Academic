"""STT 14 snapshot locations and shared analytical packet functions."""
from collections import Counter
from datetime import date
from statistics import median

from data_acquisition_v4 import hose_full as full
from data_acquisition_v4.runtime_paths import SOURCE
from mvp import final_analysis as engine

ROOT = SOURCE


START="2021-02-01"


END=full.CUTOFF.isoformat()


OUT=full.LANE/"stt14_final_v1"


DB=OUT/"analytical.sqlite3"


MANIFEST=OUT/"FINAL_DATA_MANIFEST.json"


INDEX=("VNINDEX","VN30")


ACTIVE={"TRADED_VALID","ZERO_VOLUME_VALID","NO_TRADE_CONFIRMED","INVALID_OHLCV","MISSING_UNEXPLAINED","RESTRICTED_TRADING"}


PROVENANCE="SSI_FASTCONNECT_V3"


def digest(path):
    return full.digest(path)


def index_indicators(series):
    f=engine.frame((d,c,c,c,c,0) for d,c in sorted(series.items()))
    values=engine.features(f)
    # Only expose close-based calculations. Placeholder geometry is internal and discarded.
    return {k:engine.num(values[k].iloc[-1]) for k in ("sma_20","sma_50","sma_200","rsi_14","macd","macd_signal","macd_histogram")}


def quality(status, asof, start, venue, date_last, volumes):
    available=[(d,state) for d,state in status if d<=asof and d>=start]
    eligible=[(d,state) for d,state in available if state in ACTIVE]
    coverage={}
    covered={"TRADED_VALID","ZERO_VOLUME_VALID","NO_TRADE_CONFIRMED"}
    valid={"TRADED_VALID","ZERO_VOLUME_VALID"}
    for width in (0,20,60,252):
        states=[v for _,v in (eligible[-width:] if width else eligible)]
        n=len(states)
        informational=sum(s in covered for s in states)
        coverage[str(width)]=dict(expected=n,information=informational/n if n else None,
                                  observed_trading=states.count("TRADED_VALID")/n if n else None,
                                  valid_observations=sum(s in valid for s in states)/n if n else None)
    ratio=coverage["60"]["information"]
    grade="N/A" if ratio is None else "PASS" if ratio>=.98 else "CAUTION" if ratio>=.90 else "LIMITED"
    since=[state for d,state in eligible if d>date_last]
    market_since=sum(d>date_last for d,_ in available)
    count=len(since)
    tail=volumes[-20:]
    z=sum(v==0 for v in tail)/len(tail) if tail else None
    activity="N/A" if z is None else "LIMITED" if z>.2 else "CAUTION" if z else "OBSERVED_ACTIVITY"
    return dict(venue=venue,coverage=coverage,data_quality=grade,trading_activity=activity,zero_volume_ratio=z,
                median_volume=median(tail) if tail else None,
                freshness="UNAVAILABLE" if not date_last else "LIMITED" if count>=3 else "CAUTION" if count else "AT_EVALUATION_SESSION",
                eligible_since_observation=count, market_since_observation=market_since,
                no_trade_since_observation=since.count("NO_TRADE_CONFIRMED"),
                unexplained_since_observation=since.count("MISSING_UNEXPLAINED"),
                confirmed_no_trade=sum(s=="NO_TRADE_CONFIRMED" for _,s in eligible),
                gap_max=longest_gap(eligible,valid),latest_observation=date_last or None,
                quote_time=None,api_updated_at=None,price_basis="PRICE_BASIS_UNKNOWN",
                denominator_scope="EVIDENCED_HOSE_SESSIONS" if venue=="VERIFIED_HOSE_SCOPE" else "PROVISIONAL_REFERENCE_SESSIONS")


def longest_gap(eligible,valid):
    streak=longest=0
    for _,state in eligible:
        streak=0 if state in valid else streak+1
        longest=max(longest,streak)
    return longest


def readiness(packet,data,status):
    latest=packet["eod_date"]
    cfg={"sma_20":20,"sma_50":50,"sma_200":200,"rsi_14":15,"macd":26,"macd_signal":34,
         "macd_histogram":34,"vma_20":20,"rvol":20,"obv":1,"atr_14":14,"atr_percent":14,"observed_return":2}
    ranges={}
    for key,min_count in cfg.items():
        rolling=key in ("sma_20","sma_50","sma_200","vma_20","rvol","observed_return")
        observed=data.tail(min_count) if rolling else data
        lo=observed.date.iloc[0] if not observed.empty else packet["as_of"]
        days=[(d,s) for d,s in status if lo<=d<=packet["as_of"] and s in ACTIVE]
        recursive=key in {"rsi_14","macd","macd_signal","macd_histogram","atr_14","atr_percent"}
        value=packet["indicators"][key]
        n=len(observed)
        stage=("INSUFFICIENT_OBSERVATIONS" if n<min_count else "UNAVAILABLE" if value is None else
               "HISTORICAL_ONLY" if packet["quality"]["eligible_since_observation"] else
               "AFFECTED_BY_DATA_QUALITY" if packet["quality"]["data_quality"]=="LIMITED" else
               "READY_SHORT_HISTORY" if recursive and n<250 else "READY")
        ranges[key]=dict(stage=stage,observations=n,expected=len(days),missing=len(days)-n,
                         max_gap=longest_gap(days,{"TRADED_VALID","ZERO_VOLUME_VALID"}),
                         start=lo,end=packet["as_of"],zero_volume=int((observed.volume==0).sum()),
                         latest=latest,warmup="SHORT" if recursive and n<250 else "MET" if recursive else "N/A")
    return ranges


def apply_time_gates(item, previous_session, previous_observation):
    quality_state=item["quality"]
    elapsed=quality_state["market_since_observation"]
    if item["eod_date"] and elapsed:
        quality_state["freshness"]="LIMITED" if elapsed>=3 else "CAUTION"
        if "STALE_OBSERVATION" not in item["limitations"]:
            item["limitations"].append("STALE_OBSERVATION")
        for indicator in item["indicator_readiness"].values():
            if indicator["stage"] not in {"UNAVAILABLE","INSUFFICIENT_OBSERVATIONS"}:
                indicator["stage"]="HISTORICAL_ONLY"
    if previous_session!=previous_observation and "STOCK_MARKET" in item["conflicts"]:
        item["conflicts"].remove("STOCK_MARKET")
    return item


def make_packet(symbol, data, calendar, statuses, asof, version, scope, start, benchmark, method=None, cfg=engine.Parameters()):
    data=data[data.date<=asof].reset_index(drop=True)
    latest=data.date.iloc[-1] if len(data) else ""
    effective=[d for d,s in statuses if s in ACTIVE]
    q=quality(statuses,asof,start,scope,latest,data.volume.tolist())
    item=engine.packet(symbol,data,calendar,asof,version,q,benchmark,method=method,cfg=cfg)
    if item["weekly"].get("latest"):
        week=item["weekly"]["latest"]
        week["eligible_expected"]=sum(week["week"]<=d<=min(asof,(date.fromisoformat(week["week"])+engine.timedelta(days=6)).isoformat()) for d in effective)
    item["indicator_readiness"]=readiness(item,data,statuses)
    item["as_of_timestamp"]=asof+"T15:00:00+07:00"
    item["timestamp_meaning"]="END_OF_SESSION_LABEL_NOT_API_RECEIPT"
    item["current_signal_allowed"]=False
    item["source"]=PROVENANCE
    previous_market=next((d for d in reversed(calendar) if d<asof),None)
    previous_stock=data.date.iloc[-2] if len(data)>=2 else None
    return apply_time_gates(item,previous_market,previous_stock)


def overview(packets, asof, index_values, movement):
    eligible=[x for x in packets if x["eod_date"]==asof]
    only_traded=[x for x in eligible if movement.get(x["symbol"]) is not None]
    trend=Counter(x["trend"]["state"] for x in only_traded if x["trend"]["state"]!="UNKNOWN")
    def metric(values,value):
        n=len(values)
        return dict(value=value(values) if n else None,eligible=n,excluded=len(packets)-n,
                    exclusions={"NO_MATCHED_TRADE_OR_NO_SAME_DAY_OBSERVATION":len(packets)-len(only_traded),
                                "MISSING_REQUIRED_INDICATOR_OR_COMPARABLE_WINDOW":len(only_traded)-n})
    results={}
    for key,sign in (("advance",1),("decline",-1),("unchanged",0)):
        values=[movement[x["symbol"]] for x in only_traded if movement[x["symbol"]]!="INVALID_BASELINE"]
        results[key]=metric(values,lambda seq:sum((v>0)-(v<0)==sign for v in seq))
    for window in (20,50,200):
        pairs=[(x["latest_close"],x["indicators"][f"sma_{window}"]) for x in only_traded if x["indicators"][f"sma_{window}"] is not None]
        results[f"above_sma_{window}"]=metric(pairs,lambda seq:sum(c>m for c,m in seq)/len(seq))
    for key in ("rsi_14","rvol","atr_percent"):
        vals=[x["indicators"][key] for x in only_traded if x["indicators"][key] is not None]
        results[f"median_{key}"]=metric(vals,median)
        if key=="rvol":
            results["high_rvol"]=metric(vals,lambda seq:sum(v>=1.2 for v in seq))
    values=[x["relative"]["VNINDEX"]["20"]["relative_pct"] for x in only_traded if x["relative"].get("VNINDEX",{}).get("20")]
    results["outperform_vnindex_20"]=metric(values,lambda seq:sum(v>0 for v in seq)/len(seq))
    results["trend_distribution"]=metric(list(trend.elements()),lambda seq:dict(Counter(seq)))
    day_states=Counter(x["evaluation_session_status"] for x in packets)
    return dict(date=asof,source=PROVENANCE,universe="RESEARCH_CANDIDATES_NOT_HISTORICAL_CONSTITUENTS",
                count=len(packets),indices=index_values,metrics=results,session_states=dict(day_states),
                no_trade=day_states["NO_TRADE_CONFIRMED"],zero_match_records=day_states["ZERO_VOLUME_VALID"],
                unexplained=day_states["MISSING_UNEXPLAINED"],official_breadth=None)
