import { cn } from "@/lib/utils";

/** One line that says who acts next. Blue for staff, yellow for the organizer. */
export function NextStep({ who, children }: { who: "staff" | "organizer"; children: React.ReactNode }) {
  return <p className={cn("rounded-md px-3.5 py-3", who === "staff" ? "bg-info-soft text-info" : "bg-wait-soft text-wait")}>{children}</p>;
}
