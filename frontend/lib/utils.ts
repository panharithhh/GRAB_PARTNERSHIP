import { clsx, type ClassValue } from "clsx";
import { extendTailwindMerge } from "tailwind-merge";

// text-title is our own size, so tailwind-merge must know it is not a colour
const twMerge = extendTailwindMerge({ extend: { classGroups: { "font-size": [{ text: ["title"] }] } } });

/** Joins Tailwind classes. The last one wins. */
export function cn(...inputs: ClassValue[]) {
  return twMerge(clsx(inputs));
}
