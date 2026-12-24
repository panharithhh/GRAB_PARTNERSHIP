"use client";

import { ThemeProvider as NextThemes } from "next-themes";

/** Follows the device first. The person can choose light or dark, and it is remembered on that device. */
export function ThemeProvider({ children }: { children: React.ReactNode }) {
  return (
    <NextThemes attribute="class" defaultTheme="system" enableSystem disableTransitionOnChange>
      {children}
    </NextThemes>
  );
}
