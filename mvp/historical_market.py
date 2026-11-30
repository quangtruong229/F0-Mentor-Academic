"""Read model for historical market summaries, separate from the publication lane."""
from collections import defaultdict, deque
from statistics import mean

from data_acquisition_v4 import topic14_refinement as freeze
from mvp import final_analysis as engine, refined_analysis as trends

VERSION = "historical-market-v1"
INDEX_FEATURES = ("sma_20", "sma_50", "sma_200", "rsi_14", "macd", "macd_signal", "macd_histogram")
STOCK_FEATURES = ("sma_20", "sma_50", "sma_200", "rsi_14", "rvol", "atr_percent")


def reconstruct(db, snapshot, first=None, last=None):
    """Project engine evidence in one date-ordered pass per symbol."""
    last = last or snapshot.cutoff
    calendar = [row[0] for row in db.execute("SELECT date FROM calendar WHERE date<=? ORDER BY date", (last,))]
    days = [day for day in calendar if first is None or day >= first]
    if not days:
        return
    wanted = set(days)
    previous = dict(zip(calendar[1:], calendar))
    indices = defaultdict(dict)
    benchmarks = {}
    for symbol in freeze.v1.INDEX:
        close = dict(db.execute("SELECT date,close FROM indices WHERE symbol=? AND date<=? ORDER BY date", (symbol,last)))
        benchmarks[symbol] = close
        frame = engine.features(engine.frame((d,c,c,c,c,0) for d,c in close.items()))
        for row in frame.itertuples(index=False):
            if row.date in wanted:
                prior = close.get(previous.get(row.date))
                indices[row.date][symbol] = dict(date=row.date,close=row.close,
                    change=row.close/prior-1 if prior else None,atr=None,
                    indicators={key:engine.num(getattr(row,key)) for key in INDEX_FEATURES})

    empty = {}
    absent = {}
    packets, moves = defaultdict(list), defaultdict(dict)
    observations, warmed = defaultdict(int), defaultdict(int)
    for symbol, start, venue in db.execute("SELECT symbol,start,venue FROM symbols ORDER BY symbol"):
        if symbol not in snapshot.symbols:
            continue
        raw = db.execute("SELECT date,open,high,low,close,volume FROM bars WHERE symbol=? AND date<=? ORDER BY date",(symbol,last)).fetchall()
        states = dict(db.execute("SELECT date,status FROM session_status WHERE symbol=? AND date<=?",(symbol,last)))
        frame = engine.features(engine.frame(raw))
        offset=max(0,len(frame)-262) if len(days)==1 else 0
        swings = iter(dict(p,index=p["index"]+offset) for p in engine.pivots(frame.iloc[offset:], widths=(3,)))
        upcoming = next(swings,None)
        pivots = {kind:deque(maxlen=2) for kind in ("HIGH","LOW")}
        eligible = deque(maxlen=60)
        shared = deque(maxlen=20)
        by_day = iter(enumerate(frame.itertuples(index=False)))
        current = next(by_day,None)
        close = {row[0]:float(row[4]) for row in raw}
        closes = list(close.values())
        benchmark = benchmarks["VNINDEX"]
        for day in calendar:
            status = states.get(day,"MARKET_CLOSED_OR_UNVERIFIED")
            if day >= start and status in freeze.v1.ACTIVE:
                eligible.append((day,status))
            bar = current if current and current[1].date==day else None
            if bar:
                i,row = bar
                current = next(by_day,None)
                while upcoming and upcoming["confirmed"] <= day:
                    pivots[upcoming["kind"]].append(upcoming)
                    upcoming = next(swings,None)
                if day in benchmark:
                    shared.append(day)
            if day not in wanted:
                continue
            if not bar:
                if status not in absent:
                    absent[status] = dict(symbol=None,eod_date=None,evaluation_session_status=status,
                        analytical_readiness="INSUFFICIENT",latest_close=None,indicators=empty,relative=empty,
                        trend=empty,trend_modes={m:{"state":"UNKNOWN","structure":None} for m in trends.MODES},
                        obv=empty,conflicts=(),momentum=empty,weekly={"state":"UNKNOWN"},sma200_context=None,volatility=empty)
                packets[day].append(absent[status])
                continue
            item = dict(symbol=symbol,eod_date=day if bar else None,evaluation_session_status=status,
                        analytical_readiness="INSUFFICIENT",latest_close=None,indicators={},relative={},
                        trend={},trend_modes=dict.fromkeys(trends.MODES,{"state":"UNKNOWN","structure":None}),obv=empty,
                        conflicts=(),momentum=empty,weekly={"state":"UNKNOWN"},sma200_context=None,volatility=empty)
            if bar:
                observations[day] += 1
            if bar and status==trends.TRADE:
                i,row = bar
                item["latest_close"] = row.close
                item["indicators"] = {key:engine.num(getattr(row,key)) for key in STOCK_FEATURES}
                prior = close.get(previous.get(day))
                moves[day][symbol] = row.close/prior-1 if prior else "INVALID_BASELINE"
                if len(shared)==20 and shared[-1]==day:
                    comparison=engine.matched_returns({d:close[d] for d in shared}, {d:benchmark[d] for d in shared},20)
                    if comparison:
                        item["relative"] = {"VNINDEX":{"20":{"relative_pct":comparison["relative_pct"]}}}
                atr=engine.num(row.atr_14)
                if i>=59 and atr and atr>0:
                    warmed[day]+=1
                    # Match packet()'s 262-bar pivot window and only use confirmed pivots.
                    shape=engine.structure([p for chain in pivots.values() for p in chain
                                            if p["index"]>=max(0,i-261)+p["width"]])
                    old=engine.trend(frame.iloc[i-59:i+1],shape,engine.Parameters())
                    grade=freeze.v1.quality(eligible,day,start,venue,day,[])["data_quality"]
                    item["analytical_readiness"]="LIMITED" if grade=="LIMITED" else "READY"
                    slope=(float(row.sma_20)-mean(closes[i-24:i-4]))/atr
                    item["trend_modes"] = {}
                    for mode in trends.MODES:
                        result=trends.evaluate(row.close,float(row.sma_20),float(row.sma_50),slope,old["slope"],atr,shape,mode)
                        item["trend_modes"][mode] = {"state":result["state"],"structure":shape}
            packets[day].append(item)
    for day in days:
        coverage=dict(same_day=observations[day], warm_up=warmed[day],
                      matched_trade=len(moves[day]), benchmarks=list(indices[day]))
        result=freeze.market(packets.pop(day),day,indices[day],moves[day])
        coverage["status"] = "HISTORICAL_RECONSTRUCTION" if observations[day] else "INSUFFICIENT_DATA"
        result["historical_coverage"]=coverage
        yield day,result
