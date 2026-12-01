"""Streamlit product presentation for the existing STT 14 V2 launcher."""
from datetime import date
from html import escape
from math import isfinite
import os
import sqlite3

import streamlit as st

from data_acquisition_v4.topic14_automatic import MIN_COVERAGE, SUPPLEMENTAL_CLOSURES
from mvp import financial_narrative, final_analysis, final_store, product_charts, product_theme, refined_analysis
from mvp import refined_store as store, refined_workspace as review
from mvp.presentation_format import date_vi, datetime_vi, number_vi, percent_vi


PAGES = ("Tổng quan thị trường", "Phân tích cổ phiếu", "So sánh cổ phiếu", "AI Mentor")
TREND = {
    "UPTREND": ("Xu hướng tăng", "↗", "up"), "DOWNTREND": ("Xu hướng giảm", "↘", "down"),
    "MIXED": ("Xu hướng đan xen", "⇄", "mixed"), "SIDEWAYS": ("Đi ngang", "↔", "sideways"),
    "UNKNOWN": ("Chưa xác định", "·", "sideways"),
}
QUALITY = {"PASS": "Dữ liệu hợp lệ", "CAUTION": "Cần thận trọng", "LIMITED": "Hạn chế"}
OBV = {
    "DEFAULT_COMPOSITE": "OBV tổng hợp", "SLOPE": "Độ dốc OBV", "NOBV20": "OBV chuẩn hóa 20",
    "MOVING_AVERAGE": "Đường trung bình OBV", "PRICE_CONFIRMATION": "Đồng thuận với giá",
    "BREAKOUT": "Vượt biên OBV", "DIVERGENCE": "Phân kỳ OBV",
}
KPI = (
    ("above_sma_20", "Trên SMA20", "%"), ("above_sma_50", "Trên SMA50", "%"),
    ("above_sma_200", "Trên SMA200", "%"), ("median_rsi_14", "RSI14 trung vị", ""),
    ("median_rvol", "RVOL20 trung vị", "×"), ("high_rvol", "RVOL20 từ 1,2", "count"),
    ("median_atr_percent", "ATR% trung vị", "ATR"),
    ("outperform_vnindex_20", "Vượt VN-Index · 20 quan sát", "%"),
)
KPI_KNOWLEDGE = {
        "median_rsi_14": "KBV1:RSI", "median_rvol": "KBV1:RVOL", "high_rvol": "KBV1:RVOL",
        "median_atr_percent": "KBV1:ATR", "outperform_vnindex_20": "KBV1:RELATIVE",
    }
EOD_STATUS = {
    "NO_UPDATE_ATTEMPT": "Chưa ghi nhận lần cập nhật", "NO_DUE_SESSION": "Chưa đến phiên cần cập nhật",
    "MARKET_CLOSED": "Thị trường nghỉ giao dịch",
    "EOD_LOCAL_PUBLICATION_VERIFIED": "Đã công bố từ dữ liệu SSI đã lưu",
    "SSI_NOT_READY": "SSI chưa có đủ dữ liệu", "PARTIAL": "Đã nhận một phần dữ liệu",
    "EOD_LIVE_UPDATE_VERIFIED": "Đã công bố", "FAILED": "Cập nhật lỗi",
}


def number(value, digits=2):
    return number_vi(value,digits)


def percent(value, *, signed=False):
    if value is None:
        return "Chưa có"
    formatted=percent_vi(value*100,2)
    if signed and value>0:
        formatted="+"+formatted
    return formatted


def grid(items, columns, *, lead=False, compact_title=None, explanations=None):
    cards = []
    for index, (title, value, note, tone) in enumerate(items):
        info = ""
        if explanations is not None:
            ident = f"market-kpi-{index}"
            body = f"<strong>{escape(title)}</strong><span>{escape(explanations[index])}</span>"
            info = (f'<button class="p-kpi-info" popovertarget="{ident}-tap" aria-describedby="{ident}" '
                    f'aria-label="{escape(title, quote=True)} · Giải thích">ⓘ</button>'
                    f'<div class="p-kpi-popover" id="{ident}-tap" popover>{body}</div>')
        variant = " p-card--lead" if lead else " p-card--compact-value" if title == compact_title else ""
        anchor = f";anchor-name:--{ident}" if explanations is not None else ""
        knowledge = ""
        if explanations is not None:
            refs = KPI_KNOWLEDGE.get(KPI[index][0], "KBV1:SMA / KBV1:BREADTH")
            knowledge = f' data-knowledge-ref="{escape(refs, quote=True)}"'
        card = (f'<article class="p-card{variant}" style="--tone:var(--p-{tone}){anchor}"{knowledge}>'
                f'<div class="p-card-title">{escape(title)}{info}</div><div class="p-card-value">{escape(value)}</div>'
                f'<div class="p-card-note">{escape(note)}</div></article>')
        if explanations is not None:
            tip = f'<div class="p-kpi-tip" style="position-anchor:--{ident}" id="{ident}" role="tooltip">{body}</div>'
            card = f'<div class="p-kpi-slot">{card}{tip}</div>'
        cards.append(card)
    st.html(f'<div class="p-grid" style="--count:{columns}">{"".join(cards)}</div>')


def trend_counts(record):
    counts = record["value"] or {}
    return {state: counts.get(state, 0) for state in TREND}


def breadth_counts(metrics):
    rows = [metrics[key] for key in ("advance", "decline", "unchanged")]
    return tuple(row["value"] for row in rows), rows[0]["eligible"]


@st.cache_data(show_spinner=False, max_entries=24)
def market_cached(snapshot, asof, overlay_signature):
    return store.overview(snapshot, asof, refined_analysis.DEFAULT)


@st.cache_data(show_spinner=False, max_entries=96)
def selected_cached(snapshot, symbol, asof, mode, method, overlay_signature):
    return store.selected_packet(review.packet_cached(snapshot, symbol, asof, overlay_signature), snapshot, mode, method)


def market_summary(market, asof):
    metrics = market["metrics"]
    parts = []
    index = market["indices"].get("VNINDEX", {})
    change = index.get("change")
    if change is not None and index.get("date")==asof:
        parts.append(f"VN-Index {percent(change, signed=True)} trong phiên.")
    (advance, decline, _), eligible = breadth_counts(metrics)
    if eligible and advance is not None and decline is not None:
        parts.append(f"Trong {eligible} mã có dữ liệu để tính độ rộng phiên, {advance} tăng và {decline} giảm.")
    distribution = metrics["trend_distribution"]
    if distribution["eligible"] and distribution["value"]:
        counts = trend_counts(distribution)
        direction = max(counts.values())
        leaders = [TREND[key][0].lower() for key,value in counts.items() if value==direction]
        parts.append(f"Nhóm {' và '.join(leaders)} chiếm nhiều nhất ({direction} trên {distribution['eligible']} mã đủ chỉ báo xu hướng D1).")
    for key, label, format_value in (("above_sma_50","Trên SMA50",percent),
                                    ("median_rsi_14","RSI14 trung vị",number)):
        record = metrics[key]
        if record["eligible"] and record["value"] is not None:
            parts.append(f"{label} {format_value(record['value'])} trên {record['eligible']} mã đủ điều kiện.")
    if not parts:
        return "Chưa đủ dữ liệu để tổng hợp diễn biến thị trường cho phiên này."
    return " ".join(parts)


def kpi_explanation(key, record, asof):
    value, eligible = record["value"], record["eligible"]
    valid = isinstance(value, (int, float)) and isfinite(value)
    if not eligible or not valid:
        reason = "không có mã đủ điều kiện" if not eligible else "giá trị tổng hợp thiếu hoặc không hợp lệ"
        return (f"Phiên {date_vi(asof)} chưa tính được chỉ số vì {reason}. Mẫu hiện có {eligible} mã. "
                f"Mẫu yêu cầu dữ liệu cùng phiên và đủ cửa sổ tính. Chờ dữ liệu hợp lệ trước khi diễn giải.")

    if key.startswith("above_sma_"):
        period = key.rsplit("_", 1)[1]
        detail = (f"{percent(value)} mã đóng cửa cao hơn trung bình {period} quan sát hợp lệ. "
                  "Tỷ lệ mô tả mức độ phổ biến của vị trí giá trong mẫu, không cho biết độ dốc của từng đường trung bình hay xác nhận đảo chiều.")
    elif key == "median_rsi_14":
        balance = "nghiêng về mức tăng" if value > 50 else "nghiêng về mức giảm" if value < 50 else "cân bằng"
        detail = (f"RSI14 so mức tăng và giảm gần đây. Trung vị {number(value)} cho thấy động lượng điển hình {balance}. "
                  "Trung vị không xác định mọi mã đều quá mua hoặc quá bán và không xác nhận đảo chiều.")
    elif key == "median_rvol":
        balance = "cao hơn" if value > 1 else "thấp hơn" if value < 1 else "bằng"
        detail = (f"RVOL20 chia khối lượng cho bình quân 20 quan sát gồm phiên này. Trung vị {number(value)} lần cho thấy "
                  f"khối lượng điển hình {balance} bình quân tương ứng. RVOL không xác định dòng tiền vào hay ra.")
    elif key == "high_rvol":
        detail = (f"{number(value, 0)} mã có khối lượng ít nhất 1,2 lần bình quân 20 quan sát gồm phiên này. "
                  "Ngưỡng 1,2 là quy ước của sản phẩm. Số mã cao không cho biết chiều giá hay dòng tiền vào hoặc ra.")
    elif key == "median_atr_percent":
        detail = (f"ATR% chia ATR14 cho giá đóng cửa. Trung vị {number(value)}% mô tả biên độ dao động điển hình "
                  "so với mức giá. ATR% không cho biết hướng giá và không dự báo biến động của phiên sau.")
    else:
        detail = (f"{percent(value)} mã có biến động tốt hơn VN-Index trên 20 quan sát so khớp. "
                  "Một mã vẫn có thể vượt chỉ số khi cả hai cùng giảm. Chỉ số này không xác nhận lợi suất dương hay đảo chiều.")
    return f"{detail} Mẫu {eligible} mã, phiên {date_vi(asof)}."


def market_page(snapshot, cutoff, first, overlay):
    st.title(PAGES[0])
    source=("Dữ liệu minh họa độc lập" if store.academic_mode() else
            "SSI đã lưu · snapshot cố định" if store.full_mode() else "SSI FastConnect V3")
    values = f'<span>Dữ liệu đến <b>{escape(date_vi(cutoff))}</b></span><span>{source}</span>'
    st.html(f'<div class="p-meta">{values}<span><b>{len(snapshot.symbols)}</b> mã theo dõi</span></div>')
    if store.full_mode():
        with st.expander("Phương pháp và kiểm chứng"):
            st.write("25/25 ca công thức · 132/132 trường prefix · 1.446 ngày nghiên cứu.")
            st.write("12/15 trường hợp trùng quy tắc đối chứng xu hướng · 9/9 ca Mentor offline.")
            st.write("ATR% trung vị và biến động thực hiện VN-Index, Spearman ở 5/10/20 phiên: +0,415 / +0,443 / +0,406 (n = 1.428 / 1.423 / 1.413).")
            st.caption("Mẫu cố định theo revision, thiếu universe point-in-time, basis chưa xác minh và các horizon chồng lấn. Kết quả không xác nhận khả năng dự báo.")
            st.caption(f"Revision {snapshot.version} · dữ liệu nền từ {date_vi(first.isoformat())} đến {date_vi(snapshot.cutoff)}.")
    left, right = st.columns([1, 2], vertical_alignment="bottom")
    asof = left.date_input("Ngày đánh giá thị trường", value=date.fromisoformat(cutoff),
                           min_value=first, max_value=date.fromisoformat(cutoff), format="DD/MM/YYYY",
                           key="product_market_day").isoformat()
    with right.popover("Cài đặt xu hướng", icon=":material/tune:"):
        mode = st.selectbox("Độ nhạy xu hướng", tuple(refined_analysis.MODES), index=1,
                            format_func=review.MODE_NAMES.get, key="product_market_mode")
        st.caption("Áp dụng cho phân bố xu hướng D1.")
    from mvp.historical_market import VERSION as history_version

    cache=store.history_cache(snapshot)
    cache_signature=(str(cache),file_stamp(cache)) if cache else None
    with st.spinner("Đang đọc tổng quan theo ngày đánh giá…"):
        market = market_cached(snapshot, asof, (*overlay,history_version,cache_signature))
    if market:
        market={**market,"metrics":{**market["metrics"],"trend_distribution":market["trend_modes"][mode]}}
    coverage=market.get("historical_coverage") if market else None
    if not market or coverage and not coverage["same_day"]:
        from mvp.academic_full import market_phase
        from datetime import datetime, time
        from ssi_websocket_v3 import VN

        phase=market_phase(datetime.combine(date.fromisoformat(asof),time(10),VN))
        reason={"cuối tuần":"Cuối tuần, thị trường đóng cửa.",
                "ngày nghỉ theo lịch":"Thị trường đóng cửa theo lịch đã xác minh."}.get(
                    phase,"Snapshot không có quan sát cổ phiếu cùng ngày để tổng hợp.")
        nearby=store.nearest_market_day(snapshot,asof)
        st.info(f"{date_vi(asof)} · {reason}")
        if nearby:
            st.caption(f"Phiên khả dụng gần nhất để chọn: {date_vi(nearby)}.")
        return
    if coverage:
        st.caption(f"Tái dựng lịch sử · {coverage['same_day']}/{market['count']} mã có quan sát cùng ngày · "
                   f"{coverage['warm_up']} mã có giao dịch và đủ dữ liệu đầu vào xu hướng.")
        if len(coverage["benchmarks"])<2:
            st.warning("Thiếu quan sát cùng ngày của ít nhất một chỉ số tham chiếu. Các chỉ tiêu liên quan có thể không khả dụng.")
        if not market["metrics"]["trend_distribution"]["eligible"]:
            st.info("Chưa có mã đáp ứng đủ điều kiện xu hướng D1. Các chỉ tiêu khác dùng mẫu đủ điều kiện riêng.")
    elif market.get("evaluation_status")=="EOD_CONFIRMED":
        st.caption("EOD đã công bố · EOD_CONFIRMED")
    elif market.get("evaluation_status")=="HISTORICAL_SNAPSHOT":
        st.caption("Kết quả lưu từ snapshot lịch sử.")
    metrics = market["metrics"]
    with st.container(key="product_market_brief"):
        st.markdown("**Nhận định thị trường**")
        st.write(market_summary(market,asof))
        st.caption("Biến động trong một phiên chưa xác nhận đảo chiều trung hạn. Các số liệu mô tả mẫu nghiên cứu.")
    st.subheader("Chỉ số tham chiếu", help="VN-Index và VN30 là các chỉ số tham chiếu. Độ rộng đếm số mã tăng, giảm và đứng giá trong mẫu đủ dữ liệu.")
    cards = []
    for key, name in (("VNINDEX", "VN-Index"), ("VN30", "VN30")):
        index = market["indices"].get(key, {})
        change = index.get("change")
        note = f"{percent(change, signed=True)} · {date_vi(index.get('date', asof)) if index else 'Chưa có ngày quan sát'}"
        cards.append((name, number(index.get("close")), note, "text"))
    grid(cards, 2)
    st.subheader("Xu hướng cổ phiếu · D1")
    trend = metrics["trend_distribution"]
    counts = trend_counts(trend)
    eligible = trend["eligible"]
    cards = []
    for state in tuple(TREND)[:3]:
        title, icon, tone = TREND[state]
        count = counts[state]
        ratio = percent(count / eligible if eligible else None)
        cards.append((f"{icon} {title}", number(count, 0), f"{ratio} · Mẫu: {eligible} mã", tone))
    grid(cards, 3, lead=True)
    reasons = trend["exclusions"]
    not_current = reasons.get("OBSERVATION_NOT_CURRENT", 0)
    no_match = reasons.get("NO_SAME_DAY_MATCHED_TRADE", 0)
    st.caption(f"Đi ngang {counts['SIDEWAYS']} · Chưa xác định trong mẫu {counts['UNKNOWN']} · "
               f"Không đủ chỉ báo để xác định {reasons.get('INSUFFICIENT_TREND_FEATURES', 0)} (ngoài mẫu).")
    st.caption(f"Mẫu xu hướng: {eligible}/{market['count']} mã · {review.MODE_NAMES[mode]}")
    if not_current or no_match:
        st.caption(f"Quan sát khác ngày: {not_current} mã · Thiếu khớp cùng ngày: {no_match} mã")
    (advance, decline, unchanged), breadth = breadth_counts(metrics)
    segments = []
    notes = []
    for label, count, tone in (("↑ Tăng giá", advance, "up"), ("↓ Giảm giá", decline, "down"),
                               ("↔ Đứng giá", unchanged, "sideways")):
        if breadth and count:
            segments.append(f'<span style="flex:{count};background:var(--p-{tone})"></span>')
        notes.append(f'<span style="--tone:var(--p-{tone})" class="p-tone">{label} <b>{number(count, 0)}</b></span>')
    st.html(f'<section class="p-frame" aria-label="Độ rộng phiên"><b>Độ rộng phiên</b>'
            f'<div class="p-bar" aria-hidden="true">{"".join(segments)}</div><div class="p-summary">'
            f'{"".join(notes)}<span>Mẫu: <b>{breadth}</b> mã</span></div></section>')
    st.caption("Biến động giá trong phiên của mẫu nghiên cứu.")
    st.subheader("Động lượng, khối lượng và biến động", help="RSI mô tả động lượng, RVOL so khối lượng với mức trung bình và ATR% đo biên độ theo tỷ lệ giá.")
    cards = []
    for key, name, unit in KPI:
        record = metrics[key]
        value = record["value"]
        shown = percent(value) if unit == "%" else number(value, 0 if unit == "count" else 2)
        suffix = {"×": "×", "ATR": "%"}.get(unit, "") if value is not None else ""
        cards.append((name, shown + suffix, f"Mẫu: {record['eligible']} mã", "text"))
    grid(cards, 4, explanations=[kpi_explanation(key, metrics[key], asof) for key, _, _ in KPI])
    with st.expander("Thông tin dữ liệu"):
        st.caption("Thống kê thuộc mẫu mã theo dõi. Độ rộng chính thức toàn HOSE có phạm vi riêng.")
        st.caption("Mỗi chỉ tiêu dùng mẫu số của chính nó. Mã thiếu dữ liệu cùng ngày được loại khỏi chỉ tiêu liên quan.")


def stock_controls(snapshot, cutoff, first):
    symbol_state = st.session_state.setdefault("product_symbol_value", "FPT" if "FPT" in snapshot.symbols else snapshot.symbols[0])
    day_state = st.session_state.setdefault("product_day_value", date.fromisoformat(cutoff))
    mode_state = st.session_state.setdefault("product_mode_value", "BALANCED")
    obv_state = st.session_state.setdefault("product_obv_value", "DEFAULT_COMPOSITE")
    symbol_col, date_col, options = st.columns([1, 1, 2], vertical_alignment="bottom")
    symbol = symbol_col.selectbox("Mã cổ phiếu", snapshot.symbols, index=snapshot.symbols.index(symbol_state),
                                  key="product_symbol")
    day = date_col.date_input("Ngày đánh giá", min(max(day_state, first), date.fromisoformat(cutoff)),
                              min_value=first, max_value=date.fromisoformat(cutoff), format="DD/MM/YYYY",
                              key="product_day")
    with options.popover("Cài đặt phân tích", icon=":material/tune:"):
        modes = tuple(refined_analysis.MODES)
        mode = st.selectbox("Độ nhạy xu hướng", modes, index=modes.index(mode_state),
                            format_func=review.MODE_NAMES.get, key="product_stock_mode")
        methods = ("DEFAULT_COMPOSITE", *final_analysis.OBV_METHODS)
        selected = st.selectbox("Phương pháp OBV", methods, index=methods.index(obv_state),
                                format_func=OBV.get, key="product_obv")
    for name, value in (("symbol", symbol), ("day", day), ("mode", mode), ("obv", selected)):
        st.session_state[f"product_{name}_value"] = value
    return symbol, day.isoformat(), mode, selected


def status_panel(column, snapshot, cutoff, packet):
    if store.academic_mode():
        column.caption("Academic · Dữ liệu tổng hợp")
        return packet
    if store.full_mode():
        with column.popover("Snapshot Academic",key="academic_full_status"):
            manifest=store.read_manifest(store.operational_files()[1])
            st.write(f"Dữ liệu thực tế đã lưu · đến {date_vi(cutoff)}")
            st.caption(f"Công bố lúc {manifest.get('published_at','—')} · Xuất lúc {manifest.get('exported_at','—')}")
            st.caption("Cơ sở giá SSI Summary chưa xác minh. Snapshot chỉ đọc.")
        if packet is not None and packet["as_of"]==cutoff:
            return final_store.with_live(packet,store.contextual_tick(packet))
        return packet
    from data_acquisition_v4.runtime_paths import operations_enabled
    from data_acquisition_v4.topic14_launcher import request_eod

    with column.popover("Cập nhật dữ liệu", icon=":material/sync:", key="product_data_status"):
        current = store.operation_status()
        status = current.get("status")
        st.markdown("**Phiên công bố gần nhất**")
        st.write(date_vi(cutoff))
        st.caption(EOD_STATUS.get(status, "Xem chi tiết lần cập nhật"))
        if operations_enabled() and st.button("Yêu cầu cập nhật EOD", key="product_eod_request"):
            st.info(request_eod())
        with st.expander("Chi tiết nguồn và quyền dữ liệu"):
            st.json(store.runtime_metadata(snapshot),expanded=False)
            if current.get("maintenance"):
                st.json(current["maintenance"],expanded=False)
            st.caption("Dữ liệu SSI xử lý tại chỗ · Quyền truyền dữ liệu ngoài chưa xác nhận.")
            st.write(f"Lần thử {current.get('attempted_at', 'chưa có')}")
            st.caption(f"Ngưỡng độ phủ xác minh để công bố: {MIN_COVERAGE:.0%}. "
                       "Mã chưa có dữ liệu vẫn cần đối chiếu; thiếu số liệu không xác nhận không giao dịch.")
            closed_days={day.isoformat() for day in SUPPLEMENTAL_CLOSURES}
            due=[day for day in current.get("missing_sessions",()) if day not in closed_days]
            if due:
                st.write("Phiên cần cập nhật", *due)
            for day,item in current.get("daily",{}).items():
                if day in closed_days:
                    st.caption(f"{day} · {EOD_STATUS['MARKET_CLOSED']}")
                    continue
                labels={"PARTIAL":"Đang thu thập","PUBLISHED":"Đã công bố, còn dữ liệu thiếu","COMPLETE":"Đã hoàn tất"}
                verified=item.get("verified_coverage",item["coverage"])
                bars=item.get("bar_coverage",item.get("stocks",{}).get("VALIDATED",0)/len(snapshot.symbols))
                st.caption(f"{day} · {labels.get(item['state'],item['state'])} · Có bar {bars:.1%} · Đã xác minh {verified:.1%}")
            if current.get("error"):
                st.write(current["error"])
    if packet is not None and packet["as_of"] == cutoff:
        tick=store.contextual_tick(packet)
        packet=final_store.with_live(packet,tick)
    return packet


def tick_presentation(tick, eod):
    from datetime import datetime
    from ssi_websocket_v3 import VN

    price = tick.get("price")
    try:
        stamp = datetime.fromisoformat(tick.get("event_at") or "")
    except ValueError:
        stamp = None
    if price is None or stamp is None or stamp.tzinfo is None or tick.get("status")=="UNAVAILABLE":
        return "UNAVAILABLE", "Chưa có giá giao dịch cập nhật"
    local = stamp.astimezone(VN)
    day = local.date().isoformat()
    clock=local.strftime("%H:%M:%S")
    if local.microsecond:
        clock+=f".{local.microsecond//1000:03d}"
    when=f"{clock} – {date_vi(local)} ICT"
    if eod and day < eod:
        return "LAST_KNOWN", f"Giá lưu gần nhất {number(price)} · {when}. Bản tin cũ hơn EOD {date_vi(eod)}."
    if tick.get("status")=="REALTIME":
        return "LIVE", f"Giá trực tiếp {number(price)} · {when}"
    return "LAST_KNOWN", f"Giá lưu gần nhất {number(price)} · {when}"


def price_refresh(column, packet, snapshot):
    from data_acquisition_v4.runtime_paths import operations_enabled
    from data_acquisition_v4.topic14_launcher import request_price
    from mvp.academic_online import can_request, online, request_quote

    if online():
        allowed=can_request()
        request_price=request_quote
    else:
        allowed=operations_enabled()
        if os.getenv("F0_MENTOR_DISTRIBUTION")=="full-connected":
            allowed=allowed and os.getenv("F0_MENTOR_STREAM_AVAILABLE")=="1"
    if store.academic_mode() or not allowed or packet["as_of"] != store.last_eod(snapshot):
        return
    if column.button("Cập nhật giá", key="product_intraday_refresh", help="Lấy một bản tin mới rồi đóng kết nối"):
        quote_key = (snapshot.version, packet["as_of"], packet["symbol"])
        messages = st.session_state.setdefault("product_intraday_requests", {})
        with st.spinner("Đang lấy giá giao dịch…"):
            messages[quote_key] = request_price(packet["symbol"], snapshot)
        if messages[quote_key] == "TICK_PERSISTED":
            st.rerun()


def realtime_view(packet, snapshot):
    if store.academic_mode():
        st.caption("Dữ liệu mô phỏng · Bản Academic chạy ngoại tuyến.")
        return
    from mvp.realtime_context import build, narrate

    tick = packet["live"]
    state, label = tick_presentation(tick,packet.get("eod_date"))
    quote_key=(snapshot.version,packet["as_of"],packet["symbol"])
    messages=st.session_state.setdefault("product_intraday_requests",{})
    from datetime import datetime
    from mvp.academic_full import market_phase, offline_quote_note, render_replay
    from ssi_websocket_v3 import VN

    current=packet["as_of"]==store.last_eod(snapshot)
    if not current:
        st.caption("Phiên lịch sử chỉ hiển thị quan sát EOD của ngày đã chọn.")
        if store.full_mode() or os.getenv("F0_MENTOR_DISTRIBUTION")=="full-connected":
            render_replay(packet["symbol"],store.LIVE)
        return
    st.caption(f"{state} · {label}")
    now=datetime.now(VN)
    if state=="UNAVAILABLE":
        st.caption("Chưa có bản tin realtime được lưu cho mã này.")
        if packet.get("reference_close") is not None:
            st.caption(f"Giá đóng cửa phiên gần nhất {number(packet['reference_close'])} · {date_vi(packet['eod_date'])}")
    else:
        st.caption("Nguồn giá giao dịch · SSI FastConnect V3 DATA.")
    if store.full_mode():
        from mvp.academic_online import online
        if not online() or market_phase(now)!="trong phiên":
            st.caption(offline_quote_note(now,state!="UNAVAILABLE"))
        elif state=="LAST_KNOWN":
            st.caption("Bản tin đã lưu. Kết nối cập nhật giá không hoạt động liên tục.")
        if online() and (result:=messages.get(quote_key)):
            st.caption({"TICK_PERSISTED":"Đã lưu bản tin SSI mới.",
                        "OUTSIDE_MARKET_HOURS":"Đã ngoài giờ, không yêu cầu SSI.",
                        "COOLDOWN":"Vui lòng chờ trước khi thử lại.",
                        "BUSY":"Đã có yêu cầu cập nhật đang chạy.",
                        "NO_VERIFIED_TICK":"Chưa có bản tin hợp lệ mới.",
                        "RATE_LIMITED":"Nguồn dữ liệu đang giới hạn tần suất.",
                        "ACCESS_DENIED":"Tài khoản hiện không có quyền cập nhật."}.get(
                            result,"Nguồn dữ liệu tạm thời không khả dụng."))
        render_replay(packet["symbol"],store.LIVE)
        return
    if market_phase(now)!="trong phiên":
        st.caption(offline_quote_note(now,state!="UNAVAILABLE"))
    elif state=="LAST_KNOWN":
        st.caption("Đang hiển thị bản tin đã lưu. Hiện chưa có kết nối hoặc bản tin mới đủ điều kiện LIVE.")
    with st.expander("Giá trong phiên và nguồn", expanded=False):
        outcome=messages.get(quote_key)
        connected=os.getenv("F0_MENTOR_DISTRIBUTION")=="full-connected"
        if connected:
            config=os.getenv("F0_MENTOR_STREAM_STATUS")
            if config!="CONFIGURED":
                reasons={"MISNAMED_ENV":"Tìm thấy .env.txt. Trình cấu hình sẽ giữ bản gốc và khôi phục đúng tên.",
                         "INVALID_ENV":"Tệp .env không đọc được hoặc có tên biến ngoài mẫu.",
                         "PLACEHOLDER":"Cặp WebSocket DATA vẫn còn giá trị mẫu.",
                         "MISSING_FIELDS":"Cần điền đủ ConsumerID và ConsumerSecret của WebSocket DATA.",
                         "DUPLICATE_REST_ID":"ConsumerID WebSocket trùng REST DATA. Dùng cặp WebSocket được SSI cấp riêng."}
                st.info("Chưa cấu hình SSI WebSocket DATA. "
                        + reasons.get(config,"")
                        + " Chạy CONFIGURE_SSI.bat, nhấn Ctrl+S rồi mở lại START_FULL.bat.")
            elif (phase:=market_phase(now))!="trong phiên":
                st.info(f"Đã đọc cấu hình SSI WebSocket DATA. Hiện {phase}. "
                        "Cập nhật giá chỉ gửi yêu cầu trong phiên HOSE đã xác minh.")
        if outcome:
            labels={"TICK_PERSISTED":"Đã cập nhật giá.","OUTSIDE_MARKER_HOURS":"Ngoài giờ giao dịch.",
                    "OUTSIDE_MARKET_HOURS":"Ngoài giờ giao dịch.","NO_VERIFIED_TICK":"Chưa nhận được bản tin mới.",
                    "BUSY":"Đang có yêu cầu khác.","COOLDOWN":"Vui lòng chờ trước khi thử lại."}
            if connected:
                labels.update({
                    "AUTH_REJECTED":"SSI từ chối xác thực. Kiểm tra ConsumerID và ConsumerSecret WebSocket DATA.",
                    "AUTH_FAILED":"Không xác thực được với SSI. Kiểm tra cặp khóa và thử lại.",
                    "ACCESS_DENIED":"SSI từ chối quyền. Kiểm tra quyền WebSocket DATA của tài khoản.",
                    "AUTH_NETWORK_ERROR":"Không kết nối được tới dịch vụ xác thực SSI. Kiểm tra Internet rồi thử lại.",
                    "RATE_LIMITED":"SSI đang giới hạn tần suất. Chờ trước khi thử lại.",
                    "SERVER_REJECTED":"SSI từ chối yêu cầu. Kiểm tra trạng thái dịch vụ và quyền DATA.",
                    "KEY_MATCHES_REST":"ConsumerID WebSocket trùng REST DATA. Dùng cặp WebSocket riêng.",
                    "MISSING_WS_CREDENTIALS":"Chưa cấu hình SSI WebSocket DATA. Chạy CONFIGURE_SSI.bat.",
                })
            st.caption(labels.get(outcome,"Nguồn dữ liệu tạm thời không khả dụng."))
        if state=="LIVE":
            st.write(narrate(build(tick,packet)))
        st.caption("Nguồn · SSI FastConnect V3. EOD dùng dữ liệu tổng hợp theo phiên.")
    if os.getenv("F0_MENTOR_DISTRIBUTION")=="full-connected":
        render_replay(packet["symbol"],store.LIVE)


def stock_view(packet, snapshot, overlay, method):
    from mvp.final_workspace import WARN

    trend = packet["trend"]
    title, icon, tone = TREND[trend["state"]]
    change = packet["indicators"].get("observed_return")
    date_note = packet["eod_date"] or "Chưa có"
    with st.container(key="product_stock_heading"):
        ticker, actions = st.columns([1, 3], vertical_alignment="center")
        ticker.title(packet["symbol"])
        price_refresh(actions, packet, snapshot)
    st.caption(f"Đánh giá {date_vi(packet['as_of'])} · Quan sát EOD {date_vi(date_note)} · "
               f"{review.ACTIVITY[packet['trading_activity_v2']['classification']]}")
    st.caption(f"Phiên công bố thị trường {date_vi(store.last_eod(snapshot))} · "
               f"Ngày quan sát chỉ báo {date_vi(date_note)} · {QUALITY.get(packet['quality']['data_quality'], 'Chưa xác định')}")
    if packet["eod_date"]!=packet["as_of"]:
        st.warning(financial_narrative.session_freshness(packet))
    grid([
        ("Giá đóng cửa EOD", number(packet["reference_close"]), "Giá minh họa" if store.academic_mode() else "Thang giá SSI", "text"),
        ("Thay đổi quan sát", percent(change, signed=True), "So với quan sát hợp lệ trước", "up" if change and change > 0 else "down" if change and change < 0 else "text"),
        ("Xu hướng D1", f"{icon} {title}", f"{review.MODE_NAMES[trend['mode']]} · EOD {date_vi(date_note)}", tone),
        ("RSI14", number(packet["indicators"]["rsi_14"]), "Động lượng", "text"),
        ("RVOL20", number(packet["indicators"]["rvol"]), "Khối lượng tương đối", "text"),
        ("ATR%", number(packet["indicators"]["atr_percent"]) + ("%" if packet["indicators"]["atr_percent"] is not None else ""),
         "Biên độ tương đối", "text"),
    ], 6, compact_title="Xu hướng D1")
    for limitation in packet["limitations"]:
        if limitation not in {"PRICE_BASIS_UNKNOWN", "HISTORICAL_EOD"}:
            st.warning(WARN.get(limitation, limitation))
    activity = packet["trading_activity_v2"]["classification"]
    if activity in {"SUSPENDED", "NO_RECENT_TRADE", "SHORT_HISTORY"}:
        st.warning(review.ACTIVITY[activity])
    if any(packet["indicators"][key] is None for key in ("rsi_14", "rvol", "atr_percent")):
        st.info("Một số chỉ báo chưa đủ quan sát hoặc dữ liệu đầu vào.")
    realtime_view(packet, snapshot)
    with st.container(key="product_analysis_card"):
        st.subheader("Nhận định cổ phiếu")
        st.markdown(financial_narrative.synthesis(packet))
        st.html('<hr class="p-analysis-divider">')
        st.subheader("Phân tích chi tiết")
        for name, paragraph in financial_narrative.sections(packet)[:-1]:
            st.markdown(f"**{name}**\n\n{paragraph}")
    frame = product_charts.history(snapshot, packet["symbol"], packet["as_of"], overlay)
    obv_source = f"Chuỗi OBV cơ sở · {OBV[method]} · {financial_narrative.obv(packet)}"
    product_charts.render(frame, packet, obv_source)
    product_charts.relative(packet)


def comparison_view(packet,snapshot,overlay,method):
    chosen=st.multiselect("Mã đối chiếu cùng phiên", [s for s in snapshot.symbols if s!=packet["symbol"]],
                          max_selections=3,placeholder="Chọn cổ phiếu đối chiếu",key="product_comparison")
    if not chosen:
        st.caption("Chọn tối đa ba mã để đối chiếu với mã đang xem.")
        return
    selected_method=None if method=="DEFAULT_COMPOSITE" else method
    rows=[]
    for symbol in (packet["symbol"],*chosen):
        try:
            item=packet if symbol==packet["symbol"] else selected_cached(
                snapshot,symbol,packet["as_of"],packet["trend_mode"],selected_method,overlay)
        except (ValueError,sqlite3.Error):
            st.caption(f"{symbol} · chưa có gói phân tích cho phiên này.")
            continue
        if item["eod_date"]!=packet["as_of"]:
            st.caption(f"{symbol} · thiếu quan sát cùng phiên, gần nhất {date_vi(item['eod_date'])}.")
            continue
        values=item["indicators"]
        rows.append({"Mã":symbol,"Xu hướng":TREND[item["trend"]["state"]][0],
                     "RSI14":number(values.get("rsi_14")),"RVOL20":number(values.get("rvol")),
                     "ATR%":number(values.get("atr_percent")),"NOBV20":number(item["obv"]["methods"].get("NOBV20")),
                     "Chất lượng":QUALITY.get(item["quality"]["data_quality"],"Chưa xác định")})
    if rows:
        with st.container(key="product_compare_table"):
            st.table(rows)
        st.caption("So sánh chỉ báo cùng ngày để xem khác biệt về xu hướng, động lượng và biến động.")
    if len(rows)>=2:
        product_charts.comparison(snapshot,[row["Mã"] for row in rows],packet["as_of"],overlay)


def main(snapshot, cutoff, first):
    with st.container(key="product_top"):
        brand, actions = st.columns([3, 2], vertical_alignment="center")
        brand.html('<div class="p-brand"><span class="p-logo" aria-hidden="true">F0</span>F0-Mentor</div>')
        with actions:
            theme, controls = st.columns([1, 1], vertical_alignment="center")
            product_theme.render(theme)
    market, stock, comparison, mentor = st.tabs(PAGES, default=PAGES[0], key="product_page", on_change="rerun")
    overlay = tuple(file_stamp(path) for path in (store.EOD, store.EOD.with_name(store.EOD.name + "-wal")))
    if market.open:
        status_panel(controls, snapshot, cutoff, None)
        with market:
            market_page(snapshot, cutoff, first, overlay)
        return
    current = stock if stock.open else comparison if comparison.open else mentor
    with current:
        symbol, asof, mode, method = stock_controls(snapshot, cutoff, first)
        try:
            packet = selected_cached(snapshot, symbol, asof, mode, None if method == "DEFAULT_COMPOSITE" else method, overlay)
        except (ValueError, sqlite3.Error):
            status_panel(controls, snapshot, cutoff, None)
            st.warning("Chưa có dữ liệu phân tích cho phiên này.")
            return
        packet = status_panel(controls, snapshot, cutoff, packet)
        if stock.open:
            stock_view(packet, snapshot, overlay, method)
        elif comparison.open:
            st.title(PAGES[2])
            st.caption(f"Mã gốc {packet['symbol']} · Ngày đánh giá {date_vi(asof)}")
            comparison_view(packet,snapshot,overlay,method)
        else:
            from mvp.final_workspace import render_refined_mentor
            render_refined_mentor(snapshot, packet)


def file_stamp(path):
    try:
        stat = path.stat()
    except FileNotFoundError:
        return None
    return stat.st_mtime_ns, stat.st_size

