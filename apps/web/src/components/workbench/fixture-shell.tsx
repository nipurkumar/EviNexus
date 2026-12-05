"use client";

import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { useState, type ReactNode } from "react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { WorkspaceShell } from "@/components/workspace-shell";
import { fixtureActors, fixtureWorkspace, roles, type FixtureRole } from "@/lib/fixtures/workspace";
import { WorkbenchProvider } from "./data-provider";

export function FixtureShell({ children }: { children: ReactNode }) {
  const requested = useSearchParams().get("role");
  const [role] = useState<FixtureRole>(() => requested && Object.hasOwn(roles, requested) ? requested as FixtureRole : "investigator");
  const [client] = useState(() => new QueryClient({ defaultOptions: { queries: { retry: false } } }));
  const [data] = useState(() => fixtureWorkspace(role));
  return <QueryClientProvider client={client}>
    <WorkbenchProvider value={{ data, base: "/dev-workspace", synthetic: true, actorId: fixtureActors[role] }}>
      <WorkspaceShell fixture role={roles[role]} accountAction={<Link href="/sign-in">Real sign in</Link>}>
        <nav aria-label="Fixture roles" className="fixture-roles">
          {Object.entries(roles).map(([id, title]) =>
            <a key={id} href={`/dev-workspace?role=${id}`} aria-current={id === role ? "page" : undefined}>{title}</a>)}
        </nav>
        {children}
      </WorkspaceShell>
    </WorkbenchProvider>
  </QueryClientProvider>;
}
