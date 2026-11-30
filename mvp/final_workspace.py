"""Streamlit entry point and evidence presentation for STT 14."""
from datetime import date
from hashlib import sha256
import json
import re
import sqlite3

import streamlit as st

from data_acquisition_v4.runtime_paths import data_root, load_personal_environment
from mvp.presentation_format import date_vi, datetime_vi, number_vi


LABELS={
    "UPTREND":"xu hướng tăng","DOWNTREND":"xu hướng giảm","SIDEWAYS":"đi ngang","MIXED":"tín hiệu xu hướng đan xen",
    "UNKNOWN":"chưa đủ dữ liệu","LOW":"thấp","HIGH":"cao","VERY_HIGH":"rất cao","NORMAL":"bình thường",
    "UNAVAILABLE":"chưa có dữ liệu","OVERBOUGHT":"động lượng mạnh, RSI ở vùng quá mua",
    "OVERSOLD":"động lượng yếu, RSI ở vùng quá bán","UP":"nghiêng tăng","DOWN":"nghiêng giảm","NEUTRAL":"trung tính",
}


WARN={
    "ABT_VALUE_PRICE_BASIS_UNVERIFIED":"ABT 30/01/2024 có Value/Volume 35.600 ngoài Low–High 29.980–30.100. Cơ sở giá giữa các trường chưa xác minh. Dùng OHLCV cho phân tích kỹ thuật.",
    "MANUAL_DERIVED_OHLC":"Chuỗi có bản ghi OHLC đã hiệu chỉnh thủ công trong tầng dữ liệu dẫn xuất.",
    "PRICE_BASIS_UNKNOWN":"Chưa xác minh cơ sở điều chỉnh và đơn vị giá SSI lịch sử.",
    "VENUE_SCOPE_UNKNOWN":"Chưa xác minh toàn bộ giai đoạn giao dịch trên HOSE.",
    "STALE_OBSERVATION":"Giá quan sát thuộc phiên được ghi trên báo cáo. Dữ liệu đã trễ so với phiên đánh giá.",
    "PRICE_DISCONTINUITY_OBSERVED":"Có bước nhảy giá trong chuỗi. Chưa xác định được nguyên nhân.",
    "NO_OBSERVATION":"Cửa sổ này chưa có quan sát hợp lệ.",
    "HISTORICAL_EOD":"Các chỉ báo mô tả nến ngày đã lưu.",
}


CONFLICT={
    "TREND_STRUCTURE":"Cấu trúc đỉnh đáy chưa đồng thuận với xu hướng đường trung bình.",
    "TREND_OBV":"Hướng OBV trái chiều với xu hướng giá.",
    "D1_W1":"Khung ngày và khung tuần trái chiều.",
    "TREND_MOMENTUM":"Động lượng không đồng thuận với xu hướng giá.",
    "RSI_MACD":"RSI và histogram MACD nghiêng về hai hướng khác nhau.",
    "VOLUME_AT_RESISTANCE":"RVOL cao khi giá ở gần hoặc vượt vùng kháng cự.",
    "RECOVERY_BELOW_SMA200":"Xu hướng trung hạn tăng trong khi giá vẫn dưới SMA200.",
    "HIGH_VOLATILITY_MIXED":"Biến động cao trong khi xu hướng chưa rõ.",
    "STOCK_MARKET":"Biến động của cổ phiếu và VN-Index trái chiều trong ngày đánh giá.",
}


EDUCATION={
    "RSI":"RSI đo động lượng tương đối. Mức 70 và 30 mô tả vùng động lượng mạnh hoặc yếu, không tự quyết định một giao dịch.",
    "MACD":"MACD là EMA12 trừ EMA26. Histogram đo chênh lệch với EMA9 của MACD.",
    "RVOL":"RVOL20 chia volume của phiên quan sát cho trung bình 20 quan sát gồm phiên đó. Mức cao mô tả hoạt động tương đối.",
    "OBV":"OBV cộng hoặc trừ volume theo hướng đổi close. Dòng tích lũy phụ thuộc điểm bắt đầu và không xác định được nhà đầu tư nào giao dịch.",
    "ATR":"ATR% là ATR14 chia close. Nó mô tả biên độ tương đối và không có hướng.",
    "SMA":"SMA là trung bình trên các quan sát hợp lệ gần nhất. Một cửa sổ 20 quan sát có thể trải dài hơn 20 phiên lịch.",
    "GAP":"Khoảng trống có thể do nhiều nguyên nhân. Chỉ báo vẫn dùng các quan sát hợp lệ và không có nến tự sinh.",
}


def fmt(value, digits=2):
    return number_vi(value,digits)


def label(value):
    return LABELS.get(value,value)


def explain_facts(packet, topic="Toàn cảnh"):
    facts={}
    ids=packet["evidence_ids"]
    def put(key,value):
        facts[ids[key]]=value
    eod=packet["eod_date"]
    t=packet["trend"]
    put("trend",f"{packet['symbol']} · quan sát EOD {eod or 'chưa có'}. D1 {label(t['state'])}.")
    if packet["weekly"].get("latest"):
        weekly=packet["weekly"]
        last=weekly["latest"]
        put("weekly",f"W1 {label(weekly['state'])}. Tuần hiển thị {last['count']}/{last.get('eligible_expected',last['expected'])} quan sát đủ điều kiện.")
    m=packet["momentum"]
    if m:
        put("momentum",f"RSI14 {fmt(m['rsi'])} · {label(m['rsi_state'])}. MACD histogram {fmt(m['histogram'],4)}.")
    v=packet["volume"]
    if v:
        put("volume",f"RVOL20 {fmt(v['rvol'])} · {label(v['state'])}. Thay đổi close qua hai quan sát {fmt(v['observed_return']*100 if v['observed_return'] is not None else None)}%.")
    ob=packet["obv"].get("methods",{})
    if ob:
        if packet["obv"]["mode"]=="SELECTED_METHOD":
            method,result=next(iter(ob.items()))
            if method=="DIVERGENCE":
                text=("Có" if result["events"] else "Chưa có")+" phân kỳ theo pivot xác nhận. Phương pháp thử nghiệm."
            else:
                text=fmt(result,4) if isinstance(result,(int,float)) else label(result) if result else "Chưa có"
            put("obv",f"OBV · {method} · {text}.")
        else:
            direction=ob.get("SLOPE")
            word="chưa có" if direction is None else "tăng" if direction>0 else "giảm" if direction<0 else "phẳng"
            put("obv",f"Hướng OBV {word}, NOBV20 {fmt(ob.get('NOBV20'),4)}, đồng thuận giá {label(ob.get('PRICE_CONFIRMATION'))}.")
    vol=packet["volatility"]
    if vol:
        put("volatility",f"ATR% {fmt(vol['atr_percent'])} · {label(vol['state'])} theo {vol['count']} quan sát tham chiếu.")
    z=packet["zones"]
    if z and z["zones"]:
        closest=z["zones"][0]
        put("zones",f"Vùng gần nhất {fmt(closest['lower'])}–{fmt(closest['upper'])}, số pivot theo ngày {closest['touch_count']}. Trạng thái {z['state']}.")
    rel=packet["relative"].get("VNINDEX",{}).get("20")
    if rel:
        put("relative",f"Từ {rel['start']} đến {rel['end']}, chênh lệch biến động giá so với VN-Index trên cùng "
                       f"{rel['count']} ngày quan sát là {fmt(rel['relative_pct'])} điểm %. Cơ sở điều chỉnh còn chưa xác minh.")
    if packet["market"].get("VNINDEX"):
        index=packet["market"]["VNINDEX"]
        breadth=packet.get("market_breadth_context",{}).get("above_sma_50",{})
        ratio=breadth.get("value")
        context=(f" {fmt(100*ratio)}% trong {breadth['eligible']} mã đủ điều kiện của universe nghiên cứu đứng trên SMA50."
                 if ratio is not None else "")
        parts=[]
        for key,caption in (("VNINDEX","VN-Index"),("VN30","VN30")):
            info=packet["market"].get(key)
            if info:
                change=info["observed_return"]
                move=f", {change*100:+.2f}% so với phiên trước" if change is not None else ""
                parts.append(f"{caption} {fmt(info['close'])} điểm{move}")
        put("market",f"Phiên {index['date']} · "+" · ".join(parts)+"."+context)
    live=packet["live"]
    if live.get("price") is not None:
        put("live",f"SSI WebSocket · {live['status']} · {fmt(live['price'])} theo thang nguồn lúc {live['event_at']}.")
    quality=packet["quality"]
    cov=quality["coverage"]["60"]["information"]
    coverage=f"{cov*100:.2f}% độ phủ" if cov is not None else "chưa xác định độ phủ"
    elapsed=(f"Từ giá quan sát gần nhất đã qua {quality['market_since_observation']} phiên thị trường, gồm "
             f"{quality['eligible_since_observation']} phiên đủ điều kiện trong mẫu số." if eod else "Chưa có giá quan sát hợp lệ.")
    put("quality",f"Cửa sổ gần nhất {quality['data_quality']} · {coverage}. {elapsed}")
    if packet["conflicts"]:
        put("conflicts"," ".join(CONFLICT.get(key,key) for key in packet["conflicts"]))
    if packet.get("schema_version")==2:
        from mvp.refined_workspace import evidence_text
        facts.update(evidence_text(packet))
    if topic in EDUCATION:
        facts={k:v for k,v in facts.items() if k in {ids.get({"SMA":"trend","GAP":"quality","ATR":"volatility",
                                                            "RSI":"momentum","MACD":"momentum","RVOL":"volume","OBV":"obv"}[topic]),ids["quality"]}}
        facts[f"EDU:{topic}:v1"]=EDUCATION[topic]
    return facts


def offline_mentor_answer(snapshot, packet, method, question):
    from mvp import financial_narrative
    from mvp import refined_store as active_store
    from mvp.gemini_mentor import LESSONS, knowledge_topics, normalize, requested_dates, requested_symbols

    normalized=normalize(question)
    selected_method=None if method=="DEFAULT_COMPOSITE" else method
    symbols=requested_symbols(question, {"symbol":packet["symbol"],"known_symbols":snapshot.symbols})
    named_candidates=re.findall(r"(?i:\b(?:mã|ma|ticker|cổ phiếu|co phieu)\s+)([A-Z]{3})\b",question)
    missing=sorted(set(named_candidates)-set(snapshot.symbols)-set(LESSONS))
    if missing:
        return {"lines":["Chưa có mã "+", ".join(missing)+" trong bộ dữ liệu đang xem."],
                "limitations":[],"evidence_refs":[]}
    uncomputed=bool(re.search(r"\b(p/e|p/b|eps|gia tri noi tai|dinh gia noi tai|dong tien chiet khau|chiet khau dong tien|bollinger)\b",normalized))
    if uncomputed and not knowledge_topics(normalized):
        return {"lines":["Gói phân tích hiện tại chưa có kết quả cho chỉ tiêu đó. "
                         "Bạn có thể hỏi về xu hướng, RSI, MACD, khối lượng hoặc vùng giá."],
                "limitations":[],"evidence_refs":[]}
    dates=tuple(requested_dates(question,packet["as_of"]))
    as_of=dates[0] if dates else packet["as_of"]

    def load(symbol):
        if symbol==packet["symbol"] and as_of==packet["as_of"]:
            return packet
        raw=active_store.raw_packet(snapshot,symbol,as_of)
        return active_store.selected_packet(raw,snapshot,packet["trend_mode"],selected_method)

    if len(symbols)>4:
        return {"lines":["Hãy chọn tối đa bốn mã để đối chiếu trong cùng phiên."],"limitations":[],"evidence_refs":[]}
    if len(symbols)>1:
        lines=[f"Đối chiếu quan sát D1 ngày {as_of} · chế độ {packet['trend_mode']}."]
        refs=[]
        matched=[]
        limitations=["Các mã và dữ liệu đều là minh họa tổng hợp."] if active_store.academic_mode() else [
            "Chỉ báo dùng giá quan sát từ chuỗi nghiên cứu SSI. Cơ sở điều chỉnh giá chưa xác minh. "
            "Các số liệu này không xác nhận giá có thể khớp."]
        for symbol in symbols:
            try:
                target=load(symbol)
            except (ValueError,sqlite3.Error):
                lines.append(f"{symbol}: Chưa có gói bằng chứng tại phiên này.")
                continue
            if (target["symbol"]!=symbol or target["dataset_version"]!=packet["dataset_version"]
                    or target["as_of"]!=as_of):
                lines.append(f"{symbol}: Gói bằng chứng không khớp mã, revision hoặc phiên.")
                continue
            ids=target["evidence_ids"]
            if target["eod_date"]!=as_of:
                lines.append(f"{symbol}: Thiếu quan sát cùng phiên. Quan sát gần nhất: "
                             f"{target['eod_date'] or 'chưa có'}.")
                refs.append(ids["quality"])
                continue
            matched.append(target)
            limitations.extend(f"{symbol}: {note}" for note in financial_narrative.quality(target))
        if len(matched)>=2:
            comparison,areas=financial_narrative.compare_group(matched,normalized)
            lines.extend(comparison)
            refs.extend(p["evidence_ids"][area] for p in matched for area in (*areas,"quality","limitations"))
        elif len(matched)==1:
            target=matched[0]
            lines.append(f"{target['symbol']}: Có dữ liệu cùng phiên; cần quan sát của mã còn lại để đối chiếu.")
            refs.append(target["evidence_ids"]["quality"])
        return {"lines":lines,"limitations":limitations,"evidence_refs":refs}
    try:
        target=load(symbols[0] if symbols else packet["symbol"])
    except (ValueError,sqlite3.Error):
        return {"lines":[f"Chưa có gói bằng chứng cho mã yêu cầu tại phiên {as_of}."],
                "limitations":[],"evidence_refs":[]}
    reply=financial_narrative.answer(target,normalized)
    focus=financial_narrative.focus(normalized)
    families={"RSI":"dong luong","MACD":"dong luong","RVOL":"khoi luong","OBV":"obv",
              "ATR":"bien dong","SMA":"duong trung binh","SMA20":"duong trung binh","SMA50":"duong trung binh"}
    topics=tuple(dict.fromkeys(families[key] for key in knowledge_topics(normalized) if key in families))
    if len(topics)>1 and reply["evidence_refs"]!=[target["evidence_ids"]["quality"]] and focus in {"momentum","volume","volatility","obv","averages"} and "phan bien" not in normalized:
        details=[financial_narrative.answer(target,query) for query in topics[:4]]
        reply={"lines":[reply["lines"][0],*(line for item in details for line in item["lines"][1:]),
                       financial_narrative.synthesis(target)],
               "limitations":list(dict.fromkeys(note for item in details for note in item["limitations"])),
               "evidence_refs":list(dict.fromkeys([*(ref for item in details for ref in item["evidence_refs"]),
                    *(target["evidence_ids"][key] for key in ("trend","conflicts","quality"))]))}
    if focus=="dashboard":
        cutoff=active_store.last_eod(snapshot)
        reply["lines"]=[f"Thị trường đã công bố dữ liệu đến {cutoff}.",
                        financial_narrative.freshness_answer(target,cutoff,normalized)]
        if "do phu" in normalized or "nguong cong bo" in normalized:
            from data_acquisition_v4.topic14_automatic import MIN_COVERAGE
            reply["lines"].append(f"Ngưỡng công bố là {MIN_COVERAGE:.0%} mã đủ điều kiện, "
                                  "cùng các kiểm tra chỉ số, mã lõi và thứ tự phiên.")
    if uncomputed:
        reply["limitations"].append("Chỉ tiêu ngoài phạm vi kỹ thuật chưa được tính trong gói này.")
    return reply


def observation_reader(snapshot, packet):
    from mvp import refined_store as store

    def read(symbol):
        target=packet if symbol==packet["symbol"] else store.raw_packet(snapshot,symbol,packet["as_of"])
        observation=target.get("eod_date")
        return dict(observation=observation,
                    indicators={name:dict(last_valid=detail.get("latest") if target.get("indicators",{}).get(name) is not None else None,
                                          warmup=detail.get("warmup"),stage=detail.get("stage"))
                                for name,detail in target.get("indicator_readiness",{}).items()},
                    eod_freshness="SAME_SESSION" if observation==packet["as_of"] else "MISSING_OR_STALE",
                    realtime=target.get("live_timestamp"),
                    refs=[target["evidence_ids"]["quality"]])
    return read


def render_refined_mentor(snapshot,packet):
    from mvp import financial_narrative
    from mvp import refined_store as active_store
    from mvp.gemini_chat import render
    from mvp.gemini_mentor import normalize, requested_dates
    method=next(iter(packet["obv"]["methods"])) if packet["obv"].get("mode")=="SELECTED_METHOD" else "DEFAULT_COMPOSITE"
    facts=explain_facts(packet)
    dataset=("INDEPENDENT_SYNTHETIC" if active_store.academic_mode()
             else "ACADEMIC_FULL_SSI" if active_store.full_mode() else "PERSONAL_SSI")
    context=dict(dataset=dataset,
                 observation_reader=observation_reader(snapshot,packet),
                 history_start=active_store.legacy.freeze.START,
                 published_cutoff=active_store.last_eod(snapshot),session_status=packet.get("evaluation_session_status"),
                 symbol=packet["symbol"],known_symbols=snapshot.symbols,as_of=packet["as_of"],revision=packet["dataset_version"],
                 overlay_revision=packet.get("overlay_revision"),schema=packet["schema_version"],
                 trend_mode=packet["trend_mode"],obv_method=method,eod=packet["eod_date"],
                 as_of_timestamp=packet.get("as_of_timestamp"),
                 live=packet.get("live_timestamp"),quality=packet["quality"]["data_quality"],
                 activity=packet["trading_activity_v2"]["classification"],readiness=packet["analytical_readiness"],
                 evidence_ids=list(facts),fingerprint=sha256(json.dumps(facts,sort_keys=True).encode()).hexdigest())
    render(context,lambda question:offline_mentor_answer(snapshot,packet,method,question),key="gemini_v2",
           suggested=financial_narrative.suggestions(packet))


def main():
    from data_acquisition_v4 import topic14_final as baseline
    from mvp import refined_store as active, refined_workspace as review

    st.set_page_config(page_title="F0-Mentor · STT 14", layout="wide", initial_sidebar_state="collapsed")
    try:
        if not active.academic_mode() and not active.full_mode():
            data_root(required=True)
            load_personal_environment()
        files = active.operational_files()
        fingerprint = tuple((str(path), path.stat().st_mtime_ns) for path in files)
        snapshot = review.snapshot_cached(fingerprint)
        cutoff = active.last_eod(snapshot)
    except PermissionError:
        st.error("Không có quyền đọc analytical staging. Kiểm tra quyền đọc của tài khoản vận hành.")
        return
    except FileNotFoundError:
        st.error("Thiếu Academic Full Data Pack. Đặt F0_MENTOR_FULL_PACK theo README." if active.full_mode()
                 else "Thiếu file analytical staging. Kiểm tra manifest và database của revision.")
        return
    except active.SnapshotIntegrityError:
        st.error("Analytical staging không khớp checksum hoặc revision đã ghi nhận.")
        return
    except active.SnapshotManifestError:
        st.error("Manifest hoặc con trỏ revision của analytical staging không hợp lệ.")
        return
    except (OSError, ValueError, sqlite3.Error, KeyError):
        st.error("Chưa có analytical staging hợp lệ. Kiểm tra F0_MENTOR_DATA_ROOT, freeze và manifest.")
        return

    from mvp.product_workspace import main as product

    start = active.read_manifest(files[1]).get("start", baseline.START) if active.academic_mode() else baseline.START
    product(snapshot, cutoff, date.fromisoformat(start))
