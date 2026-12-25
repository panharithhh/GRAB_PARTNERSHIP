"use client";

import Link from "next/link";
import { zodResolver } from "@hookform/resolvers/zod";
import { useRouter } from "next/navigation";
import { useForm } from "react-hook-form";
import { Field } from "@/components/Field";
import { Button } from "@/components/ui/button";
import { getOtpCooldownSeconds, isRateLimitError, startOtpCooldown } from "@/lib/auth-recovery";
import { emailSchema, type EmailValues } from "@/lib/schemas/auth";
import { notify } from "@/lib/notifications";
import { supabase } from "@/lib/supabase";

const EMAIL_KEY = "event-partner:recovery-email";

export function ForgotPasswordForm() {
  const router = useRouter();
  const {
    handleSubmit,
    register,
    formState: { errors, isSubmitting },
  } = useForm<EmailValues>({ resolver: zodResolver(emailSchema), defaultValues: { email: "" } });

  async function onSubmit({ email }: EmailValues) {
    const remaining = getOtpCooldownSeconds();
    if (remaining) {
      notify.warning(`Please wait ${remaining} seconds before requesting another code.`);
      return;
    }
    const loadingId = notify.loading("Sending verification code…");
    const { error } = await supabase().auth.resetPasswordForEmail(email);
    notify.dismiss(loadingId);
    if (error) {
      if (isRateLimitError(error)) {
        startOtpCooldown();
        notify.warning("Too many requests. Please wait before requesting another code.");
        return;
      }
      notify.error("We couldn't send a code right now. Please try again.");
      return;
    }
    startOtpCooldown();
    window.sessionStorage.setItem(EMAIL_KEY, email);
    notify.info("If an account exists, a verification code has been sent.");
    router.push("/verify-otp");
  }

  return (
    <form className="grid gap-5" onSubmit={handleSubmit(onSubmit)} noValidate>
      <Field
        label="Work email"
        type="email"
        placeholder="you@company.com"
        autoComplete="email"
        {...register("email")}
        error={errors.email?.message}
      />
      <p className="text-xs leading-5 text-muted-foreground">For your security, we’ll show the same message whether or not the email is registered.</p>
      <Button type="submit" disabled={isSubmitting} className="w-full">
        {isSubmitting ? "Sending code…" : "Send verification code"}
      </Button>
      <Link href="/login" className="text-center text-xs font-bold text-primary hover:underline">Back to login</Link>
    </form>
  );
}
