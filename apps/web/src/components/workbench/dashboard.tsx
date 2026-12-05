"use client";

import Link from "next/link";
import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { Button } from "@/components/ui/button";
import { useWorkbench } from "./data-provider";
import { Badge, DataTable, Result, Utc, label } from "./shared";

export function Dashboard() {
  const { data, base, synthetic } = useWorkbench();
  const [caseChoice, chooseCase] = useState("");
  const [evidenceChoice, chooseEvidence] = useState("");
  const summary = useQuery({ queryKey: ["dashboard-summary"], enabled: !!data.summary, queryFn: ({ signal }) => data.summary!(signal) });
  const investigations = useQuery({ queryKey: ["dashboard-investigations"], queryFn: ({ signal }) => data.investigations({ limit: 5, signal }) });
  const cases = useQuery({ queryKey: ["dashboard-cases"], queryFn: ({ signal }) => data.cases({ limit: 25, signal }) });
  const caseId = cases.data?.items.find((row) => row.id === caseChoice)?.id ?? cases.data?.items[0]?.id;
  const evidence = useQuery({ queryKey: ["dashboard-evidence", caseId], enabled: !!caseId,
    queryFn: ({ signal }) => data.evidence(caseId!, { limit: 5, signal }) });
  const item = evidence.data?.items.find((row) => row.id === evidenceChoice) ?? evidence.data?.items[0];
  const checks = useQuery({ queryKey: ["dashboard-checks", item?.id], enabled: !!item,
    queryFn: ({ signal }) => data.checks(item!.id, { limit: 3, signal }) });
  const jobs = useQuery({ queryKey: ["dashboard-jobs", item?.id], enabled: !!item,
    queryFn: ({ signal }) => data.jobs(item!.id, { limit: 3, signal }) });
  const activity = useQuery({ queryKey: ["dashboard-activity", caseId], enabled: !!caseId,
    queryFn: ({ signal }) => data.activity(caseId!, { limit: 5, signal }) });

  return <section className="workbench-block dashboard">
    <div className="record-heading"><div><h1>Command center</h1>
      <p className="muted">{synthetic ? "Synthetic investigation, evidence and activity examples." : "Resume assigned investigations and inspect recent case records."}</p></div>
      <div className="record-actions"><Button asChild><Link href={`${base}/cases`}>Open cases</Link></Button>{!synthetic && <Link href="/app/account">View account</Link>}</div>
    </div>
    {data.summary && <section className="workbench-block">
      <h2>Workspace totals</h2>
      <Result query={summary}>{summary.data && <dl className="session-facts">
        <div><dt>Visible investigations</dt><dd>{summary.data.investigations}</dd></div>
        <div><dt>Assigned cases</dt><dd>{summary.data.cases}</dd></div>
        {Object.entries(summary.data.evidence).map(([state, count]) =>
          <div key={state}><dt>Evidence · {label(state)}</dt><dd>{count}</dd></div>)}
        {Object.entries(summary.data.latest_integrity).map(([outcome, count]) =>
          <div key={outcome}><dt>Latest completed checks · {label(outcome)}</dt><dd>{count}</dd></div>)}
        {Object.entries(summary.data.analysis).map(([state, count]) =>
          <div key={state}><dt>Analysis jobs · {label(state)}</dt><dd>{count}</dd></div>)}
      </dl>}</Result>
    </section>}
    <div className="dashboard-grid">
      <section className="workbench-block">
        <div className="record-heading"><h2>Investigations</h2><Link href={`${base}/investigations`}>View all</Link></div>
        <Result query={investigations}>
          {investigations.data?.items.length ? <DataTable name="Recent investigations" columns={["Investigation", "State", "Recorded"]}>
            {investigations.data.items.map((row) => <tr key={row.id}><th scope="row">
              <Link href={`${base}/investigations/${row.id}`}>{row.title}</Link></th><td><Badge state={row.state} /></td>
              <td><Utc value={row.created_at} /></td></tr>)}
          </DataTable> : <p className="record-empty">No investigations on the current page.</p>}
        </Result>
        <Result query={cases}>{caseId ? <section className="workbench-block">
          <div className="record-heading"><h2>Evidence status</h2><Link href={`${base}/cases/${caseId}/evidence`}>Open vault</Link></div>
          <label className="case-select">Case<select className="input" value={caseId} onChange={(event) => { chooseCase(event.target.value); chooseEvidence(""); }}>
            {cases.data?.items.map((row) => <option key={row.id} value={row.id}>{row.title}</option>)}
          </select></label>
          <Result query={evidence}>
            {evidence.data?.items.length ? <DataTable name="Recent evidence" columns={["Evidence", "Availability", "Recorded"]}>
              {evidence.data.items.map((row) => <tr key={row.id}><th scope="row">
                <Link href={`${base}/cases/${caseId}/evidence/${row.id}`}>{row.label}</Link></th>
                <td><Badge state={row.state} /></td><td><Utc value={row.created_at} /></td></tr>)}
            </DataTable> : <p className="record-empty">No evidence returned for this case.</p>}
          </Result>
        </section> : <p className="record-empty">No assigned cases on the current page.</p>}</Result>
      </section>
      <aside className="workbench-block dashboard-side" aria-label="Selected case activity and status">
        {item && caseId && <>
          <label className="case-select">Evidence for checks and jobs<select className="input" value={item.id}
            onChange={(event) => chooseEvidence(event.target.value)}>
            {evidence.data?.items.map((row) => <option key={row.id} value={row.id}>{row.label}</option>)}
          </select></label>
          <section className="workbench-block"><h2>Integrity status</h2>
            <Result query={checks}>
              {checks.data?.items.length ? <ul className="dashboard-events">{checks.data.items.map((check) => <li key={check.id}>
                <Badge state={check.outcome ?? check.state} /><Utc value={check.finished_at ?? check.created_at} />
              </li>)}</ul> : <p className="record-empty">Integrity unknown. No checks returned.</p>}
            </Result>
          </section>
          <section className="workbench-block"><h2>Processing jobs</h2>
            <Result query={jobs}>
              {jobs.data?.items.length ? <ul className="dashboard-events">{jobs.data.items.map((job) => <li key={job.id}>
                <span>File metadata</span><Badge state={job.state} />
              </li>)}</ul> : <p className="record-empty">No jobs returned for this item.</p>}
            </Result>
          </section>
        </>}
        {caseId && <section className="workbench-block"><h2>Recent activity</h2>
          <Result query={activity}>
            {activity.data?.items.length ? <ul className="dashboard-events">{activity.data.items.map((event) => <li key={event.id}>
              <span>{label(event.event_type)}</span><Utc value={event.occurred_at} />
            </li>)}</ul> : <p className="record-empty">No activity returned for this case.</p>}
          </Result>
        </section>}
      </aside>
    </div>
  </section>;
}
