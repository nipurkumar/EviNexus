"use client";

import { useState, type FormEvent } from "react";
import Link from "next/link";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { z } from "zod";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Notice } from "@/components/ui/notice";
import { ApiError } from "@/lib/api-error";
import { fixtureActors } from "@/lib/fixtures/workspace";

import type { Data, Operations } from "@/lib/workspace-data";
import { useCaseAccess, useWorkbench } from "./data-provider";
import { Confirm, DataTable, RequestError, Result, Utc, TechnicalValue, label, useRequestKey } from "./shared";
import { AnalysisPanel } from "./analysis";

const reasonField = { required: true, maxLength: 1000 };
const formValues = (event: FormEvent<HTMLFormElement>) => {
  event.preventDefault();
  const body = new FormData(event.currentTarget);
  const password = event.currentTarget.elements.namedItem("password");
  if (password instanceof HTMLInputElement) password.value = "";
  return (name: string) => name === "password" ? String(body.get(name) ?? "") : String(body.get(name) ?? "").trim();
};

export function OperationsView({ view, caseId }: { view: string; caseId?: string }) {
  const { data, base } = useWorkbench();
  const ops = data.operations;
  if (view === "queue") return <Queue />;
  if (view === "audit" && caseId) return <Audit caseId={caseId} ops={ops} />;
  if (!ops) return <Notice tone="warning">This operation requires the live API and is unavailable in the synthetic workspace.</Notice>;
  if (view === "reports" && caseId) return <Reports key={caseId} caseId={caseId} ops={ops} />;
  if (view === "retention" && caseId) return <Retention key={caseId} caseId={caseId} ops={ops} />;
  if (view === "system-audit") return <Audit ops={ops} />;
  return <section className="workbench-block"><h1>Administration</h1>
    <nav className="record-tabs" aria-label="Administration sections">
      <Link href={`${base}/administration`}>Accounts</Link>
      <Link href={`${base}/system-audit`}>System audit</Link>
      {!base.startsWith("/demo/") && <Link href={`${base}/account`}>Session settings</Link>}
    </nav>
    <Users ops={ops} />
  </section>;
}

function Queue() {
  const { data } = useWorkbench();
  const [caseId, selectCase] = useState("");
  const [evidenceId, selectEvidence] = useState("");
  const cases = useQuery({ queryKey: ["queue-cases"], queryFn: ({ signal }) => data.cases({ limit: 50, signal }) });
  const items = useQuery({ queryKey: ["queue-evidence", caseId], enabled: !!caseId,
    queryFn: ({ signal }) => data.evidence(caseId, { limit: 50, signal }) });
  const item = items.isError ? undefined : items.data?.items.find((row) => row.case_id === caseId && row.id === evidenceId);
  return <section className="workbench-block"><h1>Processing queue</h1>
    <p>Choose a case and evidence item to see its jobs. Each selector shows up to 50 records.</p>
    <Result query={cases}><label className="case-select">Queue case<select className="input" value={caseId} onChange={(e) => { selectCase(e.target.value); selectEvidence(""); }}>
      <option value="">Select case</option>{cases.data?.items.map((row) => <option key={row.id} value={row.id}>{row.title}</option>)}
    </select></label></Result>
    {caseId && <Result query={items}><label className="case-select">Queue evidence<select className="input" value={evidenceId} onChange={(e) => selectEvidence(e.target.value)}>
      <option value="">Select evidence</option>{items.data?.items.map((row) => <option key={row.id} value={row.id}>{row.label}</option>)}
    </select></label></Result>}
    {item && <AnalysisPanel key={item.id} item={item} />}
  </section>;
}

function Audit({ caseId, ops }: { caseId?: string; ops?: Operations }) {
  const { data } = useWorkbench();
  const [filter, setFilter] = useState("");
  const [cursor, setCursor] = useState<string>();
  const events = useQuery({ queryKey: ["audit-view", caseId, cursor], queryFn: ({ signal }) =>
    caseId ? data.activity(caseId, { limit: 25, signal, cursor }) : ops!.systemAudit({ limit: 25, signal, cursor }) });
  const checkpoints = useQuery({ queryKey: ["checkpoint-view", caseId], enabled: !!caseId && !!ops,
    queryFn: ({ signal }) => ops!.checkpoints(caseId!, { limit: 25, signal }) });
  const rows = events.data?.items.map((event) => {
    let actor = "Unavailable";
    try {
      if (event.canonical_base64.length <= 32768) {
        const input = JSON.parse(atob(event.canonical_base64)) as { actor?: { user_id?: unknown; service_code?: unknown } };
        const id = z.uuid().safeParse(input.actor?.user_id);
        if (id.success) actor = id.data;
        else if (typeof input.actor?.service_code === "string") actor = "Service";
      }
    } catch { /* The event remains readable without actor context. */ }
    return { ...event, actor };
  }).filter((row) => `${label(row.event_type)} ${row.actor}`.toLowerCase().includes(filter.trim().toLowerCase())) ?? [];
  return <section className="workbench-block"><h1>{caseId ? "Case audit log" : "System audit log"}</h1>
    <label className="case-select">Filter this page by event or actor<Input value={filter} onChange={(e) => setFilter(e.target.value)} /></label>
    <Result query={events}>
      {rows.length ? <DataTable name="Audit events" columns={["Sequence", "Event", "Actor", "Recorded"]}>
        {rows.map((row) => <tr key={row.id}><th scope="row">{row.sequence}</th><td>{label(row.event_type)}</td>
          <td><code>{row.actor}</code></td><td><Utc value={row.occurred_at} /></td></tr>)}
      </DataTable> : <p>No events match this page.</p>}
      <div className="record-actions">
        {cursor && <Button variant="secondary" onClick={() => setCursor(undefined)}>Latest events</Button>}
        {events.data?.next_cursor && <Button variant="secondary" onClick={() => setCursor(events.data!.next_cursor!)}>Older events</Button>}
      </div>
    </Result>
    {data && <AuditDemoNotice />}
    <h2>Verification</h2><Notice>Signature and chain verification are unavailable in this view.</Notice>
    {caseId && ops && <Result query={checkpoints}>
      {checkpoints.data?.items.map((head) => <div key={head.id} className="record-panel">
        <p>Checkpoint through sequence {head.sequence} · <Utc value={head.issued_at} /></p>
        <TechnicalValue value={head.manifest_sha256} name="manifest SHA-256" />
      </div>)}
      {!checkpoints.data?.items.length && <p>No checkpoints returned.</p>}
    </Result>}
  </section>;
}

function CommandForm({ title, action, run, children }: {
  title: string; action: string; run: (value: (key: string) => string) => Promise<unknown>; children: React.ReactNode;
}) {
  const { synthetic } = useWorkbench();
  const [pending, setPending] = useState<(() => Promise<unknown>) | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<unknown>();
  const [success, setSuccess] = useState(false);
  async function execute() {
    if (!pending || busy) return;
    setPending(null);
    setBusy(true);
    try { await pending(); setSuccess(true); }
    catch (problem) { setError(problem); }
    finally { setBusy(false); }
  }
  return <section className="workbench-block record-panel"><h3>{title}</h3>
    <form method="post" className="record-form" onSubmit={(event) => {
      const values = formValues(event);
      setError(undefined);
      setSuccess(false);
      setPending(() => () => run(values));
    }}>
      <fieldset disabled={busy} className="record-form">
        {children}<Button type="submit" variant="secondary">Review {action.toLowerCase()}</Button>
      </fieldset>
    </form>
    {pending && <div className="record-actions">
      <Confirm trigger={action} title={title} description="Confirm the values entered for this operation."
        action="Confirm change" disabled={busy} onConfirm={() => void execute()} />
      <Button variant="quiet" onClick={() => setPending(null)}>Discard review</Button>
    </div>}
    {error !== undefined && <RequestError error={error} />}
    {success && <p role="status">{synthetic ? "Simulated change recorded locally." : "Change recorded by the server."}</p>}
  </section>;
}

function Reports({ caseId, ops }: { caseId: string; ops: Operations }) {
  const { data, base, synthetic, actorId } = useWorkbench();
  const publicDemo = base.startsWith("/demo/");
  const canPublish = !publicDemo ||
    actorId === fixtureActors.investigator;
  const client = useQueryClient();
  const keyFor = useRequestKey();
  const [id, select] = useState("");
  const [evidenceIds, setEvidenceIds] = useState("");

  const availableEvidence = useQuery({
    queryKey: ["report-evidence", caseId],
    enabled: publicDemo && canPublish,
    queryFn: ({ signal }) =>
      data.evidence(caseId, {
        state: "AVAILABLE",
        limit: 100,
        signal,
      }),
  });

  function downloadDemoSnapshot(versionId: string) {
    const snapshot = data.demoReportSnapshot?.(versionId);

    if (!snapshot) return;

    const blob = new Blob(
      [snapshot],
      { type: "application/json" }
    );

    const url = URL.createObjectURL(blob);
    const link = document.createElement("a");

    link.href = url;
    link.download = `evinexus-demo-report-${versionId}.json`;
    link.click();

    window.setTimeout(
      () => URL.revokeObjectURL(url),
      1000
    );
  }

  const [cursor, setCursor] = useState<string>();
  const reports = useQuery({ queryKey: ["reports", caseId, cursor], queryFn: ({ signal }) => ops.reports(caseId, { limit: 25, cursor, signal }) });
  const caseQuery = useQuery({ queryKey: ["case", caseId], queryFn: ({ signal }) => data.case(caseId, signal) });
  const current = reports.data?.items.find((row) => row.id === id && row.case_id === caseId);
  const versions = useQuery({ queryKey: ["versions", id], enabled: !!current, queryFn: ({ signal }) => ops.versions(id, { limit: 25, signal }) });
  const draft = useQuery({ queryKey: ["report-draft", id], enabled: !!current && canPublish, queryFn: () => ops.draft(id) });
  return <section className="workbench-block"><Link href={`${base}/cases/${caseId}`}>Case overview</Link><h1>Case reports</h1>
    {publicDemo && <Notice tone="warning">
      Historical report hashes originate from recorded local
      examinations. Historical snapshot files are unavailable.
      Newly published demo reports are synthetic JSON snapshots
      with locally calculated SHA-256 fingerprints.
      Do not enter confidential or personal information.
    </Notice>}

    <Result query={reports}>
      {reports.data?.items.map((row) => <Button key={row.id} variant="secondary" aria-pressed={id === row.id}
        onClick={() => select(row.id)}>{row.title}</Button>)}
      {!reports.data?.items.length && <p>No reports on this page.</p>}
      <div className="record-actions">
        {cursor && <Button variant="quiet" onClick={() => setCursor(undefined)}>Latest reports</Button>}
        {reports.data?.next_cursor && <Button variant="secondary" onClick={() => setCursor(reports.data!.next_cursor!)}>Older reports</Button>}
      </div>
    </Result>
    {canPublish && reports.isSuccess && caseQuery.data?.state === "OPEN" && <CommandForm title="Create report draft" action="Create draft" run={async (value) => {
      const body = { title: value("title"), narrative: value("narrative"), limitations: value("limitations") };
      const result = await ops.createReport(caseId, body, keyFor(body));
      setCursor(undefined); select(result.id);
      await client.invalidateQueries({ queryKey: ["reports", caseId] });
    }}>
      <label>Title<Input name="title" required maxLength={200} /></label>
      <label>Findings and integrity context<textarea name="narrative" className="input" required maxLength={12000} /></label>
      <label>Analysis limitations<textarea name="limitations" className="input" required maxLength={4000} /></label>
    </CommandForm>}
    {current && <section className="workbench-block record-panel"><h2>{current.title}</h2>
      <Result query={versions}>
        {versions.data?.items.map((version) => <details key={version.id}>
          <summary>Published version {version.number} · <Utc value={version.published_at} /></summary>
          <TechnicalValue name="report SHA-256" value={version.sha256} />
          {publicDemo ? (
            data.demoReportSnapshot?.(version.id) ? <>
              <p className="muted">
                Simulated publication. The fingerprint matches
                the downloadable synthetic JSON snapshot.
              </p>
              <Button variant="secondary"
                onClick={() => downloadDemoSnapshot(version.id)}>
                Download synthetic report
              </Button>
            </> : <p className="muted">
              Recorded historical report metadata.
              Original snapshot bytes are not included.
            </p>
          ) : <p className="muted">
            The API returns version metadata here.
            Evidence, checks, findings and limitations belong
            to the authorized published snapshot.
          </p>}
          {!synthetic && z.uuid().safeParse(id).success && Number.isSafeInteger(version.number) && version.number > 0 &&
            <a download href={`/api/v1/reports/${id}/versions/${version.number}/download`}>Download published snapshot</a>}
        </details>)}
        {!versions.data?.items.length && <p>No published versions returned.</p>}
      </Result>
      {draft.isError && <RequestError error={draft.error} />}
      {draft.data?.case_id === caseId && <><h3>Draft findings</h3><p>{draft.data.narrative}</p><h3>Analysis limitations</h3><p>{draft.data.limitations}</p>
        {canPublish && caseQuery.data?.state === "OPEN" && <CommandForm key={id} title={publicDemo ? "Publish synthetic report" : "Publish immutable report"} action="Publish report" run={async (value) => {
          const evidence_ids = z.array(z.uuid()).min(1).max(100).parse([...new Set(value("evidence").split(/[,\s]+/).filter(Boolean))]);
          await ops.publish(id, draft.data!.version, { evidence_ids }, keyFor({ id, version: draft.data!.version, evidence_ids }));
          await Promise.all([client.invalidateQueries({ queryKey: ["versions", id] }), client.invalidateQueries({ queryKey: ["report-draft", id] })]);
        }}>
          {publicDemo && <div className="record-actions">
            <Button type="button" variant="secondary"
              disabled={!availableEvidence.data?.items.length}
              onClick={() => setEvidenceIds(
                availableEvidence.data?.items
                  .map((row) => row.id).join(", ") ?? ""
              )}>
              Select available synthetic evidence
            </Button>
          </div>}
          <label>Case evidence IDs (comma separated){publicDemo ? <textarea
            className="input"
            name="evidence"
            required
            maxLength={3800}
            value={evidenceIds}
            onChange={(event) =>
              setEvidenceIds(event.target.value)}
          /> : <textarea className="input"
            name="evidence" required maxLength={3800} />}</label></CommandForm>}
      </>}
    </section>}
  </section>;
}

const readinessSchema = z.object({ dependencies: z.object({
  postgresql: z.enum(["ready", "unavailable"]),
  redis: z.enum(["ready", "unavailable"]),
  minio: z.enum(["ready", "unavailable"]),
}) });

function ServiceReadiness() {
  const query = useQuery({ queryKey: ["service-readiness"], retry: false, queryFn: async ({ signal }) => {
    const response = await fetch("/api/v1/health/ready", { signal, cache: "no-store", credentials: "same-origin", redirect: "error" });
    if (response.status !== 200 && response.status !== 503) throw new ApiError(503, "SERVICE_UNAVAILABLE");
    const payload = readinessSchema.safeParse(await response.json().catch(() => null));
    if (!payload.success) throw new ApiError(503, "SERVICE_UNAVAILABLE");
    return payload.data.dependencies;
  } });
  return <section className="workbench-block">
    <div className="record-heading"><h2>Service readiness</h2>
      <Button variant="secondary" disabled={query.isFetching} onClick={() => void query.refetch()}>Refresh readiness</Button>
    </div>
    <Result query={query}>{query.data && <dl className="session-facts">
      {Object.entries(query.data).map(([service, status]) =>
        <div key={service}><dt>{service}</dt><dd>{label(status)}</dd></div>)}
    </dl>}</Result>
  </section>;
}

function Users({ ops }: { ops: Operations }) {
  const { data, actorId, synthetic, base } = useWorkbench();
  const publicDemo = base.startsWith("/demo/");
  const client = useQueryClient();
  const keyFor = useRequestKey();
  const [cursor, setCursor] = useState<string>();
  const [selected, select] = useState("");
  const query = useQuery({ queryKey: ["admin-users", cursor], queryFn: ({ signal }) => ops.users({ limit: 25, cursor, signal }) });
  const user = query.data?.items.find((row) => row.id === selected);
  const [issued, setIssued] = useState<{ user: string; value: Data["BootstrapToken"] }>();
  const refresh = () => client.invalidateQueries({ queryKey: ["admin-users"] });
  const roles = ["ADMINISTRATOR", "INVESTIGATOR", "FORENSIC_ANALYST", "EVIDENCE_CUSTODIAN", "AUDITOR"] as const;
  return <section className="workbench-block"><h2>Accounts and role eligibility</h2><Result query={query}>
    {query.data?.items.length ? <DataTable name="Accounts" columns={["Account", "Status", "Eligible roles"]}>
      {query.data.items.map((row) => <tr key={row.id}>
        <th scope="row"><Button variant="quiet" aria-pressed={selected === row.id} onClick={() => { setIssued(undefined); select(row.id); }}>{row.email}</Button></th>
        <td>{label(row.status)}</td><td>{row.roles.map(label).join(", ") || "None"}</td>
      </tr>)}
    </DataTable> : <p>No accounts returned.</p>}
    <div className="record-actions">
      {cursor && <Button variant="quiet" onClick={() => setCursor(undefined)}>Latest accounts</Button>}
      {query.data?.next_cursor && <Button variant="secondary" onClick={() => setCursor(query.data!.next_cursor!)}>Older accounts</Button>}
    </div>
    {publicDemo && <Notice tone="warning">
      Account changes are temporary simulations.
      Invitations do not send emails. Account status and
      eligibility changes do not modify the five public
      demo sign-in selectors. Use only synthetic
      example.com addresses.
    </Notice>}
    <CommandForm title="Invite account" action="Invite account" run={async (value) => {
      await data.reauthenticate(value("password")); const email = value("email");
      await ops.invite(email, keyFor(email)); await refresh();
    }}>
      <label>Email<Input name="email" type="email"
        placeholder={publicDemo ? "trainee@example.com" : undefined}
        required maxLength={254} /></label>
      <PasswordField />
    </CommandForm>
    {user && user.id !== actorId && <CommandForm key={user.id} title={`Change access for ${user.email}`} action="Update access" run={async (value) => {
      await data.reauthenticate(value("password"));
      const reason = value("reason");
      const action = value("action");
      if (action === "disable" || action === "enable") await ops.status(user, { status: action === "disable" ? "DISABLED" : "ACTIVE", reason });
      else await ops.eligibility(user, { role: z.enum(roles).parse(value("role")), enabled: action === "grant", reason });
      await refresh();
    }}>
      <label>Change<select className="input" name="action">
        <option value="grant">Grant role eligibility</option><option value="revoke">Revoke role eligibility</option>
        <option value="disable">Disable account</option><option value="enable">Enable account</option>
      </select></label>
      <label>Role for eligibility changes<select name="role" className="input">{roles.map((role) => <option key={role} value={role}>{label(role)}</option>)}</select></label>
      <label>Reason<Input name="reason" {...reasonField} /></label><PasswordField />
    </CommandForm>}
    {user && user.id !== actorId && user.status !== "DISABLED" && ops.issueToken &&
      <CommandForm key={`token-${user.id}`} title={user.status === "INVITED" ? "Issue activation token" : "Issue password reset token"}
        action="Issue single-use token" run={async (value) => {
          setIssued(undefined);
          await data.reauthenticate(value("password"));
          const token = await ops.issueToken!(user.id, user.status === "INVITED" ? "activation" : "reset");
          setIssued({ user: user.id, value: token });
        }}><PasswordField /></CommandForm>}
    {issued && issued.user === selected && <Notice tone="warning"><span>Deliver this token through an approved private channel. Expires <Utc value={issued.value.expires_at} />.</span>
      <code>{issued.value.token}</code><Button variant="quiet" onClick={() => setIssued(undefined)}>Hide token</Button>
    </Notice>}
    {query.isSuccess && !synthetic && <ServiceReadiness />}
    {synthetic && <Notice>
      Public sandbox: live infrastructure readiness is not queried.
    </Notice>}
    <Policies ops={ops} />
  </Result></section>;
}
function PasswordField() {
  const { base } = useWorkbench();
  const publicDemo = base.startsWith("/demo/");

  return <label>
    {publicDemo ? "Public demo password" : "Current password"}
    <Input name="password" type="password"
      autoComplete={publicDemo ? "off" : "current-password"}
      required maxLength={128} />
    {publicDemo && <span className="muted">
      Use EviNexusDemo2026! — never enter your real password.
    </span>}
  </label>;
}

function Policies({ ops }: { ops: Operations }) {
  const { data, base } = useWorkbench();
  const publicDemo = base.startsWith("/demo/");
  const keyFor = useRequestKey();
  const client = useQueryClient();
  const policies = useQuery({
    queryKey: ["retention-policies"],
    enabled: publicDemo,
    queryFn: ({ signal }) =>
      ops.policies({ limit: 100, signal }),
  });

  return <>
    {publicDemo && <section className="workbench-block">
      <h2>Retention policies</h2>
      <Result query={policies}>
        {policies.data?.items.length ? <DataTable
          name="Retention policies"
          columns={["Policy", "Revision", "Review interval", "Description"]}>
          {policies.data.items.map((row) => <tr key={row.id}>
            <th scope="row">{row.code}</th>
            <td>{row.revision}</td>
            <td>{row.review_interval_days} days</td>
            <td>{row.description}</td>
          </tr>)}
        </DataTable> : <p>No policies returned.</p>}
      </Result>
    </section>}
    <CommandForm title="Create retention policy revision" action="Create revision" run={async (value) => {
    await data.reauthenticate(value("password"));
    const input = { code: value("code"), description: value("description"), review_interval_days: Number(value("days")) };
    await ops.createPolicy(input, keyFor(input));
    await client.invalidateQueries({ queryKey: ["retention-policies"] });
  }}>
    <label>Policy code<Input name="code" required maxLength={64} /></label>
    <label>Review interval in days<Input type="number" name="days" min={1} max={36500} required /></label>
    <label>Description<Input name="description" {...reasonField} /></label><PasswordField />
  </CommandForm></>;
}

function Retention({ caseId, ops }: { caseId: string; ops: Operations }) {
  const { data } = useWorkbench();
  const access = useCaseAccess(caseId);
  const caseQuery = useQuery({ queryKey: ["case", caseId], queryFn: ({ signal }) => data.case(caseId, signal) });
  const client = useQueryClient();
  const policy = useQuery({ queryKey: ["retention-policies"], queryFn: ({ signal }) => ops.policies({ limit: 100, signal }) });
  const current = useQuery({ queryKey: ["case-retention", caseId], queryFn: async () => {
    try { return await ops.retention(caseId); }
    catch (error) {
      if (error instanceof ApiError && error.status === 404) return null;
      throw error;
    }
  } });
  return <section className="workbench-block"><h1>Case retention</h1><Result query={current}>
    {current.data ? <p>Current review date: <Utc value={current.data.review_at} /></p> : <p>No retention policy is assigned.</p>}
    {access.allows("retention.manage") && caseQuery.data && <Result query={policy}>
      <CommandForm title="Set case review policy" action="Update retention" run={async (value) => {
        await ops.setRetention(caseId, caseQuery.data!.version, {
          policy_id: z.uuid().parse(value("policy")), review_at: new Date(`${value("review")}T00:00:00Z`).toISOString(), reason: value("reason"),
        });
        await Promise.all([client.invalidateQueries({ queryKey: ["case-retention", caseId] }), client.invalidateQueries({ queryKey: ["case", caseId] })]);
      }}>
        <label>Policy revision<select name="policy" className="input" required defaultValue={current.data?.policy_id}>
          <option value="">Select a policy</option>
          {policy.data?.items.map((row) => <option key={row.id} value={row.id}>{row.code} · revision {row.revision}</option>)}
        </select></label>
        <label>Review date (UTC)<Input name="review" type="date" required /></label>
        <label>Reason<Input name="reason" {...reasonField} /></label>
      </CommandForm>
    </Result>}
  </Result></section>;
}

function AuditDemoNotice() {
  const { base } = useWorkbench();

  if (!base.startsWith("/demo/")) return null;

  return <Notice>
    Public demo audit events are simulated browser-memory
    records, not independently verified forensic ledger events.
  </Notice>;
}
