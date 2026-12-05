import Link from "next/link";
import { AuthForm } from "@/components/auth-form";

export const metadata = { title: "Activate account" };

export default function ActivatePage() {
  return <section className="auth-panel">
    <h1>Activate account</h1>
    <p className="muted">Enter the one-time activation token from your administrator.</p>
    <AuthForm mode="activate" />
    <div className="auth-links"><Link href="/sign-in">Back to sign in</Link></div>
  </section>;
}
