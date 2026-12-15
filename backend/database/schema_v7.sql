CREATE TABLE users (
    user_id uuid PRIMARY KEY,
    username text NOT NULL UNIQUE CHECK (username ~ '^[a-z][a-z0-9_]{2,31}$'),
    display_name text NOT NULL CHECK (char_length(display_name) BETWEEN 1 AND 50),
    password_hash text NOT NULL CHECK (password_hash <> ''),
    status text NOT NULL CHECK (status IN ('active','disabled')),
    must_change_password boolean NOT NULL,
    avatar_path text,
    email text,
    gender text,
    birthday date,
    phone_number text,
    address text,
    bio text,
    created_at timestamptz NOT NULL DEFAULT now(),
    updated_at timestamptz NOT NULL DEFAULT now(),
    CONSTRAINT users_builtin_admin_active CHECK (username <> 'admin' OR status = 'active'),
    CONSTRAINT users_profile_avatar_path_check CHECK (avatar_path IS NULL OR char_length(btrim(avatar_path)) > 0),
    CONSTRAINT users_profile_email_length_check CHECK (email IS NULL OR char_length(email) BETWEEN 1 AND 254),
    CONSTRAINT users_profile_gender_check CHECK (gender IS NULL OR gender IN ('male','female','other','undisclosed')),
    CONSTRAINT users_profile_phone_length_check CHECK (phone_number IS NULL OR char_length(phone_number) BETWEEN 1 AND 32),
    CONSTRAINT users_profile_address_length_check CHECK (address IS NULL OR char_length(address) BETWEEN 1 AND 500),
    CONSTRAINT users_profile_bio_length_check CHECK (bio IS NULL OR char_length(bio) BETWEEN 1 AND 200)
);
CREATE INDEX users_list ON users(created_at DESC,user_id DESC);
CREATE TABLE auth_sessions (
    auth_session_id uuid PRIMARY KEY,
    user_id uuid NOT NULL REFERENCES users(user_id),
    token_hash bytea NOT NULL UNIQUE CHECK (octet_length(token_hash) = 32),
    csrf_token text NOT NULL CHECK (csrf_token <> ''),
    created_at timestamptz NOT NULL DEFAULT now(),
    expires_at timestamptz NOT NULL,
    revoked_at timestamptz,
    CHECK (expires_at > created_at),
    CHECK (revoked_at IS NULL OR revoked_at >= created_at)
);
CREATE INDEX auth_sessions_user ON auth_sessions(user_id);
CREATE INDEX auth_sessions_expiry ON auth_sessions(expires_at);

CREATE TABLE agents (
    agent_id text PRIMARY KEY,
    name text NOT NULL,
    description text NOT NULL,
    enabled boolean NOT NULL DEFAULT true,
    created_at timestamptz NOT NULL DEFAULT now(),
    updated_at timestamptz NOT NULL DEFAULT now()
);
INSERT INTO agents(agent_id,name,description) VALUES
    ('conversation_assistant','会话助手','讨论问题、起草文字、整理材料。围绕上下文连续交流，让思路逐渐清楚。'),
    ('institution_review','制度审核','上传制度草稿，选择标准或知识库。查看条款问题、相关依据与完整报告。'),
    ('due_diligence','尽职调查助手','通过会话核对公开或合成资料，生成带证据定位的尽调初筛底稿。'),
    ('anti_money_laundering','反洗钱报告助手','核对交易流水及尽调材料，研判洗钱嫌疑并支持人工复核');

CREATE TABLE chat_sessions (
    session_id uuid PRIMARY KEY,
    user_id uuid NOT NULL REFERENCES users(user_id),
    agent_id text NOT NULL REFERENCES agents (agent_id),
    title text NOT NULL,
    last_sequence bigint NOT NULL DEFAULT 0 CHECK (last_sequence >= 0),
    memory_checkpoint_id text CHECK (memory_checkpoint_id IS NULL OR memory_checkpoint_id <> ''),
    created_at timestamptz NOT NULL DEFAULT now(),
    updated_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX chat_sessions_list ON chat_sessions (user_id, agent_id, updated_at DESC, session_id DESC);

CREATE TABLE runs (
    run_id uuid PRIMARY KEY,
    session_id uuid NOT NULL REFERENCES chat_sessions (session_id),
    client_message_id varchar(128) NOT NULL,
    model_id varchar(64) CHECK (model_id <> ''),
    status text NOT NULL CHECK (status IN ('queued','running','succeeded','failed','cancelled')),
    error_code text,
    error_message text,
    created_at timestamptz NOT NULL DEFAULT now(),
    started_at timestamptz,
    finished_at timestamptz,
    UNIQUE (session_id, run_id),
    UNIQUE (session_id, client_message_id),
    CHECK ((status IN ('succeeded','failed','cancelled')) = (finished_at IS NOT NULL))
);
CREATE UNIQUE INDEX session_one_active_run ON runs (session_id)
    WHERE status IN ('queued','running');

CREATE TABLE messages (
    message_id uuid PRIMARY KEY,
    session_id uuid NOT NULL REFERENCES chat_sessions (session_id),
    run_id uuid NOT NULL,
    sequence bigint NOT NULL CHECK (sequence > 0),
    role text NOT NULL CHECK (role IN ('user','assistant')),
    content text NOT NULL,
    created_at timestamptz NOT NULL DEFAULT now(),
    UNIQUE (session_id, message_id),
    UNIQUE (session_id, sequence),
    UNIQUE (run_id, role),
    FOREIGN KEY (session_id, run_id) REFERENCES runs (session_id, run_id)
);

CREATE TABLE files (
    file_id uuid PRIMARY KEY,
    session_id uuid NOT NULL REFERENCES chat_sessions (session_id),
    original_name text NOT NULL,
    source_path text NOT NULL UNIQUE CHECK (source_path <> ''),
    content_path text NOT NULL UNIQUE CHECK (content_path <> ''),
    size_bytes bigint NOT NULL CHECK (size_bytes > 0),
    content_chars integer NOT NULL CHECK (content_chars >= 0),
    created_at timestamptz NOT NULL DEFAULT now(),
    UNIQUE (session_id, file_id)
);
CREATE INDEX files_list ON files (session_id, created_at, file_id);

CREATE TABLE message_files (
    session_id uuid NOT NULL,
    message_id uuid NOT NULL,
    file_id uuid NOT NULL,
    position integer NOT NULL CHECK (position >= 0),
    PRIMARY KEY (message_id, file_id),
    UNIQUE (message_id, position),
    FOREIGN KEY (session_id, message_id) REFERENCES messages (session_id, message_id),
    FOREIGN KEY (session_id, file_id) REFERENCES files (session_id, file_id)
);
CREATE INDEX file_references ON message_files (file_id);

CREATE TABLE agent_calls (
    call_id uuid PRIMARY KEY,
    message_id uuid NOT NULL UNIQUE REFERENCES messages (message_id),
    agent_id text NOT NULL REFERENCES agents (agent_id),
    agent_name text NOT NULL,
    invocation_id text NOT NULL,
    output_type text NOT NULL CHECK (output_type IN ('markdown','text','json')),
    output text NOT NULL
);

CREATE TABLE chat_schema_version (
    singleton boolean PRIMARY KEY CHECK (singleton),
    version integer NOT NULL CHECK (version = 7)
);
INSERT INTO chat_schema_version VALUES (true, 7);

-- 开发/测试默认账号：admin / 123456，密码以 Argon2id 哈希保存。
INSERT INTO users (
    user_id, username, display_name, password_hash, status, must_change_password
) VALUES (
    gen_random_uuid(), 'admin', '管理员',
    '$argon2id$v=19$m=65536,t=3,p=4$fj7MWjmNrASgE4ND/P6zHQ$1JMks/gT+sruRk1gEP+8f9/wv5gscrYS4YlPy+CVT5Q',
    'active', false
);

CREATE TABLE roles (
    role_id text PRIMARY KEY,
    name text NOT NULL UNIQUE CHECK (length(btrim(name)) BETWEEN 1 AND 80),
    protected boolean NOT NULL DEFAULT false
);
INSERT INTO roles (role_id, name, protected) VALUES
    ('system_admin', '系统管理员', true),
    ('operator', '运营', true),
    ('auditor', '审计', true);

CREATE TABLE role_permissions (
    role_id text NOT NULL REFERENCES roles(role_id),
    permission text NOT NULL CHECK (permission IN (
        'monitoring.read', 'agents.read', 'agents.manage', 'users.read', 'users.manage',
        'sync.read', 'sync.manage', 'roles.manage', 'audit.read'
    )),
    PRIMARY KEY (role_id, permission),
    CHECK (permission <> 'roles.manage' OR role_id = 'system_admin')
);
INSERT INTO role_permissions (role_id, permission)
SELECT 'system_admin', unnest(ARRAY[
    'monitoring.read', 'agents.read', 'agents.manage', 'users.read', 'users.manage',
    'sync.read', 'sync.manage', 'roles.manage', 'audit.read'
]);
INSERT INTO role_permissions (role_id, permission) VALUES
    ('operator', 'monitoring.read'), ('operator', 'agents.read'), ('operator', 'agents.manage'),
    ('auditor', 'monitoring.read'), ('auditor', 'audit.read');

CREATE TABLE user_roles (
    user_id uuid NOT NULL REFERENCES users(user_id),
    role_id text NOT NULL REFERENCES roles(role_id),
    PRIMARY KEY (user_id, role_id)
);
CREATE INDEX user_roles_role ON user_roles (role_id, user_id);
INSERT INTO user_roles (user_id, role_id)
SELECT user_id, 'system_admin' FROM users WHERE username = 'admin';

CREATE TABLE admin_audit_events (
    event_id uuid PRIMARY KEY,
    occurred_at timestamptz NOT NULL DEFAULT clock_timestamp(),
    actor_user_id uuid NOT NULL REFERENCES users(user_id),
    action text NOT NULL,
    target_type text NOT NULL,
    target_id text NOT NULL,
    request_id text NOT NULL,
    changes jsonb NOT NULL DEFAULT '{}' CHECK (jsonb_typeof(changes) = 'object')
);
CREATE INDEX admin_audit_events_page ON admin_audit_events (occurred_at DESC, event_id DESC);
CREATE INDEX admin_audit_events_actor ON admin_audit_events (actor_user_id, occurred_at DESC);
CREATE INDEX admin_audit_events_target ON admin_audit_events (target_type, target_id, occurred_at DESC);

CREATE TABLE agent_invocations (
    invocation_id uuid PRIMARY KEY,
    parent_invocation_id uuid,
    session_id uuid REFERENCES chat_sessions(session_id) ON DELETE CASCADE,
    run_id uuid,
    request_id text,
    trace_id text,
    agent_id text NOT NULL,
    model_id text,
    entry text NOT NULL CHECK (entry IN ('conversation', 'review', 'child')),
    status text NOT NULL CHECK (status IN ('running', 'succeeded', 'failed', 'cancelled', 'interrupted')),
    error_code text,
    started_at timestamptz NOT NULL,
    finished_at timestamptz,
    CHECK ((status = 'running') = (finished_at IS NULL))
);
CREATE INDEX invocation_page ON agent_invocations (started_at DESC, invocation_id DESC);
CREATE INDEX invocation_agent ON agent_invocations (agent_id, started_at DESC);
CREATE INDEX invocation_request ON agent_invocations (request_id);
CREATE INDEX invocation_session ON agent_invocations (session_id);
CREATE INDEX invocation_run ON agent_invocations (run_id);
CREATE INDEX invocation_parent ON agent_invocations (parent_invocation_id);

CREATE TABLE directory_identities (
    source_key text NOT NULL,
    external_id text NOT NULL,
    user_id uuid NOT NULL REFERENCES users(user_id),
    PRIMARY KEY (source_key, external_id),
    UNIQUE (user_id)
);

CREATE TABLE directory_sync_batches (
    batch_id uuid PRIMARY KEY,
    source_key text NOT NULL,
    created_by uuid NOT NULL REFERENCES users(user_id),
    status text NOT NULL CHECK (status IN ('preview', 'failed', 'applied')),
    snapshot_digest text,
    counts jsonb NOT NULL CHECK (jsonb_typeof(counts) = 'object'),
    error_code text,
    applied_by uuid REFERENCES users(user_id),
    applied_at timestamptz,
    apply_digest text,
    created_at timestamptz NOT NULL DEFAULT clock_timestamp(),
    CHECK ((status = 'applied') = (applied_at IS NOT NULL)),
    CHECK ((status = 'applied') = (apply_digest IS NOT NULL))
);
CREATE INDEX directory_sync_batches_page ON directory_sync_batches (created_at DESC, batch_id DESC);

CREATE TABLE directory_sync_items (
    item_id uuid PRIMARY KEY,
    batch_id uuid NOT NULL REFERENCES directory_sync_batches(batch_id),
    external_id text NOT NULL,
    action text NOT NULL CHECK (action IN ('create', 'update', 'disable', 'conflict', 'missing')),
    username text,
    display_name text,
    email text,
    person_status text CHECK (person_status IN ('active', 'departed')),
    user_id uuid REFERENCES users(user_id),
    expected_updated_at timestamptz,
    candidates jsonb NOT NULL DEFAULT '[]' CHECK (jsonb_typeof(candidates) = 'array'),
    applied boolean NOT NULL DEFAULT false,
    UNIQUE (batch_id, external_id)
);
CREATE INDEX directory_sync_items_page ON directory_sync_items (batch_id, item_id);

CREATE TABLE due_diligence_cases (
    session_id uuid PRIMARY KEY REFERENCES chat_sessions(session_id) ON DELETE CASCADE,
    user_id uuid NOT NULL REFERENCES users(user_id),
    client_request_id uuid NOT NULL,
    create_input jsonb NOT NULL,
    company_name text NOT NULL,
    amount_wan numeric(6, 2),
    loan_type text,
    template_code text CHECK (template_code IN ('template1', 'template2', 'template3')),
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
    type_manual boolean NOT NULL DEFAULT false,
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

CREATE TABLE due_diligence_details (
    session_id uuid NOT NULL REFERENCES due_diligence_cases(session_id) ON DELETE CASCADE,
    kind text NOT NULL CHECK (kind IN ('transactions','invoices')),
    ordinal integer NOT NULL CHECK (ordinal >= 0),
    detail jsonb NOT NULL CHECK (jsonb_typeof(detail) = 'object'),
    PRIMARY KEY (session_id, kind, ordinal)
);
