"""Independent intraday context for SSI DATA trade ticks."""
from math import isfinite
from mvp.presentation_format import datetime_vi, number_vi, percent_vi, volume_vi


def number(value):
    try:
        value=float(value)
    except (TypeError, ValueError, OverflowError):
        return None
    return value if isfinite(value) else None


def build(tick, packet=None, now=None):
    """Build intraday facts without changing D1 indicators or adding fake prices."""
    result={
        "status":"UNAVAILABLE","symbol":tick.get("symbol"),
        "event_at":tick.get("event_at"),"price":tick.get("price"),
        "open":None,"high":None,"low":None,"average":None,
        "matched_quantity":None,"accumulated_volume":None,
        "side":None,"change_vs_open_pct":None,"change_vs_average_pct":None,
        "change_vs_eod_pct":None,"range_position_pct":None,
        "intraday_range":None,"price_basis_compatible":False,
        "limitations":[],
    }
    price=number(tick.get("price"))
    if tick.get("symbol") and tick.get("event_at") and price is not None:
        result["status"]=tick.get("status","UNAVAILABLE")
    else:
        result["limitations"].append("NO_VALID_TICK")
        return result

    fields=tick.get("fields") or {}
    for key,target in (("o","open"),("h","high"),("l","low"),("a","average"),
                       ("q","matched_quantity"),("v","accumulated_volume")):
        result[target]=number(fields.get(key))
    if isinstance(fields.get("si"),str):
        result["side"]=fields["si"].upper() if fields["si"] else None

    opened=result["open"]
    if opened and opened>0:
        result["change_vs_open_pct"]=100*(price/opened-1)
    average=result["average"]
    if average and average>0:
        result["change_vs_average_pct"]=100*(price/average-1)
    high=result["high"]
    low=result["low"]
    if high is not None and low is not None and high>=low:
        result["intraday_range"]=high-low
        if high>low:
            result["range_position_pct"]=100*(price-low)/(high-low)
    elif high is not None or low is not None:
        result["limitations"].append("INVALID_INTRADAY_RANGE")

    if packet:
        eod_close=number(packet.get("reference_close"))
        if (tick.get("comparison_status")=="SCOPED_BASIS_VERIFIED"
                and tick.get("event_at","")[:10]==packet.get("eod_date")
                and eod_close and eod_close>0):
            result["price_basis_compatible"]=True
            result["change_vs_eod_pct"]=100*(price/eod_close-1)
        elif packet.get("eod_date"):
            result["limitations"].append("PRICE_BASIS_UNVERIFIED")
    if tick.get("status") in {"STALE","LAST_KNOWN","DELAYED"}:
        result["limitations"].append("STALE_OR_DELAYED_TICK")
    return result


def narrate(context):
    price=context["price"]
    if price is None:
        return "Chưa nhận được giá giao dịch hợp lệ để phân tích nội phiên."
    if context["status"] in {"STALE","LAST_KNOWN","DELAYED"}:
        return (f"Giá lưu gần nhất {number_vi(price)}, lúc {datetime_vi(context['event_at'])}. "
                "Bản tin lưu chưa đủ căn cứ xác nhận diễn biến hiện tại.")
    parts=[f"Giá giao dịch gần nhất là {number_vi(price)}"]
    change=context["change_vs_open_pct"]
    opened=context["open"]
    if change is not None and opened is not None:
        direction="cao hơn" if change>0 else "thấp hơn" if change<0 else "bằng"
        parts.append(f"Giá hiện đang {direction} giá mở cửa {number_vi(opened)} khoảng {percent_vi(abs(change))}.")
    average=context["average"]
    change_average=context["change_vs_average_pct"]
    if average is not None and change_average is not None:
        direction="cao hơn" if change_average>0 else "thấp hơn" if change_average<0 else "bằng"
        parts.append(f"Nó đang {direction} giá khớp bình quân {number_vi(average)} khoảng {percent_vi(abs(change_average))}.")
    position=context["range_position_pct"]
    if position is not None:
        location="gần biên trên" if position>=75 else "gần biên dưới" if position<=25 else "ở vùng giữa"
        parts.append(f"Trong biên giá {number_vi(context['low'])}–{number_vi(context['high'])}, giá đang {location}.")
    volume=context["accumulated_volume"]
    if volume is not None:
        parts.append(f"Khối lượng tích lũy được feed ghi nhận ở mức {volume_vi(volume)} cổ phiếu. Đây chưa phải RVOL cả ngày.")
    if context["price_basis_compatible"] and context["change_vs_eod_pct"] is not None:
        change=context["change_vs_eod_pct"]
        direction="cao hơn" if change>0 else "thấp hơn" if change<0 else "bằng"
        parts.append(f"So với giá đóng cửa EOD cùng nguồn được xác minh, giá hiện {direction} khoảng {abs(change):,.2f}%.")
    elif "PRICE_BASIS_UNVERIFIED" in context["limitations"]:
        parts.append("Chưa xác minh tương thích cơ sở giá, nên không so tuyệt đối giá realtime với SMA hoặc vùng hỗ trợ kháng cự.")
    return " ".join(parts)
