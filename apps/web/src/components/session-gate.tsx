"use client";

import { createContext, useContext, useEffect, useState, type ReactNode } from "react";
import { usePathname, useRouter } from "next/navigation";
import Link from "next/link";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { ApiError, getSession, refreshAuthentication, revokeSession, type Session } from "@/lib/api";
import { WorkspaceShell } from "@/components/workspace-shell";
import { Button } from "@/components/ui/button";
import { Notice } from "@/components/ui/notice";
import { Brand } from "@/components/brand";

import { workspaceApi } from "@/lib/workspace-api";
import { Providers } from "@/components/providers";
import { WorkbenchProvider } from "@/components/workbench/data-provider";

const sessionKey = ["current-session"] as const;
const SessionContext = createContext<Session | null>(null);

export function useSession() {
  return useContext(SessionContext);
}

export function SessionGate({ children }: { children: ReactNode }) {
  const queryClient = useQueryClient();
  const router = useRouter();
  const pathname = usePathname();
  const [signOutProblem, setSignOutProblem] = useState(false);
  const [busy, setBusy] = useState(false);
  const session = useQuery<Session | null>({
    queryKey: sessionKey,
    queryFn: async ({ signal }) => {
      try { return await getSession(signal); }
      catch (error) {
        if (error instanceof ApiError && error.status === 401) return null;
        throw error;
      }
    },
    refetchOnMount: "always",
    refetchOnWindowFocus: "always",
  });
  const account = session.data;
  const signIn = pathname === "/app/account" ? "/sign-in?next=%2Fapp%2Faccount" : "/sign-in";

  useEffect(() => {
    if (account === null) {
      queryClient.removeQueries({ predicate: ({ queryKey }) => queryKey[0] !== sessionKey[0] });
      router.replace(signIn);
    }
  }, [account, queryClient, router, signIn]);

  useEffect(() => {
    if (!account) return;
    const deadline = Math.min(Date.parse(account.idle_expires_at), Date.parse(account.absolute_expires_at));
    const timer = window.setTimeout(() => {
      void queryClient.cancelQueries({ queryKey: sessionKey }).then(() => {
        if (queryClient.getQueryData(sessionKey) === account) queryClient.setQueryData(sessionKey, null);
      });
    }, Math.max(0, Math.min(deadline - Date.now(), 2_147_483_647)));
    return () => window.clearTimeout(timer);
  }, [account, queryClient]);

  async function signOut() {
    if (!account || busy) return;
    setBusy(true);
    setSignOutProblem(false);
    try {
      await revokeSession(account.csrf_token);
    } catch (error) {
      if (!(error instanceof ApiError && error.status === 401)) {
        setSignOutProblem(true);
        setBusy(false);
        void session.refetch();
        return;
      }
    }
    await queryClient.cancelQueries();
    queryClient.removeQueries({ predicate: ({ queryKey }) => queryKey[0] !== sessionKey[0] });
    queryClient.setQueryData(sessionKey, null);
  }

  if (session.isPending || account === null || session.isError) return <main id="main-content" tabIndex={-1} className="public-wrap guard-view">
    <Brand />
    {session.isError && account !== null ?
      <>
        <h1>Session check unavailable</h1>
        <Notice tone="error" announce>The authentication service could not confirm your session.</Notice>
        <div className="hero-actions">
          <Button onClick={() => void session.refetch()} disabled={session.isFetching}>Retry session check</Button>
          <Link href="/sign-in">Return to sign in</Link>
        </div>
      </> :
      <>
        <h1>Workspace access</h1>
        <p role="status">{account === null ? "Taking you to sign in…" : "Checking your session…"}</p>
      </>}
  </main>;

  const expire = () => queryClient.setQueryData(sessionKey, null);
  function csrf() {
    const current = queryClient.getQueryData<Session | null>(sessionKey);
    if (!current) throw new ApiError(401, "AUTH_REQUIRED");
    return current.csrf_token;
  }
  const data = workspaceApi(csrf, expire, async (password) => {
    try {
      const updated = await refreshAuthentication({ password }, csrf());
      await queryClient.cancelQueries({ queryKey: sessionKey });
      queryClient.setQueryData(sessionKey, updated);
    } catch (error) {
      if (error instanceof ApiError && error.status === 401 && error.code === "AUTH_REQUIRED") expire();
      throw error;
    }
  });

  return <SessionContext.Provider value={account ?? null}>
    <Providers key={account?.user_id}>
      <WorkbenchProvider value={{ data, base: "/app", synthetic: false, actorId: account?.user_id ?? "" }}>
        <WorkspaceShell accountAction={<Button variant="secondary" disabled={busy} onClick={() => void signOut()}>
          {busy ? "Signing out…" : "Sign out"}
        </Button>}>
          {signOutProblem && <Notice tone="error" announce>Sign-out could not be confirmed. Retry when the service is reachable.</Notice>}
          {children}
        </WorkspaceShell>
      </WorkbenchProvider>
    </Providers>
  </SessionContext.Provider>;
}
