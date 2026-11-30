"""Independent trading activity, trend modes and evidence for STT 14 staging V2."""
from collections import Counter
from statistics import median, mean

from mvp import final_analysis as base

VERSION = "stt14-financial-v2"
MODES = {"SENSITIVE": .25, "BALANCED": .50, "CONSERVATIVE": .75}
DEFAULT = "BALANCED"
SHORT_LOOKBACK = 5
SHORT_THRESHOLDS = {"SENSITIVE": .15, "BALANCED": .30, "CONSERVATIVE": .45}
SIDEWAYS_ATR = base.Parameters().sideways_atr
TRADE = "TRADED_VALID"
NO_TRADE = {"NO_TRADE_CONFIRMED", "ZERO_VOLUME_VALID"}
ACTIVE = {TRADE, *NO_TRADE, "INVALID_OHLCV", "MISSING_UNEXPLAINED", "RESTRICTED_TRADING"}


def activity(states, bars, calendar, asof, *, regular=.95, intermittent=.80):
    """Use market-reference windows ending on as-of and eligible-session denominators."""
    reference = [d for d in calendar if d <= asof]
    eligible = [(d, states[d]) for d in reference if states.get(d) in ACTIVE]
    current = states.get(asof, "MARKET_CLOSED_OR_UNVERIFIED")
    windows = {}
    for width in (20, 60):
        dates = reference[-width:]
        counts = Counter(states.get(d) for d in dates if states.get(d) in ACTIVE)
        n = sum(counts.values())
        windows[str(width)] = dict(start=dates[0] if dates else None, end=asof, eligible=n,
            positive=counts[TRADE], zero=counts["ZERO_VOLUME_VALID"], no_trade=counts["NO_TRADE_CONFIRMED"],
            missing=counts["MISSING_UNEXPLAINED"], invalid=counts["INVALID_OHLCV"],
            frequency=counts[TRADE]/n if n else None)
    recent = eligible[-20:]
    recent_proven = len(recent)==20 and all(status=="NO_TRADE_CONFIRMED" for _,status in recent)
    frequency = windows["60"]["frequency"]
    known = sum(windows["60"][key] for key in ("positive","zero","no_trade"))
    if current == "SUSPENDED_CONFIRMED":
        classification = "SUSPENDED"
    elif recent_proven:
        classification = "NO_RECENT_TRADE"
    elif reference and len(eligible)<20 and (eligible or current=="PRE_LISTING_VERIFIED"):
        classification = "SHORT_HISTORY"
    elif frequency is None or not known:
        classification = "UNKNOWN"
    else:
        classification = "REGULAR" if frequency>=regular else "INTERMITTENT" if frequency>=intermittent else "INFREQUENT"
    march = [row for row in bars if row[0] <= asof]
    observation = march[-1][0] if march else None
    trade = next((d for d,s in reversed(eligible) if s==TRADE),None)
    tail = march[-20:]
    values = [base.num(row[6]) for row in tail if len(row)>6 and row[6] is not None]
    age = lambda day: sum(d>day for d in reference) if day else None
    return dict(classification=classification,status=current,windows=windows,
                provisional=classification in {"REGULAR","INTERMITTENT","INFREQUENT"} and windows["60"]["eligible"]<60,
                eligible_history=len(eligible),latest_observation=observation,last_observed_trade=trade,
                observation_age=age(observation),trade_age=age(trade),
                median_volume20=median(float(row[5]) for row in tail) if tail else None,
                median_matched_value20=median(values) if values and len(values)==len(tail) and all(v is not None and v>=0 for v in values) else None,
                value_basis="SSI_REPORTED_MATCHED_VALUE_UNIT_UNVERIFIED",
                median_window=[tail[0][0],tail[-1][0],len(tail)] if tail else None)


def horizon(close, average, shift, threshold, structure):
    if close is None or average is None or shift is None:
        return dict(state="UNKNOWN",close=close,average=average,displacement=shift,threshold=threshold,
                    reason="INSUFFICIENT_HORIZON_EVIDENCE",structure=structure)
    if close>average and shift>threshold:
        state, reason = "RISING", "CLOSE_ABOVE_RISING_AVERAGE"
    elif close<average and shift<-threshold:
        state, reason = "FALLING", "CLOSE_BELOW_FALLING_AVERAGE"
    elif abs(shift)<=threshold:
        state, reason = "RELATIVELY_FLAT", "AVERAGE_WITHIN_DEAD_BAND"
    else:
        state, reason = "MIXED", "PRICE_AVERAGE_DIRECTION_CONFLICT"
    return dict(state=state,close=close,average=average,displacement=shift,threshold=threshold,
                reason=reason,structure=structure)


def evaluate(close, sma20, sma50, displacement20, displacement50, atr, structure, mode):
    threshold=MODES[mode]
    short=horizon(close,sma20,displacement20,SHORT_THRESHOLDS[mode],structure)
    medium=horizon(close,sma50,displacement50,threshold,structure)
    resolvable=all(v is not None for v in (close,sma20,sma50,displacement50,atr)) and atr>0
    rising=bool(resolvable and close>sma20>sma50)
    falling=bool(resolvable and close<sma20<sma50)
    flat=bool(resolvable and abs(displacement50)<=threshold)
    near=bool(resolvable and abs(sma20-sma50)<=SIDEWAYS_ATR*atr)
    in_range=structure=="RANGE_BOUND"
    up=bool(resolvable and displacement50>threshold)
    down=bool(resolvable and displacement50<-threshold)
    conditions=dict(up_alignment=rising,down_alignment=falling,slope_above=up,slope_below=down,
                    slope_flat=flat,ma_near=near,range_confirmed=in_range)
    reason=[]
    if not resolvable:
        state="UNKNOWN"
        reason.append("MISSING_TREND_FEATURES")
    elif rising and up:
        state="UPTREND"
        reason.append("UP_ALIGNMENT_AND_SLOPE")
    elif falling and down:
        state="DOWNTREND"
        reason.append("DOWN_ALIGNMENT_AND_SLOPE")
    elif flat and near and in_range:
        state="SIDEWAYS"
        reason.append("MA_NEAR_FLAT_AND_RANGE")
    else:
        state="MIXED"
        if {short["state"],medium["state"]}=={"RISING","FALLING"}:
            reason.append("SHORT_TERM_MEDIUM_TERM_CONFLICT")
        if rising and not up or falling and not down or flat:
            reason.append("SMA50_SLOPE_NOT_CONFIRMED")
        if not rising and not falling:
            reason.append("PRICE_MA_ALIGNMENT_CONFLICT")
        if flat and near and not in_range:
            reason.append("FLAT_SLOPE_WITHOUT_RANGE_CONFIRMATION")
        if rising and structure=="LOWER_HIGHS_LOWER_LOWS" or falling and structure=="HIGHER_HIGHS_HIGHER_LOWS":
            reason.append("STRUCTURE_CONFLICT")
        if not reason:
            reason.append("UNRESOLVED_MIXED")
    return dict(state=state,mode=mode,threshold=threshold,slope=displacement50,structure=structure,
                reasons=reason,conditions=conditions,short=short,medium=medium)


def add_evidence(packet, states, bars, calendar, repairs=()):
    """Enrich a V1 packet using its prefix and preserved statistical features."""
    day=packet["as_of"]
    rows=[r for r in bars if r[0]<=day]
    activity_view=activity(states,rows,calendar,day)
    indicators=packet["indicators"]
    close=float(rows[-1][4]) if rows else None
    atr=indicators["atr_14"]
    sma20=indicators["sma_20"]
    s20=(sma20-mean(float(r[4]) for r in rows[-25:-5]))/atr if atr and sma20 is not None and len(rows)>=25 else None
    old=packet["trend"]
    inputs=(close,sma20,indicators["sma_50"],s20,old.get("slope"),atr,old.get("structure","INSUFFICIENT_STRUCTURE"))
    variants={mode:evaluate(*inputs,mode) for mode in MODES}
    ready=("HISTORICAL_ONLY" if activity_view["observation_age"] else
           "INSUFFICIENT" if variants[DEFAULT]["state"]=="UNKNOWN" else
           "LIMITED" if packet["quality"]["data_quality"]=="LIMITED" else "READY")
    if activity_view["observation_age"] is None:
        ready="INSUFFICIENT"
    flags=[r for r in repairs if r<=day]
    result={**packet,"engine_version":VERSION,"schema_version":2,"trend_modes":variants,
            "trading_activity_v2":activity_view,"analytical_readiness":ready,"reference_close":close,
            "observed_volume":float(rows[-1][5]) if rows else None,"manual_repair_dates":flags}
    if flags:
        result["limitations"]=[*packet["limitations"],"MANUAL_DERIVED_OHLC"]
    return result


def select(packet, mode, method=None):
    trend=packet["trend_modes"][mode]
    old=packet["trend"]
    concerns={"TREND_STRUCTURE","TREND_OBV","D1_W1","TREND_MOMENTUM","RECOVERY_BELOW_SMA200","HIGH_VOLATILITY_MIXED"}
    conflicts=[c for c in packet["conflicts"] if c not in concerns]
    state,shape=trend["state"],trend["structure"]
    methods=packet["obv"].get("methods",{})
    slope=methods.get("SLOPE")
    momentum=packet["momentum"].get("histogram_state")
    checks={
        "TREND_STRUCTURE":state=="UPTREND" and shape=="LOWER_HIGHS_LOWER_LOWS" or state=="DOWNTREND" and shape=="HIGHER_HIGHS_HIGHER_LOWS",
        "TREND_OBV":method in (None,"SLOPE") and slope is not None and (state=="UPTREND" and slope<0 or state=="DOWNTREND" and slope>0),
        "D1_W1":{state,packet["weekly"]["state"]}=={"UPTREND","DOWNTREND"},
        "TREND_MOMENTUM":state=="UPTREND" and momentum in {"POSITIVE_CONTRACTING","NEGATIVE_EXPANDING"},
        "RECOVERY_BELOW_SMA200":state=="UPTREND" and packet["sma200_context"]=="BELOW",
        "HIGH_VOLATILITY_MIXED":state in {"MIXED","SIDEWAYS"} and packet["volatility"].get("state")=="HIGH",
    }
    conflicts.extend(key for key, condition in checks.items() if condition)
    obv=packet["obv"]
    if method and methods:
        obv={**obv,"mode":"SELECTED_METHOD","methods":{method:methods[method]}}
    return {**packet,"trend":{**old,**trend},"trend_mode":mode,"obv":obv,"conflicts":conflicts}
