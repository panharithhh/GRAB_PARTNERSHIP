/** $5,000, or "No money" for support without money */
export const money = (n: number) => (n === 0 ? "No money" : `$${n.toLocaleString("en-US")}`);

/** "2027-04-03" becomes 3 Apr */
export const day = (iso: string) =>
  new Date(iso.length === 10 ? `${iso}T00:00:00+07:00` : iso).toLocaleDateString("en-GB", { day: "numeric", month: "short", timeZone: "Asia/Phnom_Penh" });

/** The colour level of a score. Low is never red, because it is not a "no" */
export const scoreLevel = (score: number, lowBelow = 60) => (score >= 75 ? "high" : score >= lowBelow ? "middle" : "low");
