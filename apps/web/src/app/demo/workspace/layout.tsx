import type { ReactNode } from "react";
import { DemoShell } from "@/components/demo/demo-shell";

export const metadata = {
  title: "Public Demo Workspace",
  robots: { index: false, follow: false },
};

export default function DemoLayout({
  children,
}: {
  children: ReactNode;
}) {
  return <DemoShell>{children}</DemoShell>;
}
