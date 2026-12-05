"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useForm } from "react-hook-form";
import { zodResolver } from "@hookform/resolvers/zod";
import { z } from "zod";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Notice } from "@/components/ui/notice";
import type { Data, Page } from "@/lib/workspace-data";
import { useCaseAccess, useWorkbench } from "./data-provider";
import { Badge, Confirm, DataTable, Pager, RequestError, Result, TableToolbar, TechnicalValue, Utc,
  bytes, label, useListControls, useRequestKey } from "./shared";

const domains = ["OPEN", "CLOSED", "ARCHIVED"];
const evidenceStates = ["PENDING", "INCOMPLETE", "AVAILABLE", "UNAVAILABLE", "QUARANTINED", "ARCHIVED"];

export function Collection({ type, investigationId }: { type: "investigations" | "cases"; investigationId?: string }) {
  const { data, base } = useWorkbench();
  const controls = useListControls();
  const options = { ...controls.options, investigation_id: investigationId };
  const query = useQuery<Page<Data["Investigation"] | Data["Case"]>>({
    queryKey: [type, options],
    queryFn: ({ signal }) => type === "cases" ? data.cases({ ...options, signal }) : data.investigations({ ...options, signal }),
  });
  const rows = query.data?.items ?? [];
  return <section className="workbench-block">
    {!investigationId && <div className="record-heading">
      <h1>{type === "cases" ? "Cases" : "Investigations"}</h1>
      {type === "investigations" ? <Button asChild><Link href={`${base}/investigations/new`}>New investigation</Link></Button> :
        <Link href={`${base}/investigations`}>Choose an investigation to create a case</Link>}
    </div>}
    {investigationId && <h2>Cases</h2>}
    <TableToolbar controls={controls} states={domains} />
    <Result query={query}>
      {rows.length ? <DataTable name={type === "cases" ? "Cases" : "Investigations"} columns={["Name", "State", "Recorded"]} sort={controls.options.sort}>
        {rows.map((item) => <tr key={item.id}>
          <th scope="row"><Link href={`${base}/${type}/${item.id}`}>{item.title}</Link></th>
          <td><Badge state={item.state} /></td><td><Utc value={item.created_at} /></td>
        </tr>)}
      </DataTable> : <p className="record-empty">No {type} on this page.</p>}
      <Pager controls={controls} cursor={query.data?.next_cursor} count={rows.length} />
    </Result>
    {query.isError && controls.page > 1 && <Button variant="secondary" onClick={controls.reset}>Return to first page</Button>}
  </section>;
}

const titleSchema = z.object({
  title: z.string().trim().min(1, "Enter a title.").max(200),
  description: z.string().trim().max(4000),
});

export function CreateRecord({ investigation }: { investigation?: Data["Investigation"] }) {
  const { data, base } = useWorkbench();
  const router = useRouter();
  const client = useQueryClient();
  const keyFor = useRequestKey();
  const [error, setError] = useState<unknown>();
  const { register, handleSubmit, formState: { errors, isSubmitting } } = useForm({
    resolver: zodResolver(titleSchema), defaultValues: { title: "", description: "" },
  });
  return <section className="workbench-block">
    <Link href={investigation ? `${base}/investigations/${investigation.id}` : `${base}/investigations`}>Back to investigation{investigation ? "" : "s"}</Link>
    <h1>{investigation ? "New case" : "New investigation"}</h1>
    {investigation && <p>Investigation: <strong>{investigation.title}</strong></p>}
    <form method="post" noValidate className="record-form" onSubmit={handleSubmit(async (values) => {
      const input = { title: values.title, description: values.description || null };
      setError(undefined);
      try {
        const record = investigation ? await data.createCase(investigation.id, input, keyFor(input)) :
          await data.createInvestigation(input, keyFor(input));
        const collection = investigation ? "cases" : "investigations";
        await client.invalidateQueries({ queryKey: [collection] });
        router.push(`${base}/${collection}/${record.id}`);
      } catch (problem) { setError(problem); }
    })}>
      {error !== undefined && <RequestError error={error} />}
      <label>Title<Input {...register("title")} required maxLength={200} aria-invalid={!!errors.title}
        aria-describedby={errors.title ? "record-title-error" : undefined} /></label>
      {errors.title && <p className="field-error" id="record-title-error">{errors.title.message}</p>}
      <label>Description (optional)<textarea className="input" rows={4} maxLength={4000} {...register("description")}
        aria-invalid={!!errors.description} aria-describedby={errors.description ? "record-description-error" : undefined} /></label>
      {errors.description && <p className="field-error" id="record-description-error">{errors.description.message}</p>}
      <Button type="submit" disabled={isSubmitting}>{isSubmitting ? "Creating…" : investigation ? "Create case" : "Create investigation"}</Button>
    </form>
  </section>;
}

export function InvestigationDetail({ id, create = false }: { id: string; create?: boolean }) {
  const { data, base, actorId } = useWorkbench();
  const query = useQuery({ queryKey: ["investigation", id], queryFn: ({ signal }) => data.investigation(id, signal) });
  const record = query.data;
  const canCreate = record?.owner_id === actorId && record?.state === "OPEN";
  return <Result query={query}>{record && (create ? canCreate ?
    <CreateRecord investigation={record} /> : <Notice tone="warning">Creating a case requires ownership of an open investigation.</Notice> :
    <section className="workbench-block">
      <Link href={`${base}/investigations`}>Investigations</Link>
      <div className="record-heading"><div><h1>{record.title}</h1><Badge state={record.state} /></div>
        {canCreate && <Button asChild><Link href={`${base}/investigations/${id}/new-case`}>New case</Link></Button>}
      </div>
      {record.description && <p>{record.description}</p>}
      <Collection type="cases" investigationId={id} />
    </section>)}</Result>;
}

export function CaseDetail({ id, view }: { id: string; view?: "members" | "evidence" }) {
  const { data, base } = useWorkbench();
  const access = useCaseAccess(id);
  const query = useQuery({ queryKey: ["case", id], queryFn: ({ signal }) => data.case(id, signal) });
  const item = query.data;
  return <Result query={query}>{item && <section className="workbench-block">
    <Link href={`${base}/cases`}>Cases</Link>
    <div className="record-heading"><div><h1>{item.title}</h1><Badge state={item.state} /></div>
      {view === "evidence" && access.allows("evidence.acquire") && item.state === "OPEN" && <Button asChild><Link href={`${base}/cases/${id}/acquire`}>Acquire evidence</Link></Button>}
    </div>
    <nav className="record-tabs" aria-label="Case sections">
      <Link href={`${base}/cases/${id}`} aria-current={!view ? "page" : undefined}>Overview</Link>
      <Link href={`${base}/cases/${id}/evidence`} aria-current={view === "evidence" ? "page" : undefined}>Evidence vault</Link>
      {access.allows("membership.manage") && <Link href={`${base}/cases/${id}/members`} aria-current={view === "members" ? "page" : undefined}>Membership</Link>}
      {access.allows("report.read") && <Link href={`${base}/cases/${id}/reports`}>Reports</Link>}
      {access.allows("audit.read") && <Link href={`${base}/cases/${id}/audit`}>Audit</Link>}
      {(access.allows("retention.read") || access.allows("retention.manage")) && <Link href={`${base}/cases/${id}/retention`}>Retention</Link>}
    </nav>
    {!view && <><p>{item.description ?? "No case description."}</p>
      <dl className="session-facts"><div><dt>Case ID</dt><dd><TechnicalValue value={item.id} name="case ID" /></dd></div>
        <div><dt>Recorded</dt><dd><Utc value={item.created_at} /></dd></div></dl>
      <Link href={`${base}/investigations/${item.investigation_id}`}>View parent investigation</Link></>}
    {view === "evidence" && <Vault key={id} id={id} />}
    {view === "members" && <Members key={id} item={item} />}
  </section>}</Result>;
}

function Vault({ id }: { id: string }) {
  const { data, base } = useWorkbench();
  const controls = useListControls();
  const [search, setSearch] = useState("");
  const query = useQuery({
    queryKey: ["evidence", id, controls.options],
    queryFn: ({ signal }) => data.evidence(id, { ...controls.options, signal }),
  });
  const rows = query.data?.items ?? [];
  const needle = search.trim().toLowerCase();
  const visible = rows.filter((item) => [item.label, item.id, item.sha256 ?? ""].some((value) => value.toLowerCase().includes(needle)));
  return <section className="workbench-block evidence-vault">
    <h2>Evidence vault</h2>
    <TableToolbar controls={controls} states={evidenceStates} search={search} setSearch={setSearch} />
    <Result query={query}>
      {visible.length ? <>
        <p id="vault-scroll-hint" className="vault-scroll-hint muted">Scroll the table to see all columns. With the table focused, use the arrow keys.</p>
        <DataTable name="Evidence records" columns={["Evidence", "Availability", "Recorded", "Size", "SHA-256"]} sort={controls.options.sort} descriptionId="vault-scroll-hint">
          {visible.map((item) => <tr key={item.id}>
            <th scope="row"><Link href={`${base}/cases/${id}/evidence/${item.id}`}>{item.label}</Link></th>
            <td><Badge state={item.state} /></td><td><Utc value={item.created_at} /></td>
            <td className="technical">{bytes(item.size_bytes)}</td>
            <td><code>{item.sha256 ? `${item.sha256.slice(0, 8)}…${item.sha256.slice(-6)}` : "Unavailable"}</code></td>
          </tr>)}
        </DataTable>
      </> : <p className="record-empty">{needle && rows.length ? "No results on this page." : "No evidence on this page."}</p>}
      <Pager controls={controls} cursor={query.data?.next_cursor} count={rows.length} filtered={needle ? visible.length : undefined} />
    </Result>
    {query.isError && controls.page > 1 && <Button variant="secondary" onClick={controls.reset}>Return to first page</Button>}
  </section>;
}

const memberRoles = ["INVESTIGATOR", "FORENSIC_ANALYST", "EVIDENCE_CUSTODIAN", "AUDITOR"] as const;
const memberSchema = z.object({ user: z.uuid("Enter a valid account UUID."), role: z.enum(memberRoles),
  reason: z.string().trim().min(1, "Enter a reason.").max(1000), password: z.string().max(128) });

function Members({ item }: { item: Data["Case"] }) {
  const { data, synthetic } = useWorkbench();
  const client = useQueryClient();
  const controls = useListControls();
  const query = useQuery({ queryKey: ["memberships", item.id, controls.options],
    queryFn: ({ signal }) => data.memberships(item.id, { limit: controls.options.limit, sort: controls.options.sort, cursor: controls.options.cursor, signal }) });
  const { register, trigger, getValues, resetField, formState: { errors } } = useForm<z.infer<typeof memberSchema>>({
    resolver: zodResolver(memberSchema), defaultValues: { user: "", role: "INVESTIGATOR", reason: "", password: "" },
  });
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState<unknown>();
  const [message, setMessage] = useState("");
  const rows = query.data?.items ?? [];
  async function change(revoke: boolean) {
    if (busy || !await trigger(revoke ? ["user", "reason", "password"] : undefined, { shouldFocus: true })) return;
    const values = getValues();
    if (!synthetic && !values.password) { setMessage("Enter your current password to confirm this change."); return; }
    setBusy(true);
    setProblem(undefined);
    setMessage("");
    try {
      if (!synthetic) await data.reauthenticate(values.password);
      if (revoke) await data.revokeMember(item.id, values.user, item.version, values.reason.trim());
      else await data.setMember(item.id, values.user, item.version, { role: values.role, reason: values.reason.trim() });
      setMessage(revoke ? "Membership revoked." : "Membership saved.");
    } catch (error) { setProblem(error); }
    finally {
      resetField("password");
      await Promise.all([client.invalidateQueries({ queryKey: ["case", item.id] }),
        client.invalidateQueries({ queryKey: ["memberships", item.id] })]);
      setBusy(false);
    }
  }

  return <section className="workbench-block"><h2>Membership</h2>
    <Result query={query}>
      <TableToolbar controls={controls} states={[]} />
      {rows.length ? <DataTable name="Case memberships" columns={["Account", "Role", "Granted"]}>
        {rows.map((member) => <tr key={member.user_id}><th scope="row"><code>{member.user_id}</code></th>
          <td>{label(member.role)}</td><td><Utc value={member.granted_at} /></td></tr>)}
      </DataTable> : <p className="record-empty">No memberships on this page.</p>}
      <Pager controls={controls} cursor={query.data?.next_cursor} count={rows.length} />
      {item.state === "OPEN" && <form method="post" className="record-form" onSubmit={(event) => event.preventDefault()}>
        <h3>Manage membership</h3>
        {problem !== undefined && <RequestError error={problem} />}
        {message && <p role="status">{message}</p>}
        <label>Account ID<Input {...register("user")} aria-invalid={!!errors.user}
          aria-describedby={errors.user ? "member-account-error" : undefined} /></label>
        {errors.user && <p id="member-account-error" className="field-error">{errors.user.message}</p>}
        <label>Role<select className="input" {...register("role")}>
          {memberRoles.map((role) => <option key={role} value={role}>{label(role)}</option>)}
        </select></label>
        <label>Reason<Input maxLength={1000} {...register("reason")} aria-invalid={!!errors.reason}
          aria-describedby={errors.reason ? "member-reason-error" : undefined} /></label>
        {errors.reason && <p id="member-reason-error" className="field-error">{errors.reason.message}</p>}
        {!synthetic && <label>Current password<Input type="password" maxLength={128} autoComplete="current-password" {...register("password")} /></label>}
        <div className="record-actions">
          <Confirm trigger="Grant or update role" title="Change case membership" description={`Apply the entered role to this account in ${item.title}.`}
            action="Save membership" disabled={busy} onConfirm={() => void change(false)} />
          <Confirm trigger="Revoke membership" title="Revoke case access" description={`Remove the entered account’s membership in ${item.title}.`}
            action="Revoke access" disabled={busy} onConfirm={() => void change(true)} />
        </div>
      </form>}
    </Result>
  </section>;
}
