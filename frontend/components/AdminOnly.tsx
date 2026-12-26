"use client";

import { useEffect, useState } from "react";
import { Empty, Failed, Loading } from "@/components/PageState";
import { loadStaff } from "@/lib/staff";

export function AdminOnly({ children }: { children: React.ReactNode }) {
  const [role, setRole] = useState<"admin" | "reviewer">();
  const [failed, setFailed] = useState(false);

  useEffect(() => {
    let active = true;
    loadStaff()
      .then((staff) => {
        if (!active) return;
        setRole(staff.role);
      })
      .catch(() => {
        if (!active) return;
        setFailed(true);
      });
    return () => { active = false; };
  }, []);

  if (failed) return <Failed onRetry={() => window.location.reload()}>We can’t check your staff access. Please try again.</Failed>;
  if (!role) return <Loading />;
  if (role !== "admin") return <Empty>Only admins can open this page.</Empty>;
  return children;
}
