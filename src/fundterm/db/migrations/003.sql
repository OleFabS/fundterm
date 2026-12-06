CREATE TABLE consensus_snapshots (
    ticker TEXT NOT NULL,
    fetched_at DOUBLE NOT NULL,
    observed_on TEXT NOT NULL,
    payload JSON NOT NULL,
    PRIMARY KEY (ticker, fetched_at)
);
