import type { ReactNode } from "react";
import { CircleAlert, Info } from "lucide-react";

export function Notice({ children, tone = "info", announce = false }:
  { children: ReactNode; tone?: "info" | "warning" | "error"; announce?: boolean }) {
  const Icon = tone === "error" ? CircleAlert : Info;
  return <div className={`notice notice-${tone}`} role={announce ? (tone === "error" ? "alert" : "status") : undefined}>
    <Icon aria-hidden="true" size={18} /><div>{children}</div>
  </div>;
}
