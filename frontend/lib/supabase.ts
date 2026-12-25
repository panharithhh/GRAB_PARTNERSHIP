import { createClient, type SupabaseClient } from "@supabase/supabase-js";

let client: SupabaseClient | undefined;
const SESSION_ONLY_KEY = "event-partner:session-only";

export function supabase(remember?: boolean) {
  if (typeof window !== "undefined" && remember !== undefined) {
    if (remember) window.sessionStorage.removeItem(SESSION_ONLY_KEY);
    else window.sessionStorage.setItem(SESSION_ONLY_KEY, "1");
  }

  const persistSession =
    typeof window === "undefined" ||
    window.sessionStorage.getItem(SESSION_ONLY_KEY) !== "1";

  client ??= createClient(
    process.env.NEXT_PUBLIC_SUPABASE_URL!,
    process.env.NEXT_PUBLIC_SUPABASE_PUBLISHABLE_KEY!,
    {
      auth: {
        persistSession,
        storage:
          typeof window === "undefined"
            ? undefined
            : persistSession
              ? window.localStorage
              : window.sessionStorage,
      },
    },
  );
  return client;
}
