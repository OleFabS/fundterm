CREATE TABLE kpi_values (
    cik VARCHAR NOT NULL,
    name VARCHAR NOT NULL,
    period VARCHAR NOT NULL,
    value DOUBLE,
    unit VARCHAR,
    status VARCHAR NOT NULL,
    document VARCHAR,
    quote VARCHAR,
    start_offset INTEGER,
    end_offset INTEGER,
    model VARCHAR,
    prompt_version VARCHAR,
    source VARCHAR NOT NULL,
    fetched_at DOUBLE NOT NULL,
    PRIMARY KEY (cik, name, period)
);
