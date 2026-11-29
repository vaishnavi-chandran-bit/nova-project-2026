CREATE TABLE IF NOT EXISTS resources (
    id        INTEGER PRIMARY KEY AUTOINCREMENT,
    type      TEXT    NOT NULL CHECK (type IN ('ambulance','fire_truck','police')),
    location  INTEGER NOT NULL,
    status    TEXT    NOT NULL DEFAULT 'available'
              CHECK (status IN ('available','dispatched'))
);

CREATE TABLE IF NOT EXISTS emergencies (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    type         TEXT    NOT NULL CHECK (type IN ('medical','accident','fire','crime')),
    location     INTEGER NOT NULL,
    victims      INTEGER NOT NULL DEFAULT 0,
    description  TEXT    NOT NULL DEFAULT '',
    severity     REAL    NOT NULL,
    requirements TEXT    NOT NULL,               -- JSON: units still needed
    reported_at  REAL    NOT NULL,               -- minutes
    status       TEXT    NOT NULL DEFAULT 'pending'
                 CHECK (status IN ('pending','partial','assigned','resolved'))
);

CREATE TABLE IF NOT EXISTS assignments (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    emergency_id INTEGER NOT NULL REFERENCES emergencies(id),
    resource_id  INTEGER NOT NULL REFERENCES resources(id),
    eta          REAL    NOT NULL,
    strategy     TEXT    NOT NULL,
    active       INTEGER NOT NULL DEFAULT 1,
    created_at   TEXT    NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE INDEX IF NOT EXISTS idx_emerg_status ON emergencies(status);
CREATE INDEX IF NOT EXISTS idx_res_status   ON resources(status, type);
CREATE INDEX IF NOT EXISTS idx_assign_emerg ON assignments(emergency_id);
