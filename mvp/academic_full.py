"""Presentation for the sealed Academic Full dataset and its isolated replay."""
from datetime import datetime, time, timedelta
from pathlib import Path
import os


def full_mode():
    return os.environ.get("F0_MENTOR_MODE")=="academic-full"


def files():
    value=os.environ.get("F0_MENTOR_FULL_PACK")
    if not value:
        raise FileNotFoundError("Academic Full pack location missing")
    root=Path(value).resolve()
    return root/"academic_full.sqlite3",root/"manifest.json"


def market_phase(now):
    from data_acquisition_v4.topic14_automatic import calendar_state
    from ssi_websocket_v3 import VN

    local=now.astimezone(VN)
    calendar=calendar_state(local.date())
    if calendar!="HOSE_EXPECTED_SESSION":
        return {"WEEKEND":"cuối tuần","MARKET_CLOSED":"ngày nghỉ theo lịch"}.get(calendar,"lịch phiên chưa xác minh")
    clock=local.time()
    if clock<time(9):
        return "trước phiên"
    if time(11,30)<clock<time(13):
        return "nghỉ giữa phiên"
    if clock>time(14,45):
        return "sau phiên"
    return "trong phiên"


def offline_quote_note(now, has_tick):
    phase=market_phase(now)
    if phase=="trong phiên":
        return ("Đang trong phiên. Đây là giá giao dịch đã lưu của bản ngoại tuyến." if has_tick else
                "Đang trong phiên. Academic Offline chưa có bản tin đã lưu cho mã này.")
    if has_tick:
        return f"Ngoài giờ giao dịch. Hệ thống đang hiển thị giá giao dịch được lưu gần nhất. ({phase.capitalize()})"
    return f"Ngoài giờ giao dịch ({phase}). Chưa có tick đã lưu cho mã này. Giá đóng cửa EOD ở ô riêng."


# Clearly fictional tape, separate from SSI symbols and the tick store.
REPLAY_ROWS=((0,10000,100),(2,10100,200),(4,10050,100),(7,10200,400),(9,10150,100))
REPLAY_START=datetime.fromisoformat("2025-01-06T09:00:00+07:00")


def render_replay(selected=None, path=None):
    from contextlib import closing
    from mvp.final_store import optional_db
    import sqlite3
    import streamlit as st
    from mvp.presentation_format import number_vi as number

    groups={}
    if path is not None:
        try:
            with closing(optional_db(path)) as db:
                data=db.execute("""SELECT symbol,event,price,json_extract(payload,'$.fields.q')
                              FROM ticks WHERE topic='trade.' || lower(symbol) ORDER BY event,received,digest""").fetchall()
            for symbol,stamp,price,quantity in data:
                groups.setdefault(symbol,{}).setdefault(stamp[:10],[]).append((stamp,price,quantity))
        except sqlite3.Error:
            st.caption("Kho phát lại chưa khả dụng.")
    with st.expander("Phát lại tick"):
        symbols=([selected] if selected in groups else []) + [x for x in sorted(groups) if x!=selected]
        symbols.append("QX-REPLAY")
        if selected and selected not in groups:
            st.caption(f"Chưa có dữ liệu phát lại cho {selected}. Có thể chọn một mã khác.")
        symbol=st.selectbox("Mã phát lại",symbols,key=f"academic_replay_symbol_{selected}")
        if symbol=="QX-REPLAY":
            session=REPLAY_START.date().isoformat()
            rows=[((REPLAY_START+timedelta(seconds=sec)).isoformat(),price,qty) for sec,price,qty in REPLAY_ROWS]
            st.caption("REPLAY · Dữ liệu mô phỏng QX-REPLAY.")
        else:
            sessions=sorted(groups[symbol],reverse=True)
            session=st.selectbox("Phiên phát lại",sessions,format_func=lambda d:datetime.fromisoformat(d).strftime("%d/%m/%Y"),
                                 key=f"academic_replay_session_{symbol}")
            rows=groups[symbol][session]
            st.caption("REPLAY · Dữ liệu giao dịch thật đã ghi lại từ SSI FastConnect V3 DATA. "
                       "Mỗi lượt chọn một phiên. Tốc độ phát được rút gọn, thời điểm bản tin giữ nguyên.")
        state=st.session_state
        if state.get("academic_replay_scope")!=(symbol,session):
            state.academic_replay_scope=(symbol,session)
            state.academic_replay_index=0
            state.academic_replay_playing=False
        first,pause,next_tick,reset=st.columns(4)
        if first.button("Bắt đầu",key="academic_replay_start"):
            if state.academic_replay_index>=len(rows)-1:
                state.academic_replay_index=0
            state.academic_replay_playing=True
        if pause.button("Tạm dừng",key="academic_replay_pause"):
            state.academic_replay_playing=False
        if next_tick.button("Tick tiếp theo",key="academic_replay_next"):
            state.academic_replay_playing=False
            state.academic_replay_index=min(len(rows)-1,state.academic_replay_index+1)
        if reset.button("Quay lại đầu",key="academic_replay_reset"):
            state.academic_replay_playing=False
            state.academic_replay_index=0

        @st.fragment(run_every=1 if state.academic_replay_playing else None)
        def frame():
            if state.academic_replay_playing:
                state.academic_replay_index=min(len(rows)-1,state.academic_replay_index+1)
            i=state.academic_replay_index
            stamp,price,volume=rows[i]
            event=datetime.fromisoformat(stamp)
            clock=event.strftime("%d/%m/%Y %H:%M:%S")
            if event.microsecond:
                clock+=f".{event.microsecond//1000:03d}"
            st.write(f"REPLAY · {i+1}/{len(rows)} · {symbol} · {clock} ICT")
            st.write(f"Giá {number(price,0)} · Khối lượng {number(volume,0)}")
            if state.academic_replay_playing and i==len(rows)-1:
                state.academic_replay_playing=False
                st.rerun()
        frame()
