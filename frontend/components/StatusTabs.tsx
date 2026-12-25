import { STATUS, type Status } from "@/lib/status";
import { cn } from "@/lib/utils";

/** One tab for each status, with the number. On a phone the row scrolls sideways. */
export function StatusTabs({
  counts,
  value,
  onChange,
}: {
  counts: Record<Status, number>;
  value: Status | "all";
  onChange: (s: Status | "all") => void;
}) {
  const all = Object.values(counts).reduce((a, b) => a + b, 0);
  const tabs: [Status | "all", string, number][] = [
    ["all", "All", all],
    ...(Object.keys(STATUS) as Status[]).map((s): [Status, string, number] => [
      s,
      STATUS[s].label,
      counts[s],
    ]),
  ];
  return (
    <div
      role="group"
      aria-label="Status"
      className="-mx-4 flex gap-1.5 overflow-x-auto px-4 py-1 sm:mx-0 sm:flex-wrap sm:px-0"
    >
      {tabs.map(([id, label, n]) => (
        <button
          key={id}
          type="button"
          aria-pressed={value === id}
          onClick={() => onChange(id)}
          className={cn(
            "min-h-11 shrink-0 rounded-full border bg-card px-3.5 text-xs font-semibold whitespace-nowrap hover:bg-accent focus-visible:ring-[3px] focus-visible:ring-ring/50 focus-visible:outline-none sm:min-h-9",
            value === id &&
              "border-foreground bg-foreground text-background hover:bg-foreground",
          )}
        >
          {label} {n}
        </button>
      ))}
    </div>
  );
}
