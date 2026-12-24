export type AdviceData = {
  suggestion: "approve" | "counter" | "info" | "decline";
  sure: boolean;
  reasons: string[];
};

const SUGGESTION = { approve: "Approve", counter: "Counter offer", info: "Ask for info", decline: "Decline" };

/** Jev's advice. It hides nothing, and never shows an amount or a percentage. No data means Jev did not answer. */
export function Advice({ advice }: { advice: AdviceData | null }) {
  return (
    <section className="grid gap-1.5">
      <h2 className="font-bold">AI advice</h2>
      {!advice && <p className="text-muted-foreground">No advice right now.</p>}
      {advice && (advice.sure ? <p>Suggestion: <b>{SUGGESTION[advice.suggestion]}</b></p> : <p>AI is not sure. Please check the details.</p>)}
      {!!advice?.reasons.length && (
        <ul className="list-disc pl-5">
          {advice.reasons.map((r) => <li key={r} className={r.startsWith("Warning") ? "text-danger" : undefined}>{r}</li>)}
        </ul>
      )}
    </section>
  );
}
