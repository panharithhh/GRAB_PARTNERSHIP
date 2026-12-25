/** Where staff decide. Show only the buttons this status allows. There is never a box to edit Approve. */
export function DecisionCard({
  title = "Your decision",
  children,
}: {
  title?: string;
  children: React.ReactNode;
}) {
  return (
    <section className="grid gap-2.5 rounded-lg border bg-card p-4 shadow-decision [&>button]:w-full">
      <h2 className="font-bold">{title}</h2>
      {children}
    </section>
  );
}

/** What the organizer wrote or countered, above the buttons. */
export function OrganizerSaid({
  label,
  children,
}: {
  label: string;
  children: React.ReactNode;
}) {
  return (
    <div className="rounded-md bg-info-soft px-3.5 py-3 text-info">
      <span className="text-xs">{label}</span>
      <p className="text-[15px] font-bold word-wrap: break-word">{children}</p>
    </div>
  );
}
