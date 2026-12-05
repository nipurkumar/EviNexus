"use client";

import { useSession } from "@/components/session-gate";

function formatTime(value: string) {
  return new Date(value).toISOString().replace("T", " ").replace(/\.\d+Z$/, " UTC");
}

export default function AccountPage() {
  const session = useSession();
  if (!session) return null;
  return <section className="workspace-section">
    <h1>Account</h1>
    <h2>Current session</h2>
    <dl className="session-facts">
      <div><dt>Account ID</dt><dd><code>{session.user_id}</code></dd></div>
      <div><dt>Authenticated</dt><dd><time dateTime={session.authenticated_at}>{formatTime(session.authenticated_at)}</time></dd></div>
      <div><dt>Idle expiry</dt><dd><time dateTime={session.idle_expires_at}>{formatTime(session.idle_expires_at)}</time></dd></div>
      <div><dt>Absolute expiry</dt><dd><time dateTime={session.absolute_expires_at}>{formatTime(session.absolute_expires_at)}</time></dd></div>
    </dl>
  </section>;
}
