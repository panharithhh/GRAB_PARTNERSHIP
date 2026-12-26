"use client";

import { useEffect, useState } from "react";
import { AdminOnly } from "@/components/AdminOnly";
import { Empty, Failed, Loading } from "@/components/PageState";
import { PageTitle } from "@/components/PageTitle";
import { Button } from "@/components/ui/button";
import { ApiError, api } from "@/lib/api";
import { day } from "@/lib/format";
import { loadStaff } from "@/lib/staff";
import { notify } from "@/lib/notifications";

const USE_SAMPLE_DATA = true;
type StaffMember = { user_id: string; email: string; display_name: string; role: "admin" | "reviewer"; joined_at: string | null; disabled_at: string | null };
const SAMPLE_STAFF: StaffMember[] = [
  { user_id: "00000000-0000-0000-0000-000000000001", email: "dara@example.com", display_name: "Dara", role: "admin", joined_at: "2027-01-10T09:00:00+07:00", disabled_at: null },
  { user_id: "00000000-0000-0000-0000-000000000002", email: "sokha@example.com", display_name: "Sokha", role: "reviewer", joined_at: "2027-01-12T09:00:00+07:00", disabled_at: null },
];

export function StaffPage() {
  const [staff, setStaff] = useState<StaffMember[]>();
  const [currentUserId, setCurrentUserId] = useState<string>();
  const [loading, setLoading] = useState(true);
  const [failed, setFailed] = useState(false);
  const [retryKey, setRetryKey] = useState(0);
  const [savingId, setSavingId] = useState<string>();

  useEffect(() => {
    let active = true;
    const load = USE_SAMPLE_DATA
      ? Promise.resolve({ items: SAMPLE_STAFF, current: SAMPLE_STAFF[0].user_id })
      : Promise.all([api<{ items: StaffMember[] }>("/admin/staff"), loadStaff()]).then(([result, current]) => ({ items: result.items, current: current.user_id }));
    load.then((next) => {
      if (!active) return;
      setStaff(next.items);
      setCurrentUserId(next.current);
      setFailed(false);
      setLoading(false);
    }).catch(() => {
      if (!active) return;
      setFailed(true);
      setLoading(false);
    });
    return () => { active = false; };
  }, [retryKey]);

  async function updateMember(member: StaffMember, change: { role?: StaffMember["role"]; disabled?: boolean }) {
    if (savingId) return;
    setSavingId(member.user_id);
    const loadingId = notify.loading("Updating staff access…");
    try {
      if (!USE_SAMPLE_DATA) await api(`/admin/staff/${member.user_id}`, "PATCH", change);
      setStaff((current) => current?.map((item) => item.user_id === member.user_id ? { ...item, ...(change.role ? { role: change.role } : {}), ...(change.disabled === undefined ? {} : { disabled_at: change.disabled ? new Date().toISOString() : null }) } : item));
      notify.dismiss(loadingId);
      notify.success("Staff access updated.");
    } catch (reason) {
      notify.dismiss(loadingId);
      const message = reason instanceof ApiError && reason.code === "move_not_allowed" ? "You cannot turn off or demote your own account." : "We couldn’t update staff access. Please try again.";
      notify.error(message);
    } finally {
      setSavingId(undefined);
    }
  }

  if (loading) return <AdminOnly><Loading /></AdminOnly>;
  if (failed) return <AdminOnly><Failed onRetry={() => { setLoading(true); setRetryKey((key) => key + 1); }}>We can’t load staff access. Please check your connection and try again.</Failed></AdminOnly>;

  return <AdminOnly>
    <section className="grid gap-6">
      <PageTitle>Staff</PageTitle>
      <section className="grid gap-3 rounded-lg border bg-info-soft p-4 text-info"><h2 className="font-bold">Access</h2><p>Admins can change roles or turn off access. The backend prevents the last admin from locking themselves out.</p></section>
      {!staff?.length && <Empty>No staff accounts yet.</Empty>}
      <div className="grid gap-3">
        {staff?.map((member) => {
          const self = member.user_id === currentUserId;
          const busy = savingId === member.user_id;
          return <article key={member.user_id} className="grid gap-3 rounded-lg border bg-card p-4 lg:grid-cols-[minmax(0,1fr)_auto] lg:items-center">
            <div className="min-w-0"><h2 className="font-bold">{member.display_name}</h2><p className="text-sm text-muted-foreground">{member.email}</p><p className="mt-1 text-xs text-muted-foreground">{member.role === "admin" ? "Admin" : "Reviewer"}{self ? " · You" : ""}{member.joined_at ? ` · Joined ${day(member.joined_at)}` : " · Invited"}{member.disabled_at ? " · Access off" : ""}</p></div>
            <div className="flex flex-wrap gap-2 lg:justify-end">
              {member.role === "admin" ? <Button type="button" variant="outline" disabled={busy || self} onClick={() => void updateMember(member, { role: "reviewer" })}>Make reviewer</Button> : <Button type="button" variant="outline" disabled={busy} onClick={() => void updateMember(member, { role: "admin" })}>Make admin</Button>}
              {member.disabled_at ? <Button type="button" variant="outline" disabled={busy} onClick={() => void updateMember(member, { disabled: false })}>Restore access</Button> : <Button type="button" variant="destructive" disabled={busy || self} onClick={() => void updateMember(member, { disabled: true })}>Turn off access</Button>}
            </div>
          </article>;
        })}
      </div>
    </section>
  </AdminOnly>;
}
