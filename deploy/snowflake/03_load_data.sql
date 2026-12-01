-- 03 Load the synthetic ERP data (data/erp/*.csv in the repo).
-- Option A (simplest): from the Git repository clone made in 04_git_integration.sql, no upload needed.
-- Option B: upload the CSVs with PUT from SnowSQL / Snowflake CLI, or Snowsight "Load data".
USE ROLE GOLFPM_APP_ROLE;
USE WAREHOUSE GOLFPM_WH;
USE SCHEMA GOLFPM.ERP;

CREATE OR REPLACE FILE FORMAT ERP_CSV TYPE = CSV SKIP_HEADER = 1 FIELD_OPTIONALLY_ENCLOSED_BY = '"' EMPTY_FIELD_AS_NULL = TRUE;

-- Option A: copy straight from the Git repository clone (run 04 first, then come back here)
-- Branch: live-email-demo. Change to main once the branch is merged.
COPY INTO CUSTOMERS         FROM @GOLFPM.APP.GOLFPM_REPO/branches/live-email-demo/data/erp/customers.csv         FILE_FORMAT = ERP_CSV;
COPY INTO SHIP_TO_SITES     FROM @GOLFPM.APP.GOLFPM_REPO/branches/live-email-demo/data/erp/ship_to_sites.csv     FILE_FORMAT = ERP_CSV;
COPY INTO CUSTOMER_CONTACTS FROM @GOLFPM.APP.GOLFPM_REPO/branches/live-email-demo/data/erp/customer_contacts.csv FILE_FORMAT = ERP_CSV;
COPY INTO ITEMS             FROM @GOLFPM.APP.GOLFPM_REPO/branches/live-email-demo/data/erp/items.csv             FILE_FORMAT = ERP_CSV;
COPY INTO ORDER_HEADERS     FROM @GOLFPM.APP.GOLFPM_REPO/branches/live-email-demo/data/erp/order_headers.csv     FILE_FORMAT = ERP_CSV;
COPY INTO ORDER_LINES       FROM @GOLFPM.APP.GOLFPM_REPO/branches/live-email-demo/data/erp/order_lines.csv       FILE_FORMAT = ERP_CSV;
COPY INTO SHIPMENTS         FROM @GOLFPM.APP.GOLFPM_REPO/branches/live-email-demo/data/erp/shipments.csv         FILE_FORMAT = ERP_CSV;
COPY INTO INVOICES          FROM @GOLFPM.APP.GOLFPM_REPO/branches/live-email-demo/data/erp/invoices.csv          FILE_FORMAT = ERP_CSV;
COPY INTO FEED_METADATA     FROM @GOLFPM.APP.GOLFPM_REPO/branches/live-email-demo/data/erp/feed_metadata.csv     FILE_FORMAT = ERP_CSV;

-- Option B: internal stage + PUT (run the PUT lines from SnowSQL or `snow sql`, in the repo folder)
-- CREATE OR REPLACE STAGE ERP_STAGE FILE_FORMAT = ERP_CSV;
-- PUT file://data/erp/*.csv @ERP_STAGE AUTO_COMPRESS = FALSE;
-- COPY INTO ORDER_HEADERS FROM @ERP_STAGE/order_headers.csv;   -- and so on for each table

-- Check
SELECT ORDER_STATUS, COUNT(*) FROM ORDER_HEADERS GROUP BY 1 ORDER BY 2 DESC;   -- expect 182 orders
SELECT * FROM RBMG_ORDERS_BY_DATE WHERE ORDER_NO = 'SO-104582';
