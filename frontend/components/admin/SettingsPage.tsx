"use client";

import { useState } from "react";
import { AdminOnly } from "@/components/AdminOnly";
import { Field } from "@/components/Field";
import { PageTitle } from "@/components/PageTitle";
import { Button } from "@/components/ui/button";
import { ApiError, api } from "@/lib/api";
import { notify } from "@/lib/notifications";

type Settings = {
  monthly_budget: number;
  max_proposals_per_day: number;
  max_wrong_files_per_day: number;
  offer_days: number;
  quiet_hours: number;
  contact_days: number;
  group_alerts: boolean;
};

const SAMPLE_SETTINGS: Settings = {
  monthly_budget: 25000,
  max_proposals_per_day: 3,
  max_wrong_files_per_day: 3,
  offer_days: 7,
  quiet_hours: 24,
  contact_days: 3,
  group_alerts: true,
};

export function SettingsPage() {
  const [draft, setDraft] = useState<Settings>(SAMPLE_SETTINGS);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string>();

  async function save() {
    if (saving) return;
    setSaving(true);
    setError(undefined);
    const loadingId = notify.loading("Saving settings…");
    try {
      await api("/admin/settings", "PUT", draft);
      notify.dismiss(loadingId);
      notify.success("Settings saved.");
    } catch (reason) {
      notify.dismiss(loadingId);
      const message = reason instanceof ApiError && reason.code === "already_changed" ? "These settings changed elsewhere. Refresh and try again." : "We couldn’t save the settings. Please try again.";
      setError(message);
      notify.error(message);
    } finally {
      setSaving(false);
    }
  }

  return <AdminOnly>
    <section className="grid gap-6">
      <PageTitle>Settings</PageTitle>
      <section className="grid gap-4 rounded-lg border bg-card p-4">
        <div><h2 className="font-bold">Portal and bot settings</h2><p className="text-sm text-muted-foreground">These settings apply to new requests and reminders.</p></div>
        <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
          <Field label="Monthly budget, in USD" type="number" min="0" value={draft.monthly_budget} onChange={(event) => setDraft({ ...draft, monthly_budget: Number(event.target.value) })} />
          <Field label="Proposals per day" type="number" min="1" value={draft.max_proposals_per_day} onChange={(event) => setDraft({ ...draft, max_proposals_per_day: Number(event.target.value) })} />
          <Field label="Wrong files per day" type="number" min="1" value={draft.max_wrong_files_per_day} onChange={(event) => setDraft({ ...draft, max_wrong_files_per_day: Number(event.target.value) })} />
          <Field label="Offer days" type="number" min="1" value={draft.offer_days} onChange={(event) => setDraft({ ...draft, offer_days: Number(event.target.value) })} />
          <Field label="Quiet hours" type="number" min="0" value={draft.quiet_hours} onChange={(event) => setDraft({ ...draft, quiet_hours: Number(event.target.value) })} />
          <Field label="Contact days" type="number" min="1" value={draft.contact_days} onChange={(event) => setDraft({ ...draft, contact_days: Number(event.target.value) })} />
        </div>
        <label className="flex min-h-11 items-center gap-3 text-sm"><input type="checkbox" checked={draft.group_alerts} onChange={(event) => setDraft({ ...draft, group_alerts: event.target.checked })} /> Send staff group alerts</label>
        {error && <p role="alert" className="text-sm font-semibold text-danger">{error}</p>}
        <Button type="button" className="w-fit" disabled={saving} onClick={() => void save()}>{saving ? "Saving…" : "Save settings"}</Button>
      </section>
    </section>
  </AdminOnly>;
}
