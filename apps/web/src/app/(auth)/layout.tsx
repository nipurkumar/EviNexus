import type { ReactNode } from "react";
import { Brand } from "@/components/brand";

export default function AuthLayout({ children }: { children: ReactNode }) {
  return <div className="auth-layout">
    <header className="public-header"><div className="public-wrap header-inner"><Brand /></div></header>
    <main id="main-content" tabIndex={-1} className="auth-main">{children}</main>
  </div>;
}
