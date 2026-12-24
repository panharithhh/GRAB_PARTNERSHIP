import Link from "next/link";
import { Score } from "@/components/Score";
import { LowScoreMark, StatusBadge } from "@/components/StatusBadge";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { day, money, scoreLevel } from "@/lib/format";
import type { Status } from "@/lib/status";

export type RequestItem = {
  id: string; code: string; name: string; organizer: string; date: string; people: number;
  asked: number; hasPackages: boolean; status: Status; score: number; note: string; missesRule: boolean;
};

const asked = (r: RequestItem) => (r.hasPackages ? "from " : "") + money(r.asked);

function State({ r }: { r: RequestItem }) {
  return (
    <div className="grid justify-items-start gap-0.5">
      <span className="flex flex-wrap gap-1"><StatusBadge status={r.status} />{scoreLevel(r.score) === "low" && <LowScoreMark />}</span>
      <span className="text-xs text-muted-foreground">{r.note}</span>
      {r.missesRule && <span className="text-xs text-danger">Misses a rule</span>}
    </div>
  );
}

/** A table from 768px, and cards below that. The event name is the link. */
export function RequestList({ requests }: { requests: RequestItem[] }) {
  return (
    <>
      <ul className="grid gap-3 md:hidden">
        {requests.map((r) => (
          <li key={r.id} className="relative flex gap-3 rounded-lg border bg-card p-3.5">
            <Score score={r.score} />
            <div className="grid min-w-0 flex-1 gap-2">
              <div>
                <Link href={`/requests/${r.id}`} className="font-bold after:absolute after:inset-0 after:rounded-lg">{r.name}</Link>
                <p className="text-xs text-muted-foreground">{r.organizer}, {r.code}</p>
              </div>
              <p>{day(r.date)}, {r.people.toLocaleString("en-US")} people, <b>{asked(r)}</b></p>
              <State r={r} />
            </div>
          </li>
        ))}
      </ul>
      <div className="hidden md:block">
        <Table>
          <TableHeader>
            <TableRow>
              <TableHead>Score</TableHead><TableHead>Event</TableHead><TableHead>Date</TableHead>
              <TableHead className="hidden text-right lg:table-cell">People</TableHead><TableHead className="text-right">Asked</TableHead><TableHead>Status</TableHead>
            </TableRow>
          </TableHeader>
          <TableBody>
            {requests.map((r) => (
              <TableRow key={r.id} className="[&>td]:py-3 [&>td]:align-top">
                <TableCell><Score score={r.score} /></TableCell>
                <TableCell className="whitespace-normal">
                  <Link href={`/requests/${r.id}`} className="font-bold hover:underline">{r.name}</Link>
                  <p className="text-xs text-muted-foreground">{r.organizer}, {r.code}</p>
                </TableCell>
                <TableCell>{day(r.date)}</TableCell>
                <TableCell className="hidden text-right tabular-nums lg:table-cell">{r.people.toLocaleString("en-US")}</TableCell>
                <TableCell className="text-right tabular-nums">{asked(r)}</TableCell>
                <TableCell className="whitespace-normal"><State r={r} /></TableCell>
              </TableRow>
            ))}
          </TableBody>
        </Table>
      </div>
    </>
  );
}
