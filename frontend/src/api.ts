import type { Analytics, Filters, RecordPage, Session } from "./types";

async function fail(response: Response): Promise<never> {
  let detail = response.statusText;
  try {
    const body = await response.json();
    if (typeof body.detail === "string") detail = body.detail;
  } catch {
    detail = response.statusText;
  }
  throw new Error(detail || "Request failed");
}

export async function getRecords(filters: Filters, page: number, sort: string, direction: string): Promise<RecordPage> {
  const params = new URLSearchParams({
    status: filters.status,
    currency: filters.currency,
    rule: filters.rule,
    payment: filters.payment,
    q: filters.q,
    sort,
    direction,
    page: String(page),
    page_size: "8",
  });
  const response = await fetch(`/api/records?${params}`);
  if (!response.ok) await fail(response);
  return response.json();
}

export async function getAnalytics(filters: Filters): Promise<Analytics> {
  const params = new URLSearchParams({
    status: filters.status,
    currency: filters.currency,
    rule: filters.rule,
    payment: filters.payment,
    q: filters.q,
  });
  const response = await fetch(`/api/analytics?${params}`);
  if (!response.ok) await fail(response);
  return response.json();
}

export async function uploadCsv(file: File): Promise<{ loaded: number }> {
  const body = new FormData();
  body.append("file", file);
  const response = await fetch("/api/datasets/upload", { method: "POST", body });
  if (!response.ok) await fail(response);
  return response.json();
}

export async function resetDataset(): Promise<{ loaded: number }> {
  const response = await fetch("/api/datasets/reset", { method: "POST" });
  if (!response.ok) await fail(response);
  return response.json();
}

export async function listSessions(): Promise<Session[]> {
  const response = await fetch("/api/sessions");
  if (!response.ok) await fail(response);
  const body = await response.json();
  return body.sessions;
}

export async function createSession(): Promise<Session> {
  const response = await fetch("/api/sessions", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ title: "New chat" }),
  });
  if (!response.ok) await fail(response);
  return response.json();
}

export async function getMessages(sessionId: string) {
  const response = await fetch(`/api/sessions/${sessionId}/messages`);
  if (!response.ok) await fail(response);
  return response.json() as Promise<{ messages: { id: string; role: "user" | "assistant"; content: string; payload: { blocks?: unknown[]; agent?: string } }[] }>;
}

export async function decideProposal(id: string, action: "approve" | "reject") {
  const response = await fetch(`/api/proposals/${id}/${action}`, { method: "POST" });
  if (!response.ok) await fail(response);
  return response.json();
}
