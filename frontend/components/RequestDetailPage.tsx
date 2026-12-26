"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import { Advice, type AdviceData } from "@/components/Advice";
import { DecisionCard, OrganizerSaid } from "@/components/DecisionCard";
import { Facts } from "@/components/Facts";
import { NextStep } from "@/components/NextStep";
import { Empty, Failed, Loading } from "@/components/PageState";
import { PackageChoice } from "@/components/PackageChoice";
import { RequestColumns, RequestTicket } from "@/components/RequestTicket";
import { StatusBadge } from "@/components/StatusBadge";
import { Button } from "@/components/ui/button";
import { ApiError, api, approve, approveCounter } from "@/lib/api";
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
  if (action === "keep") return "Send offer again";
  return "Decline";
}

function DecisionActions({
  request,
  selectedPackage,
  approving,
  approvalError,
  onPackageChange,
  onApprove,
}: {
  request: RequestDetail;
  selectedPackage?: number;
  approving: boolean;
  approvalError?: string;
  onPackageChange: (id: number) => void;
  onApprove: () => void;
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
          {approving ? "Approving…" : request.offer ? "Approve this offer" : selectedPackageName ? `Approve ${selectedPackageName} package` : needsPackage ? "Choose a package to approve" : "Approve request"}
        </Button>
      )}
      {actions.filter((action) => action !== "approve").map((action) => (
        <Button
          key={action}
          type="button"
          size="lg"
          variant={action === "approve" ? "default" : action === "decline" ? "destructive" : "outline"}
        >
          {actionLabel(action, request)}
        </Button>
      ))}
    </>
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
      const message = error instanceof ApiError && error.code === "over_budget"
        ? "Not enough budget. Send a counter offer."
        : error instanceof ApiError && error.code === "already_changed"
          ? "This request has already changed. Refresh the page before deciding again."
          : "We couldn’t approve this request. Please try again.";
      setApprovalError(message);
      notify.error(message);
    } finally {
      setApproving(false);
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
