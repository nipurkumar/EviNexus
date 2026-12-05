"use client";

import Link from "next/link";
import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Button } from "@/components/ui/button";
import { Notice } from "@/components/ui/notice";
import type { Data } from "@/lib/workspace-data";
import { AttachmentDownload } from "./download";
import { useCaseAccess, useWorkbench } from "./data-provider";
import { Badge, RequestError, Result, TechnicalValue, Utc, bytes, label, useRequestKey } from "./shared";

const kinds = {
  signature: "File signature", mime: "MIME comparison", exif: "EXIF metadata",
  image_metadata: "Image metadata", pdf_metadata: "PDF metadata",
  office_metadata: "Office metadata", duplicate: "Duplicate finding",
};

export function AnalysisPanel({ item }: { item: Data["Evidence"] }) {
  const { data, base } = useWorkbench();
  const access = useCaseAccess(item.case_id);
  const client = useQueryClient();
  const keyFor = useRequestKey();
  const [lastRequest, setLastRequest] = useState<string>();
  const [selected, setSelected] = useState<string>();
  const [cursor, setCursor] = useState<string>();
  const jobs = useQuery({
    queryKey: ["forensic-jobs", item.id, cursor],
    queryFn: ({ signal }) => data.jobs(item.id, { cursor, limit: 25, signal }),
    refetchInterval: ({ state }) => state.dataUpdateCount < 120 && state.data?.items.some((job) => ["QUEUED", "RUNNING", "RETRY_WAIT"].includes(job.state)) ? 5000 : false,
  });
  const matches = useQuery({ queryKey: ["duplicates", item.id], queryFn: ({ signal }) => data.duplicates(item.id, { limit: 25, signal }) });
  const caseQuery = useQuery({ queryKey: ["case", item.case_id], queryFn: ({ signal }) => data.case(item.case_id, signal) });
  const run = useMutation({
    mutationFn: () => data.requestAnalysis(item.id, keyFor({ id: item.id, lastRequest })),
    onSuccess: async (job) => {
      setSelected(job.id);
      setLastRequest(job.id);
      setCursor(undefined);
      await client.invalidateQueries({ queryKey: ["forensic-jobs", item.id] });
    },
  });
  const job = jobs.data?.items.find((entry) => entry.id === selected && entry.evidence_id === item.id);
  return <section className="workbench-block">
    <div className="record-heading"><h2>Forensic analysis</h2>
      <Button disabled={!access.allows("analysis.run") || run.isPending || caseQuery.data?.state !== "OPEN" || item.state !== "AVAILABLE"}
        onClick={() => run.mutate()}>{run.isPending ? "Requesting analysis…" : "Run file metadata analysis"}</Button></div>
    {run.isError && <RequestError error={run.error} />}
    <Result query={jobs}>
      {jobs.data?.items.length ? <ul className="dashboard-events" aria-label="Job history">
        {jobs.data.items.map((entry) => <li key={entry.id}>
          <Button variant="quiet" aria-pressed={selected === entry.id} onClick={() => setSelected(entry.id)}>
            File metadata · <Utc value={entry.created_at} />
          </Button><Badge state={entry.state} />
        </li>)}
      </ul> : <p className="record-empty">No processing jobs returned.</p>}
      <div className="record-actions">
        <Button variant="secondary" disabled={jobs.isFetching} onClick={() => void jobs.refetch()}>Refresh jobs</Button>
        {cursor && <Button variant="secondary" onClick={() => { setCursor(undefined); setSelected(undefined); }}>Latest jobs</Button>}
        {jobs.data?.next_cursor && <Button variant="secondary" onClick={() => { setCursor(jobs.data!.next_cursor!); setSelected(undefined); }}>Older jobs</Button>}
      </div>
    </Result>
    {job && !jobs.isError && <JobDetails key={job.id} job={job} evidenceId={item.id} />}
    <h2>Duplicate evidence</h2>
    <p className="muted">Candidates are separate evidence records within this case.</p>
    <Result query={matches}>
      {matches.data?.items.filter((row) => row.case_id === item.case_id && row.id !== item.id).map((row) =>
        <Link key={row.id} href={`${base}/cases/${item.case_id}/evidence/${row.id}`}>{row.label}</Link>)}
      {!matches.data?.items.some((row) => row.case_id === item.case_id && row.id !== item.id) && <p>No duplicate candidates returned.</p>}
      {matches.data?.next_cursor && <p>Showing the first 25 candidates.</p>}
    </Result>
  </section>;
}

function JobDetails({ job, evidenceId }: { job: Data["AnalysisJob"]; evidenceId: string }) {
  const { data } = useWorkbench();
  const complete = job.state === "SUCCEEDED";
  const results = useQuery({ queryKey: ["findings", job.id], enabled: complete,
    queryFn: ({ signal }) => data.findings(job.id, { limit: 50, signal }) });
  const artifacts = useQuery({ queryKey: ["artifacts", job.id], enabled: complete,
    queryFn: ({ signal }) => data.artifacts(job.id, { limit: 50, signal }) });
  const output = results.data?.items ?? [];
  return <section className="workbench-block record-panel">
    <h3>Job details</h3>
    <dl className="session-facts">
      <div><dt>Job ID</dt><dd><code>{job.id}</code></dd></div>
      <div><dt>Source evidence</dt><dd><code>{evidenceId}</code></dd></div>
      <div><dt>Input SHA-256</dt><dd><TechnicalValue value={job.input_sha256} name="analysis input SHA-256" /></dd></div>
      <div><dt>Profile version</dt><dd>{job.profile_version}</dd></div>
      {job.diagnostics?.detected_format && <div><dt>Detected format</dt><dd>{job.diagnostics.detected_format}</dd></div>}
      {job.diagnostics?.detected_mime && <div><dt>Detected MIME</dt><dd>{job.diagnostics.detected_mime}</dd></div>}
      {job.diagnostics && Object.entries(job.diagnostics.tools).map(([tool, version]) =>
        <div key={tool}><dt>{tool}</dt><dd>{version}</dd></div>)}
      <div><dt>Attempts</dt><dd>{job.attempts}</dd></div>
      <div><dt>Elapsed to finish</dt><dd>{job.finished_at ? `${Math.max(0, Math.round((Date.parse(job.finished_at) - Date.parse(job.created_at)) / 1000))} s from creation` : "Unavailable until completion"}</dd></div>
      <div><dt>Retry</dt><dd>{job.state === "RETRY_WAIT" ? "Scheduled retry pending" : job.state === "FAILED" ? "A fresh job can be requested if authorized" : "No retry indicated"}</dd></div>
      <div><dt>State</dt><dd><span role="status"><Badge state={job.state} /></span></dd></div>
    </dl>
    {!complete && <Notice tone="warning">{job.state === "UNSUPPORTED" ? "The parser does not support this format." :
      job.state === "FAILED" ? "Extraction failed." : job.state === "CANCELLED" ? "Analysis was cancelled." : "Analysis is incomplete."}
      {job.failure_code && <> {label(job.failure_code)}.</>}</Notice>}
    {job.diagnostics?.warnings.length ? <Notice tone="warning">
      {job.diagnostics.warnings.map((warning) => label(warning)).join(" · ")}
    </Notice> : null}
    {complete && <>
      <h3>Findings and parser notes</h3>
      <Result query={results}>
        {Object.entries(kinds).map(([kind, title]) => <section key={kind} className="workbench-block">
          <h4>{title}</h4>
          {output.filter((finding) => finding.kind === kind).map((finding) => <dl key={finding.id} className="session-facts">
            {finding.fields.map((field, index) => <div key={index}><dt>{field.name}</dt><dd>{field.value}</dd></div>)}
          </dl>)}
          {!output.some((finding) => finding.kind === kind) && <p className="muted">No fields returned on this page.</p>}
        </section>)}
        {results.data?.next_cursor && <p>Showing the first 50 findings.</p>}
      </Result>
      <h3>Derived artifacts</h3>
      <Result query={artifacts}>
        {!artifacts.data?.items.length && <p>No derived artifacts returned.</p>}
        {artifacts.data?.items.filter((artifact) => artifact.job_id === job.id).map((artifact) => <article key={artifact.id} className="workbench-block record-panel">
          <h4>{artifact.media_type}</h4>
          <p>{artifact.tool} {artifact.tool_version} · {bytes(artifact.size_bytes)} · <Utc value={artifact.created_at} /></p>
          <dl className="session-facts">
            <div><dt>Artifact ID</dt><dd><code>{artifact.id}</code></dd></div>
            <div><dt>Source job</dt><dd><code>{artifact.job_id}</code></dd></div>
            <div><dt>Input SHA-256</dt><dd><TechnicalValue value={artifact.input_sha256} name="artifact source SHA-256" /></dd></div>
            <div><dt>Artifact SHA-256</dt><dd><TechnicalValue value={artifact.sha256} name="artifact SHA-256" /></dd></div>
          </dl>
          {data.downloadArtifact && <AttachmentDownload filename="derived-artifact.bin"
            load={() => data.downloadArtifact!(artifact.id)}>Download derived artifact</AttachmentDownload>}
        </article>)}
        {artifacts.data?.next_cursor && <p>Showing the first 50 artifacts.</p>}
      </Result>
    </>}
  </section>;
}
