import { useCallback, useEffect, useMemo, useState } from "react";

import {
  ArrowRight,
  Check,
  ClipboardList,
  House,
  Leaf,
  Minus,
  Plus,
  RefreshCw,
  Search,
  ShoppingBag,
  ShoppingCart,
  Trash2,
  UserRound,
  X,
} from "lucide-react";

import WebApp from "@twa-dev/sdk";

import {
  telegramApi,
  type Brand,
  type Category,
  type Order,
  type Product,
  type TelegramUser,
} from "./api";

import { MAX_QUANTITY, clampQuantity, loadCart, saveCart, type CartLine } from "./cart";
import Checkout, { type CartItem } from "./Checkout";
import OrdersTab from "./OrdersTab";
import PaymentBlock from "./PaymentBlock";
import { formatPrice, haptic } from "./utils";

import "./App.css";
import "./extra.css";

type Tab = "catalog" | "cart" | "orders" | "profile";

function App() {
  const [products, setProducts] = useState<Product[]>([]);
  const [categories, setCategories] = useState<Category[]>([]);
  const [brands, setBrands] = useState<Brand[]>([]);
  const [user, setUser] = useState<TelegramUser | null>(null);

  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");

  const [tab, setTab] = useState<Tab>("catalog");
  const [search, setSearch] = useState("");
  const [selectedCategory, setSelectedCategory] = useState<number | null>(null);

  const [cart, setCart] = useState<CartLine[]>(loadCart);

  const [sheetProduct, setSheetProduct] = useState<Product | null>(null);
  const [sheetQty, setSheetQty] = useState(1);
  const [sheetSize, setSheetSize] = useState<string | null>(null);

  const [checkoutOpen, setCheckoutOpen] = useState(false);
  const [cartNotice, setCartNotice] = useState("");
  const [completedOrder, setCompletedOrder] = useState<Order | null>(null);
  const [ordersRefresh, setOrdersRefresh] = useState(0);

  const loadStore = useCallback(async () => {
    setLoading(true);
    setError("");

    try {
      const [userData, productData, categoryData, brandData] =
        await Promise.all([
          telegramApi.getMe(),
          telegramApi.getProducts(),
          telegramApi.getCategories(),
          telegramApi.getBrands(),
        ]);

      setUser(userData);
      setProducts(productData);
      setCategories(categoryData);
      setBrands(brandData);
    } catch (err) {
      setError(
        err instanceof Error ? err.message : "Не удалось загрузить магазин."
      );
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    if (typeof WebApp.ready === "function") {
      WebApp.ready();
    }

    if (typeof WebApp.expand === "function") {
      WebApp.expand();
    }

    void loadStore();
  }, [loadStore]);

  // Корзина сохраняется между запусками приложения.
  useEffect(() => {
    saveCart(cart);
  }, [cart]);

  const productMap = useMemo(
    () => new Map(products.map((product) => [product.id, product])),
    [products]
  );

  const brandMap = useMemo(
    () => new Map(brands.map((brand) => [brand.id, brand.name])),
    [brands]
  );

  // Товары, снятые с продажи, убираем из корзины.
  useEffect(() => {
    if (loading || error || products.length === 0) return;

    setCart((old) => {
      const filtered = old.filter((line) => {
        const product = productMap.get(line.productId);

        if (!product) return false;

        // Размер должен быть у товара с размерами и отсутствовать у товара без них.
        return product.sizes.length > 0
          ? line.size !== null && product.sizes.includes(line.size)
          : line.size === null;
      });

      return filtered.length === old.length ? old : filtered;
    });
  }, [loading, error, products, productMap]);

  const cartItems: CartItem[] = useMemo(
    () =>
      cart.flatMap((line) => {
        const product = productMap.get(line.productId);
        return product
          ? [{ product, quantity: line.quantity, size: line.size }]
          : [];
      }),
    [cart, productMap]
  );

  const cartCount = cartItems.reduce((sum, item) => sum + item.quantity, 0);

  const cartTotal = cartItems.reduce(
    (sum, item) => sum + Number(item.product.price) * item.quantity,
    0
  );

  function quantityInCart(productId: number): number {
    return cart
      .filter((line) => line.productId === productId)
      .reduce((sum, line) => sum + line.quantity, 0);
  }

  // Сколько ещё можно добавить: остаток общий для всех размеров товара.
  function canAdd(product: Product): number {
    if (product.stock === null) return MAX_QUANTITY;
    return Math.max(0, product.stock - quantityInCart(product.id));
  }

  function addToCart(productId: number, quantity = 1, size: string | null = null) {
    const product = productMap.get(productId);
    if (product) quantity = Math.min(quantity, canAdd(product));
    if (quantity <= 0) return;

    setCartNotice("");
    // Начат новый заказ: экран «Заказ принят» больше не нужен.
    setCompletedOrder(null);

    setCart((old) => {
      const existing = old.find(
        (line) => line.productId === productId && line.size === size
      );

      if (!existing) {
        return [...old, { productId, quantity: clampQuantity(quantity), size }];
      }

      return old.map((line) =>
        line === existing
          ? { ...line, quantity: clampQuantity(line.quantity + quantity) }
          : line
      );
    });

    haptic("light");
  }

  // Кладёт в корзину то, что ещё продаётся, в пределах остатка.
  function repeatOrder(order: Order) {
    const lines: CartLine[] = [];
    let complete = true;

    for (const item of order.items) {
      const product = productMap.get(item.product_id);
      const sizeFits =
        product &&
        (product.sizes.length > 0
          ? item.size !== null && product.sizes.includes(item.size)
          : item.size === null);

      const taken = lines
        .filter((line) => line.productId === item.product_id)
        .reduce((sum, line) => sum + line.quantity, 0);
      const quantity =
        product && sizeFits
          ? Math.min(item.quantity, MAX_QUANTITY, (product.stock ?? Infinity) - taken)
          : 0;

      if (quantity > 0) lines.push({ productId: item.product_id, quantity, size: item.size });
      if (quantity < item.quantity) complete = false;
    }

    setCompletedOrder(null);
    setCart(lines);
    setCartNotice(
      complete ? "" : "Часть товаров из прошлого заказа закончилась, добавили то, что есть."
    );
    changeTab("cart");
  }

  function setLineQuantity(productId: number, size: string | null, quantity: number) {
    const next = clampQuantity(quantity);
    const isTarget = (line: CartLine) =>
      line.productId === productId && line.size === size;

    setCart((old) =>
      next === 0
        ? old.filter((line) => !isTarget(line))
        : old.map((line) => (isTarget(line) ? { ...line, quantity: next } : line))
    );
  }

  function openSheet(product: Product) {
    setSheetProduct(product);
    setSheetQty(1);
    setSheetSize(null);
  }

  function changeTab(next: Tab) {
    setTab(next);
    setSheetProduct(null);

    if (next !== "cart") {
      setCheckoutOpen(false);
    }
  }

  function handleOrderDone(order: Order) {
    setCart([]);
    setCheckoutOpen(false);
    setCompletedOrder(order);
    setOrdersRefresh((value) => value + 1);
    void loadStore();
  }

  // Кнопка «Назад» в шапке Telegram закрывает карточку товара и оформление заказа.
  const canGoBack = sheetProduct !== null || checkoutOpen;

  useEffect(() => {
    if (!canGoBack) return;

    const handleBack = () => {
      if (sheetProduct) {
        setSheetProduct(null);
      } else {
        setCheckoutOpen(false);
      }
    };

    try {
      WebApp.BackButton.show();
      WebApp.BackButton.onClick(handleBack);
    } catch {
      // старые клиенты Telegram без BackButton
    }

    return () => {
      try {
        WebApp.BackButton.offClick(handleBack);
        WebApp.BackButton.hide();
      } catch {
        // игнорируем
      }
    };
  }, [canGoBack, sheetProduct]);

  const filteredProducts = useMemo(() => {
    const query = search.trim().toLowerCase();

    return products.filter((product) => {
      const matchesCategory =
        selectedCategory === null || product.category_id === selectedCategory;

      const matchesSearch =
        !query ||
        product.name.toLowerCase().includes(query) ||
        (product.description || "").toLowerCase().includes(query) ||
        (product.brand_id
          ? (brandMap.get(product.brand_id) || "").toLowerCase().includes(query)
          : false);

      return matchesCategory && matchesSearch;
    });
  }, [products, search, selectedCategory, brandMap]);

  function renderCatalog() {
    return (
      <>
        <section className="welcome">
          <div className="welcome-content">
            <span className="eyebrow">ВАШ МАГАЗИН ЗАБОТЫ</span>

            <h1>
              Пространство
              <br />
              натурального
              <br />
              выбора
            </h1>

            <p>
              Каталог товаров VITA STORE
              <br />
              в одном удобном месте.
            </p>

            <button
              className="welcome-button"
              onClick={() =>
                document
                  .getElementById("catalog")
                  ?.scrollIntoView({ behavior: "smooth" })
              }
            >
              Перейти в каталог
              <ArrowRight size={17} />
            </button>
          </div>

          <div className="welcome-decoration">
            <span>✳</span>
            <Leaf size={90} strokeWidth={0.8} />
          </div>
        </section>

        <section className="catalog-section" id="catalog">
          <div className="section-heading">
            <div>
              <span className="eyebrow">VITA COLLECTION</span>
              <h2>Каталог товаров</h2>
            </div>
          </div>

          <div className="search-box">
            <Search size={20} />

            <input
              value={search}
              onChange={(event) => setSearch(event.target.value)}
              placeholder="Найти товар..."
            />

            {search && (
              <button
                className="clear-search"
                onClick={() => setSearch("")}
                aria-label="Очистить поиск"
              >
                ×
              </button>
            )}
          </div>

          <div className="categories">
            <button
              className={`category-chip ${selectedCategory === null ? "active" : ""}`}
              onClick={() => setSelectedCategory(null)}
            >
              Все товары
            </button>

            {categories.map((category) => (
              <button
                key={category.id}
                className={`category-chip ${selectedCategory === category.id ? "active" : ""}`}
                onClick={() => setSelectedCategory(category.id)}
              >
                {category.name}
              </button>
            ))}
          </div>

          <div className="products-heading">
            <h3>Товары магазина</h3>
            <span className="products-count">
              {filteredProducts.length} товаров
            </span>
          </div>

          {loading && (
            <div className="store-state">
              <div className="loader" />
              <p>Загружаем каталог...</p>
            </div>
          )}

          {!loading && error && (
            <div className="store-state error-state">
              <div className="state-icon">!</div>

              <h3>Не удалось загрузить магазин</h3>
              <p>{error}</p>

              <button className="retry-button" onClick={() => void loadStore()}>
                <RefreshCw size={17} />
                Повторить загрузку
              </button>
            </div>
          )}

          {!loading && !error && filteredProducts.length === 0 && (
            <div className="store-state">
              <div className="state-icon">
                <Search size={25} />
              </div>

              <h3>Товары не найдены</h3>
              <p>Попробуйте изменить поисковый запрос или категорию.</p>

              <button
                className="retry-button"
                onClick={() => {
                  setSearch("");
                  setSelectedCategory(null);
                }}
              >
                Сбросить фильтры
              </button>
            </div>
          )}

          {!loading && !error && filteredProducts.length > 0 && (
            <div className="products-grid">
              {filteredProducts.map((product) => {
                const inCart = quantityInCart(product.id);
                const soldOut = product.stock !== null && product.stock <= 0;

                return (
                  <article
                    className={`product-card ${soldOut ? "sold-out" : ""}`}
                    key={product.id}
                    onClick={() => openSheet(product)}
                  >
                    <div className="product-image">
                      {inCart > 0 && (
                        <span className="in-cart-badge">В корзине: {inCart}</span>
                      )}
                      {soldOut && <span className="sold-out-badge">Нет в наличии</span>}

                      {product.image_url ? (
                        <img
                          src={product.image_url}
                          alt={product.name}
                          loading="lazy"
                          onError={(event) => {
                            event.currentTarget.style.display = "none";
                          }}
                        />
                      ) : (
                        <span className="product-placeholder">
                          <Leaf size={48} strokeWidth={1} />
                        </span>
                      )}
                    </div>

                    <div className="product-info">
                      <span className="product-category">
                        {product.brand_id
                          ? brandMap.get(product.brand_id) || "VITA STORE"
                          : "VITA STORE"}
                      </span>

                      <h4>{product.name}</h4>

                      <p>{product.description || "Описание скоро появится"}</p>

                      <div className="product-bottom">
                        <strong>
                          {formatPrice(product.price, product.currency)}
                        </strong>

                        <button
                          className="add-button"
                          aria-label="Добавить в корзину"
                          disabled={canAdd(product) === 0}
                          onClick={(event) => {
                            event.stopPropagation();

                            if (product.sizes.length > 0) {
                              openSheet(product);
                            } else {
                              addToCart(product.id);
                            }
                          }}
                        >
                          <ShoppingBag size={18} />
                        </button>
                      </div>
                    </div>
                  </article>
                );
              })}
            </div>
          )}
        </section>
      </>
    );
  }

  const cartExceedsStock = cartItems.some(
    ({ product }) => product.stock !== null && quantityInCart(product.id) > product.stock
  );

  function renderCart() {
    if (completedOrder) {
      return (
        <div className="tab-page">
          <div className="store-state success-state">
            <div className="state-icon success-icon">
              <Check size={28} />
            </div>

            <h3>Заказ №{completedOrder.id} принят</h3>
            <p>
              Статус заказа виден во вкладке «Заказы», уведомления придут в
              Telegram. Оплатить и приложить чек можно сейчас или позже.
            </p>

            <PaymentBlock order={completedOrder} onUpdated={setCompletedOrder} />

            <button
              className="retry-button"
              onClick={() => {
                setCompletedOrder(null);
                changeTab("orders");
              }}
            >
              Мои заказы
            </button>
          </div>
        </div>
      );
    }

    if (checkoutOpen) {
      return (
        <Checkout
          items={cartItems}
          total={cartTotal}
          user={user}
          onBack={() => setCheckoutOpen(false)}
          onDone={handleOrderDone}
        />
      );
    }

    return (
      <div className="tab-page">
        <h2 className="page-title">Корзина</h2>
        {cartNotice && <p className="stock-warning">{cartNotice}</p>}

        {cartItems.length === 0 ? (
          <div className="store-state">
            <div className="state-icon">
              <ShoppingCart size={25} />
            </div>

            <h3>Корзина пуста</h3>
            <p>Добавьте товары из каталога, и они появятся здесь.</p>

            <button className="retry-button" onClick={() => changeTab("catalog")}>
              Перейти в каталог
            </button>
          </div>
        ) : (
          <>
            {cartItems.map(({ product, quantity, size }) => (
              <div className="cart-line" key={`${product.id}-${size ?? ""}`}>
                <div className="cart-thumb">
                  {product.image_url ? (
                    <img src={product.image_url} alt="" loading="lazy" />
                  ) : (
                    <Leaf size={22} strokeWidth={1.2} />
                  )}
                </div>

                <div className="cart-line-info">
                  <strong>{product.name}</strong>
                  {size && <span>Размер: {size}</span>}
                  <span>{formatPrice(product.price, product.currency)}</span>
                  {product.stock !== null && quantityInCart(product.id) > product.stock && (
                    <span className="stock-warning">
                      {product.stock > 0 ? `Осталось только ${product.stock} шт.` : "Нет в наличии"}
                    </span>
                  )}

                  <div className="stepper">
                    <button
                      onClick={() => setLineQuantity(product.id, size, quantity - 1)}
                      aria-label="Меньше"
                    >
                      <Minus size={15} />
                    </button>

                    <span>{quantity}</span>

                    <button
                      onClick={() => setLineQuantity(product.id, size, quantity + 1)}
                      disabled={quantity >= MAX_QUANTITY || canAdd(product) === 0}
                      aria-label="Больше"
                    >
                      <Plus size={15} />
                    </button>
                  </div>
                </div>

                <button
                  className="line-remove"
                  onClick={() => setLineQuantity(product.id, size, 0)}
                  aria-label="Удалить"
                >
                  <Trash2 size={18} />
                </button>
              </div>
            ))}

            <div className="cart-total">
              <span>Итого</span>
              <strong>{formatPrice(cartTotal)}</strong>
            </div>

            <button
              className="primary-button"
              disabled={cartExceedsStock}
              onClick={() => setCheckoutOpen(true)}
            >
              {cartExceedsStock ? "Уменьшите количество" : "Оформить заказ"}
            </button>
          </>
        )}
      </div>
    );
  }

  function renderProfile() {
    const fullName = [user?.first_name, user?.last_name]
      .filter(Boolean)
      .join(" ");

    return (
      <div className="tab-page">
        <h2 className="page-title">Профиль</h2>

        <div className="profile-card">
          <div className="profile-avatar">
            {(user?.first_name || "V").slice(0, 1).toUpperCase()}
          </div>

          <div>
            <strong>{fullName || "Покупатель"}</strong>
            {user?.username && <span>@{user.username}</span>}
          </div>
        </div>

        <p className="profile-note">
          Каталог, корзина и заказы работают прямо в Telegram. Уведомления о
          статусе заказа приходят в чат с ботом.
        </p>

        <button className="retry-button" onClick={() => void loadStore()}>
          <RefreshCw size={17} />
          Обновить каталог
        </button>
      </div>
    );
  }

  return (
    <div className="app">
      <header className="header">
        <div className="brand">
          <div className="brand-icon">
            <Leaf size={22} />
          </div>

          <div>
            <div className="brand-name">VITA STORE</div>
            <div className="brand-subtitle">NATURAL WELLNESS</div>
          </div>
        </div>
      </header>

      <main className="main">
        {tab === "catalog" && renderCatalog()}
        {tab === "cart" && renderCart()}
        <div style={{ display: tab === "orders" ? "block" : "none" }}>
          <OrdersTab
            active={tab === "orders"}
            refreshKey={ordersRefresh}
            onRepeat={repeatOrder}
            onCancelled={() => void loadStore()}
          />
        </div>
        {tab === "profile" && renderProfile()}
      </main>

      {sheetProduct && (
        <div className="sheet-backdrop" onClick={() => setSheetProduct(null)}>
          <div className="sheet" onClick={(event) => event.stopPropagation()}>
            <button
              className="sheet-close"
              onClick={() => setSheetProduct(null)}
              aria-label="Закрыть"
            >
              <X size={20} />
            </button>

            <div className="sheet-image">
              {sheetProduct.image_url ? (
                <img src={sheetProduct.image_url} alt={sheetProduct.name} />
              ) : (
                <Leaf size={64} strokeWidth={0.9} />
              )}
            </div>

            <span className="product-category">
              {sheetProduct.brand_id
                ? brandMap.get(sheetProduct.brand_id) || "VITA STORE"
                : "VITA STORE"}
            </span>

            <h3 className="sheet-title">{sheetProduct.name}</h3>

            <p className="sheet-description">
              {sheetProduct.description || "Описание скоро появится"}
            </p>

            {sheetProduct.sizes.length > 0 && (
              <div className="size-block">
                <span className="size-title">Размер</span>

                <div className="size-chips">
                  {sheetProduct.sizes.map((size) => (
                    <button
                      key={size}
                      className={`size-chip ${sheetSize === size ? "active" : ""}`}
                      onClick={() => setSheetSize(size)}
                    >
                      {size}
                    </button>
                  ))}
                </div>
              </div>
            )}

            {sheetProduct.stock !== null && sheetProduct.stock <= 5 && (
              <p className="stock-warning">
                {sheetProduct.stock > 0 ? `Осталось ${sheetProduct.stock} шт.` : "Нет в наличии"}
              </p>
            )}

            <div className="sheet-actions">
              <div className="stepper">
                <button
                  onClick={() => setSheetQty((q) => Math.max(1, q - 1))}
                  aria-label="Меньше"
                >
                  <Minus size={15} />
                </button>

                <span>{sheetQty}</span>

                <button
                  disabled={sheetQty >= Math.min(MAX_QUANTITY, canAdd(sheetProduct))}
                  onClick={() => setSheetQty((q) => Math.min(MAX_QUANTITY, q + 1))}
                  aria-label="Больше"
                >
                  <Plus size={15} />
                </button>
              </div>

              <button
                className="primary-button"
                disabled={
                  canAdd(sheetProduct) === 0 ||
                  (sheetProduct.sizes.length > 0 && sheetSize === null)
                }
                onClick={() => {
                  addToCart(sheetProduct.id, sheetQty, sheetSize);
                  setSheetProduct(null);
                }}
              >
                {canAdd(sheetProduct) === 0
                  ? sheetProduct.stock !== null && sheetProduct.stock > 0
                    ? "Всё уже в корзине"
                    : "Нет в наличии"
                  : sheetProduct.sizes.length > 0 && sheetSize === null
                    ? "Выберите размер"
                    : "В корзину"}{" "}
                ·{" "}
                {formatPrice(
                  Number(sheetProduct.price) * sheetQty,
                  sheetProduct.currency
                )}
              </button>
            </div>
          </div>
        </div>
      )}

      <nav className="bottom-navigation">
        <button
          className={`nav-item ${tab === "catalog" ? "active" : ""}`}
          onClick={() => changeTab("catalog")}
        >
          <House size={21} />
          <span>Каталог</span>
        </button>

        <button
          className={`nav-item ${tab === "cart" ? "active" : ""}`}
          onClick={() => changeTab("cart")}
        >
          <span className="nav-icon-wrap">
            <ShoppingCart size={21} />
            {cartCount > 0 && <span className="nav-badge">{cartCount}</span>}
          </span>
          <span>Корзина</span>
        </button>

        <button
          className={`nav-item ${tab === "orders" ? "active" : ""}`}
          onClick={() => changeTab("orders")}
        >
          <ClipboardList size={21} />
          <span>Заказы</span>
        </button>

        <button
          className={`nav-item ${tab === "profile" ? "active" : ""}`}
          onClick={() => changeTab("profile")}
        >
          <UserRound size={21} />
          <span>Профиль</span>
        </button>
      </nav>
    </div>
  );
}

export default App;
