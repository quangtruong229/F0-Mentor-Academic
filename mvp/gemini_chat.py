"""Native chat presentation for the existing conversation-scoped Mentor controller."""
from hashlib import sha256
import json
import re
from time import monotonic

import streamlit as st

from mvp.gemini_mentor import GeminiProviderAdapter, MentorController, Settings


SUGGESTIONS = (
    "Xu hướng cổ phiếu này ra sao?",
    "RSI và MACD khác nhau thế nào?",
    "Giải thích vùng hỗ trợ gần nhất.",
    "Vì sao cổ phiếu đang có trạng thái MIXED?",
)


def render_details(reply, context):
    knowledge = reply.get("knowledge_sources", [])
    legacy = reply.get("legacy_knowledge_refs", [])
    market = reply.get("market_refs", reply.get("evidence_refs", []))
    if not (knowledge or legacy or market):
        return
    with st.expander("Chi tiết", expanded=False):
        if market:
            plan = reply.get("reasoning_plan", {})
            if plan.get("evaluation_date"):
                st.caption(f"Ngày đánh giá {plan['evaluation_date']}")
            for symbol, info in plan.get("freshness", {}).items():
                if info.get("observation"):
                    st.caption(f"{symbol} · Quan sát {info['observation']}")
            st.caption("Cơ sở phân tích · Dữ liệu mô phỏng" if context.get("dataset")=="INDEPENDENT_SYNTHETIC"
                       else "Cơ sở phân tích · Quan sát thị trường đã kiểm tra")
        concepts = reply.get("reasoning_plan", {}).get("concepts", [])
        indicators = [name for name in concepts if name in
                      {"RSI","MACD","ATR","RVOL","OBV","NOBV","SMA","EMA","STOCHASTIC","BOLLINGER","SAR"}]
        if market and indicators:
            st.caption("Chỉ báo liên quan · " + ", ".join(indicators))
        for item in knowledge:
            location = f" · trang PDF {item['page']}" if item.get("page") else ""
            section = f" · {item['section']}" if item.get("section") else ""
            st.text(f"{item['title']}{location}{section}")
        refs = list(dict.fromkeys([*market, *legacy, *reply.get("relationship_refs", [])]))
        if refs:
            st.caption("Dẫn chiếu kỹ thuật")
            for ref in refs:
                st.text(ref)


def render(context, offline, *, key="gemini", suggested=SUGGESTIONS):
    try:
        controller = (MentorController(GeminiProviderAdapter(Settings.read({})))
                      if context.get("dataset")!="PERSONAL_SSI" else MentorController())
    except ValueError:
        controller = MentorController(GeminiProviderAdapter(Settings.read({})))
    scope_context = {key: context.get(key) for key in
                     ("symbol", "as_of", "revision", "overlay_revision", "trend_mode", "obv_method",
                      "schema", "eod", "dataset")}
    scope = sha256(json.dumps(scope_context, ensure_ascii=False, sort_keys=True).encode()).hexdigest()
    if st.session_state.get(key+"_scope") != scope:
        st.session_state[key+"_scope"] = scope
        st.session_state[key+"_messages"] = []
        st.session_state.pop(key+"_last_submit", None)
    messages = st.session_state[key+"_messages"]
    cache = st.session_state.setdefault(key+"_cache", {})

    with st.container(key="product_chat"):
        header, actions = st.columns([3, 1], vertical_alignment="center")
        header.html('<div class="p-brand"><span class="p-logo" aria-hidden="true">AI</span>F0 AI Mentor</div>')
        if actions.button("Hội thoại mới", key=key+"_clear", icon=":material/add:"):
            messages.clear()
            cache.clear()
            st.session_state.pop(key+"_last_submit", None)
        label = f"{context['symbol']} · {context['as_of']}"
        if context.get("dataset")=="INDEPENDENT_SYNTHETIC":
            label += " · Dữ liệu mô phỏng"
        st.caption(label)
        question = None
        suggestions = st.empty()
        if not messages:
            with suggestions.container(), st.container(horizontal=True, gap="small"):
                for index, suggestion in enumerate(suggested):
                    if st.button(suggestion, key=f"{key}_suggestion_{index}"):
                        question = suggestion
        thread = st.container(key=key+"_thread")
        asked = st.chat_input("Hỏi về chỉ báo hoặc cổ phiếu đang xem", key=key+"_input", max_chars=350)
        question = asked or question
        if question:
            safe_question = re.sub(r"(?i)(?:AIza[A-Za-z0-9_-]{15,}|sk-\S+|Bearer\s+\S+)", "[đã lược bỏ]", question)
            previous = st.session_state.get(key+"_last_submit")
            # A widget event is consumed once. Debounce rapid duplicate submissions in the same context.
            if previous is None or previous[0] != safe_question or monotonic()-previous[1] >= 2:
                last = messages[-1]["topic"] if messages else None
                with thread, st.spinner("Đang chuẩn bị lời giải thích…"):
                    reply, topic = controller.answer(safe_question, context, offline, cache, last_topic=last,
                        history=tuple(msg["topic"] for msg in messages[-2:] if msg["topic"]),
                        previous_reply=messages[-1]["reply"] if messages else None)
                st.session_state[key+"_last_submit"] = safe_question, monotonic()
                messages.append({"question":safe_question, "reply":reply, "topic":topic})
                del messages[:-20]
                suggestions.empty()
        with thread:
            for msg in messages:
                with st.chat_message("user"):
                    st.text(msg["question"])
                reply = msg["reply"]
                with st.chat_message("assistant", avatar=":material/auto_awesome:"):
                    for value in reply["lines"]:
                        st.write(value)
                    for value in reply["limitations"]:
                        if value != "Phần kiến thức và phân tích theo mã được xử lý cục bộ.":
                            st.caption(value)
                    render_details(reply, context)
