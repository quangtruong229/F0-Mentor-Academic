"""Private Academic Online entrypoint. Configure OIDC and a server-side grant file."""
import os

if __name__=="__main__":
    import streamlit as st
    from mvp.academic_online import current_role

    os.environ.update(F0_MENTOR_MODE="academic-full",F0_MENTOR_ACADEMIC_ONLINE="1",
                      F0_MENTOR_DATA_ROOT="",F0_MENTOR_ENV_FILE="",F0_MENTOR_MENTOR_STATE="",
                      F0_MENTOR_ENABLE_OPERATIONS="0",AI_MENTOR_ENABLED="false",AI_EXTERNAL_DATA_ALLOWED="false")
    if not st.user.is_logged_in:
        st.write("Đăng nhập để vào F0-Mentor Academic.")
        if st.button("Đăng nhập"):
            st.login()
        st.stop()
    if current_role() is None:
        st.warning("Tài khoản này chưa được cấp quyền Academic hoặc phiên đăng nhập đã hết hạn.")
        if st.button("Đăng xuất"):
            st.logout()
        st.stop()
    with st.sidebar:
        if st.button("Đăng xuất"):
            st.logout()
    if not os.getenv("F0_MENTOR_FULL_PACK"):
        import tempfile
        from pathlib import Path
        from threading import Lock

        from mvp.academic_storage import hydrate
        if "academic" not in st.secrets:
            st.error("Snapshot riêng chưa được cấu hình.")
            st.stop()
        config=st.secrets["academic"]
        @st.cache_resource
        def workspace():
            return Path(tempfile.mkdtemp(prefix="f0-academic-online-")),Lock()

        root,gate=workspace()
        try:
            with gate,st.spinner("Đang xác minh snapshot riêng…"):
                pack=hydrate(root/"snapshots",config["storage_owner"],config["storage_repo"],
                             config["storage_asset_id"],config["storage_read_token"],config["storage_sha256"])
                lane=root/"quotes"
                lane.mkdir(exist_ok=True)
                (lane/"ACADEMIC_ONLINE_LANE").touch()
                os.environ.update(F0_MENTOR_FULL_PACK=str(pack),F0_MENTOR_ONLINE_LIVE_DIR=str(lane),
                                  F0_MENTOR_ONLINE_DATA_ENABLED="1" if config.get("enable_data") is True else "0")
                for key in ("SSI_WS_API_KEY","SSI_WS_API_SECRET"):
                    if isinstance(config.get(key),str):
                        os.environ[key]=config[key]
        except Exception:
            st.error("Snapshot riêng chưa khả dụng hoặc không vượt kiểm tra toàn vẹn.")
            st.stop()
    from mvp.final_workspace import main

    main()
