-- 04 Connect the GitHub repository (mraju-gitcode/Golf_AI_BDP_DEMO) to Snowflake.
-- The repo is private: use a GitHub fine-grained personal access token with read-only "Contents" on this repo,
-- or the Snowflake GitHub App (option 2). Snowflake keeps a read-only clone; refresh it with FETCH.
USE ROLE ACCOUNTADMIN;
USE SCHEMA GOLFPM.APP;

-- Option 1: personal access token
CREATE OR REPLACE SECRET GOLFPM.APP.GITHUB_PAT
  TYPE = password
  USERNAME = '<github-username>'
  PASSWORD = '<fine-grained-personal-access-token>';

CREATE OR REPLACE API INTEGRATION GOLFPM_GITHUB_INTEGRATION
  API_PROVIDER = git_https_api
  API_ALLOWED_PREFIXES = ('https://github.com/mraju-gitcode')
  ALLOWED_AUTHENTICATION_SECRETS = (GOLFPM.APP.GITHUB_PAT)
  ENABLED = TRUE;

-- Option 2 (github.com only): Snowflake GitHub App, no token to rotate
-- CREATE OR REPLACE API INTEGRATION GOLFPM_GITHUB_INTEGRATION
--   API_PROVIDER = git_https_api
--   API_ALLOWED_PREFIXES = ('https://github.com')
--   API_USER_AUTHENTICATION = (TYPE = SNOWFLAKE_GITHUB_APP)
--   ENABLED = TRUE;

GRANT USAGE ON INTEGRATION GOLFPM_GITHUB_INTEGRATION TO ROLE GOLFPM_APP_ROLE;
GRANT USAGE ON SECRET GOLFPM.APP.GITHUB_PAT TO ROLE GOLFPM_APP_ROLE;
GRANT CREATE GIT REPOSITORY ON SCHEMA GOLFPM.APP TO ROLE GOLFPM_APP_ROLE;

USE ROLE GOLFPM_APP_ROLE;
CREATE OR REPLACE GIT REPOSITORY GOLFPM.APP.GOLFPM_REPO
  API_INTEGRATION = GOLFPM_GITHUB_INTEGRATION
  GIT_CREDENTIALS = GOLFPM.APP.GITHUB_PAT
  ORIGIN = 'https://github.com/mraju-gitcode/Golf_AI_BDP_DEMO.git';

ALTER GIT REPOSITORY GOLFPM.APP.GOLFPM_REPO FETCH;          -- run again after every push
SHOW GIT BRANCHES IN GOLFPM.APP.GOLFPM_REPO;
LS @GOLFPM.APP.GOLFPM_REPO/branches/live-email-demo/data/erp/;
