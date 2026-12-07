export interface CartLine {
  productId: number;
  quantity: number;
  // Выбранный размер; null — у товара размеров нет.
  size: string | null;
}

export const MAX_QUANTITY = 50;

const CART_KEY = "vita_cart_v2";
const PROFILE_KEY = "vita_profile_v1";

export interface SavedProfile {
  name: string;
  phone: string;
  city: string;
  address: string;
}

function readJson(key: string): unknown {
  try {
    const raw = window.localStorage.getItem(key);
    return raw ? JSON.parse(raw) : null;
  } catch {
    return null;
  }
}

function writeJson(key: string, value: unknown): void {
  try {
    window.localStorage.setItem(key, JSON.stringify(value));
  } catch {
    // хранилище недоступно — корзина просто не сохранится между запусками
  }
}

export function clampQuantity(value: number): number {
  if (!Number.isFinite(value)) return 1;
  return Math.max(0, Math.min(MAX_QUANTITY, Math.floor(value)));
}

export function loadCart(): CartLine[] {
  const data = readJson(CART_KEY);

  if (!Array.isArray(data)) return [];

  const lines: CartLine[] = [];

  for (const item of data) {
    const productId = Number(item?.productId);
    const quantity = clampQuantity(Number(item?.quantity));

    const size =
      typeof item?.size === "string" && item.size.trim() ? item.size.trim() : null;

    if (Number.isInteger(productId) && productId > 0 && quantity > 0) {
      lines.push({ productId, quantity, size });
    }
  }

  return lines;
}

export function saveCart(lines: CartLine[]): void {
  writeJson(CART_KEY, lines);
}

export function loadProfile(): SavedProfile {
  const data = readJson(PROFILE_KEY) as Partial<SavedProfile> | null;

  return {
    name: typeof data?.name === "string" ? data.name : "",
    phone: typeof data?.phone === "string" ? data.phone : "",
    city: typeof data?.city === "string" ? data.city : "",
    address: typeof data?.address === "string" ? data.address : "",
  };
}

export function saveProfile(profile: SavedProfile): void {
  writeJson(PROFILE_KEY, profile);
}
