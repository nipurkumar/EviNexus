import type { ReactNode } from "react";
import { Providers } from "@/components/providers";
import { SessionGate } from "@/components/session-gate";

export const metadata = { robots: { index: false, follow: false } };

export default function WorkspaceLayout({ children }: { children: ReactNode }) {
  return <Providers><SessionGate>{children}</SessionGate></Providers>;
}
