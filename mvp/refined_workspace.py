"""V2 evidence wording and shared read-only caches."""
import streamlit as st

from mvp import refined_store as store

MODE_NAMES={"SENSITIVE":"Nhạy","BALANCED":"Cân bằng","CONSERVATIVE":"Thận trọng"}
HORIZONS={"RISING":"tăng","FALLING":"giảm","RELATIVELY_FLAT":"tương đối phẳng","MIXED":"đan xen","UNKNOWN":"chưa đủ dữ liệu"}
REASONS={
    "MISSING_TREND_FEATURES":"Chưa có đủ SMA và ATR cho xu hướng tổng hợp.",
    "UP_ALIGNMENT_AND_SLOPE":"Close > SMA20 > SMA50 và S50 vượt ngưỡng.",
    "DOWN_ALIGNMENT_AND_SLOPE":"Close < SMA20 < SMA50 và S50 thấp hơn ngưỡng âm.",
    "MA_NEAR_FLAT_AND_RANGE":"Hai SMA gần nhau, S50 tương đối phẳng và cấu trúc xác nhận vùng dao động.",
    "SHORT_TERM_MEDIUM_TERM_CONFLICT":"Hướng ngắn hạn và trung hạn trái chiều.",
    "SMA50_SLOPE_NOT_CONFIRMED":"Dịch chuyển SMA50 chưa xác nhận hướng tương ứng.",
    "PRICE_MA_ALIGNMENT_CONFLICT":"Close, SMA20 và SMA50 chưa xếp theo trật tự tăng hoặc giảm.",
    "FLAT_SLOPE_WITHOUT_RANGE_CONFIRMATION":"Hai SMA gần nhau và S50 phẳng nhưng cấu trúc vùng chưa xác nhận.",
    "STRUCTURE_CONFLICT":"Cấu trúc đỉnh đáy trái chiều với trật tự giá và SMA.",
    "UNRESOLVED_MIXED":"Các điều kiện đủ cho xu hướng hoặc vùng dao động chưa đồng thời xuất hiện.",
}
ACTIVITY={
    "REGULAR":"Giao dịch quan sát thường xuyên","INTERMITTENT":"Giao dịch quan sát gián đoạn",
    "INFREQUENT":"Tần suất giao dịch quan sát thấp","NO_RECENT_TRADE":"Đã xác nhận 20 phiên đủ điều kiện không giao dịch",
    "SUSPENDED":"Đình chỉ có bằng chứng","SHORT_HISTORY":"Lịch sử đủ điều kiện dưới 20 phiên",
    "UNKNOWN":"Chưa đủ bằng chứng phân loại hoạt động giao dịch",
}


def fmt(value,digits=2):
    return "Chưa có" if value is None else f"{value:,.{digits}f}"


def evidence_text(packet):
    t=packet["trend"]
    a=packet["trading_activity_v2"]
    ids=packet["evidence_ids"]
    ident=lambda family:f"{packet['symbol']}:{packet['as_of']}:{family}:v2"
    result={}
    horizon=[]
    for key,name,feature in (("short","ngắn hạn","S20"),("medium","trung hạn","S50")):
        part=t[key]
        horizon.append(f"{name} {HORIZONS[part['state']]} ({feature} {fmt(part['displacement'],3)} ATR)")
    result[ids["trend"]]=f"{packet['symbol']} · EOD {packet['eod_date'] or 'chưa có'}. D1 {t['state']} · {MODE_NAMES[t['mode']]} ({fmt(t['threshold'])} ATR). "+ " · ".join(horizon)+"."
    result[ident("trend_rules")]=" ".join(REASONS[k] for k in t["reasons"])
    if t["state"]=="MIXED" and "SHORT_TERM_MEDIUM_TERM_CONFLICT" in t["reasons"]:
        short=t["short"]["state"]
        result[ident("horizon_conflict")]=("Có thể là nhịp hồi trong xu hướng giảm trung hạn. Chưa đủ bằng chứng xác nhận đảo chiều."
                if short=="RISING" else "Có thể là nhịp điều chỉnh trong xu hướng tăng trung hạn. Xu hướng tăng chưa được xác nhận kết thúc.")
    elif t["state"]=="MIXED" and t["medium"]["state"]=="RELATIVELY_FLAT":
        short=t["short"]["state"]
        if short in {"RISING","FALLING"}:
            result[ident("horizon_conflict")]=("Hướng gần đây cải thiện" if short=="RISING" else "Hướng gần đây suy yếu")+", xu hướng trung hạn chưa được xác nhận."
    for key,name in (("20","20"),("60","60")):
        q=a["windows"][key]
        frequency=q["frequency"]
        value=f"{frequency*100:.1f}%" if frequency is not None else "chưa có mẫu số"
        result[ident("frequency"+key)]=f"Cửa sổ {name} phiên đến {packet['as_of']}: {value} ({q['positive']}/{q['eligible']} phiên đủ điều kiện), thiếu chưa rõ {q['missing']}."
    result[ident("activity")]=f"{ACTIVITY[a['classification']]}. Giao dịch quan sát gần nhất {a['last_observed_trade'] or 'chưa có'}. Giá quan sát gần nhất {a['latest_observation'] or 'chưa có'}."
    if a["provisional"]:
        result[ident("activity")]+=f" Mẫu số hiện có {a['windows']['60']['eligible']} phiên."
    unavailable=[k.upper() for k,r in packet["indicator_readiness"].items() if r["stage"] in {"UNAVAILABLE","INSUFFICIENT_OBSERVATIONS"}]
    extra=(" Chỉ báo chưa khả dụng gồm "+", ".join(unavailable)+".") if unavailable else ""
    result[ident("readiness")]=f"Khả năng phân tích {packet['analytical_readiness']}. Điểm tham chiếu SMA200 {packet['sma200_context']}."+extra
    return result


@st.cache_data(show_spinner=False,max_entries=2)
def snapshot_cached(signature):
    return store.load_snapshot()


@st.cache_data(show_spinner=False,max_entries=96)
def packet_cached(snapshot,symbol,asof,overlay_signature):
    return store.raw_packet(snapshot,symbol,asof)
