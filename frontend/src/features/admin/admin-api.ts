import { apiFetch, ApiError } from "../../api/client";

const TOKEN_KEY = "joiara.adminToken";

export function getAdminToken(): string {
  try {
    return localStorage.getItem(TOKEN_KEY) ?? "";
  } catch {
    return "";
  }
}

export function setAdminToken(token: string): void {
  try {
    if (token) localStorage.setItem(TOKEN_KEY, token);
    else localStorage.removeItem(TOKEN_KEY);
  } catch {
    // ignore
  }
}

async function adminFetch<T>(path: string, options: Parameters<typeof apiFetch>[1] = {}): Promise<T> {
  const token = getAdminToken();
  const headers = new Headers(options.headers);
  headers.set("X-Admin-Token", token);
  return apiFetch<T>(path, { ...options, headers });
}

export interface AdminOverview {
  users: number;
  deletedUsers: number;
  characters: number;
  chats: number;
  messages: number;
  llmRequests: number;
  llmErrors: number;
  orders: number;
  deliveredOrders: number;
  feedback: number;
  openReports: number;
  notifications: number;
}

export interface AdminUser {
  uid: number;
  email: string;
  name: string;
  role: string;
  loginProvider: string;
  profileSetupRequired: boolean;
  emailVerified: boolean;
  deletedAt: string | null;
  createdAt: string;
  updatedAt: string;
}

export interface AdminAuditEvent {
  id: number;
  user_id: number | null;
  session_id: number | null;
  event_type: string;
  ip: string;
  user_agent: string;
  request_id: string;
  method: string;
  path: string;
  status_code: number | null;
  cuid: string;
  local_language: string;
  local_timezone: string;
  metadata: Record<string, unknown>;
  created_at: string;
}

export interface AdminLlmRequest {
  id: number;
  requestId: string;
  userId: number;
  sessionId: number | null;
  chatId: number | null;
  messageId: number | null;
  clientRequestId: string | null;
  kind: string;
  provider: string;
  baseUrl: string;
  model: string;
  status: string;
  httpStatus: number | null;
  errorCode: string | null;
  errorMessage: string | null;
  promptTokens: number | null;
  completionTokens: number | null;
  reasoningTokens: number | null;
  totalTokens: number | null;
  latencyMs: number | null;
  ip: string;
  userAgent: string;
  requestFile: string;
  responseFile: string;
  createdAt: string;
  completedAt: string | null;
}

export interface AdminLlmDetail {
  metadata: AdminLlmRequest;
  request: unknown;
  response: unknown;
}

export interface AdminReport {
  id: number;
  reporter_id: number;
  target_type: string;
  target_id: string;
  reason: string;
  detail: string;
  status: string;
  created_at: string;
}

export interface AdminFeedback {
  id: number;
  userId: number;
  description: string;
  screenshotUrls: string[];
  createdAt: string;
}

export interface AdminConfigItem {
  key: string;
  value: Record<string, unknown>;
  updatedAt: string;
}

export interface AdminNotificationItem {
  notificationId: number;
  title: string;
  body: string;
  category: string;
  publishedAt: string;
  createdAt: string;
  recipientCount: number;
  readCount: number;
}

export function adminOverview() {
  return adminFetch<AdminOverview>("/admin/overview");
}

export function adminUsers() {
  return adminFetch<{ items: AdminUser[] }>("/admin/users");
}

export function adminAuditEvents(limit = 100) {
  return adminFetch<{ items: AdminAuditEvent[] }>(`/admin/audit-events?limit=${limit}`);
}

export function adminLlmRequests(filters: { limit?: number; kind?: string; status?: string } = {}) {
  const params = new URLSearchParams({ limit: String(filters.limit ?? 100) });
  if (filters.kind) params.set("kind", filters.kind);
  if (filters.status) params.set("status", filters.status);
  return adminFetch<{ items: AdminLlmRequest[] }>(`/admin/llm-requests?${params.toString()}`);
}

export function adminLlmRequestDetail(requestId: string) {
  return adminFetch<AdminLlmDetail>(`/admin/llm-requests/${encodeURIComponent(requestId)}`);
}

export function adminReports() {
  return adminFetch<{ items: AdminReport[] }>("/admin/reports");
}

export function adminUpdateReport(reportId: number, status: "open" | "reviewed" | "dismissed") {
  return adminFetch<AdminReport>(`/admin/reports/${reportId}`, {
    method: "PATCH",
    json: { status },
  });
}

export function adminFeedback() {
  return adminFetch<{ items: AdminFeedback[] }>("/admin/feedback");
}

export function adminConfig() {
  return adminFetch<{ items: AdminConfigItem[] }>("/admin/config");
}

export function adminSetConfig(key: string, value: Record<string, unknown>) {
  return adminFetch<{ key: string; value: Record<string, unknown> }>(
    `/admin/config/${encodeURIComponent(key)}`,
    { method: "PUT", json: { value } },
  );
}

export function adminNotifications() {
  return adminFetch<{ items: AdminNotificationItem[] }>("/admin/notifications");
}

export function adminCreateNotification(payload: {
  title: string;
  body: string;
  category: string;
  broadcast: boolean;
}) {
  return adminFetch<{ notificationId: number; recipientCount: number }>("/admin/notifications", {
    method: "POST",
    json: payload,
  });
}

export function isAdminAuthError(error: unknown): boolean {
  return (
    error instanceof ApiError &&
    (error.status === 401 || error.code === "invalid_admin_token")
  );
}
