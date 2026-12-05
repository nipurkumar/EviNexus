"use client";

import Link from "next/link";
import { useState, useSyncExternalStore, type ReactNode } from "react";
import { useRouter, usePathname } from "next/navigation";
import {
  QueryClient,
  QueryClientProvider,
} from "@tanstack/react-query";
import { WorkspaceShell } from "@/components/workspace-shell";
import { WorkbenchProvider } from "@/components/workbench/data-provider";
import {
  fixtureActors,
  roles,
  type FixtureRole,
} from "@/lib/fixtures/workspace";
import { publicDemoWorkspace } from "@/lib/demo/workspace";
import { DEMO_SESSION_KEY } from "@/lib/demo/accounts";

function routeAllowed(
  role: FixtureRole,
  pathname: string
): boolean {
  const base = "/demo/workspace";
  const [section, id, view, item] = pathname
    .slice(base.length)
    .split("/")
    .filter(Boolean);

  if (!section) return true;

  if (section === "administration" ||
      section === "system-audit") {
    return role === "administrator";
  }

  if (role === "administrator") return false;

  if (section === "queue") {
    return role === "investigator" ||
      role === "analyst";
  }

  if (section === "investigations") {
    if (id === "new" || view === "new-case") {
      return role === "investigator";
    }

    return true;
  }

  if (section === "attempts") {
    return role === "custodian" ||
      role === "investigator";
  }

  if (section === "cases") {
    if (view === "acquire") {
      return role === "custodian" && !item;
    }

    if (view === "reports") {
      return role === "investigator" ||
        role === "analyst" ||
        role === "auditor";
    }

    if (view === "audit") {
      return role === "investigator" ||
        role === "auditor";
    }

    if (view === "members" || view === "retention") {
      return false;
    }

    return true;
  }

  return false;
}

function DemoWorkspace({
  role,
  children,
}: {
  role: FixtureRole;
  children: ReactNode;
}) {
  const router = useRouter();
  const pathname = usePathname();
  const allowed = routeAllowed(role, pathname);

  const [client] = useState(
    () => new QueryClient({
      defaultOptions: { queries: { retry: false } },
    })
  );

  const [data] = useState(() => publicDemoWorkspace(role));

  return <QueryClientProvider client={client}>
    <WorkbenchProvider value={{
      data,
      base: "/demo/workspace",
      synthetic: true,
      actorId: fixtureActors[role],
    }}>
      <WorkspaceShell
        fixture
        demo
        role={roles[role]}
        accountAction={
          <Link href="/demo" onClick={() => {
            sessionStorage.removeItem(DEMO_SESSION_KEY);
            client.clear();
          }}>
            Exit demo
          </Link>
        }
      >
        <nav aria-label="Demo roles" className="fixture-roles">
          {Object.entries(roles).map(([id, title]) =>
            <button
              key={id}
              type="button"
              className="demo-switch-role"
              aria-pressed={id === role}
              onClick={() => {
                sessionStorage.setItem(DEMO_SESSION_KEY, id);
                router.replace("/demo/workspace");
                window.dispatchEvent(new Event("evinexus-demo-role"));
              }}
            >
              {title}
            </button>
          )}
        </nav>

        <div className="demo-recorded-notice" role="note">
          <strong>Recorded results and simulation</strong>
          <p>
            Historical results originate from controlled local
            forensic examinations of synthetic evidence.
            New integrity checks replay recorded outcomes.
            Simulated analysis jobs replay existing forensic
            findings without executing a live parser or
            generating new forensic artifacts.
            Newly created investigations and cases are temporary
            browser-only demonstration records.
            Historical evidence bytes are not available here.
            Newly generated synthetic samples are hashed locally
            using browser cryptography. Custody operations are
            simulations, not trusted forensic ledger records.
            New report publications produce synthetic JSON
            snapshots with browser-calculated fingerprints.
            Audit events are simulated; trusted historical
            checkpoints are not included.
            Changes reset when the workspace is reloaded
            or the demo role is switched.
          </p>
        </div>
        {allowed ? children : (
          <section className="workbench-block">
            <h1>Access restricted</h1>
            <p>
              Your current demo role does not have
              permission to access this workspace section.
            </p>
            <Link href="/demo/workspace">
              Return to command center
            </Link>
          </section>
        )}
      </WorkspaceShell>
    </WorkbenchProvider>
  </QueryClientProvider>;
}

function subscribe(callback: () => void) {
  window.addEventListener("evinexus-demo-role", callback);
  window.addEventListener("storage", callback);
  return () => {
    window.removeEventListener("evinexus-demo-role", callback);
    window.removeEventListener("storage", callback);
  };
}

function getRole(): FixtureRole | null {
  const requested = sessionStorage.getItem(DEMO_SESSION_KEY);
  return requested && Object.hasOwn(roles, requested)
    ? requested as FixtureRole
    : null;
}

export function DemoShell({ children }: { children: ReactNode }) {
  const role = useSyncExternalStore(
    subscribe,
    getRole,
    () => null
  );

  const mounted = useSyncExternalStore(
    subscribe,
    () => true,
    () => false
  );

  if (!mounted) {
    return <main className="auth-main">
      <p role="status">Loading demo workspace...</p>
    </main>;
  }

  if (!role) {
    return <main className="auth-main">
      <section className="auth-panel">
        <h1>Select a demo account</h1>
        <Link href="/demo">Return to demo sign in</Link>
      </section>
    </main>;
  }

  return <DemoWorkspace key={role} role={role}>
    {children}
  </DemoWorkspace>;
}
