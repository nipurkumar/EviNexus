import { z } from "zod";
import { ApiError } from "./api-error";
export { ApiError } from "./api-error";
import type { components } from "./api.generated";

export type Session = components["schemas"]["Session"];
type Login = components["schemas"]["Login"];
type TokenUse = components["schemas"]["AccountTokenUse"];
type FreshAuthentication = components["schemas"]["FreshAuthentication"];

const sessionSchema = z.object({
  user_id: z.uuid(),
  csrf_token: z.string().min(1).max(128),
  authenticated_at: z.iso.datetime(),
  idle_expires_at: z.iso.datetime(),
  absolute_expires_at: z.iso.datetime(),
}) satisfies z.ZodType<Session>;

const problemSchema = z.object({ code: z.string(), correlation_id: z.uuid().optional() });

export async function request(path: string, options: RequestInit = {}, expected = 200) {
  const headers = new Headers(options.headers);
  if (!headers.has("Accept")) headers.set("Accept", "application/json, application/problem+json");
  if (options.body) headers.set("Content-Type", "application/json");
  let response: Response;
  try {
    response = await fetch(`/api/v1${path}`, {
      ...options, headers, credentials: "same-origin", cache: "no-store", redirect: "error",
    });
  } catch {
    throw new ApiError(503, "SERVICE_UNAVAILABLE");
  }
  if (response.status === expected) return response;
  throw await responseError(response);
}

export async function responseError(response: Response) {
  if (response.headers.get("Content-Type")?.includes("application/problem+json")) {
    return problemError(response.status, await response.json().catch(() => null));
  }
  // A missing route or non-contract response can come from the frontend or ingress.
  return new ApiError(503, "SERVICE_UNAVAILABLE");
}

export function problemError(status: number, payload: unknown) {
  const result = problemSchema.safeParse(payload);
  return result.success ? new ApiError(status, result.data.code, result.data.correlation_id) : new ApiError(503, "SERVICE_UNAVAILABLE");
}

async function readSession(response: Response): Promise<Session> {
  const result = sessionSchema.safeParse(await response.json().catch(() => null));
  if (!result.success) throw new ApiError(503, "SESSION_RESPONSE_INVALID");
  const { authenticated_at, idle_expires_at, absolute_expires_at } = result.data;
  const now = Date.now();
  if (Date.parse(authenticated_at) > Math.min(Date.parse(idle_expires_at), Date.parse(absolute_expires_at))) {
    throw new ApiError(503, "SESSION_RESPONSE_INVALID");
  }
  if (Math.min(Date.parse(idle_expires_at), Date.parse(absolute_expires_at)) <= now) {
    throw new ApiError(401, "AUTH_REQUIRED");
  }
  return result.data;
}

export async function createSession(body: Login) {
  return readSession(await request("/sessions", { method: "POST", body: JSON.stringify(body) }, 201));
}

export async function getSession(signal?: AbortSignal) {
  return readSession(await request("/sessions/current", { signal }));
}

export async function revokeSession(csrf: string) {
  await request("/sessions/current", { method: "DELETE", headers: { "X-CSRF-Token": csrf } }, 204);
}

export async function refreshAuthentication(body: FreshAuthentication, csrf: string) {
  return readSession(await request("/sessions/current/reauthentication", {
    method: "POST", headers: { "X-CSRF-Token": csrf }, body: JSON.stringify(body),
  }));
}

export async function redeemAccountToken(mode: "activate" | "reset", body: TokenUse) {
  await request(mode === "activate" ? "/account-activations" : "/password-resets", {
    method: "POST", body: JSON.stringify(body),
  }, 204);
}
