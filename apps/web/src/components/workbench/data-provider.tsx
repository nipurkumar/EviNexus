"use client";

import { useQuery } from "@tanstack/react-query";
import { createContext, useContext, type ReactNode } from "react";
import type { WorkspaceData } from "@/lib/workspace-data";

type Workspace = { data: WorkspaceData; base: string; synthetic: boolean; actorId: string };
const Context = createContext<Workspace | null>(null);

export function WorkbenchProvider({ value, children }: { value: Workspace; children: ReactNode }) {
  return <Context.Provider value={value}>{children}</Context.Provider>;
}

export function useWorkbench() {
  const context = useContext(Context);
  if (!context) throw new Error("Workspace data provider is missing.");
  return context;
}


export function useCaseAccess(caseId: string) {
  const { data } = useWorkbench();
  const query = useQuery({ queryKey: ["case-access", caseId], enabled: !!data.caseAccess,
    queryFn: ({ signal }) => data.caseAccess!(caseId, signal) });
  return {
    query,
    allows: (permission: string) => !data.caseAccess || query.data?.permissions.includes(permission) === true,
  };
}
