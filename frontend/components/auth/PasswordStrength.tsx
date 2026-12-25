"use client";

import { Check, Circle } from "lucide-react";
import { passwordRequirements } from "@/lib/schemas/auth";

export function PasswordStrength({ password }: { password: string }) {
  const passed = passwordRequirements.filter((requirement) => requirement.test(password)).length;

  return (
    <div className="rounded-lg border bg-muted p-3" aria-live="polite">
      <div className="mb-3 flex items-center justify-between text-xs font-bold">
        <span>Password strength</span>
        <span className="text-muted-foreground">{passed}/5 requirements</span>
      </div>
      <div className="mb-3 grid grid-cols-5 gap-1" aria-hidden="true">
        {passwordRequirements.map((requirement) => (
          <span key={requirement.label} className={`h-1 rounded-full ${requirement.test(password) ? "bg-primary" : "bg-border"}`} />
        ))}
      </div>
      <ul className="grid gap-2 text-xs text-muted-foreground">
        {passwordRequirements.map((requirement) => {
          const isMet = requirement.test(password);
          const Icon = isMet ? Check : Circle;
          return (
            <li key={requirement.label} className={isMet ? "flex items-center gap-2 text-good" : "flex items-center gap-2"}>
              <Icon className="size-3.5" aria-hidden="true" />
              {requirement.label}
            </li>
          );
        })}
      </ul>
    </div>
  );
}
