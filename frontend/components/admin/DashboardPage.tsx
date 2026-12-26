"use client";

import { useEffect, useState } from "react";
import { AdminOnly } from "@/components/AdminOnly";
import { Empty, Failed, Loading } from "@/components/PageState";
import { PageTitle } from "@/components/PageTitle";
import { api } from "@/lib/api";
import { money } from "@/lib/format";

const USE_SAMPLE_DATA = true;
type Dashboard = { waiting_review: number; waiting_info: number; open_offers: number; low_scores: number; budget_left: number };
const SAMPLE_DASHBOARD: Dashboard = { waiting_review: 2, waiting_info: 1, open_offers: 3, low_scores: 1, budget_left: 17400 };

async function loadDashboard() {
  if (USE_SAMPLE_DATA) return SAMPLE_DASHBOARD;
  return api<Dashboard>("/admin/dashboard");
}

function Summary({ label, value, help }: { label: string; value: string; help: string }) {
  return <div className="grid gap-1 rounded-lg border bg-card p-4"><span className="text-xs text-muted-foreground">{label}</span><strong className="text-title">{value}</strong><span className="text-xs text-muted-foreground">{help}</span></div>;
}

export function DashboardPage() {
  const [dashboard, setDashboard] = useState<Dashboard>();
  const [loading, setLoading] = useState(true);
  const [failed, setFailed] = useState(false);
  const [retryKey, setRetryKey] = useState(0);

  useEffect(() => {
    let active = true;
    loadDashboard().then((next) => {
      if (!active) return;
      setDashboard(next);
      setFailed(false);
      setLoading(false);
    }).catch(() => {
      if (!active) return;
      setFailed(true);
      setLoading(false);
    });
    return () => { active = false; };
  }, [retryKey]);

  if (loading) return <AdminOnly><Loading /></AdminOnly>;
  if (failed) return <AdminOnly><Failed onRetry={() => { setLoading(true); setRetryKey((key) => key + 1); }}>We can’t load the dashboard. Please check your connection and try again.</Failed></AdminOnly>;
  if (!dashboard) return <AdminOnly><Empty>No dashboard data is available yet.</Empty></AdminOnly>;

  return <AdminOnly>
    <section className="grid gap-6">
      <PageTitle>Dashboard</PageTitle>
      <section className="grid gap-3"><div><h2 className="font-bold">What is waiting</h2><p className="text-sm text-muted-foreground">The next items for staff to review.</p></div><div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4"><Summary label="To review" value={String(dashboard.waiting_review)} help="New requests" /><Summary label="Waiting for info" value={String(dashboard.waiting_info)} help="Organizer replies" /><Summary label="Open offers" value={String(dashboard.open_offers)} help="Waiting for an answer" /><Summary label="Low scores" value={String(dashboard.low_scores)} help="Still need a decision" /></div></section>
      <section className="grid gap-2 rounded-lg border bg-good-soft p-4 text-good"><span className="text-xs">Budget left</span><strong className="text-title">{money(dashboard.budget_left)}</strong><span className="text-sm">Available to approve or offer this month.</span></section>
    </section>
  </AdminOnly>;
}
