"use client";

import { useState, useRef, type ReactNode } from "react";
import { useSearchParams } from "next/navigation";
import { AlertDialog, Tooltip } from "radix-ui";
import { Check, CircleAlert, Clock3, Copy, Minus } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Notice } from "@/components/ui/notice";
import { ApiError } from "@/lib/api";

const labels: Record<string, string> = {
  AVAILABLE: "Available", QUARANTINED: "Quarantined", INCOMPLETE: "Incomplete", PENDING: "Pending",
  ARCHIVED: "Archived", UNAVAILABLE: "Unavailable", OPEN: "Open", CLOSED: "Closed",
  VERIFYING: "Verifying stored bytes", STREAMING: "Receiving bytes", CREATED: "Awaiting file",
  COMPLETE: "Complete", INTERRUPTED: "Interrupted", FAILED_PERSISTENCE: "Storage failed",
  MISMATCH: "Hash mismatch", EXPIRED: "Expired", MATCH: "Matching check", UNKNOWN: "Integrity unknown",
  QUEUED: "Queued", RUNNING: "Running", FAILED: "Failed", RETRY_WAIT: "Waiting to retry",
  SUCCEEDED: "Succeeded", CANCELLED: "Cancelled", UNSUPPORTED: "Unsupported",
};

export function label(state: string) {
  return labels[state] ?? state.toLowerCase().replaceAll("_", " ");
}

export function Badge({ state, text }: { state: string; text?: string }) {
  const danger = ["QUARANTINED", "MISMATCH", "FAILED", "FAILED_PERSISTENCE"].includes(state);
  const warning = ["INTERRUPTED", "INCOMPLETE", "UNAVAILABLE", "RETRY_WAIT", "EXPIRED"].includes(state);
  const success = ["MATCH", "SUCCEEDED", "COMPLETE"].includes(state);
  const pending = ["PENDING", "QUEUED", "RUNNING", "VERIFYING", "STREAMING", "CREATED"].includes(state);
  const tone = danger ? "error" : warning ? "warning" : success ? "success" : pending ? "info" : "neutral";
  const Icon = danger || warning ? CircleAlert : success ? Check : pending ? Clock3 : Minus;
  return <span className={`record-badge record-badge-${tone}`}><Icon aria-hidden="true" size={14} />{text ?? label(state)}</span>;
}

export function Utc({ value }: { value: string }) {
  const date = new Date(value);
  if (!Number.isFinite(date.getTime())) return <span className="muted">Time unavailable</span>;
  return <time className="technical" dateTime={value}>{date.toISOString().slice(0, 16).replace("T", " ")} UTC</time>;
}

export function bytes(size: number | null) {
  if (size === null) return "Unavailable";
  if (size < 1024) return `${size} B`;
  return size < 1048576 ? `${(size / 1024).toFixed(1)} KiB` : `${(size / 1048576).toFixed(1)} MiB`;
}

export function TechnicalValue({ value, name }: { value: string | null; name: string }) {
  const [message, setMessage] = useState("");
  return value === null ? <span className="muted">Unavailable</span> : <span className="technical-value">
    <code>{value}</code>
    <Tooltip.Root>
      <Tooltip.Trigger asChild>
        <Button variant="quiet" aria-label={`Copy ${name}`}
          onClick={() => void Promise.resolve().then(() => navigator.clipboard.writeText(value))
            .then(() => setMessage("Copied"), () => setMessage("Copy unavailable. Select the value to copy it."))}>
          <Copy aria-hidden="true" size={16} />
        </Button>
      </Tooltip.Trigger>
      <Tooltip.Portal><Tooltip.Content className="technical-tooltip" side="top" sideOffset={4}>
        Copy to clipboard
      </Tooltip.Content></Tooltip.Portal>
    </Tooltip.Root>
    <small role="status">{message}</small>
  </span>;
}

export function DataTable({ name, columns, children, sort, descriptionId }: {
  name: string; columns: string[]; children: ReactNode; sort?: "newest" | "oldest"; descriptionId?: string;
}) {
  return <div className="record-scroll" role="region" aria-label={name} aria-describedby={descriptionId} tabIndex={0}>
    <table className="record-table"><caption className="sr-only">{name}</caption>
      <thead><tr>{columns.map((heading) => <th key={heading} scope="col"
        aria-sort={heading === "Recorded" && sort ? sort === "newest" ? "descending" : "ascending" : undefined}>{heading}</th>)}</tr></thead>
      <tbody>{children}</tbody>
    </table>
  </div>;
}

export function errorMessage(error: unknown) {
  if (error instanceof ApiError) {
    if (error.status === 403) return "Your current permissions do not allow this action.";
    if (error.status === 404) return "This record is unavailable or outside your workspace.";
    if (error.status === 409 || error.status === 412) return "The record changed or is not in the required state. Refresh before trying again.";
    if (error.status === 422) return "The service rejected these details. Check the fields and try again.";
    if (error.status === 429) return "A service or upload limit was reached. Wait before trying again.";
  }
  return "The service could not complete this request.";
}

export function RequestError({ error, retry }: { error: unknown; retry?: () => void }) {
  const correlation = error instanceof ApiError ? error.correlationId : undefined;
  return <Notice tone="error" announce>{errorMessage(error)}
    {correlation && <p>Reference <code>{correlation}</code></p>}
    {retry && <Button variant="secondary" onClick={retry}>Retry</Button>}
  </Notice>;
}

export function Result({ query, children }: {
  query: { isPending: boolean; isError: boolean; error: unknown; refetch: () => unknown }; children: ReactNode;
}) {
  if (query.isPending) return <p role="status" className="record-empty">Loading records…</p>;
  if (query.isError) return <RequestError error={query.error} retry={() => void query.refetch()} />;
  return children;
}

export function useListControls() {
  const params = useSearchParams();
  const state = params.get("state") ?? "";
  const sort = params.get("sort") === "oldest" ? "oldest" as const : "newest" as const;
  const rawLimit = Number(params.get("limit"));
  const limit = [25, 50, 100].includes(rawLimit) ? rawLimit : 50;
  const [position, setPosition] = useState<{ scope: string; cursors: string[] }>({ scope: "", cursors: [] });
  const scope = params.toString();
  const cursors = position.scope === scope ? position.cursors : [];
  function update(name: string, value: string) {
    const next = new URLSearchParams(params.toString());
    if (value) next.set(name, value);
    else next.delete(name);
    setPosition({ scope: "", cursors: [] });
    window.history.replaceState(null, "", `?${next}`);
  }
  return {
    options: { state, sort, limit, cursor: cursors.at(-1) },
    page: cursors.length + 1, update,
    reset: () => setPosition({ scope, cursors: [] }),
    previous: () => setPosition({ scope, cursors: cursors.slice(0, -1) }),
    next: (cursor: string) => setPosition({ scope, cursors: [...cursors, cursor] }),
  };
}

type Controls = ReturnType<typeof useListControls>;

export function TableToolbar({ controls, states, search, setSearch }: {
  controls: Controls; states: readonly string[]; search?: string; setSearch?: (value: string) => void;
}) {
  return <div className="table-toolbar">
    {states.length > 0 && <label>State<select className="input" value={controls.options.state} onChange={(event) => controls.update("state", event.target.value)}>
      <option value="">All states</option>{states.map((state) => <option key={state} value={state}>{label(state)}</option>)}
    </select></label>}
    <label>Order<select className="input" value={controls.options.sort} onChange={(event) => controls.update("sort", event.target.value)}>
      <option value="newest">Newest first</option><option value="oldest">Oldest first</option>
    </select></label>
    <label>Rows per page<select className="input" value={controls.options.limit} onChange={(event) => controls.update("limit", event.target.value)}>
      {[25, 50, 100].map((size) => <option key={size}>{size}</option>)}
    </select></label>
    {setSearch && <label className="page-search">Find on this page<Input type="search" value={search}
      onChange={(event) => setSearch(event.target.value)} autoComplete="off" /></label>}
  </div>;
}

export function Pager({ controls, cursor, count, filtered }: {
  controls: Controls; cursor?: string | null; count: number; filtered?: number;
}) {
  return <div className="record-pager">
    <Button variant="secondary" disabled={controls.page === 1} onClick={controls.previous}>Previous</Button>
    <p role="status">Page {controls.page} · {filtered === undefined ? count : `${filtered} of ${count}`} on this page</p>
    <Button variant="secondary" disabled={!cursor} onClick={() => cursor && controls.next(cursor)}>Next</Button>
  </div>;
}

export function Confirm({ trigger, title, description, action, disabled, onConfirm }: {
  trigger: string; title: string; description: string; action: string; disabled?: boolean; onConfirm: () => void;
}) {
  const [pointerEntry, setPointerEntry] = useState(false);
  return <AlertDialog.Root>
    <AlertDialog.Trigger asChild><Button variant="secondary" disabled={disabled}
      onClick={(event) => setPointerEntry(event.detail > 0)}>{trigger}</Button></AlertDialog.Trigger>
    <AlertDialog.Portal>
      <AlertDialog.Overlay className="drawer-overlay" data-pointer-entry={pointerEntry ? "" : undefined} />
      <AlertDialog.Content className="confirm-dialog" data-pointer-entry={pointerEntry ? "" : undefined}>
        <AlertDialog.Title className="text-xl">{title}</AlertDialog.Title>
        <AlertDialog.Description>{description}</AlertDialog.Description>
        <div className="record-actions">
          <AlertDialog.Cancel asChild><Button variant="secondary">Cancel</Button></AlertDialog.Cancel>
          <AlertDialog.Action asChild><Button onClick={onConfirm}>{action}</Button></AlertDialog.Action>
        </div>
      </AlertDialog.Content>
    </AlertDialog.Portal>
  </AlertDialog.Root>;
}

export function useRequestKey() {
  const ref = useRef<{ payload: string; key: string } | null>(null);
  return (payload: unknown) => {
    const serialized = JSON.stringify(payload);
    if (ref.current?.payload !== serialized) ref.current = { payload: serialized, key: crypto.randomUUID() };
    return ref.current.key;
  };
}
