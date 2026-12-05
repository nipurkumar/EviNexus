"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useState, type FormEvent } from "react";
import { ArrowUpRight, ShieldCheck } from "lucide-react";
import { Brand } from "@/components/brand";
import { Button } from "@/components/ui/button";
import {
  demoAccounts,
  DEMO_PASSWORD,
  DEMO_SESSION_KEY,
} from "@/lib/demo/accounts";

export function DemoLogin() {
  const router = useRouter();
  const [email, setEmail] = useState(demoAccounts[1].email);
  const [password, setPassword] = useState(DEMO_PASSWORD);
  const [error, setError] = useState("");

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();

    const account = demoAccounts.find(
      (item) => item.email === email.trim().toLowerCase()
    );

    if (!account || password !== DEMO_PASSWORD) {
      setError("Select a demo account and use the published demo password.");
      return;
    }

    sessionStorage.setItem(DEMO_SESSION_KEY, account.role);
    router.push("/demo/workspace");
  }

  return <>
    <header className="public-header">
      <div className="public-wrap header-inner">
        <Brand />
        <Link href="/">Back to website</Link>
      </div>
    </header>

    <main id="main-content" className="demo-entry">
      <section className="demo-introduction">
        <div className="demo-eyebrow">
          <ShieldCheck size={18} aria-hidden="true" />
          PUBLIC PORTFOLIO SANDBOX
        </div>
        <h1>Explore EviNexus.</h1>
        <p className="muted">
          Experience digital evidence workflows through five
          distinct forensic roles.
        </p>

        <div className="demo-role-grid">
          {demoAccounts.map((account) =>
            <button
              key={account.role}
              type="button"
              className="demo-role-card"
              aria-pressed={email === account.email}
              onClick={() => {
                setEmail(account.email);
                setPassword(DEMO_PASSWORD);
                setError("");
              }}
            >
              <strong>{account.title}</strong>
              <span>{account.description}</span>
              <small>{account.email}</small>
            </button>
          )}
        </div>
      </section>

      <section className="auth-panel demo-login-panel">
        <h2>Demo sign in</h2>
        <p className="muted">
          Select a role to automatically fill its public credentials.
        </p>

        <form className="auth-form" onSubmit={submit}>
          <label htmlFor="demo-email">Demo email</label>
          <input
            id="demo-email"
            type="email"
            value={email}
            onChange={(e) => setEmail(e.target.value)}
            required
            autoComplete="off"
          />

          <label htmlFor="demo-password">Demo password</label>
          <input
            id="demo-password"
            type="text"
            value={password}
            onChange={(e) => setPassword(e.target.value)}
            required
            autoComplete="off"
          />

          {error && <p role="alert">{error}</p>}

          <Button type="submit">
            Launch workspace <ArrowUpRight size={17} />
          </Button>
        </form>

        <div className="demo-disclosure">
          <strong>Isolated demonstration</strong>
          <p>
            No production account is authenticated. Records are
            synthetic, operations are simulated, and changes are
            temporary. Do not enter personal information or
            confidential evidence.
          </p>
        </div>
      </section>
    </main>
  </>;
}
