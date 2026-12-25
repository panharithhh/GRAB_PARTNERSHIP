import { Badge } from "@/components/ui/badge";
import { STATUS, type Status } from "@/lib/status";
import { cn } from "@/lib/utils";

const TONE = {
  staff: "bg-info-soft text-info",
  organizer: "bg-wait-soft text-wait",
  approved: "bg-good-soft text-good",
  declined: "bg-danger-soft text-danger",
  closed: "bg-muted text-muted-foreground",
};

/** Blue: staff act next. Yellow: the organizer acts next. The words always say it too. */
export function StatusBadge({ status }: { status: Status }) {
  const { label, next } = STATUS[status];
  const tone =
    next === "done"
      ? TONE[status as "approved" | "declined" | "closed"]
      : TONE[next];
  return (
    <Badge className={cn("gap-1.5 px-2.5 font-semibold", tone)}>
      <span className="size-1.75 rounded-full bg-current" />
      {label}
    </Badge>
  );
}

export function LowScoreMark() {
  return (
    <Badge
      variant="outline"
      className="px-2.5 font-semibold text-muted-foreground"
    >
      Low score
    </Badge>
  );
}
