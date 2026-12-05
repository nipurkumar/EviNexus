import Link from "next/link";
import { AuthForm } from "@/components/auth-form";

export const metadata = { title: "Sign in" };

export default async function SignInPage({ searchParams }: { searchParams: Promise<{ next?: string }> }) {
  const requested = (await searchParams).next;
  return <section className="auth-panel">
    <h1>Sign in</h1>
    <p className="muted">Use the account issued by your EviNexus administrator.</p>
    <AuthForm mode="sign-in" returnTo={requested === "/app/account" ? "/app/account" : "/app"} />
    <div className="auth-links"><Link href="/activate">Activate account</Link><Link href="/reset-password">Reset password</Link></div>
  </section>;
}
