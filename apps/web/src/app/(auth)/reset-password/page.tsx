import Link from "next/link";
import { AuthForm } from "@/components/auth-form";

export const metadata = { title: "Reset password" };

export default function ResetPasswordPage() {
  return <section className="auth-panel">
    <h1>Reset password</h1>
    <p className="muted">Ask your administrator for a one-time reset token and enter it here.</p>
    <AuthForm mode="reset" />
    <div className="auth-links"><Link href="/sign-in">Back to sign in</Link></div>
  </section>;
}
