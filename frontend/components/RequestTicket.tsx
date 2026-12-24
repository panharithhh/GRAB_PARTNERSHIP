import { scoreLevel } from "@/lib/format";
import { cn } from "@/lib/utils";

const STRIP = { high: "[--strip:var(--primary)]", middle: "[--strip:var(--muted-foreground)]", low: "[--strip:var(--border)]" };

/** The card around one request. The left border follows the score. */
export function RequestTicket({ score, children }: { score: number; children: React.ReactNode }) {
  return <article className={cn("ticket grid gap-4 rounded-xl border py-4 pr-3.5 pl-9 sm:py-5 sm:pr-5 sm:pl-11", STRIP[scoreLevel(score)])}>{children}</article>;
}

/** Details left, decision right. Below 1024px there is one column, and the decision comes first. */
export function RequestColumns({ details, decision }: { details: React.ReactNode; decision: React.ReactNode }) {
  return (
    <div className="grid gap-6 lg:grid-cols-[minmax(0,1.25fr)_minmax(0,1fr)]">
      <div className="grid content-start gap-4 lg:order-2">{decision}</div>
      <div className="grid content-start gap-5">{details}</div>
    </div>
  );
}
