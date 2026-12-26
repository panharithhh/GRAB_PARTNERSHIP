"use client";

import { useEffect, useState } from "react";
import { Empty, Failed, Loading } from "@/components/PageState";
import { PageTitle } from "@/components/PageTitle";
import { Field } from "@/components/Field";
import { Button } from "@/components/ui/button";
import { ApiError, api } from "@/lib/api";
import { notify } from "@/lib/notifications";

// Change this to false when GET /scoring and /me are ready.
const USE_SAMPLE_DATA = true;

type Scoring = {
  audience_fit: number;
  mobility_demand: number;
  measurable_value: number;
  brand_visibility: number;
  min_weeks: number;
  min_people: number;
  reach_percent: number;
  cities: string[];
  event_types: string[];
};
type Staff = { role: "admin" | "reviewer" };

const SAMPLE_SCORING: Scoring = {
  audience_fit: 30,
  mobility_demand: 25,
  measurable_value: 20,
  brand_visibility: 25,
  min_weeks: 4,
  min_people: 500,
  reach_percent: 50,
  cities: ["Phnom Penh", "Siem Reap", "Battambang", "Sihanoukville"],
  event_types: ["Festival", "Concert", "Sports", "University", "Conference", "Exhibition", "Market", "Community"],
};

async function loadScoring() {
  if (USE_SAMPLE_DATA) return { scoring: SAMPLE_SCORING, staff: { role: "admin" as const } };
  const [scoring, staff] = await Promise.all([api<Scoring>("/scoring"), api<Staff>("/me")]);
  return { scoring, staff };
}

const WEIGHT_LABELS: [keyof Pick<Scoring, "audience_fit" | "mobility_demand" | "measurable_value" | "brand_visibility">, string][] = [
  ["audience_fit", "Audience fit"],
  ["mobility_demand", "Mobility demand"],
  ["measurable_value", "Measurable value"],
  ["brand_visibility", "Brand visibility"],
];

function listValue(value: string[]) { return value.join(", "); }
function parseList(value: string) { return value.split(",").map((item) => item.trim()).filter(Boolean); }

export function ScoringPage() {
  const [scoring, setScoring] = useState<Scoring>();
  const [isAdmin, setIsAdmin] = useState(false);
  const [loading, setLoading] = useState(true);
  const [failed, setFailed] = useState(false);
  const [retryKey, setRetryKey] = useState(0);
  const [draft, setDraft] = useState<Scoring>(SAMPLE_SCORING);
  const [saving, setSaving] = useState(false);
  const [saveError, setSaveError] = useState<string>();
  function retry() {
    setLoading(true);
    setFailed(false);
    setRetryKey((key) => key + 1);
  }

  useEffect(() => {
    let active = true;
    loadScoring()
      .then((next) => {
        if (!active) return;
        setScoring(next.scoring);
        setDraft(next.scoring);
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

  const total = WEIGHT_LABELS.reduce((sum, [key]) => sum + draft[key], 0);
  const weightsValid = total === 100;

  async function saveScoring() {
    if (!isAdmin || saving || !weightsValid || draft.cities.length === 0 || draft.event_types.length === 0) return;
    setSaving(true);
    setSaveError(undefined);
    const loadingId = notify.loading("Saving scoring rules…");
    try {
      await api("/admin/scoring", "PUT", draft);
      notify.dismiss(loadingId);
      notify.success("Scoring rules saved.");
      setScoring(draft);
    } catch (error) {
      notify.dismiss(loadingId);
      const message = error instanceof ApiError && error.code === "already_changed" ? "These rules changed elsewhere. Refresh and try again." : "We couldn’t save the scoring rules. Please try again.";
      setSaveError(message);
      notify.error(message);
    } finally {
      setSaving(false);
    }
  }

  if (loading) return <Loading />;
  if (failed) return <Failed onRetry={retry}>We can’t load the scoring rules. Please check your connection and try again.</Failed>;
  if (!scoring) return <Empty>No scoring rules are available yet.</Empty>;

  return (
    <section className="grid gap-6">
      <PageTitle>Scoring</PageTitle>
      <section className="grid gap-3">
        <div><h2 className="font-bold">Score weights</h2><p className="text-sm text-muted-foreground">Code gives each request a score out of 100. These weights apply to new requests.</p></div>
        <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
          {WEIGHT_LABELS.map(([key, label]) => <div key={key} className="grid gap-1 rounded-lg border bg-card p-4"><span className="text-xs text-muted-foreground">{label}</span><strong className="text-title">{scoring[key]}</strong><span className="text-xs text-muted-foreground">points out of 100</span></div>)}
        </div>
      </section>
      <section className="grid gap-3 rounded-lg border bg-card p-4">
        <div><h2 className="font-bold">Four rules</h2><p className="text-sm text-muted-foreground">Rules are warnings for staff. They never decline a request automatically.</p></div>
        <ul className="grid gap-2 text-sm">
          <li>At least {scoring.min_weeks} weeks before the event</li>
          <li>At least {scoring.min_people.toLocaleString("en-US")} people reachable by Grab</li>
          <li>One of the allowed cities</li>
          <li>One of the allowed event types</li>
        </ul>
      </section>
      {isAdmin && (
        <section className="grid gap-4 rounded-lg border bg-card p-4">
          <div><h2 className="font-bold">Admin controls</h2><p className="text-sm text-muted-foreground">Changes create a new rules version. Existing requests keep their original score.</p></div>
          <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
            {WEIGHT_LABELS.map(([key, label]) => <Field key={key} label={`${label} weight`} type="number" min="0" max="100" value={draft[key]} onChange={(event) => setDraft({ ...draft, [key]: Number(event.target.value) })} />)}
            <Field label="Minimum weeks" type="number" min="0" max="52" value={draft.min_weeks} onChange={(event) => setDraft({ ...draft, min_weeks: Number(event.target.value) })} />
            <Field label="Minimum people for Grab" type="number" min="0" value={draft.min_people} onChange={(event) => setDraft({ ...draft, min_people: Number(event.target.value) })} />
            <Field label="Reach percent" type="number" min="1" max="100" value={draft.reach_percent} onChange={(event) => setDraft({ ...draft, reach_percent: Number(event.target.value) })} />
          </div>
          <Field label="Allowed cities, separated by commas" value={listValue(draft.cities)} onChange={(event) => setDraft({ ...draft, cities: parseList(event.target.value) })} />
          <Field label="Allowed event types, separated by commas" value={listValue(draft.event_types)} onChange={(event) => setDraft({ ...draft, event_types: parseList(event.target.value) })} />
          {!weightsValid && <p role="alert" className="text-sm font-semibold text-danger">The four weights must add up to 100. They currently add up to {total}.</p>}
          {(draft.cities.length === 0 || draft.event_types.length === 0) && <p role="alert" className="text-sm font-semibold text-danger">Keep at least one city and one event type.</p>}
          {saveError && <p role="alert" className="text-sm font-semibold text-danger">{saveError}</p>}
          <Button type="button" className="w-fit" disabled={saving || !weightsValid || draft.cities.length === 0 || draft.event_types.length === 0} onClick={() => void saveScoring()}>{saving ? "Saving…" : "Save scoring rules"}</Button>
        </section>
      )}
    </section>
  );
}
