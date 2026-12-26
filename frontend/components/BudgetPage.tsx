"use client";

import { useEffect, useState } from "react";
import { Empty, Failed, Loading } from "@/components/PageState";
import { PageTitle } from "@/components/PageTitle";
import { Field } from "@/components/Field";
import { Button } from "@/components/ui/button";
import { api, ApiError } from "@/lib/api";
import { money } from "@/lib/format";
import { notify } from "@/lib/notifications";

// Change this to false when the budget and staff endpoints are ready.
const USE_SAMPLE_DATA = true;

type Budget = { month: string; total: number; agreed: number; held: number; left: number };
type Settings = {
  monthly_budget: number;
  max_proposals_per_day: number;
  max_wrong_files_per_day: number;
  offer_days: number;
  quiet_hours: number;
  contact_days: number;
  group_alerts: boolean;
};
type Staff = { role: "admin" | "reviewer" };

const SAMPLE_BUDGET: Budget = { month: "February 2027", total: 25000, agreed: 4600, held: 3000, left: 17400 };
const SAMPLE_SETTINGS: Settings = {
  monthly_budget: 25000,
  max_proposals_per_day: 3,
  max_wrong_files_per_day: 3,
  offer_days: 7,
  quiet_hours: 24,
  contact_days: 3,
  group_alerts: true,
};

async function loadBudget() {
  if (USE_SAMPLE_DATA) return { budget: SAMPLE_BUDGET, settings: SAMPLE_SETTINGS, staff: { role: "admin" as const } };
  const [budget, staff] = await Promise.all([api<Budget>("/budget"), api<Staff>("/me")]);
  return { budget, staff, settings: undefined };
}

function Stat({ label, value, help, tone }: { label: string; value: string; help: string; tone?: string }) {
  return (
    <div className="grid gap-1 rounded-lg border bg-card p-4">
      <span className="text-xs text-muted-foreground">{label}</span>
      <strong className={tone ?? "text-title"}>{value}</strong>
      <span className="text-xs text-muted-foreground">{help}</span>
    </div>
  );
}

export function BudgetPage() {
  const [budget, setBudget] = useState<Budget>();
  const [settings, setSettings] = useState<Settings>();
  const [isAdmin, setIsAdmin] = useState(false);
  const [loading, setLoading] = useState(true);
  const [failed, setFailed] = useState(false);
  const [retryKey, setRetryKey] = useState(0);
  const [draft, setDraft] = useState<Settings>(SAMPLE_SETTINGS);
  const [saving, setSaving] = useState(false);
  const [saveError, setSaveError] = useState<string>();
  function retry() {
    setLoading(true);
    setFailed(false);
    setRetryKey((key) => key + 1);
  }

  useEffect(() => {
    let active = true;
    loadBudget()
      .then((next) => {
        if (!active) return;
        setBudget(next.budget);
        setSettings(next.settings);
        setDraft(next.settings ?? SAMPLE_SETTINGS);
        setIsAdmin(next.staff.role === "admin");
        setFailed(false);
        setLoading(false);
      })
      .catch(() => {
        if (!active) return;
        setFailed(true);
        setLoading(false);
      });
    return () => { active = false; };
  }, [retryKey]);

  async function saveSettings() {
    if (!isAdmin || saving) return;
    setSaving(true);
    setSaveError(undefined);
    const loadingId = notify.loading("Saving budget settings…");
    try {
      await api("/admin/settings", "PUT", draft);
      notify.dismiss(loadingId);
      notify.success("Budget settings saved.");
      setSettings(draft);
      setBudget((current) => current ? { ...current, total: draft.monthly_budget, left: draft.monthly_budget - current.agreed - current.held } : current);
    } catch (error) {
      notify.dismiss(loadingId);
      const message = error instanceof ApiError && error.code === "already_changed" ? "These settings changed elsewhere. Refresh and try again." : "We couldn’t save the budget settings. Please try again.";
      setSaveError(message);
      notify.error(message);
    } finally {
      setSaving(false);
    }
  }

  if (loading) return <Loading />;
  if (failed) return <Failed onRetry={retry}>We can’t load the budget. Please check your connection and try again.</Failed>;
  if (!budget) return <Empty>No budget data is available yet.</Empty>;

  return (
    <section className="grid gap-6">
      <PageTitle>Budget</PageTitle>
      <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
        <Stat label="Monthly budget" value={money(budget.total)} help={budget.month} />
        <Stat label="Approved" value={money(budget.agreed)} help="Counts in this month" />
        <Stat label="Held" value={money(budget.held)} help="Open offers" tone="text-wait" />
        <Stat label="Budget left" value={money(budget.left)} help="Available to approve or offer" tone="text-good" />
      </div>
      <section className="grid gap-2 rounded-lg border bg-info-soft p-4 text-info">
        <h2 className="font-bold">How the budget works</h2>
        <p>Approvals count in the month they are made. Open counter offers hold their amount until the organizer answers or the offer ends.</p>
      </section>
      {isAdmin && settings && (
        <section className="grid gap-4 rounded-lg border bg-card p-4">
          <div><h2 className="font-bold">Admin controls</h2><p className="text-sm text-muted-foreground">Change the monthly budget and limits used by the portal.</p></div>
          <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
            <Field label="Monthly budget, in USD" type="number" min="0" value={draft.monthly_budget} onChange={(event) => setDraft({ ...draft, monthly_budget: Number(event.target.value) })} />
            <Field label="Proposals per day" type="number" min="1" value={draft.max_proposals_per_day} onChange={(event) => setDraft({ ...draft, max_proposals_per_day: Number(event.target.value) })} />
            <Field label="Wrong files per day" type="number" min="1" value={draft.max_wrong_files_per_day} onChange={(event) => setDraft({ ...draft, max_wrong_files_per_day: Number(event.target.value) })} />
            <Field label="Offer days" type="number" min="1" value={draft.offer_days} onChange={(event) => setDraft({ ...draft, offer_days: Number(event.target.value) })} />
            <Field label="Quiet hours" type="number" min="0" value={draft.quiet_hours} onChange={(event) => setDraft({ ...draft, quiet_hours: Number(event.target.value) })} />
            <Field label="Contact days" type="number" min="1" value={draft.contact_days} onChange={(event) => setDraft({ ...draft, contact_days: Number(event.target.value) })} />
          </div>
          <label className="flex min-h-11 items-center gap-3 text-sm"><input type="checkbox" checked={draft.group_alerts} onChange={(event) => setDraft({ ...draft, group_alerts: event.target.checked })} /> Send staff group alerts</label>
          {saveError && <p role="alert" className="text-sm font-semibold text-danger">{saveError}</p>}
          <Button type="button" className="w-fit" disabled={saving} onClick={() => void saveSettings()}>{saving ? "Saving…" : "Save budget settings"}</Button>
        </section>
      )}
    </section>
  );
}
