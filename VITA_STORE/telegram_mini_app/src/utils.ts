import WebApp from "@twa-dev/sdk";

import type { OrderStatus } from "./api";

export function formatPrice(price: number | string, currency = "RUB"): string {
  const value = Number(price);

  if (!Number.isFinite(value)) {
    return "Цена не указана";
  }

  return `${value.toLocaleString("ru-RU")} ${currency === "RUB" ? "₽" : currency}`;
}

export const STATUS_LABELS: Record<OrderStatus, string> = {
  pending: "Ожидает подтверждения",
  confirmed: "Подтверждён",
  shipped: "Отправлен",
  delivered: "Доставлен",
  cancelled: "Отменён",
};

export const DELIVERY_LABELS: Record<string, string> = {
  courier: "Курьер",
  pickup: "Самовывоз",
  post: "Почта",
};

export function formatDate(value: string | null): string {
  if (!value) return "";

  const date = new Date(value);

  if (Number.isNaN(date.getTime())) return "";

  return date.toLocaleString("ru-RU", {
    day: "2-digit",
    month: "long",
    hour: "2-digit",
    minute: "2-digit",
  });
}

export function haptic(kind: "light" | "success" | "error" = "light"): void {
  try {
    const feedback = WebApp.HapticFeedback;

    if (!feedback) return;

    if (kind === "light") {
      feedback.impactOccurred("light");
    } else {
      feedback.notificationOccurred(kind);
    }
  } catch {
    // вибрация необязательна
  }
}
