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

const MAX_SIDE = 1600;
const TARGET_BYTES = 900 * 1024;

// Снимок чека с телефона весит несколько МБ: уменьшаем его до отправки. PDF отправляем как есть.
export async function preparePhoto(file: File): Promise<Blob> {
  if (file.type === "application/pdf") {
    if (file.size > TARGET_BYTES) {
      throw new Error("PDF больше 900 КБ. Пришлите скриншот чека");
    }
    return file;
  }

  let bitmap: ImageBitmap;

  try {
    bitmap = await createImageBitmap(file, { imageOrientation: "from-image" });
  } catch {
    throw new Error("Не удалось открыть файл. Подойдут фото, скриншот или PDF");
  }

  const scale = Math.min(1, MAX_SIDE / Math.max(bitmap.width, bitmap.height));
  const canvas = document.createElement("canvas");
  canvas.width = Math.max(1, Math.round(bitmap.width * scale));
  canvas.height = Math.max(1, Math.round(bitmap.height * scale));

  const context = canvas.getContext("2d");
  if (!context) throw new Error("Не удалось обработать фото");

  context.fillStyle = "#fff";
  context.fillRect(0, 0, canvas.width, canvas.height);
  context.drawImage(bitmap, 0, 0, canvas.width, canvas.height);
  bitmap.close();

  for (const quality of [0.88, 0.7, 0.5]) {
    const blob = await new Promise<Blob | null>((resolve) =>
      canvas.toBlob(resolve, "image/jpeg", quality)
    );
    if (blob && (blob.size <= TARGET_BYTES || quality === 0.5)) return blob;
  }

  throw new Error("Не удалось обработать фото");
}
