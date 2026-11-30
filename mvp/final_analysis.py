"""Versioned descriptive STT 14 engine over observed sessions."""
from dataclasses import asdict, dataclass
from datetime import date, timedelta
import math

import numpy as np
import pandas as pd

from technical_indicators_v2 import calculate_indicators

VERSION = "stt14-financial-v1"
COLUMNS = ("sma_20", "sma_50", "sma_200", "rsi_14", "macd", "macd_signal", "macd_histogram",
           "vma_20", "rvol", "obv", "atr_14", "atr_percent", "observed_return")
OBV_METHODS = ("SLOPE", "NOBV20", "MOVING_AVERAGE", "PRICE_CONFIRMATION", "BREAKOUT", "DIVERGENCE")


@dataclass(frozen=True)
class Parameters:
    slope: float = .5
    sideways_atr: float = .5
    zone_atr: float = .5
    obv_breakout: int = 20
    pivot_separation: int = 5
    pivot_max_distance: int = 50
    momentum_window: int = 3


def num(value):
    return float(value) if pd.notna(value) and math.isfinite(float(value)) else None


def frame(rows):
    data = pd.DataFrame.from_records(rows, columns=("date", "open", "high", "low", "close", "volume"))
    for name in ("open", "high", "low", "close", "volume"):
        data[name] = data[name].astype(float)
    if not data.date.is_monotonic_increasing or data.date.duplicated().any():
        raise ValueError("Observations must have unique dates in chronological order")
    return data


def features(data):
    if data.empty:
        return data.reindex(columns=[*data.columns, *COLUMNS])
    result = calculate_indicators(data)
    result["sma_200"] = result.close.rolling(200).mean()
    result["rvol"] = result.volume / result.vma_20.where(result.vma_20 > 0)
    result["observed_return"] = result.close.pct_change(fill_method=None)
    return result


def pivots(data, widths=(3, 5)):
    """Strict extrema reject ties. A pivot is available only at confirmation."""
    dates = data.date.tolist()
    highs, lows = data.high.to_numpy(), data.low.to_numpy()
    found = []
    for w in widths:
        for i in range(w, len(dates)-w):
            for kind, values in (("HIGH", highs), ("LOW", lows)):
                center = values[i]
                neighbors = np.r_[values[i-w:i], values[i+1:i+w+1]]
                if (center > neighbors.max() if kind == "HIGH" else center < neighbors.min()):
                    found.append(dict(kind=kind, width=w, index=i, date=dates[i],
                                      confirmed=dates[i+w], value=float(center)))
    return sorted(found, key=lambda item: (item["confirmed"], item["date"], item["width"], item["kind"]))


def structure(swings):
    pair = {}
    for kind in ("HIGH", "LOW"):
        values = [x["value"] for x in swings if x["kind"] == kind and x["width"] == 3]
        if len(values)<2:
            return "INSUFFICIENT_STRUCTURE"
        pair[kind] = np.sign(values[-1]-values[-2])
    if all(v>0 for v in pair.values()):
        return "HIGHER_HIGHS_HIGHER_LOWS"
    if all(v<0 for v in pair.values()):
        return "LOWER_HIGHS_LOWER_LOWS"
    return "RANGE_BOUND" if pair["HIGH"]<=0<=pair["LOW"] else "MIXED_STRUCTURE"


def trend(data, shape, cfg):
    if len(data)<60:
        return dict(state="UNKNOWN", structure=shape, slope=None)
    row=data.iloc[-1]
    atr=num(row.atr_14)
    if atr is None or atr<=0:
        return dict(state="UNKNOWN",structure=shape,slope=None)
    slope=float((row.sma_50-data.sma_50.iloc[-11])/atr)
    state = "MIXED"
    if row.close>row.sma_20>row.sma_50 and slope>cfg.slope:
        state="UPTREND"
    elif row.close<row.sma_20<row.sma_50 and slope < -cfg.slope:
        state="DOWNTREND"
    elif abs(row.sma_20-row.sma_50)<=cfg.sideways_atr*atr and abs(slope)<=cfg.slope and shape=="RANGE_BOUND":
        state="SIDEWAYS"
    return dict(state=state,structure=shape,slope=slope)


def momentum(data, cfg):
    rsi=num(data.rsi_14.iloc[-1])
    rsi_state=("UNAVAILABLE" if rsi is None else "OVERBOUGHT" if rsi>=70 else "OVERSOLD" if rsi<=30
               else "UP" if rsi>50 else "DOWN" if rsi<50 else "NEUTRAL")
    hist=data.macd_histogram.dropna().tail(cfg.momentum_window)
    latest=num(data.macd_histogram.iloc[-1])
    state="UNAVAILABLE"
    if len(hist)==cfg.momentum_window and latest is not None:
        previous=float(hist.iloc[0])
        if latest*previous<0:
            state="CROSSED_ZERO"
        elif latest==0 or math.isclose(latest,previous,abs_tol=1e-10,rel_tol=.01):
            state="STABLE"
        else:
            state=("POSITIVE_" if latest>0 else "NEGATIVE_")+("EXPANDING" if abs(latest)>abs(previous) else "CONTRACTING")
    return dict(rsi=rsi,rsi_state=rsi_state,histogram=latest,histogram_state=state)


def volume_state(data):
    rvol=num(data.rvol.iloc[-1])
    state=("UNAVAILABLE" if rvol is None else "LOW" if rvol<.8 else "NORMAL" if rvol<1.2
           else "HIGH" if rvol<2 else "VERY_HIGH")
    return dict(state=state,rvol=rvol,observed_return=num(data.observed_return.iloc[-1]))


def volatility(data):
    atr=num(data.atr_percent.iloc[-1])
    prior=data.atr_percent.iloc[:-1].dropna().tail(252)
    if len(prior)<60 or atr is None:
        return dict(state="UNAVAILABLE",atr_percent=atr,count=len(prior),p25=None,p75=None)
    lo,hi=(float(x) for x in prior.quantile([.25,.75]))
    return dict(state="LOW" if atr<lo else "HIGH" if atr>hi else "NORMAL",
                atr_percent=atr,count=len(prior),p25=lo,p75=hi,short_reference=len(prior)<252,degenerate=lo==hi)


def obv(data, swings, cfg, method=None):
    if method is not None and method not in OBV_METHODS:
        raise ValueError("Unsupported OBV method")
    ob=data.obv
    slope=float(np.polyfit(np.arange(20),ob.iloc[-20:]-ob.iloc[-20],1)[0]) if len(ob)>=20 else None
    baseline=float(data.volume.tail(20).sum()) if len(ob)>=21 else 0.0
    normalized=float((ob.iloc[-1]-ob.iloc[-21])/baseline) if baseline>0 else None
    if normalized is not None and abs(normalized)>1+1e-10:
        raise ValueError("NOBV outside permitted range")
    price=np.sign(data.close.iloc[-1]-data.close.iloc[-20]) if len(ob)>=20 else None
    direction=np.sign(slope) if slope is not None else None
    confirmation=("UNAVAILABLE" if not price or not direction else "AGREE_UP" if price==direction==1
                  else "AGREE_DOWN" if price==direction==-1 else "DISAGREE")
    prior=ob.iloc[:-1].tail(cfg.obv_breakout)
    breakout=("UNAVAILABLE" if len(prior)<cfg.obv_breakout else "ABOVE" if ob.iloc[-1]>prior.max()
              else "BELOW" if ob.iloc[-1]<prior.min() else "WITHIN")
    divergence=[]
    for kind in ("LOW","HIGH"):
        hits=[x for x in swings if x["kind"]==kind and x["width"]==3]
        if len(hits)<2:
            continue
        a,b=hits[-2:]
        distance=b["index"]-a["index"]
        if not cfg.pivot_separation<=distance<=cfg.pivot_max_distance:
            continue
        dprice=b["value"]-a["value"]
        dobv=ob.iloc[b["index"]]-ob.iloc[a["index"]]
        if (kind=="LOW" and dprice<0<dobv) or (kind=="HIGH" and dprice>0>dobv):
            divergence.append(dict(direction="BULLISH" if kind=="LOW" else "BEARISH",pivots=[a,b]))
    values={"SLOPE":slope,"NOBV20":normalized,
            "MOVING_AVERAGE":float((ob.iloc[-20:]-ob.iloc[-1]).mean()*-1) if len(ob)>=20 else None,
            "PRICE_CONFIRMATION":confirmation,"BREAKOUT":breakout,
            "DIVERGENCE":{"status":"EXPERIMENTAL","events":divergence}}
    return dict(mode="SELECTED_METHOD" if method else "DEFAULT_COMPOSITE",
                methods={method:values[method]} if method else values, evidence_family="OBV")


def weekly(data, calendar, asof):
    keys={d:(date.fromisoformat(d)-timedelta(days=date.fromisoformat(d).weekday())).isoformat() for d in calendar}
    expected={}
    for d,key in keys.items():
        expected.setdefault(key,[]).append(d)
    raw=data[data.date.isin(keys)].assign(week=lambda t:t.date.map(keys))
    output=[]
    for key,group in raw.groupby("week",sort=True):
        last_ref=expected[key][-1]
        anchor=date.fromisoformat(key)
        # The final frozen partial week cannot be treated as complete without a calendar beyond cutoff.
        known_week = anchor+timedelta(days=4)<=date.fromisoformat(calendar[-1])
        output.append(dict(week=key,date=group.date.iloc[-1],open=float(group.open.iloc[0]),high=float(group.high.max()),
                           low=float(group.low.min()),close=float(group.close.iloc[-1]),volume=float(group.volume.sum()),
                           count=len(group),expected=len(expected[key]),complete=known_week and last_ref<=asof))
    complete=[r for r in output if r["complete"]]
    w=pd.DataFrame(complete)
    if len(w)<20:
        return dict(state="UNKNOWN",latest=output[-1] if output else None,sma10=None,sma20=None,structure="INSUFFICIENT_STRUCTURE")
    a,b=float(w.close.tail(10).mean()),float(w.close.tail(20).mean())
    shape=structure(pivots(w,widths=(3,)))
    price=w.close.iloc[-1]
    state=("UPTREND" if price>a>b else "DOWNTREND" if price<a<b else
           "SIDEWAYS" if shape=="RANGE_BOUND" else "MIXED")
    return dict(state=state,latest=output[-1],sma10=a,sma20=b,structure=shape,last_completed=complete[-1]["date"])


def zones(data, swings, cfg):
    row=data.iloc[-1]
    atr=num(row.atr_14)
    prior={str(n):dict(high=float(data.high.iloc[-n-1:-1].max()),low=float(data.low.iloc[-n-1:-1].min()))
           for n in (20,50) if len(data)>n}
    result=dict(state="UNAVAILABLE",zones=[],prior_extrema=prior,
                dynamic={key:num(row[key]) for key in ("sma_20","sma_50")},breakout="UNAVAILABLE")
    if not atr:
        return result
    width=cfg.zone_atr*atr
    # A pivot confirmed at the evaluation close is descriptive evidence, not a pre-existing breakout threshold.
    anchors=sorted((x for x in swings if x["index"]>=len(data)-253),key=lambda x:x["value"])
    clusters=[]
    for point in anchors:
        if not clusters or point["value"]-clusters[-1][0]["value"]>2*width:
            clusters.append([])
        clusters[-1].append(point)
    levels=[]
    for cluster in clusters:
        center=float(np.mean([p["value"] for p in cluster]))
        unique={p["date"]:p for p in cluster}
        last=max(unique.values(),key=lambda x:x["date"])
        close_after=data.close.iloc[last["index"]+1:last["index"]+4]
        reaction=float(max(abs(close_after-last["value"]))) if len(close_after) else None
        levels.append(dict(center=center,lower=center-width,upper=center+width,pivots=cluster,
                           touch_count=len(unique),last_reaction_date=data.date.iloc[last["index"]+len(close_after)] if len(close_after) else None,
                           reaction_magnitude=reaction,timeframe="D1",status="MULTI_PIVOT" if len(unique)>1 else "SINGLE_PIVOT",
                           flags=["PRICE_BASIS_UNKNOWN"]))
    price=float(row.close)
    selected=sorted(levels,key=lambda z:abs(z["center"]-price))[:4]
    result["zones"]=selected
    if selected:
        closest=selected[0]
        delta=price-closest["center"]
        result.update(distance_pct=100*delta/price,distance_atr=delta/atr)
        result["state"]=("INSIDE_ZONE" if abs(delta)<=width else "NEAR_SUPPORT" if 0<delta<=2*width
                         else "NEAR_RESISTANCE" if -2*width<=delta<0 else "INSIDE_RANGE")
    if "20" in prior:
        limits=prior["20"]
        if price>limits["high"] or price<limits["low"]:
            result.update(state="ABOVE_RESISTANCE" if price>limits["high"] else "BELOW_SUPPORT",
                          breakout="EOD_CLOSE_CROSSED_PRIOR_RANGE")
        elif row.high>limits["high"] or row.low<limits["low"]:
            result["breakout"]="INTRADAY_CROSS_RETURNED_INSIDE"
        else:
            result["breakout"]="NO_CROSS"
    return result


def matched_returns(stock, benchmark, n):
    """Use matching date endpoints, and expose every common date for normalized charts."""
    shared=sorted(set(stock).intersection(benchmark))
    if len(shared)<n or not stock or shared[-1]!=max(stock):
        return None
    days=shared[-n:]
    first,last=days[0],days[-1]
    x,y=stock[first],benchmark[first]
    if x<=0 or y<=0:
        return None
    return dict(start=first,end=last,count=n,relative_pct=100*(stock[last]/x-benchmark[last]/y),
                stock_pct=100*(stock[last]/x-1),benchmark_pct=100*(benchmark[last]/y-1),
                normalized=[[d,100*stock[d]/x,100*benchmark[d]/y] for d in days],basis="COMPATIBILITY_UNVERIFIED")


def packet(symbol, data, calendar, asof, version, quality, benchmarks, *, cfg=Parameters(), method=None):
    data=features(data[data.date<=asof].reset_index(drop=True))
    output=dict(schema_version=1,engine_version=VERSION,dataset_version=version,symbol=symbol,timeframe="D1",as_of=asof,
                eod_date=None,live_timestamp=None,parameters=asdict(cfg),indicators=dict.fromkeys(COLUMNS),
                trend={"state":"UNKNOWN"},momentum={},volume={},obv={},volatility={},zones={},weekly={"state":"UNKNOWN"},
                sma200_context="UNAVAILABLE",market={},relative={},live={"status":"UNAVAILABLE"},quality=quality,
                conflicts=[],limitations=["PRICE_BASIS_UNKNOWN","HISTORICAL_EOD"],evidence_ids={})
    if quality["venue"]!="VERIFIED_HOSE_SCOPE":
        output["limitations"].append("VENUE_SCOPE_UNKNOWN")
    if quality["eligible_since_observation"]:
        output["limitations"].append("STALE_OBSERVATION")
    if data.empty:
        output["limitations"].append("NO_OBSERVATION")
    else:
        row=data.iloc[-1]
        output["eod_date"]=row.date
        swings=pivots(data.tail(262).reset_index(drop=True))
        offset=len(data)-min(len(data),262)
        swings=[dict(p,index=p["index"]+offset) for p in swings]
        shape=structure(swings)
        output.update(indicators={key:num(row[key]) for key in COLUMNS},trend=trend(data,shape,cfg),
                      momentum=momentum(data,cfg),volume=volume_state(data),obv=obv(data,swings,cfg,method),
                      volatility=volatility(data),zones=zones(data,swings,cfg),weekly=weekly(data,calendar,asof))
        if num(row.sma_200) is not None:
            output["sma200_context"]="ABOVE" if row.close>row.sma_200 else "BELOW" if row.close<row.sma_200 else "AT"
        stock=dict(zip(data.date,data.close))
        for name,series in benchmarks.items():
            series={d:c for d,c in series.items() if d<=asof}
            output["relative"][name]={str(n):matched_returns(stock,series,n) for n in (20,50,252)}
            if asof in series:
                ending=sorted(series)[-2:]
                output["market"][name]={"date":asof,"close":series[asof],
                    "observed_return":series[asof]/series[ending[0]]-1 if len(ending)==2 else None}
        state=output["trend"]["state"]
        obv_slope=output["obv"]["methods"].get("SLOPE")
        weekly_state=output["weekly"]["state"]
        hist=output["momentum"]["histogram_state"]
        benchmark_move=output["market"].get("VNINDEX",{}).get("observed_return")
        conflicts=(
            ("TREND_STRUCTURE",state=="UPTREND" and shape=="LOWER_HIGHS_LOWER_LOWS" or state=="DOWNTREND" and shape=="HIGHER_HIGHS_HIGHER_LOWS"),
            ("TREND_OBV",obv_slope is not None and (state=="UPTREND" and obv_slope<0 or state=="DOWNTREND" and obv_slope>0)),
            ("D1_W1",{state,weekly_state}=={"UPTREND","DOWNTREND"}),
            ("TREND_MOMENTUM",state=="UPTREND" and hist in {"POSITIVE_CONTRACTING","NEGATIVE_EXPANDING"}),
            ("RSI_MACD",output["momentum"]["rsi"] is not None and output["momentum"]["histogram"] is not None
             and (output["momentum"]["rsi"]-50)*output["momentum"]["histogram"]<0),
            ("VOLUME_AT_RESISTANCE",output["volume"]["state"] in {"HIGH","VERY_HIGH"} and output["zones"]["state"] in {"NEAR_RESISTANCE","ABOVE_RESISTANCE"}),
            ("RECOVERY_BELOW_SMA200",state=="UPTREND" and output["sma200_context"]=="BELOW"),
            ("HIGH_VOLATILITY_MIXED",state in {"MIXED","SIDEWAYS"} and output["volatility"]["state"]=="HIGH"),
            ("STOCK_MARKET",row.date==asof and benchmark_move is not None and pd.notna(row.observed_return) and benchmark_move*row.observed_return<0),
        )
        output["conflicts"]=[key for key,active in conflicts if active]
    output["evidence_ids"]={section:f"{symbol}:{asof}:{section}:v1" for section in
                            ("trend","momentum","volume","obv","volatility","zones","weekly","sma200_context",
                             "market","relative","live","quality","conflicts","limitations")}
    return output

