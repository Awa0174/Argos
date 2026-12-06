-- Oracle research schema v1 for MySQL 8.4 LTS. Import into an empty database.
SET NAMES utf8mb4 COLLATE utf8mb4_0900_bin;
SET SESSION time_zone = '+00:00';
SET SESSION foreign_key_checks = 1;
SET SESSION sql_mode = 'STRICT_ALL_TABLES,NO_ZERO_IN_DATE,NO_ZERO_DATE,ERROR_FOR_DIVISION_BY_ZERO,NO_ENGINE_SUBSTITUTION';

CREATE TABLE sources (
    source_id VARCHAR(128) CHARACTER SET ascii COLLATE ascii_bin NOT NULL,
    source_version BIGINT UNSIGNED NOT NULL CHECK (source_version > 0),
    name LONGTEXT NOT NULL,
    kind VARCHAR(32) NOT NULL CHECK (kind IN ('macro', 'rss', 'news_index', 'filings', 'other')),
    base_url LONGTEXT NOT NULL,
    license_note LONGTEXT NOT NULL,
    recorded_at DATETIME(6) NOT NULL,
    PRIMARY KEY (source_id, source_version)
) ENGINE = InnoDB DEFAULT CHARACTER SET = utf8mb4 COLLATE = utf8mb4_0900_bin;

CREATE TABLE raw_payloads (
    payload_sha256 CHAR(64) CHARACTER SET ascii COLLATE ascii_bin PRIMARY KEY CHECK (length(payload_sha256) = 64),
    blob_path VARCHAR(512) NOT NULL UNIQUE,
    byte_count BIGINT UNSIGNED NOT NULL
) ENGINE = InnoDB DEFAULT CHARACTER SET = utf8mb4 COLLATE = utf8mb4_0900_bin;

CREATE TABLE source_fetches (
    fetch_id VARCHAR(128) CHARACTER SET ascii COLLATE ascii_bin PRIMARY KEY,
    source_id VARCHAR(128) CHARACTER SET ascii COLLATE ascii_bin NOT NULL,
    source_version BIGINT UNSIGNED NOT NULL,
    request_url LONGTEXT NOT NULL,
    fetched_at DATETIME(6) NOT NULL,
    status VARCHAR(32) NOT NULL CHECK (status IN ('ok', 'unchanged', 'error')),
    payload_sha256 CHAR(64) CHARACTER SET ascii COLLATE ascii_bin,
    FOREIGN KEY (payload_sha256) REFERENCES raw_payloads (payload_sha256),
    FOREIGN KEY (source_id, source_version) REFERENCES sources (source_id, source_version),
    UNIQUE (fetch_id, source_id),
    CHECK (status <> 'ok' OR payload_sha256 IS NOT NULL)
) ENGINE = InnoDB DEFAULT CHARACTER SET = utf8mb4 COLLATE = utf8mb4_0900_bin;

CREATE TABLE raw_documents (
    document_id VARCHAR(128) CHARACTER SET ascii COLLATE ascii_bin PRIMARY KEY,
    source_id VARCHAR(128) CHARACTER SET ascii COLLATE ascii_bin NOT NULL,
    fetch_id VARCHAR(128) CHARACTER SET ascii COLLATE ascii_bin NOT NULL,
    external_id LONGTEXT NOT NULL,
    external_id_hash BINARY(32) GENERATED ALWAYS AS (UNHEX(SHA2(external_id, 256))) VIRTUAL,
    document_version BIGINT UNSIGNED NOT NULL CHECK (document_version > 0),
    payload_locator LONGTEXT NOT NULL,
    original_url LONGTEXT NOT NULL,
    publisher LONGTEXT,
    published_at DATETIME(6),
    published_date DATE,
    published_timezone VARCHAR(128),
    source_seen_at DATETIME(6),
    first_seen_at DATETIME(6) NOT NULL,
    available_at DATETIME(6),
    revised_at DATETIME(6),
    recorded_at DATETIME(6) NOT NULL,
    time_basis VARCHAR(128) CHARACTER SET ascii COLLATE ascii_bin NOT NULL,
    FOREIGN KEY (fetch_id, source_id) REFERENCES source_fetches (fetch_id, source_id),
    UNIQUE (source_id, external_id_hash, document_version),
    CHECK (recorded_at >= first_seen_at),
    CHECK (published_timezone IS NULL OR published_date IS NOT NULL),
    CHECK (published_at IS NULL OR available_at IS NULL OR available_at >= published_at),
    CHECK (revised_at IS NULL OR available_at IS NULL OR available_at >= revised_at)
) ENGINE = InnoDB DEFAULT CHARACTER SET = utf8mb4 COLLATE = utf8mb4_0900_bin;

CREATE TABLE economic_observations (
    observation_id VARCHAR(128) CHARACTER SET ascii COLLATE ascii_bin PRIMARY KEY,
    source_id VARCHAR(128) CHARACTER SET ascii COLLATE ascii_bin NOT NULL,
    source_version BIGINT UNSIGNED NOT NULL,
    series_key VARCHAR(255) NOT NULL,
    period_start DATE NOT NULL,
    unit LONGTEXT NOT NULL,
    FOREIGN KEY (source_id, source_version) REFERENCES sources (source_id, source_version),
    UNIQUE (source_id, series_key, period_start)
) ENGINE = InnoDB DEFAULT CHARACTER SET = utf8mb4 COLLATE = utf8mb4_0900_bin;

CREATE TABLE data_vintages (
    vintage_id VARCHAR(128) CHARACTER SET ascii COLLATE ascii_bin PRIMARY KEY,
    observation_id VARCHAR(128) CHARACTER SET ascii COLLATE ascii_bin NOT NULL,
    fetch_id VARCHAR(128) CHARACTER SET ascii COLLATE ascii_bin NOT NULL,
    payload_locator LONGTEXT NOT NULL,
    payload_locator_hash BINARY(32) GENERATED ALWAYS AS (UNHEX(SHA2(payload_locator, 256))) VIRTUAL,
    vintage_date DATE NOT NULL,
    provider_end_date DATE,
    provider_value LONGTEXT,
    available_at DATETIME(6),
    revised_at DATETIME(6),
    recorded_at DATETIME(6) NOT NULL,
    time_basis VARCHAR(128) CHARACTER SET ascii COLLATE ascii_bin NOT NULL,
    FOREIGN KEY (observation_id) REFERENCES economic_observations (observation_id),
    FOREIGN KEY (fetch_id) REFERENCES source_fetches (fetch_id),
    UNIQUE (observation_id, fetch_id, payload_locator_hash),
    CHECK (provider_end_date IS NULL OR provider_end_date >= vintage_date),
    CHECK (revised_at IS NULL OR available_at IS NULL OR available_at >= revised_at)
) ENGINE = InnoDB DEFAULT CHARACTER SET = utf8mb4 COLLATE = utf8mb4_0900_bin;
CREATE INDEX vintage_read ON data_vintages (observation_id, available_at, recorded_at);

CREATE TABLE events (
    event_id VARCHAR(128) CHARACTER SET ascii COLLATE ascii_bin NOT NULL,
    event_version BIGINT UNSIGNED NOT NULL CHECK (event_version > 0),
    taxonomy_version VARCHAR(128) CHARACTER SET ascii COLLATE ascii_bin NOT NULL,
    event_type VARCHAR(128) CHARACTER SET ascii COLLATE ascii_bin NOT NULL,
    title LONGTEXT NOT NULL,
    occurred_at DATETIME(6),
    available_at DATETIME(6),
    processed_at DATETIME(6) NOT NULL,
    recorded_at DATETIME(6) NOT NULL,
    status VARCHAR(32) NOT NULL CHECK (status IN ('candidate', 'verified', 'disputed', 'rejected')),
    attributes_json JSON NOT NULL,
    PRIMARY KEY (event_id, event_version),
    CHECK (recorded_at >= processed_at),
    CHECK (status <> 'verified' OR available_at IS NOT NULL)
) ENGINE = InnoDB DEFAULT CHARACTER SET = utf8mb4 COLLATE = utf8mb4_0900_bin;
CREATE INDEX event_read ON events (event_type, available_at, recorded_at);

CREATE TABLE event_evidence (
    evidence_id VARCHAR(128) CHARACTER SET ascii COLLATE ascii_bin PRIMARY KEY,
    event_id VARCHAR(128) CHARACTER SET ascii COLLATE ascii_bin NOT NULL,
    event_version BIGINT UNSIGNED NOT NULL,
    document_id VARCHAR(128) CHARACTER SET ascii COLLATE ascii_bin NOT NULL,
    claim_key VARCHAR(128) CHARACTER SET ascii COLLATE ascii_bin NOT NULL,
    stance VARCHAR(16) NOT NULL CHECK (stance IN ('supports', 'contradicts', 'context')),
    origin_group VARCHAR(128) CHARACTER SET ascii COLLATE ascii_bin,
    locator LONGTEXT NOT NULL,
    locator_hash BINARY(32) GENERATED ALWAYS AS (UNHEX(SHA2(locator, 256))) VIRTUAL,
    FOREIGN KEY (event_id, event_version) REFERENCES events (event_id, event_version),
    FOREIGN KEY (document_id) REFERENCES raw_documents (document_id),
    UNIQUE (event_id, event_version, document_id, claim_key, locator_hash)
) ENGINE = InnoDB DEFAULT CHARACTER SET = utf8mb4 COLLATE = utf8mb4_0900_bin;

CREATE TABLE entities (
    entity_id VARCHAR(128) CHARACTER SET ascii COLLATE ascii_bin PRIMARY KEY,
    kind VARCHAR(32) NOT NULL,
    label LONGTEXT NOT NULL
) ENGINE = InnoDB DEFAULT CHARACTER SET = utf8mb4 COLLATE = utf8mb4_0900_bin;

CREATE TABLE relationships (
    relationship_id VARCHAR(128) CHARACTER SET ascii COLLATE ascii_bin NOT NULL,
    relationship_version BIGINT UNSIGNED NOT NULL CHECK (relationship_version > 0),
    subject_id VARCHAR(128) CHARACTER SET ascii COLLATE ascii_bin NOT NULL,
    object_id VARCHAR(128) CHARACTER SET ascii COLLATE ascii_bin NOT NULL,
    relation_type VARCHAR(128) CHARACTER SET ascii COLLATE ascii_bin NOT NULL,
    document_id VARCHAR(128) CHARACTER SET ascii COLLATE ascii_bin NOT NULL,
    status VARCHAR(32) NOT NULL CHECK (status IN ('confirmed', 'inferred', 'refuted')),
    valid_from DATETIME(6),
    valid_to DATETIME(6),
    available_at DATETIME(6),
    recorded_at DATETIME(6) NOT NULL,
    PRIMARY KEY (relationship_id, relationship_version),
    FOREIGN KEY (subject_id) REFERENCES entities (entity_id),
    FOREIGN KEY (object_id) REFERENCES entities (entity_id),
    FOREIGN KEY (document_id) REFERENCES raw_documents (document_id),
    CHECK (valid_to IS NULL OR valid_from IS NULL OR valid_from < valid_to)
) ENGINE = InnoDB DEFAULT CHARACTER SET = utf8mb4 COLLATE = utf8mb4_0900_bin;

CREATE TABLE hypotheses (
    hypothesis_id VARCHAR(128) CHARACTER SET ascii COLLATE ascii_bin PRIMARY KEY,
    family_id VARCHAR(128) CHARACTER SET ascii COLLATE ascii_bin NOT NULL,
    parent_id VARCHAR(128) CHARACTER SET ascii COLLATE ascii_bin,
    contract_version SMALLINT UNSIGNED NOT NULL CHECK (contract_version = 1),
    design_sha256 CHAR(64) CHARACTER SET ascii COLLATE ascii_bin NOT NULL CHECK (length(design_sha256) = 64),
    design_fingerprint CHAR(64) CHARACTER SET ascii COLLATE ascii_bin NOT NULL UNIQUE CHECK (length(design_fingerprint) = 64),
    design_json JSON NOT NULL,
    registered_at DATETIME(6) NOT NULL,
    FOREIGN KEY (parent_id) REFERENCES hypotheses (hypothesis_id),
    UNIQUE (hypothesis_id, design_sha256),
    CHECK (hypothesis_id <> parent_id)
) ENGINE = InnoDB DEFAULT CHARACTER SET = utf8mb4 COLLATE = utf8mb4_0900_bin;
CREATE INDEX hypotheses_by_family ON hypotheses (family_id);

CREATE TABLE hypothesis_locks (
    hypothesis_id VARCHAR(128) CHARACTER SET ascii COLLATE ascii_bin PRIMARY KEY,
    design_sha256 CHAR(64) CHARACTER SET ascii COLLATE ascii_bin NOT NULL,
    locked_at DATETIME(6) NOT NULL,
    approved_by LONGTEXT NOT NULL,
    FOREIGN KEY (hypothesis_id, design_sha256) REFERENCES hypotheses (hypothesis_id, design_sha256),
    UNIQUE (hypothesis_id, design_sha256)
) ENGINE = InnoDB DEFAULT CHARACTER SET = utf8mb4 COLLATE = utf8mb4_0900_bin;

CREATE TABLE experiments (
    request_id VARCHAR(128) CHARACTER SET ascii COLLATE ascii_bin PRIMARY KEY,
    hypothesis_id VARCHAR(128) CHARACTER SET ascii COLLATE ascii_bin NOT NULL,
    design_sha256 CHAR(64) CHARACTER SET ascii COLLATE ascii_bin NOT NULL,
    request_sha256 CHAR(64) CHARACTER SET ascii COLLATE ascii_bin NOT NULL UNIQUE CHECK (length(request_sha256) = 64),
    manifest_sha256 CHAR(64) CHARACTER SET ascii COLLATE ascii_bin NOT NULL CHECK (length(manifest_sha256) = 64),
    mode VARCHAR(16) NOT NULL CHECK (mode IN ('fixture', 'development', 'prospective')),
    seed INT UNSIGNED NOT NULL,
    requested_at DATETIME(6) NOT NULL,
    UNIQUE (hypothesis_id, manifest_sha256, mode, seed),
    FOREIGN KEY (hypothesis_id, design_sha256) REFERENCES hypothesis_locks (hypothesis_id, design_sha256)
) ENGINE = InnoDB DEFAULT CHARACTER SET = utf8mb4 COLLATE = utf8mb4_0900_bin;

CREATE TABLE validation_results (
    request_id VARCHAR(128) CHARACTER SET ascii COLLATE ascii_bin NOT NULL,
    result_version BIGINT UNSIGNED NOT NULL CHECK (result_version > 0),
    argos_run_id VARCHAR(128) CHARACTER SET ascii COLLATE ascii_bin NOT NULL,
    outcome VARCHAR(20) NOT NULL CHECK (outcome IN ('blocked', 'error', 'inconclusive', 'not_supported', 'supported')),
    result_json JSON NOT NULL,
    recorded_at DATETIME(6) NOT NULL,
    PRIMARY KEY (request_id, result_version),
    FOREIGN KEY (request_id) REFERENCES experiments (request_id),
    UNIQUE (argos_run_id, result_version)
) ENGINE = InnoDB DEFAULT CHARACTER SET = utf8mb4 COLLATE = utf8mb4_0900_bin;

CREATE TABLE legacy_studies (
    origin_run_id VARCHAR(128) CHARACTER SET ascii COLLATE ascii_bin PRIMARY KEY,
    family_id VARCHAR(128) CHARACTER SET ascii COLLATE ascii_bin NOT NULL,
    source_ref LONGTEXT NOT NULL,
    artifact_sha256 CHAR(64) CHARACTER SET ascii COLLATE ascii_bin NOT NULL CHECK (length(artifact_sha256) = 64),
    summary LONGTEXT NOT NULL,
    recorded_at DATETIME(6) NOT NULL
) ENGINE = InnoDB DEFAULT CHARACTER SET = utf8mb4 COLLATE = utf8mb4_0900_bin;

CREATE TABLE model_runs (
    model_run_id VARCHAR(128) CHARACTER SET ascii COLLATE ascii_bin PRIMARY KEY,
    provider LONGTEXT NOT NULL,
    model_version LONGTEXT NOT NULL,
    prompt_version VARCHAR(128) CHARACTER SET ascii COLLATE ascii_bin NOT NULL,
    input_sha256 CHAR(64) CHARACTER SET ascii COLLATE ascii_bin NOT NULL CHECK (length(input_sha256) = 64),
    status VARCHAR(32) NOT NULL,
    recorded_at DATETIME(6) NOT NULL
) ENGINE = InnoDB DEFAULT CHARACTER SET = utf8mb4 COLLATE = utf8mb4_0900_bin;

CREATE TABLE cost_logs (
    entry_id VARCHAR(128) CHARACTER SET ascii COLLATE ascii_bin PRIMARY KEY,
    charge_id VARCHAR(128) CHARACTER SET ascii COLLATE ascii_bin NOT NULL,
    billing_month CHAR(7) CHARACTER SET ascii COLLATE ascii_bin NOT NULL,
    provider LONGTEXT NOT NULL,
    kind VARCHAR(32) NOT NULL CHECK (kind IN ('reserve', 'settle', 'release')),
    euro_cents BIGINT UNSIGNED NOT NULL,
    recorded_at DATETIME(6) NOT NULL,
    -- Multiple NULLs allow reservations; settlements and releases share one unique key.
    terminal_charge_id VARCHAR(128) CHARACTER SET ascii COLLATE ascii_bin
        GENERATED ALWAYS AS (CASE WHEN kind IN ('settle', 'release') THEN charge_id ELSE NULL END) VIRTUAL,
    UNIQUE (charge_id, kind),
    UNIQUE KEY charge_terminal_once (terminal_charge_id)
) ENGINE = InnoDB DEFAULT CHARACTER SET = utf8mb4 COLLATE = utf8mb4_0900_bin;
CREATE INDEX costs_by_month ON cost_logs (billing_month);

CREATE TABLE system_logs (
    log_id BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
    recorded_at DATETIME(6) NOT NULL,
    component LONGTEXT NOT NULL,
    level LONGTEXT NOT NULL,
    message LONGTEXT NOT NULL,
    correlation_id VARCHAR(128) CHARACTER SET ascii COLLATE ascii_bin
) ENGINE = InnoDB DEFAULT CHARACTER SET = utf8mb4 COLLATE = utf8mb4_0900_bin;

DELIMITER $$

CREATE TRIGGER document_requires_raw_payload
BEFORE INSERT ON raw_documents FOR EACH ROW
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM source_fetches
        WHERE fetch_id = NEW.fetch_id AND status = 'ok'
    ) THEN
        SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = 'document requires a successful raw fetch';
    END IF;
END$$

CREATE TRIGGER vintage_requires_raw_payload
BEFORE INSERT ON data_vintages FOR EACH ROW
BEGIN
    IF NOT EXISTS (
        SELECT 1
        FROM source_fetches AS source_fetch
        JOIN economic_observations AS observation ON observation.source_id = source_fetch.source_id
        WHERE source_fetch.fetch_id = NEW.fetch_id
          AND source_fetch.status = 'ok'
          AND observation.observation_id = NEW.observation_id
    ) THEN
        SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = 'vintage requires a successful raw fetch from its own source';
    END IF;
END$$

CREATE TRIGGER hypothesis_no_update
BEFORE UPDATE ON hypotheses FOR EACH ROW
BEGIN
    SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = 'registered hypothesis is immutable';
END$$

CREATE TRIGGER hypothesis_no_delete
BEFORE DELETE ON hypotheses FOR EACH ROW
BEGIN
    SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = 'registered hypothesis is immutable';
END$$

CREATE TRIGGER hypothesis_lock_order
BEFORE INSERT ON hypothesis_locks FOR EACH ROW
BEGIN
    IF NEW.locked_at < (SELECT registered_at FROM hypotheses WHERE hypothesis_id = NEW.hypothesis_id) THEN
        SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = 'hypothesis must be registered before lock';
    END IF;
END$$

CREATE TRIGGER lock_no_update
BEFORE UPDATE ON hypothesis_locks FOR EACH ROW
BEGIN
    SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = 'hypothesis lock is immutable';
END$$

CREATE TRIGGER lock_no_delete
BEFORE DELETE ON hypothesis_locks FOR EACH ROW
BEGIN
    SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = 'hypothesis lock is immutable';
END$$

CREATE TRIGGER experiment_lock_order
BEFORE INSERT ON experiments FOR EACH ROW
BEGIN
    IF NEW.requested_at < (SELECT locked_at FROM hypothesis_locks WHERE hypothesis_id = NEW.hypothesis_id) THEN
        SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = 'hypothesis must be locked before request';
    END IF;
END$$

DELIMITER ;

-- Record the version only after all tables, indexes and triggers were created.
CREATE TABLE schema_migrations (
    schema_version SMALLINT UNSIGNED PRIMARY KEY,
    applied_at DATETIME(6) NOT NULL
) ENGINE = InnoDB DEFAULT CHARACTER SET = utf8mb4 COLLATE = utf8mb4_0900_bin;

INSERT INTO schema_migrations (schema_version, applied_at) VALUES (1, UTC_TIMESTAMP(6));
