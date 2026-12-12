
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import type { FormEvent } from "react";

import {
  Activity,
  ArrowUpRight,
  Boxes,
  Building2,
  ClipboardList,
  Download,
  FileSpreadsheet,
  Leaf,
  LayoutDashboard,
  LogOut,
  Package,
  Search,
  Settings,
  ShieldCheck,
  ShoppingBag,
  Tags,
  Users,
  X,
  Plus,
  Pencil,
  Power,
} from "lucide-react";

import {
  authStorage,
  createProduct,
  deactivateProduct,
  getMe,
  getProducts,
  getCategories,
  getBrands,
  getAllCategories,
  getAllBrands,
  getOrderStats,
  getVkStatus,
  importFromVk,
  resyncProductVk,
  bulkProducts,
  downloadCatalog,
  createCategory,
  updateCategory,
  deactivateCategory,
  createBrand,
  updateBrand,
  deactivateBrand,
  login,
  logout,
  updateProduct,
} from "./api";

import type {
  Admin,
  Product,
  Category,
  Brand,
  CategoryCreate,
  CategoryUpdate,
  BrandCreate,
  BrandUpdate,
  OrderStats,
  VkStatus,
} from "./api";

import Customers from "./Customers";
import ExcelImport from "./ExcelImport";
import Inventory from "./Inventory";
import Orders from "./Orders";
import PhotoField from "./PhotoField";
import SettingsPage from "./SettingsPage";
import { StockBadge } from "./StockBadge";

type Page =
  | "overview"
  | "products"
  | "categories"
  | "brands"
  | "orders"
  | "inventory"
  | "customers"
  | "settings";

interface ProductForm {
  name: string;
  slug: string;
  sku: string;
  description: string;
  price: string;
  image_url: string;
  category_id: string;
  brand_id: string;
  is_active: boolean;
  documents_verified: boolean;
  sizes: string;
  stock: string;
}

type ProductFilter = "all" | "published" | "draft" | "hidden" | "nophoto";

const PRODUCT_FILTERS: { value: ProductFilter; label: string }[] = [
  { value: "all", label: "Все" },
  { value: "published", label: "Опубликованы" },
  { value: "draft", label: "Черновики" },
  { value: "hidden", label: "Скрыты" },
  { value: "nophoto", label: "Без фото" },
];

function matchesFilter(product: Product, filter: ProductFilter) {
  const published = product.is_active && product.documents_verified;
  if (filter === "published") return published;
  if (filter === "draft") return !product.documents_verified;
  if (filter === "hidden") return product.documents_verified && !product.is_active;
  if (filter === "nophoto") return !product.image_url;
  return true;
}

interface CategoryForm {
  name: string;
  slug: string;
  description: string;
}

interface BrandForm {
  name: string;
  country: string;
  website: string;
}

const emptyForm: ProductForm = {
  name: "",
  slug: "",
  sku: "",
  description: "",
  price: "",
  image_url: "",
  category_id: "",
  brand_id: "",
  is_active: false,
  documents_verified: false,
  sizes: "",
  stock: "",
};

const emptyCategoryForm: CategoryForm = {
  name: "",
  slug: "",
  description: "",
};

const emptyBrandForm: BrandForm = {
  name: "",
  country: "",
  website: "",
};

const nav = [
  { id: "overview", label: "Обзор", icon: LayoutDashboard },
  { id: "products", label: "Товары", icon: Package },
  { id: "categories", label: "Категории", icon: Tags },
  { id: "brands", label: "Бренды", icon: Building2 },
  { id: "orders", label: "Заказы", icon: ClipboardList },
  { id: "inventory", label: "Склад", icon: Boxes },
  { id: "customers", label: "Клиенты", icon: Users },
  { id: "settings", label: "Настройки", icon: Settings },
] as const;

function money(value: string | number, currency = "RUB") {
  return new Intl.NumberFormat("ru-RU", {
    style: "currency",
    currency,
    maximumFractionDigits: 2,
  }).format(Number(value));
}

function makeSlug(value: string) {
  const transliteration: Record<string, string> = {
    а: "a", б: "b", в: "v", г: "g", д: "d",
    е: "e", ё: "e", ж: "zh", з: "z", и: "i",
    й: "y", к: "k", л: "l", м: "m", н: "n",
    о: "o", п: "p", р: "r", с: "s", т: "t",
    у: "u", ф: "f", х: "h", ц: "ts", ч: "ch",
    ш: "sh", щ: "shch", ы: "y", э: "e", ю: "yu",
    я: "ya",
  };

  return value
    .toLowerCase()
    .split("")
    .map((char) => transliteration[char] ?? char)
    .join("")
    .replace(/[ьъ]/g, "")
    .replace(/[^a-z0-9]+/g, "-")
    .replace(/^-|-$/g, "");
}

export default function App() {
  const [page, setPage] = useState<Page>("overview");

  const [products, setProducts] = useState<Product[]>([]);
  const [categories, setCategories] = useState<Category[]>([]);
  const [brands, setBrands] = useState<Brand[]>([]);
  const [allCategories, setAllCategories] = useState<Category[]>([]);
  const [allBrands, setAllBrands] = useState<Brand[]>([]);
  const [orderStats, setOrderStats] = useState<OrderStats | null>(null);
  const [vkStatus, setVkStatus] = useState<VkStatus | null>(null);
  const [notice, setNotice] = useState("");

  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");

  const [search, setSearch] = useState("");
  const [categorySearch, setCategorySearch] = useState("");
  const [brandSearch, setBrandSearch] = useState("");

  const [admin, setAdmin] = useState<Admin | null>(null);
  const [authLoading, setAuthLoading] = useState(true);

  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [loginLoading, setLoginLoading] = useState(false);

  const [editingId, setEditingId] = useState<number | null>(null);
  const [form, setForm] = useState<ProductForm>(emptyForm);
  const [formVisible, setFormVisible] = useState(false);
  const [saving, setSaving] = useState(false);

  const [categoryFormVisible, setCategoryFormVisible] = useState(false);
  const [editingCategoryId, setEditingCategoryId] = useState<number | null>(null);
  const [categoryForm, setCategoryForm] = useState<CategoryForm>(emptyCategoryForm);

  const [photoUploading, setPhotoUploading] = useState(false);
  const [productFilter, setProductFilter] = useState<ProductFilter>("all");
  const [selected, setSelected] = useState<Set<number>>(new Set());
  const [bulkBusy, setBulkBusy] = useState(false);
  const [initialStock, setInitialStock] = useState("");
  const [newOrders, setNewOrders] = useState(false);
  const lastOrderTotal = useRef<number | null>(null);
  const [excelVisible, setExcelVisible] = useState(false);
  const [refreshKey, setRefreshKey] = useState(0);
  const [ordersQuery, setOrdersQuery] = useState("");

  // Форма и сообщения находятся вверху страницы: прокручиваем к ним, иначе кажется,
  // что кнопка не сработала.
  const [formOpened, setFormOpened] = useState(0);
  const editorRef = useRef<HTMLElement>(null);
  const messagesRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (formOpened) editorRef.current?.scrollIntoView({ block: "start" });
  }, [formOpened]);

  useEffect(() => {
    if (error || notice) {
      messagesRef.current?.scrollIntoView({ block: "center" });
    }
  }, [error, notice]);

  const [brandFormVisible, setBrandFormVisible] = useState(false);
  const [editingBrandId, setEditingBrandId] = useState<number | null>(null);
  const [brandForm, setBrandForm] = useState<BrandForm>(emptyBrandForm);

  const applyOrderStats = useCallback((stats: OrderStats) => {
    if (lastOrderTotal.current !== null && stats.total_orders > lastOrderTotal.current) {
      setNewOrders(true);
    }
    lastOrderTotal.current = stats.total_orders;
    setOrderStats(stats);
  }, []);

  async function loadData() {
    setLoading(true);
    setError("");

    try {
      const results = await Promise.allSettled([
        getProducts(),
        getCategories(),
        getBrands(),
        getAllCategories(),
        getAllBrands(),
        getOrderStats(),
      ]);

      if (results[5].status === "fulfilled") {
        applyOrderStats(results[5].value);
      } else {
        setOrderStats(null);
      }

      getVkStatus()
        .then(setVkStatus)
        .catch(() => setVkStatus(null));

      if (results[0].status === "rejected") {
        throw results[0].reason;
      }

      setProducts(results[0].value);

      if (results[1].status === "fulfilled") {
        setCategories(results[1].value);
      } else {
        setCategories([]);
        console.error("Не удалось загрузить активные категории:", results[1].reason);
      }

      if (results[2].status === "fulfilled") {
        setBrands(results[2].value);
      } else {
        setBrands([]);
        console.error("Не удалось загрузить активные бренды:", results[2].reason);
      }

      if (results[3].status === "fulfilled") {
        setAllCategories(results[3].value);
      } else {
        setAllCategories([]);
        console.error("Не удалось загрузить все категории:", results[3].reason);
      }

      if (results[4].status === "fulfilled") {
        setAllBrands(results[4].value);
      } else {
        setAllBrands([]);
        console.error("Не удалось загрузить все бренды:", results[4].reason);
      }
    } catch (e) {
      setError(
        e instanceof Error ? e.message : "Не удалось загрузить данные"
      );
    } finally {
      setLoading(false);
    }
  }

  // Раз в минуту проверяем, не пришли ли новые заказы, чтобы не обновлять страницу вручную.
  useEffect(() => {
    if (!admin) return;

    const timer = window.setInterval(() => {
      if (document.hidden) return;
      getOrderStats()
        .then(applyOrderStats)
        .catch(() => undefined); // следующая попытка через минуту
    }, 60_000);

    return () => window.clearInterval(timer);
  }, [admin, applyOrderStats]);

  // Заказы и клиенты загружаются в своих разделах, поэтому обновляем и их.
  function handleRefresh() {
    setNotice("");
    setNewOrders(false);
    // Список заказов сейчас обновится сам, отдельно сообщать о новых не нужно.
    if (page === "orders") lastOrderTotal.current = null;
    setRefreshKey((old) => old + 1);
    void loadData();
  }

  function openPage(next: Page, query = "") {
    setOrdersQuery(query);
    setPage(next);
    setSelected(new Set());
    if (next === "orders") setNewOrders(false);
    setError("");
    setNotice("");
  }

  useEffect(() => {
    async function checkAuth() {
      if (!authStorage.get()) {
        setAuthLoading(false);
        return;
      }

      try {
        const currentAdmin = await getMe();
        setAdmin(currentAdmin);
      } catch {
        logout();
        setAdmin(null);
      } finally {
        setAuthLoading(false);
      }
    }

    void checkAuth();

    const handleUnauthorized = () => {
      setAdmin(null);
      setAuthLoading(false);
    };

    window.addEventListener("vita:unauthorized", handleUnauthorized);

    return () => {
      window.removeEventListener("vita:unauthorized", handleUnauthorized);
    };
  }, []);

  useEffect(() => {
    if (admin) {
      void loadData();
    }
  }, [admin]);

  async function handleLogin(event: FormEvent) {
    event.preventDefault();

    setLoginLoading(true);
    setError("");

    try {
      await login(username, password);
      const currentAdmin = await getMe();
      setAdmin(currentAdmin);
      setPassword("");
    } catch (e) {
      setError(e instanceof Error ? e.message : "Ошибка авторизации");
    } finally {
      setLoginLoading(false);
    }
  }

  function handleLogout() {
    logout();
    setAdmin(null);
    setProducts([]);
    setCategories([]);
    setBrands([]);
    setAllCategories([]);
    setAllBrands([]);
    setOrderStats(null);
    setVkStatus(null);
    setNotice("");
    setPage("overview");
  }

  // ------------------------------
  // ТОВАРЫ
  // ------------------------------

  function openCreateForm() {
    setEditingId(null);
    setForm(emptyForm);
    setInitialStock("");
    setExcelVisible(false);
    setFormVisible(true);
    setFormOpened((old) => old + 1);
    setError("");
  }

  function openEditForm(product: Product) {
    setEditingId(product.id);

    setForm({
      name: product.name,
      slug: product.slug,
      sku: product.sku ?? "",
      description: product.description ?? "",
      price: String(product.price),
      image_url: product.image_url ?? "",
      category_id: product.category_id !== null ? String(product.category_id) : "",
      brand_id: product.brand_id !== null ? String(product.brand_id) : "",
      is_active: Boolean(product.is_active),
      documents_verified: Boolean(product.documents_verified),
      sizes: (product.sizes ?? []).join(", "),
      stock: product.stock === null ? "" : String(product.stock),
    });
    setInitialStock(product.stock === null ? "" : String(product.stock));

    setExcelVisible(false);
    setFormVisible(true);
    setFormOpened((old) => old + 1);
    setError("");
  }

  function closeForm() {
    setFormVisible(false);
    setEditingId(null);
    setForm(emptyForm);
  }

  async function handleSaveProduct(event: FormEvent) {
    event.preventDefault();

    if (!form.name.trim() || !form.slug.trim()) {
      setError("Заполните название и URL-идентификатор товара");
      return;
    }

    const price = Number(form.price);

    if (!Number.isFinite(price) || price < 0) {
      setError("Укажите корректную цену");
      return;
    }

    const stock = form.stock.trim();
    const stockChanged = stock !== initialStock;

    if (stockChanged && stock !== "" && !/^\d{1,7}$/.test(stock)) {
      setError("Остаток должен быть целым числом от 0");
      return;
    }

    if (form.is_active && !form.documents_verified) {
      setError("Нельзя показывать товар в каталоге без подтверждения документов");
      return;
    }

    setSaving(true);
    setError("");

    try {
      const data = {
        name: form.name.trim(),
        slug: form.slug.trim(),
        sku: form.sku.trim() || null,
        description: form.description.trim() || null,
        price,
        currency: "RUB",
        image_url: form.image_url.trim() || null,
        category_id: form.category_id ? Number(form.category_id) : null,
        brand_id: form.brand_id ? Number(form.brand_id) : null,
        sizes: form.sizes
          .split(/[,;]/)
          .map((item) => item.trim())
          .filter(Boolean),
        // Только если остаток меняли: иначе затёрли бы списания по заказам,
        // пришедшим, пока форма была открыта.
        ...(stockChanged ? { stock: stock === "" ? null : Number(stock) } : {}),
      };

      const publication = {
        is_active: form.is_active,
        documents_verified: form.documents_verified,
      };

      if (editingId !== null) {
        await updateProduct(editingId, { ...data, ...publication });
      } else {
        const created = await createProduct(data);

        // Сервер всегда создаёт товар скрытым, публикация — отдельным шагом.
        if (publication.is_active || publication.documents_verified) {
          await updateProduct(created.id, publication);
        }
      }

      closeForm();
      await loadData();
    } catch (e) {
      setError(e instanceof Error ? e.message : "Не удалось сохранить товар");
    } finally {
      setSaving(false);
    }
  }

  // Тихое обновление списка товаров (без экрана «Загружаем…») — для опроса статуса отправки в ВК.
  const refreshProductsQuietly = useCallback(async () => {
    try {
      setProducts(await getProducts());
    } catch {
      // следующая попытка повторит запрос
    }
  }, []);

  useEffect(() => {
    if (!products.some((item) => item.vk_status === "pending")) return;

    const timer = window.setTimeout(() => void refreshProductsQuietly(), 3000);
    return () => window.clearTimeout(timer);
  }, [products, refreshProductsQuietly]);

  async function handleResyncVk(id: number) {
    try {
      await resyncProductVk(id);
      await refreshProductsQuietly();
    } catch (e) {
      setError(e instanceof Error ? e.message : "Не удалось отправить товар в ВК");
    }
  }

  async function handleImportFromVk() {
    if (
      !window.confirm(
        "Импортировать товары из ВК Маркета? Уже связанные товары не изменятся, новые будут добавлены в каталог."
      )
    ) {
      return;
    }

    setLoading(true);
    setError("");
    setNotice("");

    try {
      const result = await importFromVk();
      setNotice(
        `Импорт из ВК завершён. Добавлено: ${result.created}, связано с существующими: ${result.linked}, пропущено: ${result.skipped}` +
          (result.failed ? `, ошибок: ${result.failed}` : "")
      );
      await loadData();
    } catch (e) {
      setError(e instanceof Error ? e.message : "Не удалось импортировать товары из ВК");
      setLoading(false);
    }
  }

  async function handleBulk(action: "publish" | "hide") {
    const ids = filteredProducts.filter((item) => selected.has(item.id)).map((item) => item.id);
    const question =
      action === "publish"
        ? `Опубликовать товары (${ids.length})? Этим вы подтверждаете, что документы на них проверены.`
        : `Скрыть из каталога товары (${ids.length})?`;

    if (!window.confirm(question)) return;

    setBulkBusy(true);
    setError("");
    setNotice("");
    try {
      const { changed } = await bulkProducts(ids, action);
      setSelected(new Set());
      await loadData();
      setNotice(`${action === "publish" ? "Опубликовано" : "Скрыто"} товаров: ${changed}`);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Не удалось изменить товары");
    } finally {
      setBulkBusy(false);
    }
  }

  async function handleExport() {
    setError("");
    try {
      await downloadCatalog();
    } catch (e) {
      setError(e instanceof Error ? e.message : "Не удалось выгрузить каталог");
    }
  }

  // Включение обратно того, что раньше скрыли или отключили.
  async function handleActivate(action: () => Promise<unknown>) {
    setError("");
    try {
      await action();
      await loadData();
    } catch (e) {
      setError(e instanceof Error ? e.message : "Не удалось включить");
    }
  }

  async function handleDeactivateProduct(id: number) {
    const confirmed = window.confirm(
      "Деактивировать товар? Он останется в базе данных."
    );

    if (!confirmed) return;

    try {
      await deactivateProduct(id);
      await loadData();
    } catch (e) {
      setError(e instanceof Error ? e.message : "Не удалось деактивировать товар");
    }
  }

  // ------------------------------
  // КАТЕГОРИИ
  // ------------------------------

  function openCreateCategory() {
    setEditingCategoryId(null);
    setCategoryForm(emptyCategoryForm);
    setCategoryFormVisible(true);
    setFormOpened((old) => old + 1);
    setError("");
  }

  function openEditCategory(category: Category) {
    setEditingCategoryId(category.id);
    setCategoryForm({
      name: category.name,
      slug: category.slug,
      description: category.description ?? "",
    });
    setCategoryFormVisible(true);
    setFormOpened((old) => old + 1);
    setError("");
  }

  function closeCategoryForm() {
    setCategoryFormVisible(false);
    setEditingCategoryId(null);
    setCategoryForm(emptyCategoryForm);
  }

  async function handleSaveCategory(event: FormEvent) {
    event.preventDefault();

    if (!categoryForm.name.trim() || !categoryForm.slug.trim()) {
      setError("Укажите название и URL-идентификатор категории");
      return;
    }

    setSaving(true);
    setError("");

    try {
      if (editingCategoryId !== null) {
        const data: CategoryUpdate = {
          name: categoryForm.name.trim(),
          slug: categoryForm.slug.trim(),
          description: categoryForm.description.trim() || null,
        };

        await updateCategory(editingCategoryId, data);
      } else {
        const data: CategoryCreate = {
          name: categoryForm.name.trim(),
          slug: categoryForm.slug.trim(),
          description: categoryForm.description.trim() || null,
        };

        await createCategory(data);
      }

      closeCategoryForm();
      await loadData();
    } catch (e) {
      setError(e instanceof Error ? e.message : "Не удалось сохранить категорию");
    } finally {
      setSaving(false);
    }
  }

  async function handleDeactivateCategory(id: number) {
    const confirmed = window.confirm(
      "Деактивировать категорию? Она останется в базе данных."
    );

    if (!confirmed) return;

    try {
      await deactivateCategory(id);
      await loadData();
    } catch (e) {
      setError(e instanceof Error ? e.message : "Не удалось деактивировать категорию");
    }
  }

  // ------------------------------
  // БРЕНДЫ
  // ------------------------------

  function openCreateBrand() {
    setEditingBrandId(null);
    setBrandForm(emptyBrandForm);
    setBrandFormVisible(true);
    setFormOpened((old) => old + 1);
    setError("");
  }

  function openEditBrand(brand: Brand) {
    setEditingBrandId(brand.id);
    setBrandForm({
      name: brand.name,
      country: brand.country ?? "",
      website: brand.website ?? "",
    });
    setBrandFormVisible(true);
    setFormOpened((old) => old + 1);
    setError("");
  }

  function closeBrandForm() {
    setBrandFormVisible(false);
    setEditingBrandId(null);
    setBrandForm(emptyBrandForm);
  }

  async function handleSaveBrand(event: FormEvent) {
    event.preventDefault();

    if (!brandForm.name.trim()) {
      setError("Укажите название бренда");
      return;
    }

    setSaving(true);
    setError("");

    try {
      if (editingBrandId !== null) {
        const data: BrandUpdate = {
          name: brandForm.name.trim(),
          country: brandForm.country.trim() || null,
          website: brandForm.website.trim() || null,
        };

        await updateBrand(editingBrandId, data);
      } else {
        const data: BrandCreate = {
          name: brandForm.name.trim(),
          country: brandForm.country.trim() || null,
          website: brandForm.website.trim() || null,
        };

        await createBrand(data);
      }

      closeBrandForm();
      await loadData();
    } catch (e) {
      setError(e instanceof Error ? e.message : "Не удалось сохранить бренд");
    } finally {
      setSaving(false);
    }
  }

  async function handleDeactivateBrand(id: number) {
    const confirmed = window.confirm(
      "Деактивировать бренд? Он останется в базе данных."
    );

    if (!confirmed) return;

    try {
      await deactivateBrand(id);
      await loadData();
    } catch (e) {
      setError(e instanceof Error ? e.message : "Не удалось деактивировать бренд");
    }
  }

  // ------------------------------
  // ПОИСК И ФИЛЬТРАЦИЯ
  // ------------------------------

  const filteredProducts = useMemo(() => {
    const q = search.trim().toLocaleLowerCase("ru");

    return products.filter(
      (product) =>
        matchesFilter(product, productFilter) &&
        (!q ||
          [product.name, product.sku, product.slug].some((value) =>
            (value || "").toLocaleLowerCase("ru").includes(q)
          ))
    );
  }, [products, search, productFilter]);

  const selectedCount = filteredProducts.filter((item) => selected.has(item.id)).length;
  const allSelected = filteredProducts.length > 0 && selectedCount === filteredProducts.length;

  const filteredCategories = useMemo(() => {
    const q = categorySearch.trim().toLocaleLowerCase("ru");

    if (!q) return allCategories;

    return allCategories.filter((category) =>
      [category.name, category.slug, category.description].some((value) =>
        (value || "").toLocaleLowerCase("ru").includes(q)
      )
    );
  }, [allCategories, categorySearch]);

  const filteredBrands = useMemo(() => {
    const q = brandSearch.trim().toLocaleLowerCase("ru");

    if (!q) return allBrands;

    return allBrands.filter((brand) =>
      [brand.name, brand.country, brand.website].some((value) =>
        (value || "").toLocaleLowerCase("ru").includes(q)
      )
    );
  }, [allBrands, brandSearch]);

  const pageTitle =
    nav.find((item) => item.id === page)?.label || "Обзор";

  // ------------------------------
  // АВТОРИЗАЦИЯ
  // ------------------------------

  if (authLoading) {
    return <div className="empty-state">Проверка авторизации…</div>;
  }

  if (!admin) {
    return (
      <div
        style={{
          minHeight: "100vh",
          display: "flex",
          justifyContent: "center",
          alignItems: "center",
          background: "#f4f5ef",
          padding: 20,
        }}
      >
        <form
          onSubmit={handleLogin}
          style={{
            width: "100%",
            maxWidth: 400,
            padding: 32,
            background: "#fff",
            borderRadius: 16,
            boxShadow: "0 8px 35px rgba(0,0,0,0.07)",
          }}
        >
          <div style={{ textAlign: "center", marginBottom: 28 }}>
            <Leaf size={36} color="#477653" />
            <h1>VITA STORE</h1>
            <p>Панель администратора</p>
          </div>

          <label>Логин</label>
          <input
            value={username}
            onChange={(e) => setUsername(e.target.value)}
            required
            autoComplete="username"
            style={{ width: "100%", margin: "8px 0 18px", padding: 12 }}
          />

          <label>Пароль</label>
          <input
            type="password"
            value={password}
            onChange={(e) => setPassword(e.target.value)}
            required
            autoComplete="current-password"
            style={{ width: "100%", margin: "8px 0 18px", padding: 12 }}
          />

          {error && <div className="alert alert-error">{error}</div>}

          <button
            className="btn btn-primary"
            type="submit"
            disabled={loginLoading}
            style={{ width: "100%" }}
          >
            {loginLoading ? "Входим…" : "Войти"}
          </button>
        </form>
      </div>
    );
  }

  // ------------------------------
  // ОСНОВНОЙ ИНТЕРФЕЙС
  // ------------------------------

  return (
    <div className="app-shell">
      <aside className="sidebar">
        <div className="brand-lockup">
          <div className="brand-mark">
            <Leaf size={21} />
          </div>
          <div>
            <div className="brand-name">VITA STORE</div>
            <div className="brand-sub">ADMINISTRATION</div>
          </div>
        </div>

        <div className="workspace-label">РАБОЧЕЕ ПРОСТРАНСТВО</div>

        <nav className="nav-list">
          {nav.map((item) => {
            const Icon = item.icon;

            return (
              <button
                key={item.id}
                className={`nav-item ${page === item.id ? "active" : ""}`}
                onClick={() => openPage(item.id)}
              >
                <Icon size={18} />
                <span>{item.label}</span>
                {item.id === "orders" && orderStats !== null && orderStats.pending_count > 0 && (
                  <span className="nav-count" title="Новые заказы">
                    {orderStats.pending_count}
                  </span>
                )}
              </button>
            );
          })}
        </nav>

        <div className="sidebar-bottom">
          <div className="admin-profile">
            <div className="avatar">A</div>
            <div className="profile-text">
              <strong>{admin.username}</strong>
              <span>Администратор</span>
            </div>
            <button className="more-btn" title="Выйти" onClick={handleLogout}>
              <LogOut size={17} />
            </button>
          </div>
        </div>
      </aside>

      <main className="main-area">
        <header className="topbar">
          <div className="breadcrumbs">
            VITA STORE <span>/</span> <strong>{pageTitle}</strong>
          </div>

          <div className="topbar-right">
            <span className="api-status">
              <i /> API подключение
            </span>
            <div className="top-avatar">A</div>
          </div>
        </header>

        <div className="content">
          <div className="page-heading">
            <div>
              <div className="eyebrow">ПАНЕЛЬ УПРАВЛЕНИЯ</div>
              <h1>{pageTitle}</h1>
              <p>
                {page === "products"
                  ? "Управляйте ассортиментом и информацией о товарах."
                  : page === "categories"
                    ? "Создавайте и редактируйте категории каталога."
                    : page === "brands"
                      ? "Управляйте производителями и брендами."
                      : page === "orders"
                        ? "Принимайте заказы и меняйте их статус."
                        : page === "inventory"
                          ? "Сколько товара в наличии и что пора заказать."
                        : page === "customers"
                          ? "Покупатели и история их заказов."
                          : page === "settings"
                            ? "Учётная запись и подключённые сервисы."
                      : "Общая информация о состоянии вашего магазина."}
              </p>
            </div>

            <div className="heading-actions">
              <button className="btn btn-light" disabled={loading} onClick={handleRefresh}>
                <Activity size={16} /> {loading ? "Обновляем…" : "Обновить данные"}
              </button>

              {page === "products" && (
                <button
                  className="btn btn-light"
                  onClick={() => {
                    closeForm();
                    setExcelVisible(true);
                  }}
                >
                  <FileSpreadsheet size={16} /> Импорт из Excel
                </button>
              )}

              {page === "products" && (
                <button className="btn btn-light" onClick={() => void handleExport()}>
                  <Download size={16} /> Выгрузить в Excel
                </button>
              )}

              {page === "products" && vkStatus?.import_ready && (
                <button className="btn btn-light" onClick={() => void handleImportFromVk()}>
                  Импорт из ВК
                </button>
              )}

              {page === "products" && (
                <button className="btn btn-primary" onClick={openCreateForm}>
                  <Plus size={16} /> Добавить товар
                </button>
              )}

              {page === "categories" && (
                <button className="btn btn-primary" onClick={openCreateCategory}>
                  <Plus size={16} /> Добавить категорию
                </button>
              )}

              {page === "brands" && (
                <button className="btn btn-primary" onClick={openCreateBrand}>
                  <Plus size={16} /> Добавить бренд
                </button>
              )}
            </div>
          </div>

          <div ref={messagesRef} />

          {newOrders && (
            <div className="alert alert-ok" role="status">
              <div>Появились новые заказы</div>
              <button
                className="btn btn-light"
                onClick={() => {
                  setRefreshKey((old) => old + 1);
                  openPage("orders");
                }}
              >
                Показать
              </button>
            </div>
          )}

          {notice && (
            <div className="alert alert-ok" role="status">
              <div>{notice}</div>
              <button className="more-btn" onClick={() => setNotice("")}>
                <X size={16} />
              </button>
            </div>
          )}

          {error && (
            <div className="alert alert-error" role="alert">
              <ShieldCheck size={18} />
              <div>{error}</div>
              <button className="more-btn" onClick={() => setError("")}>
                <X size={16} />
              </button>
            </div>
          )}

          {/* ОБЗОР */}

          {page === "overview" && (
            <>
              <div className="welcome-banner">
                <div>
                  <div className="welcome-kicker">
                    ДОБРО ПОЖАЛОВАТЬ В VITA STORE
                  </div>
                  <h2>
                    Порядок в магазине
                    <br />
                    начинается здесь.
                  </h2>
                  <p>
                    Управляйте каталогом и следите за работой магазина в одном месте.
                  </p>
                  <button
                    className="btn btn-white"
                    onClick={() => setPage("products")}
                  >
                    Перейти к товарам <ArrowUpRight size={16} />
                  </button>
                </div>

                <div className="banner-art">
                  <div className="art-circle circle-one" />
                  <div className="art-circle circle-two" />
                  <Leaf className="art-leaf" size={116} />
                </div>
              </div>

              <div className="section-title">
                <div>
                  <h2>Обзор магазина</h2>
                  <p>Текущие данные из Backend</p>
                </div>
                <span className="date-chip">Локальная среда</span>
              </div>

              <div className="stats-grid">
                <div className="stat-card">
                  <div className="stat-top">
                    <span>Товары в базе</span>
                    <Package size={18} />
                  </div>
                  <div className="stat-value">{loading ? "…" : products.length}</div>
                  <div className="stat-note">Загружено из API</div>
                </div>

                <div className="stat-card">
                  <div className="stat-top">
                    <span>Категории</span>
                    <Boxes size={18} />
                  </div>
                  <div className="stat-value">{loading ? "…" : allCategories.length}</div>
                  <div className="stat-note">Всего в базе</div>
                </div>

                <div className="stat-card">
                  <div className="stat-top">
                    <span>Бренды</span>
                    <Leaf size={18} />
                  </div>
                  <div className="stat-value">{loading ? "…" : allBrands.length}</div>
                  <div className="stat-note">Всего в базе</div>
                </div>

                <div className="stat-card">
                  <div className="stat-top">
                    <span>Заказы</span>
                    <ShoppingBag size={18} />
                  </div>
                  <div className="stat-value">
                    {loading ? "…" : orderStats ? orderStats.total_orders : "—"}
                  </div>
                  <div className="stat-note">
                    {orderStats
                      ? orderStats.pending_count > 0
                        ? `Новых: ${orderStats.pending_count}`
                        : "Новых заказов нет"
                      : "Нет данных"}
                  </div>
                </div>
              </div>

              <section className="panel quick-panel">
                <h2>Быстрые действия</h2>

                <button className="quick-action" onClick={() => setPage("products")}>
                  <Package size={18} />
                  <span>
                    <strong>Открыть каталог</strong>
                    <small>Просмотр и редактирование товаров</small>
                  </span>
                  <ArrowUpRight size={17} />
                </button>

                <button className="quick-action" onClick={() => setPage("categories")}>
                  <Tags size={18} />
                  <span>
                    <strong>Управление категориями</strong>
                    <small>Создание и настройка категорий</small>
                  </span>
                  <ArrowUpRight size={17} />
                </button>

                <button className="quick-action" onClick={() => setPage("brands")}>
                  <Building2 size={18} />
                  <span>
                    <strong>Управление брендами</strong>
                    <small>Список производителей</small>
                  </span>
                  <ArrowUpRight size={17} />
                </button>
              </section>
            </>
          )}

          {/* ТОВАРЫ */}

          {page === "products" && (
            <>
              {excelVisible && (
                <ExcelImport
                  onClose={() => setExcelVisible(false)}
                  onImported={(message) => {
                    setExcelVisible(false);
                    setNotice(message);
                    void loadData();
                  }}
                />
              )}

              {formVisible && (
                <section className="panel product-editor" ref={editorRef}>
                  <div className="product-editor-header">
                    <div className="editor-title">
                      <div className="editor-icon">
                        <Package size={22} />
                      </div>
                      <div>
                        <span className="editor-eyebrow">КАТАЛОГ ТОВАРОВ</span>
                        <h2>
                          {editingId !== null
                            ? "Редактирование товара"
                            : "Создание нового товара"}
                        </h2>
                        <p>Заполните информацию, чтобы добавить товар в каталог</p>
                      </div>
                    </div>

                    <button
                      type="button"
                      className="editor-close"
                      onClick={closeForm}
                      title="Закрыть"
                    >
                      <X size={20} />
                    </button>
                  </div>

                  <form onSubmit={handleSaveProduct}>
                    <div className="product-editor-body">
                      <div className="editor-main-column">
                        <div className="editor-section">
                          <div className="editor-section-heading">
                            <span className="section-number">01</span>
                            <div>
                              <h3>Основная информация</h3>
                              <p>Название и описание товара</p>
                            </div>
                          </div>

                          <div className="editor-field">
                            <label htmlFor="product-name">
                              Название товара <span>*</span>
                            </label>
                            <input
                              id="product-name"
                              value={form.name}
                              onChange={(e) => {
                                const name = e.target.value;
                                setForm((old) => ({
                                  ...old,
                                  name,
                                  slug: editingId === null ? makeSlug(name) : old.slug,
                                }));
                              }}
                              placeholder="Например, Vitamin D3"
                              required
                              maxLength={180}
                            />
                          </div>

                          <div className="editor-field">
                            <label htmlFor="product-description">Описание</label>
                            <textarea
                              id="product-description"
                              value={form.description}
                              onChange={(e) =>
                                setForm((old) => ({ ...old, description: e.target.value }))
                              }
                              placeholder="Введите описание товара..."
                              rows={5}
                            />
                            <span className="field-hint">Информация для карточки товара</span>
                          </div>
                        </div>

                        <div className="editor-section">
                          <div className="editor-section-heading">
                            <span className="section-number">02</span>
                            <div>
                              <h3>Идентификация товара</h3>
                              <p>Артикул и адрес карточки</p>
                            </div>
                          </div>

                          <div className="editor-field">
                            <label htmlFor="product-sku">Артикул (SKU)</label>
                            <input
                              id="product-sku"
                              value={form.sku}
                              onChange={(e) =>
                                setForm((old) => ({ ...old, sku: e.target.value }))
                              }
                              placeholder="Например, VITA-001"
                              maxLength={80}
                            />
                          </div>

                          <div className="editor-field">
                            <label htmlFor="product-slug">
                              URL-идентификатор <span>*</span>
                            </label>
                            <input
                              id="product-slug"
                              value={form.slug}
                              onChange={(e) =>
                                setForm((old) => ({ ...old, slug: e.target.value }))
                              }
                              placeholder="vitamin-d3"
                              required
                              maxLength={200}
                            />
                            <span className="field-hint">
                              Уникальный адрес товара в каталоге
                            </span>
                          </div>
                        </div>
                      </div>

                      <div className="editor-side-column">
                        <div className="editor-section">
                          <div className="editor-section-heading">
                            <span className="section-number">03</span>
                            <div>
                              <h3>Категория и бренд</h3>
                              <p>Классификация товара</p>
                            </div>
                          </div>

                          <div className="editor-field">
                            <label htmlFor="product-category">Категория</label>
                            <select
                              id="product-category"
                              className="editor-select"
                              value={form.category_id}
                              onChange={(e) =>
                                setForm((old) => ({ ...old, category_id: e.target.value }))
                              }
                            >
                              <option value="">Без категории</option>
                              {categories.map((category) => (
                                <option key={category.id} value={category.id}>
                                  {category.name}
                                </option>
                              ))}
                            </select>
                            {categories.length === 0 && (
                              <span className="field-hint">Активные категории пока не добавлены</span>
                            )}
                          </div>

                          <div className="editor-field">
                            <label htmlFor="product-brand">Бренд</label>
                            <select
                              id="product-brand"
                              className="editor-select"
                              value={form.brand_id}
                              onChange={(e) =>
                                setForm((old) => ({ ...old, brand_id: e.target.value }))
                              }
                            >
                              <option value="">Без бренда</option>
                              {brands.map((brand) => (
                                <option key={brand.id} value={brand.id}>
                                  {brand.name}
                                </option>
                              ))}
                            </select>
                            {brands.length === 0 && (
                              <span className="field-hint">Активные бренды пока не добавлены</span>
                            )}
                          </div>
                        </div>

                        <div className="editor-section price-section">
                          <div className="editor-section-heading">
                            <span className="section-number">04</span>
                            <div>
                              <h3>Стоимость</h3>
                              <p>Цена товара в каталоге</p>
                            </div>
                          </div>

                          <div className="editor-field">
                            <label htmlFor="product-price">
                              Цена продажи <span>*</span>
                            </label>
                            <div className="price-input-wrap">
                              <input
                                id="product-price"
                                type="number"
                                min="0"
                                step="0.01"
                                value={form.price}
                                onChange={(e) =>
                                  setForm((old) => ({ ...old, price: e.target.value }))
                                }
                                placeholder="0.00"
                                required
                              />
                              <span>₽ RUB</span>
                            </div>
                          </div>

                          <div className="editor-field">
                            <label htmlFor="product-sizes">Размеры</label>
                            <input
                              id="product-sizes"
                              value={form.sizes}
                              onChange={(e) =>
                                setForm((old) => ({ ...old, sizes: e.target.value }))
                              }
                              placeholder="40, 41, 42, 43"
                            />
                            <span className="field-hint">
                              Через запятую. Оставьте пустым, если размер не нужен. Покупатель
                              выберет размер при заказе, он же попадёт в описание ВК Маркета.
                            </span>
                          </div>

                          <div className="editor-field">
                            <label htmlFor="product-stock">Остаток на складе</label>
                            <input
                              id="product-stock"
                              inputMode="numeric"
                              value={form.stock}
                              onChange={(e) =>
                                setForm((old) => ({ ...old, stock: e.target.value }))
                              }
                              placeholder="Не ограничен"
                            />
                            <span className="field-hint">
                              Списывается при заказе, возвращается при отмене. Пусто: учёт не ведётся
                            </span>
                          </div>
                        </div>

                        <div className="editor-section">
                          <div className="editor-section-heading">
                            <span className="section-number">06</span>
                            <div>
                              <h3>Публикация</h3>
                              <p>Что увидят покупатели</p>
                            </div>
                          </div>

                          <div className="publish-box">
                            <label className="check-row">
                              <input
                                type="checkbox"
                                checked={form.documents_verified}
                                onChange={(e) => {
                                  const checked = e.target.checked;
                                  setForm((old) => ({
                                    ...old,
                                    documents_verified: checked,
                                    is_active: checked ? old.is_active : false,
                                  }));
                                }}
                              />
                              <span>
                                Документы проверены
                                <small>Без этой отметки товар нельзя опубликовать</small>
                              </span>
                            </label>

                            <label className="check-row">
                              <input
                                type="checkbox"
                                checked={form.is_active}
                                disabled={!form.documents_verified}
                                onChange={(e) =>
                                  setForm((old) => ({ ...old, is_active: e.target.checked }))
                                }
                              />
                              <span>
                                Показывать в каталоге
                                <small>Товар появится в Telegram-магазине</small>
                              </span>
                            </label>
                          </div>
                        </div>

                        <div className="editor-section image-section">
                          <div className="editor-section-heading">
                            <span className="section-number">05</span>
                            <div>
                              <h3>Изображение</h3>
                              <p>Фотография товара</p>
                            </div>
                          </div>

                          <PhotoField
                            key={editingId ?? "new"}
                            value={form.image_url}
                            onChange={(url) => setForm((old) => ({ ...old, image_url: url }))}
                            onBusyChange={setPhotoUploading}
                          />
                        </div>
                      </div>
                    </div>

                    <div className="product-editor-footer">
                      <div className="editor-footer-note">
                        <span>*</span> Обязательные поля
                      </div>

                      <div className="editor-footer-actions">
                        <button type="button" className="btn btn-light" onClick={closeForm}>
                          Отмена
                        </button>
                        <button
                          type="submit"
                          className="btn btn-primary"
                          disabled={saving || photoUploading}
                        >
                          {saving
                            ? "Сохранение..."
                            : photoUploading
                              ? "Загружаем фото…"
                              : editingId !== null
                              ? "Сохранить изменения"
                              : "Создать товар"}
                        </button>
                      </div>
                    </div>
                  </form>
                </section>
              )}

              <section className="panel">
                <div className="panel-toolbar">
                  <div>
                    <h2>Все товары</h2>
                    <p>Данные загружаются из VITA STORE API</p>
                  </div>

                  <div className="search-box">
                    <Search size={17} />
                    <input
                      value={search}
                      onChange={(e) => setSearch(e.target.value)}
                      placeholder="Поиск по названию или SKU"
                    />
                  </div>
                </div>

                <div className="orders-filters">
                  {PRODUCT_FILTERS.map((item) => (
                    <button
                      key={item.value}
                      className={`orders-filter ${productFilter === item.value ? "active" : ""}`}
                      onClick={() => setProductFilter(item.value)}
                    >
                      {item.label} ·{" "}
                      {products.filter((product) => matchesFilter(product, item.value)).length}
                    </button>
                  ))}
                </div>

                {selectedCount > 0 && (
                  <div className="bulk-bar">
                    <span>Выбрано: {selectedCount}</span>
                    <button
                      className="btn btn-primary"
                      disabled={bulkBusy}
                      onClick={() => void handleBulk("publish")}
                    >
                      Опубликовать
                    </button>
                    <button
                      className="btn btn-light"
                      disabled={bulkBusy}
                      onClick={() => void handleBulk("hide")}
                    >
                      Скрыть
                    </button>
                    <button className="btn btn-light" onClick={() => setSelected(new Set())}>
                      Снять выбор
                    </button>
                  </div>
                )}

                {loading ? (
                  <div className="empty-state">Загружаем каталог…</div>
                ) : (
                  <div className="table-wrap">
                    <table className="products-table">
                      <thead>
                        <tr>
                          <th>
                            <input
                              type="checkbox"
                              aria-label="Выбрать все товары"
                              checked={allSelected}
                              onChange={() =>
                                setSelected(
                                  allSelected ? new Set() : new Set(filteredProducts.map((p) => p.id))
                                )
                              }
                            />
                          </th>
                          <th>ТОВАР</th>
                          <th>АРТИКУЛ</th>
                          <th>ЦЕНА</th>
                          <th>ОСТАТОК</th>
                          <th>СТАТУС</th>
                          <th>ВК МАРКЕТ</th>
                          <th>ДЕЙСТВИЯ</th>
                        </tr>
                      </thead>
                      <tbody>
                        {filteredProducts.map((product) => (
                          <tr key={product.id}>
                            <td>
                              <input
                                type="checkbox"
                                aria-label={`Выбрать: ${product.name}`}
                                checked={selected.has(product.id)}
                                onChange={() =>
                                  setSelected((old) => {
                                    const next = new Set(old);
                                    if (!next.delete(product.id)) next.add(product.id);
                                    return next;
                                  })
                                }
                              />
                            </td>
                            <td>
                              <div className="product-cell">
                                <div className="product-thumb">
                                  {product.image_url ? (
                                    <img src={product.image_url} alt="" />
                                  ) : (
                                    <ShoppingBag size={19} />
                                  )}
                                </div>
                                <div>
                                  <strong>{product.name}</strong>
                                  <span>ID: {product.id}</span>
                                </div>
                              </div>
                            </td>
                            <td className="sku">{product.sku || "—"}</td>
                            <td className="price">
                              {money(product.price, product.currency)}
                            </td>
                            <td>
                              <StockBadge stock={product.stock} />
                            </td>
                            <td>
                              {product.is_active && product.documents_verified ? (
                                <span className="status status-active">Опубликован</span>
                              ) : product.documents_verified ? (
                                <span className="status status-demo">Скрыт</span>
                              ) : (
                                <span className="status status-new">Черновик</span>
                              )}
                            </td>
                            <td>
                              {product.vk_status === "synced" && (
                                <span className="status status-active">В Маркете</span>
                              )}
                              {product.vk_status === "pending" && (
                                <span className="status status-progress">Отправляется…</span>
                              )}
                              {product.vk_status === "error" && (
                                <div className="vk-error">
                                  <span className="status status-warn" title={product.vk_error ?? ""}>
                                    Ошибка
                                  </span>
                                  <small>{product.vk_error}</small>
                                </div>
                              )}
                              {product.vk_status === "off" && <span className="order-muted">—</span>}

                              {vkStatus?.push_ready &&
                                product.is_active &&
                                product.documents_verified &&
                                (product.vk_status === "error" || product.vk_status === "off") && (
                                  <button
                                    className="btn btn-light vk-retry"
                                    onClick={() => void handleResyncVk(product.id)}
                                  >
                                    Отправить в ВК
                                  </button>
                                )}
                            </td>
                            <td>
                              <div className="heading-actions">
                                <button
                                  className="btn btn-light"
                                  onClick={() => openEditForm(product)}
                                >
                                  Изменить
                                </button>
                                {product.is_active ? (
                                  <button
                                    className="more-btn"
                                    title="Скрыть из каталога"
                                    onClick={() => void handleDeactivateProduct(product.id)}
                                  >
                                    <X size={17} />
                                  </button>
                                ) : (
                                  product.documents_verified && (
                                    <button
                                      className="btn btn-light"
                                      onClick={() =>
                                        void handleActivate(() =>
                                          updateProduct(product.id, { is_active: true })
                                        )
                                      }
                                    >
                                      Показать
                                    </button>
                                  )
                                )}
                              </div>
                            </td>
                          </tr>
                        ))}

                        {filteredProducts.length === 0 && (
                          <tr>
                            <td colSpan={8}>
                              <div className="empty-state">
                                {products.length
                                  ? "По вашему запросу ничего не найдено"
                                  : "Каталог пока пуст"}
                              </div>
                            </td>
                          </tr>
                        )}
                      </tbody>
                    </table>
                  </div>
                )}

                <div className="panel-footer">
                  <span>Показано: {filteredProducts.length} из {products.length}</span>
                  <span>Источник: VITA STORE API</span>
                </div>
              </section>
            </>
          )}

          {/* КАТЕГОРИИ */}

          {page === "categories" && (
            <>
              {categoryFormVisible && (
                <section className="panel" style={managementFormStyle} ref={editorRef}>
                  <div style={formHeaderStyle}>
                    <div>
                      <span style={formEyebrowStyle}>КАТАЛОГ</span>
                      <h2 style={{ margin: "5px 0" }}>
                        {editingCategoryId !== null
                          ? "Редактирование категории"
                          : "Новая категория"}
                      </h2>
                      <p style={{ margin: 0, color: "#7b8578", fontSize: 13 }}>
                        Заполните основные данные категории
                      </p>
                    </div>
                    <button className="more-btn" onClick={closeCategoryForm} type="button">
                      <X size={18} />
                    </button>
                  </div>

                  <form onSubmit={handleSaveCategory}>
                    <div style={managementGridStyle}>
                      <div className="editor-field">
                        <label htmlFor="category-name">Название категории *</label>
                        <input
                          id="category-name"
                          value={categoryForm.name}
                          onChange={(e) => {
                            const name = e.target.value;
                            setCategoryForm((old) => ({
                              ...old,
                              name,
                              slug: editingCategoryId === null ? makeSlug(name) : old.slug,
                            }));
                          }}
                          placeholder="Например, Витамины"
                          maxLength={120}
                          required
                        />
                      </div>

                      <div className="editor-field">
                        <label htmlFor="category-slug">URL-идентификатор *</label>
                        <input
                          id="category-slug"
                          value={categoryForm.slug}
                          onChange={(e) =>
                            setCategoryForm((old) => ({ ...old, slug: e.target.value }))
                          }
                          placeholder="vitaminy"
                          maxLength={140}
                          required
                        />
                      </div>

                      <div className="editor-field" style={{ gridColumn: "1 / -1" }}>
                        <label htmlFor="category-description">Описание</label>
                        <textarea
                          id="category-description"
                          value={categoryForm.description}
                          onChange={(e) =>
                            setCategoryForm((old) => ({
                              ...old,
                              description: e.target.value,
                            }))
                          }
                          placeholder="Краткое описание категории"
                          rows={3}
                        />
                      </div>
                    </div>

                    <div style={formActionsStyle}>
                      <button type="button" className="btn btn-light" onClick={closeCategoryForm}>
                        Отмена
                      </button>
                      <button type="submit" className="btn btn-primary" disabled={saving}>
                        {saving ? "Сохранение..." : "Сохранить категорию"}
                      </button>
                    </div>
                  </form>
                </section>
              )}

              <section className="panel">
                <div className="panel-toolbar">
                  <div>
                    <h2>Все категории</h2>
                    <p>Активные и отключённые категории</p>
                  </div>
                  <div className="search-box">
                    <Search size={17} />
                    <input
                      value={categorySearch}
                      onChange={(e) => setCategorySearch(e.target.value)}
                      placeholder="Поиск категории"
                    />
                  </div>
                </div>

                {loading ? (
                  <div className="empty-state">Загружаем категории…</div>
                ) : (
                  <div className="table-wrap">
                    <table>
                      <thead>
                        <tr>
                          <th>НАЗВАНИЕ</th>
                          <th>URL</th>
                          <th>СТАТУС</th>
                          <th>ДЕЙСТВИЯ</th>
                        </tr>
                      </thead>
                      <tbody>
                        {filteredCategories.map((category) => (
                          <tr key={category.id}>
                            <td>
                              <div className="product-cell">
                                <div className="product-thumb">
                                  <Tags size={19} />
                                </div>
                                <div>
                                  <strong>{category.name}</strong>
                                  <span>ID: {category.id}</span>
                                </div>
                              </div>
                            </td>
                            <td className="sku">{category.slug}</td>
                            <td>
                              <span
                                className={`status ${
                                  category.is_active === false ? "status-demo" : "status-active"
                                }`}
                              >
                                {category.is_active === false ? "Отключена" : "Активна"}
                              </span>
                            </td>
                            <td>
                              <div className="heading-actions">
                                <button
                                  className="btn btn-light"
                                  onClick={() => openEditCategory(category)}
                                >
                                  <Pencil size={14} /> Изменить
                                </button>
                                {category.is_active === false && (
                                  <button
                                    className="btn btn-light"
                                    onClick={() =>
                                      void handleActivate(() =>
                                        updateCategory(category.id, { is_active: true })
                                      )
                                    }
                                  >
                                    Включить
                                  </button>
                                )}
                                {category.is_active !== false && (
                                  <button
                                    className="more-btn"
                                    title="Деактивировать"
                                    onClick={() => void handleDeactivateCategory(category.id)}
                                  >
                                    <Power size={17} />
                                  </button>
                                )}
                              </div>
                            </td>
                          </tr>
                        ))}

                        {filteredCategories.length === 0 && (
                          <tr>
                            <td colSpan={4}>
                              <div className="empty-state">
                                {allCategories.length
                                  ? "Категории не найдены"
                                  : "Категории пока не добавлены"}
                              </div>
                            </td>
                          </tr>
                        )}
                      </tbody>
                    </table>
                  </div>
                )}

                <div className="panel-footer">
                  <span>Показано: {filteredCategories.length} из {allCategories.length}</span>
                  <span>Источник: VITA STORE API</span>
                </div>
              </section>
            </>
          )}

          {/* БРЕНДЫ */}

          {page === "brands" && (
            <>
              {brandFormVisible && (
                <section className="panel" style={managementFormStyle} ref={editorRef}>
                  <div style={formHeaderStyle}>
                    <div>
                      <span style={formEyebrowStyle}>ПРОИЗВОДИТЕЛИ</span>
                      <h2 style={{ margin: "5px 0" }}>
                        {editingBrandId !== null ? "Редактирование бренда" : "Новый бренд"}
                      </h2>
                      <p style={{ margin: 0, color: "#7b8578", fontSize: 13 }}>
                        Заполните информацию о бренде
                      </p>
                    </div>
                    <button className="more-btn" onClick={closeBrandForm} type="button">
                      <X size={18} />
                    </button>
                  </div>

                  <form onSubmit={handleSaveBrand}>
                    <div style={managementGridStyle}>
                      <div className="editor-field">
                        <label htmlFor="brand-name">Название бренда *</label>
                        <input
                          id="brand-name"
                          value={brandForm.name}
                          onChange={(e) =>
                            setBrandForm((old) => ({ ...old, name: e.target.value }))
                          }
                          placeholder="Например, Example Nutrition"
                          maxLength={120}
                          required
                        />
                      </div>

                      <div className="editor-field">
                        <label htmlFor="brand-country">Страна</label>
                        <input
                          id="brand-country"
                          value={brandForm.country}
                          onChange={(e) =>
                            setBrandForm((old) => ({ ...old, country: e.target.value }))
                          }
                          placeholder="Например, Россия"
                          maxLength={80}
                        />
                      </div>

                      <div className="editor-field" style={{ gridColumn: "1 / -1" }}>
                        <label htmlFor="brand-website">Сайт бренда</label>
                        <input
                          id="brand-website"
                          type="url"
                          value={brandForm.website}
                          onChange={(e) =>
                            setBrandForm((old) => ({ ...old, website: e.target.value }))
                          }
                          placeholder="https://example.com"
                          maxLength={255}
                        />
                      </div>
                    </div>

                    <div style={formActionsStyle}>
                      <button type="button" className="btn btn-light" onClick={closeBrandForm}>
                        Отмена
                      </button>
                      <button type="submit" className="btn btn-primary" disabled={saving}>
                        {saving ? "Сохранение..." : "Сохранить бренд"}
                      </button>
                    </div>
                  </form>
                </section>
              )}

              <section className="panel">
                <div className="panel-toolbar">
                  <div>
                    <h2>Все бренды</h2>
                    <p>Активные и отключённые бренды</p>
                  </div>
                  <div className="search-box">
                    <Search size={17} />
                    <input
                      value={brandSearch}
                      onChange={(e) => setBrandSearch(e.target.value)}
                      placeholder="Поиск бренда"
                    />
                  </div>
                </div>

                {loading ? (
                  <div className="empty-state">Загружаем бренды…</div>
                ) : (
                  <div className="table-wrap">
                    <table>
                      <thead>
                        <tr>
                          <th>БРЕНД</th>
                          <th>СТРАНА</th>
                          <th>САЙТ</th>
                          <th>СТАТУС</th>
                          <th>ДЕЙСТВИЯ</th>
                        </tr>
                      </thead>
                      <tbody>
                        {filteredBrands.map((brand) => (
                          <tr key={brand.id}>
                            <td>
                              <div className="product-cell">
                                <div className="product-thumb">
                                  <Building2 size={19} />
                                </div>
                                <div>
                                  <strong>{brand.name}</strong>
                                  <span>ID: {brand.id}</span>
                                </div>
                              </div>
                            </td>
                            <td>{brand.country || "—"}</td>
                            <td>
                              {brand.website ? (
                                <a href={brand.website} target="_blank" rel="noreferrer">
                                  Открыть сайт
                                </a>
                              ) : (
                                "—"
                              )}
                            </td>
                            <td>
                              <span
                                className={`status ${
                                  brand.is_active === false ? "status-demo" : "status-active"
                                }`}
                              >
                                {brand.is_active === false ? "Отключён" : "Активен"}
                              </span>
                            </td>
                            <td>
                              <div className="heading-actions">
                                <button
                                  className="btn btn-light"
                                  onClick={() => openEditBrand(brand)}
                                >
                                  <Pencil size={14} /> Изменить
                                </button>
                                {brand.is_active === false && (
                                  <button
                                    className="btn btn-light"
                                    onClick={() =>
                                      void handleActivate(() =>
                                        updateBrand(brand.id, { is_active: true })
                                      )
                                    }
                                  >
                                    Включить
                                  </button>
                                )}
                                {brand.is_active !== false && (
                                  <button
                                    className="more-btn"
                                    title="Деактивировать"
                                    onClick={() => void handleDeactivateBrand(brand.id)}
                                  >
                                    <Power size={17} />
                                  </button>
                                )}
                              </div>
                            </td>
                          </tr>
                        ))}

                        {filteredBrands.length === 0 && (
                          <tr>
                            <td colSpan={5}>
                              <div className="empty-state">
                                {allBrands.length ? "Бренды не найдены" : "Бренды пока не добавлены"}
                              </div>
                            </td>
                          </tr>
                        )}
                      </tbody>
                    </table>
                  </div>
                )}

                <div className="panel-footer">
                  <span>Показано: {filteredBrands.length} из {allBrands.length}</span>
                  <span>Источник: VITA STORE API</span>
                </div>
              </section>
            </>
          )}

          {/* ЗАКАЗЫ */}

          {page === "orders" && (
            <Orders
              refreshKey={refreshKey}
              initialQuery={ordersQuery}
              onError={setError}
              onChanged={() => void loadData()}
            />
          )}

          {/* СКЛАД */}

          {page === "inventory" && (
            <Inventory
              products={products}
              loading={loading}
              onError={setError}
              onSaved={(saved) =>
                setProducts((old) => old.map((item) => (item.id === saved.id ? saved : item)))
              }
            />
          )}

          {/* КЛИЕНТЫ */}

          {page === "customers" && (
            <Customers
              refreshKey={refreshKey}
              onError={setError}
              onOpenOrders={(query) => openPage("orders", query)}
            />
          )}

          {/* НАСТРОЙКИ */}

          {page === "settings" && (
            <SettingsPage
              admin={admin}
              vkStatus={vkStatus}
              onLogout={handleLogout}
              onNotice={setNotice}
              onError={setError}
            />
          )}

          <footer className="footer">
            <span>© 2026 VITA STORE</span>
            <span>Admin Panel · 0.5</span>
          </footer>
        </div>
      </main>
    </div>
  );
}

// Стили небольших форм управления категориями и брендами.

const managementFormStyle = {
  padding: 26,
  marginBottom: 22,
};

const formHeaderStyle = {
  display: "flex",
  justifyContent: "space-between",
  alignItems: "flex-start",
  gap: 20,
  marginBottom: 24,
};

const formEyebrowStyle = {
  color: "#6d896f",
  fontSize: 10,
  fontWeight: 700,
  letterSpacing: "1.5px",
};

const managementGridStyle = {
  display: "grid",
  gridTemplateColumns: "repeat(auto-fit, minmax(230px, 1fr))",
  gap: 18,
};

const formActionsStyle = {
  display: "flex",
  justifyContent: "flex-end",
  gap: 10,
  marginTop: 24,
  paddingTop: 20,
  borderTop: "1px solid #edf0e9",
};
