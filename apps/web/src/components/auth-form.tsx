"use client";

import { useRef, useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useForm } from "react-hook-form";
import { zodResolver } from "@hookform/resolvers/zod";
import { z } from "zod";
import { Eye, EyeOff } from "lucide-react";
import { ApiError, createSession, redeemAccountToken } from "@/lib/api";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Notice } from "@/components/ui/notice";

type Mode = "sign-in" | "activate" | "reset";
const actions = { "sign-in": "Sign in", activate: "Activate account", reset: "Reset password" };
const signInSchema = z.object({
  identifier: z.string().trim().max(254).pipe(z.email({ message: "Enter a valid email address." })),
  password: z.string().min(1, "Enter your password.").max(128, "Use at most 128 characters."),
});
const tokenSchema = z.object({
  identifier: z.string().trim().min(1, "Enter the token provided by your administrator.").max(128, "Check the token length."),
  password: z.string().min(15, "Use at least 15 characters.").max(128, "Use at most 128 characters."),
});

export function AuthForm({ mode, returnTo = "/app" }: { mode: Mode; returnTo?: "/app" | "/app/account" }) {
  const router = useRouter();
  const isSignIn = mode === "sign-in";
  const [visible, setVisible] = useState(false);
  const [failure, setFailure] = useState<{ message: string; correlationId?: string }>();
  const [complete, setComplete] = useState(false);
  const summary = useRef<HTMLDivElement>(null);
  const { register, handleSubmit, resetField, reset, formState: { errors, isSubmitting } } = useForm({
    resolver: zodResolver(isSignIn ? signInSchema : tokenSchema),
    defaultValues: { identifier: "", password: "" },
    shouldFocusError: false,
  });

  const focusSummary = () => requestAnimationFrame(() => summary.current?.focus());
  const identifierLabel = isSignIn ? "Email address" : "Account token";
  const submitLabel = actions[mode];

  async function submit({ identifier, password }: z.infer<typeof signInSchema>) {
    setFailure(undefined);
    try {
      if (isSignIn) {
        await createSession({ email: identifier, password });
        reset();
        router.replace(returnTo);
        return;
      }
      await redeemAccountToken(mode === "activate" ? "activate" : "reset", { token: identifier, password });
      reset();
      setComplete(true);
      focusSummary();
    } catch (error) {
      resetField("password");
      if (!isSignIn) resetField("identifier");
      setVisible(false);
      const issue = error instanceof ApiError ? error : undefined;
      let message = "The authentication service is unavailable. Try again when it is connected.";
      if (issue?.status === 429) message = "Too many attempts. Wait before trying again.";
      else if (issue && [400, 401, 403, 404, 409, 422].includes(issue.status)) {
        message = isSignIn ? "Sign-in failed. Check your credentials and try again." :
          "This token could not be used. Ask your administrator for a replacement.";
      }
      setFailure({ message, correlationId: issue?.correlationId });
      focusSummary();
    }
  }

  if (complete) return <div ref={summary} tabIndex={-1}>
    <Notice announce>{mode === "activate" ? "Your account is active." : "Your password was reset."}</Notice>
    <Button asChild className="auth-next"><Link href="/sign-in">Sign in</Link></Button>
  </div>;

  return <form method="post" noValidate onSubmit={(event) => void handleSubmit(submit, () => { setFailure(undefined); focusSummary(); })(event)} className="auth-form">
    {(failure || errors.identifier || errors.password) && <div ref={summary} tabIndex={-1}>
      <Notice tone="error" announce>
        {failure ? <>{failure.message}{failure.correlationId && <p>Reference <code>{failure.correlationId}</code></p>}</> :
          <><strong>Check the highlighted fields</strong><ul>
            {errors.identifier && <li><a href="#identifier">{errors.identifier.message}</a></li>}
            {errors.password && <li><a href="#password">{errors.password.message}</a></li>}
          </ul></>}
      </Notice>
    </div>}
    <div className="field">
      <label htmlFor="identifier">{identifierLabel}</label>
      <Input {...register("identifier")} id="identifier" required
        type={isSignIn ? "email" : "password"} autoComplete={isSignIn ? "username" : "off"}
        maxLength={isSignIn ? 254 : 128} spellCheck={false} autoCapitalize="none"
        aria-invalid={!!errors.identifier} aria-describedby={errors.identifier ? "identifier-error" : undefined} />
      {errors.identifier && <p id="identifier-error" className="field-error">{errors.identifier.message}</p>}
    </div>
    <div className="field">
      <label htmlFor="password">{isSignIn ? "Password" : "New password"}</label>
      <div className="password-field">
        <Input {...register("password")} id="password" required type={visible ? "text" : "password"}
          autoComplete={isSignIn ? "current-password" : "new-password"} maxLength={128}
          aria-invalid={!!errors.password} aria-describedby={errors.password ? "password-error" : (!isSignIn ? "password-help" : undefined)} />
        <Button variant="quiet" className="icon-button" aria-label={visible ? "Hide password" : "Show password"}
          onClick={() => setVisible(!visible)}>{visible ? <EyeOff size={18} /> : <Eye size={18} />}</Button>
      </div>
      {errors.password ? <p id="password-error" className="field-error">{errors.password.message}</p> :
        !isSignIn && <p id="password-help" className="muted">Use 15–128 characters. You can use a password manager.</p>}
    </div>
    <Button type="submit" disabled={isSubmitting}>{isSubmitting ? "Submitting…" : submitLabel}</Button>
  </form>;
}
