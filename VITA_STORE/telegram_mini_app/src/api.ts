import WebApp from "@twa-dev/sdk";

const API_URL =
  import.meta.env.VITE_API_URL ||
  "http://127.0.0.1:8000/api/v1";

export interface Category {
  id: number;
  name: string;
  slug: string;
  description: string | null;
  is_active: boolean;
}

export interface Brand {
  id: number;
  name: string;
  country: string | null;
  website: string | null;
  is_active: boolean;
}

export interface Product {
  id: number;
  name: string;
  slug: string;
  sku: string | null;
  description: string | null;
  price: number | string;
  currency: string;
  image_url: string | null;
  category_id: number | null;
  brand_id: number | null;
  is_active: boolean;
  documents_verified: boolean;
  sizes: string[];
  // null — остаток не ограничен
  stock: number | null;
}

export interface TelegramUser {
  telegram_id: number;
  first_name: string | null;
  last_name: string | null;
  username: string | null;
  language_code: string | null;
}

export type OrderStatus =
  | "pending"
  | "confirmed"
  | "shipped"
  | "delivered"
  | "cancelled";

export interface OrderItem {
  product_id: number;
  product_name: string;
  size: string | null;
  unit_price: number | string;
  quantity: number;
  line_total: number | string;
}

export interface Order {
  id: number;
  customer_name: string;
  phone: string;
  city: string;
  address: string | null;
  comment: string | null;
  delivery_method: string;
  payment_method: string;
  status: OrderStatus;
  tracking_number: string | null;
  // Не пусто, если чек об оплате уже приложен
  payment_proof: string | null;
  total_amount: number | string;
  currency: string;
  created_at: string | null;
  items: OrderItem[];
}

export interface PaymentInfo {
  text: string;
  has_qr: boolean;
}

export interface OrderPayload {
  customer_name: string;
  phone: string;
  city: string;
  delivery_method: "courier" | "pickup" | "post";
  payment_method: "online" | "transfer";
  address: string | null;
  comment: string | null;
  items: { product_id: number; quantity: number; size: string | null }[];
}

interface RequestOptions {
  method?: string;
  body?: unknown;
  headers?: Record<string, string>;
}

async function errorMessage(response: Response): Promise<string> {
  if (response.status === 401) {
    return "Не удалось подтвердить авторизацию Telegram. Перезапустите Mini App.";
  }

  if (response.status === 503) {
    return "Авторизация Telegram пока не настроена на сервере.";
  }

  let detail: unknown = null;

  try {
    detail = (await response.json()).detail;
  } catch {
    // ответ без JSON
  }

  if (typeof detail === "string") {
    return detail;
  }

  if (Array.isArray(detail)) {
    const messages = detail
      .map((item) =>
        typeof item?.msg === "string"
          ? item.msg.replace(/^Value error, /, "")
          : ""
      )
      .filter(Boolean);

    if (messages.length > 0) {
      return messages.join("; ");
    }
  }

  return `Ошибка сервера: ${response.status}`;
}

async function request<T>(
  path: string,
  options: RequestOptions = {}
): Promise<T> {
  const telegramInitData =
    (window as any).Telegram?.WebApp?.initData || "";
  const initData = telegramInitData || WebApp.initData || "";

  if (!initData) {
    throw new Error(
      "Откройте магазин через Telegram, чтобы авторизоваться."
    );
  }

  let response: Response;
  const isForm = options.body instanceof FormData;

  try {
    response = await fetch(`${API_URL}${path}`, {
      method: options.method ?? "GET",
      headers: {
        // Для формы с файлом заголовок с разделителем ставит сам браузер
        ...(isForm ? {} : { "Content-Type": "application/json" }),
        "X-Telegram-Init-Data": initData,
        ...options.headers,
      },
      body:
        options.body === undefined
          ? undefined
          : isForm
            ? (options.body as FormData)
            : JSON.stringify(options.body),
    });
  } catch {
    throw new Error("Не удалось подключиться к серверу VITA STORE.");
  }

  if (!response.ok) {
    throw new Error(await errorMessage(response));
  }

  return (
    response.headers.get("Content-Type")?.startsWith("image/")
      ? response.blob()
      : response.json()
  ) as Promise<T>;
}

const PAGE_SIZE = 100;

export const telegramApi = {
  getMe(): Promise<TelegramUser> {
    return request<TelegramUser>("/telegram/me");
  },

  // Сервер отдаёт товары страницами (по умолчанию только 30), забираем все.
  async getProducts(): Promise<Product[]> {
    const all: Product[] = [];

    for (let offset = 0; offset < 5000; offset += PAGE_SIZE) {
      const page = await request<Product[]>(
        `/telegram/products?limit=${PAGE_SIZE}&offset=${offset}`
      );

      all.push(...page);

      if (page.length < PAGE_SIZE) {
        break;
      }
    }

    return all;
  },

  getCategories(): Promise<Category[]> {
    return request<Category[]>("/telegram/categories");
  },

  getBrands(): Promise<Brand[]> {
    return request<Brand[]>("/telegram/brands");
  },

  getProduct(id: number): Promise<Product> {
    return request<Product>(`/telegram/products/${id}`);
  },

  createOrder(payload: OrderPayload, idempotencyKey: string): Promise<Order> {
    return request<Order>("/telegram/orders", {
      method: "POST",
      body: payload,
      headers: { "X-Idempotency-Key": idempotencyKey },
    });
  },

  getPayment(): Promise<PaymentInfo> {
    return request<PaymentInfo>("/telegram/payment");
  },

  getPaymentQr(): Promise<Blob> {
    return request<Blob>("/telegram/payment/qr");
  },

  cancelOrder(id: number): Promise<Order> {
    return request<Order>(`/telegram/orders/${id}/cancel`, { method: "POST" });
  },

  uploadReceipt(id: number, file: Blob): Promise<Order> {
    const body = new FormData();
    body.append("file", file, "receipt");
    return request<Order>(`/telegram/orders/${id}/receipt`, { method: "POST", body });
  },

  getMyOrders(): Promise<Order[]> {
    return request<Order[]>("/telegram/orders");
  },
};
