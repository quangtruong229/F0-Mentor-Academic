"""Academic SSI snapshot entrypoint. Credentials and operations are disabled."""
import os

if __name__ == "__main__":
    os.environ.update(F0_MENTOR_MODE="academic-full",F0_MENTOR_ACADEMIC_ONLINE="0",F0_MENTOR_DATA_ROOT="",
                      F0_MENTOR_ENV_FILE="",F0_MENTOR_MENTOR_STATE="",F0_MENTOR_ENABLE_OPERATIONS="0",
                      AI_MENTOR_ENABLED="false",AI_EXTERNAL_DATA_ALLOWED="false",AI_FREE_ONLY="true")
    from mvp.final_workspace import main

    main()
