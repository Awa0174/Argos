CREATE TABLE IF NOT EXISTS document_contents (
    document_id VARCHAR(128) CHARACTER SET ascii COLLATE ascii_bin PRIMARY KEY,
    content_sha256 CHAR(64) CHARACTER SET ascii COLLATE ascii_bin NOT NULL,
    title TEXT NOT NULL,
    body LONGTEXT NOT NULL,
    FOREIGN KEY (document_id) REFERENCES raw_documents (document_id)
) ENGINE = InnoDB DEFAULT CHARACTER SET = utf8mb4 COLLATE = utf8mb4_0900_bin;

CREATE TABLE IF NOT EXISTS document_attachments (
    document_id VARCHAR(128) CHARACTER SET ascii COLLATE ascii_bin PRIMARY KEY,
    fetch_id VARCHAR(128) CHARACTER SET ascii COLLATE ascii_bin NOT NULL,
    FOREIGN KEY (document_id) REFERENCES raw_documents (document_id),
    FOREIGN KEY (fetch_id) REFERENCES source_fetches (fetch_id)
) ENGINE = InnoDB DEFAULT CHARACTER SET = utf8mb4 COLLATE = utf8mb4_0900_bin;

CREATE TABLE IF NOT EXISTS artifacts (
    artifact_id VARCHAR(128) CHARACTER SET ascii COLLATE ascii_bin PRIMARY KEY,
    sha256 CHAR(64) CHARACTER SET ascii COLLATE ascii_bin NOT NULL,
    recorded_at DATETIME(6) NOT NULL
) ENGINE = InnoDB DEFAULT CHARACTER SET = utf8mb4 COLLATE = utf8mb4_0900_bin;

CREATE TABLE IF NOT EXISTS shadow_observations (
    hypothesis_id VARCHAR(128) CHARACTER SET ascii COLLATE ascii_bin NOT NULL,
    event_id VARCHAR(128) CHARACTER SET ascii COLLATE ascii_bin NOT NULL,
    event_version BIGINT UNSIGNED NOT NULL,
    observed_at DATETIME(6) NOT NULL,
    PRIMARY KEY (hypothesis_id, event_id),
    FOREIGN KEY (hypothesis_id) REFERENCES hypothesis_locks (hypothesis_id),
    FOREIGN KEY (event_id, event_version) REFERENCES events (event_id, event_version)
) ENGINE = InnoDB DEFAULT CHARACTER SET = utf8mb4 COLLATE = utf8mb4_0900_bin;

CREATE TABLE IF NOT EXISTS reports (
    report_kind VARCHAR(16) NOT NULL,
    period_start DATE NOT NULL,
    recorded_at DATETIME(6) NOT NULL,
    report_json JSON NOT NULL,
    PRIMARY KEY (report_kind, period_start)
) ENGINE = InnoDB DEFAULT CHARACTER SET = utf8mb4 COLLATE = utf8mb4_0900_bin;

INSERT INTO schema_migrations (schema_version, applied_at) VALUES (2, UTC_TIMESTAMP(6));
