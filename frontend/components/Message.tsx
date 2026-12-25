import { cn } from "@/lib/utils";

/** Staff on the right in green, the organizer on the left in grey. A marigold line marks one that needs a reply. */
export function Message({
  from,
  who,
  time,
  needsReply,
  children,
}: {
  from: "staff" | "organizer" | "bot";
  who: string;
  time: string;
  needsReply?: boolean;
  children: React.ReactNode;
}) {
  return (
    <div
      className={cn(
        "w-fit max-w-[85%] rounded-xl px-3.5 py-2 sm:max-w-[70%]",
        from === "organizer"
          ? "rounded-bl-sm bg-muted"
          : "ml-auto rounded-br-sm bg-selected text-selected-foreground",
        needsReply && "ring-2 ring-highlight",
      )}
    >
      <p className="wrap-break-word whitespace-pre-line">{children}</p>
      <p className="text-xs">
        {who}, {time}
        {needsReply && ". Needs a reply"}
      </p>
    </div>
  );
}
