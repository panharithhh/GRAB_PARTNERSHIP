"use client";

import Link from "next/link";
import { zodResolver } from "@hookform/resolvers/zod";
import { useRouter } from "next/navigation";
import { useEffect, useRef, useState } from "react";
import { Controller, useForm } from "react-hook-form";
import { Button } from "@/components/ui/button";
import { getOtpCooldownSeconds, isRateLimitError, startOtpCooldown } from "@/lib/auth-recovery";
import { otpSchema, type OtpValues } from "@/lib/schemas/auth";
import { notify } from "@/lib/notifications";
import { supabase } from "@/lib/supabase";

const EMAIL_KEY = "event-partner:recovery-email";
const VERIFIED_KEY = "event-partner:reset-verified";

function maskEmail(email: string) {
  const [name, domain] = email.split("@");
  if (!name || !domain) return email;
  return `${name.slice(0, 2)}•••@${domain}`;
}

export function OtpVerificationForm() {
  const router = useRouter();
  const inputRefs = useRef<Array<HTMLInputElement | null>>([]);
  const [email, setEmail] = useState("");
  const [cooldown, setCooldown] = useState(0);
  const {
    control,
    handleSubmit,
    formState: { errors, isSubmitting },
  } = useForm<OtpValues>({ resolver: zodResolver(otpSchema), defaultValues: { code: "" } });

  useEffect(() => {
    const storedEmail = window.sessionStorage.getItem(EMAIL_KEY);
    if (!storedEmail) {
      router.replace("/forgot-password");
      return;
    }
    const timer = window.setTimeout(() => {
      setEmail(storedEmail);
      setCooldown(getOtpCooldownSeconds());
      inputRefs.current[0]?.focus();
    });
    return () => window.clearTimeout(timer);
  }, [router]);

  useEffect(() => {
    if (!cooldown) return;
    const timer = window.setInterval(() => setCooldown((value) => Math.max(0, value - 1)), 1000);
    return () => window.clearInterval(timer);
  }, [cooldown]);

  async function verify({ code }: OtpValues) {
    const loadingId = notify.loading("Verifying code…");
    const { data, error } = await supabase().auth.verifyOtp({ email, token: code, type: "recovery" });
    notify.dismiss(loadingId);
    if (error || !data.session) {
      notify.error("That code is invalid or expired. Request a new code and try again.");
      return;
    }
    window.sessionStorage.setItem(VERIFIED_KEY, "1");
    notify.success("Email verified successfully.");
    router.replace("/reset-password");
  }

  async function resend() {
    if (cooldown || !email) return;
    const loadingId = notify.loading("Sending a new code…");
    const { error } = await supabase().auth.resetPasswordForEmail(email);
    notify.dismiss(loadingId);
    if (error) {
      if (isRateLimitError(error)) {
        startOtpCooldown();
        setCooldown(getOtpCooldownSeconds());
        notify.warning("Too many requests. Please wait before requesting another code.");
        return;
      }
      notify.error("We couldn't send a new code right now. Please try again.");
      return;
    }
    startOtpCooldown();
    setCooldown(getOtpCooldownSeconds());
    notify.info("A new verification code has been sent.");
  }

  return (
    <form className="grid gap-6" onSubmit={handleSubmit(verify)} noValidate>
      <div className="rounded-lg bg-selected p-3 text-xs leading-5 text-selected-foreground">
        Code sent to <strong>{maskEmail(email)}</strong>
      </div>
      <Controller
        name="code"
        control={control}
        render={({ field }) => (
          <div className="grid gap-2">
            <div className="flex justify-between text-xs text-muted-foreground">
              <span>6-digit verification code</span>
              <span>Expires according to your Auth settings</span>
            </div>
            <div className="grid grid-cols-6 gap-2" onPaste={(event) => {
              event.preventDefault();
              const pasted = event.clipboardData.getData("text").replace(/\D/g, "").slice(0, 6);
              field.onChange(pasted);
              inputRefs.current[Math.min(pasted.length, 5)]?.focus();
            }}>
              {Array.from({ length: 6 }, (_, index) => (
                <input
                  key={index}
                  ref={(element) => { inputRefs.current[index] = element; }}
                  value={field.value[index] ?? ""}
                  onChange={(event) => {
                    const digit = event.target.value.replace(/\D/g, "").slice(-1);
                    const next = field.value.split("");
                    next[index] = digit;
                    const code = next.join("").slice(0, 6);
                    field.onChange(code);
                    if (digit && index < 5) inputRefs.current[index + 1]?.focus();
                  }}
                  onKeyDown={(event) => {
                    if (event.key === "Backspace" && !field.value[index] && index > 0) inputRefs.current[index - 1]?.focus();
                  }}
                  inputMode="numeric"
                  autoComplete={index === 0 ? "one-time-code" : "off"}
                  maxLength={1}
                  aria-label={`Digit ${index + 1}`}
                  aria-invalid={!!errors.code}
                  className="h-12 min-w-0 rounded-md border border-input bg-background text-center text-lg font-bold outline-none transition focus-visible:border-ring focus-visible:ring-[3px] focus-visible:ring-ring/50 aria-invalid:border-destructive"
                />
              ))}
            </div>
            {errors.code?.message && <p role="alert" className="font-semibold text-danger">{errors.code.message}</p>}
          </div>
        )}
      />
      <Button type="submit" disabled={isSubmitting || !email} className="w-full">{isSubmitting ? "Verifying…" : "Verify code"}</Button>
      <div className="flex items-center justify-between text-xs">
        <button type="button" onClick={() => void resend()} disabled={cooldown > 0 || !email} className="font-bold text-primary disabled:cursor-not-allowed disabled:text-muted-foreground">
          {cooldown ? `Resend in ${cooldown}s` : "Resend code"}
        </button>
        <Link href="/forgot-password" className="font-bold text-primary hover:underline">Use another email</Link>
      </div>
    </form>
  );
}
