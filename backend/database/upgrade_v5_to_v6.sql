DO $$
BEGIN
    IF (SELECT version FROM chat_schema_version WHERE singleton) IS DISTINCT FROM 5 THEN
        RAISE EXCEPTION 'v5 database required';
    END IF;
END $$;

CREATE TABLE due_diligence_cases (
    session_id uuid PRIMARY KEY REFERENCES chat_sessions(session_id) ON DELETE CASCADE,
    user_id uuid NOT NULL REFERENCES users(user_id),
    client_request_id uuid NOT NULL,
    create_input jsonb NOT NULL,
    company_name text NOT NULL,
    amount_wan numeric(6, 2),
    loan_type text,
    template_code text CHECK (template_code IN ('template2', 'puhui', 'template3')),
    revision bigint NOT NULL DEFAULT 0 CHECK (revision >= 0),
    phase text NOT NULL DEFAULT 'collecting' CHECK (
        phase IN ('collecting', 'processing', 'review', 'generated', 'archived')
    ),
    active_run_id uuid REFERENCES runs(run_id) ON DELETE SET NULL,
    result jsonb NOT NULL DEFAULT '{}',
    UNIQUE (user_id, client_request_id),
    CHECK (phase = 'archived' OR (amount_wan > 0 AND amount_wan <= 1000 AND template_code IS NOT NULL))
);

CREATE TABLE due_diligence_materials (
    session_id uuid NOT NULL REFERENCES due_diligence_cases(session_id) ON DELETE CASCADE,
    id uuid NOT NULL,
    file_name text NOT NULL,
    suffix text NOT NULL CHECK (suffix IN ('docx','jpg','pdf','xlsx')),
    size_bytes integer NOT NULL CHECK (size_bytes > 0 AND size_bytes <= 33554432),
    sha256 text NOT NULL CHECK (sha256 ~ '^[0-9a-f]{64}$'),
    type_id text,
    included boolean NOT NULL DEFAULT true,
    replaces_material_id uuid,
    status text NOT NULL DEFAULT 'pending' CHECK (
        status IN ('pending','processing','review','complete','failed')
    ),
    error text,
    evidence jsonb NOT NULL DEFAULT '[]',
    blocks jsonb NOT NULL DEFAULT '[]',
    created_at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (session_id, id),
    UNIQUE (session_id, sha256),
    FOREIGN KEY (session_id, replaces_material_id)
        REFERENCES due_diligence_materials(session_id, id) DEFERRABLE INITIALLY DEFERRED
);

CREATE TABLE due_diligence_runs (
    run_id uuid PRIMARY KEY REFERENCES runs(run_id) ON DELETE CASCADE,
    session_id uuid NOT NULL REFERENCES due_diligence_cases(session_id) ON DELETE CASCADE,
    revision bigint NOT NULL,
    previous_phase text NOT NULL,
    request jsonb NOT NULL,
    material_ids uuid[] NOT NULL
);

CREATE TABLE due_diligence_reports (
    session_id uuid NOT NULL REFERENCES due_diligence_cases(session_id) ON DELETE CASCADE,
    version integer NOT NULL CHECK (version > 0),
    client_request_id uuid NOT NULL,
    request jsonb NOT NULL,
    snapshot jsonb NOT NULL,
    storage_id uuid NOT NULL,
    created_at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (session_id, version),
    UNIQUE (session_id, client_request_id)
);

INSERT INTO due_diligence_cases (session_id, user_id, client_request_id, create_input, company_name, phase)
SELECT session_id, user_id, session_id, '{}', title, 'archived'
FROM chat_sessions WHERE agent_id = 'due_diligence';

ALTER TABLE chat_schema_version DROP CONSTRAINT chat_schema_version_version_check;
UPDATE chat_schema_version SET version = 6 WHERE singleton;
ALTER TABLE chat_schema_version ADD CONSTRAINT chat_schema_version_version_check CHECK (version = 6);
