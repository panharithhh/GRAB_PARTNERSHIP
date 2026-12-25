import { PageTitle } from "@/components/PageTitle";

/** Shown until the page is built. Delete this file at the end. */
export function NotBuilt({ title, cases }: { title: string; cases: string }) {
  return (
    <>
      <PageTitle>{title}</PageTitle>
      <p className="text-muted-foreground">
        Not built yet. Test cases: {cases}
      </p>
    </>
  );
}
