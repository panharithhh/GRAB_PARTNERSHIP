"use client";

import { useRouter } from "next/navigation";
import { useEffect, useState } from "react";
import { AppShell } from "@/components/AppShell";
import { notify } from "@/lib/notifications";
import { supabase } from "@/lib/supabase";

/** Sends people without a sign-in to /login. The real protection is in the backend. */
export default function StaffLayout({ children }: { children: React.ReactNode }) {
  const router = useRouter();
  const [ready, setReady] = useState(false);

  useEffect(() => {
    const { data } = supabase().auth.onAuthStateChange((_event, session) => {
      setReady(!!session);
      if (!session) router.replace("/login");
    });
    return () => data.subscription.unsubscribe();
  }, [router]);

  async function signOut() {
    const loadingId = notify.loading("Signing out…");
    const { error } = await supabase().auth.signOut();
    notify.dismiss(loadingId);
    if (error) {
      notify.error("We couldn't sign you out. Please try again.");
      return;
    }
    notify.success("Signed out successfully.");
    router.replace("/login");
  }

  if (!ready) return null;
  return <AppShell onSignOut={() => void signOut()}>{children}</AppShell>;
}
