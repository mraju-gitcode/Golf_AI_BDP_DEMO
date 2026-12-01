-- 06 Run the existing app (agent + API + web console) in Snowpark Container Services.
-- This is the "no rewrite" route: the same Docker image as AWS and Azure.
USE ROLE ACCOUNTADMIN;
CREATE COMPUTE POOL IF NOT EXISTS GOLFPM_POOL
  MIN_NODES = 1 MAX_NODES = 1 INSTANCE_FAMILY = CPU_X64_XS
  AUTO_SUSPEND_SECS = 3600;
GRANT USAGE, MONITOR ON COMPUTE POOL GOLFPM_POOL TO ROLE GOLFPM_APP_ROLE;
GRANT BIND SERVICE ENDPOINT ON ACCOUNT TO ROLE GOLFPM_APP_ROLE;   -- needed for a public endpoint

USE ROLE GOLFPM_APP_ROLE;
USE SCHEMA GOLFPM.APP;
CREATE IMAGE REPOSITORY IF NOT EXISTS GOLFPM_IMAGES;
SHOW IMAGE REPOSITORIES;   -- copy repository_url, then from the repo folder on a machine with Docker:
--   docker build --platform linux/amd64 -t <repository_url>/golfpm-assist:latest .
--   snow spcs image-registry login        (or: docker login <orgname>-<acctname>.registry.snowflakecomputing.com)
--   docker push <repository_url>/golfpm-assist:latest

CREATE SERVICE GOLFPM_ASSIST
  IN COMPUTE POOL GOLFPM_POOL
  FROM SPECIFICATION $$
spec:
  containers:
  - name: app
    image: /golfpm/app/golfpm_images/golfpm-assist:latest
    env:
      PORT: 8000
      GOLFPM_ORDER_SOURCE: snowflake
      SNOWFLAKE_WAREHOUSE: GOLFPM_WH
      SNOWFLAKE_DATABASE: GOLFPM
      SNOWFLAKE_SCHEMA: ERP
      GOLFPM_POLL_SECONDS: 10
    secrets:
    - snowflakeSecret:
        objectName: golfpm.app.openai_api_key
      secretKeyRef: secret_string
      envVarName: OPENAI_API_KEY
    - snowflakeSecret:
        objectName: golfpm.app.mailbox_login
      secretKeyRef: username
      envVarName: GOLFPM_MAILBOX_ADDRESS
    - snowflakeSecret:
        objectName: golfpm.app.mailbox_login
      secretKeyRef: password
      envVarName: GOLFPM_MAILBOX_PASSWORD
    readinessProbe:
      port: 8000
      path: /api/health
  endpoints:
  - name: web
    port: 8000
    public: true
$$
  EXTERNAL_ACCESS_INTEGRATIONS = (GOLFPM_EAI)
  MIN_INSTANCES = 1
  MAX_INSTANCES = 1;

-- Status and URL
DESC SERVICE GOLFPM_ASSIST;
SHOW SERVICE CONTAINERS IN SERVICE GOLFPM_ASSIST;
SHOW ENDPOINTS IN SERVICE GOLFPM_ASSIST;     -- ingress_url = the app, behind Snowflake sign-in
-- Logs: SELECT SYSTEM$GET_SERVICE_LOGS('GOLFPM_ASSIST', 0, 'app', 100);
-- Redeploy after a new image push: ALTER SERVICE GOLFPM_ASSIST FROM SPECIFICATION $$ ...same spec... $$;
-- Note: SPCS logs in with the service's own role token, so grant it SELECT on GOLFPM.ERP (it owns the schema here).
