"use client";

import { useState } from "react";
import { Advice } from "@/components/Advice";
import { AppShell } from "@/components/AppShell";
import { DecisionCard, OrganizerSaid } from "@/components/DecisionCard";
import { Facts } from "@/components/Facts";
import { Field } from "@/components/Field";
import { Message } from "@/components/Message";
import { NextStep } from "@/components/NextStep";
import { PackageChoice } from "@/components/PackageChoice";
import { Empty, Failed, Loading } from "@/components/PageState";
import { PageTitle } from "@/components/PageTitle";
import { RequestList, type RequestItem } from "@/components/RequestList";
import { RequestColumns, RequestTicket } from "@/components/RequestTicket";
import { StatusBadge } from "@/components/StatusBadge";
import { StatusTabs } from "@/components/StatusTabs";
import { Button } from "@/components/ui/button";
import type { Status } from "@/lib/status";

const R = (id: string, name: string, organizer: string, score: number, status: Status, asked: number, note: string, more: Partial<RequestItem> = {}): RequestItem =>
  ({ id, code: id, name, organizer, score, status, asked, note, date: "2027-04-03", people: 3500, hasPackages: false, missesRule: false, ...more });
const REQUESTS = [
  R("R1001", "University Startup Day", "Student Startup Club", 88, "approved", 4600, "Agreed $4,600, by Dara"),
  R("R1002", "Angkor Night Run", "Siem Reap Runners", 84, "submitted", 5000, "Waiting 2 days for review"),
  R("R1003", "Coast Music Festival", "Coast Live Events", 83, "offered", 2000, "Until 19 Feb", { hasPackages: true }),
  R("R1004", "Battambang Music Weekend", "Battambang Sounds", 72, "in_discussion", 0, "Answer their counter offer"),
  R("R1005", "Riverside Car Meet", "Riverside Motors", 41, "submitted", 2000, "Waiting 3 days for review", { people: 300, missesRule: true }),
];
const COUNTS = { submitted: 2, info: 0, offered: 1, in_discussion: 1, expired: 0, approved: 1, declined: 0, closed: 0 };
const PACKAGES = [
  { id: 1, name: "Gold", amount: 10000, includes: "Main stage logo and booth" },
  { id: 2, name: "Silver", amount: 5000, includes: "Banner logo" },
];

export function Examples() {
  const [tab, setTab] = useState<Status | "all">("all");
  const [pack, setPack] = useState<number>();
  return (
    <AppShell name="Dara Kim" waiting={2} onSignOut={() => {}}>
      <div className="grid gap-12">
        <section>
          <PageTitle>Requests</PageTitle>
          <div className="grid gap-4">
            <StatusTabs counts={COUNTS} value={tab} onChange={setTab} />
            <RequestList requests={REQUESTS.filter((r) => tab === "all" || r.status === tab)} />
          </div>
        </section>
        <RequestTicket score={84}>
          <div className="flex flex-wrap items-center gap-2.5"><h2 className="text-title font-bold">Angkor Night Run</h2><StatusBadge status="submitted" /></div>
          <NextStep who="staff">Your team reviews this next</NextStep>
          <Facts facts={[["$5,000", "asked for"], ["84", "score out of 100"], ["3 Apr", "in 48 days"], ["3,500", "people"]]} />
          <RequestColumns
            details={<>
              <div className="grid justify-items-start gap-2"><h2 className="font-bold">Event</h2><p>Sports at Angkor Wat west gate, Siem Reap</p><Button variant="outline">Open proposal PDF</Button></div>
              <Advice advice={{ suggestion: "approve", sure: true, reasons: ["Warning: misses a rule: people", "Warning: possible brand risk", "The audience is a good fit"] }} />
              <Advice advice={{ suggestion: "info", sure: false, reasons: ["Warning: the numbers may not add up"] }} />
              <Advice advice={null} />
            </>}
            decision={<DecisionCard>
              <OrganizerSaid label="Vannak wrote in chat:">Can you give us $8,000 instead?</OrganizerSaid>
              <Button size="lg">Approve $5,000</Button>
              <Button size="lg" variant="outline">Counter offer</Button>
              <Button size="lg" variant="outline">Ask for info</Button>
              <Button size="lg" variant="outline">Decline</Button>
            </DecisionCard>}
          />
        </RequestTicket>
        <section className="grid gap-6 lg:grid-cols-2">
          <DecisionCard title="Approve a package"><PackageChoice packages={PACKAGES} budgetLeft={8000} value={pack} onChange={setPack} /><Button size="lg" disabled={!pack}>Approve</Button></DecisionCard>
          <div className="grid content-start gap-3">
            <NextStep who="organizer"><b>Waiting for Malis</b> to answer by 19 Feb.</NextStep>
            <Field label="Amount, in USD" defaultValue="abc" error="Please enter a number, like 4000." />
            <Button variant="destructive">Decline and send the reason</Button>
          </div>
        </section>
        <section className="grid gap-3"><h2 className="font-bold">Chat</h2><Message from="organizer" who="Malis" time="10:02" needsReply>Can we add a second booth near the main stage?</Message><Message from="staff" who="Dara" time="10:05">Yes, we can.</Message></section>
        <section className="grid gap-3"><h2 className="font-bold">Loading, empty and error</h2><Loading /><Empty>No requests yet. New proposals from Telegram will appear here.</Empty><Failed onRetry={() => {}}>We can’t load the requests. Please check your internet.</Failed></section>
      </div>
    </AppShell>
  );
}
