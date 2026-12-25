"use client";

import Link from "next/link";
import { zodResolver } from "@hookform/resolvers/zod";
import { useRouter } from "next/navigation";
import { useForm } from "react-hook-form";
import { Field } from "@/components/Field";
import { PasswordField } from "@/components/auth/PasswordField";
import { Button } from "@/components/ui/button";
import { loginSchema, type LoginValues } from "@/lib/schemas/auth";
import { notify } from "@/lib/notifications";
import { supabase } from "@/lib/supabase";

export function LoginForm() {
  const router = useRouter();
  const {
    handleSubmit,
    register,
    formState: { errors, isSubmitting },
  } = useForm<LoginValues>({
    resolver: zodResolver(loginSchema),
    defaultValues: { email: "", password: "", remember: true },
  });

  async function onSubmit({ email, password, remember }: LoginValues) {
    const loadingId = notify.loading("Signing you in…");
    const { error } = await supabase(remember).auth.signInWithPassword({ email, password });
    notify.dismiss(loadingId);
    if (error) {
      notify.error(error.status === 400 ? "Wrong email or password." : "Can't sign in right now. Please try again.");
      return;
    }
    notify.success("Signed in successfully.");
    router.replace("/requests");
  }

  return (
    <form className="grid gap-5" onSubmit={handleSubmit(onSubmit)} noValidate>
      <div className="grid gap-4">
        <Field
          label="Work email"
          type="email"
          placeholder="you@company.com"
          autoComplete="username"
          {...register("email")}
          error={errors.email?.message}
        />
        <PasswordField
          label="Password"
          autoComplete="current-password"
          {...register("password")}
          error={errors.password?.message}
        />
      </div>
      <div className="flex items-center justify-between gap-3 text-xs">
        <label className="flex min-h-11 items-center gap-2 text-muted-foreground">
          <input type="checkbox" className="size-4 rounded border-input accent-primary" {...register("remember")} />
          Remember me
        </label>
        <Link href="/forgot-password" className="font-bold text-primary hover:underline">
          Forgot password?
        </Link>
      </div>
      <Button type="submit" disabled={isSubmitting} className="w-full">
        {isSubmitting ? "Signing in…" : "Sign in"}
      </Button>
      <p className="text-center text-xs text-muted-foreground">Staff access is invitation only.</p>
    </form>
  );
}
