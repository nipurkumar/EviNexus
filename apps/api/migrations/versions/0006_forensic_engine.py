"""Bind analysis jobs to a forensic profile and isolate worker SQL access."""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0006_forensic_engine"
down_revision = "0005_processing_outputs"
branch_labels = None
depends_on = None

OLD_KINDS = "kind IN ('signature','mime','exif','pdf_metadata','duplicate')"
KINDS = "kind IN ('signature','mime','exif','pdf_metadata','duplicate','image_metadata','office_metadata')"


def upgrade() -> None:
    op.add_column("acquisition_facts", sa.Column("declared_mime_type", sa.String(127)))
    op.add_column("operational_jobs", sa.Column("analysis_config_sha256", sa.String(64)))
    op.add_column("operational_jobs", sa.Column("analysis_diagnostics", postgresql.JSONB()))
    op.add_column("operational_jobs", sa.Column("retry_after_at", sa.DateTime(timezone=True)))
    op.execute("""
        UPDATE public.operational_jobs
        SET analysis_config_sha256 = 'a8a849e2b887b2993a5649ea75d3436da61989f769e77634565b78d872b12b9c'
        WHERE kind = 'ANALYSIS' AND state IN ('QUEUED', 'RUNNING', 'RETRY_WAIT')
    """)
    op.drop_constraint(op.f("ck_findings_kind"), "findings", type_="check")
    op.create_check_constraint(op.f("ck_findings_kind"), "findings", KINDS)
    op.execute("ALTER TABLE public.operational_jobs ENABLE ROW LEVEL SECURITY")
    op.execute(
        "CREATE POLICY operational_api ON public.operational_jobs TO evi_runtime USING (true) WITH CHECK (true)"
    )
    # DAC grants in the operator script are the first boundary. RLS scopes every other
    # granted role to analysis even when a SQL writer omits a kind filter.
    op.execute(
        "CREATE POLICY operational_analysis ON public.operational_jobs USING (kind = 'ANALYSIS') WITH CHECK (kind = 'ANALYSIS')"
    )
    op.execute("""
        CREATE FUNCTION public.lock_analysis_scope(job uuid) RETURNS void
        LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $$
        DECLARE scope record;
        BEGIN
          SELECT j.requested_by, e.case_id, e.id AS evidence_id INTO scope
            FROM public.operational_jobs j JOIN public.evidence e ON e.id = j.evidence_id
            WHERE j.id = job AND j.kind = 'ANALYSIS';
          IF FOUND THEN
            PERFORM id FROM public.users WHERE id = scope.requested_by FOR UPDATE;
            PERFORM id FROM public.cases WHERE id = scope.case_id FOR UPDATE;
            PERFORM id FROM public.evidence WHERE id = scope.evidence_id FOR UPDATE;
          END IF;
        END $$;
        REVOKE ALL ON FUNCTION public.lock_analysis_scope(uuid) FROM PUBLIC;
    """)
    op.execute("""
        DO $$
        DECLARE definition text; changed text;
        BEGIN
          definition := pg_get_functiondef(
            'public.append_ledger_event(uuid,uuid,text,timestamptz,uuid,uuid,bytea)'::regprocedure
          );
          changed := replace(definition, '''ANALYSIS_REQUESTED'',''ANALYSIS_CANCELLED''',
                                         '''ANALYSIS_REQUESTED'',''ANALYSIS_CANCELLED'',''ANALYSIS_FINISHED''');
          IF changed = definition THEN RAISE EXCEPTION 'Analysis ledger policy anchor not found'; END IF;
          EXECUTE changed;
        END $$;
    """)


def downgrade() -> None:
    op.execute("DROP FUNCTION public.lock_analysis_scope(uuid)")
    op.execute("DROP POLICY operational_analysis ON public.operational_jobs")
    op.execute("DROP POLICY operational_api ON public.operational_jobs")
    op.execute("ALTER TABLE public.operational_jobs DISABLE ROW LEVEL SECURITY")
    op.drop_constraint(op.f("ck_findings_kind"), "findings", type_="check")
    # Retain existing findings. A downgrade with Phase 7 results fails rather than deleting them.
    op.create_check_constraint(op.f("ck_findings_kind"), "findings", OLD_KINDS)
    op.drop_column("operational_jobs", "retry_after_at")
    op.drop_column("operational_jobs", "analysis_diagnostics")
    op.drop_column("operational_jobs", "analysis_config_sha256")
    op.drop_column("acquisition_facts", "declared_mime_type")
