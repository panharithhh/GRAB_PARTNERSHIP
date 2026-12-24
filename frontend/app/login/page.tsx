"use client";

import Image from "next/image";
import { useRouter } from "next/navigation";
import { useState } from "react";
import { Field } from "@/components/Field";
import { ThemeSwitch } from "@/components/ThemeSwitch";
import { Button } from "@/components/ui/button";
import { supabase } from "@/lib/supabase";

export default function LoginPage() {
  const router = useRouter();
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  async function signIn(form: FormData) {
    setBusy(true);
    setError("");
    const { error } = await supabase().auth.signInWithPassword({
      email: String(form.get("email")),
      password: String(form.get("password")),
    });
    setBusy(false);
    if (error) return setError(error.status === 400 ? "Wrong email or password." : "Can’t sign in right now. Please try again.");
    router.replace("/requests");
  }

  return (
    <main className="grid min-h-dvh place-items-center bg-sidebar p-4">
      <div className="fixed top-3 right-3"><ThemeSwitch /></div>
      <form className="grid w-full max-w-sm gap-4 rounded-lg border bg-card p-5 sm:p-7" onSubmit={(e) => { e.preventDefault(); void signIn(new FormData(e.currentTarget)); }}>
        <Image src="/logo.svg" alt="" width={44} height={44} unoptimized />
        <h1 className="text-title font-bold">Event Partner staff portal</h1>
        <Field label="Email" name="email" type="email" autoComplete="username" required />
        <Field label="Password" name="password" type="password" autoComplete="current-password" required error={error} />
        <Button disabled={busy}>Sign in</Button>
      </form>
    </main>
  );
}
