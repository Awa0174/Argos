CREATE TABLE settings (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL
) STRICT;

CREATE TABLE objects (
    id TEXT PRIMARY KEY,
    kind TEXT NOT NULL,
    project TEXT NOT NULL REFERENCES objects(id),
    zone TEXT NOT NULL CHECK (zone IN ('A','B','C','D')),
    owner TEXT NOT NULL,
    created_at TEXT NOT NULL
) STRICT;
CREATE INDEX objects_scope ON objects(project, zone, kind, created_at);

CREATE TABLE versions (
    id TEXT NOT NULL REFERENCES objects(id),
    version INTEGER NOT NULL CHECK (version > 0),
    title TEXT NOT NULL,
    body TEXT NOT NULL CHECK (json_valid(body)),
    sha256 TEXT NOT NULL CHECK (length(sha256) = 64),
    author TEXT NOT NULL,
    recorded_at TEXT NOT NULL,
    PRIMARY KEY (id, version)
) STRICT;

CREATE TABLE links (
    src TEXT NOT NULL,
    src_version INTEGER NOT NULL,
    type TEXT NOT NULL,
    dest TEXT NOT NULL,
    dest_version INTEGER NOT NULL,
    author TEXT NOT NULL,
    recorded_at TEXT NOT NULL,
    PRIMARY KEY (src, src_version, type, dest, dest_version),
    FOREIGN KEY (src, src_version) REFERENCES versions(id, version),
    FOREIGN KEY (dest, dest_version) REFERENCES versions(id, version)
) STRICT;
CREATE INDEX links_reverse ON links(dest, dest_version);

CREATE TABLE commands (
    actor TEXT NOT NULL,
    request_id TEXT NOT NULL,
    fingerprint TEXT NOT NULL,
    result TEXT NOT NULL CHECK (json_valid(result)),
    PRIMARY KEY (actor, request_id)
) STRICT;

CREATE TABLE events (
    seq INTEGER PRIMARY KEY,
    id TEXT NOT NULL UNIQUE,
    type TEXT NOT NULL,
    actor TEXT NOT NULL,
    at TEXT NOT NULL,
    project TEXT NOT NULL,
    zone TEXT NOT NULL,
    record_id TEXT NOT NULL,
    record_version INTEGER NOT NULL,
    payload TEXT NOT NULL CHECK (json_valid(payload)),
    previous TEXT NOT NULL,
    sha256 TEXT NOT NULL
) STRICT;

CREATE TABLE aliases (
    project TEXT NOT NULL REFERENCES objects(id),
    source TEXT NOT NULL,
    external_key TEXT NOT NULL,
    sha256 TEXT NOT NULL,
    id TEXT NOT NULL,
    version INTEGER NOT NULL,
    PRIMARY KEY (project, source, external_key),
    FOREIGN KEY (id, version) REFERENCES versions(id, version)
) STRICT;

CREATE TABLE attempts (
    run_id TEXT PRIMARY KEY REFERENCES objects(id),
    experiment TEXT NOT NULL REFERENCES objects(id),
    fingerprint TEXT NOT NULL,
    predecessor TEXT REFERENCES attempts(run_id)
) STRICT;
CREATE INDEX attempts_fingerprint ON attempts(experiment, fingerprint);

CREATE TABLE terminals (
    run_id TEXT PRIMARY KEY REFERENCES attempts(run_id),
    version INTEGER NOT NULL,
    FOREIGN KEY (run_id, version) REFERENCES versions(id, version)
) STRICT;

CREATE TABLE holdout_reservations (
    project TEXT NOT NULL REFERENCES objects(id),
    dataset_id TEXT NOT NULL,
    dataset_version INTEGER NOT NULL,
    family TEXT NOT NULL,
    id TEXT NOT NULL UNIQUE REFERENCES objects(id),
    PRIMARY KEY (project, dataset_id, dataset_version, family),
    FOREIGN KEY (dataset_id, dataset_version) REFERENCES versions(id, version)
) STRICT;
