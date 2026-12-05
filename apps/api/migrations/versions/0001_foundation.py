"""Create the identity and scoped case foundation."""

import sqlalchemy as sa
from alembic import op

revision = "0001_foundation"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "permissions",
        sa.Column("code", sa.String(length=64), nullable=False),
        sa.Column("scope", sa.String(length=8), nullable=False),
        sa.CheckConstraint("scope IN ('GLOBAL','CASE')", name=op.f("ck_permissions_scope")),
        sa.PrimaryKeyConstraint("code", name=op.f("pk_permissions")),
        sa.UniqueConstraint("code", "scope", name=op.f("uq_permissions_code")),
    )
    op.create_table(
        "roles",
        sa.Column("code", sa.String(length=32), nullable=False),
        sa.Column("scope", sa.String(length=8), nullable=False),
        sa.CheckConstraint(
            "(code = 'ADMINISTRATOR' AND scope = 'GLOBAL') OR (code IN ('INVESTIGATOR','FORENSIC_ANALYST','EVIDENCE_CUSTODIAN','AUDITOR') AND scope = 'CASE')",
            name=op.f("ck_roles_catalog_scope"),
        ),
        sa.PrimaryKeyConstraint("code", name=op.f("pk_roles")),
        sa.UniqueConstraint("code", "scope", name=op.f("uq_roles_code")),
    )
    op.create_table(
        "users",
        sa.Column("email", sa.String(length=254), nullable=False),
        sa.Column("password_hash", sa.Text(), nullable=True),
        sa.Column("status", sa.String(length=16), server_default="INVITED", nullable=False),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("row_version", sa.BigInteger(), server_default=sa.text("1"), nullable=False),
        sa.CheckConstraint(
            "(status <> 'INVITED' OR password_hash IS NULL) AND (status <> 'ACTIVE' OR password_hash IS NOT NULL)",
            name=op.f("ck_users_password_state"),
        ),
        sa.CheckConstraint(
            "status IN ('INVITED','ACTIVE','DISABLED')", name=op.f("ck_users_status")
        ),
        sa.CheckConstraint(
            "email = lower(btrim(email)) AND char_length(email) BETWEEN 1 AND 254",
            name=op.f("ck_users_normalized_email"),
        ),
        sa.CheckConstraint("row_version > 0", name=op.f("ck_users_version")),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_users")),
        sa.UniqueConstraint("email", name=op.f("uq_users_email")),
    )
    op.create_table(
        "account_tokens",
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("secret_digest", sa.LargeBinary(length=32), nullable=False),
        sa.Column("purpose", sa.String(length=8), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("consumed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("revoked_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint("purpose IN ('INVITE','RESET')", name=op.f("ck_account_tokens_purpose")),
        sa.CheckConstraint(
            "expires_at > created_at AND (consumed_at IS NULL OR (consumed_at >= created_at AND consumed_at < expires_at)) AND (revoked_at IS NULL OR revoked_at >= created_at) AND (revoked_at IS NULL OR consumed_at IS NULL)",
            name=op.f("ck_account_tokens_times"),
        ),
        sa.CheckConstraint(
            "octet_length(secret_digest) = 32", name=op.f("ck_account_tokens_digest_length")
        ),
        sa.ForeignKeyConstraint(
            ["user_id"], ["users.id"], name=op.f("fk_account_tokens_user_id_users")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_account_tokens")),
        sa.UniqueConstraint("secret_digest", name=op.f("uq_account_tokens_secret_digest")),
    )
    op.create_index(
        "ix_account_tokens_user_purpose_expiry",
        "account_tokens",
        ["user_id", "purpose", "expires_at"],
        unique=False,
    )
    op.create_index(
        "uq_pending_account_token",
        "account_tokens",
        ["user_id", "purpose"],
        unique=True,
        postgresql_where=sa.text("consumed_at IS NULL AND revoked_at IS NULL"),
    )
    op.create_table(
        "investigation_creation_grants",
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("issued_by", sa.Uuid(), nullable=False),
        sa.Column(
            "issued_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False
        ),
        sa.Column("revoked_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.CheckConstraint(
            "revoked_at IS NULL OR revoked_at >= issued_at",
            name=op.f("ck_investigation_creation_grants_revocation_time"),
        ),
        sa.ForeignKeyConstraint(
            ["issued_by"],
            ["users.id"],
            name=op.f("fk_investigation_creation_grants_issued_by_users"),
        ),
        sa.ForeignKeyConstraint(
            ["user_id"], ["users.id"], name=op.f("fk_investigation_creation_grants_user_id_users")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_investigation_creation_grants")),
    )
    op.create_index(
        op.f("ix_investigation_creation_grants_issued_by"),
        "investigation_creation_grants",
        ["issued_by"],
        unique=False,
    )
    op.create_index(
        op.f("ix_investigation_creation_grants_user_id"),
        "investigation_creation_grants",
        ["user_id"],
        unique=False,
    )
    op.create_index(
        "uq_active_investigation_grant",
        "investigation_creation_grants",
        ["user_id"],
        unique=True,
        postgresql_where=sa.text("revoked_at IS NULL"),
    )
    op.create_table(
        "investigations",
        sa.Column("owner_id", sa.Uuid(), nullable=False),
        sa.Column("title", sa.String(length=200), nullable=False),
        sa.Column("description", sa.String(length=4000), nullable=True),
        sa.Column("state", sa.String(length=12), server_default="OPEN", nullable=False),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("row_version", sa.BigInteger(), server_default=sa.text("1"), nullable=False),
        sa.CheckConstraint(
            "state IN ('OPEN','CLOSED','ARCHIVED')", name=op.f("ck_investigations_state")
        ),
        sa.CheckConstraint(
            "row_version > 0 AND char_length(btrim(title)) > 0",
            name=op.f("ck_investigations_record"),
        ),
        sa.ForeignKeyConstraint(
            ["owner_id"], ["users.id"], name=op.f("fk_investigations_owner_id_users")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_investigations")),
    )
    op.create_index(
        "ix_investigations_owner_time",
        "investigations",
        ["owner_id", "created_at", "id"],
        unique=False,
    )
    op.create_index(
        "ix_investigations_state_time",
        "investigations",
        ["state", "created_at", "id"],
        unique=False,
    )
    op.create_table(
        "role_permissions",
        sa.Column("role_code", sa.String(length=32), nullable=False),
        sa.Column("permission_code", sa.String(length=64), nullable=False),
        sa.Column("scope", sa.String(length=8), nullable=False),
        sa.ForeignKeyConstraint(
            ["permission_code", "scope"],
            ["permissions.code", "permissions.scope"],
            name=op.f("fk_role_permissions_permission_code_permissions"),
        ),
        sa.ForeignKeyConstraint(
            ["role_code", "scope"],
            ["roles.code", "roles.scope"],
            name=op.f("fk_role_permissions_role_code_roles"),
        ),
        sa.PrimaryKeyConstraint("role_code", "permission_code", name=op.f("pk_role_permissions")),
    )
    op.create_index(
        op.f("ix_role_permissions_permission_code"),
        "role_permissions",
        ["permission_code"],
        unique=False,
    )
    op.create_table(
        "sessions",
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("token_digest", sa.LargeBinary(length=32), nullable=False),
        sa.Column("csrf_digest", sa.LargeBinary(length=32), nullable=False),
        sa.Column("authenticated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("last_seen_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("absolute_expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("revoked_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "created_at <= authenticated_at AND authenticated_at <= last_seen_at AND last_seen_at < absolute_expires_at AND (revoked_at IS NULL OR revoked_at >= created_at)",
            name=op.f("ck_sessions_times"),
        ),
        sa.CheckConstraint(
            "octet_length(csrf_digest) = 32", name=op.f("ck_sessions_csrf_digest_length")
        ),
        sa.CheckConstraint(
            "octet_length(token_digest) = 32", name=op.f("ck_sessions_token_digest_length")
        ),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], name=op.f("fk_sessions_user_id_users")),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_sessions")),
        sa.UniqueConstraint("token_digest", name=op.f("uq_sessions_token_digest")),
    )
    op.create_index(
        "ix_live_sessions_user",
        "sessions",
        ["user_id"],
        unique=False,
        postgresql_where=sa.text("revoked_at IS NULL"),
    )
    op.create_index(op.f("ix_sessions_user_id"), "sessions", ["user_id"], unique=False)
    op.create_table(
        "user_role_eligibilities",
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("role_code", sa.String(length=32), nullable=False),
        sa.Column(
            "granted_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("granted_by", sa.Uuid(), nullable=True),
        sa.Column("revoked_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("revoked_by", sa.Uuid(), nullable=True),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.CheckConstraint(
            "(revoked_at IS NULL) = (revoked_by IS NULL)",
            name=op.f("ck_user_role_eligibilities_revocation_actor"),
        ),
        sa.CheckConstraint(
            "revoked_at IS NULL OR revoked_at >= granted_at",
            name=op.f("ck_user_role_eligibilities_revocation_time"),
        ),
        sa.ForeignKeyConstraint(
            ["granted_by"], ["users.id"], name=op.f("fk_user_role_eligibilities_granted_by_users")
        ),
        sa.ForeignKeyConstraint(
            ["revoked_by"], ["users.id"], name=op.f("fk_user_role_eligibilities_revoked_by_users")
        ),
        sa.ForeignKeyConstraint(
            ["role_code"], ["roles.code"], name=op.f("fk_user_role_eligibilities_role_code_roles")
        ),
        sa.ForeignKeyConstraint(
            ["user_id"], ["users.id"], name=op.f("fk_user_role_eligibilities_user_id_users")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_user_role_eligibilities")),
    )
    op.create_index(
        op.f("ix_user_role_eligibilities_granted_by"),
        "user_role_eligibilities",
        ["granted_by"],
        unique=False,
    )
    op.create_index(
        op.f("ix_user_role_eligibilities_revoked_by"),
        "user_role_eligibilities",
        ["revoked_by"],
        unique=False,
    )
    op.create_index(
        op.f("ix_user_role_eligibilities_role_code"),
        "user_role_eligibilities",
        ["role_code"],
        unique=False,
    )
    op.create_index(
        op.f("ix_user_role_eligibilities_user_id"),
        "user_role_eligibilities",
        ["user_id"],
        unique=False,
    )
    op.create_index(
        "uq_active_eligibility",
        "user_role_eligibilities",
        ["user_id", "role_code"],
        unique=True,
        postgresql_where=sa.text("revoked_at IS NULL"),
    )
    op.create_table(
        "cases",
        sa.Column("investigation_id", sa.Uuid(), nullable=False),
        sa.Column("title", sa.String(length=200), nullable=False),
        sa.Column("description", sa.String(length=4000), nullable=True),
        sa.Column("state", sa.String(length=12), server_default="OPEN", nullable=False),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("row_version", sa.BigInteger(), server_default=sa.text("1"), nullable=False),
        sa.CheckConstraint("state IN ('OPEN','CLOSED','ARCHIVED')", name=op.f("ck_cases_state")),
        sa.CheckConstraint(
            "row_version > 0 AND char_length(btrim(title)) > 0", name=op.f("ck_cases_record")
        ),
        sa.ForeignKeyConstraint(
            ["investigation_id"],
            ["investigations.id"],
            name=op.f("fk_cases_investigation_id_investigations"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_cases")),
    )
    op.create_index(
        "ix_cases_investigation_time",
        "cases",
        ["investigation_id", "created_at", "id"],
        unique=False,
    )
    op.create_index("ix_cases_state_time", "cases", ["state", "created_at", "id"], unique=False)
    op.create_table(
        "case_memberships",
        sa.Column("case_id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("role_code", sa.String(length=32), nullable=False),
        sa.Column("role_scope", sa.String(length=8), server_default="CASE", nullable=False),
        sa.Column(
            "granted_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("granted_by", sa.Uuid(), nullable=False),
        sa.Column("revoked_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("revoked_by", sa.Uuid(), nullable=True),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.CheckConstraint("role_scope = 'CASE'", name=op.f("ck_case_memberships_case_role")),
        sa.CheckConstraint(
            "(revoked_at IS NULL) = (revoked_by IS NULL)",
            name=op.f("ck_case_memberships_revocation_actor"),
        ),
        sa.CheckConstraint(
            "revoked_at IS NULL OR revoked_at >= granted_at",
            name=op.f("ck_case_memberships_revocation_time"),
        ),
        sa.ForeignKeyConstraint(
            ["case_id"], ["cases.id"], name=op.f("fk_case_memberships_case_id_cases")
        ),
        sa.ForeignKeyConstraint(
            ["granted_by"], ["users.id"], name=op.f("fk_case_memberships_granted_by_users")
        ),
        sa.ForeignKeyConstraint(
            ["revoked_by"], ["users.id"], name=op.f("fk_case_memberships_revoked_by_users")
        ),
        sa.ForeignKeyConstraint(
            ["role_code", "role_scope"],
            ["roles.code", "roles.scope"],
            name=op.f("fk_case_memberships_role_code_roles"),
        ),
        sa.ForeignKeyConstraint(
            ["user_id"], ["users.id"], name=op.f("fk_case_memberships_user_id_users")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_case_memberships")),
    )
    op.create_index(
        "ix_active_membership_user_case",
        "case_memberships",
        ["user_id", "case_id"],
        unique=False,
        postgresql_where=sa.text("revoked_at IS NULL"),
    )
    op.create_index(
        op.f("ix_case_memberships_case_id"), "case_memberships", ["case_id"], unique=False
    )
    op.create_index(
        op.f("ix_case_memberships_granted_by"), "case_memberships", ["granted_by"], unique=False
    )
    op.create_index(
        op.f("ix_case_memberships_revoked_by"), "case_memberships", ["revoked_by"], unique=False
    )
    op.create_index(
        op.f("ix_case_memberships_role_code"), "case_memberships", ["role_code"], unique=False
    )
    op.create_index(
        op.f("ix_case_memberships_user_id"), "case_memberships", ["user_id"], unique=False
    )
    op.create_index(
        "uq_active_membership",
        "case_memberships",
        ["case_id", "user_id"],
        unique=True,
        postgresql_where=sa.text("revoked_at IS NULL"),
    )
    roles = sa.table("roles", sa.column("code", sa.String()), sa.column("scope", sa.String()))
    op.bulk_insert(
        roles,
        [
            {"code": "ADMINISTRATOR", "scope": "GLOBAL"},
            {"code": "INVESTIGATOR", "scope": "CASE"},
            {"code": "FORENSIC_ANALYST", "scope": "CASE"},
            {"code": "EVIDENCE_CUSTODIAN", "scope": "CASE"},
            {"code": "AUDITOR", "scope": "CASE"},
        ],
    )
    op.execute("GRANT SELECT ON TABLE public.alembic_version TO evi_runtime")


def downgrade() -> None:
    op.drop_index(
        "uq_active_membership",
        table_name="case_memberships",
        postgresql_where=sa.text("revoked_at IS NULL"),
    )
    op.drop_index(op.f("ix_case_memberships_user_id"), table_name="case_memberships")
    op.drop_index(op.f("ix_case_memberships_role_code"), table_name="case_memberships")
    op.drop_index(op.f("ix_case_memberships_revoked_by"), table_name="case_memberships")
    op.drop_index(op.f("ix_case_memberships_granted_by"), table_name="case_memberships")
    op.drop_index(op.f("ix_case_memberships_case_id"), table_name="case_memberships")
    op.drop_index(
        "ix_active_membership_user_case",
        table_name="case_memberships",
        postgresql_where=sa.text("revoked_at IS NULL"),
    )
    op.drop_table("case_memberships")
    op.drop_index("ix_cases_state_time", table_name="cases")
    op.drop_index("ix_cases_investigation_time", table_name="cases")
    op.drop_table("cases")
    op.drop_index(
        "uq_active_eligibility",
        table_name="user_role_eligibilities",
        postgresql_where=sa.text("revoked_at IS NULL"),
    )
    op.drop_index(op.f("ix_user_role_eligibilities_user_id"), table_name="user_role_eligibilities")
    op.drop_index(
        op.f("ix_user_role_eligibilities_role_code"), table_name="user_role_eligibilities"
    )
    op.drop_index(
        op.f("ix_user_role_eligibilities_revoked_by"), table_name="user_role_eligibilities"
    )
    op.drop_index(
        op.f("ix_user_role_eligibilities_granted_by"), table_name="user_role_eligibilities"
    )
    op.drop_table("user_role_eligibilities")
    op.drop_index(op.f("ix_sessions_user_id"), table_name="sessions")
    op.drop_index(
        "ix_live_sessions_user",
        table_name="sessions",
        postgresql_where=sa.text("revoked_at IS NULL"),
    )
    op.drop_table("sessions")
    op.drop_index(op.f("ix_role_permissions_permission_code"), table_name="role_permissions")
    op.drop_table("role_permissions")
    op.drop_index("ix_investigations_state_time", table_name="investigations")
    op.drop_index("ix_investigations_owner_time", table_name="investigations")
    op.drop_table("investigations")
    op.drop_index(
        "uq_active_investigation_grant",
        table_name="investigation_creation_grants",
        postgresql_where=sa.text("revoked_at IS NULL"),
    )
    op.drop_index(
        op.f("ix_investigation_creation_grants_user_id"), table_name="investigation_creation_grants"
    )
    op.drop_index(
        op.f("ix_investigation_creation_grants_issued_by"),
        table_name="investigation_creation_grants",
    )
    op.drop_table("investigation_creation_grants")
    op.drop_index(
        "uq_pending_account_token",
        table_name="account_tokens",
        postgresql_where=sa.text("consumed_at IS NULL AND revoked_at IS NULL"),
    )
    op.drop_index("ix_account_tokens_user_purpose_expiry", table_name="account_tokens")
    op.drop_table("account_tokens")
    op.drop_table("users")
    op.drop_table("roles")
    op.drop_table("permissions")
