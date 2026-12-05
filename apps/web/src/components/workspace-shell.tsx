"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import { useState, type ReactNode } from "react";
import { Dialog, Tooltip } from "radix-ui";
import { Folder, FolderSearch, LayoutDashboard, Menu, Shield, UserRound, X } from "lucide-react";
import { Brand } from "@/components/brand";
import { Button } from "@/components/ui/button";
import { Notice } from "@/components/ui/notice";

function Navigation({ fixture, role, close, demo = false }:
  { fixture: boolean; role?: string; close?: () => void; demo?: boolean }) {
  const path = usePathname();
  const start = demo ? "/demo/workspace" : fixture ? "/dev-workspace" : "/app";

  const showCases = !demo || role !== "Administrator";
  const showQueue = !demo ||
    role === "Investigator" ||
    role === "Forensic Analyst";

  return <nav aria-label="Workspace navigation" className="workspace-nav">
    <Link href={start} aria-current={path === start ? "page" : undefined} onClick={close}>
      <LayoutDashboard aria-hidden="true" size={18} /> Command center
    </Link>
    {showCases && <Link href={`${start}/investigations`} aria-current={path.startsWith(`${start}/investigations`) ? "page" : undefined} onClick={close}>
      <FolderSearch aria-hidden="true" size={18} /> Investigations
    </Link>}
    {showCases && <Link href={`${start}/cases`} aria-current={path.startsWith(`${start}/cases`) ? "page" : undefined} onClick={close}>
      <Folder aria-hidden="true" size={18} /> Cases
    </Link>}
    {showQueue && <Link href={`${start}/queue`} onClick={close}>Processing queue</Link>}
    {(!fixture || role === "Administrator") && <Link href={`${start}/administration`} onClick={close}>
      <Shield aria-hidden="true" size={18} /> Administration
    </Link>}
    {!fixture && <Link href="/app/account" aria-current={path === "/app/account" ? "page" : undefined} onClick={close}>
      <UserRound aria-hidden="true" size={18} /> Account
    </Link>}
  </nav>;
}

export function WorkspaceShell({ children, fixture = false, role, accountAction, demo = false }:
  { children: ReactNode; fixture?: boolean; role?: string; accountAction?: ReactNode; demo?: boolean }) {
  const [open, setOpen] = useState(false);
  const [pointerEntry, setPointerEntry] = useState(false);
  return <div className="workspace-layout">
    <aside className="workspace-sidebar">
      <Brand href={demo ? "/demo/workspace" : fixture ? "/dev-workspace" : "/app"} />
      <Navigation fixture={fixture} role={role} demo={demo} />
    </aside>
    <div className="workspace-body">
      <header className="workspace-header">
        <div className="workspace-header-leading">
          <Dialog.Root open={open} onOpenChange={setOpen}>
            <Dialog.Trigger asChild><Button variant="secondary" className="menu-trigger" aria-label="Open navigation"
              onClick={(event) => setPointerEntry(event.detail > 0)}><Menu size={20} /></Button></Dialog.Trigger>
            <Dialog.Portal>
              <Dialog.Overlay className="drawer-overlay" data-pointer-entry={pointerEntry ? "" : undefined} />
              <Dialog.Content className="drawer" data-pointer-entry={pointerEntry ? "" : undefined}>
                <div className="drawer-title"><Dialog.Title>Workspace</Dialog.Title>
                  <Dialog.Close asChild><Button variant="quiet" aria-label="Close navigation"><X size={20} /></Button></Dialog.Close>
                </div>
                <Dialog.Description className="sr-only">Navigate EviNexus</Dialog.Description>
                <Navigation fixture={fixture} role={role} demo={demo} close={() => setOpen(false)} />
              </Dialog.Content>
            </Dialog.Portal>
          </Dialog.Root>
          <span>{demo ? "Public demo workspace" : fixture ? "Development workspace" : "Workspace"}</span>
        </div>
        {accountAction}
      </header>
      <main id="main-content" tabIndex={-1} className="workspace-content">
        {fixture && !demo && <Notice tone="warning"><strong>Development fixture.</strong> Synthetic role and session display only. No account is authenticated. All workspace records and outcomes are synthetic.</Notice>}
        {demo && <Notice tone="warning">
          <strong>Public sandbox.</strong> Synthetic records and simulated
          operations. No production authentication or backend connection.
          Changes reset when the workspace is restarted.
        </Notice>}
        <Tooltip.Provider delayDuration={500}>{children}</Tooltip.Provider>
      </main>
    </div>
  </div>;
}
