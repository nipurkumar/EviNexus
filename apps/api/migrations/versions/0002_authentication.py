"""Install the fixed authorization catalog and authentication grants."""

from alembic import op

revision = "0002_authentication"
down_revision = "0001_foundation"
branch_labels = None
depends_on = None

CASE_GRANTS = {
    "INVESTIGATOR": (
        "case.read",
        "case.manage",
        "membership.manage",
        "evidence.read",
        "evidence.download",
        "analysis.read",
        "integrity.read",
        "integrity.verify",
        "report.publish",
        "report.read",
        "custody.read",
        "audit.read",
    ),
    "FORENSIC_ANALYST": (
        "case.read",
        "evidence.read",
        "evidence.download",
        "analysis.read",
        "analysis.run",
        "integrity.read",
        "report.read",
    ),
    "EVIDENCE_CUSTODIAN": (
        "case.read",
        "evidence.read",
        "evidence.acquire",
        "evidence.download",
        "integrity.read",
        "integrity.verify",
        "custody.read",
        "custody.transfer",
        "quarantine.review",
        "retention.manage",
        "case.archive.request",
    ),
    "AUDITOR": (
        "case.read",
        "evidence.read",
        "integrity.read",
        "integrity.verify",
        "quarantine.approve",
        "report.read",
        "custody.read",
        "audit.read",
        "retention.read",
        "case.archive.approve",
    ),
}
ADMIN_GRANTS = ("account.manage", "eligibility.manage", "settings.manage")


def upgrade() -> None:
    for role, codes in {**CASE_GRANTS, "ADMINISTRATOR": ADMIN_GRANTS}.items():
        scope = "GLOBAL" if role == "ADMINISTRATOR" else "CASE"
        for code in codes:
            op.execute(
                f"INSERT INTO permissions VALUES ('{code}', '{scope}') ON CONFLICT DO NOTHING"
            )
            op.execute(
                "INSERT INTO role_permissions (role_code, permission_code, scope) "
                f"VALUES ('{role}', '{code}', '{scope}')"
            )
    op.execute(
        "GRANT SELECT ON users, sessions, account_tokens, user_role_eligibilities, "
        "case_memberships, role_permissions TO evi_runtime"
    )
    op.execute("GRANT UPDATE (password_hash, status, row_version) ON users TO evi_runtime")
    op.execute("GRANT INSERT ON sessions, account_tokens TO evi_runtime")
    op.execute("GRANT UPDATE (last_seen_at, revoked_at) ON sessions TO evi_runtime")
    op.execute("GRANT UPDATE (consumed_at, revoked_at) ON account_tokens TO evi_runtime")


def downgrade() -> None:
    op.execute("REVOKE UPDATE (consumed_at, revoked_at) ON account_tokens FROM evi_runtime")
    op.execute("REVOKE UPDATE (last_seen_at, revoked_at) ON sessions FROM evi_runtime")
    op.execute("REVOKE INSERT ON sessions, account_tokens FROM evi_runtime")
    op.execute("REVOKE UPDATE (password_hash, status, row_version) ON users FROM evi_runtime")
    op.execute(
        "REVOKE SELECT ON users, sessions, account_tokens, user_role_eligibilities, "
        "case_memberships, role_permissions FROM evi_runtime"
    )
    for role, codes in {**CASE_GRANTS, "ADMINISTRATOR": ADMIN_GRANTS}.items():
        for code in codes:
            op.execute(
                f"DELETE FROM role_permissions WHERE role_code = '{role}' "
                f"AND permission_code = '{code}'"
            )
    for code in sorted(
        {code for codes in CASE_GRANTS.values() for code in codes} | set(ADMIN_GRANTS)
    ):
        op.execute(f"DELETE FROM permissions WHERE code = '{code}'")
