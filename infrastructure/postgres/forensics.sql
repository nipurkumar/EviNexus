-- Run after migration 0006 as a database operator. Attach separate login roles to these groups.
BEGIN;
DO $$
BEGIN
    IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname = 'evi_forensic_worker') THEN
        CREATE ROLE evi_forensic_worker NOLOGIN;
    END IF;
    IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname = 'evi_forensic_relay') THEN
        CREATE ROLE evi_forensic_relay NOLOGIN;
    END IF;
END $$;
GRANT CONNECT ON DATABASE evinexus TO evi_forensic_worker, evi_forensic_relay;
GRANT USAGE ON SCHEMA public TO evi_forensic_worker, evi_forensic_relay;

GRANT SELECT (id, kind, state, available_at) ON public.operational_jobs TO evi_forensic_relay;
GRANT UPDATE (available_at) ON public.operational_jobs TO evi_forensic_relay;

GRANT SELECT ON public.operational_jobs, public.evidence, public.evidence_objects,
    public.evidence_publications, public.evidence_incidents, public.cases, public.case_memberships,
    public.user_role_eligibilities, public.role_permissions TO evi_forensic_worker;
GRANT SELECT (id, status) ON public.users TO evi_forensic_worker;
GRANT SELECT (id, filename, declared_mime_type) ON public.acquisition_facts TO evi_forensic_worker;
GRANT UPDATE (state, attempts, available_at, lease_until, fence, finished_at, failure_code,
    analysis_diagnostics, retry_after_at) ON public.operational_jobs TO evi_forensic_worker;
GRANT INSERT ON public.findings, public.derived_artifacts, public.evidence_incidents TO evi_forensic_worker;
GRANT UPDATE (state, row_version) ON public.evidence TO evi_forensic_worker;
GRANT UPDATE (closed_at) ON public.evidence_incidents TO evi_forensic_worker;
GRANT EXECUTE ON FUNCTION public.lock_analysis_scope(uuid) TO evi_forensic_worker;
GRANT EXECUTE ON FUNCTION public.lock_event_stream(text, uuid) TO evi_forensic_worker;
GRANT EXECUTE ON FUNCTION public.append_ledger_event(uuid,uuid,text,timestamptz,uuid,uuid,bytea) TO evi_forensic_worker;
COMMIT;
