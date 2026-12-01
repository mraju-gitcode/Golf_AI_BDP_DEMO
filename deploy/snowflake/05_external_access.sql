-- 05 Outbound network access and secrets. Snowflake blocks all egress unless a network rule allows it.
-- Only create the rules for what you use.
USE ROLE ACCOUNTADMIN;
USE SCHEMA GOLFPM.APP;

-- Model endpoint: pick ONE. (Option C, Snowflake Cortex, needs no egress at all: see the guide.)
CREATE OR REPLACE NETWORK RULE MODEL_API_RULE MODE = EGRESS TYPE = HOST_PORT
  VALUE_LIST = ('api.openai.com');                                   -- A: OpenAI
  -- VALUE_LIST = ('<resource-name>.openai.azure.com');              -- B: Azure OpenAI

-- Demo mailbox (Gmail IMAP/SMTP). Production uses Microsoft Graph instead: ('graph.microsoft.com', 'login.microsoftonline.com')
CREATE OR REPLACE NETWORK RULE MAILBOX_RULE MODE = EGRESS TYPE = HOST_PORT
  VALUE_LIST = ('imap.gmail.com:993', 'smtp.gmail.com:465');

-- Package installs for a Streamlit container runtime (PyPI)
CREATE OR REPLACE NETWORK RULE PYPI_RULE MODE = EGRESS TYPE = HOST_PORT
  VALUE_LIST = ('pypi.org', 'files.pythonhosted.org');

CREATE OR REPLACE SECRET OPENAI_API_KEY TYPE = GENERIC_STRING SECRET_STRING = '<sk-...>';
CREATE OR REPLACE SECRET MAILBOX_LOGIN TYPE = password USERNAME = '<demo mailbox address>' PASSWORD = '<16-character App Password>';

CREATE OR REPLACE EXTERNAL ACCESS INTEGRATION GOLFPM_EAI
  ALLOWED_NETWORK_RULES = (MODEL_API_RULE, MAILBOX_RULE, PYPI_RULE)
  ALLOWED_AUTHENTICATION_SECRETS = (OPENAI_API_KEY, MAILBOX_LOGIN)
  ENABLED = TRUE;

GRANT USAGE ON INTEGRATION GOLFPM_EAI TO ROLE GOLFPM_APP_ROLE;
GRANT READ ON SECRET OPENAI_API_KEY TO ROLE GOLFPM_APP_ROLE;
GRANT READ ON SECRET MAILBOX_LOGIN TO ROLE GOLFPM_APP_ROLE;
