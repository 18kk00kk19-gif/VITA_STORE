
const API_URL =
  import.meta.env.VITE_API_URL || "http://127.0.0.1:8000/api/v1";

const TOKEN_KEY = "vita_admin_access_token";

// ================================
// АВТОРИЗАЦИЯ
// ================================

export const authStorage = {
  get(): string | null {
    return sessionStorage.getItem(TOKEN_KEY);
  },

  set(token: string): void {
    sessionStorage.setItem(TOKEN_KEY, token);
  },

  clear(): void {
    sessionStorage.removeItem(TOKEN_KEY);
  },
};

// ================================
// ТИПЫ ДАННЫХ
// ================================

export interface Admin {
  id: number;
  username: string;
  role: string;
  is_active: boolean;
}

export interface Category {
  id: number;
  name: string;
  slug: string;
  description: string | null;
  is_active?: boolean;
}

export interface CategoryCreate {
  name: string;
  slug: string;
  description: string | null;
}

export interface CategoryUpdate {
  name?: string;
  slug?: string;
  description?: string | null;
  is_active?: boolean;
}

export interface Brand {
  id: number;
  name: string;
  country: string | null;
  website: string | null;
  is_active: boolean;
}

export interface BrandCreate {
  name: string;
  country: string | null;
  website: string | null;
}

export interface BrandUpdate {
  name?: string;
  country?: string | null;
  website?: string | null;
  is_active?: boolean;
}

export interface Product {
  id: number;
  name: string;
  slug: string;
  sku: string | null;
  description: string | null;
  price: string | number;
  currency: string;
  image_url: string | null;
  category_id: number | null;
  brand_id: number | null;
  is_active: boolean;
  documents_verified: boolean;
  sizes: string[];
  // null — учёт остатка выключен
  stock: number | null;
  vk_id: number | null;
  vk_status: "off" | "pending" | "synced" | "error";
  vk_error: string | null;
}

export interface ProductCreate {
  name: string;
  slug: string;
  sku: string | null;
  description: string | null;
  price: number;
  currency: string;
  image_url: string | null;
  category_id: number | null;
  brand_id: number | null;
  sizes: string[];
  stock?: number | null;
}

export interface ProductUpdate {
  name?: string;
  slug?: string;
  sku?: string | null;
  description?: string | null;
  price?: number;
  currency?: string;
  image_url?: string | null;
  category_id?: number | null;
  brand_id?: number | null;
  is_active?: boolean;
  documents_verified?: boolean;
  sizes?: string[];
  stock?: number | null;
}

export interface VkStatus {
  enabled: boolean;
  import_ready: boolean;
  push_ready: boolean;
  missing: string[];
}

export interface VkImportResult {
  created: number;
  linked: number;
  skipped: number;
  failed: number;
}

// ================================
// ОБЩИЙ HTTP-ЗАПРОС
// ================================

class ApiError extends Error {
  constructor(
    message: string,
    readonly status: number
  ) {
    super(message);
  }
}

async function request<T>(
  path: string,
  options: RequestInit = {},
  authenticated = true
): Promise<T> {
  const headers = new Headers(options.headers);

  // Для файлов (FormData) браузер сам ставит заголовок с границей частей.
  if (typeof options.body === "string") {
    headers.set("Content-Type", "application/json");
  }

  const token = authStorage.get();

  if (authenticated && token) {
    headers.set("Authorization", `Bearer ${token}`);
  }

  let response: Response;

  try {
    response = await fetch(`${API_URL}${path}`, {
      ...options,
      headers,
    });
  } catch {
    throw new Error(
      "Не удалось подключиться к серверу. Проверьте работу Backend."
    );
  }

  if (response.status === 401 && authenticated) {
    authStorage.clear();
    window.dispatchEvent(new Event("vita:unauthorized"));
  }

  if (!response.ok) {
    let message =
      response.status === 413
        ? "Файл слишком большой для сервера"
        : `Ошибка сервера: ${response.status}`;

    try {
      const data = await response.json();

      if (typeof data.detail === "string") {
        message = data.detail;
      } else if (Array.isArray(data.detail)) {
        message = data.detail
          .map((item: { msg?: string }) => item.msg || "Ошибка данных")
          .join("; ");
      }
    } catch {
      // Ответ сервера не содержит JSON
    }

    throw new ApiError(message, response.status);
  }

  if (response.status === 204) {
    return undefined as T;
  }

  if (!response.headers.get("Content-Type")?.includes("json")) {
    return response.blob() as Promise<T>;
  }

  return response.json() as Promise<T>;
}

// ================================
// АВТОРИЗАЦИЯ
// ================================

export async function login(
  username: string,
  password: string
): Promise<void> {
  const data = await request<{
    access_token: string;
    token_type: string;
  }>(
    "/auth/login",
    {
      method: "POST",
      body: JSON.stringify({ username, password }),
    },
    false
  );

  authStorage.set(data.access_token);
}

export function getMe(): Promise<Admin> {
  return request<Admin>("/auth/me");
}

export function logout(): void {
  authStorage.clear();
}

// ================================
// КАТЕГОРИИ
// ================================

// Активные категории для публичного каталога
export function getCategories(): Promise<Category[]> {
  return request<Category[]>("/categories", {}, false);
}

// Все категории для администратора
export function getAllCategories(): Promise<Category[]> {
  return request<Category[]>("/categories/admin/all");
}

// Создание категории
export function createCategory(
  data: CategoryCreate
): Promise<Category> {
  return request<Category>("/categories", {
    method: "POST",
    body: JSON.stringify(data),
  });
}

// Редактирование категории
export function updateCategory(
  id: number,
  data: CategoryUpdate
): Promise<Category> {
  return request<Category>(`/categories/${id}`, {
    method: "PUT",
    body: JSON.stringify(data),
  });
}

// Деактивация категории
export function deactivateCategory(
  id: number
): Promise<{ status: string; message: string; category_id: number }> {
  return request(`/categories/${id}`, {
    method: "DELETE",
  });
}

// ================================
// БРЕНДЫ
// ================================

// Активные бренды для публичного каталога
export function getBrands(): Promise<Brand[]> {
  return request<Brand[]>("/brands", {}, false);
}

// Все бренды для администратора
export function getAllBrands(): Promise<Brand[]> {
  return request<Brand[]>("/brands/admin/all");
}

// Создание бренда
export function createBrand(data: BrandCreate): Promise<Brand> {
  return request<Brand>("/brands", {
    method: "POST",
    body: JSON.stringify(data),
  });
}

// Редактирование бренда
export function updateBrand(
  id: number,
  data: BrandUpdate
): Promise<Brand> {
  return request<Brand>(`/brands/${id}`, {
    method: "PUT",
    body: JSON.stringify(data),
  });
}

// Деактивация бренда
export function deactivateBrand(
  id: number
): Promise<{ status: string; message: string; brand_id: number }> {
  return request(`/brands/${id}`, {
    method: "DELETE",
  });
}

// ================================
// ТОВАРЫ
// ================================

// Полный список товаров для администратора
export function getProducts(): Promise<Product[]> {
  return request<Product[]>("/products/admin/all");
}

// Публичный каталог
export function getPublicProducts(): Promise<Product[]> {
  return request<Product[]>("/products", {}, false);
}

// Создание товара
export function createProduct(
  data: ProductCreate
): Promise<Product> {
  return request<Product>("/products", {
    method: "POST",
    body: JSON.stringify(data),
  });
}

// Изменение товара
export function updateProduct(
  id: number,
  data: ProductUpdate
): Promise<Product> {
  return request<Product>(`/products/${id}`, {
    method: "PUT",
    body: JSON.stringify(data),
  });
}

// Деактивация товара
export function deactivateProduct(
  id: number
): Promise<{ status: string; message: string; product_id: number }> {
  return request(`/products/${id}`, {
    method: "DELETE",
  });
}

// Фото товара файлом: сервер сохраняет его и возвращает ссылку
export function uploadProductPhoto(photo: Blob): Promise<{ url: string }> {
  const body = new FormData();
  body.append("file", photo, "photo.jpg");
  return request("/uploads/images", { method: "POST", body });
}

export interface ProductImportResult {
  created: number;
  updated: number;
  unchanged: number;
  new_categories: string[];
  new_brands: string[];
  errors: { row: number; message: string }[];
}

// Импорт из Excel. dryRun — только проверить файл, ничего не меняя
export function importProducts(file: File, dryRun: boolean): Promise<ProductImportResult> {
  const body = new FormData();
  body.append("file", file);
  return request(`/products/import?dry_run=${dryRun}`, { method: "POST", body });
}

export function downloadImportTemplate(): Promise<void> {
  return downloadFile("/products/import/template", "vita-store-products.xlsx");
}

// Весь каталог в формате импорта: можно поправить в Excel и загрузить обратно
export function downloadCatalog(): Promise<void> {
  return downloadFile("/products/export", "vita-store-catalog.xlsx");
}

// Публикация или скрытие сразу нескольких товаров
export function bulkProducts(
  ids: number[],
  action: "publish" | "hide"
): Promise<{ changed: number }> {
  return request("/products/bulk", { method: "POST", body: JSON.stringify({ ids, action }) });
}

async function downloadFile(path: string, filename: string): Promise<void> {
  const blob = await request<Blob>(path);
  const link = document.createElement("a");
  link.href = URL.createObjectURL(blob);
  link.download = filename;
  link.click();
  window.setTimeout(() => URL.revokeObjectURL(link.href), 10_000);
}

// ================================
// НАСТРОЙКИ
// ================================

export function changePassword(current: string, next: string): Promise<void> {
  return request("/auth/change-password", {
    method: "POST",
    body: JSON.stringify({ current_password: current, new_password: next }),
  });
}

// Реквизиты, которые видят покупатели в ботах и Mini App
export async function getPaymentText(): Promise<string> {
  return (await request<{ text: string }>("/settings/payment")).text;
}

export async function savePaymentText(text: string): Promise<string> {
  const saved = await request<{ text: string }>("/settings/payment", {
    method: "PUT",
    body: JSON.stringify({ text }),
  });
  return saved.text;
}

// QR-код СБП, который показывают боты. null — ещё не загружен
export async function getPaymentQr(): Promise<Blob | null> {
  try {
    return await request<Blob>("/settings/qr");
  } catch (e) {
    if (e instanceof ApiError && e.status === 404) return null;
    throw e;
  }
}

export function uploadPaymentQr(file: File): Promise<void> {
  const body = new FormData();
  body.append("file", file);
  return request("/settings/qr", { method: "POST", body });
}

export function deletePaymentQr(): Promise<void> {
  return request("/settings/qr", { method: "DELETE" });
}

// ================================
// КЛИЕНТЫ
// ================================

export interface Customer {
  key: string;
  name: string;
  phone: string;
  telegram_user_id: number | null;
  telegram_username: string | null;
  vk_user_id: number | null;
  orders_count: number;
  total_spent: string | number;
  last_order_id: number;
  last_order_at: string | null;
}

export function getCustomers(): Promise<Customer[]> {
  return request<Customer[]>("/orders/customers");
}

// ================================
// ЗАКАЗЫ
// ================================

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
  unit_price: string | number;
  quantity: number;
  line_total: string | number;
}

export interface Order {
  id: number;
  source: string;
  customer_name: string;
  phone: string;
  city: string;
  address: string | null;
  comment: string | null;
  telegram_user_id: number | null;
  telegram_username: string | null;
  vk_user_id: number | null;
  // "upload" — чек загружен из Mini App и открывается в админке
  payment_proof: string | null;
  tracking_number: string | null;
  delivery_method: string;
  payment_method: string;
  status: OrderStatus;
  total_amount: string | number;
  currency: string;
  created_at: string | null;
  items: OrderItem[];
}

export interface OrderStats {
  total_orders: number;
  by_status: Record<string, number>;
  revenue: string | number;
  pending_count: number;
}

export function getOrders(params: {
  status?: OrderStatus | "";
  q?: string;
  limit?: number;
  offset?: number;
} = {}): Promise<Order[]> {
  const query = new URLSearchParams();

  if (params.status) query.set("status", params.status);
  if (params.q && params.q.trim()) query.set("q", params.q.trim());
  query.set("limit", String(params.limit ?? 50));
  query.set("offset", String(params.offset ?? 0));

  return request<Order[]>(`/orders?${query.toString()}`);
}

export function getOrderStats(): Promise<OrderStats> {
  return request<OrderStats>("/orders/stats");
}

export function updateOrderStatus(
  id: number,
  status: OrderStatus,
  trackingNumber?: string
): Promise<Order> {
  return request<Order>(`/orders/${id}/status`, {
    method: "PATCH",
    body: JSON.stringify({ status, tracking_number: trackingNumber || null }),
  });
}

export function updateTracking(id: number, trackingNumber: string): Promise<Order> {
  return request<Order>(`/orders/${id}/tracking`, {
    method: "PUT",
    body: JSON.stringify({ tracking_number: trackingNumber || null }),
  });
}

export function getReceipt(id: number): Promise<Blob> {
  return request<Blob>(`/orders/${id}/receipt`);
}

// ================================
// ВК МАРКЕТ
// ================================

export function getVkStatus(): Promise<VkStatus> {
  return request<VkStatus>("/vk/status");
}

export function importFromVk(): Promise<VkImportResult> {
  return request<VkImportResult>("/vk/import", { method: "POST" });
}

export function resyncProductVk(id: number): Promise<Product> {
  return request<Product>(`/products/${id}/vk-sync`, { method: "POST" });
}
