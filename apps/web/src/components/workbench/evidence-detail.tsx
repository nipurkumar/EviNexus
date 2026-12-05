"use client";

import Link from "next/link";
import { useEffect, useState, type ReactNode } from "react";
import { useSearchParams } from "next/navigation";
import { Tabs } from "radix-ui";
import { useQuery, useQueryClient, useMutation } from "@tanstack/react-query";
import type { Data } from "@/lib/workspace-data";
import { Button } from "@/components/ui/button";
import { Notice } from "@/components/ui/notice";
import { useCaseAccess, useWorkbench } from "./data-provider";
import { Badge, RequestError, Result, TechnicalValue, Utc, bytes, label, useRequestKey } from "./shared";
import { AttachmentDownload } from "./download";
import { CustodyPanel } from "./custody";
import { AnalysisPanel } from "./analysis";

export function EvidenceDetail({ caseId, id }: { caseId: string; id: string }) {
  const { data, base } = useWorkbench();
  const attemptId = useSearchParams().get("attempt");
  const query = useQuery({ queryKey: ["evidence-item", caseId, id], queryFn: async ({ signal }) => {
    const item = await data.evidenceItem(id, signal);
    return item.case_id === caseId ? item : null;
  } });
  const item = query.data;
  return <Result query={query}>{item ? <section className="workbench-block">
    <Link href={`${base}/cases/${caseId}/evidence`}>Evidence vault</Link>
    <div className="record-heading"><h1>{item.label}</h1><Badge state={item.state} /></div>
    <Tabs.Root defaultValue="overview" className="workbench-block">
      <Tabs.List aria-label="Evidence sections" className="record-tabs">
        <Tabs.Trigger value="overview">Overview and integrity</Tabs.Trigger>
        <Tabs.Trigger value="custody">Chain of custody</Tabs.Trigger>
        <Tabs.Trigger value="analysis">Forensic analysis</Tabs.Trigger>
      </Tabs.List>
      <Tabs.Content value="overview" className="workbench-block">
        <Integrity item={item}>
          <Overview item={item} attemptId={attemptId} />
        </Integrity>
      </Tabs.Content>
      <Tabs.Content value="custody"><CustodyPanel item={item} /></Tabs.Content>
      <Tabs.Content value="analysis"><AnalysisPanel item={item} /></Tabs.Content>
    </Tabs.Root>
  </section> : <Notice tone="warning">This record is unavailable or outside your workspace.</Notice>}</Result>;
}

function Overview({ item, attemptId }: { item: Data["Evidence"]; attemptId: string | null }) {
  const { data } = useWorkbench();
  const attempt = useQuery({ queryKey: ["evidence-acquisition-source", item.id, attemptId], enabled: !!attemptId,
    queryFn: async ({ signal }) => {
      const record = await data.acquisition(attemptId!, signal);
      return record.evidence_id === item.id ? record : null;
    } });
  const access = useCaseAccess(item.case_id);
  const source = attempt.data;
  return <section className="workbench-block">
    <h2>Preservation record</h2>
    <dl className="session-facts">
      <div><dt>Evidence ID</dt><dd><TechnicalValue value={item.id} name="evidence ID" /></dd></div>
      <div><dt>Case ID</dt><dd><code>{item.case_id}</code></dd></div>
      <div><dt>Storage status</dt><dd><Badge state={item.state} /></dd></div>
      <div><dt>Recorded SHA-256</dt><dd><TechnicalValue value={item.sha256} name="SHA-256" /></dd></div>
      <div><dt>Size</dt><dd>{bytes(item.size_bytes)}{item.size_bytes !== null && item.size_bytes >= 1024 && ` (${item.size_bytes} bytes)`}</dd></div>
      <div><dt>Recorded</dt><dd><Utc value={item.created_at} /></dd></div>
    </dl>
    <h2>Acquisition and source</h2>
    {attemptId ? <Result query={attempt}>{source ? <dl className="session-facts">
      <div><dt>Attempt ID</dt><dd><code>{source.id}</code></dd></div>
      <div><dt>Actor</dt><dd><code>{source.actor_id}</code></dd></div>
      <div><dt>Original filename</dt><dd>{source.filename}</dd></div>
      <div><dt>Declared source</dt><dd>{source.declared_source}</dd></div>
      <div><dt>Method</dt><dd>{source.method}</dd></div>
      <div><dt>Notes</dt><dd>{source.notes ?? "None recorded"}</dd></div>
      <div><dt>Declared SHA-256</dt><dd><TechnicalValue value={source.declared_sha256} name="declared SHA-256" /></dd></div>
      <div><dt>Attempt state</dt><dd><Badge state={source.state} /></dd></div>
    </dl> : <p>Acquisition details are unavailable for this evidence.</p>}</Result> :
      <p className="muted">Open this record from an acquisition attempt to see its declared source and acquisition details.</p>}
    {data.downloadOriginal && access.allows("evidence.download") &&
      ["AVAILABLE", "ARCHIVED"].includes(item.state) && <AttachmentDownload
        filename={source?.filename ?? "original-evidence.bin"} load={() => data.downloadOriginal!(item.id)}>
        Download original
      </AttachmentDownload>}
    <Notice>Original files are available as attachments when your case permissions and the current evidence state permit it.</Notice>
  </section>;
}

function observation(check: Data["IntegrityCheck"], item: Data["Evidence"]) {
  if (check.outcome === "MATCH") return check.finished_at && check.observed_sha256 && check.observed_sha256 === item.sha256
    ? "Verified observation" : "Recorded match";
  if (check.outcome === "MISMATCH") return "Hash mismatch";
  if (check.outcome === "UNAVAILABLE") return "Unable to verify";
  if (check.state === "FAILED") return "Verification failed";
  if (check.state === "CANCELLED") return "Verification cancelled";
  if (["QUEUED", "RUNNING", "RETRY_WAIT"].includes(check.state)) return "Verification pending";
  return "Integrity unknown";
}

const active = (state: string | undefined) => ["QUEUED", "RUNNING", "RETRY_WAIT"].includes(state ?? "");

function Integrity({ item, children }: { item: Data["Evidence"]; children: ReactNode }) {
  const { data } = useWorkbench();
  const access = useCaseAccess(item.case_id);
  const queryClient = useQueryClient();
  const keyFor = useRequestKey();
  const [selected, select] = useState<string>();
  const [requested, setRequested] = useState<string>();
  const [cursor, setCursor] = useState<string>();
  const latest = useQuery({ queryKey: ["integrity-history", item.id, undefined],
    queryFn: ({ signal }) => data.checks(item.id, { limit: 25, signal }) });
  const older = useQuery({ queryKey: ["integrity-history", item.id, "older", cursor], enabled: !!cursor,
    queryFn: ({ signal }) => data.checks(item.id, { limit: 25, cursor, signal }) });
  const history = cursor ? older : latest;
  const newest = latest.isError ? undefined : latest.data?.items[0];
  const newestState = newest?.outcome ?? (newest && (active(newest.state) || newest.state === "FAILED") ? newest.state : "UNKNOWN");
  const check = useQuery({ queryKey: ["integrity-result", selected], enabled: !!selected,
    queryFn: ({ signal }) => data.check(selected!, signal),
    refetchInterval: ({ state }) => state.dataUpdateCount < 120 && active(state.data?.state) ? 3000 : false,
  });
  const create = useMutation({
    mutationFn: () => data.requestCheck(item.id, keyFor({ id: item.id, previous: requested })),
    onSuccess: (result) => {
      setRequested(result.id);
      select(result.id);
      setCursor(undefined);
      queryClient.setQueryData(["integrity-result", result.id], result);
      void queryClient.invalidateQueries({ queryKey: ["integrity-history", item.id] });
    },
  });
  const current = check.data?.evidence_id === item.id ? check.data : undefined;
  useEffect(() => {
    if (!current || active(current.state)) return;
    void queryClient.invalidateQueries({ queryKey: ["integrity-history", item.id] });
    void queryClient.invalidateQueries({ queryKey: ["evidence-item", item.case_id, item.id] });
  }, [current, item.case_id, item.id, queryClient]);

  return <>
    <section className="integrity-summary" aria-labelledby="latest-integrity-heading">
      <h2 id="latest-integrity-heading">Latest recorded integrity check</h2>
      {latest.isPending ? <p className="muted" role="status">Loading check status…</p> : newest ? <div className="integrity-summary-result">
        <Badge state={newestState} text={newest.outcome === "MATCH" ? "Matching check" : observation(newest, item)} />
        <Utc value={newest.finished_at ?? newest.created_at} />
      </div> : <div className="integrity-summary-result">
        <Badge state="UNKNOWN" />
        <p className="muted">{latest.isError ? "Checks could not be loaded." : "No verification observations recorded."}</p>
      </div>}
    </section>
    {children}
    <section className="workbench-block">
      <div className="record-heading"><h2>Integrity verification</h2>
        <Button disabled={!access.allows("integrity.verify") || create.isPending || (!!selected && check.isPending)
          || active(current?.state) || ["PENDING", "INCOMPLETE"].includes(item.state)}
          onClick={() => create.mutate()}>Request verification</Button></div>
      <p className="muted">A verified observation records a byte comparison at check time. Evidence availability is a separate status.</p>
      {create.isError && <RequestError error={create.error} />}
      <Result query={history}>
        {history.data?.items.length ? <ol className="dashboard-events">
          {history.data.items.map((row) => <li key={row.id}>
            <Button variant="quiet" onClick={() => select(row.id)}>{observation(row, item)}</Button>
            <Utc value={row.finished_at ?? row.created_at} />
          </li>)}
        </ol> : <p className="record-empty">{cursor ? "No observations on this page." : "Never verified. No verification observations returned."}</p>}
        <div className="record-actions">
          {cursor && <Button variant="secondary" onClick={() => setCursor(undefined)}>First page</Button>}
          {history.data?.next_cursor && <Button variant="secondary" onClick={() => setCursor(history.data!.next_cursor!)}>Older checks</Button>}
        </div>
      </Result>
      {selected && <Result query={check}>{current ? <section className="workbench-block record-panel">
        <h3>Verification result</h3><p role="status">{observation(current, item)}</p>
        <dl className="session-facts">
          <div><dt>Check ID</dt><dd><code>{current.id}</code></dd></div>
          <div><dt>Lifecycle</dt><dd><Badge state={current.state} /></dd></div>
          <div><dt>Observed SHA-256</dt><dd><TechnicalValue value={current.observed_sha256} name="observed SHA-256" /></dd></div>
          <div><dt>Observed size</dt><dd>{bytes(current.observed_size_bytes)}</dd></div>
          {current.finished_at && <div><dt>Compared at</dt><dd><Utc value={current.finished_at} /></dd></div>}
          {current.failure_code && <div><dt>Failure</dt><dd>{label(current.failure_code)}</dd></div>}
        </dl>
        <Button variant="secondary" onClick={() => { void check.refetch(); void history.refetch();
          void queryClient.invalidateQueries({ queryKey: ["evidence-item", item.case_id, item.id] }); }}>Refresh result</Button>
      </section> : <p>Check details are unavailable for this evidence.</p>}</Result>}
    </section>
  </>;
}
