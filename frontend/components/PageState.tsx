import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";

export function Loading() {
  return (
    <div role="status" className="grid gap-3">
      <span className="sr-only">Loading</span>
      {[0, 1, 2].map((i) => <Skeleton key={i} className="h-16" />)}
    </div>
  );
}

/** Say what will appear here. */
export function Empty({ children }: { children: React.ReactNode }) {
  return <p className="rounded-lg border border-dashed px-4 py-10 text-center text-muted-foreground">{children}</p>;
}

/** Say what is wrong, and give a way to try again. */
export function Failed({ children, onRetry }: { children: React.ReactNode; onRetry: () => void }) {
  return (
    <div role="alert" className="grid justify-items-start gap-3 rounded-lg border p-4">
      <p>{children}</p>
      <Button variant="outline" onClick={onRetry}>Try again</Button>
    </div>
  );
}
