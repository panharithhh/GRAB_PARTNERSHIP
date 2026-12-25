"use client";

import { zodResolver } from "@hookform/resolvers/zod";
import { useRouter } from "next/navigation";
import { useEffect } from "react";
import { useForm, useWatch } from "react-hook-form";
import { PasswordField } from "@/components/auth/PasswordField";
import { PasswordStrength } from "@/components/auth/PasswordStrength";
import { Button } from "@/components/ui/button";
import { clearOtpCooldown } from "@/lib/auth-recovery";
import { notify } from "@/lib/notifications";
import { resetPasswordSchema, type ResetPasswordValues } from "@/lib/schemas/auth";
import { supabase } from "@/lib/supabase";

const EMAIL_KEY = "event-partner:recovery-email";
const VERIFIED_KEY = "event-partner:reset-verified";

export function ResetPasswordForm() {
  const router = useRouter();
  const {
    control,
    handleSubmit,
    register,
    formState: { errors, isSubmitting },
  } = useForm<ResetPasswordValues>({
    resolver: zodResolver(resetPasswordSchema),
    defaultValues: { password: "", confirmPassword: "" },
  });
  const password = useWatch({ control, name: "password" });

  useEffect(() => {
    let active = true;
    async function checkRecoverySession() {
      const verified = window.sessionStorage.getItem(VERIFIED_KEY) === "1";
      const { data } = await supabase().auth.getUser();
      if (active && (!verified || !data.user)) router.replace("/forgot-password");
    }
    void checkRecoverySession();
    return () => { active = false; };
  }, [router]);

  async function onSubmit({ password: newPassword }: ResetPasswordValues) {
    const loadingId = notify.loading("Updating your password…");
    const { error } = await supabase().auth.updateUser({ password: newPassword });
    notify.dismiss(loadingId);
    if (error) {
      notify.error("We couldn't update your password. Please request a new code and try again.");
      return;
    }
    notify.success("Password updated successfully!");
    await supabase().auth.signOut();
    window.sessionStorage.removeItem(EMAIL_KEY);
    window.sessionStorage.removeItem(VERIFIED_KEY);
    clearOtpCooldown();
    router.replace("/password-reset-success");
  }

  return (
    <form className="grid gap-5" onSubmit={handleSubmit(onSubmit)} noValidate>
      <div className="grid gap-4">
        <PasswordField label="New password" autoComplete="new-password" {...register("password")} error={errors.password?.message} />
        <PasswordStrength password={password} />
        <PasswordField label="Confirm new password" autoComplete="new-password" {...register("confirmPassword")} error={errors.confirmPassword?.message} />
      </div>
      <Button type="submit" disabled={isSubmitting} className="w-full">{isSubmitting ? "Updating password…" : "Reset password"}</Button>
    </form>
  );
}
