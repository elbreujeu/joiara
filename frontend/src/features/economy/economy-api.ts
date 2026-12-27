import { api } from "../../api/client";
import type { DailyCheckinState } from "../../app/types";

export interface GemProduct {
  productId: string;
  kind: "gems";
  name: string;
  title: string;
  description: string;
  imageUrl: string;
  baseGems: number;
  bonusGems: number;
  totalGems: number;
  gemsAmount: number;
  priceCents: number;
  priceUsd: string;
  priceDisplay: string;
  originalPriceCents: number;
  originalPriceMicro: number;
  priceMicro: number;
  currency: string;
  currencySymbol: string;
  discountPercent: number;
  isFirstPurchaseOffer: boolean;
  isBestValue: boolean;
  sort: number;
  platformProductId: string;
}

export interface GemCatalog {
  items: GemProduct[];
  discountPercent: number;
}

export interface SubscriptionProduct {
  productId: string;
  kind: "subscription";
  name: string;
  title: string;
  description: string;
  tier: "plus" | "ultra";
  billingCycle: "monthly" | "yearly";
  monthlyGemAmount: number;
  priceCents: number;
  priceUsd: string;
  priceDisplay: string;
  originalPriceCents: number;
  discountPercent: number;
  currency: string;
  currencySymbol: string;
  platformProductId: string;
  sort: number;
}

export interface PaymentOrder {
  orderId: string;
  productId: string;
  kind: "gems" | "subscription";
  status: string;
  orderStatus: string;
  payChannel: string;
  amountCents: number;
  currency: string;
  priceDisplay: string;
  checkoutUrl: string;
  isMock: boolean;
  createdAt: string;
  paidAt: string | null;
  clientRequestId: string | null;
}

export interface LedgerItem {
  id: number;
  currency: string;
  delta: number;
  reason: string;
  createdAt: string;
  expiresAt: string | null;
}

export interface ClaimCheckinResult {
  success: boolean;
  dailyCheckin: DailyCheckinState;
  gems: number;
  redGems: number;
  blueGems: number;
}

export interface ClaimTaskResult {
  taskId: string;
  status: string;
  granted: boolean;
  rewardSapphire: number;
  blueExpireDays: number;
}

export function getGemProducts() {
  return api.get<GemCatalog>("/payment/products");
}

export function getSubscriptionProducts() {
  return api.get<{ items: SubscriptionProduct[] }>("/payment/subscription/products");
}

export function createOrder(
  productId: string,
  clientRequestId: string,
  options: { returnUrl?: string; failUrl?: string; countryCode?: string } = {},
) {
  return api.post<PaymentOrder>("/payment/orders", {
    productId,
    clientRequestId,
    returnUrl: options.returnUrl ?? "",
    failUrl: options.failUrl ?? "",
    countryCode: options.countryCode ?? "",
  });
}

export function getOrder(orderId: string) {
  return api.get<PaymentOrder>(`/payment/orders/${encodeURIComponent(orderId)}`);
}

export function mockCompleteOrder(orderId: string) {
  return api.post<PaymentOrder>(
    `/payment/orders/${encodeURIComponent(orderId)}/mock-complete`,
  );
}

export function getWalletLedger() {
  return api.get<{ items: LedgerItem[] }>("/wallet/ledger");
}

export function claimCheckin() {
  return api.post<ClaimCheckinResult>("/me/checkin/claim");
}

export function claimDailyTask(taskId: string) {
  return api.post<ClaimTaskResult>(`/me/tasks/${encodeURIComponent(taskId)}/claim`);
}

export function pendingOrderStorageKey(): string {
  return "joiara.pendingOrder";
}

export function savePendingOrder(orderId: string): void {
  try {
    localStorage.setItem(pendingOrderStorageKey(), orderId);
  } catch {
    // ignore
  }
}

export function clearPendingOrder(): void {
  try {
    localStorage.removeItem(pendingOrderStorageKey());
  } catch {
    // ignore
  }
}

export function readPendingOrder(): string | null {
  try {
    return localStorage.getItem(pendingOrderStorageKey());
  } catch {
    return null;
  }
}
