import { newClientRequestId } from "../chat/chat-api";
import { confirmDialog } from "../../ui/modal";
import { ApiError } from "../../api/client";
import {
  clearPendingOrder,
  createOrder,
  getOrder,
  mockCompleteOrder,
  savePendingOrder,
  type PaymentOrder,
} from "./economy-api";

export interface PurchaseTarget {
  productId: string;
  title: string;
  priceDisplay: string;
}

export type PurchaseResult =
  | { status: "delivered"; order: PaymentOrder }
  | { status: "redirecting" }
  | { status: "cancelled" };

export async function purchaseProduct(
  product: PurchaseTarget,
  returnPath: string,
): Promise<PurchaseResult> {
  const base = window.location.origin;
  const order = await createOrder(product.productId, newClientRequestId(), {
    returnUrl: `${base}${returnPath}`,
    failUrl: `${base}${returnPath}?pay=fail`,
  });
  if (!order.isMock && order.checkoutUrl) {
    savePendingOrder(order.orderId);
    window.location.assign(order.checkoutUrl);
    return { status: "redirecting" };
  }
  const ok = await confirmDialog({
    title: "Complete demo purchase?",
    message: `Simulate paying ${product.priceDisplay} for ${product.title}? Stripe keys are not configured, so this uses dev mock payments.`,
    confirmText: "Pay now",
  });
  if (!ok) return { status: "cancelled" };
  const delivered = await mockCompleteOrder(order.orderId);
  clearPendingOrder();
  return { status: "delivered", order: delivered };
}

export function isTerminalStatus(status: string): boolean {
  return ["delivered", "failed", "closed", "refunded"].includes(status);
}

export async function pollOrder(
  orderId: string,
  options: { attempts?: number; intervalMs?: number } = {},
): Promise<PaymentOrder> {
  const attempts = options.attempts ?? 20;
  const intervalMs = options.intervalMs ?? 1200;
  let order = await getOrder(orderId);
  for (let i = 0; i < attempts && !isTerminalStatus(order.status); i += 1) {
    await new Promise((resolve) => window.setTimeout(resolve, intervalMs));
    order = await getOrder(orderId);
  }
  return order;
}

export function paymentErrorMessage(error: unknown): string {
  if (error instanceof ApiError) {
    if (error.code === "network_error") return "Network error during payment. Please try again.";
    return error.message;
  }
  if (error instanceof Error) return error.message;
  return "Payment failed. Please try again.";
}
