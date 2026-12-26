import { api } from "@/lib/api";

// Switch to false when GET /me is available in the deployed backend.
const USE_SAMPLE_STAFF = true;

export type StaffRole = "admin" | "reviewer";
export type StaffIdentity = { user_id: string; name: string; role: StaffRole };

export async function loadStaff(): Promise<StaffIdentity> {
  if (USE_SAMPLE_STAFF) return { user_id: "00000000-0000-0000-0000-000000000001", name: "Dara", role: "admin" };
  return api<StaffIdentity>("/me");
}
