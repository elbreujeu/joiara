import { api } from "../../api/client";

export interface InvitationDetail {
  status: string;
  countdownSeconds: number;
  inviteCard: {
    invitationCode: string;
    inviterRewardGems: number;
    todayRewardedCount: number;
    todayRewardLimit: number;
  };
  redeemCard: { status: string; rewardGems: number };
  redeemedInvitationCode: string | null;
}

export interface RedeemResult {
  receivedGems: number;
  redGemsBalanceAfter: number;
  inviterRewarded: boolean;
}

export interface NotificationSummary {
  unreadCount: number;
  latest: {
    title: string;
    summary: string;
    publishTime: string;
    notificationType: string;
  } | null;
}

export interface NotificationItem {
  recipientId: number;
  notificationType: string;
  title: string;
  summary: string;
  publishTime: string;
  isRead: boolean;
}

export interface NotificationListPage {
  items: NotificationItem[];
  total: number;
  nextCursor: string;
  hasMore: boolean;
}

export interface NotificationDetail {
  recipientId: number;
  notificationType: string;
  title: string;
  contentMarkdown: string;
  imageUrl: string;
  publishTime: string;
  isRead: boolean;
  cta: { type?: string; text?: string; target?: string; params?: Record<string, unknown> } | null;
}

export interface SurveyQuestion {
  id: string;
  type: string;
  style: string;
  title: string;
  subtitle: string;
  options: Array<{ id: string; text: string }>;
}

export interface SurveyTail {
  title: string;
  description: string;
  primary: { text: string; action: string };
  secondary?: { text: string; action: string };
}

export interface SurveyCheckResponse {
  show: boolean;
  surveyId?: number;
  surveyKey?: string;
  invite?: { title: string; description: string; acceptText: string; declineText: string };
  survey?: {
    questions: SurveyQuestion[];
    navigation: { nextText: string; submitText: string };
  };
}

export interface MemoryReel {
  memoryReelId: number;
  chatId: number;
  milestoneRound: number;
  status: string;
  title: string;
  script: string;
  coverUrl: string;
  videoUrl: string;
  characterName: string;
  characterImage: string;
  isPlaceholder: boolean;
  publishedTime: string;
  createdAt: string;
  updatedAt: string;
  state?: { status: string; placeholder?: boolean };
  memoryReelFreeRemaining?: number;
  memoryReelFreeTotal?: number;
}

export function getInvitationDetail() {
  return api.get<InvitationDetail>("/invitations");
}

export function redeemInvitation(invitationCode: string) {
  return api.post<RedeemResult>("/invitations/redeem", { invitationCode });
}

export function getNotificationSummary() {
  return api.get<NotificationSummary>("/notifications/summary");
}

export function listNotifications(cursor = "", limit = 20) {
  const params = new URLSearchParams({ limit: String(limit) });
  if (cursor) params.set("cursor", cursor);
  return api.get<NotificationListPage>(`/notifications?${params.toString()}`);
}

export function readNotification(recipientId: number) {
  return api.post<NotificationDetail>(`/notifications/${recipientId}/read`);
}

export function updateNotificationPreference(category: string, enabled: boolean) {
  return api.patch<{ category: string; enabled: boolean }>("/notifications/preferences", {
    category,
    enabled,
  });
}

export function subscribePush(payload: { endpoint: string; p256dh: string; auth: string }) {
  return api.post<{ subscribed: boolean }>("/notifications/push/subscribe", payload);
}

export function unsubscribePush(endpoint: string) {
  return api.delete<{ unsubscribed: boolean }>("/notifications/push/subscribe", {
    json: { endpoint },
  });
}

export function surveyCheck() {
  return api.post<SurveyCheckResponse>("/surveys/check", {});
}

export function surveySubmit(
  surveyId: number,
  answers: Array<{ questionId: string; answerId: string }>,
) {
  return api.post<{ submitted: boolean; tail: SurveyTail | null }>(
    `/surveys/${surveyId}/submit`,
    { answers },
  );
}

export function surveyAction(surveyId: number, action: string) {
  return api.post<{ recorded: boolean }>(`/surveys/${surveyId}/action`, { action });
}

export function uploadFeedbackImage(file: File) {
  const form = new FormData();
  form.append("file", file, file.name || "screenshot.jpg");
  return api.post<{ imageUrl: string }>("/uploads/image", undefined, { body: form });
}

export function submitFeedback(description: string, screenshotUrls: string[]) {
  return api.post<{ feedbackId: string }>("/feedback", { description, screenshotUrls });
}

export function listMemoryReels(chatId: number, cursor = "", limit = 20) {
  const params = new URLSearchParams({ limit: String(limit) });
  if (cursor) params.set("cursor", cursor);
  return api.get<{ memoryReels: MemoryReel[]; nextCursor: string; hasMore: boolean }>(
    `/chats/${chatId}/memory-reels?${params.toString()}`,
  );
}

export function getMemoryReel(reelId: number) {
  return api.get<MemoryReel>(`/memory-reels/${reelId}`);
}

export function unlockMemoryReel(reelId: number) {
  return api.post<Record<string, unknown>>(`/memory-reels/${reelId}/unlock`);
}

export function retryMemoryReel(reelId: number) {
  return api.post<Record<string, unknown>>(`/memory-reels/${reelId}/retry`);
}
