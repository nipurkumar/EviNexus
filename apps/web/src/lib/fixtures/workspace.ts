import { ApiError } from "@/lib/api-error";
import type { Data, ListOptions, Page, UploadInput, WorkspaceData } from "@/lib/workspace-data";

export const roles = {
  administrator: "Administrator", investigator: "Investigator", analyst: "Forensic Analyst",
  custodian: "Evidence Custodian", auditor: "Auditor",
} as const;
export type FixtureRole = keyof typeof roles;
const uid = (number: number) => `9ab00000-0000-4000-8000-${String(number).padStart(12, "0")}`;
export const fixtureActors = {
  administrator: uid(1), investigator: uid(2), analyst: uid(3), custodian: uid(4), auditor: uid(5),
};
const dated = (index: number) => new Date(Date.UTC(2026, 10, 12, 9, index)).toISOString();
const hex = "af73".repeat(16);

function find<T extends { id: string }>(rows: T[], id: string): T {
  const item = rows.find((row) => row.id === id);
  if (!item) throw new ApiError(404, "NOT_FOUND");
  return item;
}

function page<T>(rows: T[], options: ListOptions, stamp: (row: T) => string): Page<T> {
  const limit = options.limit ?? 50;
  const offset = Number(options.cursor ?? 0);
  const sorted = [...rows].sort((a, b) => stamp(b).localeCompare(stamp(a)) * (options.sort === "oldest" ? -1 : 1));
  return { items: sorted.slice(offset, offset + limit), next_cursor: offset + limit < rows.length ? String(offset + limit) : null };
}

export function fixtureWorkspace(role: FixtureRole): WorkspaceData {
  const actor = fixtureActors[role];
  const investigations: Data["Investigation"][] = [
    { id: uid(10), version: 1, owner_id: fixtureActors.investigator, title: "Access review exercise", description: "Synthetic review of a scheduled access change.", state: "OPEN", created_at: dated(30) },
    { id: uid(11), version: 1, owner_id: fixtureActors.investigator, title: "Archive handoff exercise", description: "Synthetic handoff of a closed investigation.", state: "CLOSED", created_at: dated(10) },
  ];
  const cases: Data["Case"][] = [
    { id: uid(20), investigation_id: uid(10), title: "Workstation access review", description: "Synthetic case for an internal access review.", state: "OPEN", version: 1, created_at: dated(23) },
    { id: uid(21), investigation_id: uid(11), title: "Handoff review", description: null, state: "CLOSED", version: 1, created_at: dated(8) },
  ];
  const members: Data["Membership"][] = [
    { case_id: uid(20), user_id: fixtureActors.investigator, role: "INVESTIGATOR", granted_at: dated(23) },
    { case_id: uid(20), user_id: fixtureActors.custodian, role: "EVIDENCE_CUSTODIAN", granted_at: dated(24) },
    { case_id: uid(20), user_id: fixtureActors.auditor, role: "AUDITOR", granted_at: dated(25) },
  ];
  const evidence: Data["Evidence"][] = Array.from({ length: 31 }, (_, index) => ({
    id: uid(100 + index), case_id: uid(20), version: 1, label: [
      "Workstation access log.txt", "Access policy snapshot.json", "Shift review notes.txt",
    ][index] ?? `Exercise attachment ${index + 1}.txt`,
    state: index === 1 ? "QUARANTINED" : index === 2 ? "INCOMPLETE" : index % 4 === 3 ? "PENDING" : "AVAILABLE",
    size_bytes: 2048 + 37 * index, sha256: index === 2 || index % 4 === 3 ? null : hex,
    holder_id: index === 0 ? fixtureActors.custodian : null, open_incident_id: null, created_at: dated(60 - index),
  }));
  const additionalChecks: (Data["IntegrityCheck"] & { reads: number })[] = [];
  const transfers: Data["Transfer"][] = [];
  const attempts: Data["Acquisition"][] = [];
  const byKey = new Map<string, { input: string; id: string }>();
  function permit(condition: boolean): asserts condition {
    if (!condition) throw new ApiError(403, "FORBIDDEN");
  }
  const visible = role !== "administrator";
  function caseRecord(id: string) {
    return find(visible ? cases : [], id);
  }
  function evidenceRecord(id: string) {
    return find(visible ? evidence : [], id);
  }
  function reserve(caseId: string, input: UploadInput, key: string, existing?: Data["Evidence"]) {
    permit(role === "custodian" && caseRecord(caseId).state === "OPEN");
    const payload = JSON.stringify({ caseId, input, existing: existing?.id });
    const cached = byKey.get(key);
    if (cached) {
      if (cached.input !== payload) throw new ApiError(409, "IDEMPOTENCY_CONFLICT");
      return find(attempts, cached.id);
    }
    if (existing && evidenceRecord(existing.id).state !== "INCOMPLETE") throw new ApiError(409, "STATE_CONFLICT");
    const now = new Date().toISOString();
    const evidenceId = existing?.id ?? crypto.randomUUID();
    if (existing) {
      const current = evidenceRecord(existing.id);
      current.state = "PENDING";
      current.version++;
    } else {
      evidence.unshift({ id: evidenceId, case_id: caseId, version: 1, label: input.label, state: "PENDING",
        sha256: null, size_bytes: input.declared_size_bytes, holder_id: null, open_incident_id: null, created_at: now });
    }
    const id = crypto.randomUUID();
    const attempt: Data["Acquisition"] = { ...input, id, state: "CREATED", evidence_id: evidenceId, actor_id: actor,
      expires_at: new Date(Date.now() + 1800000).toISOString(), review_deadline: null, workflow_reason: null,
      failure_code: null, status_url: `/acquisitions/${id}`, notes: input.notes ?? null, declared_sha256: input.declared_sha256 ?? null,
      updated_at: now, created_at: now, finished_at: null };
    attempts.push(attempt);
    byKey.set(key, { input: payload, id });
    return { ...attempt };
  }

  return {
    async investigations(options) {
      return page(visible ? investigations.filter((row) => !options.state || options.state === row.state) : [], options, (row) => row.created_at);
    },
    async investigation(id) { return find(visible ? investigations : [], id); },
    async createInvestigation(input) {
      permit(role === "investigator");
      const record: Data["Investigation"] = { ...input, description: input.description ?? null,
        id: crypto.randomUUID(), owner_id: actor, state: "OPEN", version: 1, created_at: new Date().toISOString() };
      investigations.push(record);
      return record;
    },
    async cases(options) {
      return page(visible ? cases.filter((row) => (!options.state || row.state === options.state) &&
        (!options.investigation_id || row.investigation_id === options.investigation_id)) : [], options, (row) => row.created_at);
    },
    async case(id) { return { ...caseRecord(id) }; },
    async createCase(id, input) {
      permit(role === "investigator" && find(investigations, id).state === "OPEN");
      const record: Data["Case"] = { ...input, description: input.description ?? null, id: crypto.randomUUID(),
        investigation_id: id, version: 1, state: "OPEN", created_at: new Date().toISOString() };
      cases.push(record);
      members.push({ case_id: record.id, user_id: actor, role: "INVESTIGATOR", granted_at: record.created_at });
      return record;
    },
    async memberships(id, options) {
      permit(role === "investigator");
      caseRecord(id);
      return page(members.filter((row) => row.case_id === id), options, (row) => row.granted_at);
    },
    async setMember(id, user, version, input) {
      const record = caseRecord(id);
      permit(role === "investigator" && record.state === "OPEN" && user !== actor);
      if (version !== record.version) throw new ApiError(412, "VERSION_MISMATCH");
      const index = members.findIndex((row) => row.case_id === id && row.user_id === user);
      const row = { case_id: id, user_id: user, role: input.role, granted_at: new Date().toISOString() };
      if (index >= 0) members[index] = row;
      else members.push(row);
      record.version++;
    },
    async revokeMember(id, user, version) {
      const record = caseRecord(id);
      permit(role === "investigator" && record.state === "OPEN" && user !== actor);
      if (version !== record.version) throw new ApiError(412, "VERSION_MISMATCH");
      const index = members.findIndex((row) => row.case_id === id && row.user_id === user);
      if (index < 0) throw new ApiError(404, "NOT_FOUND");
      members.splice(index, 1);
      record.version++;
    },
    async evidence(id, options) {
      caseRecord(id);
      return page(evidence.filter((row) => row.case_id === id && (!options.state || row.state === options.state)).map((row) => ({ ...row })), options, (row) => row.created_at);
    },
    async evidenceItem(id) { return { ...evidenceRecord(id) }; },
    async checks(id) {
      evidenceRecord(id);
      const added = additionalChecks.filter((check) => check.evidence_id === id).map((check) => ({ ...check }));
      if (added.length) return { items: added.reverse(), next_cursor: null };
      if (![uid(100), uid(101)].includes(id)) return { items: [], next_cursor: null };
      const match = id === uid(100);
      return { items: [{ id: uid(match ? 300 : 301), created_at: dated(63), evidence_id: id, state: "COMPLETE", outcome: match ? "MATCH" : "MISMATCH",
        observed_sha256: match ? hex : "b4".repeat(32), observed_size_bytes: 2048, finished_at: dated(64), failure_code: null }], next_cursor: null };
    },
    async jobs(id) {
      evidenceRecord(id);
      permit(role === "investigator" || role === "analyst");
      return { items: id === uid(100) ? [{ id: uid(400), evidence_id: id, created_at: dated(67), profile: "FILE_METADATA_V1",
        state: "QUEUED", attempts: 0, finished_at: null, failure_code: null, profile_version: "1",
        input_sha256: hex, config_sha256: "23".repeat(32) },
        { id: uid(401), evidence_id: id, created_at: dated(65), profile: "FILE_METADATA_V1",
          state: "SUCCEEDED", attempts: 1, finished_at: dated(66), failure_code: null, profile_version: "1",
          input_sha256: hex, config_sha256: "23".repeat(32) }] : [], next_cursor: null };
    },
    async activity(id) {
      caseRecord(id);
      permit(role === "investigator" || role === "auditor");
      return { items: id === uid(20) ? [
        { id: uid(500), stream_id: uid(510), sequence: "2", event_type: "INTEGRITY_CHECK_RECORDED", occurred_at: dated(64), sha256: hex, previous_sha256: hex, canonical_base64: "" },
        { id: uid(501), stream_id: uid(510), sequence: "1", event_type: "ACQUISITION_RESERVED", occurred_at: dated(58), sha256: hex, previous_sha256: "0".repeat(64), canonical_base64: "" },
      ] : [], next_cursor: null };
    },
    async acquire(id, input, key) { return reserve(id, input, key); },
    async retryAcquisition(item, input, key) { return reserve(item.case_id, input, key, item); },
    async acquisition(id) { permit(role === "investigator" || role === "custodian"); return { ...find(attempts, id) }; },
    async upload(id, _file, progress, signal) {
      permit(role === "custodian");
      const attempt = find(attempts, id);
      if (signal.aborted) throw new ApiError(499, "TRANSFER_STOPPED");
      if (attempt.state !== "CREATED") throw new ApiError(409, "STATE_CONFLICT");
      progress(null);
      attempt.state = "VERIFYING";
      return { ...attempt };
    },
    async requestCheck(id) {
      permit(["custodian", "investigator", "auditor"].includes(role));
      const record = evidenceRecord(id);
      permit(!["PENDING", "INCOMPLETE"].includes(record.state));
      const now = new Date().toISOString();
      const check: Data["IntegrityCheck"] & { reads: number } = {
        id: crypto.randomUUID(), evidence_id: id, created_at: now, finished_at: null, state: "QUEUED",
        outcome: null, observed_sha256: null, observed_size_bytes: null, failure_code: null, reads: 0,
      };
      additionalChecks.push(check);
      return { ...check };
    },
    async check(id) {
      const check = additionalChecks.find((row) => row.id === id);
      if (check) {
        const item = evidenceRecord(check.evidence_id);
        if (++check.reads >= 2 && check.state === "QUEUED") {
          check.state = "COMPLETE";
          check.outcome = item.state === "QUARANTINED" ? "MISMATCH" : item.sha256 ? "MATCH" : "UNAVAILABLE";
          check.observed_sha256 = check.outcome === "MISMATCH" ? "b4".repeat(32) : item.sha256;
          check.observed_size_bytes = item.size_bytes;
          check.finished_at = new Date().toISOString();
        }
        return { ...check };
      }
      for (const evidenceId of [uid(100), uid(101)]) {
        const historical = (await this.checks(evidenceId, {})).items.find((row) => row.id === id);
        if (historical) return historical;
      }
      throw new ApiError(404, "NOT_FOUND");
    },
    async transfers(id) {
      evidenceRecord(id);
      permit(["custodian", "investigator", "auditor"].includes(role));
      return { items: transfers.filter((row) => row.evidence_id === id).map((row) => ({ ...row })), next_cursor: null };
    },
    async custody(id) {
      evidenceRecord(id);
      permit(["custodian", "investigator", "auditor"].includes(role));
      const base = { id: uid(900), stream_id: uid(901), sequence: "1", event_type: "INITIAL_CUSTODY_ASSIGNED",
        occurred_at: dated(60), sha256: hex, previous_sha256: "0".repeat(64),
        canonical_base64: btoa(JSON.stringify({ actor: { user_id: fixtureActors.custodian }, payload: { reason: "Synthetic initial custody" } })) };
      if (id !== uid(100)) return { items: [], next_cursor: null };
      const updates = transfers.filter((row) => row.evidence_id === id).map((row, index) => ({ ...base,
        id: row.id, sequence: String(index + 2), event_type: `TRANSFER_${row.state}`, occurred_at: row.decided_at ?? row.created_at,
        canonical_base64: btoa(JSON.stringify({ actor: row.from_user_id, payload: { transfer_id: row.id } })) }));
      return { items: [...updates.reverse(), base], next_cursor: null };
    },
    async proposeTransfer(id, input) {
      const record = evidenceRecord(id);
      permit(role === "custodian" && record.holder_id === actor && record.state === "AVAILABLE"
        && input.recipient_id !== actor && caseRecord(record.case_id).state === "OPEN");
      if (transfers.some((row) => row.evidence_id === id && row.state === "PROPOSED")) throw new ApiError(409, "STATE_CONFLICT");
      const proposal: Data["Transfer"] = { id: crypto.randomUUID(), created_at: new Date().toISOString(), version: 1,
        evidence_id: id, from_user_id: actor, to_user_id: input.recipient_id, state: "PROPOSED", recovery: false,
        recovery_approved_at: null, expires_at: new Date(Date.now() + 86400000).toISOString(), decided_at: null };
      transfers.push(proposal);
      return { ...proposal };
    },
    async decideTransfer(item, input) {
      const row = find(transfers, item.id);
      permit(row.state === "PROPOSED" && input.action === "cancel" && row.from_user_id === actor);
      row.state = "CANCELLED";
      row.version++;
      row.decided_at = new Date().toISOString();
      return { ...row };
    },
    async requestAnalysis() { throw new ApiError(403, "FIXTURE_ONLY"); },
    async findings(id) {
      permit(role === "investigator" || role === "analyst");
      if (id !== uid(401)) throw new ApiError(404, "NOT_FOUND");
      return { items: [
        { id: uid(700), kind: "signature", schema_version: 1, fields: [{ name: "Detected signature", value: "Text sample" }] },
        { id: uid(701), kind: "mime", schema_version: 1, fields: [{ name: "Declared MIME", value: "text/plain" },
          { name: "Detected MIME", value: "text/plain" }, { name: "Parser warning", value: "<svg onload=alert(1)> synthetic text" }] },
      ], next_cursor: null };
    },
    async artifacts(id) {
      permit(role === "investigator" || role === "analyst");
      if (id !== uid(401)) throw new ApiError(404, "NOT_FOUND");
      return { items: [{ id: uid(710), job_id: id, sha256: "a1".repeat(32), input_sha256: hex,
        size_bytes: 128, media_type: "application/json", tool: "Synthetic metadata parser", tool_version: "1", created_at: dated(66) }], next_cursor: null };
    },
    async duplicates(id) {
      const record = evidenceRecord(id);
      return { items: id === uid(100) ? evidence.filter((row) => row.id === uid(104) && row.case_id === record.case_id) : [], next_cursor: null };
    },
    async reauthenticate() { throw new ApiError(403, "FIXTURE_ONLY"); },
  };
}
