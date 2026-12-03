-- Apply through manage_users upgrade-admin-v5, with the application stopped.
-- The maintenance command supplies the transaction and exclusive database lock.
DO $$
BEGIN
    IF (SELECT version FROM chat_schema_version WHERE singleton) IS DISTINCT FROM 4 THEN
        RAISE EXCEPTION 'Expected AgentPlatform v4 schema';
    END IF;
    IF NOT EXISTS (SELECT FROM users WHERE username = 'admin' AND role = 'admin' AND status = 'active') THEN
        RAISE EXCEPTION 'Expected active built-in administrator';
    END IF;
END $$;

ALTER TABLE runs ADD COLUMN IF NOT EXISTS model_id varchar(64) CHECK (model_id <> '');
ALTER TABLE agents ADD COLUMN enabled boolean NOT NULL DEFAULT true;
INSERT INTO agents (agent_id, name, description) VALUES
    ('conversation_assistant','会话助手','讨论问题、起草文字、整理材料。围绕上下文连续交流，让思路逐渐清楚。'),
    ('institution_review','制度审核','上传制度草稿，选择标准或知识库。查看条款问题、相关依据与完整报告。'),
    ('due_diligence','尽职调查助手','通过会话核对公开或合成资料，围绕调查范围生成带证据定位的初筛底稿。'),
    ('anti_money_laundering','反洗钱报告助手','核对交易流水及尽调材料，研判洗钱嫌疑并支持人工复核')
ON CONFLICT (agent_id) DO NOTHING;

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

ALTER TABLE users DROP COLUMN role;
ALTER TABLE users ADD CONSTRAINT users_builtin_admin_active CHECK (username <> 'admin' OR status = 'active');

ALTER TABLE chat_schema_version DROP CONSTRAINT chat_schema_version_version_check;
UPDATE chat_schema_version SET version = 5 WHERE singleton;
ALTER TABLE chat_schema_version ADD CONSTRAINT chat_schema_version_version_check CHECK (version = 5);
