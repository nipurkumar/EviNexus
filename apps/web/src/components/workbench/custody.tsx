"use client";

import { useState } from "react";
import { fixtureActors } from "@/lib/fixtures/workspace";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { z } from "zod";
import type { Data } from "@/lib/workspace-data";
import { ApiError } from "@/lib/api-error";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { useCaseAccess, useWorkbench } from "./data-provider";
import { Badge, Confirm, RequestError, Result, TechnicalValue, Utc, label, useRequestKey } from "./shared";

const eventPayload = z.object({
  actor: z.union([z.string().max(128), z.object({ user_id: z.string().max(128).optional(),
    service: z.string().max(128).optional(), service_code: z.string().max(128).optional() })]).optional(),
  payload: z.object({ reason: z.string().max(1000).optional(), transfer_id: z.uuid().optional() }).optional(),
});
const decisionLabels = { accept: "Accept transfer", decline: "Decline transfer", cancel: "Cancel transfer" } as const;

function context(event: Data["LedgerEvent"]) {
  if (event.canonical_base64.length > 32768) return undefined;
  try {
    const bytes = Uint8Array.from(atob(event.canonical_base64), (character) => character.charCodeAt(0));
    const parsed = eventPayload.safeParse(JSON.parse(new TextDecoder("utf-8", { fatal: true }).decode(bytes)));
    if (!parsed.success) return undefined;
    const { actor, payload } = parsed.data;
    return { actor: typeof actor === "string" ? actor : actor?.user_id ?? actor?.service ?? actor?.service_code, payload };
  } catch { return undefined; }
}

export function CustodyPanel({ item }: { item: Data["Evidence"] }) {
  const { data, actorId, base } = useWorkbench();
  const publicDemo = base.startsWith("/demo/");
  const access = useCaseAccess(item.case_id);
  const client = useQueryClient();
  const keyFor = useRequestKey();
  const [recipient, setRecipient] = useState("");
  const [reason, setReason] = useState("");
  const [cursor, setCursor] = useState<string>();
  const [receipt, setReceipt] = useState("");
  const events = useQuery({ queryKey: ["custody", item.id, cursor],
    queryFn: ({ signal }) => data.custody(item.id, { cursor, limit: 25, signal }) });
  const transfers = useQuery({ queryKey: ["transfers", item.id],
    queryFn: ({ signal }) => data.transfers(item.id, { limit: 50, signal }) });
  const caseQuery = useQuery({ queryKey: ["case", item.case_id], queryFn: ({ signal }) => data.case(item.case_id, signal) });
  const mutation = useMutation({
    onMutate: () => { setReceipt(""); },
    mutationFn: async (intent: { transfer: Data["Transfer"]; action: Data["TransferDecision"]["action"] } | null) => {
      const input = { reason: reason.trim() };
      if (intent && Date.parse(intent.transfer.expires_at) <= Date.now()) throw new ApiError(409, "TRANSFER_EXPIRED");
      if (intent) return data.decideTransfer(intent.transfer, { ...input, action: intent.action }, keyFor({
        id: intent.transfer.id, version: intent.transfer.version, action: intent.action, ...input,
      }));
      return data.proposeTransfer(item.id, { ...input, recipient_id: recipient }, keyFor({ id: item.id, recipient, ...input }));
    },
    onSuccess: async (result) => {
      setReceipt(`Transfer ${label(result.state).toLowerCase()}.`);
      setReason("");
      await Promise.all([client.invalidateQueries({ queryKey: ["transfers", item.id] }),
        client.invalidateQueries({ queryKey: ["custody", item.id] }),
        client.invalidateQueries({ queryKey: ["evidence-item", item.case_id, item.id] })]);
    },
  });
  const open = access.allows("custody.transfer") && item.state === "AVAILABLE" && caseQuery.data?.state === "OPEN";
  const proposals = transfers.data?.items.filter((row) => row.evidence_id === item.id) ?? [];
  const canPropose = open && item.holder_id === actorId && !proposals.some((row) => row.state === "PROPOSED");
  const decisions = proposals.map((row) => {
    const pending = open && row.state === "PROPOSED";
    const recipient = row.to_user_id === actorId && (!row.recovery || !!row.recovery_approved_at);
    const actions = pending ? recipient ? ["accept", "decline"] as const :
      row.from_user_id === actorId && !row.recovery ? ["cancel"] as const : [] : [];
    return { row, actions };
  });
  const validReason = reason.trim().length > 0 && reason.trim().length <= 1000;

  return <section className="workbench-block">
    <h2>Chain of custody</h2>
    {publicDemo && <p className="muted">
      Custody events generated here are temporary simulations.
      Historical custody records were not included in the public
      dataset. These events are not trusted forensic ledger records.
    </p>}

    <p>Current holder: {item.holder_id ? <code>{item.holder_id}</code> : "No holder recorded"}</p>
    <Result query={events}>
      {events.data?.items.length ? <ol className="custody-timeline">{events.data.items.map((event) => {
        const details = context(event);
        return <li key={event.id}>
          <div className="record-heading"><strong>#{event.sequence} {label(event.event_type)}</strong><Utc value={event.occurred_at} /></div>
          <p>Actor: {details?.actor ? <code>{details.actor}</code> : "Unavailable in event context"}</p>
          {details?.payload?.reason && <p>{details.payload.reason}</p>}
          {details?.payload?.transfer_id && <div>Transfer ID <TechnicalValue value={details.payload.transfer_id} name="transfer ID" /></div>}
        </li>;
      })}</ol> : <p className="record-empty">No custody events returned.</p>}
      <div className="record-actions">
        {cursor && <Button variant="secondary" onClick={() => setCursor(undefined)}>Latest events</Button>}
        {events.data?.next_cursor && <Button variant="secondary" onClick={() => setCursor(events.data!.next_cursor!)}>Older events</Button>}
      </div>
    </Result>
    <h2>Custody transfers</h2>
    {mutation.isError && <RequestError error={mutation.error} />}
    <div role="status">{receipt}</div>
    <Result query={transfers}>
      {!proposals.length && <p>No transfer requests returned.</p>}
      {(canPropose || decisions.some(({ actions }) => actions.length > 0)) &&
        <label className="case-select">Transfer reason<Input required maxLength={1000} value={reason} onChange={(event) => setReason(event.target.value)} /></label>}
      {canPropose && <div className="record-form">

        {publicDemo && <Button
          type="button"
          variant="secondary"
          onClick={() => setRecipient(fixtureActors.investigator)}>
          Select demo Investigator
        </Button>}
        <label>Recipient account ID<Input value={recipient} onChange={(event) => setRecipient(event.target.value.trim())} /></label>
        <Confirm trigger="Propose transfer" title="Propose custody transfer" description={`Propose handing ${item.label} to ${recipient}. Custody changes only after acceptance.`}
          action="Send proposal" disabled={!validReason || !z.uuid().safeParse(recipient).success || recipient === actorId || mutation.isPending}
          onConfirm={() => mutation.mutate(null)} />
      </div>}
      {decisions.map(({ row, actions }) => (
        <article key={row.id} className="workbench-block record-panel">
          <div><Badge state={row.state} /> {row.recovery && "Recovery transfer"}</div>
          <p><code>{row.from_user_id}</code> to <code>{row.to_user_id}</code></p>
          <p>Expires <Utc value={row.expires_at} /></p>
          <div className="record-actions">{actions.map((action) => <Confirm key={action} trigger={decisionLabels[action]}
            title={decisionLabels[action]} description={`Custody transfer of ${item.label} to ${row.to_user_id}.`}
            action={decisionLabels[action]} disabled={!validReason || mutation.isPending}
            onConfirm={() => mutation.mutate({ transfer: row, action })} />)}</div>
        </article>
      ))}
      {transfers.data?.next_cursor && <p className="muted">Showing the 50 most recent transfers.</p>}
    </Result>
  </section>;
}
