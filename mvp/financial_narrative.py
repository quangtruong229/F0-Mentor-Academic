"""Reader-facing narrative over the admitted V2 evidence packet."""
import re
from mvp.presentation_format import date_vi, number_vi, percent_vi


HEADINGS = ("Xu hướng giá", "Động lượng và khối lượng", "Biến động và vùng giá quan trọng",
            "Sức mạnh tương đối so với thị trường", "Kết luận tổng hợp")
TREND = {"DOWNTREND": "giảm", "UPTREND": "tăng", "SIDEWAYS": "đi ngang",
         "MIXED": "đan xen", "UNKNOWN": "chưa xác định"}
HORIZON = {"FALLING": "giảm", "RISING": "tăng", "RELATIVELY_FLAT": "tương đối phẳng",
           "MIXED": "đan xen", "UNKNOWN": "chưa xác định"}
REASONS = {
    "SHORT_TERM_MEDIUM_TERM_CONFLICT": "Hướng ngắn hạn và trung hạn đang trái chiều.",
    "SMA50_SLOPE_NOT_CONFIRMED": "Chuyển động của SMA50 chưa xác nhận một hướng rõ ràng.",
    "PRICE_MA_ALIGNMENT_CONFLICT": "Giá đóng cửa và các đường trung bình chưa cùng xếp theo một hướng.",
    "FLAT_SLOPE_WITHOUT_RANGE_CONFIRMATION": "Đường trung bình tương đối phẳng nhưng cấu trúc giá chưa xác nhận đi ngang.",
    "STRUCTURE_CONFLICT": "Các đỉnh và đáy chưa đồng thuận với vị trí giá so với đường trung bình.",
    "UNRESOLVED_MIXED": "Các dấu hiệu hiện có chưa đồng thời xác nhận xu hướng hoặc vùng dao động.",
}
CONFLICTS = {
    "TREND_STRUCTURE": "Cấu trúc đỉnh đáy chưa đồng thuận với hướng của các đường trung bình.",
    "TREND_OBV": "Hướng OBV trái chiều với xu hướng giá.",
    "D1_W1": "Khung ngày và khung tuần đang trái chiều.",
    "TREND_MOMENTUM": "Động lượng chưa đồng thuận với xu hướng giá.",
    "RSI_MACD": "RSI và histogram MACD đang nghiêng về hai hướng khác nhau.",
    "VOLUME_AT_RESISTANCE": "Khối lượng tương đối cao xuất hiện gần hoặc trên kháng cự.",
    "RECOVERY_BELOW_SMA200": "Hướng trung hạn tăng trong khi giá vẫn dưới SMA200.",
    "HIGH_VOLATILITY_MIXED": "Biên độ cao trong khi xu hướng còn đan xen.",
    "STOCK_MARKET": "Cổ phiếu và VN-Index đổi giá trái chiều ở phiên đánh giá.",
}
LOCAL_PATTERNS = {
    "dashboard": r"moc du lieu|moc da cong bo|ngay da cong bo|sau thi truong|gia dang luu|phien moi|do phu|nguong cong bo|cutoff|ngay quan sat|dashboard|bang dieu khien|cap nhat den ngay nao|du lieu den ngay nao|du lieu den ngay|du lieu phien moi|doc bieu do",
    "risk": r"su dung tin hieu|stop loss|trailing stop|tp1|tp2|sl|rui ro|tin hieu mua|tin hieu ban|xac nhan lenh ban",
    "realtime": r"realtime|noi phien|gia hom nay khac|gia hien tai|gia current|dang cao|dang thap|mo cua|gia mo cua|lay lai ho tro|diendo trong phien",
    "zones": r"ho tro|khang cu|vung gia|pha vo|vung vua|moc gia",
    "mixed": r"mixed|dan xen|tin hieu trai chieu|mau thuan|phan bien|chua thuyet phuc|dieu gi chua ung ho",
    "comparison": r"suc manh tuong doi|vn[ -]?index|so voi thi truong|tuong quan|thi truong chung|vuot chi so",
    "obv": r"obv\d*|dong tien",
    "volume": r"khoi luong|thanh khoan|rvol\d*|volume",
    "volatility": r"atr\d*|bien dong|bien do",
    "momentum": r"rsi\d*|macd|dong luong|qua ban|qua mua",
    "averages": r"sma\d*|duong trung binh",
    "quality": r"khong giao dich|thieu du lieu|dinh chi|lich su|du lieu cu|gia moi|chat luong|co so gia",
    "trend": r"xu huong|ngan han|trung han|khung tuan|tang hay giam|dang tang|dang giam",
    "overall": r"nhan dinh|tong hop|toan canh|danh gia|tom tat",
}
CANONICAL = dict(zip(LOCAL_PATTERNS, ("doc dashboard", "rui ro", "gia hien tai", "ho tro khang cu", "mixed", "suc manh tuong doi", "obv",
    "khoi luong", "bien dong", "dong luong", "duong trung binh", "chat luong", "xu huong", "nhan dinh")))


def focus(normalized):
    return next((key for key, pattern in LOCAL_PATTERNS.items() if re.search(rf"\b(?:{pattern})\b", normalized)), None)


def num(value, digits=2):
    return number_vi(value,digits)


def panel(packet):
    trend, i = packet["trend"], packet["indicators"]
    state = TREND[trend["state"]]
    eod = packet["eod_date"]
    if eod is None:
        prefix = "Chưa có giá đóng cửa để đánh giá xu hướng."
    elif eod != packet["as_of"]:
        prefix = f"Ở lần quan sát gần nhất ngày {date_vi(eod)}, xu hướng ngày {state}."
    else:
        prefix = f"Trong phiên giao dịch ngày {date_vi(eod)}, giá đóng cửa tại {num(packet['reference_close'],0)} và xu hướng ngày {state}."
    short, medium = (HORIZON[trend[key]["state"]] for key in ("short", "medium"))
    weekly = TREND[packet["weekly"]["state"]]
    horizon = f"Ngắn hạn {short}, trong khi trung hạn {medium}. Khung tuần {weekly}."
    if short == medium != "chưa xác định":
        horizon = f"Xu hướng ngắn hạn và trung hạn đều {medium}, trong khi diễn biến trên khung tuần nghiêng {weekly}."
    return f"{prefix} {horizon}"


def momentum(packet):
    m = packet["momentum"]
    rsi, hist = m.get("rsi"), m.get("histogram")
    lines = []
    if rsi is not None:
        tag = {"OVERSOLD": " và nằm trong vùng quá bán", "OVERBOUGHT": " và nằm trong vùng quá mua"}.get(m["rsi_state"], "")
        lines.append(f"RSI14 ở {num(rsi)}{tag}. Chỉ số này đối chiếu mức tăng và mức giảm giá gần đây.")
        if tag:
            lines.append("Vị trí này mô tả động lượng và chưa đủ để xác nhận đảo chiều.")
    if hist is not None:
        relation = "dưới" if hist < 0 else "trên" if hist > 0 else "bằng"
        lines.append(f"Histogram MACD là {num(hist)}, cho biết MACD đang {relation} đường tín hiệu.")
    if "RSI_MACD" in packet["conflicts"]:
        lines.append(CONFLICTS["RSI_MACD"])
    elif rsi is not None and hist is not None and (rsi - 50)*hist > 0:
        lines.append("Cả hai quan sát cùng nghiêng về động lượng " + ("yếu." if hist < 0 else "mạnh."))
    return " ".join(lines) or "Chưa đủ lịch sử để diễn giải RSI và MACD."


def volume(packet):
    value = packet["volume"].get("rvol")
    if value is None:
        return "Chưa có RVOL20 để so khối lượng với mức tham chiếu của chính mã."
    relationship = "cao hơn" if value > 1 else "thấp hơn" if value < 1 else "bằng"
    return f"RVOL20 là {num(value)} lần, nghĩa là khối lượng {relationship} mức trung bình tham chiếu."


def obv(packet):
    methods = packet["obv"].get("methods", {})
    words = []
    slope = methods.get("SLOPE")
    if slope is not None:
        words.append("OBV " + ("nghiêng lên" if slope > 0 else "nghiêng xuống" if slope < 0 else "tương đối phẳng") + ".")
    if methods.get("NOBV20") is not None:
        obv20=methods["NOBV20"]
        direction="nghiêng về các quan sát tăng giá" if obv20>0 else "nghiêng về các quan sát giảm giá" if obv20<0 else "cân bằng theo cách tính này"
        words.append(f"NOBV20 là {num(obv20, 3)}: khối lượng gắn với hướng giá {direction}. "
                     "Chỉ báo lấy thay đổi OBV chia tổng khối lượng của 20 quan sát; không đo tiền vào hoặc ra.")
    confirmation = {"AGREE_UP":"Giá và OBV cùng nghiêng lên.", "AGREE_DOWN":"Giá và OBV cùng nghiêng xuống.",
                    "DISAGREE":"Giá và OBV chưa đồng thuận."}.get(methods.get("PRICE_CONFIRMATION"))
    if confirmation:
        words.append(confirmation)
    if packet["obv"].get("mode") == "SELECTED_METHOD":
        if methods.get("MOVING_AVERAGE") is not None:
            words.append(f"Chênh lệch OBV theo phương pháp trung bình là {num(methods['MOVING_AVERAGE'])}.")
        breakout = {"ABOVE":"OBV trên biên tham chiếu.", "BELOW":"OBV dưới biên tham chiếu.",
                    "WITHIN":"OBV trong biên tham chiếu."}.get(methods.get("BREAKOUT"))
        if breakout:
            words.append(breakout)
        if methods.get("DIVERGENCE"):
            found = bool(methods["DIVERGENCE"].get("events"))
            words.append(("Có" if found else "Chưa ghi nhận") + " phân kỳ trong phép kiểm tra tham khảo.")
    if not words:
        return "Chưa đủ dữ liệu để diễn giải OBV theo phương pháp đang chọn."
    return " ".join(words) + " OBV tích lũy khối lượng theo hướng đổi giá và không đo dòng tiền thực tế."


def volatility(packet):
    v = packet["volatility"]
    value = v.get("atr_percent")
    if value is None:
        return "Chưa có ATR% để đánh giá biên độ."
    tone = {"LOW":"thấp", "NORMAL":"thông thường", "HIGH":"cao", "VERY_HIGH":"rất cao"}.get(v.get("state"))
    compare = f", thuộc mức {tone} so với lịch sử của mã" if tone else ", chưa đủ cơ sở xếp mức so với lịch sử"
    return f"ATR% là {num(value)}%{compare}. Chỉ báo mô tả biên độ dao động và không xác định hướng giá."


def zones(packet, query=""):
    z, close = packet["zones"], packet["reference_close"]
    regions = z.get("zones", [])
    prior = z.get("prior_extrema", {}).get("20", {})
    state = z.get("state")
    lines = []
    if close is not None and prior and state in {"BELOW_SUPPORT", "ABOVE_RESISTANCE"}:
        is_below = state == "BELOW_SUPPORT"
        side, name = ("dưới", "hỗ trợ") if is_below else ("trên", "kháng cự")
        bound = prior["low" if is_below else "high"]
        lines.append(f"Giá đóng cửa {num(close,0)} nằm {side} mốc {name} {num(bound,0)} của biên giá trước đó.")
    if regions and close is not None:
        if "ho tro" in query and "khang cu" not in query:
            selected = next((r for r in regions if r["lower"]<=close), None)
            if state == "BELOW_SUPPORT" and regions[0]["lower"]>close:
                r = regions[0]
                lines.append(f"Vùng giá gần nhất phía trên là {num(r['lower'])}–{num(r['upper'])}. Giá đã nằm dưới vùng này.")
        elif "khang cu" in query and "ho tro" not in query:
            selected = next((r for r in regions if r["upper"]>=close), None)
        else:
            selected = regions[0]
        if selected:
            low, high = selected["lower"], selected["upper"]
            side = "dưới" if close < low else "trên" if close > high else "trong"
            lines.append(f"Vùng giá tham chiếu {'ở phía ' + ('dưới' if side == 'trên' else 'trên') if side != 'trong' else 'bao quanh giá'} là {num(low)}–{num(high)}.")
        elif not lines:
            lines.append("Chưa thấy vùng đã xác nhận ở phía được hỏi trong các vùng đang theo dõi.")
    if lines:
        return " ".join(lines) + " Đây là mốc tham chiếu từ dữ liệu đã có. Giá có thể đi xuyên qua vùng."
    return "Chưa đủ bằng chứng để xác định vùng hỗ trợ hoặc kháng cự gần."


def relative(packet):
    r = packet["relative"].get("VNINDEX", {}).get("20")
    if not r:
        return "Chưa đủ ngày quan sát chung để so biến động với VN-Index."
    gap = r["relative_pct"]
    comparison = ("cao hơn" if gap>0 else "thấp hơn") + f" {num(abs(gap))} điểm phần trăm" if gap else "ngang bằng"
    return (f"Từ {date_vi(r['start'])} đến {date_vi(r['end'])}, giá cổ phiếu đổi {percent_vi(r['stock_pct'])} "
            f"trong khi VN-Index đổi {percent_vi(r['benchmark_pct'])}. Mức thay đổi của cổ phiếu {comparison} so với thị trường. "
            "Cơ sở điều chỉnh chưa được xác minh, nên phép so sánh chỉ mô tả chuỗi giá.")


def session_freshness(packet):
    observation=packet["eod_date"]
    if observation==packet["as_of"]:
        return "Có quan sát EOD cùng phiên."
    state={
        "NO_TRADE_CONFIRMED":"Phiên đánh giá đã xác minh không có giao dịch.",
        "SUSPENDED_CONFIRMED":"Phiên đánh giá thuộc thời gian đình chỉ đã xác minh.",
    }.get(packet.get("evaluation_session_status"),"Phiên đánh giá chưa có bar cùng ngày. Chưa xác minh trạng thái giao dịch.")
    return (f"{state} Ngày quan sát gần nhất: {observation or 'chưa có'}. "
            "Chỉ báo và xu hướng thuộc lịch sử. Không có tín hiệu mới từ phiên này.")


def quality(packet):
    notes = []
    if packet["eod_date"] != packet["as_of"]:
        notes.append(session_freshness(packet))
    activity = packet["trading_activity_v2"]["classification"]
    if activity == "SUSPENDED":
        notes.append("Có bằng chứng đình chỉ giao dịch. Chưa có căn cứ đánh giá diễn biến hiện tại.")
    if activity == "NO_RECENT_TRADE":
        notes.append("Chưa có giao dịch trong các phiên gần đây đã được xác minh.")
    if activity == "SHORT_HISTORY" or packet["analytical_readiness"] == "INSUFFICIENT":
        notes.append("Lịch sử còn ngắn hoặc thiếu đầu vào, nên một số chỉ báo và kết luận chưa có đủ căn cứ.")
    elif packet["quality"]["data_quality"] in {"CAUTION", "LIMITED"} and packet["eod_date"] == packet["as_of"]:
        notes.append("Chuỗi có giới hạn về mức độ đầy đủ, nên cần đọc kết luận trong phạm vi dữ liệu quan sát được.")
    correction = packet["quality"].get("manual_price_value_check")
    if correction:
        ratio = num(correction["value_volume_ratio"], 0)
        low, high = (num(correction[key], 0) for key in ("low", "high"))
        notes.append(f"Bản ghi hiệu chỉnh ngày {correction['date']} có Value/Volume {ratio} ngoài khoảng thấp–cao "
                     f"{low}–{high}. Giá điều chỉnh và giá trị giao dịch khác cơ sở là một khả năng; "
                     "SSI chưa xác nhận nguyên nhân của ABT. Tỷ số này không dùng để suy ra giá khớp.")
    return notes


def realtime(packet):
    from mvp.realtime_context import build, narrate
    live=packet.get("live",{})
    context=build(live,packet)
    if context["price"] is None:
        return ("Chưa có tick realtime hợp lệ cho mã và ngày đang xem. Realtime theo dõi giao dịch nội phiên. "
                "Phân tích D1 dùng dữ liệu EOD đã công bố; tick riêng lẻ không cập nhật chỉ báo D1.")
    narrative=narrate(context)
    if packet["trend"]["state"] in {"UPTREND","DOWNTREND"}:
        d1="tăng" if packet["trend"]["state"]=="UPTREND" else "giảm"
        narrative += f" Diễn biến nội phiên không được dùng để thay đổi xu hướng D1 đang {d1}; cần quan sát phiên và cơ sở dữ liệu phù hợp."
    elif packet["trend"]["state"]=="MIXED":
        narrative += " Diễn biến nội phiên không xác nhận xu hướng D1 đang rõ ràng hơn."
    return narrative


def synthesis(packet):
    trend = packet["trend"]
    state = trend["state"]
    base = {
        "UPTREND":"Các điều kiện xu hướng ngày đang nghiêng tăng ở mốc quan sát.",
        "DOWNTREND":"Các điều kiện xu hướng ngày đang nghiêng giảm ở mốc quan sát.",
        "SIDEWAYS":"Dữ liệu ngày được xếp vào trạng thái đi ngang. Các khung thời gian vẫn có thể khác hướng.",
        "MIXED":"Bức tranh ngày còn đan xen. Bằng chứng chưa xác nhận một hướng rõ ràng.",
        "UNKNOWN":"Chưa có đủ căn cứ xác định xu hướng ngày.",
    }[state]
    conflicts = [CONFLICTS[key] for key in packet["conflicts"] if key in CONFLICTS]
    reasons = [REASONS[key] for key in trend["reasons"] if key in REASONS] if state == "MIXED" else []
    m = packet["momentum"]
    hist, rsi = m.get("histogram"), m.get("rsi")
    direction = {"UPTREND": 1, "DOWNTREND": -1}.get(state)
    supporting = []
    if direction and hist is not None and rsi is not None and min(hist*direction,(rsi-50)*direction)>0:
        if not {"TREND_MOMENTUM","RSI_MACD"} & set(packet["conflicts"]):
            supporting.append("RSI và MACD củng cố cách đọc động lượng ở cùng hướng với xu hướng ngày.")
    if m.get("rsi_state") == "OVERSOLD":
        supporting.append("RSI quá bán mô tả động lượng yếu và chưa đủ để xác nhận khả năng đảo chiều.")
    if m.get("rsi_state") == "OVERBOUGHT":
        supporting.append("RSI quá mua mô tả động lượng mạnh, trong khi RVOL hoặc xu hướng chính có thể chưa xác nhận sự tiếp diễn.")
    if state == "MIXED":
        supporting = [p for p in supporting if not p.startswith("RSI và MACD")]
    if state == "SIDEWAYS":
        short = HORIZON[trend["short"]["state"]]
        if short == "giảm" and packet["zones"].get("state") == "BELOW_SUPPORT":
            supporting.append("Khung ngày đi ngang có thể đang suy yếu vì xu hướng ngắn hạn đã giảm và giá nằm dưới vùng hỗ trợ.")
    if state == "UPTREND" and m.get("rsi_state") == "OVERBOUGHT":
        if not conflicts:
            supporting.append("Xu hướng chính tăng vẫn được tách bạch với trạng thái quá mua của động lượng hiện tại.")
    parts = [base, *reasons, *supporting, *conflicts, *quality(packet)]
    return " ".join(dict.fromkeys(parts))


def sections(packet):
    return tuple(zip(HEADINGS, (panel(packet), " ".join((momentum(packet), volume(packet), obv(packet))),
        " ".join((volatility(packet), zones(packet))), relative(packet), synthesis(packet))))


RISK_LESSONS = (
    (r"\b(ohlc dieu chinh|gia dieu chinh|gia chua dieu chinh|gia nghien cuu)\b",
     "EDU:SSI:PRICE_BASIS",
     "SSI xác nhận nến ngày của data/ohlc và data/file đã điều chỉnh theo sự kiện quyền. "
     "SSI có thể tính lại lịch sử khi có sự kiện mới. Chưa có xác nhận tương đương cho Securities Summary. "
     "Giá dùng để đọc chuỗi nghiên cứu chưa xác nhận giá có thể khớp trong quá khứ."),
    (r"\b(value/volume|value volume)\b", "EDU:SSI:TRADE_VALUE",
     "Giá trị khớp lệnh và khối lượng khớp lệnh là hai trường riêng với giao dịch thỏa thuận. "
     "Chỉ dùng tỷ số khi đã xác minh cùng phạm vi và đơn vị. Chênh lệch cơ sở giá là một khả năng, "
     "nhưng SSI chưa xác nhận đó là nguyên nhân với ABT."),
    (r"\b(corporate action|su kien quyen).*\b(lich su|gia)\b", "EDU:SSI:RESTATEMENT",
     "SSI có thể điều chỉnh lại lịch sử OHLC khi có sự kiện quyền mới. Cần đối chiếu dữ liệu cũ với bản mới "
     "cùng nguồn trước khi nối chuỗi. Trường ratio là hệ số điều chỉnh giá, không phải tỷ lệ quyền."),

    (r"\btrailing stop\b", "EDU:TRAILING_STOP", "Trailing stop dịch mốc dừng theo hướng thuận lợi để bảo vệ phần lợi nhuận đã có. Mốc dừng không bảo đảm giá khớp, nhất là khi giá nhảy qua mốc."),
    (r"\btp[12]\b", "EDU:TAKE_PROFIT", "TP1 là mốc chốt lời đầu tiên. TP2 là mốc tiếp theo. Chốt một phần ở TP1 giảm lượng vị thế còn chịu rủi ro; phần còn lại có thể tiếp tục theo kế hoạch đến TP2."),
    (r"\b(stop loss|sl)\b", "EDU:STOP_LOSS", "Stop loss là mốc dừng lỗ trong kế hoạch quản trị rủi ro. Khi giá chạm mốc, kế hoạch có thể yêu cầu thoát vị thế. Thanh khoản và khoảng trống giá có thể làm giá thực hiện khác mốc."),
    (r"\brvol.*chac chan.*tin hieu mua\b", "EDU:RVOL:1", "RVOL cao cho thấy khối lượng vượt mức tham chiếu. Nó có thể xuất hiện khi giá tăng hoặc giảm và tự nó không xác nhận tín hiệu mua."),
)


def freshness_answer(packet, cutoff, query):
    observation=packet["eod_date"]
    if "co che cap nhat" in query and observation!=packet["as_of"]:
        return ("Ngày của thị trường lấy từ phiên đã công bố; mỗi mã chỉ tiến ngày khi có quan sát hợp lệ. "
                f"Ngày quan sát cuối của mã là {observation or 'chưa có'}. Khi thiếu bar cùng phiên, "
                "hệ thống giữ ngày này và không đưa mã vào so sánh cùng ngày.")
    if "du lieu phien moi" in query or "gia dang luu" in query:
        if observation!=packet["as_of"]:
            return session_freshness(packet)
        return ("Khi chưa có phiên mới đủ điều kiện công bố, giữ cutoff gần nhất. Chỉ báo hiện có "
                "tiếp tục mô tả phiên đã quan sát; không cập nhật D1 bằng tick realtime.")
    if "cu hon" in query and observation==cutoff:
        return (f"Ngày quan sát {observation} trùng cutoff thị trường. Chênh lệch có thể xảy ra khi "
                "một mã chưa có bar cùng phiên, đã xác minh không giao dịch hoặc thuộc thời gian đình chỉ.")
    if observation!=packet["as_of"]:
        return session_freshness(packet)
    if observation and observation<cutoff:
        return f"Bạn đang xem ngày lịch sử {packet['as_of']}. Thị trường đã công bố đến {cutoff}."
    return f"Ngày đánh giá {packet['as_of']}. Quan sát EOD của mã {observation or 'chưa có'}."


def compare_pair(left, right, query):
    from mvp.mentor_reasoning import arithmetic_operations

    names=left["symbol"],right["symbol"]
    cause="khac nhau" in query and "nhan dinh" in query
    requested={field for field,pattern in (
        ("rsi",r"rsi\d*"),("atr_percent",r"atr\d*|bien dong|bien do|dao dong"),
        ("rvol",r"rvol\d*|khoi luong tuong doi"),("NOBV20",r"(?:n)?obv\d*")
    ) if re.search(rf"\b(?:{pattern})\b",query)}
    lines,areas=[],[]
    if not requested and "don gian hon" not in query:
        states=[TREND[p["trend"]["state"]] for p in (left,right)]
        lines.append(f"Xu hướng D1: {names[0]} {states[0]}, {names[1]} {states[1]}.")
        areas.append("trend")
    fields=(("rsi","RSI14","rsi_14","momentum","chỉ số tương quan mức tăng và giảm giá trên thang 0–100"),
            ("atr_percent","ATR%","atr_percent","volatility","biên độ tương đối so với giá"),
            ("rvol","RVOL20","rvol","volume","khối lượng tương đối so với mức tham chiếu"),
            ("NOBV20","NOBV20",None,"obv","khối lượng tích lũy chuẩn hóa"))
    for key,label,field,area,meaning in fields:
        if requested and key not in requested or not requested and (cause or "don gian hon" in query) and key not in {"rsi","atr_percent"}:
            continue
        a,b=(p["indicators"].get(field) if field else p["obv"]["methods"].get(key) for p in (left,right))
        if a is None or b is None:
            if key in requested:
                lines.append(f"Chưa đủ {label} cùng phiên cho cả hai mã.")
            continue
        fmt=percent_vi if key=="atr_percent" else num
        higher=f"{names[0] if a>b else names[1]} có {meaning} cao hơn" if a!=b else f"Hai mã có cùng {meaning}"
        if key=="rsi" and (a<30)!=(b<30):
            higher+=f"; {names[0] if a<30 else names[1]} dưới mốc quá bán tham chiếu 30"
        if key=="NOBV20":
            directions=["nghiêng về các quan sát tăng giá" if value>0 else
                        "nghiêng về các quan sát giảm giá" if value<0 else "cân bằng theo cách tính này" for value in (a,b)]
            higher=f"{names[0]} {directions[0]}, {names[1]} {directions[1]}. Chỉ báo không đo dòng tiền"
        lines.append(f"{label}: {names[0]} {fmt(a)}, {names[1]} {fmt(b)}. {higher}.")
        unit={"rsi":"điểm RSI","atr_percent":"%","rvol":"lần","NOBV20":"tỷ số"}[key]
        for title,value,suffix in arithmetic_operations(query,a,b,unit,left.get("eod_date"),right.get("eod_date")):
            lines.append(f"{title} {label}: {num(value)} {suffix}." if value is not None
                         else f"{title} {label} không khả dụng vì mẫu số bằng 0.")
        areas.append(area)
    if not requested and not cause and "don gian hon" not in query:
        a,b=(p["relative"].get("VNINDEX",{}).get("20") for p in (left,right))
        if a and b and (a["start"],a["end"])==(b["start"],b["end"]):
            lines.append(f"Biến động chuỗi giá cùng cửa sổ VN-Index {a['start']} đến {a['end']}: "
                         f"{names[0]} {percent_vi(a['stock_pct'])}, {names[1]} {percent_vi(b['stock_pct'])}.")
            areas.append("relative")
    return lines,areas


def compare_group(packets, query):
    if len(packets)==2:
        return compare_pair(*packets,query)
    fields=(("rsi","RSI14","rsi_14","momentum"),("atr","ATR%","atr_percent","volatility"),
            ("rvol","RVOL20","rvol","volume"),("obv","NOBV20",None,"obv"))
    simplified="don gian hon" in query
    relevant=[field for field in fields if field[0] in query or field[0]=="atr" and any(
        word in query for word in ("dao dong","bien dong")) or simplified and field[0] in {"rsi","atr"}]
    lines,areas=[],[]
    if not relevant:
        lines.append("Xu hướng D1: "+"; ".join(f"{p['symbol']} {TREND[p['trend']['state']]}" for p in packets)+".")
        areas.append("trend")
    for _, label, field, area in relevant or fields:
        values=[(p["symbol"],p["indicators"].get(field) if field else p["obv"]["methods"].get("NOBV20")) for p in packets]
        if not any(v is not None for _,v in values):
            continue
        fmt=percent_vi if label=="ATR%" else num
        line=f"{label}: "+", ".join(f"{symbol} {fmt(value)}" for symbol,value in values)+"."
        if label=="ATR%":
            observed=[(value,symbol) for symbol,value in values if value is not None]
            if len(observed)>=2:
                high=max(value for value,_ in observed)
                leaders=", ".join(symbol for value,symbol in observed if value==high)
                line+=f" {leaders} có biên độ tương đối lớn nhất trong các mã có số liệu; mức này không cho biết hướng giá."
        lines.append(line)
        areas.append(area)
    if not lines:
        lines.append("Chưa đủ chỉ báo để đối chiếu nhóm mã trong phiên này.")
    return lines,areas


def trend_explanation(packet, query):
    if packet["eod_date"] is None or packet["eod_date"]!=packet["as_of"]:
        return None
    combined=all(re.search(rf"\b{term}\b",query) for term in ("rsi","macd","xu huong")) and bool(
        re.search(r"\b(dong thuan|cung chieu|trai chieu)\b",query))
    medium="trung han" in query and bool(re.search(r"\b(chi bao|co so|giai thich)\b",query))
    if not (combined or medium):
        return None
    trend=packet["trend"]
    ids=packet["evidence_ids"]
    refs=["trend","momentum","quality"]
    state=trend["state"]
    m=packet["momentum"]
    if combined:
        rsi,hist=m.get("rsi"),m.get("histogram")
        direction={"UPTREND":1,"DOWNTREND":-1}.get(state)
        if direction is None or rsi is None or hist is None or rsi==50 or not hist:
            lead="Chưa đủ bằng chứng để kết luận cả ba cùng chiều."
        elif min((rsi-50)*direction,hist*direction)>0:
            lead=f"Cả xu hướng ngày, RSI và MACD đều nghiêng {'tăng' if direction>0 else 'giảm'}."
        else:
            lead="Ba thành phần chưa đồng thuận. Ít nhất một thước đo động lượng đang ngược hướng xu hướng ngày."
        lines=[lead,momentum(packet)]
        if direction is None:
            lines.insert(1,"Xu hướng ngày "+TREND[state]+".")
    else:
        horizon=HORIZON[trend["medium"]["state"]]
        lines=[f"Xu hướng trung hạn của {packet['symbol']} hiện {horizon}."]
        averages=packet["indicators"]
        if averages.get("sma_50") is not None:
            lines.append(f"SMA50 là {num(averages['sma_50'])}. Vị trí giá so với SMA50, hướng của đường này "
                         "và cấu trúc đỉnh đáy là các căn cứ để đọc hướng trung hạn.")
        structure={"HIGHER_HIGHS_HIGHER_LOWS":"đỉnh và đáy sau đều cao hơn",
                   "LOWER_HIGHS_LOWER_LOWS":"đỉnh và đáy sau đều thấp hơn",
                   "RANGE_BOUND":"đỉnh đáy còn trong vùng dao động",
                   "MIXED_STRUCTURE":"đỉnh và đáy chưa cùng hướng"}.get(trend.get("structure"))
        if structure:
            lines.append("Cấu trúc giá tại mốc đánh giá: "+structure+".")
        lines.append(momentum(packet))
        if packet["volume"].get("rvol") is not None:
            lines.append(volume(packet)+" Chỉ báo này bổ sung bối cảnh mức tham gia của phiên.")
            refs.append("volume")
    return {"lines":[f"{packet['symbol']} · Ngày đánh giá {packet['as_of']}",*lines],
            "limitations":quality(packet),"evidence_refs":[ids[k] for k in refs if k in ids],"integrated":True}



def answer(packet, query):
    key = focus(query) or "overall"
    for pattern, evidence, lesson in RISK_LESSONS:
        if re.search(pattern,query):
            return {"lines":[lesson],"limitations":[],"evidence_refs":[evidence]}
    if packet["eod_date"]!=packet["as_of"] and key in {
            "trend","mixed","comparison","averages","momentum","obv","volume","volatility","zones"
    } and re.search(r"\b(hien tai|moi nhat|hom nay|phien nay)\b",query):
        return {"lines":[session_freshness(packet)],"limitations":[],
                "evidence_refs":[packet["evidence_ids"]["quality"]]}
    if re.search(r"\b(phan bien|chua thuyet phuc|chua ung ho|dau hieu nao chua|bang chung nguoc lai|dau hieu trai chieu)\b",query):
        conflicts=[CONFLICTS[k] for k in packet["conflicts"] if k in CONFLICTS]
        if conflicts:
            lines=["Điểm cần kiểm tra lại: "+line for line in conflicts[:3]]
        else:
            lines=["Gói dữ liệu chưa ghi nhận xung đột giữa các kiểm tra hiện có. "
                   "Sự đồng thuận của chỉ báo chỉ mô tả phiên đã quan sát; một phiên phá vùng giá hoặc "
                   "động lượng đổi hướng sẽ cần đọc lại nhận định."]
        return {"lines":lines,"limitations":quality(packet),
                "evidence_refs":[packet["evidence_ids"][area] for area in ("conflicts","trend","quality")]}
    if integrated:=trend_explanation(packet,query):
        return integrated
    i = packet["indicators"]
    def average_details():
        values = [f"SMA{size} {num(i[f'sma_{size}'])}" for size in (20,50,200) if i.get(f"sma_{size}") is not None]
        return ("Ở mốc quan sát có " + ", ".join(values) + ". Cửa sổ dài hơn phản ứng chậm hơn với giá mới."
                if values else "Chưa có đường trung bình đủ dữ liệu cho câu hỏi này.")
    if key=="risk" and "ho tro" in query and "giai thich them" in query:
        return {"lines":["Giá xuyên qua hỗ trợ cho thấy vùng đó đang bị thử thách. "
                         "Để xác nhận lệnh bán, còn cần điều kiện của chiến lược và dữ liệu đủ tin cậy."],
                "limitations":quality(packet),
                "evidence_refs":[packet["evidence_ids"][area] for area in ("zones","quality","limitations")]}
    renderers = {
        "dashboard": (lambda: f"Ngày đánh giá là {packet['as_of']}. Quan sát EOD gần nhất của mã là "
                              f"{packet['eod_date'] or 'chưa có'}. Xem xu hướng D1 và cảnh báo dữ liệu "
                              "trước; giá trong thẻ realtime có thời điểm cập nhật riêng.",
                      ("trend","quality","limitations")),
        "risk": (lambda: ("Phá hỗ trợ chỉ ghi nhận giá đi qua vùng tham chiếu. Cần kiểm tra ngày tín hiệu, "
                          "độ đầy đủ và điều kiện xác nhận của chiến lược trước khi diễn giải thành lệnh. "
                          if "ho tro" in query else "Kiểm tra ngày tạo tín hiệu và chất lượng dữ liệu trước khi sử dụng. ")
                         + f"Ngày quan sát của mã: {packet['eod_date'] or 'chưa có'}. "
                         f"Chất lượng: {packet['quality']['data_quality']}. "
                         "Kết quả lịch sử không thay thế tín hiệu cùng phiên. "
                         "Dữ liệu hiện tại chưa được duyệt để xác nhận khả năng khớp lệnh.",
                 ("trend","quality","limitations","zones")),
        "realtime": (lambda: realtime(packet), ("live","realtime","quality","limitations")),
        "zones": (lambda: zones(packet, query), ("zones", "trend")),
        "mixed": (lambda: synthesis(packet), ("trend", "momentum", "conflicts", "quality", "limitations")),
        "comparison": (lambda: relative(packet), ("relative", "market")),
        "obv": (lambda: obv(packet), ("obv",)),
        "volume": (lambda: volume(packet), ("volume",)),
        "volatility": (lambda: volatility(packet), ("volatility",)),
        "momentum": (lambda: momentum(packet), ("momentum", "conflicts")),
        "averages": (average_details, ("trend", "sma200_context")),
        "quality": (lambda: ("Không giao dịch đã xác minh cần bằng chứng đúng mã và phiên. "
                             "Với SSI, giá trị 0 hoặc HTTP 204 có thể biểu thị không có số liệu. "
                             "Thiếu dữ liệu là chưa có bar hoặc chưa xác định được việc giao dịch. "
                             + " ".join(quality(packet))) if "khong giao dich" in query or "thieu du lieu" in query else
                            " ".join(quality(packet)) or "Chưa thấy cảnh báo chất lượng ảnh hưởng trực tiếp đến nhận định.",
                    ("quality", "limitations")),
        "trend": (lambda: panel(packet), ("trend", "weekly")),
    }
    if key == "overall":
        paragraphs = [body for _, body in sections(packet)]
        refs = ("trend","weekly","momentum","volume","obv","volatility","zones","relative","conflicts","quality","limitations")
    else:
        render, refs = renderers[key]
        paragraphs = [render()]
        if key=="zones" and "giai thich them" in query:
            paragraphs.append(
                "Kháng cự là vùng theo dõi phản ứng khi giá đi lên. Cần thêm quan sát để biết phản ứng có lặp lại hay không."
                if "khang cu" in query and "ho tro" not in query else
                "Hỗ trợ là vùng theo dõi phản ứng khi giá đi xuống. Khi giá đóng cửa bên dưới, cần thêm quan sát "
                "để đánh giá vùng này còn ý nghĩa hay không."
            )
    notes = quality(packet) if key not in {"overall", "mixed", "quality"} else []
    ids = packet["evidence_ids"]
    refs = tuple(dict.fromkeys((*refs, *(("quality", "limitations") if notes else ()))))
    return {"lines":[f"{packet['symbol']} · Ngày đánh giá {packet['as_of']}", *paragraphs],
            "limitations":notes, "evidence_refs":[ids[k] for k in sorted(refs) if k in ids]}


def suggestions(packet):
    trend = packet["trend"]["state"]
    rsi = packet["momentum"].get("rsi_state")
    zone = packet["zones"].get("state")
    prompts = ["Nhận định tổng hợp về cổ phiếu này."]
    if trend == "MIXED":
        prompts.append("Vì sao các tín hiệu đang đan xen?")
    if rsi in {"OVERSOLD", "OVERBOUGHT"}:
        prompts.append("Giải thích vùng quá bán của mã này." if rsi == "OVERSOLD" else "Giải thích vùng quá mua của mã này.")
    if zone in {"BELOW_SUPPORT", "ABOVE_RESISTANCE"}:
        prompts.append("Giải thích vùng giá vừa bị phá vỡ.")
    elif packet["zones"].get("zones"):
        prompts.append("Giải thích vùng hỗ trợ gần nhất.")
    if quality(packet) and len(prompts)<4:
        prompts.append("Giới hạn dữ liệu ảnh hưởng thế nào?")
    return tuple(dict.fromkeys((*prompts, "Xu hướng ngắn hạn và trung hạn ra sao?", "RSI và MACD khác nhau thế nào?")))[:4]

