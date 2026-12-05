import { ApiError, problemError, request } from "./api";
import type { Data, ListOptions, WorkspaceData } from "./workspace-data";

function identifier(value: string) {
  if (!/^[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}$/i.test(value)) {
    throw new ApiError(404, "NOT_FOUND");
  }
  return value;
}

export function workspaceApi(
  getCsrf: () => string,
  onUnauthorized: () => void,
  reauthenticate: WorkspaceData["reauthenticate"],
): WorkspaceData {
  function failed(error: unknown): never {
    if (error instanceof ApiError && error.status === 401) onUnauthorized();
    throw error;
  }

  async function read<T>(path: string, signal?: AbortSignal): Promise<T> {
    try { return await (await request(path, { signal })).json() as T; }
    catch (error) { return failed(error); }
  }

  function list<T>(path: string, { signal, ...options }: ListOptions) {
    const query = new URLSearchParams();
    for (const [name, value] of Object.entries(options)) {
      if (value !== undefined && value !== "") query.set(name, String(value));
    }
    return read<T>(`${path}?${query}`, signal);
  }

  async function write(path: string, method: string, expected: number, body: unknown,
    extra: Record<string, string> = {}) {
    try {
      return await request(path, {
        method,
        body: JSON.stringify(body),
        headers: { "X-CSRF-Token": getCsrf(), ...extra },
      }, expected);
    } catch (error) { return failed(error); }
  }

  async function attachment(path: string) {
    try {
      const response = await request(path, { method: "POST", headers: {
        "X-CSRF-Token": getCsrf(), "Accept": "application/octet-stream, application/problem+json",
      } });
      if (response.headers.get("Content-Type")?.split(";")[0] !== "application/octet-stream" ||
        !response.headers.get("Content-Disposition")?.toLowerCase().startsWith("attachment")) {
        throw new ApiError(503, "SERVICE_UNAVAILABLE");
      }
      return response;
    } catch (error) { return failed(error); }
  }

  const match = (version: number) => ({ "If-Match": `"${version}"` });
  const once = (key: string) => ({ "Idempotency-Key": key });

  return {
    summary: (signal) => read("/dashboard/summary", signal),
    caseAccess: (id, signal) => read(`/cases/${identifier(id)}/access`, signal),
    downloadOriginal: (id) => attachment(`/evidence/${identifier(id)}/downloads`),
    downloadArtifact: (id) => attachment(`/derived-artifacts/${identifier(id)}/downloads`),
    operations: {
      reports: (id, options) => list(`/cases/${identifier(id)}/reports`, options),
      versions: (id, options) => list(`/reports/${identifier(id)}/versions`, options),
      draft: (id) => read(`/reports/${identifier(id)}/draft`),
      async createReport(id, input, key) {
        return (await write(`/cases/${identifier(id)}/reports`, "POST", 201, input, once(key))).json();
      },
      async publish(id, version, input, key) {
        return (await write(`/reports/${identifier(id)}/versions`, "POST", 201, input, { ...match(version), ...once(key) })).json();
      },
      checkpoints: (id, options) => list(`/cases/${identifier(id)}/audit-checkpoints`, options),
      systemAudit: (options) => list("/admin/audit-events", options),
      users: (options) => list("/admin/users", options),
      async issueToken(id, purpose) {
        return (await write(`/admin/users/${identifier(id)}/${purpose}-token`, "POST", 201, undefined)).json();
      },
      async invite(email, key) { return (await write("/admin/users", "POST", 201, { email }, once(key))).json(); },
      async eligibility(user, input) {
        return (await write(`/admin/users/${identifier(user.id)}/eligibilities`, "PUT", 200, input, match(user.version))).json();
      },
      async status(user, input) {
        return (await write(`/admin/users/${identifier(user.id)}/status`, "PUT", 200, input, match(user.version))).json();
      },
      policies: (options) => list("/retention-policies", options),
      async createPolicy(input, key) { return (await write("/admin/retention-policies", "POST", 201, input, once(key))).json(); },
      retention: (id) => read(`/cases/${identifier(id)}/retention`),
      async setRetention(id, version, input) {
        return (await write(`/cases/${identifier(id)}/retention`, "PUT", 200, input, match(version))).json();
      },
    },
    investigations: (options) => list("/investigations", options),
    investigation: (id, signal) => read(`/investigations/${identifier(id)}`, signal),
    async createInvestigation(input, key) {
      return (await write("/investigations", "POST", 201, input, { "Idempotency-Key": key })).json();
    },
    cases: (options) => list("/cases", options),
    case: (id, signal) => read(`/cases/${identifier(id)}`, signal),
    async createCase(id, input, key) {
      return (await write(`/investigations/${identifier(id)}/cases`, "POST", 201, input, { "Idempotency-Key": key })).json();
    },
    memberships: (id, options) => list(`/cases/${identifier(id)}/memberships`, options),
    async setMember(caseId, userId, version, body) {
      await write(`/cases/${identifier(caseId)}/memberships/${identifier(userId)}`, "PUT", 200, body, { "If-Match": `"${version}"` });
    },
    async revokeMember(caseId, userId, version, reason) {
      await write(`/cases/${identifier(caseId)}/memberships/${identifier(userId)}/revocation`, "POST", 204, { reason }, { "If-Match": `"${version}"` });
    },
    evidence: (id, options) => list(`/cases/${identifier(id)}/evidence`, options),
    evidenceItem: (id, signal) => read(`/evidence/${identifier(id)}`, signal),
    checks: (id, options) => list(`/evidence/${identifier(id)}/integrity-checks`, options),
    jobs: (id, options) => list(`/evidence/${identifier(id)}/analysis-jobs`, options),
    activity: (id, options) => list(`/cases/${identifier(id)}/audit-events`, options),
    async acquire(caseId, input, key) {
      return (await write(`/cases/${identifier(caseId)}/acquisitions`, "POST", 201, input, { "Idempotency-Key": key })).json();
    },
    async retryAcquisition(item, input, key) {
      const { label: _label, ...metadata } = input;
      void _label;
      return (await write(`/evidence/${identifier(item.id)}/acquisitions`, "POST", 201, metadata,
        { "Idempotency-Key": key, "If-Match": `"${item.version}"` })).json();
    },
    acquisition: (id, signal) => read(`/acquisitions/${identifier(id)}`, signal),
    upload(id, file, progress, signal) {
      if (signal.aborted) return Promise.reject(new ApiError(499, "TRANSFER_STOPPED"));
      return new Promise<Data["Acquisition"]>((resolve, reject) => {
        const xhr = new XMLHttpRequest();
        xhr.open("PUT", `/api/v1/acquisitions/${identifier(id)}/content`);
        xhr.setRequestHeader("Content-Type", "application/octet-stream");
        xhr.setRequestHeader("Accept", "application/json, application/problem+json");
        xhr.setRequestHeader("X-CSRF-Token", getCsrf());
        xhr.responseType = "json";
        xhr.timeout = 30 * 60 * 1000;
        const abort = () => xhr.abort();
        signal.addEventListener("abort", abort, { once: true });
        xhr.upload.onprogress = (event) => progress(event.lengthComputable ? event.loaded : null);
        xhr.onloadend = () => signal.removeEventListener("abort", abort);
        xhr.onload = () => {
          if (xhr.status === 202 && xhr.response?.id === id) { resolve(xhr.response as Data["Acquisition"]); return; }
          if (xhr.status === 401) onUnauthorized();
          reject(problemError(xhr.status, xhr.response));
        };
        xhr.onerror = xhr.ontimeout = () => reject(new ApiError(503, "TRANSFER_STATUS_UNKNOWN"));
        xhr.onabort = () => reject(new ApiError(499, "TRANSFER_STOPPED"));
        xhr.send(file);
      });
    },
    async requestCheck(id, key) {
      return (await write(`/evidence/${identifier(id)}/integrity-checks`, "POST", 202, undefined, { "Idempotency-Key": key })).json();
    },
    check: (id, signal) => read(`/integrity-checks/${identifier(id)}`, signal),
    transfers: (id, options) => list(`/evidence/${identifier(id)}/custody-transfers`, options),
    custody: (id, options) => list(`/evidence/${identifier(id)}/custody-events`, options),
    async proposeTransfer(id, input, key) {
      return (await write(`/evidence/${identifier(id)}/custody-transfers`, "POST", 201, input, { "Idempotency-Key": key })).json();
    },
    async decideTransfer(item, input, key) {
      return (await write(`/custody-transfers/${identifier(item.id)}/decisions`, "POST", 200, input,
        { "Idempotency-Key": key, "If-Match": `"${item.version}"` })).json();
    },
    async requestAnalysis(id, key) {
      return (await write(`/evidence/${identifier(id)}/analysis-jobs`, "POST", 202, { profile: "FILE_METADATA_V1" },
        { "Idempotency-Key": key })).json();
    },
    findings: (id, options) => list(`/analysis-jobs/${identifier(id)}/findings`, options),
    artifacts: (id, options) => list(`/analysis-jobs/${identifier(id)}/derived-artifacts`, options),
    duplicates: (id, options) => list(`/evidence/${identifier(id)}/duplicates`, options),
    reauthenticate,
  };
}
