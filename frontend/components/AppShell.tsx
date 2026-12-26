"use client";

import { List, Menu, MessageSquare, Settings, SlidersHorizontal, Wallet } from "lucide-react";
import Image from "next/image";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { useEffect, useState } from "react";
import { ThemeSwitch } from "@/components/ThemeSwitch";
import { Button } from "@/components/ui/button";
import { Sheet, SheetContent, SheetDescription, SheetTitle, SheetTrigger } from "@/components/ui/sheet";
import { cn } from "@/lib/utils";
import { loadStaff } from "@/lib/staff";

const PAGES = [
  ["/requests", "Requests", List],
  ["/chat", "Chat", MessageSquare],
  ["/budget", "Budget", Wallet],
  ["/scoring", "Scoring", SlidersHorizontal],
  ["/admin", "Admin area", Settings], // TODO FS2: show only when GET /me says role is admin
] as const;

function Brand() {
  return (
    <div className="flex items-center gap-2.5 text-base font-bold">
      <Image src="/logo.svg" alt="" width={30} height={30} unoptimized />
      Event Partner
    </div>
  );
}

function Links({ waiting, isAdmin, onGo }: { waiting: number; isAdmin: boolean; onGo?: () => void }) {
  const path = usePathname();
  return (
    <nav aria-label="Portal" className="grid gap-1">
      {PAGES.filter(([href]) => href !== "/admin" || isAdmin).map(([href, label, Icon]) => {
        const here = path.startsWith(href);
        return (
          <Link key={href} href={href} onClick={onGo} aria-current={here ? "page" : undefined}
            className={cn("flex min-h-11 items-center gap-3 rounded-md px-4 font-semibold text-muted-foreground hover:bg-accent", here && "bg-selected text-selected-foreground hover:bg-selected")}>
            <Icon className="size-5" strokeWidth={1.8} />
            {label}
            {href === "/chat" && waiting > 0 && (
              <span className="ml-auto min-w-5 rounded-full bg-destructive px-1.5 text-center text-xs font-bold text-white">
                {waiting}<span className="sr-only"> waiting</span>
              </span>
            )}
          </Link>
        );
      })}
    </nav>
  );
}

/** Every signed-in page. Sidebar from 1024px, a top bar with a menu below that. */
export function AppShell({ name, waiting = 0, onSignOut, children }: { name?: string; waiting?: number; onSignOut: () => void; children: React.ReactNode }) {
  const [open, setOpen] = useState(false);
  const [isAdmin, setIsAdmin] = useState(false);
  useEffect(() => {
    let active = true;
    loadStaff().then((staff) => {
      if (active) setIsAdmin(staff.role === "admin");
    }).catch(() => {
      if (active) setIsAdmin(false);
    });
    return () => { active = false; };
  }, []);
  const me = (
    <div className="mt-auto grid gap-2 border-t pt-4">
      {name && <span className="px-1">{name}</span>}
      <Button variant="outline" onClick={onSignOut}>Sign out</Button>
    </div>
  );
  return (
    <div className="min-h-dvh lg:grid lg:grid-cols-[212px_minmax(0,1fr)]">
      <aside className="sticky top-0 hidden h-dvh flex-col gap-4 overflow-y-auto border-r bg-sidebar px-3 py-4 lg:flex">
        <div className="flex items-center justify-between pl-1"><Brand /></div>
        <Links waiting={waiting} isAdmin={isAdmin} />
        {me}
      </aside>
      <div className="min-w-0">
        <header className="sticky top-0 z-20 flex h-14 items-center justify-between border-b bg-sidebar px-4 lg:static lg:h-auto lg:justify-end lg:border-0 lg:bg-transparent lg:px-6 lg:pt-3">
          <div className="lg:hidden"><Brand /></div>
          <div className="flex items-center gap-1">
            <ThemeSwitch />
            <Sheet open={open} onOpenChange={setOpen}>
              <SheetTrigger asChild>
                <Button variant="ghost" size="icon" className="lg:hidden" aria-label="Open menu"><Menu className="size-5" /></Button>
              </SheetTrigger>
              <SheetContent className="w-72 max-w-[85vw] gap-4 p-4">
                <SheetTitle>Menu</SheetTitle>
                <SheetDescription className="sr-only">Pages of the staff portal</SheetDescription>
                <Links waiting={waiting} isAdmin={isAdmin} onGo={() => setOpen(false)} />
                {me}
              </SheetContent>
            </Sheet>
          </div>
        </header>
        <main className="mx-auto max-w-7xl px-4 py-5 sm:px-6 lg:pt-1">{children}</main>
      </div>
    </div>
  );
}
