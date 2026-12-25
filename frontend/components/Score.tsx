import { scoreLevel } from "@/lib/format";
import { cn } from "@/lib/utils";

const LEVEL = {
  high: "bg-primary text-primary-foreground",
  middle: "bg-muted",
  low: "border text-muted-foreground",
};

export function Score({ score }: { score: number }) {
  return (
    <span
      className={cn(
        "inline-grid h-8.5 w-10.5 shrink-0 place-items-center rounded-md text-[15px] font-bold tabular-nums",
        LEVEL[scoreLevel(score)],
      )}
    >
      <span className="sr-only">Score </span>
      {score}
    </span>
  );
}
