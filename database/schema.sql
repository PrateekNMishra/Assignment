-- -- Star schema for retail data (MySQL 8 / InnoDB)
-- CREATE DATABASE IF NOT EXISTS retail CHARACTER SET utf8mb4;
-- USE retail;

-- DROP TABLE IF EXISTS data_quality_issue;
-- DROP TABLE IF EXISTS fact_invoice_line;
-- DROP TABLE IF EXISTS dim_customer;
-- DROP TABLE IF EXISTS dim_product;
-- DROP TABLE IF EXISTS dim_date;
-- DROP TABLE IF EXISTS dim_country;

-- CREATE TABLE dim_country (
--     country_key   INT          NOT NULL,
--     country_name  VARCHAR(60)  NOT NULL,
--     region        VARCHAR(60)  NOT NULL,
--     PRIMARY KEY (country_key),
--     UNIQUE (country_name)
-- );

-- CREATE TABLE dim_customer (
--     customer_key  INT          NOT NULL,
--     customer_id   VARCHAR(40)  NOT NULL,          -- business key ('Not Identified Customer' is kept as a placeholder row)
--     country_key   INT          NOT NULL,          -- customer's most frequent country
--     is_identified TINYINT(1)   NOT NULL,
--     PRIMARY KEY (customer_key),
--     UNIQUE (customer_id),
--     FOREIGN KEY (country_key) REFERENCES dim_country (country_key)
-- );

-- CREATE TABLE dim_product (
--     product_key   INT          NOT NULL,
--     stock_code    VARCHAR(20)  NOT NULL,          -- stock_code_clean
--     description   VARCHAR(100) NULL,
--     is_non_product TINYINT(1)  NOT NULL,
--     PRIMARY KEY (product_key),
--     UNIQUE (stock_code)
-- );

-- CREATE TABLE dim_date (
--     date_key      INT          NOT NULL,          -- YYYYMMDD
--     full_date     DATE         NOT NULL,
--     year          SMALLINT     NOT NULL,
--     month         TINYINT      NOT NULL,
--     month_ym      CHAR(7)      NOT NULL,          -- 'YYYY-MM'  (pehle year_month tha)
--     PRIMARY KEY (date_key),
--     UNIQUE (full_date),
--     KEY ix_dim_date_ym (month_ym)                 -- (pehle year_month tha)
-- );
-- CREATE TABLE fact_invoice_line (
--     line_id        BIGINT        NOT NULL,
--     invoice_no     VARCHAR(10)   NOT NULL,
--     date_key       INT           NOT NULL,
--     invoice_ts     DATETIME      NOT NULL,
--     customer_key   INT           NOT NULL,
--     product_key    INT           NOT NULL,
--     country_key    INT           NOT NULL,
--     quantity       INT           NOT NULL,
--     unit_price_gbp DECIMAL(12,2) NOT NULL,
--     gross_gbp      DECIMAL(14,2) NOT NULL,
--     fx_rate        DECIMAL(8,4)  NOT NULL,        -- GBP->USD
--     gross_usd      DECIMAL(14,2) NOT NULL,
--     is_cancellation    TINYINT(1) NOT NULL,
--     is_product_revenue TINYINT(1) NOT NULL,
--     PRIMARY KEY (line_id),
--     FOREIGN KEY (date_key)     REFERENCES dim_date (date_key),
--     FOREIGN KEY (customer_key) REFERENCES dim_customer (customer_key),
--     FOREIGN KEY (product_key)  REFERENCES dim_product (product_key),
--     FOREIGN KEY (country_key)  REFERENCES dim_country (country_key)
-- );
-- CREATE INDEX ix_fact_customer ON fact_invoice_line (customer_key, date_key);
-- CREATE INDEX ix_fact_date     ON fact_invoice_line (date_key);
-- CREATE INDEX ix_fact_product  ON fact_invoice_line (product_key, date_key);
-- CREATE INDEX ix_fact_invoice  ON fact_invoice_line (invoice_no);

-- CREATE TABLE data_quality_issue (
--     issue_id     BIGINT       NOT NULL,
--     rule_name    VARCHAR(60)  NOT NULL,
--     action       VARCHAR(20)  NOT NULL,           -- 'flagged' | 'corrected' | 'rejected'
--     source_row   BIGINT       NULL,               -- row number in the source file
--     invoice_no   VARCHAR(10)  NULL,
--     stock_code   VARCHAR(20)  NULL,
--     detail       VARCHAR(255) NOT NULL,
--     PRIMARY KEY (issue_id),
--     KEY ix_dqi_rule (rule_name)
-- );



-- Star schema for the retail data (written for MySQL 8 / InnoDB, also runs on SQLite).
-- The pipeline drops and recreates every table on each run, so a rerun never duplicates rows.
CREATE DATABASE IF NOT EXISTS retail CHARACTER SET utf8mb4;
USE retail;

DROP TABLE IF EXISTS data_quality_issue;
DROP TABLE IF EXISTS fact_invoice_line;
DROP TABLE IF EXISTS dim_customer;
DROP TABLE IF EXISTS dim_product;
DROP TABLE IF EXISTS dim_date;
DROP TABLE IF EXISTS dim_country;

CREATE TABLE dim_country (
    country_key   INT          NOT NULL,
    country_name  VARCHAR(60)  NOT NULL,
    region        VARCHAR(60)  NOT NULL,
    PRIMARY KEY (country_key),
    UNIQUE (country_name)
);

CREATE TABLE dim_customer (
    customer_key  INT          NOT NULL,
    customer_id   VARCHAR(40)  NOT NULL,   -- business key. 'Not Identified Customer' is the R3 placeholder row
    country_key   INT          NOT NULL,   -- customer's most frequent country
    is_identified TINYINT(1)   NOT NULL,   -- 0 only for the placeholder
    PRIMARY KEY (customer_key),
    UNIQUE (customer_id),
    FOREIGN KEY (country_key) REFERENCES dim_country (country_key)
);

CREATE TABLE dim_product (
    product_key    INT          NOT NULL,
    stock_code     VARCHAR(20)  NOT NULL,  -- trimmed, upper-case
    description    VARCHAR(100) NULL,
    is_non_product TINYINT(1)   NOT NULL,  -- R4
    PRIMARY KEY (product_key),
    UNIQUE (stock_code)
);

CREATE TABLE dim_date (
    date_key   INT      NOT NULL,          -- YYYYMMDD
    full_date  DATE     NOT NULL,
    year       SMALLINT NOT NULL,
    month      TINYINT  NOT NULL,
    month_ym   CHAR(7)  NOT NULL,          -- 'YYYY-MM'
    PRIMARY KEY (date_key),
    UNIQUE (full_date)
);

CREATE TABLE fact_invoice_line (
    line_id            BIGINT         NOT NULL,
    source_row         BIGINT         NOT NULL,   -- line number in data/raw file (header = 1)
    invoice_no         VARCHAR(10)    NOT NULL,
    date_key           INT            NOT NULL,
    invoice_ts         DATETIME       NOT NULL,
    customer_key       INT            NOT NULL,
    product_key        INT            NOT NULL,
    country_key        INT            NOT NULL,
    quantity           INT            NOT NULL,
    unit_price_gbp     DECIMAL(12,4)  NOT NULL,
    gross_gbp          DECIMAL(18,4)  NOT NULL,   -- quantity x price, exact (R6: round only at the very end)
    fx_rate            DECIMAL(10,4)  NOT NULL,   -- GBP -> USD rate used (R7)
    fx_rate_date       DATE           NOT NULL,   -- date that rate came from (R7)
    gross_usd          DECIMAL(22,8)  NOT NULL,   -- gross_gbp x fx_rate, exact
    is_cancellation    TINYINT(1)     NOT NULL,   -- R2
    is_stock_writeoff  TINYINT(1)     NOT NULL,   -- R2
    is_free_sample     TINYINT(1)     NOT NULL,   -- R5
    is_product_revenue TINYINT(1)     NOT NULL,
    PRIMARY KEY (line_id),
    FOREIGN KEY (date_key)     REFERENCES dim_date (date_key),
    FOREIGN KEY (customer_key) REFERENCES dim_customer (customer_key),
    FOREIGN KEY (product_key)  REFERENCES dim_product (product_key),
    FOREIGN KEY (country_key)  REFERENCES dim_country (country_key)
);

CREATE INDEX ix_dim_date_ym   ON dim_date (month_ym);
CREATE INDEX ix_fact_customer ON fact_invoice_line (customer_key, date_key);
CREATE INDEX ix_fact_date     ON fact_invoice_line (date_key);
CREATE INDEX ix_fact_product  ON fact_invoice_line (product_key, date_key);
CREATE INDEX ix_fact_invoice  ON fact_invoice_line (invoice_no);

CREATE TABLE data_quality_issue (
    issue_id    BIGINT       NOT NULL,
    rule_code   VARCHAR(4)   NOT NULL,         -- R1 ... R8
    rule_name   VARCHAR(60)  NOT NULL,
    action      VARCHAR(20)  NOT NULL,         -- 'flagged' | 'corrected' | 'rejected'
    source_row  BIGINT       NULL,             -- line number in data/raw file (header = 1)
    invoice_no  VARCHAR(10)  NULL,
    stock_code  VARCHAR(20)  NULL,
    detail      VARCHAR(255) NOT NULL,
    PRIMARY KEY (issue_id)
);

CREATE INDEX ix_dqi_rule ON data_quality_issue (rule_code);
