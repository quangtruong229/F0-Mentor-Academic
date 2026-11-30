"""Community Cloud entrypoint fixed to the independent Academic fixture."""
import os
from tempfile import TemporaryDirectory

import streamlit as st


@st.cache_resource
def fixture_folder():
    from mvp.academic_fixture import build

    folder = TemporaryDirectory(prefix="f0_academic_cloud_")
    build(folder.name)
    return folder


if __name__ == "__main__":
    os.environ.update(
        F0_MENTOR_MODE="academic",
        F0_MENTOR_ENABLE_OPERATIONS="0",
        F0_MENTOR_DATA_ROOT="",
        F0_MENTOR_ENV_FILE="",
        F0_MENTOR_MENTOR_STATE="",
        AI_MENTOR_ENABLED="false",
        AI_EXTERNAL_DATA_ALLOWED="false",
        AI_FREE_ONLY="true",
    )
    os.environ["F0_MENTOR_ACADEMIC_DIR"] = fixture_folder().name
    from mvp.final_workspace import main

    main()
