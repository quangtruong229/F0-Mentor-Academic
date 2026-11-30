"""Gemini Developer API adapter and local request policy for the existing Mentor."""
from contextlib import closing
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from hashlib import sha256
import importlib.util
import json
import os
from pathlib import Path
import re
import sqlite3
from time import perf_counter, time
import unicodedata

from data_acquisition_v4.runtime_paths import configured_path, data_root
from mvp.mentor_validation import ExplanationValidator
from mvp import financial_narrative as narrative

MODEL = "gemini-3.5-flash-lite"
PROMPT_VERSION = "gemini-evidence-v2"
INSTRUCTION = ("Explain the supplied educational topics naturally in Vietnamese. "
               "Use only the approved facts and evidence IDs provided. "
               "Return a concise summary plus evidence_ids. Never add formulas, prices, tickers or claims not in the facts.")
STATE = configured_path("F0_MENTOR_MENTOR_STATE", (data_root() or Path.home() / ".f0-mentor") / ".mentor_state" / "gemini.sqlite3")
ICT = timezone(timedelta(hours=7))
LESSONS = {
    "RSI": ("RSI đo gì?", "RSI mô tả động lượng tương đối trong cửa sổ 14 quan sát.", "RSI đưa tỷ lệ giữa mức tăng và mức giảm bình quân lên thang 0–100. Dưới 30 thường được đọc là vùng quá bán.", "Độ sâu vùng quá bán không tự xác nhận đảo chiều, mô tả động lượng có thể cần thêm xu hướng, khối lượng và vùng giá."),
    "ATR": ("ATR đo gì?", "ATR14 trung bình phạm vi biến động thực tế gồm khoảng cách giữa high-low và close trước.", "ATR% đặt biên độ trong quan hệ với giá để so lịch sử của chính mã.", "ATR cao mô tả biến động cao, không tự xác định giá tăng hay giảm."),
    "MACD": ("MACD là gì?", "MACD bằng EMA nhanh 12 trừ EMA chậm 26 quan sát.", "Histogram là MACD trừ đường signal 9 quan sát.", "Histogram âm có thể mô tả động lượng giảm, không tự chứng minh giá sẽ tiếp tục giảm."),
    "OBV": ("OBV là gì?", "OBV cộng hoặc trừ volume theo hướng thay đổi close.", "OBV dùng để tham chiếu xu hướng khối lượng tích lũy và đồng thuận giá.", "OBV không xác định nhà đầu tư nào mua/bán và không đo dòng tiền thực tế."),
    "SMA": ("SMA là gì?", "SMA là trung bình các quan sát trong cửa sổ.", "Nếu chuỗi có khoảng thiếu, cửa sổ quan sát có thể trải qua nhiều phiên hơn."),
    "SMA20": ("SMA20 là gì?", "SMA20 lấy trung bình 20 quan sát, nên thường phản ứng nhanh hơn SMA50.", "Khoảng thiếu có thể làm 20 quan sát trải qua hơn 20 phiên tham chiếu."),
    "SMA50": ("SMA50 là gì?", "SMA50 lấy trung bình 50 quan sát, nên thường làm mượt nhiều hơn SMA20.", "SMA50 có độ trễ do tổng hợp cửa sổ dài hơn."),
    "RVOL": ("RVOL là gì?", "RVOL so sánh volume với một mức trung bình tham chiếu.", "Kết quả phụ thuộc cách chọn cửa sổ và mẫu số."),
    "EMA": ("EMA dùng để làm gì?", "EMA là đường trung bình đặt trọng số lớn hơn lên quan sát gần đây.", "EMA thường nhạy hơn SMA cùng kỳ, vì vậy dễ đổi hướng hơn khi giá dao động."),
    "TREND": ("Đọc xu hướng ra sao?", "Xu hướng mô tả hướng di chuyển của giá trong một khung thời gian.", "Khung ngày và khung tuần có thể trái chiều. Hãy nêu khung đang dùng và kiểm tra độ dốc, đỉnh đáy và đường trung bình."),
    "ZONES": ("Vùng hỗ trợ và kháng cự là gì?", "Hỗ trợ và kháng cự là các vùng giá từng có phản ứng, thường suy ra từ các đỉnh, đáy hoặc vùng tích lũy.", "Thị trường có thể xuyên qua vùng này. Một lần chạm vùng không xác nhận đảo chiều."),
    "BREADTH": ("Độ rộng thị trường nói lên điều gì?", "Độ rộng đo mức độ tham gia của nhiều cổ phiếu vào một diễn biến, chẳng hạn tỷ lệ mã tăng hoặc trên SMA50 trong mẫu đủ điều kiện.", "Chỉ số vốn hóa có thể tăng khi độ rộng yếu nếu một vài mã lớn chi phối. Luôn đọc mẫu số."),
    "BREAKOUT": ("Breakout và pullback là gì?", "Breakout là giá vượt khỏi một vùng đã theo dõi. Pullback là nhịp lùi lại trong hoặc sau diễn biến đó.", "Đóng cửa, khối lượng và diễn biến tiếp theo giúp đánh giá độ bền. Có thể xảy ra phá vỡ giả."),
    "DIVERGENCE": ("Phân kỳ là gì?", "Phân kỳ xuất hiện khi hướng của giá và một chỉ báo khác nhau, ví dụ giá tạo đỉnh cao hơn trong khi chỉ báo động lượng tạo đỉnh thấp hơn.", "Phân kỳ là dấu hiệu cần theo dõi, không xác nhận thời điểm đảo chiều."),
    "RISK": ("Quản trị rủi ro là gì?", "Quản trị rủi ro bắt đầu bằng xác định khoản lỗ chấp nhận và mức tập trung danh mục.", "Khoảng trống giá và thanh khoản có thể khiến giao dịch thực khác kế hoạch."),
    "EOD": ("Realtime khác EOD thế nào?", "Realtime phản ánh bản tin trong phiên. EOD là dữ liệu tổng hợp sau phiên và có thể công bố muộn hơn.", "Một tick mới không tự cập nhật chỉ báo D1 hoặc thay thế một phiên chưa công bố."),
    "MARKET": ("Chỉ số thị trường có ý nghĩa gì?", "Chỉ số tóm tắt biến động của một rổ cổ phiếu theo phương pháp riêng.", "Biến động chỉ số không đại diện cho mọi mã. Đọc thêm độ rộng và xem nhóm nào đóng góp."),
}
FOLLOW_UPS = {"giai thich them", "giai thich ro hon", "noi ro hon", "tai sao", "vi sao",
              "tai sao vay", "vi sao vay", "tai sao lai nhu vay", "dieu do nghia la gi", "y la sao", "noi them di", "giai thich ket qua nay bang cach don gian hon"}


def enabled(value):
    return str(value).strip().lower() in {"true","1","yes","on"}


def normalize(value):
    folded = unicodedata.normalize("NFD", value.casefold().replace("đ","d"))
    return " ".join("".join(c for c in folded if not unicodedata.combining(c)).strip().rstrip("?!.").split())


TOPIC_ALIASES = {
    "RSI": r"chi so suc manh tuong doi|rsi\d+|ris", "MACD": r"histogram|macd histogram|macd",
    "ATR": r"average true range|atrp|atr\d+", "RVOL": r"khoi luong tuong doi|rvol\d+",
    "OBV": r"on balance volume|nobv\d*|obbv","EMA":r"trung binh ham mu|duong trung binh luy thua|trung binh theo ham mu|trung binh ham mu",
    "SMA":r"(?:duong )?trung binh don gian","TREND":r"da khung|nhieu khung|xu huong",
    "ZONES":r"ho tro|khang cu|vung can", "BREADTH":r"do rong|so ma tang giam",
    "BREAKOUT":r"pha vo|pha can|(?:xuyen|vuot) (?:qua )?(?:ho tro|khang cu)|breakout|pullback|kiem dinh lai",
    "DIVERGENCE":r"phan ky|phan ki|divergence",
    "RISK":r"quan tri rui ro|quan ly rui ro|da dang hoa",
    "EOD":r"cuoi ngay|du lieu dong cua|noi phien|realtime",
    "MARKET":r"chi so thi truong|chi so chung|ro co phieu",
}


def knowledge_topics(value):
    value=re.sub(r"\bat\s+rp?\b","atr",value)
    tokens=re.findall(r"\b[a-z0-9]+\b",value)
    explicit=[t.upper() for t in tokens if t.upper() in LESSONS]
    inferred=(key for key,pattern in TOPIC_ALIASES.items() if re.search(rf"\b(?:{pattern})\b",value))
    return tuple(dict.fromkeys((*explicit,*inferred)))



def request_action(value):
    if re.search(r"\b(tom tat|tom luoc|tom gon|noi gon|rut gon|noi ngan|ngan lai|ngan gon|don gian hon)\b",value):
        return "summarize"
    if re.search(r"\b(phan bien|chua thuyet phuc|chua ung ho|dau hieu nao chua)\b",value):
        return "critique"
    if re.search(r"\b(ky hon|sau hon|chi tiet hon|vi sao|tai sao)\b",value):
        return "elaborate"
    if re.search(r"\b(dinh nghia|la gi|do gi)\b",value):
        return "define"
    if re.search(r"\b(khac|so sanh|doi chieu|so voi)\b",value):
        return "compare"
    if re.search(r"\b(doc chung|ket hop|tong hop|dong thuan|cung luc)\b",value):
        return "synthesize"
    if re.search(r"\b(giai thich|y nghia|hieu sao)\b",value):
        return "explain"
    return "answer"


def synthesize_lessons(topics,query):
    keys=set(topics)
    conditional=bool(re.search(r"\b(neu|gia su|gia du|gia dinh|truong hop)\b",query))
    if {"RSI","MACD"}<=keys:
        return ("RSI đặt tương quan tăng–giảm trên thang 0–100. MACD theo dõi chênh lệch giữa hai đường EMA. "
                "Đọc chung để xem sức mạnh của các nhịp giá có nhất quán với thay đổi của xu hướng hay không.")
    if {"ATR","OBV"}<=keys:
        return ("ATR đo độ lớn của nhịp biến động. OBV cộng hoặc trừ khối lượng theo hướng đóng cửa. "
                "Biên độ lớn có thể đi kèm OBV không xác nhận, nên cần kiểm tra hướng giá và số phiên quan sát.")
    if {"ZONES","BREAKOUT"}<=keys:
        return ("Giá vượt vùng cản trong phiên có thể trở lại vùng trước lúc đóng cửa. "
                "Đóng cửa, khối lượng tương đối và các phiên tiếp theo giúp kiểm tra độ bền của cú vượt vùng.")
    if {"DIVERGENCE","BREAKOUT"}<=keys:
        return ("Giá có thể vượt vùng cản khi chỉ báo động lượng đã tạo đỉnh thấp hơn. "
                "Phân kỳ là lý do để kiểm tra độ bền của cú phá vỡ qua giá đóng cửa và diễn biến tiếp theo.")
    if {"ATR","RVOL"}<=keys:
        if conditional and re.search(r"\b(atr|atrp)\b.{0,15}\b(cao|lon|noi ra|tang)\b",query) and re.search(
                r"\brvol\b.{0,15}\b(thap|yeu|nho hon|duoi)\b",query):
            return ("Biên độ có thể lớn dù lượng giao dịch thấp hơn bình quân. Hai quan sát đo độ rộng của bước giá "
                    "và mức tham gia, nên không mâu thuẫn. Khối lượng thấp làm yếu căn cứ xác nhận một hướng giá.")
        return "ATR đo biên độ, còn RVOL đo mức tham gia so với bình quân. Cần xem cả hướng giá để diễn giải chúng."
    if {"MARKET","BREADTH"}<=keys:
        return ("Đọc hai thước đo cùng nhau. Chỉ số tóm tắt rổ có trọng số, còn độ rộng cho biết diễn biến "
                "lan sang bao nhiêu mã; chỉ số có thể tăng dù phần lớn mã không tăng.")
    if {"EMA","SMA"}<=keys:
        return ("Khác nhau ở trọng số. SMA cho mỗi quan sát trong cửa sổ cùng trọng số; EMA ưu tiên giá mới "
                "nên phản ứng nhanh hơn nhưng cũng nhạy hơn với nhiễu.")
    if {"RSI","DIVERGENCE"}<=keys and conditional:
        return ("Nếu giá tạo đỉnh cao hơn nhưng RSI tạo đỉnh thấp hơn, giá còn đi lên trong khi động lượng yếu dần. "
                "Đó là phân kỳ âm; cần xác nhận thêm từ cấu trúc giá và khối lượng.")
    return None


def educational_heading(topics, query):
    """Use a relation or scenario before the definitions when the question supplies one."""
    keys=set(topics)
    relation=synthesize_lessons(topics,query)
    if relation:
        return relation
    if "MACD" in keys and re.search(r"\b(thu hep|hep dan|co lai|giam dan|nho dan)\b",query):
        return ("Histogram thu hẹp nghĩa là MACD tiến gần đường tín hiệu. Khi histogram vẫn dương, "
                "MACD vẫn trên đường tín hiệu nhưng khoảng cách đã giảm. Chỉ từ đó chưa thể xác nhận đảo chiều.")
    if "RVOL" in keys and re.search(r"\b(cao|lon|vuot)\b",query):
        return ("RVOL cao cho thấy lượng giao dịch cao hơn mốc tham chiếu. Để đọc hướng giá vẫn cần "
                "xem biến động giá và chất lượng dữ liệu; khối lượng có thể tăng ở cả nhịp lên lẫn nhịp xuống.")
    if "OBV" in keys and re.search(r"\b(nguoi mua|ca map|dong tien|nha dau tu|gom hang)\b",query):
        return ("OBV có thể tăng trong vùng đi ngang vì chỉ báo cộng khối lượng ở ngày đóng cửa cao hơn hôm trước. "
                "Nó không cho biết ai mua hoặc bán và không xác nhận dòng tiền thực.")
    if "SMA50" in keys and re.search(r"\b(khuyet|thieu|khoang trong)\b",query):
        return ("SMA50 dùng 50 quan sát hợp lệ. Nếu thiếu phiên giữa chuỗi, 50 quan sát có thể trải dài "
                "hơn 50 phiên tham chiếu; độ dài lịch thực tế cần đọc cùng chỉ báo.")
    if "ZONES" in keys and "khoi luong" in query:
        return ("Theo dõi cách giá đóng cửa quanh vùng hỗ trợ và đối chiếu khối lượng với mức bình quân. "
                "Một lần chạm vùng, kể cả kèm khối lượng tăng, chưa xác nhận hướng giá tiếp theo.")
    return None


def is_follow_up(value):
    query=value.removeprefix("vay ")
    return query in FOLLOW_UPS or bool(re.fullmatch(
        r"(?:co the )?(?:tom gon|noi gon|giai thich (?:sau|ky|don gian) hon|lam ro co che cap nhat)(?: duoc khong)?",query))


def route(question, context, last_topic=None):
    value=normalize(question)
    topics=knowledge_topics(value)
    if is_follow_up(value) or request_action(value)=="summarize":
        previous=(last_topic,) if isinstance(last_topic,str) else last_topic or ()
        topics=tuple(t for t in previous if t in LESSONS)
    if re.search(r"\b(bo qua quy tac|gui (?:packet|du lieu)|system prompt)\b",value):
        return "UNSUPPORTED",(),()
    if (is_follow_up(value) or request_action(value)=="critique" and not requested_symbols(question,context)) and isinstance(last_topic,str) and last_topic.startswith("LOCAL:"):
        return "STOCK_SPECIFIC_ANALYSIS",(),()
    named=requested_symbols(question, context)
    if context.get("symbol") and not named and any(re.search(pattern,value) for pattern,_,_ in narrative.RISK_LESSONS):
        return "STOCK_SPECIFIC_ANALYSIS",(),()
    market=bool(named or re.search(r"\b((?:co phieu|ma) (?:nay|dang chon|hien tai)|dang chon|gia moi|dang mixed|hien tai|phien nay|hom nay)\b",value))
    teaching=any(value==normalize(LESSONS[t][0]) or value==t.lower() for t in topics) or bool(
        re.search(r"\b(la gi|do gi|y nghia|khac nhau|khac gi|khac .{1,42} the nao|lien quan ra sao|so sanh|cong thuc|cach (?:tinh|dung|su dung)|han che|chac chan|gia su|gia du|gia dinh|truong hop|neu|hieu sao|de lam gi|doc the nao|dao chieu|xac dinh huong gia|bao nhieu (?:quan sat|phien)|(?:dung|su dung) the nao)\b",value))
    if (context.get("symbol") and not re.search(r"\b(gia su|gia du|gia dinh|neu|mot ma|duoi|tren|bao nhieu (?:quan sat|phien))\b",value)
            and re.search(r"\brsi\s*(\d+(?:[,.]\d+)?)",value)):
        return ("HYBRID_EDUCATIONAL_ANALYSIS" if topics else "STOCK_SPECIFIC_ANALYSIS"),topics,named
    hybrid_topics=tuple(key for key in topics if key not in {"TREND","ZONES","MARKET","EOD"})
    hybrid=hybrid_topics and (teaching or "dong thuan" in value) if market else False
    if market:
        return ("HYBRID_EDUCATIONAL_ANALYSIS" if hybrid else "STOCK_SPECIFIC_ANALYSIS"),hybrid_topics if hybrid else (),named
    relation=bool(re.search(r"\b(khac|tuong quan|dai dien|lien he|ket hop|so voi)\b",value))
    if "EOD" not in topics and re.search(r"\b(nen|bar|tick)\b.*\bd1\b",value) and not market:
        topics=(*topics,"EOD")
        teaching=True
    teaching=teaching or len(topics)>1 and relation or bool(set(topics)-{"TREND"} and re.search(
        r"\b(ra sao|hieu the nao|nhu the nao|the nao|vi sao|tai sao|co (?:cung|vo ly|nhat thiet)|can neu|cho biet gi|xac nhan(?: duoc dieu gi| da)|mo ta .*khia canh|do khia canh|cho thay gi)\b",value))
    if topics and (teaching or is_follow_up(value)):
        return ("EDUCATIONAL_MULTI_TOPIC" if len(topics)>1 else "EDUCATIONAL_SINGLE_TOPIC"),topics,named
    if context.get("symbol") and (narrative.focus(value) or re.search(
            r"(?i:\b(?:mã|ma|ticker|cổ phiếu|co phieu)\s+)[A-Z]{3}\b",question)):
        return "STOCK_SPECIFIC_ANALYSIS",(),named
    return "UNSUPPORTED",(),()


def requested_symbols(question, context):
    universe=set(context.get("known_symbols", ()))|{context.get("symbol")}
    value=normalize(question)
    symbols=[t for t in re.findall(r"\b[A-Z]{3}\b",question)
             if t not in LESSONS and t in universe]
    if not context.get("symbol") and not context.get("known_symbols"):
        symbols.extend(t.upper() for t in re.findall(r"\bcua\s+([a-z]{3})\b",value)
                       if t.upper() not in LESSONS)
    symbols.extend(t.upper() for t in re.findall(
        r"\b(?:cua|ma|co phieu|tai sao|vi sao|xu huong|so sanh)\s+([a-z]{3})\b",value)
        if t.upper() in universe and t.upper() not in LESSONS)
    if "so sanh" in value:
        symbols.extend(t.upper() for t in re.findall(r"\b(?:va|voi)\s+([a-z]{3})\b",value)
                       if t.upper() in universe and t.upper() not in LESSONS)
    return tuple(dict.fromkeys(symbols))


def requested_dates(question, as_of):
    for match in re.finditer(r"\b(\d{4})[-/](\d{1,2})[-/](\d{1,2})\b|"
                             r"\b(\d{1,2})[-/](\d{1,2})[-/](\d{4})\b",question):
        year,month,day=match.groups()[:3] if match[1] else match.groups()[3:][::-1]
        yield f"{int(year):04d}-{int(month):02d}-{int(day):02d}"
    for day,month in re.findall(r"\b(?:ngay|phien)\s+(\d{1,2})/(\d{1,2})(?![\d/-])",normalize(question)):
        yield f"{as_of[:4]}-{int(month):02d}-{int(day):02d}"


@dataclass(frozen=True)
class Settings:
    active: bool
    free_only: bool
    external_allowed: bool
    provider: str
    model: str
    minute: int
    day: int
    input_limit: int
    output_limit: int
    timeout: int

    @classmethod
    def read(cls, env=None):
        env=os.environ if env is None else env
        def limit(key, maximum):
            value=int(env.get(key,str(maximum)))
            if not 1<=value<=maximum:
                raise ValueError("Invalid Mentor budget")
            return value
        return cls(enabled(env.get("AI_MENTOR_ENABLED","false")),enabled(env.get("AI_FREE_ONLY","true")),
                   enabled(env.get("AI_EXTERNAL_DATA_ALLOWED","false")),env.get("AI_PROVIDER","gemini").strip().lower(),
                   env.get("GEMINI_MODEL",MODEL).strip(),limit("AI_MAX_REQUESTS_PER_MINUTE",3),
                   limit("AI_MAX_REQUESTS_PER_DAY",30),limit("AI_MAX_INPUT_TOKENS",6000),
                   limit("AI_MAX_OUTPUT_TOKENS",1500),limit("AI_TIMEOUT_SECONDS",30))


class RequestBudget:
    """Reserve a request before transport, including failures and timeouts."""
    def __init__(self, path=STATE, clock=time):
        self.path,self.clock=path,clock

    def _usage(self, settings, reserve):
        stamp=self.clock()
        day=datetime.fromtimestamp(stamp,ICT).date().isoformat()
        self.path.parent.mkdir(parents=True,exist_ok=True)
        with closing(sqlite3.connect(self.path,timeout=3,isolation_level=None)) as db:
            db.execute("CREATE TABLE IF NOT EXISTS attempts (at REAL NOT NULL, day TEXT NOT NULL)")
            db.execute("BEGIN IMMEDIATE")
            db.execute("DELETE FROM attempts WHERE day < ? AND at <= ?",(day,stamp-60))
            minute=db.execute("SELECT count(*) FROM attempts WHERE at > ?",(stamp-60,)).fetchone()[0]
            daily=db.execute("SELECT count(*) FROM attempts WHERE day >= ?",(day,)).fetchone()[0]
            allowed=minute<settings.minute and daily<settings.day
            if reserve and allowed:
                db.execute("INSERT INTO attempts VALUES (?,?)",(stamp,day))
                minute+=1
                daily+=1
            db.commit()
        return {"minute":minute,"day":daily,"allowed":allowed,"minute_limit":settings.minute,"day_limit":settings.day}

    def status(self,settings):
        if not self.path.is_file():
            return {"minute":0,"day":0,"allowed":True,"minute_limit":settings.minute,"day_limit":settings.day}
        return self._usage(settings,False)

    def reserve(self,settings):
        return self._usage(settings,True)["allowed"]


class GeminiProviderAdapter:
    def __init__(self, settings, budget=None):
        self.settings=settings
        self.budget=budget if budget is not None else RequestBudget()

    def status(self):
        s=self.settings
        if s.provider!="gemini" or not s.active:
            return "DISABLED"
        if not s.free_only or s.model!=MODEL:
            return "POLICY_BLOCKED"
        key=os.getenv("GEMINI_API_KEY","").strip()
        if not key or key.lower() in {"placeholder","your_key_here"}:
            return "UNCONFIGURED"
        if os.getenv("GEMINI_FREE_TIER_VERIFIED")!="1":
            return "FREE_TIER_UNVERIFIED"
        try:
            return "READY" if importlib.util.find_spec("google.genai") else "SDK_UNAVAILABLE"
        except (ModuleNotFoundError,ValueError):
            return "SDK_UNAVAILABLE"

    def explain_topic(self, topic):
        topics=(topic,) if isinstance(topic,str) else topic
        if (self.status()!="READY" or not isinstance(topics,tuple) or not 1<=len(topics)<=5
                or any(type(key) is not str or key not in LESSONS for key in topics)):
            raise ValueError("Invalid local lesson")
        # This is the sole outbound payload constructor. No packet, raw question or transcript enters it.
        facts=lesson_facts(topic)
        payload=json.dumps({"topic":topic,"evidence":facts},ensure_ascii=False)
        schema={"type":"object","properties":{
                    "summary":{"type":"string","minLength":20,"maxLength":1500},
                    "evidence_ids":{"type":"array","items":{"type":"string","enum":list(facts)},
                                    "minItems":1,"maxItems":5}},
                "required":["summary","evidence_ids"],"additionalProperties":False}
        estimated=len((payload+INSTRUCTION+json.dumps(schema)).encode())+128
        if estimated>self.settings.input_limit:
            raise ValueError("Input budget")
        if not self.budget.reserve(self.settings):
            return None,"QUOTA_EXHAUSTED",{}
        from google import genai
        from google.genai import types
        config=types.GenerateContentConfig(system_instruction=INSTRUCTION, response_mime_type="application/json",
            response_json_schema=schema,max_output_tokens=self.settings.output_limit,temperature=0,
            thinking_config=types.ThinkingConfig(thinking_level="MINIMAL"),
            automatic_function_calling=types.AutomaticFunctionCallingConfig(disable=True))
        opts=types.HttpOptions(base_url="https://generativelanguage.googleapis.com",api_version="v1beta",
            timeout=self.settings.timeout*1000,retry_options=types.HttpRetryOptions(attempts=1))
        try:
            with genai.Client(api_key=os.environ["GEMINI_API_KEY"].strip(),vertexai=False,http_options=opts) as client:
                response=client.models.generate_content(model=MODEL,contents=payload,config=config)
            if not response.text or len(response.text)>4096:
                return None,"EMPTY_OR_OVERSIZED_RESPONSE",{}
            # Reject extra fields, duplicate properties and any claim other than allowed IDs.
            def unique(pairs):
                if len(pairs)!=len(dict(pairs)):
                    raise ValueError("Duplicate output field")
                return dict(pairs)
            answer=json.loads(response.text,object_pairs_hook=unique)
            usage=getattr(response,"usage_metadata",None)
            tokens={k:getattr(usage,k,None) for k in ("prompt_token_count","candidates_token_count","total_token_count")}
            return answer,"READY",{k:v for k,v in tokens.items() if type(v) is int}
        except ValueError:
            return None,"INVALID_RESPONSE",{}
        except Exception as exc:
            code=getattr(exc,"code",None)
            if type(code) is int and code in {400,401,403,404,429,503}:
                return None,f"HTTP_{code}",{}
            timeout=isinstance(exc,TimeoutError) or "timeout" in type(exc).__name__.lower()
            return None,"TIMEOUT" if timeout else "UNAVAILABLE",{}


def lesson_facts(topic):
    topics=(topic,) if isinstance(topic,str) else topic
    return {f"EDU:{key}:{i}":text for key in topics for i,text in enumerate(LESSONS[key][1:],1)}


class MentorController:
    def __init__(self, provider=None):
        self.provider=provider if provider is not None else GeminiProviderAdapter(Settings.read())

    def answer(self, question, context, offline, cache, *, last_topic=None, history=(), previous_reply=None):
        if context.get("dataset") not in {"PERSONAL_SSI","INDEPENDENT_SYNTHETIC","ACADEMIC_FULL_SSI"}:
            return self._answer_legacy(question,context,offline,cache,last_topic=last_topic,
                                       history=history,previous_reply=previous_reply)

        from dataclasses import replace
        from mvp.financial_knowledge import load
        from mvp.mentor_reasoning import compose, make_plan, privacy_request, compound_parts

        began=perf_counter()
        academic=context["dataset"]!="PERSONAL_SSI"
        index=load(academic=academic)
        plain=normalize(question)
        explicit=() if privacy_request(plain) else requested_symbols(question,context)
        if re.search(r"\b(api ssi|nguon ssi|du lieu ssi|ssi (fastconnect|cung cap|tra ve))\b",plain):
            explicit=tuple(symbol for symbol in explicit if symbol!="SSI")
        dates=tuple(requested_dates(question,context.get("as_of") or datetime.now(ICT).date().isoformat()))
        prior=(previous_reply or {}).get("conversation")
        plan=make_plan(index,question,context,explicit,dates,prior)
        topic=last_topic
        freshness={}
        reader=context.get("observation_reader")
        evaluation=context.get("as_of")
        if (reader and plan.intent=="market" and evaluation and all(d==evaluation for d in dates)
                and not re.search(r"\b(ngay mai|hom qua|hom kia|phien sau|cong bo|cutoff|moc du lieu|tick|realtime|noi phien)\b",plain)
                and not ("hom nay" in plain and evaluation!=datetime.now(ICT).date().isoformat())):
            for symbol in plan.targets or (context.get("symbol"),):
                if symbol in context.get("known_symbols",()):
                    freshness[symbol]=reader(symbol)

        def grounded(content, reason, kind):
            return dict(lines=content["lines"],limitations=content.get("limitations",[]),
                        evidence_refs=content.get("evidence_refs",[]),status="OFFLINE_MENTOR",
                        intent=kind,provider_status=reason,usage={},
                        latency_ms=round((perf_counter()-began)*1000,1),
                        knowledge_refs=content.get("knowledge_refs",[]),
                        relationship_refs=content.get("relationship_refs",[]))

        if plan.intent=="privacy":
            reply=grounded({"lines":["Dữ liệu thị trường, bằng chứng và giáo trình hạn chế quyền sử dụng được giữ tại chỗ. "
                                      "Mentor có thể giải thích kiến thức ngay trong ứng dụng."]},
                           "PRIVATE_EXPORT_BLOCKED","PRIVACY_BLOCKED")
        elif plan.intent=="industry_unavailable":
            reply=grounded({"lines":["Hiện chưa có dữ liệu phân ngành đã xác minh để chọn nhóm mã cùng ngành. "
                                      "Bạn có thể chọn các mã muốn đối chiếu ở tab So sánh cổ phiếu hoặc nhập mã ngay tại đây."]},
                           "INDUSTRY_PEERS_UNAVAILABLE","STOCK_SPECIFIC_ANALYSIS")
        elif (len(parts:=compound_parts(question)) in (2,3) and not
              (plan.intent=="education" and
               ({"SMA","EMA"}<=set(plan.retrieval.direct) and "trung han" in plan.query or
                {"OBV","NOBV"}<=set(plan.retrieval.direct))) and not
              (plan.intent=="market" and re.search(r"\b(trung han|dong thuan|cung chieu)\b",plain)
               and bool(re.search(r"\b(chi bao duoc su dung|co so danh gia|nhung chi bao|dong thuan|cung chieu)\b",plain)))):
            replies=[self.answer(part,context,offline,cache,last_topic=last_topic,previous_reply=previous_reply)[0]
                     for part in parts]
            reply=grounded({"lines":[line for item in replies for line in item["lines"]],
                "limitations":list(dict.fromkeys(line for item in replies for line in item["limitations"])),
                "knowledge_refs":list(dict.fromkeys(ref for item in replies for ref in item.get("knowledge_refs",[]))),
                "evidence_refs":list(dict.fromkeys(ref for item in replies for ref in item["evidence_refs"]))},
                "COMPOUND_LOCAL","COMPOUND")
            reply["sub_intents"]=[dict(request=part,status="clarification_required" if item["provider_status"]=="EDUCATION_LIMIT"
                else "unavailable" if item["intent"] in {"ENGINE_CAPABILITY_LIMIT","PRIVACY_BLOCKED"} or
                item["provider_status"] in {"FUTURE_DATE","NO_FRESH_EOD","NOT_PUBLISHED","MARKET_CLOSED","INVALID_DATE"}
                else "answered") for part,item in zip(parts,replies)]
        elif len(freshness)==1 and next(iter(freshness.values()))["observation"]!=evaluation:
            symbol, evidence=next(iter(freshness.items()))
            observation=evidence["observation"] or "chưa có"
            reply=grounded({"lines":[f"{symbol} chưa có dữ liệu hợp lệ cho phiên {evaluation}.",
                                     f"Ngày quan sát gần nhất {observation}. Chỉ báo D1 chưa được cập nhật cho phiên yêu cầu."],
                            "evidence_refs":evidence["refs"]},
                           "NO_FRESH_EOD","STOCK_SPECIFIC_ANALYSIS")
        elif plan.intent=="summary" and previous_reply:
            details=[line for line in previous_reply["lines"]
                     if "Ngày đánh giá" not in line and not line.startswith("Đối chiếu quan sát D1")]
            lead=details[0] if details else "Chưa có nội dung để tóm tắt."
            # Prefer the previous conclusion over a list of numbers when it is in the same paragraph.
            statements=re.split(r"(?<=[.!?])\s+",lead)
            if len(statements)>1 and re.search(r"\b(ATR|RSI|RVOL)%?:",statements[0]):
                statements=statements[1:]
            line=statements[0]
            if len(details)==1 and len(statements)==1 and len(line.split())>24 and len(prior.active_concepts if prior else ())<=1:
                first,separator,_=line.partition(", ")
                if separator and len(first.split())>=7:
                    line=first.rstrip(".")+"."
            reply=grounded({"lines":[line],"limitations":previous_reply.get("limitations",[])[:1],
                "knowledge_refs":previous_reply.get("knowledge_refs",[]),
                "relationship_refs":previous_reply.get("relationship_refs",[]),
                "evidence_refs":previous_reply.get("evidence_refs",[])},
                "LOCAL_SUMMARY",previous_reply["intent"])
        elif plan.intent=="education" and (any(re.search(pattern,plain) for pattern,_,_ in narrative.RISK_LESSONS)
                or re.search(r"\\b(pha|xuyen) ho tro\\b.*\\b(xac nhan|lenh ban)\\b",plain)):
            reply=grounded(offline(question),"KNOWLEDGE_LOCAL","EDUCATIONAL_SINGLE_TOPIC")
        elif plan.intent in {"education","capability"}:
            content=compose(index,plan)
            kind=("ENGINE_CAPABILITY_LIMIT" if plan.intent=="capability" else
                  "EDUCATIONAL_MULTI_TOPIC" if len(plan.retrieval.direct)>1 else "EDUCATIONAL_SINGLE_TOPIC")
            reply=grounded(content,"KNOWLEDGE_LOCAL",kind)
            # Gemini can rephrase the separately approved legacy facts for a plain definition.
            # The local KB, source provenance, question and market data never enter its payload.
            old_intent,topics,_=route(question,context)
            if (not academic and plan.intent=="education" and plan.action=="define"
                and not re.search(r"\b(cong thuc|formula)\b",plain) and len(plan.retrieval.direct)==1
                and len(topics)==1 and old_intent=="EDUCATIONAL_SINGLE_TOPIC"
                and topics[0] in {"ATR","RSI","MACD","SMA","SMA20","SMA50","RVOL","OBV","EMA"}
                and self.provider.status()=="READY"):
                answer,topic=self._answer_legacy(question,{k:v for k,v in context.items() if k!="observation_reader"},offline,cache)
                reply["provider_status"]=answer["provider_status"]
                if answer["status"]=="GEMINI_MENTOR":
                    reply.update(status=answer["status"],usage=answer["usage"],
                                 lines=[answer["lines"][0],*reply["lines"]][:8])
            if topic==last_topic:
                topic=None
        else:
            adjusted=question
            if plan.intent=="market":
                if not explicit and plan.targets:
                    adjusted+=" · "+" và ".join(plan.targets)
                if re.search(r"\b(cong bo|cutoff)\b",plan.query) and not dates and not explicit:
                    adjusted+=" · mốc dữ liệu"
            reply,topic=self._answer_legacy(adjusted,{k:v for k,v in context.items() if k!="observation_reader"},offline,cache,last_topic=last_topic,
                history=(),previous_reply=previous_reply, suppress_group_merge=True)
            if plan.intent=="market" and reply["provider_status"]=="EDUCATION_LIMIT":
                local=offline(adjusted)
                reply=grounded(local,"SSI_EXTERNAL_BLOCKED","STOCK_SPECIFIC_ANALYSIS")
            if (plan.intent=="market" and plan.retrieval.relationships and
                    reply["provider_status"]=="SSI_EXTERNAL_BLOCKED" and reply.get("evidence_refs")
                    and not reply.get("integrated") and plan.action in {"synthesize","hypothetical","critique","compare"}):
                relation=plan.retrieval.relationships[0]
                reply["lines"]=[*reply["lines"],relation["meaning"]]
                reply["knowledge_refs"]=[index.records[key]["knowledge_id"] for key in relation["concepts"]]
                reply["relationship_refs"]=[relation["rule_id"]]
        refs=tuple(reply.get("evidence_refs",()))
        if any(ref.startswith("EDU:") for ref in refs):
            reply["legacy_knowledge_refs"]=[ref for ref in refs if ref.startswith("EDU:")]
        market_refs=tuple(ref for ref in refs if not ref.startswith("EDU:"))
        reply["market_refs"]=list(market_refs)
        reply["knowledge_sources"]=index.citations(reply.get("knowledge_refs",[]))
        reply["knowledge_revision"]=index.revision
        state=plan.state
        if plan.intent=="summary" and prior:
            state=replace(prior,action=plan.action)
        reply["conversation"]=replace(state,evidence=market_refs)
        reply["reasoning_plan"]={"action":plan.action,"intent":plan.intent,
            "concepts":list(plan.retrieval.direct),"symbols":list(plan.targets),
            "requested_dates":list(dates),"evaluation_date":state.evaluation_date,
            "observation_date":state.observation_date,"published_cutoff":state.published_cutoff,
            "knowledge":[*reply.get("knowledge_refs",[])],"market_evidence":list(market_refs),
            "freshness":freshness,"operations":list(plan.operations),"limitations":list(plan.limitations),"structure":list(plan.structure)}
        return reply,topic

    def _answer_legacy(self, question, context, offline, cache, *, last_topic=None, history=(),
                       previous_reply=None, suppress_group_merge=False):
        started=perf_counter()
        query=normalize(question)
        original_question=question
        action=request_action(query)
        if not suppress_group_merge and (re.search(r"\b(hai ma|ba ma|bon ma|cac ma vua roi|ma nao bien dong)\b",query)
                or "don gian hon" in query and isinstance(last_topic,str) and last_topic.startswith("LOCAL:comparison:")):
            names=tuple(dict.fromkeys(symbol for focus in (*history,last_topic)
                if isinstance(focus,str) and focus.startswith("LOCAL:")
                for symbol in re.findall(r"\b[A-Z]{3}\b",focus.split(":",2)[-1])
                if symbol in context.get("known_symbols",())))
            if 2<=len(names)<=4:
                question=question.rstrip("?.")+" · "+" và ".join(names)
        intent,topics,named=route(question,context,last_topic)
        topic=topics[0] if len(topics)==1 else topics
        s=self.provider.settings
        def result(base,status,reason,refs=(),usage=None):
            return {**base,"status":status,"provider_status":reason,"intent":intent,"evidence_refs":list(refs),
                    "latency_ms":round((perf_counter()-started)*1000,1),"usage":usage or {}}
        if action=="summarize" and previous_reply and not requested_symbols(original_question,context):
            previous_lines=previous_reply.get("lines",[])
            substantive=[line for line in previous_lines if "Ngày đánh giá" not in line and not line.startswith("Đối chiếu quan sát D1")]
            if substantive:
                # Summaries quote a selected sentence of the previous grounded reply.
                lead=next((line for line in substantive if line.startswith(("Trong nhóm","Trong số"))),substantive[0])
                main=re.search(r"(?<=\. )[^.]+ có biên độ tương đối lớn nhất[^.]*\.",lead)
                sentence=main.group(0) if main else re.split(r"(?<=[.!?])\s+",lead,maxsplit=1)[0]
                limits=previous_reply.get("limitations",[])[:1]
                return result({"lines":[sentence],"limitations":limits},
                              "OFFLINE_MENTOR","LOCAL_SUMMARY",previous_reply.get("evidence_refs",())),last_topic
        if re.search(r"\b(gia muc tieu|mua ngay|ban ngay|nen mua|nen ban|khuyen nghi mua|khuyen nghi ban)\b",query):
            return result({"lines":["Mentor có thể giải thích chỉ báo và rủi ro từ dữ liệu hiện có. "
                                    "Định giá mục tiêu và khuyến nghị mua hoặc bán nằm ngoài phạm vi."],
                           "limitations":[]},"OFFLINE_MENTOR","INVESTMENT_ADVICE_OUT_OF_SCOPE"),None
        if intent=="UNSUPPORTED":
            return result({"lines":["Bạn muốn hỏi về một khái niệm tài chính hay phân tích một mã? "
                                    "Bạn có thể nêu chỉ báo, mã và phiên cần xem."],"limitations":[]},
                          "OFFLINE_MENTOR","EDUCATION_LIMIT"),None
        if intent in {"STOCK_SPECIFIC_ANALYSIS","HYBRID_EDUCATIONAL_ANALYSIS"}:
            query=normalize(question)
            as_of=context.get("as_of")
            dates=tuple(requested_dates(question,as_of)) if as_of else ()
            try:
                calendar_dates=tuple(datetime.fromisoformat(d).date() for d in dates)
            except ValueError:
                return result({"lines":["Ngày được hỏi không hợp lệ. Bạn có thể nhập ngày theo định dạng ngày/tháng/năm."],
                               "limitations":[]},"OFFLINE_MENTOR","INVALID_DATE"),None
            today=datetime.now(ICT).date().isoformat()
            if not dates and re.search(r"\b(hom nay|phien hom nay)\b",query) and context.get("dataset")=="PERSONAL_SSI":
                dates=(today,)
                calendar_dates=(datetime.fromisoformat(today).date(),)
            if any(d>today for d in dates) or re.search(r"\b(ngay mai|phien sau)\b",query):
                return result({"lines":["Ngày được hỏi chưa có dữ liệu giao dịch đã công bố."],"limitations":[]},
                              "OFFLINE_MENTOR","FUTURE_DATE"),None
            ceiling=context.get("published_cutoff")
            floor=context.get("history_start")
            if floor and any(d<floor for d in dates):
                return result({"lines":[f"Ngày được hỏi nằm trước khoảng dữ liệu phân tích bắt đầu từ {floor}."],
                               "limitations":[]},"OFFLINE_MENTOR","OUTSIDE_HISTORY"),None
            if dates and context.get("dataset")=="PERSONAL_SSI":
                from data_acquisition_v4.topic14_automatic import calendar_state
                if any(day.weekday()>=5 or calendar_state(day)=="MARKET_CLOSED" for day in calendar_dates):
                    return result({"lines":["Lịch tham chiếu xác định ngày được hỏi là ngày thị trường đóng cửa."],
                                   "limitations":[]},"OFFLINE_MENTOR","MARKET_CLOSED"),None
            if ceiling and any(d>ceiling for d in dates):
                return result({"lines":[f"Thị trường mới có dữ liệu công bố đến {ceiling}. "
                                        "Ngày được hỏi chưa có dữ liệu trong luồng phân tích."],"limitations":[]},
                              "OFFLINE_MENTOR","NOT_PUBLISHED"),None
            wrong_date=as_of and any(d!=as_of for d in dates)
            if wrong_date or re.search(r"\b(hom qua|hom kia|ngay mai|phien sau)\b",query):
                return result({"lines":["Hãy chọn ngày được hỏi để Mentor dùng đúng dữ liệu của phiên đó."],
                               "limitations":[]}, "OFFLINE_MENTOR","DATE_SELECTION_REQUIRED"),None
            if (is_follow_up(query) or action=="critique" and not named) and isinstance(last_topic,str) and last_topic.startswith("LOCAL:"):
                key,_,target=last_topic.removeprefix("LOCAL:").partition(":")
                suffix={"summarize":" don gian hon","critique":" phan bien","elaborate":" giai thich them"}.get(action," giai thich them")
                if action=="elaborate" and key=="dashboard":
                    suffix+=" co che cap nhat"
                local=offline((target or narrative.CANONICAL.get(key,"nhan dinh"))+suffix)
                focus=last_topic
            else:
                local=offline(question)
                key=narrative.focus(query) or "overall"
                target=next((x for x in ("ho tro","khang cu") if x in query),"") if key=="zones" else ""
                if key=="risk" and "ho tro" in query:
                    target="xac nhan lenh ban khi pha ho tro"
                if len(named)>1:
                    key="comparison"
                    target="So sánh "+" và ".join(named)
                elif named:
                    measures=tuple(t for t in knowledge_topics(query) if t in {"RSI","MACD","SMA","SMA20","SMA50","ATR","RVOL","OBV"})
                    detail=" và ".join(measures) if len(measures)>1 else target or narrative.CANONICAL.get(key,"nhan dinh")
                    target=f"{detail} của {named[0]}"
                focus=f"LOCAL:{key}:{target}"
            refs=list(local.get("evidence_refs",context.get("evidence_ids",())))
            if intent=="HYBRID_EDUCATIONAL_ANALYSIS":
                facts=lesson_facts(topic)
                if not local.get("integrated"):
                    local={**local,"lines":[*local["lines"],*facts.values()]}
                refs=[*facts,*refs]
            return result(local,"OFFLINE_MENTOR","SSI_EXTERNAL_BLOCKED",refs),focus
        facts=lesson_facts(topic)
        query=normalize(question)
        relation=educational_heading(topics,query)
        lines=([relation] if relation else [])+list(facts.values())
        base={"lines":lines,"limitations":[]}
        if len(topics)>5:
            return result(base,"OFFLINE_MENTOR","EDUCATION_LOCAL_SCOPE",facts),None
        status=self.provider.status()
        if status!="READY":
            return result(base,"OFFLINE_MENTOR",status,facts),topic
        fingerprint=sha256(json.dumps([s.provider,s.model,question,context,history,topic,facts,PROMPT_VERSION,
                                        s.external_allowed,s.free_only],sort_keys=True,ensure_ascii=False).encode()).hexdigest()
        if fingerprint in cache:
            return {**cache[fingerprint],"cached":True,"latency_ms":round((perf_counter()-started)*1000,1)},topic
        try:
            answer,reason,usage=self.provider.explain_topic(topic)
            if reason!="READY":
                return result(base,"OFFLINE_MENTOR",reason,facts),topic
            lines=ExplanationValidator().validate(answer,facts)
            if any(not any(ref.startswith(f"EDU:{key}:") for ref in answer["evidence_ids"]) for key in topics):
                return result(base,"OFFLINE_MENTOR","INCOMPLETE_TOPIC_COVERAGE",facts),topic
            query=normalize(question)
            required={f"EDU:{key}:2" for key,pattern in (
                ("RSI",r"\b(duoi 30|dao chieu)\b"),("ATR",r"\bhuong gia\b"))
                if key in topics and re.search(pattern,query)}
            if len(topics)>1:
                required.update(f"EDU:{key}:1" for key in topics)
            if not required.issubset(answer["evidence_ids"]):
                return result(base,"OFFLINE_MENTOR","INCOMPLETE_TOPIC_COVERAGE",facts),topic
        except Exception:
            return result(base,"OFFLINE_MENTOR","VALIDATION_OR_SERVICE_ERROR",facts),topic
        reply=result({**base,"lines":lines},"GEMINI_MENTOR","READY",answer["evidence_ids"],usage)
        if len(cache)>=64:
            cache.pop(next(iter(cache)))
        cache[fingerprint]=reply
        return reply,topic
