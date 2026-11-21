CREATE TABLE records (
    kind VARCHAR NOT NULL,
    key VARCHAR NOT NULL,
    payload JSON NOT NULL,
    source VARCHAR NOT NULL,
    fetched_at DOUBLE NOT NULL,
    PRIMARY KEY (kind, key)
);
CREATE TABLE watchlist (
    ticker VARCHAR PRIMARY KEY,
    source VARCHAR NOT NULL,
    fetched_at DOUBLE NOT NULL
);
CREATE TABLE fact_history (
    cik VARCHAR NOT NULL,
    namespace VARCHAR NOT NULL,
    tag VARCHAR NOT NULL,
    unit VARCHAR NOT NULL,
    start_date VARCHAR NOT NULL,
    end_date VARCHAR NOT NULL,
    accession VARCHAR NOT NULL,
    filed VARCHAR NOT NULL,
    payload JSON NOT NULL,
    source VARCHAR NOT NULL,
    fetched_at DOUBLE NOT NULL,
    PRIMARY KEY (cik, namespace, tag, unit, start_date, end_date, accession, filed)
);
