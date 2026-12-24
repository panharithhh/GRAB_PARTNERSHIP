"use client";

import { RadioGroup, RadioGroupItem } from "@/components/ui/radio-group";
import { money } from "@/lib/format";
import { cn } from "@/lib/utils";

export type Package = { id: number; name: string; amount: number; includes: string };

/** A package over the budget stays visible, but can't be chosen, and says why. */
export function PackageChoice({ packages, budgetLeft, value, onChange }: { packages: Package[]; budgetLeft: number; value?: number; onChange: (id: number) => void }) {
  return (
    <RadioGroup aria-label="Package" value={value === undefined ? "" : String(value)} onValueChange={(v) => onChange(Number(v))} className="gap-2">
      {packages.map((p) => {
        const over = p.amount > budgetLeft;
        return (
          <label key={p.id} className={cn("flex min-h-11 cursor-pointer gap-3 rounded-md border p-3", value === p.id && "border-primary bg-selected", over && "cursor-default opacity-60")}>
            <RadioGroupItem value={String(p.id)} disabled={over} className="mt-0.5" />
            <span className="min-w-0">
              <b className="block">{p.name}, {money(p.amount)}</b>
              <span className="text-xs text-muted-foreground">{over ? `Over the budget left, ${money(budgetLeft)}` : p.includes}</span>
            </span>
          </label>
        );
      })}
    </RadioGroup>
  );
}
