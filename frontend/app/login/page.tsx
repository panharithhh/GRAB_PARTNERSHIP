"use client";

import Image from "next/image";
import { useRouter } from "next/navigation";
import { useForm } from "react-hook-form";
import { Field } from "@/components/Field";
import { ThemeSwitch } from "@/components/ThemeSwitch";
import { Button } from "@/components/ui/button";
import { supabase } from "@/lib/supabase";

type LoginFields = {
  email: string;
  password: string;
};

export default function LoginPage() {
  const router = useRouter();
  const {
    clearErrors,
    handleSubmit,
    register,
    setError,
    formState: { errors, isSubmitting },
  } = useForm<LoginFields>();

  async function signIn({ email, password }: LoginFields) {
    clearErrors("root.server");
    const { error } = await supabase().auth.signInWithPassword({
      email,
      password,
    });
    if (error)
      return setError("root.server", {
        message:
          error.status === 400
            ? "Wrong email or password."
            : "Can't sign in right now. Please try again.",
      });
    router.replace("/requests");
  }

  return (
    <main className="grid min-h-dvh place-items-center bg-sidebar p-4">
      <div className="fixed top-3 right-3">
        <ThemeSwitch />
      </div>
      <form
        className="grid w-full max-w-sm gap-4 rounded-lg border bg-card p-5 sm:p-7"
        onSubmit={handleSubmit(signIn)}
        noValidate
      >
        <Image src="/logo.svg" alt="" width={44} height={44} unoptimized />
        <h1 className="text-title font-bold">Event Partner staff portal</h1>
        <Field
          label="Email"
          type="email"
          autoComplete="username"
          {...register("email", {
            required: "Enter your email.",
            pattern: {
              value: /^[^\s@]+@[^\s@]+\.[^\s@]+$/,
              message: "Enter a valid email.",
            },
          })}
          error={errors.email?.message}
        />
        <Field
          label="Password"
          type="password"
          autoComplete="current-password"
          {...register("password", { required: "Enter your password." })}
          error={errors.password?.message}
        />
        {errors.root?.server?.message && (
          <p role="alert" className="font-semibold text-danger">
            {errors.root.server.message}
          </p>
        )}
        <Button type="submit" disabled={isSubmitting}>
          {isSubmitting ? "Signing in…" : "Sign in"}
        </Button>
      </form>
    </main>
  );
}
