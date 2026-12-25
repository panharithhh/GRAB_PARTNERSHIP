/** Always four, in this order: amount, score, date, people. Two in a row on a phone. */
export function Facts({ facts }: { facts: [value: string, label: string][] }) {
  return (
    <dl className="grid grid-cols-2 gap-px overflow-hidden rounded-lg border bg-border md:grid-cols-4">
      {facts.map(([value, label]) => (
        <div
          key={label}
          className="flex flex-col-reverse justify-end bg-card px-4 py-3"
        >
          <dt className="text-xs text-muted-foreground">{label}</dt>
          <dd className="text-title font-bold wrap-break-word tabular-nums">
            {value}
          </dd>
        </div>
      ))}
    </dl>
  );
}
