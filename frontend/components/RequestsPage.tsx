"use client";

import { Search } from "lucide-react";
import { useCallback, useEffect, useMemo, useState } from "react";
import { Empty, Failed, Loading } from "@/components/PageState";
import { PageTitle } from "@/components/PageTitle";
import { RequestList, type RequestItem } from "@/components/RequestList";
import { StatusTabs } from "@/components/StatusTabs";
import { Input } from "@/components/ui/input";
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select";
import { api } from "@/lib/api";
import type { Status } from "@/lib/status";

// Change this to false when the GET /requests endpoint is ready.
const USE_SAMPLE_REQUESTS = true;

type RequestsResponse = {
  counts: Record<Status, number>;
  items: RequestItem[];
};

type SortOrder = "newest" | "oldest" | "score";

const SAMPLE_REQUESTS: RequestsResponse = {
  counts: {
    submitted: 1,
    info: 0,
    offered: 0,
    in_discussion: 0,
    expired: 0,
    approved: 0,
    declined: 0,
    closed: 0,
  },
  items: [
    {
      id: "7c1e0000-0000-0000-0000-000000000001",
      code: "R1001",
      name: "Coast Music Festival",
      organizer: "Coast Live Events",
      date: "2027-04-10",
      people: 5000,
      asked: 5000,
      hasPackages: true,
      status: "submitted",
      score: 82,
      note: "Waiting 1 day for review",
      missesRule: false,
    },
  ],
};

function sortRequests(items: RequestItem[], sort: SortOrder) {
  return [...items].sort((a, b) => {
    if (sort === "score") return b.score - a.score;
    const direction = sort === "newest" ? -1 : 1;
    return direction * (new Date(a.date).getTime() - new Date(b.date).getTime());
  });
}

async function loadRequests(status: Status | "all", query: string, sort: SortOrder) {
  if (USE_SAMPLE_REQUESTS) {
    const normalizedQuery = query.trim().toLocaleLowerCase();
    const filtered = SAMPLE_REQUESTS.items.filter((request) => {
      const matchesStatus = status === "all" || request.status === status;
      const searchable = `${request.name} ${request.organizer} ${request.code}`.toLocaleLowerCase();
      return matchesStatus && (!normalizedQuery || searchable.includes(normalizedQuery));
    });

    return { ...SAMPLE_REQUESTS, items: sortRequests(filtered, sort) };
  }

  const params = new URLSearchParams();
  if (status !== "all") params.set("status", status);
  if (query.trim()) params.set("q", query.trim());
  params.set("sort", sort);
  return api<RequestsResponse>(`/requests?${params.toString()}`);
}

export function RequestsPage() {
  const [status, setStatus] = useState<Status | "all">("all");
  const [query, setQuery] = useState("");
  const [sort, setSort] = useState<SortOrder>("newest");
  const [result, setResult] = useState<RequestsResponse>();
  const [loadedKey, setLoadedKey] = useState<string>();
  const [failedKey, setFailedKey] = useState<string>();
  const [retryKey, setRetryKey] = useState(0);

  const retry = useCallback(() => setRetryKey((key) => key + 1), []);
  const requestKey = `${status}:${query}:${sort}:${retryKey}`;
  const loading = loadedKey !== requestKey;
  const failed = failedKey === requestKey;

  useEffect(() => {
    let active = true;

    loadRequests(status, query, sort)
      .then((next) => {
        if (!active) return;
        setResult(next);
        setFailedKey(undefined);
        setLoadedKey(requestKey);
      })
      .catch(() => {
        if (!active) return;
        setFailedKey(requestKey);
        setLoadedKey(requestKey);
      });

    return () => {
      active = false;
    };
  }, [query, requestKey, sort, status]);

  const requests = useMemo(() => result?.items ?? [], [result]);

  return (
    <section className="grid gap-4">
      <PageTitle>Requests</PageTitle>

      <div className="grid gap-3 lg:grid-cols-[minmax(0,1fr)_auto] lg:items-center">
        <label className="relative block">
          <span className="sr-only">Search requests</span>
          <Search className="pointer-events-none absolute left-3 top-1/2 size-4 -translate-y-1/2 text-muted-foreground" aria-hidden="true" />
          <Input
            value={query}
            onChange={(event) => setQuery(event.target.value)}
            placeholder="Search event, organizer or code"
            className="pl-9"
            type="search"
          />
        </label>
        <label className="flex items-center gap-2 text-xs text-muted-foreground">
          <span>Sort by</span>
          <Select value={sort} onValueChange={(value) => setSort(value as SortOrder)}>
            <SelectTrigger aria-label="Sort requests" className="w-full sm:w-44">
              <SelectValue />
            </SelectTrigger>
            <SelectContent>
              <SelectItem value="newest">Newest first</SelectItem>
              <SelectItem value="oldest">Oldest first</SelectItem>
              <SelectItem value="score">Highest score</SelectItem>
            </SelectContent>
          </Select>
        </label>
      </div>

      <StatusTabs counts={result?.counts ?? SAMPLE_REQUESTS.counts} value={status} onChange={setStatus} />

      {loading && <Loading />}
      {!loading && failed && (
        <Failed onRetry={retry}>We can’t load the requests. Please check your connection and try again.</Failed>
      )}
      {!loading && !failed && requests.length === 0 && (
        <Empty>
          {query.trim() || status !== "all" ? "No requests match these filters." : "No requests yet. New proposals from Telegram will appear here."}
        </Empty>
      )}
      {!loading && !failed && requests.length > 0 && <RequestList requests={requests} />}
    </section>
  );
}
