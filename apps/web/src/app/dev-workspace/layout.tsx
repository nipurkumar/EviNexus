import { Suspense, type ReactNode } from "react";
import { notFound } from "next/navigation";
import { FixtureShell } from "@/components/workbench/fixture-shell";

export const dynamic = "force-dynamic";
export const metadata = { title: "Development workspace", robots: { index: false, follow: false } };

export default function DevelopmentLayout({ children }: { children: ReactNode }) {
  if (process.env.NODE_ENV !== "development" || process.env.EVINEXUS_DEV_FIXTURES !== "1") notFound();
  return <Suspense fallback={<p role="status">Loading fixture workspace…</p>}>
    <FixtureShell>{children}</FixtureShell>
  </Suspense>;
}
