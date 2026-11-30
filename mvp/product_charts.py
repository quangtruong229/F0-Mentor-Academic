"""Plotly views for the STT 14 product. All indicators come from the existing engine."""
from datetime import date

import pandas as pd
import plotly.graph_objects as go
from plotly.subplots import make_subplots
import streamlit as st

from data_acquisition_v4.topic14_automatic import CALENDAR_YEAR, HOLIDAYS, SUPPLEMENTAL_CLOSURES
from mvp import final_analysis, refined_store as store
from mvp.product_theme import palette


RANGES = {"1 tháng": 1, "3 tháng": 3, "6 tháng": 6, "1 năm": 12, "Toàn bộ": None}
OVERLAYS = ("SMA20", "SMA50", "SMA200", "Hỗ trợ / kháng cự")
PANELS = ("Khối lượng", "RSI14", "MACD", "OBV", "ATR%")
CONFIG = {"displaylogo": False, "scrollZoom": True, "responsive": True,
          "modeBarButtonsToRemove": ["select2d", "lasso2d", "autoScale2d"]}


@st.cache_data(show_spinner=False, max_entries=32)
def history(snapshot, symbol, asof, overlay_signature):
    return store.chart_features(snapshot, symbol, asof, limit=None)


def window(frame, asof, months):
    right = pd.Timestamp(asof)
    dates = pd.to_datetime(frame.date)
    mask = dates <= right
    if months is not None:
        mask &= dates >= right - pd.DateOffset(months=months)
    return frame.loc[mask]


def style(figure, colors, height):
    figure.update_layout(
        template="plotly_white", height=height, paper_bgcolor=colors["surface"], plot_bgcolor=colors["surface"],
        font=dict(color=colors["text"], family="Segoe UI, sans-serif", size=12),
        margin=dict(t=14, r=56, b=33, l=12), legend=dict(orientation="h", y=1.025, x=0),
        hoverlabel=dict(bgcolor=colors["elevated"], bordercolor=colors["border"], font_color=colors["text"]),
        hovermode="x unified", dragmode="pan",
    )
    figure.update_xaxes(gridcolor=colors["border"], linecolor=colors["border"], automargin=True)
    figure.update_yaxes(side="right", gridcolor=colors["border"], zerolinecolor=colors["border"], automargin=True)
    return figure


def ohlc_figure(frame, packet, overlays, panels, colors, *, expanded=False, scope=""):
    x = frame.date
    labels = ("Giá cổ phiếu", *("RSI (14)" if panel=="RSI14" else panel for panel in panels))
    height = (655 if expanded else 440) + len(panels)*112
    spacing = 28 / (height-145)
    fig = make_subplots(rows=len(labels), cols=1, shared_xaxes=True,
                        row_heights=[4, *([1.35] * len(panels))], vertical_spacing=spacing)
    for index, title in enumerate(labels,1):
        domain = fig.layout["yaxis" if index==1 else f"yaxis{index}"].domain
        fig.add_annotation(xref="paper", yref="paper", x=0, y=domain[1], yshift=6,
                           xanchor="left", yanchor="bottom", showarrow=False,
                           text=title, font=dict(size=12, color=colors["text"]))
    fig.add_candlestick(x=x, open=frame.open, high=frame.high, low=frame.low, close=frame.close, name="Nến D1",
                        increasing_line_color=colors["up"], decreasing_line_color=colors["down"], row=1, col=1)
    traces = (("sma_20", "SMA20", "accent"), ("sma_50", "SMA50", "mixed"), ("sma_200", "SMA200", "violet"))

    def line(key, name, color, row):
        fig.add_scatter(x=x, y=frame[key], name=name, mode="lines", connectgaps=False,
                        line=dict(color=colors[color], width=1.5), row=row, col=1)

    fig.update_yaxes(title_text="Giá · đơn vị nguồn", row=1, col=1)
    for key, name, color in traces:
        if name in overlays:
            line(key, name, color, 1)
    if "Hỗ trợ / kháng cự" in overlays:
        for zone in packet["zones"].get("zones", ()):
            tone = "up" if zone["upper"] < frame.close.iloc[-1] else "down" if zone["lower"] > frame.close.iloc[-1] else "mixed"
            fig.add_hrect(y0=zone["lower"], y1=zone["upper"], fillcolor=colors[tone], opacity=.15,
                          line_width=0, layer="below", row=1, col=1)
    for row, panel in enumerate(panels, 2):
        if panel == "Khối lượng":
            fig.add_bar(x=x, y=frame.volume, name="Khối lượng", marker_color=[
                colors["up"] if close >= opening else colors["down"] for close, opening in zip(frame.close, frame.open)
            ], row=row, col=1)
            line("vma_20", "VMA20", "mixed", row)
        elif panel == "RSI14":
            line("rsi_14", "RSI14", "violet", row)
            fig.update_yaxes(range=[0, 100], tickmode="array", tickvals=[0,30,70,100], row=row, col=1)
            for value in (30, 70):
                fig.add_hline(y=value, line_dash="dot", line_color=colors["muted"], row=row, col=1)
        elif panel == "MACD":
            line("macd", "MACD", "accent", row)
            line("macd_signal", "Đường tín hiệu", "mixed", row)
            fig.add_bar(x=x, y=frame.macd_histogram, name="Chênh lệch MACD", marker_color=[
                colors["up"] if value >= 0 else colors["down"] for value in frame.macd_histogram
            ], row=row, col=1)
            fig.add_hline(y=0, line_color=colors["muted"], row=row, col=1)
        elif panel == "OBV":
            line("obv", "OBV cơ sở", "accent", row)
        else:
            line("atr_percent", "ATR%", "violet", row)
    # Only named market closures and weekends are collapsed. Missing weekday observations stay visible.
    market_holidays = [date(CALENDAR_YEAR, m, d).isoformat() for m, d in sorted(HOLIDAYS)]
    market_holidays.extend(day.isoformat() for day in SUPPLEMENTAL_CLOSURES)
    fig.update_xaxes(type="date", rangeslider_visible=False,
                     rangebreaks=[dict(bounds=["sat", "mon"]), dict(values=market_holidays)],
                     showspikes=True, spikemode="across", spikesnap="cursor", spikecolor=colors["muted"],
                     hoverformat="%d/%m/%Y", tickformat="%d/%m/%y")
    fig.update_yaxes(showspikes=True, spikemode="across", spikecolor=colors["muted"], row=1, col=1)
    close = frame.close.iloc[-1]
    fig.add_hline(y=close, opacity=.55, line_color=colors["accent"], line_dash="dot", row=1, col=1)
    fig.add_annotation(xref="x domain", x=1, xanchor="left", yref="y", y=close, text=f"{close:,.2f}",
                       bgcolor=colors["elevated"], font_color=colors["accent"], showarrow=False)
    fig.update_layout(uirevision=scope, hoversubplots="axis")
    style(fig, colors, height)
    fig.update_layout(margin=dict(t=40,r=56,b=105,l=12),
                      legend=dict(orientation="h",x=0,y=-.10,xanchor="left",yanchor="top"))
    return fig


def toggle_expanded():
    st.session_state["product_chart_is_expanded"] = not st.session_state.get("product_chart_is_expanded", False)


def render(frame, packet, obv_source=None):
    with st.container(key="product_chart"):
        title, expand = st.columns([3, 1], vertical_alignment="center")
        title.subheader("Biểu đồ giá và chỉ báo")
        expanded = st.session_state.get("product_chart_is_expanded", False)
        expand.button("Thu gọn" if expanded else "Mở rộng", key="product_chart_expanded",
                      icon=":material/close_fullscreen:" if expanded else ":material/open_in_full:",
                      on_click=toggle_expanded)
        toolbar, options = st.columns([3, 1], vertical_alignment="bottom")
        period = toolbar.segmented_control("Phạm vi biểu đồ", RANGES, default="6 tháng", required=True,
                                           key="product_chart_range", label_visibility="collapsed")
        with options.popover("Chỉ báo", icon=":material/tune:"):
            overlays = st.multiselect("Lớp trên biểu đồ", OVERLAYS, default=OVERLAYS, placeholder="Chọn lớp chỉ báo", key="product_chart_overlays")
            panels = st.multiselect("Khung chỉ báo", PANELS, default=PANELS[:2], placeholder="Chọn khung chỉ báo", key="product_chart_panels")
            if not store.academic_mode():
                st.caption("Nến và đường giá dùng thang dữ liệu EOD của SSI.")
        view = window(frame, packet["as_of"], RANGES[period])
        if view.empty:
            st.info("Chưa có quan sát hợp lệ trong phạm vi hiển thị.")
        else:
            scope = "|".join(str(packet.get(k)) for k in ("dataset_version", "symbol", "as_of", "overlay_revision"))
            figure = ohlc_figure(view, packet, overlays, [n for n in PANELS if n in panels], palette(),
                                 expanded=expanded, scope=f"{scope}|{period}")
            st.plotly_chart(figure, key="product_ohlc", theme=None, config=CONFIG)
        if "OBV" in panels and obv_source:
            st.caption(obv_source)
        st.caption("Nến ngày · Dữ liệu mô phỏng" if store.academic_mode() else "Nến ngày · Giá EOD")


def relative(packet):
    rel = packet["relative"].get("VNINDEX", {}).get("20")
    with st.container(border=True):
        st.subheader("Hiệu suất so với VN-Index")
        if not rel:
            st.caption("Chưa đủ ngày quan sát chung để so sánh.")
            return
        symbol = packet["symbol"]
        st.caption(f"{rel['start']} – {rel['end']} · {rel['count']} ngày quan sát chung · Chuẩn hóa về 100 "
                   f"· Chênh lệch {rel['relative_pct']:+.2f} điểm %")
        days, stock, index = zip(*rel["normalized"])
        colors = palette()
        fig = go.Figure()
        for name, series, tone in ((symbol, stock, "accent"), ("VN-Index", index, "muted")):
            fig.add_scatter(x=days, y=series, name=name, line=dict(color=colors[tone], width=2))
        fig.add_hline(y=100, line_color=colors["muted"], line_dash="dot")
        fig.update_xaxes(hoverformat="%d/%m/%Y", tickformat="%d/%m/%y")
        fig.update_yaxes(rangemode="normal", title="Gốc 100")
        st.plotly_chart(style(fig, colors, 305), theme=None, key="product_relative", config=CONFIG)
        st.caption("Biến động giá trên các ngày quan sát chung · Cơ sở điều chỉnh chưa xác minh.")


def comparison(snapshot, symbols, day, overlay):
    colors=palette()
    closes={}
    for symbol in symbols:
        frame=window(history(snapshot,symbol,day,overlay),day,6)
        closes[symbol]=dict(zip(frame.date,frame.close))
    common=sorted(set.intersection(*(set(values) for values in closes.values())))
    if len(common)<2 or common[-1]!=day:
        st.caption("Chưa đủ lịch sử trùng ngày để vẽ biểu đồ so sánh.")
        return
    benchmark={date:closes[symbols[0]][date] for date in common}
    fig=go.Figure()
    for symbol,tone in zip(symbols,("accent","violet","up","mixed")):
        result=final_analysis.matched_returns(closes[symbol],benchmark,len(common))
        if not result:
            st.caption("Chưa đủ dữ liệu đồng nhất để vẽ biểu đồ so sánh.")
            return
        x,y,_=zip(*result["normalized"])
        fig.add_scatter(x=x,y=y,name=symbol,line=dict(color=colors[tone],width=2))
    with st.container(key="product_compare_chart"):
        st.subheader("Hiệu suất các mã trên cùng ngày quan sát")
        st.caption(f"{len(common)} ngày chung · Chuẩn hóa về 100 tại ngày đầu · Cơ sở điều chỉnh chưa xác minh.")
        fig.update_xaxes(hoverformat="%d/%m/%Y",tickformat="%d/%m/%y")
        fig.update_yaxes(title="Gốc 100")
        st.plotly_chart(style(fig,colors,305),key="product_compare_plot",theme=None,config=CONFIG)
