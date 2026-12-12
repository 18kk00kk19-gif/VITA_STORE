import { useMemo, useState } from "react";
import { Minus, Plus, Search } from "lucide-react";

import { updateProduct } from "./api";
import type { Product } from "./api";
import { LOW_STOCK, StockBadge } from "./StockBadge";

type Filter = "all" | "low" | "out" | "untracked";

const FILTERS: { value: Filter; label: string }[] = [
  { value: "all", label: "Все" },
  { value: "low", label: `Заканчиваются (до ${LOW_STOCK})` },
  { value: "out", label: "Нет в наличии" },
  { value: "untracked", label: "Без учёта" },
];

function matches(product: Product, filter: Filter) {
  if (filter === "low") return product.stock !== null && product.stock > 0 && product.stock <= LOW_STOCK;
  if (filter === "out") return product.stock !== null && product.stock <= 0;
  if (filter === "untracked") return product.stock === null;
  return true;
}

interface InventoryProps {
  products: Product[];
  loading: boolean;
  onSaved: (product: Product) => void;
  onError: (message: string) => void;
}

export default function Inventory({ products, loading, onSaved, onError }: InventoryProps) {
  const [filter, setFilter] = useState<Filter>("all");
  const [query, setQuery] = useState("");
  // Только изменённые и ещё не сохранённые значения.
  const [drafts, setDrafts] = useState<Record<number, string>>({});
  const [savingId, setSavingId] = useState<number | null>(null);

  const visible = useMemo(() => {
    const q = query.trim().toLocaleLowerCase("ru");
    return products.filter(
      (product) =>
        // Товар, который сейчас правят, не исчезает из списка.
        (matches(product, filter) || product.id in drafts) &&
        (!q || [product.name, product.sku].some((v) => (v ?? "").toLocaleLowerCase("ru").includes(q)))
    );
  }, [products, filter, query, drafts]);

  function setDraft(id: number, value: string | null) {
    setDrafts((old) => {
      const next = { ...old };
      if (value === null) delete next[id];
      else next[id] = value;
      return next;
    });
  }

  async function save(product: Product) {
    const text = (drafts[product.id] ?? "").trim();
    if (text !== "" && !/^\d{1,7}$/.test(text)) {
      onError("Остаток должен быть целым числом от 0");
      return;
    }

    setSavingId(product.id);
    try {
      onSaved(await updateProduct(product.id, { stock: text === "" ? null : Number(text) }));
      setDraft(product.id, null);
    } catch (e) {
      onError(e instanceof Error ? e.message : "Не удалось сохранить остаток");
    } finally {
      setSavingId(null);
    }
  }

  return (
    <section className="panel">
      <div className="panel-toolbar">
        <div>
          <h2>Остатки товаров</h2>
          <p>Заказ списывает товар, отмена возвращает. Пустое поле: продаётся без ограничений</p>
        </div>
        <div className="search-box">
          <Search size={17} />
          <input
            value={query}
            onChange={(event) => setQuery(event.target.value)}
            placeholder="Название или артикул"
          />
        </div>
      </div>

      <div className="orders-filters">
        {FILTERS.map((item) => (
          <button
            key={item.value}
            className={`orders-filter ${filter === item.value ? "active" : ""}`}
            onClick={() => setFilter(item.value)}
          >
            {item.label} · {products.filter((product) => matches(product, item.value)).length}
          </button>
        ))}
      </div>

      {loading ? (
        <div className="empty-state">Загружаем остатки…</div>
      ) : (
        <div className="table-wrap">
          <table>
            <thead>
              <tr>
                <th>ТОВАР</th>
                <th>АРТИКУЛ</th>
                <th>СОСТОЯНИЕ</th>
                <th>ОСТАТОК</th>
              </tr>
            </thead>
            <tbody>
              {visible.map((product) => {
                const changed = product.id in drafts;
                const value = drafts[product.id] ?? (product.stock === null ? "" : String(product.stock));
                const number = Math.max(0, Number(value) || 0);
                const busy = savingId === product.id;

                return (
                  <tr key={product.id}>
                    <td>
                      <strong>{product.name}</strong>
                    </td>
                    <td className="sku">{product.sku || "—"}</td>
                    <td>
                      <StockBadge stock={product.stock} />
                    </td>
                    <td>
                      <form
                        className="stock-editor"
                        onSubmit={(event) => {
                          event.preventDefault();
                          void save(product);
                        }}
                      >
                        <button
                          type="button"
                          className="more-btn"
                          title="Меньше"
                          disabled={busy || number === 0}
                          onClick={() => setDraft(product.id, String(number - 1))}
                        >
                          <Minus size={15} />
                        </button>
                        <input
                          inputMode="numeric"
                          aria-label={`Остаток: ${product.name}`}
                          value={value}
                          placeholder="∞"
                          disabled={busy}
                          onChange={(event) => setDraft(product.id, event.target.value)}
                        />
                        <button
                          type="button"
                          className="more-btn"
                          title="Больше"
                          disabled={busy}
                          onClick={() => setDraft(product.id, String(number + 1))}
                        >
                          <Plus size={15} />
                        </button>
                        {changed && (
                          <button type="submit" className="btn btn-primary" disabled={busy}>
                            {busy ? "Сохраняем…" : "Сохранить"}
                          </button>
                        )}
                      </form>
                    </td>
                  </tr>
                );
              })}

              {visible.length === 0 && (
                <tr>
                  <td colSpan={4}>
                    <div className="empty-state">Таких товаров нет</div>
                  </td>
                </tr>
              )}
            </tbody>
          </table>
        </div>
      )}

      <div className="panel-footer">
        <span>
          Показано: {visible.length} из {products.length}
        </span>
        <span>Остаток общий для всех размеров товара</span>
      </div>
    </section>
  );
}
