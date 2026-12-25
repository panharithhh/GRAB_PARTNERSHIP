"use client";

import Image from "next/image";
import Link from "next/link";
import { ArrowUpRight, ShieldCheck } from "lucide-react";
import { ThemeSwitch } from "@/components/ThemeSwitch";

export function AuthLayout({
  children,
  title,
  description,
  backHref,
  backLabel,
}: {
  children: React.ReactNode;
  title: string;
  description: string;
  backHref?: string;
  backLabel?: string;
}) {
  return (
    <main className="min-h-dvh bg-sidebar lg:grid lg:grid-cols-2">
      <section className="relative hidden min-h-dvh overflow-hidden bg-primary p-10 text-primary-foreground lg:flex lg:flex-col lg:justify-between xl:p-14">
        <div className="absolute -right-24 -top-24 size-80 rounded-full border border-primary-foreground/20" />
        <div className="absolute -bottom-32 -left-24 size-96 rounded-full border border-primary-foreground/20" />
        <div className="absolute right-24 top-1/3 size-28 rotate-12 rounded-3xl border border-primary-foreground/20" />
        <div className="relative flex items-center gap-3">
          <Image src="/logo.svg" alt="" width={40} height={40} unoptimized />
          <span className="text-base font-bold">Event Partner</span>
        </div>
        <div className="relative max-w-lg">
          <p className="mb-4 text-xs font-bold uppercase tracking-[0.2em] text-primary-foreground/70">
            Staff workspace
          </p>
          <h2 className="text-4xl font-bold leading-tight xl:text-5xl">
            Make every partnership decision count.
          </h2>
          <p className="mt-5 max-w-md text-base leading-7 text-primary-foreground/80">
            Review event proposals, keep decisions clear, and move the right opportunities forward.
          </p>
        </div>
        <div className="relative flex items-center gap-2 text-xs text-primary-foreground/70">
          <ShieldCheck className="size-4" aria-hidden="true" />
          Secure staff access
        </div>
      </section>

      <section className="relative grid min-h-dvh place-items-center px-4 py-16 sm:px-6">
        <div className="fixed right-3 top-3 z-10 sm:right-5 sm:top-5">
          <ThemeSwitch />
        </div>
        <div className="w-full max-w-md">
          <div className="mb-8 lg:hidden">
            <div className="mb-6 flex items-center gap-3">
              <Image src="/logo.svg" alt="" width={36} height={36} unoptimized />
              <span className="font-bold">Event Partner</span>
            </div>
          </div>
          <div className="rounded-xl border bg-card p-6 shadow-decision sm:p-8">
            {backHref && backLabel && (
              <Link
                href={backHref}
                className="mb-6 inline-flex items-center gap-1 text-xs font-semibold text-muted-foreground transition-colors hover:text-foreground"
              >
                {backLabel}
                <ArrowUpRight className="size-3" aria-hidden="true" />
              </Link>
            )}
            <div className="mb-7">
              <h1 className="text-title font-bold">{title}</h1>
              <p className="mt-2 leading-6 text-muted-foreground">{description}</p>
            </div>
            {children}
          </div>
          <p className="mt-5 text-center text-xs text-muted-foreground">
            Event Partner staff portal
          </p>
        </div>
      </section>
    </main>
  );
}
