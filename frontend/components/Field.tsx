"use client";

import { useId } from "react";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";

/** A label, one input and one error line. Keep what the person typed. */
export function Field({ label, error, ...props }: { label: string; error?: string } & React.ComponentProps<"input">) {
  const id = useId();
  return (
    <div className="grid gap-1.5">
      <Label htmlFor={id} className="text-xs text-muted-foreground">{label}</Label>
      <Input id={id} aria-invalid={!!error} aria-describedby={error ? `${id}-error` : undefined} {...props} />
      {error && <p id={`${id}-error`} role="alert" className="font-semibold text-danger">{error}</p>}
    </div>
  );
}
