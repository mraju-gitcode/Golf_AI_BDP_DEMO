-- 07 Streamlit in Snowflake, straight from the Git repo (optional front end).
-- Our current console is React + FastAPI (served by the 06 service). A Streamlit UI would be a new front end
-- (streamlit/streamlit_app.py in the repo, not written yet) that reads GOLFPM.ERP directly and calls the
-- agent service for email handling. Container runtime is the current Snowflake default direction.
USE ROLE GOLFPM_APP_ROLE;
USE SCHEMA GOLFPM.APP;
ALTER GIT REPOSITORY GOLFPM_REPO FETCH;

CREATE OR REPLACE STREAMLIT GOLFPM_CONSOLE
  FROM @GOLFPM.APP.GOLFPM_REPO/branches/live-email-demo/streamlit/
  MAIN_FILE = 'streamlit_app.py'
  QUERY_WAREHOUSE = GOLFPM_WH
  RUNTIME_NAME = 'SYSTEM$ST_CONTAINER_RUNTIME_PY3_11'
  COMPUTE_POOL = GOLFPM_POOL
  EXTERNAL_ACCESS_INTEGRATIONS = (GOLFPM_EAI)
  SECRETS = ('openai_api_key' = GOLFPM.APP.OPENAI_API_KEY)
  TITLE = 'GolfPM Assist';

ALTER STREAMLIT GOLFPM_CONSOLE ADD LIVE VERSION FROM LAST;   -- makes it live; FROM copies files once, re-run after changes
-- In the app: conn = st.connection("snowflake"); session = conn.session(); st.secrets["openai_api_key"]
-- Dependencies for the container runtime go in streamlit/requirements.txt (or pyproject.toml).
