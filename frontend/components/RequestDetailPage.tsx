"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import { Advice, type AdviceData } from "@/components/Advice";
import { DecisionCard, OrganizerSaid } from "@/components/DecisionCard";
import { Field } from "@/components/Field";
import { Facts } from "@/components/Facts";
import { NextStep } from "@/components/NextStep";
import { Empty, Failed, Loading } from "@/components/PageState";
import { PackageChoice } from "@/components/PackageChoice";
import { RequestColumns, RequestTicket } from "@/components/RequestTicket";
import { StatusBadge } from "@/components/StatusBadge";
import { Button } from "@/components/ui/button";
import { ApiError, api, approve, approveCounter, askInfo, counterOffer, decline, keepOffer } from "@/lib/api";
import { day, money } from "@/lib/format";
import { notify } from "@/lib/notifications";
import type { Status } from "@/lib/status";

// Change this to false when GET /requests/{id} is ready.
const USE_SAMPLE_REQUEST = true;

type ScorePart = "audience_fit" | "mobility_demand" | "measurable_value" | "brand_visibility";

type RequestDetail = {
  id: string;
  code: string;
  status: Status;
  name: string;
  type: string;
  city: string;
  venue: string;
  date: string;
  people: number;
  asked: number;
  note: string;
  packages: { id: number; name: string; amount: number; includes: string }[];
  rival_app: string | null;
  score: number;
  score_parts: Record<ScorePart, number>;
  score_notes: Record<ScorePart, string>;
  weights: Record<ScorePart, number>;
  rule_checks: { rule: string; ok: boolean; text: string }[];
  advice: AdviceData | null;
  offer: { id: string; amount: number; includes: string; status: string; ends_at: string } | null;
  organizer_said: { kind: string; text: string } | null;
  organizer: { id: string; name: string; org: string };
  agreed: { amount: number; includes: string; by: string; at: string } | null;
  budget_left: number;
  history: { at: string; text: string; by: string | null }[];
};

const SAMPLE_REQUEST: RequestDetail = {
  id: "7c1e0000-0000-0000-0000-000000000001",
  code: "R1001",
  status: "submitted",
  name: "Coast Music Festival",
  type: "Festival",
  city: "Sihanoukville",
  venue: "Independence Beach",
  date: "2027-04-10",
  people: 5000,
  asked: 5000,
  note: "Stage logo and promo codes",
  packages: [
    { id: 11, name: "Gold", amount: 10000, includes: "Main stage logo and booth" },
    { id: 12, name: "Silver", amount: 5000, includes: "Banner logo" },
  ],
  rival_app: null,
  score: 82,
  score_parts: { audience_fit: 27, mobility_demand: 15, measurable_value: 20, brand_visibility: 20 },
  score_notes: {
    audience_fit: "Main audience: university students. Ages: 15 to 24, 25 to 44",
    mobility_demand: "Parking: limited",
    measurable_value: "Reach: 20,000. Rides: 1,800",
    brand_visibility: "Grab gets: booth, stage, logo",
  },
  weights: { audience_fit: 30, mobility_demand: 25, measurable_value: 20, brand_visibility: 25 },
  rule_checks: [
    { rule: "notice", ok: true, text: "Notice: 56 days (needs 28)" },
    { rule: "people", ok: true, text: "People: 5,000 expected, 2,500 for Grab (needs 500)" },
    { rule: "city", ok: true, text: "City: Sihanoukville" },
    { rule: "event_type", ok: true, text: "Event type: Festival" },
  ],
  advice: { suggestion: "approve", sure: true, reasons: ["The audience is a good fit", "It gives reach and ride estimates", "Grab is easy to see at the event"] },
  offer: null,
  organizer_said: null,
  organizer: { id: "2a000000-0000-0000-0000-000000000001", name: "Nary Sim", org: "Coast Live Events" },
  agreed: null,
  budget_left: 17400,
  history: [{ at: "2027-02-13T09:00:00+07:00", text: "Request submitted", by: null }],
};

const PART_LABEL: Record<ScorePart, string> = {
  audience_fit: "Audience fit",
  mobility_demand: "Mobility demand",
  measurable_value: "Measurable value",
  brand_visibility: "Brand visibility",
};

const ACTIONS: Record<Status, string[]> = {
  submitted: ["approve", "counter", "info", "decline"],
  info: ["counter", "decline"],
  offered: ["approve", "keep", "info", "decline"],
  in_discussion: ["approve", "counter", "info", "decline"],
  expired: ["counter", "decline"],
  approved: [],
  declined: [],
  closed: [],
};

function nextStep(status: Status) {
  if (status === "submitted") return { who: "staff" as const, text: "Your team reviews this next" };
  if (status === "info") return { who: "organizer" as const, text: "Waiting for the organizer to send the missing info" };
  if (status === "offered") return { who: "organizer" as const, text: "Waiting for the organizer to answer the offer" };
  if (status === "in_discussion") return { who: "staff" as const, text: "Your team answers the discussion next" };
  if (status === "expired") return { who: "staff" as const, text: "Your team needs to decide how to close this offer" };
  return { who: "staff" as const, text: "This request is finished. No action is needed." };
}

function actionLabel(action: string, request: RequestDetail) {
  if (action === "approve") return `Approve ${money(request.asked)}`;
  if (action === "counter") return "Counter offer";
  if (action === "info") return "Ask for info";
  if (action === "keep") return "Keep our offer";
  return "Decline";
}

type ActionName = "counter" | "info" | "decline" | "keep";
const DECLINE_REASONS = [
  "Too late for this event",
  "Does not fit Grab’s focus",
  "Brand safety concern",
  "Important details are missing",
];

function actionError(error: unknown, fallback: string) {
  if (!(error instanceof ApiError)) return fallback;
  if (error.code === "over_budget") return "Not enough budget. Send a counter offer.";
  if (error.code === "already_changed") return "This request has already changed. Refresh the page before deciding again.";
  if (error.code === "use_approve") return "This matches the request or an existing package. Use Approve instead.";
  if (error.code === "offer_closed") return "This offer has ended. Review the request before sending another decision.";
  if (error.code === "no_counter") return "There is no counter offer to approve.";
  if (error.code === "reason_missing") return "Choose a reason before declining.";
  return fallback;
}

function DecisionActions({
  request,
  selectedPackage,
  approving,
  approvalError,
  onPackageChange,
  onApprove,
  onAction,
}: {
  request: RequestDetail;
  selectedPackage?: number;
  approving: boolean;
  approvalError?: string;
  onPackageChange: (id: number) => void;
  onApprove: () => void;
  onAction: (action: ActionName) => void;
}) {
  const actions = ACTIONS[request.status];
  if (actions.length === 0) return <p className="text-muted-foreground">No decision is needed.</p>;
  const canApprove = actions.includes("approve");
  const needsPackage = canApprove && !request.offer && request.packages.length > 0;
  const selectedPackageName = request.packages.find((item) => item.id === selectedPackage)?.name;

  return (
    <>
      {approvalError && <p role="alert" className="rounded-md bg-danger-soft px-3 py-2 text-danger">{approvalError}</p>}
      {needsPackage && <PackageChoice packages={request.packages} budgetLeft={request.budget_left} value={selectedPackage} onChange={onPackageChange} />}
      {canApprove && (
        <Button
          type="button"
          size="lg"
          disabled={approving || (needsPackage && selectedPackage === undefined)}
          onClick={onApprove}
        >
          {approving ? "Approving…" : request.offer && request.organizer_said?.kind === "counter_offer" ? "Approve their counter" : request.offer ? "Approve this offer" : selectedPackageName ? `Approve ${selectedPackageName} package` : needsPackage ? "Choose a package to approve" : "Approve request"}
        </Button>
      )}
      {actions.filter((action) => action !== "approve").map((action) => (
        <Button
          key={action}
          type="button"
          size="lg"
          variant={action === "approve" ? "default" : action === "decline" ? "destructive" : "outline"}
          onClick={() => onAction(action as ActionName)}
        >
          {action === "approve" && request.organizer_said?.kind === "counter_offer" ? "Approve their counter" : actionLabel(action, request)}
        </Button>
      ))}
    </>
  );
}

function DecisionForms({ activeAction, busy, error, onSubmit, onCancel }: {
  activeAction?: ActionName;
  busy: boolean;
  error?: string;
  onSubmit: (action: ActionName, value: string, extra?: string) => void;
  onCancel: () => void;
}) {
  const [amount, setAmount] = useState("");
  const [includes, setIncludes] = useState("");
  const [question, setQuestion] = useState("");
  const [reason, setReason] = useState("");
  const [preview, setPreview] = useState(false);
  if (!activeAction) return null;

  if (activeAction === "counter") {
    const amountNumber = Number(amount);
    const valid = /^\d+$/.test(amount) && amountNumber >= 0 && includes.trim().length > 0;
    return (
      <div className="grid gap-3 rounded-lg border bg-muted/30 p-3">
        <h3 className="font-bold">Counter offer</h3>
        {!preview ? <>
          <Field label="Amount, in USD" inputMode="numeric" value={amount} onChange={(event) => setAmount(event.target.value.replace(/\D/g, ""))} placeholder="4000" error={amount && !/^\d+$/.test(amount) ? "Enter a whole number, like 4000." : undefined} />
          <label className="grid gap-1.5 text-xs text-muted-foreground" htmlFor="counter-includes">What it includes</label>
          <textarea id="counter-includes" className="min-h-20 rounded-md border border-input bg-transparent px-3 py-2 text-sm outline-none focus-visible:ring-[3px] focus-visible:ring-ring/50" value={includes} onChange={(event) => setIncludes(event.target.value)} placeholder="Banner logo and promo codes" />
          {includes.trim().length === 0 && amount !== "" && <p className="text-sm font-semibold text-danger">Tell the organizer what is included.</p>}
          <Button type="button" size="lg" disabled={!valid} onClick={() => setPreview(true)}>Preview counter offer</Button>
        </> : <>
          <OrganizerSaid label="Preview — nothing has been sent yet:">{money(amountNumber)} · {includes.trim()}</OrganizerSaid>
          <div className="grid gap-2 sm:grid-cols-2"><Button type="button" variant="outline" onClick={() => setPreview(false)}>Back to edit</Button><Button type="button" disabled={busy} onClick={() => onSubmit("counter", amount, includes.trim())}>{busy ? "Sending…" : "Send counter offer"}</Button></div>
        </>}
        {error && <p role="alert" className="text-sm font-semibold text-danger">{error}</p>}
        <Button type="button" variant="ghost" onClick={onCancel}>Cancel</Button>
      </div>
    );
  }

  if (activeAction === "info") return (
    <div className="grid gap-3 rounded-lg border bg-muted/30 p-3">
      <h3 className="font-bold">Ask for info</h3>
      <label className="grid gap-1.5 text-xs text-muted-foreground" htmlFor="info-question">Question for the organizer</label>
      <textarea id="info-question" className="min-h-20 rounded-md border border-input bg-transparent px-3 py-2 text-sm outline-none focus-visible:ring-[3px] focus-visible:ring-ring/50" value={question} onChange={(event) => setQuestion(event.target.value)} placeholder="Which audience estimate is confirmed?" />
      {question.trim().length === 0 && <p className="text-sm text-muted-foreground">Write one clear question.</p>}
      <Button type="button" size="lg" disabled={busy || question.trim().length === 0} onClick={() => onSubmit("info", question.trim())}>{busy ? "Sending…" : "Send question"}</Button>
      {error && <p role="alert" className="text-sm font-semibold text-danger">{error}</p>}
      <Button type="button" variant="ghost" onClick={onCancel}>Cancel</Button>
    </div>
  );

  if (activeAction === "decline") return (
    <div className="grid gap-3 rounded-lg border border-danger/30 bg-danger-soft/30 p-3">
      <h3 className="font-bold">Decline request</h3>
      <p className="text-sm text-muted-foreground">Choose the reason the organizer will see.</p>
      <div className="grid gap-2">{DECLINE_REASONS.map((item) => <Button key={item} type="button" variant={reason === item ? "secondary" : "outline"} className="justify-start text-left" onClick={() => setReason(item)}>{item}</Button>)}</div>
      <Button type="button" size="lg" variant="destructive" disabled={busy || !reason} onClick={() => onSubmit("decline", reason)}>{busy ? "Sending…" : "Decline and send reason"}</Button>
      {error && <p role="alert" className="text-sm font-semibold text-danger">{error}</p>}
      <Button type="button" variant="ghost" onClick={onCancel}>Cancel</Button>
    </div>
  );

  return (
    <div className="grid gap-3 rounded-lg border bg-muted/30 p-3">
      <p className="text-sm">Send our current offer again to the organizer.</p>
      <Button type="button" size="lg" disabled={busy} onClick={() => onSubmit("keep", "")}>{busy ? "Sending…" : "Keep our offer"}</Button>
      {error && <p role="alert" className="text-sm font-semibold text-danger">{error}</p>}
      <Button type="button" variant="ghost" onClick={onCancel}>Cancel</Button>
    </div>
  );
}

function Rules({ checks }: { checks: RequestDetail["rule_checks"] }) {
  return (
    <section className="grid gap-2">
      <h2 className="font-bold">Four rules</h2>
      <ul className="grid gap-2">
        {checks.map((check) => (
          <li key={check.rule} className={check.ok ? "text-good" : "text-danger"}>
            <span aria-hidden="true">{check.ok ? "✓" : "!"}</span> {check.text}
          </li>
        ))}
      </ul>
    </section>
  );
}

function ScoreDetails({ request }: { request: RequestDetail }) {
  const parts = Object.keys(PART_LABEL) as ScorePart[];
  return (
    <details className="rounded-lg border bg-card p-4">
      <summary className="cursor-pointer font-bold focus-visible:outline-none focus-visible:ring-[3px] focus-visible:ring-ring/50">Score details</summary>
      <dl className="mt-3 grid gap-3">
        {parts.map((part) => (
          <div key={part} className="grid gap-1 border-t pt-3 sm:grid-cols-[minmax(0,1fr)_auto]">
            <div>
              <dt className="font-semibold">{PART_LABEL[part]}</dt>
              <dd className="text-sm text-muted-foreground">{request.score_notes[part] || "Not in the proposal"}</dd>
            </div>
            <dd className="text-left tabular-nums sm:text-right">{request.score_parts[part]} / {request.weights[part]}</dd>
          </div>
        ))}
      </dl>
    </details>
  );
}

function History({ history }: { history: RequestDetail["history"] }) {
  return (
    <details className="rounded-lg border bg-card p-4">
      <summary className="cursor-pointer font-bold focus-visible:outline-none focus-visible:ring-[3px] focus-visible:ring-ring/50">History</summary>
      <ol className="mt-3 grid gap-3">
        {history.map((event) => (
          <li key={`${event.at}-${event.text}`} className="grid gap-0.5 border-l-2 pl-3">
            <span>{event.text}</span>
            <span className="text-xs text-muted-foreground">{day(event.at)}{event.by ? `, by ${event.by}` : ""}</span>
          </li>
        ))}
      </ol>
    </details>
  );
}

async function loadRequest(id: string) {
  if (USE_SAMPLE_REQUEST) return { ...SAMPLE_REQUEST, id };
  return api<RequestDetail>(`/requests/${id}`);
}

export function RequestDetailPage({ id }: { id: string }) {
  const [request, setRequest] = useState<RequestDetail>();
  const [selectedPackage, setSelectedPackage] = useState<number>();
  const [approving, setApproving] = useState(false);
  const [approvalError, setApprovalError] = useState<string>();
  const [activeAction, setActiveAction] = useState<ActionName>();
  const [actionBusy, setActionBusy] = useState(false);
  const [actionErrorMessage, setActionErrorMessage] = useState<string>();
  const [loadedKey, setLoadedKey] = useState<string>();
  const [failedKey, setFailedKey] = useState<string>();
  const [retryKey, setRetryKey] = useState(0);
  const requestKey = `${id}:${retryKey}`;
  const loading = loadedKey !== requestKey;
  const failed = failedKey === requestKey;

  async function handleApprove() {
    if (!request || approving) return;
    const packageId = request.offer ? undefined : selectedPackage;
    if (!request.offer && request.packages.length > 0 && packageId === undefined) return;

    setApproving(true);
    setApprovalError(undefined);
    const loadingId = notify.loading("Approving request…");
    try {
      if (request.offer) {
        await approveCounter(request.id, request.offer.id);
      } else {
        // approve() sends only package_id when selected, otherwise an empty object.
        await approve(request.id, packageId);
      }
      notify.dismiss(loadingId);
      notify.success("Request approved successfully.");
    } catch (error) {
      notify.dismiss(loadingId);
      const message = actionError(error, "We couldn’t approve this request. Please try again.");
      setApprovalError(message);
      notify.error(message);
    } finally {
      setApproving(false);
    }
  }

  async function handleAction(action: ActionName, value: string, extra?: string) {
    if (!request || actionBusy) return;
    setActionBusy(true);
    setActionErrorMessage(undefined);
    const loadingId = notify.loading(action === "counter" ? "Sending counter offer…" : action === "info" ? "Sending question…" : action === "decline" ? "Declining request…" : "Keeping our offer…");
    try {
      if (action === "counter") await counterOffer(request.id, Number(value), extra ?? "");
      if (action === "info") await askInfo(request.id, value);
      if (action === "decline") await decline(request.id, value);
      if (action === "keep") await keepOffer(request.id);
      notify.dismiss(loadingId);
      notify.success(action === "counter" ? "Counter offer sent." : action === "info" ? "Question sent to the organizer." : action === "decline" ? "Request declined." : "Our offer was sent again.");
      setActiveAction(undefined);
      setRetryKey((key) => key + 1);
    } catch (error) {
      notify.dismiss(loadingId);
      const message = actionError(error, action === "counter" ? "We couldn’t send the counter offer. Please try again." : action === "info" ? "We couldn’t send the question. Please try again." : action === "decline" ? "We couldn’t decline this request. Please try again." : "We couldn’t send the offer again. Please try again.");
      setActionErrorMessage(message);
      notify.error(message);
    } finally {
      setActionBusy(false);
    }
  }

  useEffect(() => {
    let active = true;
    loadRequest(id)
      .then((next) => {
        if (!active) return;
        setRequest(next);
        setFailedKey(undefined);
        setLoadedKey(requestKey);
      })
      .catch(() => {
        if (!active) return;
        setFailedKey(requestKey);
        setLoadedKey(requestKey);
      });
    return () => {
      active = false;
    };
  }, [id, requestKey]);

  if (failed) return <Failed onRetry={() => setRetryKey((key) => key + 1)}>We can’t load this request. Please check your connection and try again.</Failed>;
  if (loading) return <Loading />;
  if (!request) return <Empty>This request could not be found.</Empty>;

  const step = nextStep(request.status);
  const facts: [string, string][] = [
    [money(request.asked), "asked for"],
    [String(request.score), "score out of 100"],
    [day(request.date), "event date"],
    [request.people.toLocaleString("en-US"), "people"],
  ];

  return (
    <div className="grid gap-4">
      <Link href="/requests" className="w-fit text-sm font-semibold text-info hover:underline focus-visible:outline-none focus-visible:ring-[3px] focus-visible:ring-ring/50">← Back to requests</Link>
      <RequestTicket score={request.score}>
        <div className="flex flex-wrap items-center gap-2.5">
          <h1 className="text-title font-bold">{request.name}</h1>
          <StatusBadge status={request.status} />
          <span className="text-xs text-muted-foreground">{request.code}</span>
        </div>
        <NextStep who={step.who}>{step.text}</NextStep>
        <Facts facts={facts} />
        <RequestColumns
          details={
            <>
              <section className="grid justify-items-start gap-2">
                <h2 className="font-bold">Event</h2>
                <p>{request.type} at {request.venue}, {request.city}</p>
                <Button type="button" variant="outline">Open proposal PDF</Button>
              </section>
              <Rules checks={request.rule_checks} />
              <ScoreDetails request={request} />
              {request.rival_app && (
                <section className="grid gap-1.5 rounded-lg border border-ring-highlight p-4">
                  <h2 className="font-bold">Another ride app</h2>
                  <p>{request.rival_app} is named as a sponsor in the proposal. This does not change the score.</p>
                </section>
              )}
              <Advice advice={request.advice} />
              <section className="grid gap-1.5">
                <h2 className="font-bold">Organizer</h2>
                <p>{request.organizer.name}</p>
                <p className="text-sm text-muted-foreground">{request.organizer.org}</p>
              </section>
            </>
          }
          decision={
            <>
              <DecisionCard>
                {request.organizer_said && <OrganizerSaid label="Organizer wrote in chat:">{request.organizer_said.text}</OrganizerSaid>}
                {request.agreed && <OrganizerSaid label={`Agreed by ${request.agreed.by}:`}>{request.agreed.includes}</OrganizerSaid>}
                <DecisionActions
                  request={request}
                  selectedPackage={selectedPackage}
                  approving={approving}
                  approvalError={approvalError}
                  onPackageChange={(packageId) => {
                    setSelectedPackage(packageId);
                    setApprovalError(undefined);
                  }}
                  onApprove={() => void handleApprove()}
                  onAction={(action) => {
                    setActiveAction(action);
                    setActionErrorMessage(undefined);
                  }}
                />
                <DecisionForms
                  activeAction={activeAction}
                  busy={actionBusy}
                  error={actionErrorMessage}
                  onSubmit={(action, value, extra) => void handleAction(action, value, extra)}
                  onCancel={() => {
                    setActiveAction(undefined);
                    setActionErrorMessage(undefined);
                  }}
                />
              </DecisionCard>
              <History history={request.history} />
            </>
          }
        />
      </RequestTicket>
    </div>
  );
}
