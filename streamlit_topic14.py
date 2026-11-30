"""Run F0-Mentor from the isolated Academic launcher or the Personal launcher."""
import os

import streamlit as st


if __name__ == "__main__":
    mode = os.getenv("F0_MENTOR_MODE", "academic")
    if mode == "academic" and not os.getenv("F0_MENTOR_ACADEMIC_DIR"):
        st.error("Khởi chạy Academic bằng python -m data_acquisition_v4.topic14_launcher app.")
    elif mode not in {"academic", "personal"}:
        st.error("Chế độ F0-Mentor không hợp lệ.")
    else:
        from mvp.final_workspace import main

        main()
