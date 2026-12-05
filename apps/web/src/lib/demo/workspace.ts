import { ApiError } from "@/lib/api-error";
import {
  fixtureActors,
  type FixtureRole,
} from "@/lib/fixtures/workspace";
import type {
  Data,
  ListOptions,
  Page,
  WorkspaceData,
  Operations,
} from "@/lib/workspace-data";
import dataset from "./dataset.json";
import { demoAccounts, DEMO_PASSWORD } from "./accounts";

type RecordedDataset = {
  investigations: Omit<Data["Investigation"], "owner_id">[];
  cases: Data["Case"][];
  evidence: Omit<Data["Evidence"], "holder_id" | "open_incident_id">[];
  integrity_checks: Data["IntegrityCheck"][];
  analysis_jobs: Data["AnalysisJob"][];
  findings: (Data["Finding"] & { job_id: string })[];
  artifacts: Data["Artifact"][];
  reports: Data["Report"][];
  report_drafts: Data["ReportDraft"][];
  report_versions: Data["ReportVersion"][];
};

function find<T extends { id: string }>(
  rows: T[],
  id: string
): T {
  const row = rows.find((item) => item.id === id);

  if (!row) throw new ApiError(404, "NOT_FOUND");

  return structuredClone(row);
}

function page<T>(
  rows: T[],
  options: ListOptions = {}
): Page<T> {
  const limit = options.limit ?? 50;
  const offset = Number(options.cursor ?? 0);

  const sorted = [...rows];

  if (options.sort === "oldest") {
    sorted.sort((a, b) =>
      String((a as { created_at?: string }).created_at ?? "")
        .localeCompare(
          String((b as { created_at?: string }).created_at ?? "")
        )
    );
  } else {
    sorted.sort((a, b) =>
      String((b as { created_at?: string }).created_at ?? "")
        .localeCompare(
          String((a as { created_at?: string }).created_at ?? "")
        )
    );
  }

  return {
    items: structuredClone(sorted.slice(offset, offset + limit)),
    next_cursor:
      offset + limit < rows.length
        ? String(offset + limit)
        : null,
  };
}

function permit(condition: boolean): asserts condition {
  if (!condition) throw new ApiError(403, "FORBIDDEN");
}

async function unavailable(): Promise<never> {
  throw new ApiError(403, "DEMO_READ_ONLY");
}

export function publicDemoWorkspace(
  role: FixtureRole
): WorkspaceData {
  const records = structuredClone(
    dataset
  ) as unknown as RecordedDataset;


  const simulatedChecks: Data["IntegrityCheck"][] = [];

  const reportSnapshots = new Map<string, string>();
  const reportRequests = new Map<string, string>();

  function auditAccess() {
    permit(role === "investigator" || role === "auditor");
  }



  const roleNames: Record<
    FixtureRole,
    Data["Account"]["roles"][number]
  > = {
    administrator: "ADMINISTRATOR",
    investigator: "INVESTIGATOR",
    analyst: "FORENSIC_ANALYST",
    custodian: "EVIDENCE_CUSTODIAN",
    auditor: "AUDITOR",
  };

  const accounts: Data["Account"][] = demoAccounts.map(
    (account) => ({
      id: fixtureActors[account.role],
      email: account.email,
      created_at: "2026-12-01T00:00:00Z",
      version: 1,
      status: "ACTIVE",
      roles: [roleNames[account.role]],
      can_create_investigation:
        account.role === "investigator",
    })
  );

  const policies: Data["RetentionPolicy"][] = [
    {
      id: crypto.randomUUID(),
      code: "DEMO-STANDARD",
      revision: 1,
      review_interval_days: 365,
      description:
        "Synthetic demonstration retention policy.",
    },
  ];

  const systemStream = crypto.randomUUID();
  const adminRequests = new Map<string, string>();

  function adminOnly() {
    permit(role === "administrator");
  }

  function editableAccount(user: Data["Account"]) {
    adminOnly();

    const account = accounts.find(
      (row) => row.id === user.id
    );

    if (!account) {
      throw new ApiError(404, "NOT_FOUND");
    }

    permit(account.id !== fixtureActors.administrator);

    if (account.version !== user.version) {
      throw new ApiError(409, "STATE_CONFLICT");
    }

    return account;
  }

  function validReason(reason: string) {
    if (!reason.trim() || reason.length > 1000) {
      throw new ApiError(400, "INVALID_INPUT");
    }
  }



  const attempts: Data["Acquisition"][] = [];
  const transfers: Data["Transfer"][] = [];
  const custodyEvents = new Map<string, Data["LedgerEvent"][]>();
  const sampleBytes = new Map<string, ArrayBuffer>();
  const reservations = new Map<string, string>();

  async function digest(bytes: ArrayBuffer) {
    const hash = await crypto.subtle.digest("SHA-256", bytes);
    return Array.from(new Uint8Array(hash))
      .map((byte) => byte.toString(16).padStart(2, "0"))
      .join("");
  }

  async function recordCustody(
    id: string,
    eventType: string,
    reason: string,
    transferId?: string
  ) {
    const events = custodyEvents.get(id) ?? [];
    const now = new Date().toISOString();

    const payload = {
      classification: "SIMULATED",
      actor: { user_id: fixtureActors[role] },
      payload: { reason, transfer_id: transferId },
      sequence: String(events.length + 1),
      event_type: eventType,
      occurred_at: now,
    };

    const bytes = new TextEncoder().encode(
      JSON.stringify(payload)
    );

    const event: Data["LedgerEvent"] = {
      id: crypto.randomUUID(),
      stream_id: id,
      sequence: payload.sequence,
      event_type: eventType,
      occurred_at: now,
      previous_sha256: events.at(-1)?.sha256 ?? "0".repeat(64),
      sha256: await digest(bytes.buffer),
      canonical_base64: btoa(
        Array.from(bytes, (byte) =>
          String.fromCharCode(byte)
        ).join("")
      ),
    };

    events.push(event);
    custodyEvents.set(id, events);
  }



  const visible = role !== "administrator";

  const analysisAccess =
    role === "investigator" || role === "analyst";

  const reportAccess =
    role === "investigator" ||
    role === "analyst" ||
    role === "auditor";

  const investigations: Data["Investigation"][] =
    records.investigations.map((item) => ({
      ...item,
      owner_id: fixtureActors.investigator,
    }));

  const evidence: Data["Evidence"][] =
    records.evidence.map((item) => ({
      ...item,
      holder_id: null,
      open_incident_id: null,
    }));

  function caseRecord(id: string) {
    permit(visible);
    return find(records.cases, id);
  }

  function evidenceRecord(id: string) {
    permit(visible);
    return find(evidence, id);
  }

  function jobRecord(id: string) {
    permit(analysisAccess);

    const job = find(records.analysis_jobs, id);
    evidenceRecord(job.evidence_id);

    return job;
  }

  function reportRecord(id: string) {
    permit(reportAccess);

    const report = find(records.reports, id);
    caseRecord(report.case_id);

    return report;
  }

  const operations: Operations = {
    async reports(id, options) {
      permit(reportAccess);
      caseRecord(id);

      return page(
        records.reports.filter((r) => r.case_id === id),
        options
      );
    },

    async versions(id, options) {
      reportRecord(id);

      return page(
        records.report_versions.filter(
          (r) => r.report_id === id
        ),
        options
      );
    },

    async draft(id) {
      permit(role === "investigator");
      reportRecord(id);

      return find(records.report_drafts, id);
    },

    async createReport(caseId, input, key) {
      permit(role === "investigator");
      permit(caseRecord(caseId).state === "OPEN");

      const requestKey = `report:${caseId}:${key}`;
      const existing = reportRequests.get(requestKey);

      if (existing) return find(records.reports, existing);

      const title = input.title.trim();
      const narrative = input.narrative.trim();
      const limitations = input.limitations.trim();

      if (
        !title || title.length > 200 ||
        !narrative || narrative.length > 12000 ||
        !limitations || limitations.length > 4000
      ) {
        throw new ApiError(400, "INVALID_INPUT");
      }

      const now = new Date().toISOString();

      const report: Data["Report"] = {
        id: crypto.randomUUID(),
        case_id: caseId,
        title,
        version: 1,
        latest_version: null,
        created_at: now,
      };

      const draft: Data["ReportDraft"] = {
        id: report.id,
        case_id: caseId,
        title,
        narrative,
        limitations,
        version: 1,
        created_at: now,
      };

      records.reports.unshift(report);
      records.report_drafts.unshift(draft);
      reportRequests.set(requestKey, report.id);

      await recordCustody(
        caseId,
        "SIMULATED_REPORT_DRAFT_CREATED",
        title
      );

      return structuredClone(report);
    },

    async publish(id, version, input, key) {
      permit(role === "investigator");

      const report = records.reports.find(
        (row) => row.id === id
      );

      if (!report) {
        throw new ApiError(404, "NOT_FOUND");
      }

      permit(caseRecord(report.case_id).state === "OPEN");

      const requestKey = `publish:${id}:${key}`;
      const existing = reportRequests.get(requestKey);

      if (existing) {
        return find(records.report_versions, existing);
      }

      const draft = records.report_drafts.find(
        (row) => row.id === id
      );

      if (!draft) {
        throw new ApiError(404, "NOT_FOUND");
      }

      if (draft.version !== version) {
        throw new ApiError(409, "STATE_CONFLICT");
      }

      const ids = [...new Set(input.evidence_ids)];

      if (!ids.length || ids.length > 100) {
        throw new ApiError(400, "INVALID_INPUT");
      }

      const selected = ids.map((evidenceId) => {
        const item = evidenceRecord(evidenceId);

        permit(
          item.case_id === report.case_id &&
          item.state === "AVAILABLE"
        );

        return item;
      });

      const now = new Date().toISOString();
      const number = (report.latest_version ?? 0) + 1;
      const versionId = crypto.randomUUID();

      const snapshot = {
        classification: "SYNTHETIC_SIMULATION",
        disclaimer:
          "Public portfolio demonstration. Not a trusted forensic report.",
        report_id: id,
        version_id: versionId,
        version: number,
        published_at: now,
        case_id: report.case_id,
        title: draft.title,
        narrative: draft.narrative,
        limitations: draft.limitations,
        evidence: selected.map((item) => ({
          id: item.id,
          label: item.label,
          sha256: item.sha256,
          size_bytes: item.size_bytes,
          integrity_checks: [
            ...records.integrity_checks,
            ...simulatedChecks,
          ].filter(
            (row) => row.evidence_id === item.id
          ).map((row) => ({
            ...row,
            provenance: simulatedChecks.some(
              (check) => check.id === row.id
            ) ? "DEMO_CHECK" : "RECORDED_LOCAL_RESULT",
          })),
        })),
      };

      const text = JSON.stringify(snapshot, null, 2);
      const bytes = new TextEncoder().encode(text);
      const hash = await digest(bytes.buffer);

      if (draft.version !== version) {
        throw new ApiError(409, "STATE_CONFLICT");
      }

      const published: Data["ReportVersion"] = {
        id: versionId,
        report_id: id,
        number,
        sha256: hash,
        created_at: now,
        published_at: now,
      };

      reportSnapshots.set(versionId, text);
      records.report_versions.unshift(published);

      report.latest_version = number;
      report.version++;
      draft.version++;

      reportRequests.set(requestKey, versionId);

      await recordCustody(
        report.case_id,
        "SIMULATED_REPORT_PUBLISHED",
        `${report.title}, version ${number}`
      );

      return structuredClone(published);
    },

    async checkpoints(id) {
      auditAccess();
      caseRecord(id);

      return { items: [], next_cursor: null };
    },
    async systemAudit(options) {
      adminOnly();

      const events = [
        ...(custodyEvents.get(systemStream) ?? []),
      ].reverse();

      return page(events, options);
    },

    async users(options) {
      adminOnly();

      return page(accounts, options);
    },

    async invite(email, key) {
      adminOnly();

      const requestKey = `invite:${key}`;
      const existing = adminRequests.get(requestKey);

      if (existing) return find(accounts, existing);

      const normalized = email.trim().toLowerCase();

      if (
        !normalized.endsWith("@example.com") ||
        normalized.length > 254 ||
        normalized.split("@").length !== 2 ||
        !normalized.split("@")[0]
      ) {
        throw new ApiError(400, "DEMO_EMAIL_REQUIRED");
      }

      if (accounts.some(
        (row) => row.email === normalized
      )) {
        throw new ApiError(409, "ACCOUNT_EXISTS");
      }

      const account: Data["Account"] = {
        id: crypto.randomUUID(),
        email: normalized,
        created_at: new Date().toISOString(),
        version: 1,
        status: "INVITED",
        roles: [],
        can_create_investigation: false,
      };

      accounts.unshift(account);
      adminRequests.set(requestKey, account.id);

      await recordCustody(
        systemStream,
        "SIMULATED_ACCOUNT_INVITED",
        `Demo account invited: ${normalized}`
      );

      return structuredClone(account);
    },

    async eligibility(user, input) {
      const account = editableAccount(user);

      validReason(input.reason);

      account.roles = input.enabled
        ? [...new Set([...account.roles, input.role])]
        : account.roles.filter(
            (entry) => entry !== input.role
          );

      account.can_create_investigation =
        account.status === "ACTIVE" &&
        account.roles.includes("INVESTIGATOR");

      account.version++;

      await recordCustody(
        systemStream,
        input.enabled
          ? "SIMULATED_ROLE_GRANTED"
          : "SIMULATED_ROLE_REVOKED",
        `${account.email}: ${input.role}. ${input.reason}`
      );

      return structuredClone(account);
    },

    async status(user, input) {
      const account = editableAccount(user);

      validReason(input.reason);

      account.status = input.status;
      account.version++;

      account.can_create_investigation =
        account.status === "ACTIVE" &&
        account.roles.includes("INVESTIGATOR");

      await recordCustody(
        systemStream,
        input.status === "ACTIVE"
          ? "SIMULATED_ACCOUNT_ENABLED"
          : "SIMULATED_ACCOUNT_DISABLED",
        `${account.email}: ${input.reason}`
      );

      return structuredClone(account);
    },

    async policies(options) {
      return page(policies, options);
    },

    async createPolicy(input, key) {
      adminOnly();

      const requestKey = `policy:${key}`;
      const existing = adminRequests.get(requestKey);

      if (existing) return find(policies, existing);

      const code = input.code.trim().toUpperCase();

      validReason(input.description);

      if (
        !code ||
        code.length > 64 ||
        !Number.isSafeInteger(input.review_interval_days) ||
        input.review_interval_days < 1 ||
        input.review_interval_days > 36500
      ) {
        throw new ApiError(400, "INVALID_INPUT");
      }

      const revision = Math.max(
        0,
        ...policies
          .filter((row) => row.code === code)
          .map((row) => row.revision)
      ) + 1;

      const policy: Data["RetentionPolicy"] = {
        id: crypto.randomUUID(),
        code,
        revision,
        description: input.description.trim(),
        review_interval_days: input.review_interval_days,
      };

      policies.unshift(policy);
      adminRequests.set(requestKey, policy.id);

      await recordCustody(
        systemStream,
        "SIMULATED_RETENTION_POLICY_CREATED",
        `${code}, revision ${revision}`
      );

      return structuredClone(policy);
    },
    retention: unavailable,
    setRetention: unavailable,
  };

  const permissions: Record<FixtureRole, string[]> = {
    administrator: [],
    investigator: [
      "case.read",
      "evidence.read",
      "integrity.read",
      "integrity.verify",
      "analysis.read",
      "custody.read",
      "report.read",
      "report.publish",
      "audit.read",
    ],
    analyst: [
      "case.read",
      "evidence.read",
      "integrity.read",
      "analysis.read",
      "analysis.run",
      "report.read",
    ],
    custodian: [
      "case.read",
      "evidence.read",
      "evidence.acquire",
      "integrity.read",
      "integrity.verify",
      "custody.read",
      "custody.transfer",
    ],
    auditor: [
      "case.read",
      "evidence.read",
      "integrity.read",
      "integrity.verify",
      "custody.read",
      "report.read",
      "audit.read",
    ],
  };

  return {
    operations,

    async caseAccess(id) {
      caseRecord(id);

      return {
        permissions: [...permissions[role]],
      };
    },


    demoReportSnapshot(versionId) {
      permit(reportAccess);

      const version = find(
        records.report_versions,
        versionId
      );

      reportRecord(version.report_id);

      return reportSnapshots.get(versionId) ?? null;
    },


    async investigations(options) {
      return page(
        visible
          ? investigations.filter(
              (r) => !options.state ||
                r.state === options.state
            )
          : [],
        options
      );
    },

    async investigation(id) {
      permit(visible);
      return find(investigations, id);
    },

    async cases(options) {
      return page(
        visible
          ? records.cases.filter(
              (r) =>
                (!options.state ||
                  r.state === options.state) &&
                (!options.investigation_id ||
                  r.investigation_id ===
                    options.investigation_id)
            )
          : [],
        options
      );
    },

    async case(id) {
      return caseRecord(id);
    },

    async evidence(id, options) {
      caseRecord(id);

      return page(
        evidence.filter(
          (r) =>
            r.case_id === id &&
            (!options.state ||
              r.state === options.state)
        ),
        options
      );
    },

    async evidenceItem(id) {
      return evidenceRecord(id);
    },

    async checks(id, options) {
      evidenceRecord(id);

      return page(
        [
          ...records.integrity_checks,
          ...simulatedChecks,
        ].filter(
          (r) => r.evidence_id === id
        ),
        options
      );
    },

    async check(id) {
      const record = find(
        [
          ...records.integrity_checks,
          ...simulatedChecks,
        ],
        id
      );

      evidenceRecord(record.evidence_id);

      return record;
    },

    async jobs(id, options) {
      permit(analysisAccess);
      evidenceRecord(id);

      return page(
        records.analysis_jobs.filter(
          (r) => r.evidence_id === id
        ),
        options
      );
    },

    async findings(id, options) {
      jobRecord(id);

      return page(
        records.findings
          .filter((r) => r.job_id === id)
          .map(({ id, kind, schema_version, fields }) => ({
            id,
            kind,
            schema_version,
            fields,
          })),
        options
      );
    },

    async artifacts(id, options) {
      jobRecord(id);

      return page(
        records.artifacts.filter(
          (r) => r.job_id === id
        ),
        options
      );
    },

    async duplicates(id, options) {
      const item = evidenceRecord(id);

      return page(
        evidence.filter(
          (r) =>
            r.id !== id &&
            r.case_id === item.case_id &&
            r.state === "AVAILABLE" &&
            item.state === "AVAILABLE" &&
            item.sha256 !== null &&
            r.sha256 === item.sha256 &&
            r.size_bytes === item.size_bytes
        ),
        options
      );
    },

    async createInvestigation(input) {
      permit(role === "investigator");

      const record: Data["Investigation"] = {
        id: crypto.randomUUID(),
        title: input.title,
        description: input.description ?? null,
        owner_id: fixtureActors.investigator,
        state: "OPEN",
        version: 1,
        created_at: new Date().toISOString(),
      };

      investigations.unshift(record);

      return structuredClone(record);
    },

    async createCase(id, input) {
      permit(role === "investigator");

      const investigation = find(investigations, id);

      if (investigation.state !== "OPEN") {
        throw new ApiError(409, "STATE_CONFLICT");
      }

      const record: Data["Case"] = {
        id: crypto.randomUUID(),
        investigation_id: id,
        title: input.title,
        description: input.description ?? null,
        state: "OPEN",
        version: 1,
        created_at: new Date().toISOString(),
      };

      records.cases.unshift(record);

      await recordCustody(
        record.id,
        "SIMULATED_CASE_CREATED",
        record.title
      );

      return structuredClone(record);
    },
    memberships: unavailable,
    setMember: unavailable,
    revokeMember: unavailable,
    async activity(id, options) {
      auditAccess();
      caseRecord(id);

      const events = [...(custodyEvents.get(id) ?? [])];

      if (options.sort !== "oldest") events.reverse();

      return page(events, options);
    },
    async acquire(caseId, input, key) {
      permit(role === "custodian");
      permit(caseRecord(caseId).state === "OPEN");

      const existing = reservations.get(key);
      if (existing) return find(attempts, existing);

      if (
        input.filename !== "synthetic-demo-evidence.txt" ||
        input.declared_size_bytes > 4096
      ) {
        throw new ApiError(400, "DEMO_SAMPLE_REQUIRED");
      }

      const now = new Date().toISOString();
      const evidenceId = crypto.randomUUID();

      const item: Data["Evidence"] = {
        id: evidenceId,
        case_id: caseId,
        label: input.label,
        state: "PENDING",
        version: 1,
        created_at: now,
        sha256: null,
        size_bytes: input.declared_size_bytes,
        holder_id: null,
        open_incident_id: null,
      };

      const id = crypto.randomUUID();

      const attempt: Data["Acquisition"] = {
        ...input,
        id,
        evidence_id: evidenceId,
        actor_id: fixtureActors.custodian,
        state: "CREATED",
        created_at: now,
        updated_at: now,
        finished_at: null,
        expires_at: new Date(
          Date.now() + 1800000
        ).toISOString(),
        review_deadline: null,
        workflow_reason: null,
        failure_code: null,
        notes: input.notes ?? null,
        declared_sha256: input.declared_sha256 ?? null,
        status_url: `/acquisitions/${id}`,
      };

      evidence.unshift(item);
      attempts.push(attempt);
      reservations.set(key, id);

      return structuredClone(attempt);
    },

    retryAcquisition: unavailable,

    async acquisition(id) {
      permit(
        role === "custodian" ||
        role === "investigator"
      );

      return find(attempts, id);
    },

    async upload(id, file, progress, signal) {
      permit(role === "custodian");

      const attempt = attempts.find((row) => row.id === id);

      if (!attempt) {
        throw new ApiError(404, "NOT_FOUND");
      }

      permit(attempt.state === "CREATED");

      const item = evidence.find(
        (row) => row.id === attempt.evidence_id
      );

      if (!item) throw new ApiError(404, "NOT_FOUND");

      const expected = "EviNexus synthetic evidence sample.\\n"
        + "Classification: SYNTHETIC\\n"
        + "Purpose: Public portfolio demonstration.\\n";

      if (
        file.name !== "synthetic-demo-evidence.txt" ||
        file.size > 4096 ||
        await file.text() !== expected
      ) {
        throw new ApiError(400, "DEMO_SAMPLE_REQUIRED");
      }

      if (signal.aborted) {
        throw new ApiError(499, "TRANSFER_STOPPED");
      }

      const bytes = await file.arrayBuffer();
      const hash = await digest(bytes);

      if (signal.aborted) {
        throw new ApiError(499, "TRANSFER_STOPPED");
      }

      const now = new Date().toISOString();

      item.sha256 = hash;
      item.size_bytes = bytes.byteLength;
      item.version++;

      attempt.updated_at = now;
      attempt.finished_at = now;

      if (
        attempt.declared_sha256 &&
        attempt.declared_sha256 !== hash
      ) {
        item.state = "QUARANTINED";
        attempt.state = "MISMATCH";

        return structuredClone(attempt);
      }

      sampleBytes.set(item.id, bytes);
      item.state = "AVAILABLE";
      item.holder_id = fixtureActors.custodian;
      attempt.state = "COMPLETE";

      await recordCustody(
        item.id,
        "SIMULATED_INITIAL_CUSTODY",
        "Synthetic sample registered in browser memory."
      );

      progress(file.size);

      return structuredClone(attempt);
    },
    async requestCheck(id) {
      permit(
        role === "investigator" ||
        role === "custodian" ||
        role === "auditor"
      );

      const item = evidenceRecord(id);

      permit(item.state === "AVAILABLE");

      const localBytes = sampleBytes.get(id);

      if (localBytes) {
        const hash = await digest(localBytes);
        const now = new Date().toISOString();

        const result: Data["IntegrityCheck"] = {
          id: crypto.randomUUID(),
          evidence_id: id,
          created_at: now,
          finished_at: now,
          state: "COMPLETE",
          outcome: hash === item.sha256 ? "MATCH" : "MISMATCH",
          observed_sha256: hash,
          observed_size_bytes: localBytes.byteLength,
          failure_code: null,
        };

        simulatedChecks.push(result);

        return structuredClone(result);
      }

      const historical = records.integrity_checks.find(
        (r) => r.evidence_id === id &&
          r.state === "COMPLETE"
      );

      if (!historical) {
        throw new ApiError(403, "DEMO_READ_ONLY");
      }

      const now = new Date().toISOString();

      const result: Data["IntegrityCheck"] = {
        ...historical,
        id: crypto.randomUUID(),
        created_at: now,
        finished_at: now,
      };

      simulatedChecks.push(result);

      return structuredClone(result);
    },
    async transfers(id, options) {
      evidenceRecord(id);
      permit(role !== "analyst");

      return page(
        transfers.filter((row) => row.evidence_id === id),
        options
      );
    },

    async custody(id, options) {
      evidenceRecord(id);
      permit(role !== "analyst");

      const events = [...(custodyEvents.get(id) ?? [])];

      if (options.sort !== "oldest") events.reverse();

      return page(events, options);
    },

    async proposeTransfer(id, input) {
      permit(role === "custodian");

      const item = evidenceRecord(id);

      permit(
        item.holder_id === fixtureActors.custodian &&
        item.state === "AVAILABLE" &&
        caseRecord(item.case_id).state === "OPEN"
      );

      permit(
        input.recipient_id === fixtureActors.investigator
      );

      if (transfers.some(
        (row) => row.evidence_id === id &&
          row.state === "PROPOSED"
      )) {
        throw new ApiError(409, "STATE_CONFLICT");
      }

      const proposal: Data["Transfer"] = {
        id: crypto.randomUUID(),
        evidence_id: id,
        from_user_id: fixtureActors.custodian,
        to_user_id: input.recipient_id,
        state: "PROPOSED",
        version: 1,
        recovery: false,
        recovery_approved_at: null,
        created_at: new Date().toISOString(),
        expires_at: new Date(
          Date.now() + 86400000
        ).toISOString(),
        decided_at: null,
      };

      transfers.push(proposal);

      await recordCustody(
        id,
        "SIMULATED_TRANSFER_PROPOSED",
        input.reason,
        proposal.id
      );

      return structuredClone(proposal);
    },

    async decideTransfer(item, input) {
      permit(role === "custodian");

      const row = transfers.find(
        (entry) => entry.id === item.id
      );

      if (!row) throw new ApiError(404, "NOT_FOUND");

      permit(
        row.state === "PROPOSED" &&
        row.from_user_id === fixtureActors.custodian &&
        input.action === "cancel"
      );

      if (
        row.version !== item.version ||
        Date.parse(row.expires_at) <= Date.now()
      ) {
        throw new ApiError(409, "STATE_CONFLICT");
      }

      row.state = "CANCELLED";
      row.version++;
      row.decided_at = new Date().toISOString();

      await recordCustody(
        row.evidence_id,
        "SIMULATED_TRANSFER_CANCELLED",
        input.reason,
        row.id
      );

      return structuredClone(row);
    },
    async requestAnalysis(id) {
      permit(role === "analyst");

      const item = evidenceRecord(id);

      permit(item.state === "AVAILABLE");

      const historical = records.analysis_jobs.find(
        (job) =>
          job.evidence_id === id &&
          job.state === "SUCCEEDED"
      );

      if (!historical) {
        throw new ApiError(
          403,
          "DEMO_ANALYSIS_NOT_AVAILABLE"
        );
      }

      const now = new Date().toISOString();
      const jobId = crypto.randomUUID();

      const result: Data["AnalysisJob"] = {
        ...historical,
        id: jobId,
        created_at: now,
        finished_at: now,
      };

      const findings = records.findings
        .filter((row) => row.job_id === historical.id)
        .map((row) => ({
          ...structuredClone(row),
          id: crypto.randomUUID(),
          job_id: jobId,
        }));

      records.analysis_jobs.unshift(result);
      records.findings.push(...findings);

      return structuredClone(result);
    },
    async reauthenticate(password) {
      adminOnly();

      if (password !== DEMO_PASSWORD) {
        throw new ApiError(401, "INVALID_CREDENTIALS");
      }
    },
  };
}
