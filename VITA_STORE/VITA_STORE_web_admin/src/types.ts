export type Product = {
  id: number;
  name: string;
  slug: string;
  sku: string;
  description?: string | null;
  price: string | number;
  currency: string;
  image_url?: string | null;
  category_id?: number | null;
  brand_id?: number | null;
};
export interface Admin {
  id: number;
  username: string;
  role: string;
  is_active: boolean;
}

export type Category = { id: number; name: string; slug?: string };
export type Brand = { id: number; name: string; slug?: string };