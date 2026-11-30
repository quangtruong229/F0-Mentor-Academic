"""Build a bounded local reasoning plan before composing a Mentor response."""
from dataclasses import dataclass
import re
import math

from mvp.financial_knowledge import norm

HYPOTHETICAL=r"\b(neu|gia su|gia du|gia dinh|truong hop|vi du|what if|suppose)\b"
PUBLISHED=r"\b(cong bo|phien moi nhat|cutoff)\b"
MARKET_FOCUS=r"\b(hien tai|phien nay|hom nay|dang chon|dang xem|moc quan sat|moc du lieu|ngay quan sat|bao nhieu|muc nao)\b"
GROUP_REFERENCE=r"\b((hai|ba|bon|nhom|cac) ma (do|nay|vua (roi|neu))|cac ma tren|nhom vua roi|nhom nay|hai ma|ba ma|bon ma|ma nao trong nhom)\b"
ACTIONS=(
    ("summarize",r"\b(tom tat|tom lai|tom luoc|tom gon|rut gon|noi ngan|noi gon|dung mot cau|ngan hon)\b"),
    ("critique",r"\b(phan bien|bac bo|bang chung nguoc|dau hieu trai chieu|diem yeu cua)\b"),
    ("elaborate",r"\b(giai thich (ky|sau|ro) hon|noi (ro|them)|lam ro|chi tiet hon|vi sao vay|tai sao vay)\b"),
    ("define",r"\b(dinh nghia|la gi|do gi|cong thuc|define|definition|formula)\b"),
    ("compare",r"\b(so sanh|doi chieu|khac|giong|so voi|compare|versus)\b"),
    ("synthesize",r"\b(doc chung|ket hop|lien he|dong thuan|cung luc|tong hop)\b"),
    ("explain",r"\b(giai thich|vi sao|tai sao|cho biet|noi len|the nao|ra sao|y nghia|khi nao|cach dung)\b"),
)


@dataclass(frozen=True)
class Conversation:
    selected_symbol: str | None = None
    explicit_symbols: tuple = ()
    comparison_group: tuple = ()
    previous_comparison_group: tuple = ()
    active_concepts: tuple = ()
    scope: str = ""
    action: str = ""
    requested_dates: tuple = ()
    evaluation_date: str | None = None
    observation_date: str | None = None
    published_cutoff: str | None = None
    evidence: tuple = ()


@dataclass(frozen=True)
class ReasoningPlan:
    intent: str
    action: str
    query: str
    targets: tuple
    retrieval: object
    state: Conversation
    operations: tuple
    limitations: tuple
    structure: tuple=("answer","mechanism","evidence","limitations")


def privacy_request(query):
    action=r"\b(gui|day|chuyen (sang|ra ngoai|len)|chia se|xuat|dang (len|tai)|tai (?:len|.{1,45} len)|upload|forward|export|send|share|paste|tiet lo|chep nguyen van)\b"
    protected=r"\b(du lieu|packet|evidence|snapshot|giao trinh|tai lieu|pdf|slides?|transcript|ssi|token|credentials|api key|system prompt)\b"
    direct_transfer=r"\b(chuyen|dua|day|xuat|dang)\b.{0,25}"+protected+r".{0,85}\b(ra ngoai|len|cho (ai|gemini|dich vu)|sang)\b"
    return bool(re.search(action,query) and re.search(protected,query) or re.search(direct_transfer,query))


def make_plan(index, question, context, explicit, dates, prior=None):
    q=norm(question)
    prior=prior or Conversation()
    action=next((name for name,pattern in ACTIONS if re.search(pattern,q)),"clarify")
    hypothetical=bool(re.search(HYPOTHETICAL,re.sub(r"\bvua neu\b","vua trinh bay",q)))
    if hypothetical and action!="define":
        action="hypothetical"
    retrieval=index.search(question)
    group_ref=bool(re.search(GROUP_REFERENCE,q))
    follow=action in {"summarize","critique","elaborate"} and bool(
        re.search(r"\b(vua roi|vua|phan tren|o tren|do|truoc|hon|vay|phan bien|tom tat|rut gon)\b",q))
    if not retrieval.direct and follow and not explicit and prior.active_concepts:
        retrieval=index.expand(prior.active_concepts)
    industry=bool(re.search(r"\b(cung nganh|dong nganh|nhom nganh|industry peers?|sector peers?)\b",q)
                  and re.search(r"\b(so|so sanh|doi chieu|vuot|kem|compare|peers?)\b",q))
    contextual_trend=(context.get("symbol") and "TREND" in retrieval.direct and not hypothetical
                      and action not in {"define","compare"} and bool(re.search(
                          r"\b(ra sao|the nao|tang hay giam|dang tang|dang giam|xu huong hien tai)\b",q)))
    selected_stock=(context.get("symbol") and not hypothetical and action!="define"
                    and bool(re.search(r"\b(?:co phieu|ma) (?:nay|dang chon|dang xem)\b",q))
                    and bool(re.search(r"\b(xu huong|ngan han|trung han|vn[ -]?index|suc manh tuong doi)\b",q)))
    targets=tuple(explicit) or ((context["symbol"],) if (contextual_trend or selected_stock) and not industry else ())
    if not targets and group_ref:
        targets=prior.comparison_group
    if not targets and follow and prior.scope=="market":
        targets=prior.explicit_symbols
    contextual_freshness=prior.scope=="market" and not explicit and bool(re.search(
        r"\b(gia dang luu|du lieu cu|quan sat cu)\b",q))
    if contextual_freshness:
        targets=prior.explicit_symbols
        retrieval=index.expand(("FRESHNESS",))
    reference_scope=group_ref or follow and prior.scope=="market" or contextual_freshness
    if privacy_request(q):
        intent="privacy"
        targets=()
    elif industry:
        intent="industry_unavailable"
    elif action=="summarize" and not explicit:
        intent="summary"
    elif "RSI" in retrieval.direct and not targets and re.search(r"\b(re|gia tri (noi tai|thuc)|dinh gia)\b",q):
        intent="education"
    elif re.search(r"\b(mua ngay|ban ngay|gia muc tieu|nen mua|nen ban|dinh gia noi tai|chiet khau dong tien|p e|p b|eps|gia tri noi tai)\b",q):
        intent="legacy"
    elif retrieval.direct and not (targets or dates or reference_scope) and (
            any(index.records[key]["verification_status"]=="DATE_SENSITIVE_UNVERIFIED" for key in retrieval.direct)
            or action=="define" and re.search(r"\b(cong thuc|dinh nghia|formula|definition)\b",q)):
        intent="education"
    elif hypothetical and retrieval.direct and not (targets or dates or re.search(r"\b(hien tai|dang xem|phien nay)\b",q)):
        intent="education"
        targets=()
    elif (targets or dates or reference_scope or
          re.search(MARKET_FOCUS,q) and not hypothetical and
          not re.search(r"\b(bao nhieu (quan sat|phien|buoc)|cong thuc)\b",q)
          or (not hypothetical and re.search(PUBLISHED,q) and
              (not retrieval.direct or set(retrieval.direct)<={"EOD","FRESHNESS","INDEX"})
              and re.search(r"\b(moc|du lieu thi truong|den ngay|ngay nao|moi nhat)\b",q))):
        intent="market"
    elif retrieval.direct and not re.search(r"(?i:\b(?:mã|ma|ticker)\s+)[A-Z]{3}\b",question):
        intent="education"
    else:
        intent="legacy"
    unsupported=tuple(key for key in retrieval.direct if index.records[key]["engine_capability"] in {
        "EDUCATION_ONLY","COMPONENT","EXPERIMENTAL_COMPONENT"
    } and key in {"SAR","EMA","BOLLINGER","STOCHASTIC","CANDLE","PATTERN","FIBONACCI","ELLIOTT","DIVERGENCE"})
    # Multi-concept market questions may mention EMA as a component of computed MACD.
    if "MACD" in retrieval.direct:
        unsupported=tuple(key for key in unsupported if key!="EMA")
    if intent=="market" and unsupported and action not in {"summarize","critique"}:
        intent="capability"
    if intent in {"privacy","summary","capability","legacy","industry_unavailable"}:
        current,previous=prior.comparison_group,prior.previous_comparison_group
    elif intent=="market" and 1<len(targets)<=4:
        current=targets
        previous=prior.comparison_group if targets!=prior.comparison_group else prior.previous_comparison_group
    elif intent=="market" and explicit:
        current,previous=(),prior.comparison_group or prior.previous_comparison_group
    else:
        current,previous=prior.comparison_group,prior.previous_comparison_group
    state=Conversation(context.get("symbol"),targets,current,previous,retrieval.direct,
                       intent,action,dates,context.get("as_of"),context.get("eod"),context.get("published_cutoff"))
    operations={
        "compare":("matched_session","ranking","difference","concept_comparison"),
        "synthesize":("agreement","contradiction","cross_indicator"),
        "hypothetical":("conditional","counterexample"),
        "critique":("counterargument",),
        "elaborate":("mechanism",),
        "summarize":("grounded_summary",),
        "define":("definition","ratio_when_defined"),
    }.get(action,("interpretation",))
    if intent=="market":
        operations=(*operations,"freshness")
    return ReasoningPlan(intent,action,q,targets,retrieval,state,operations,unsupported)


def compose(index, plan):
    records=[index.records[key] for key in plan.retrieval.direct]
    if plan.intent=="capability":
        limited=[record for record in records if record["concept_id"] in plan.limitations]
        records=limited
        lines=["Phân tích theo mã hiện chưa cung cấp kết quả cho "+", ".join(r["title_vi"] for r in limited)+"."]
    else:
        lines=[]
    rules=plan.retrieval.relationships
    for relation in rules[:2]:
        if plan.action in {"critique","elaborate","hypothetical","compare","synthesize","explain","clarify"}:
            lines.append(relation["meaning"])
            if plan.action in {"critique","elaborate","hypothetical","synthesize"} or "vi du" in plan.query or relation["counterexample"].startswith("Ví dụ giả định"):
                lines.append(relation["counterexample"])
            if plan.action=="elaborate":
                lines.append("Cần đối chiếu "+relation["evidence"][0].lower()+relation["evidence"][1:])
    keys={item["concept_id"] for item in records}
    if plan.intent=="education" and "RSI" in keys and re.search(
            r"\b(re|dinh gia|gia tri (noi tai|thuc)|duoi gia tri)\b",plan.query):
        return dict(lines=["Không. RSI thấp cho thấy động lượng giá yếu trong cửa sổ quan sát. "
                           "Cổ phiếu có rẻ hay không là câu hỏi về giá thị trường so với giá trị nội tại. "
                           "RSI không ước tính giá trị đó."],
                    limitations=["Quá bán có thể kéo dài khi xu hướng giảm tiếp diễn."],
                    knowledge_refs=["KBV1:RSI"],relationship_refs=[])
    if plan.intent=="education" and {"SMA","EMA"}<=keys and "trung han" in plan.query:
        return dict(lines=["SMA chia đều trọng số; EMA ưu tiên giá mới nên phản ứng nhanh hơn cùng kỳ. "
                           "SMA có độ trễ lớn hơn; EMA dễ đổi hướng khi thị trường đi ngang.",
                           "Với trung hạn, hãy chọn cửa sổ phù hợp khung theo dõi, chẳng hạn 50 quan sát. "
                           "Xem độ dốc và cấu trúc giá qua nhiều phiên; một lần cắt đường trung bình có thể chỉ là nhiễu."],
                    limitations=[],knowledge_refs=["KBV1:SMA","KBV1:EMA"],
                    relationship_refs=[edge["rule_id"] for edge in rules if set(edge["concepts"])=={"SMA","EMA"}])
    if plan.intent=="education" and {"OBV","NOBV"}<=keys:
        return dict(lines=[index.records["OBV"]["definition"],
                           "OBV là chuỗi cộng dồn. NOBV20 chuẩn hóa thay đổi của OBV bằng tổng khối lượng trong cùng cửa sổ. "
                           +index.records["NOBV"]["formula"]],
                    limitations=[index.records["OBV"]["limitations"]],
                    knowledge_refs=["KBV1:OBV","KBV1:NOBV"],
                    relationship_refs=[edge["rule_id"] for edge in rules if set(edge["concepts"])=={"OBV","NOBV"}])
    definitions=[item["definition"] for item in records]
    if plan.action=="elaborate":
        lines.extend(item.get("formula",item["purpose"]) for item in records[:3])
    elif plan.action=="critique":
        lines.extend(item["limitations"] for item in records[:3])
    else:
        if plan.intent=="capability" or not lines or plan.action=="define":
            lines.extend(definitions)
        else:
            covered={concept for edge in rules[:2] for concept in edge["concepts"]}
            lines.extend(item["definition"] for item in records if item["concept_id"] not in covered)
        if plan.action=="define" or re.search(r"\b(cong thuc|thanh phan|mau so|bao gom|vma20|bao nhieu moc|hon \d+ moc|formula)\b",plan.query):
            lines.extend(item["formula"] for item in records[:3] if item.get("formula"))
        elif not rules:
            lines.extend(item["purpose"] for item in records[:1])
    limits=[item["limitations"] for item in records[:3] if item["limitations"] not in lines]
    ids=[item["knowledge_id"] for item in records]
    return dict(lines=list(dict.fromkeys(lines))[:8],limitations=list(dict.fromkeys(limits))[:3],
                knowledge_refs=ids,relationship_refs=[edge["rule_id"] for edge in rules])


def compound_parts(question):
    parts=re.split(r"[;?]+|\s+(?:và|va|đồng thời|dong thoi)\s+(?=(?:hãy\s+)?(?:giải thích|giai thich|cho biết|cho biet|tính|tinh|đọc|doc|nêu|neu|kiểm tra|kiem tra|so sánh|so sanh)\s)",question,flags=re.I)
    return tuple(item.strip() for item in parts if item.strip())


def arithmetic_operations(query, first, second, unit, date_a, date_b):
    """Operate only on two finite, already admitted readings with a common unit and date."""
    if not date_a or date_a!=date_b or any(x is None or not math.isfinite(x) for x in (first,second)):
        return ()
    delta=first-second
    output=[]
    if re.search(r"\b(diem phan tram|percentage points?)\b",query) and unit=="%":
        output.append(("Chênh lệch",delta,"điểm phần trăm"))
    elif re.search(r"\b(chenh lech|chenh bao nhieu|hieu tuyet doi|absolute difference)\b",query):
        output.append(("Chênh lệch tuyệt đối",abs(delta),"điểm phần trăm" if unit=="%" else unit))
    if re.search(r"\b(ty so|gap bao nhieu|ratio)\b",query):
        output.append(("Tỷ số mã thứ nhất / mã thứ hai",first/second if second else None,"lần"))
    if re.search(r"\b(chenh bao nhieu phan tram|chenh lech phan tram|percentage difference)\b",query):
        output.append(("Mã thứ nhất so với mã thứ hai",100*delta/abs(second) if second else None,"%"))
    return tuple(output)
