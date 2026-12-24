import { createClient, type SupabaseClient } from "@supabase/supabase-js";

// Sign-in only. All data comes from lib/api.ts
let client: SupabaseClient | undefined;

export function supabase() {
  client ??= createClient(
    process.env.NEXT_PUBLIC_SUPABASE_URL!,
    process.env.NEXT_PUBLIC_SUPABASE_PUBLISHABLE_KEY!,
  );
  return client;
}
