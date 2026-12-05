"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, useRef, useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useForm } from "react-hook-form";
import { zodResolver } from "@hookform/resolvers/zod";
import { z } from "zod";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Notice } from "@/components/ui/notice";
import type { Data, UploadInput } from "@/lib/workspace-data";
import { useCaseAccess, useWorkbench } from "./data-provider";
import { Badge, RequestError, Result, TechnicalValue, Utc, bytes, label, useRequestKey } from "./shared";

const maxSize = 268435456;
const schema = z.object({
  label: z.string().trim().min(1, "Enter an evidence label.").max(200),
  source: z.string().trim().min(1, "Describe the source.").max(500),
  method: z.string().trim().min(1, "Enter an acquisition method.").max(100),
  notes: z.string().trim().max(2000),
  hash: z.string().trim().toLowerCase().refine((value) => !value || /^[0-9a-f]{64}$/.test(value), "Enter a 64-character SHA-256 digest."),
});
const terminal = ["COMPLETE", "INTERRUPTED", "FAILED_PERSISTENCE", "MISMATCH", "EXPIRED"];

export function Acquire({ caseId, retryId }: { caseId: string; retryId?: string }) {
  const { data, base } = useWorkbench();
  const router = useRouter();
  const access = useCaseAccess(caseId);
  const caseQuery = useQuery({ queryKey: ["case", caseId], queryFn: ({ signal }) => data.case(caseId, signal) });
  const selection = useQuery({ queryKey: ["acquisition-cases"], enabled: !retryId,
    queryFn: ({ signal }) => data.cases({ state: "OPEN", limit: 100, signal }) });
  const retry = useQuery({ queryKey: ["retry-target", caseId, retryId], enabled: !!retryId,
    queryFn: async ({ signal }) => {
      const item = await data.evidenceItem(retryId!, signal);
      return item.case_id === caseId && item.state === "INCOMPLETE" ? item : null;
    } });
  const choices = new Map(selection.data?.items.map((item) => [item.id, item.title]) ?? []);
  if (caseQuery.data) choices.set(caseId, caseQuery.data.title);

  return <section className="workbench-block">
    <Link href={`${base}/cases/${caseId}/evidence`}>Evidence vault</Link>
    <h1>{retryId ? "Retry evidence acquisition" : "Acquire evidence"}</h1>
    <Result query={caseQuery}>{caseQuery.data && <>
      <label className="case-select">Case<select className="input" value={caseId} disabled={!!retryId || selection.isPending}
        onChange={(event) => router.push(`${base}/cases/${event.target.value}/acquire`)}>
        {[...choices].map(([id, title]) => <option key={id} value={id}>{title}</option>)}
      </select></label>
      {selection.isError && <RequestError error={selection.error} retry={() => void selection.refetch()} />}
      {!retryId && selection.data?.next_cursor && <p className="muted">More cases are available from the <Link href={`${base}/cases`}>case list</Link>.</p>}
      {data.caseAccess && access.query.isPending ? <p role="status">Checking case permissions…</p> :
        access.query.isError ? <RequestError error={access.query.error} retry={() => void access.query.refetch()} /> :
        !access.allows("evidence.acquire") ? <Notice tone="warning">Your case role cannot acquire evidence.</Notice> :
        caseQuery.data.state !== "OPEN" ?
        <Notice tone="warning">Evidence can only be acquired in an open case.</Notice> :
        retryId ? <Result query={retry}>{retry.data ? <UploadForm key={retryId} caseId={caseId} retry={retry.data} /> :
          <Notice tone="warning">This record is unavailable or cannot start a fresh attempt.</Notice>}</Result> :
          <UploadForm key={caseId} caseId={caseId} />}
    </>}</Result>
  </section>;
}

function UploadForm({ caseId, retry }: { caseId: string; retry?: Data["Evidence"] }) {
  const { data, base, synthetic } = useWorkbench();
  const router = useRouter();
  const client = useQueryClient();
  const keyFor = useRequestKey();
  const controller = useRef<AbortController | null>(null);
  const mounted = useRef(false);
  const [file, setFile] = useState<File>();
  const [fileError, setFileError] = useState("");
  const [error, setError] = useState<unknown>();
  const [sent, setSent] = useState<number | null>(null);
  const [phase, setPhase] = useState<"idle" | "reserving" | "sending">("idle");
  const { register, handleSubmit, formState: { errors } } = useForm({
    resolver: zodResolver(schema), defaultValues: { label: retry?.label ?? "", source: "", method: "", notes: "", hash: "" },
  });
  useEffect(() => {
    mounted.current = true;
    return () => { mounted.current = false; controller.current?.abort(); };
  }, []);

  const publicDemo = base.startsWith("/demo/");

  const total = file?.size ?? 0;
  const sentBytes = sent === null ? null : Math.min(Math.max(sent, 0), total);
  const uploadingBytes = phase === "sending" && !synthetic && sentBytes !== null && total > 0;
  const transferMessage = phase === "reserving" ? "Reserving upload…" : phase === "sending" ?
    synthetic ? "Submitting synthetic file metadata…" :
      !uploadingBytes ? "Sending file. Transfer progress may be unavailable…" :
        sentBytes === total ? "File bytes sent. Waiting for server status…" : "Sending file…" : "";

  return <form method="post" className="record-form" noValidate onSubmit={(event) => void handleSubmit(async (values) => {
    if (controller.current) return;
    if (!file || file.size > maxSize || !file.name.trim() || file.name.length > 255 || /[\x00-\x1f\x7f]/.test(file.name)) {
      setFileError(!file ? "Choose one file." : file.size > maxSize ? "Choose a file up to 256 MiB." : "Choose a file with a valid name up to 255 characters.");
      document.getElementById("evidence-file")?.focus();
      return;
    }
    const transfer = new AbortController();
    controller.current = transfer;
    const input: UploadInput = {
      label: values.label, filename: file.name, declared_source: values.source, method: values.method,
      notes: values.notes || null, declared_size_bytes: file.size, declared_sha256: values.hash || null,
      declared_mime_type: file.type.length <= 127 && /^[A-Za-z0-9!#$&^_.+-]+\/[A-Za-z0-9!#$&^_.+-]+$/.test(file.type)
        ? file.type : undefined,
    };
    setError(undefined);
    setPhase("reserving");
    let id: string | undefined;
    let unknown = false;
    try {
      const key = keyFor({ caseId, retry: retry?.id, version: retry?.version, input });
      const attempt = retry ? await data.retryAcquisition(retry, input, key) : await data.acquire(caseId, input, key);
      id = attempt.id;
      // Replayed reservations can already be terminal or claimed. Only send for CREATED.
      if (attempt.state === "CREATED" && !transfer.signal.aborted) {
        setSent(null);
        setPhase("sending");
        await data.upload(id, file, setSent, transfer.signal);
      }
    } catch (problem) {
      if (id) unknown = true;
      else if (mounted.current) setError(problem);
    } finally {
      if (mounted.current) {
        if (id) {
          void client.invalidateQueries({ queryKey: ["evidence", caseId] });
          router.replace(`${base}/attempts/${id}${unknown ? "?transfer=uncertain" : ""}`);
        } else {
          controller.current = null;
          setPhase("idle");
        }
      }
    }
  })(event)}>
    {synthetic && !publicDemo && <Notice tone="warning">This fixture reads file metadata. The file bytes stay on your device.</Notice>}
    <p className="muted">{publicDemo
      ? "Generate the built-in synthetic sample. Evidence bytes remain in browser memory."
      : "Choose one file up to 256 MiB. An interrupted transfer requires a fresh attempt from byte zero."}</p>
    {error !== undefined && <RequestError error={error} />}
    <fieldset disabled={phase !== "idle"} className="record-form">
      <label>Evidence label<Input {...register("label")} required readOnly={!!retry} maxLength={200}
        aria-invalid={!!errors.label} aria-describedby={errors.label ? "upload-error-label" : undefined} /></label>
      <label>Declared source<Input {...register("source")} required maxLength={500}
        aria-invalid={!!errors.source} aria-describedby={errors.source ? "upload-error-source" : undefined} /></label>
      <label>Acquisition method<Input {...register("method")} required maxLength={100}
        aria-invalid={!!errors.method} aria-describedby={errors.method ? "upload-error-method" : undefined} /></label>
      <label>Acquisition notes (optional)<textarea className="input" rows={4} maxLength={2000} {...register("notes")} /></label>
      <label>Declared SHA-256 (optional)<Input {...register("hash")} maxLength={64} spellCheck={false}
        aria-invalid={!!errors.hash} aria-describedby={errors.hash ? "upload-error-hash" : undefined} /></label>
      {Object.values(errors).some((issue) => issue?.message) && <Notice tone="error" announce>
        {Object.entries(errors).map(([name, issue]) => <p id={`upload-error-${name}`} key={name}>{issue.message}</p>)}
      </Notice>}
      {publicDemo ? <>
        <Notice tone="warning">
          Only the built-in synthetic sample can be acquired
          in the public demo. No files are uploaded to a server.
        </Notice>
        <Button type="button" variant="secondary"
          onClick={() => {
            const sample = new File(
              [
                "EviNexus synthetic evidence sample.\\n" +
                "Classification: SYNTHETIC\\n" +
                "Purpose: Public portfolio demonstration.\\n"
              ],
              "synthetic-demo-evidence.txt",
              { type: "text/plain" }
            );

            setFile(sample);
            setFileError("");
          }}>
          Generate synthetic sample
        </Button>
      </> : <>
      <label>File<Input id="evidence-file" type="file" required aria-invalid={!!fileError}
        aria-describedby={fileError ? "file-error" : undefined}
        onChange={(event) => { setFile(event.target.files?.[0]); setFileError(""); }} /></label>
      </>}
      {fileError && <p id="file-error" className="field-error" role="alert">{fileError}</p>}
      {file && <p className="muted">{file.name} · {bytes(file.size)}</p>}
      <Button type="submit">{publicDemo ? "Register synthetic evidence" : retry ? "Start fresh attempt" : "Reserve and upload"}</Button>
    </fieldset>
    <p role="status">{transferMessage}</p>
    {phase === "sending" && <div className="progress-block">
      {uploadingBytes && <>
        <label htmlFor="transfer-progress">File bytes sent</label>
        <progress id="transfer-progress" max={total} value={sentBytes}
          aria-valuetext={`${bytes(sentBytes)} of ${bytes(total)}`} />
      </>}
      <Button variant="secondary" onClick={() => controller.current?.abort()}>Stop sending</Button>
    </div>}
  </form>;
}

export function AttemptView({ id, uncertain }: { id: string; uncertain: boolean }) {
  const { data, base, synthetic } = useWorkbench();
  const query = useQuery({
    queryKey: ["acquisition", id],
    queryFn: ({ signal }) => data.acquisition(id, signal),
    refetchInterval: ({ state }) => state.status === "error" || state.dataUpdateCount >= 120 || terminal.includes(state.data?.state ?? "") ? false : 3000,
  });
  const attempt = query.data;
  const retryState = attempt && ["INTERRUPTED", "FAILED_PERSISTENCE", "EXPIRED"].includes(attempt.state);
  const item = useQuery({
    queryKey: ["acquired-evidence", attempt?.evidence_id], enabled: !!attempt && (!!retryState || attempt.state === "COMPLETE"),
    queryFn: ({ signal }) => data.evidenceItem(attempt!.evidence_id, signal),
  });
  return <section className="workbench-block">
    <Link href={`${base}/cases`}>Cases</Link><h1>Acquisition attempt</h1>
    {uncertain && (!attempt || !terminal.includes(attempt.state)) &&
      <Notice tone="warning">The transfer response was interrupted. Check the server state before starting another upload.</Notice>}
    <Result query={query}>{attempt && <>
      <div role="status"><Badge state={attempt.state} /></div>
      <dl className="session-facts">
        <div><dt>Attempt ID</dt><dd><TechnicalValue value={attempt.id} name="attempt ID" /></dd></div>
        <div><dt>File</dt><dd>{attempt.filename}</dd></div>
        <div><dt>Updated</dt><dd><Utc value={attempt.updated_at} /></dd></div>
        {!terminal.includes(attempt.state) && <div><dt>Upload deadline</dt><dd><Utc value={attempt.expires_at} /></dd></div>}
      </dl>
      {attempt.workflow_reason && <Notice tone="warning">{label(attempt.workflow_reason)}{attempt.review_deadline && <> until <Utc value={attempt.review_deadline} /></>}</Notice>}
      {attempt.state === "VERIFYING" && <p>{synthetic ? "This synthetic attempt models pending verification." : "Upload received. The server has not yet confirmed stored bytes."}</p>}
      {attempt.state === "COMPLETE" && <Notice>{synthetic ? "Synthetic completion example." : "The server confirmed acquisition completion."}</Notice>}
      {attempt.state === "MISMATCH" && <Notice tone="error">The server reported a mismatch. Keep this item restricted. Submit any replacement as a separate evidence record.</Notice>}
      {retryState && <Notice tone="warning">This attempt ended. A fresh attempt starts from byte zero after the server permits retry.
        {attempt.failure_code && <p>{label(attempt.failure_code)}</p>}
      </Notice>}
      {attempt.state === "COMPLETE" && item.data && <Link
        href={`${base}/cases/${item.data.case_id}/evidence/${item.data.id}?attempt=${id}`}>Open evidence and acquisition details</Link>}
      {retryState && item.isError && <RequestError error={item.error} retry={() => void item.refetch()} />}
      {retryState && item.data?.state === "INCOMPLETE" && <Button asChild>
        <Link href={`${base}/cases/${item.data.case_id}/acquire/${item.data.id}`}>Prepare fresh attempt</Link>
      </Button>}
      <Button variant="secondary" disabled={query.isFetching} onClick={() => void query.refetch()}>Check attempt status</Button>
    </>}</Result>
  </section>;
}
