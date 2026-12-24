/** One on each page. Search or a button can go on the right. */
export function PageTitle({ children, actions }: { children: React.ReactNode; actions?: React.ReactNode }) {
  return (
    <div className="mb-4 flex flex-wrap items-center justify-between gap-3">
      <h1 className="text-title font-bold">{children}</h1>
      {actions}
    </div>
  );
}
