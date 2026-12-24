import { supabase } from "./supabase";

export class ApiError extends Error {
  constructor(
    public status: number,
    public code: string,
  ) {
    super(code);
  }
}

/** The only way to call the backend. It adds the sign-in to every call. */
export async function api<T>(path: string, method = "GET", body?: unknown): Promise<T> {
  const { data } = await supabase().auth.getSession();
  const res = await fetch(process.env.NEXT_PUBLIC_API_URL + path, {
    method,
    headers: {
      Authorization: `Bearer ${data.session?.access_token ?? ""}`,
      ...(body === undefined ? {} : { "Content-Type": "application/json" }),
    },
    body: body === undefined ? undefined : JSON.stringify(body),
  });
  if (!res.ok) {
    const detail = (await res.json().catch(() => ({}))).detail;
    throw new ApiError(res.status, typeof detail === "string" ? detail : "error");
  }
  return res.json();
}

/** Send the chosen package, or nothing. Never an amount. */
export const approve = (id: string, packageId?: number) =>
  api<{ amount: number }>(`/requests/${id}/approve`, "POST", packageId === undefined ? {} : { package_id: packageId });

/** Approve what the organizer confirmed. Send the offer you are looking at, never an amount. */
export const approveCounter = (id: string, offerId: string) =>
  api<{ amount: number }>(`/requests/${id}/approve-counter`, "POST", { offer_id: offerId });

export const counterOffer = (id: string, amount: number, includes: string) =>
  api<{ offer_id: string }>(`/requests/${id}/offers`, "POST", { amount, includes });

/** Send the last offer again. */
export const keepOffer = (id: string) => api<{ offer_id: string }>(`/requests/${id}/offers/keep`, "POST");

export const askInfo = (id: string, question: string) => api<{ info_id: number }>(`/requests/${id}/ask`, "POST", { question });

export const decline = (id: string, reason: string) => api<{ ok: true }>(`/requests/${id}/decline`, "POST", { reason });
