import { Fragment, useCallback, useEffect, useRef, useState } from "react";
import { ChevronDown, ChevronRight, Search } from "lucide-react";

import { getOrders, getReceipt, updateOrderStatus, updateTracking } from "./api";
import type { Order, OrderStatus } from "./api";

const STATUS_LABELS: Record<OrderStatus, string> = {
  pending: "Новый",
  confirmed: "Подтверждён",
  shipped: "Отправлен",
  delivered: "Доставлен",
  cancelled: "Отменён",
};

// Какие действия доступны из каждого статуса (совпадает с правилами на сервере).
const NEXT_ACTIONS: Record<OrderStatus, { label: string; to: OrderStatus }[]> = {
  pending: [
    { label: "Подтвердить", to: "confirmed" },
    { label: "Отменить", to: "cancelled" },
  ],
  confirmed: [
    { label: "Отправлен", to: "shipped" },
    { label: "Отменить", to: "cancelled" },
  ],
  shipped: [
    { label: "Доставлен", to: "delivered" },
    { label: "Отменить", to: "cancelled" },
  ],
  delivered: [],
  cancelled: [{ label: "Вернуть в работу", to: "pending" }],
};

const DELIVERY_LABELS: Record<string, string> = {
  courier: "Курьер",
  pickup: "Самовывоз",
  post: "Почта",
};

const PAYMENT_LABELS: Record<string, string> = {
  online: "Онлайн",
  transfer: "Перевод",
};

const SOURCE_LABELS: Record<string, string> = {
  telegram_mini_app: "Telegram Mini App",
  telegram_bot: "Telegram-бот",
  vk_bot: "ВК-бот",
  web_admin: "Админ-панель",
};

function contactLine(order: Order) {
  if (order.vk_user_id) return `vk.com/id${order.vk_user_id}`;
  if (order.telegram_username) return `@${order.telegram_username}`;
  return "";
}

const FILTERS: { value: OrderStatus | ""; label: string }[] = [
  { value: "", label: "Все" },
  { value: "pending", label: "Новые" },
  { value: "confirmed", label: "Подтверждённые" },
  { value: "shipped", label: "Отправленные" },
  { value: "delivered", label: "Доставленные" },
  { value: "cancelled", label: "Отменённые" },
];

function money(value: string | number, currency = "RUB") {
  return new Intl.NumberFormat("ru-RU", {
    style: "currency",
    currency,
    maximumFractionDigits: 2,
  }).format(Number(value));
}

function formatDate(value: string | null) {
  if (!value) return "—";
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return "—";
  return date.toLocaleString("ru-RU", {
    day: "2-digit",
    month: "2-digit",
    hour: "2-digit",
    minute: "2-digit",
  });
}

function statusClass(status: OrderStatus) {
  if (status === "delivered") return "status status-active";
  if (status === "cancelled") return "status status-demo";
  if (status === "pending") return "status status-new";
  return "status status-progress";
}

const PAGE_SIZE = 50;

interface OrdersProps {
  refreshKey: number;
  initialQuery?: string;
  onError: (message: string) => void;
  onChanged?: () => void;
}

export default function Orders({ refreshKey, initialQuery = "", onError, onChanged }: OrdersProps) {
  const [orders, setOrders] = useState<Order[]>([]);
  const [loading, setLoading] = useState(true);
  const [filter, setFilter] = useState<OrderStatus | "">("");
  const [query, setQuery] = useState(initialQuery);
  const [search, setSearch] = useState(initialQuery);
  const [openId, setOpenId] = useState<number | null>(null);
  const [busyId, setBusyId] = useState<number | null>(null);

  const [hasMore, setHasMore] = useState(false);
  const [loadingMore, setLoadingMore] = useState(false);
  const lastRequest = useRef(0);

  const load = useCallback(async () => {
    const requestId = ++lastRequest.current;
    setLoading(true);
    setLoadingMore(false);
    try {
      const result = await getOrders({ status: filter, q: search, limit: PAGE_SIZE });
      // Ответ на старый фильтр, пришедший позже нового, не показываем.
      if (requestId !== lastRequest.current) return;
      setOrders(result);
      setHasMore(result.length === PAGE_SIZE);
    } catch (e) {
      if (requestId === lastRequest.current) {
        onError(e instanceof Error ? e.message : "Не удалось загрузить заказы");
      }
    } finally {
      if (requestId === lastRequest.current) setLoading(false);
    }
  }, [filter, search, onError]);

  // refreshKey меняется по кнопке «Обновить данные».
  useEffect(() => {
    void load();
  }, [load, refreshKey]);

  async function loadMore() {
    const requestId = lastRequest.current;
    setLoadingMore(true);
    try {
      const result = await getOrders({
        status: filter,
        q: search,
        limit: PAGE_SIZE,
        offset: orders.length,
      });
      if (requestId !== lastRequest.current) return;
      setOrders((old) => {
        const known = new Set(old.map((item) => item.id));
        return [...old, ...result.filter((item) => !known.has(item.id))];
      });
      setHasMore(result.length === PAGE_SIZE);
    } catch (e) {
      onError(e instanceof Error ? e.message : "Не удалось загрузить заказы");
    } finally {
      setLoadingMore(false);
    }
  }

  // Поиск запускается с небольшой задержкой после ввода.
  useEffect(() => {
    const timer = window.setTimeout(() => setSearch(query), 350);
    return () => window.clearTimeout(timer);
  }, [query]);

  async function changeStatus(order: Order, to: OrderStatus) {
    if (to === "cancelled" && !window.confirm(`Отменить заказ №${order.id}? Покупатель получит уведомление.`)) {
      return;
    }

    let tracking = "";
    if (to === "shipped" && order.delivery_method !== "pickup") {
      const answer = window.prompt(
        "Трек-номер для покупателя. Если его нет, оставьте поле пустым.",
        order.tracking_number ?? ""
      );
      if (answer === null) return;
      tracking = answer.trim();
    }

    setBusyId(order.id);
    try {
      const updated = await updateOrderStatus(order.id, to, tracking);
      setOrders((old) => old.map((item) => (item.id === updated.id ? updated : item)));
      onChanged?.();
    } catch (e) {
      onError(e instanceof Error ? e.message : "Не удалось изменить статус");
    } finally {
      setBusyId(null);
    }
  }

  async function editTracking(order: Order) {
    const answer = window.prompt("Трек-номер", order.tracking_number ?? "");
    if (answer === null || answer.trim() === (order.tracking_number ?? "")) return;

    setBusyId(order.id);
    try {
      const updated = await updateTracking(order.id, answer.trim());
      setOrders((old) => old.map((item) => (item.id === updated.id ? updated : item)));
    } catch (e) {
      onError(e instanceof Error ? e.message : "Не удалось сохранить трек-номер");
    } finally {
      setBusyId(null);
    }
  }

  async function openReceipt(order: Order) {
    // Вкладку открываем сразу по нажатию: после загрузки браузер счёл бы её всплывающей рекламой.
    const tab = window.open("", "_blank");
    try {
      const url = URL.createObjectURL(await getReceipt(order.id));
      if (tab) tab.location.href = url;
      else window.location.href = url;
      window.setTimeout(() => URL.revokeObjectURL(url), 60_000);
    } catch (e) {
      tab?.close();
      onError(e instanceof Error ? e.message : "Не удалось открыть чек");
    }
  }

  return (
    <section className="panel">
      <div className="panel-toolbar">
        <div>
          <h2>Заказы</h2>
          <p>Покупатель получает уведомление в Telegram при смене статуса</p>
        </div>

        <div className="search-box">
          <Search size={17} />
          <input
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            placeholder="Номер, имя, телефон, @username"
          />
        </div>
      </div>

      <div className="orders-filters">
        {FILTERS.map((item) => (
          <button
            key={item.value || "all"}
            className={`orders-filter ${filter === item.value ? "active" : ""}`}
            onClick={() => setFilter(item.value)}
          >
            {item.label}
          </button>
        ))}
      </div>

      {loading ? (
        <div className="empty-state">Загружаем заказы…</div>
      ) : (
        <div className="table-wrap">
          <table>
            <thead>
              <tr>
                <th></th>
                <th>ЗАКАЗ</th>
                <th>ПОКУПАТЕЛЬ</th>
                <th>СУММА</th>
                <th>СТАТУС</th>
                <th>ДЕЙСТВИЯ</th>
              </tr>
            </thead>
            <tbody>
              {orders.map((order) => {
                const isOpen = openId === order.id;
                return (
                  <Fragment key={order.id}>
                    <tr>
                      <td>
                        <button
                          className="more-btn"
                          title="Подробнее"
                          onClick={() => setOpenId(isOpen ? null : order.id)}
                        >
                          {isOpen ? <ChevronDown size={17} /> : <ChevronRight size={17} />}
                        </button>
                      </td>
                      <td>
                        <strong>№{order.id}</strong>
                        <br />
                        <span className="order-muted">{formatDate(order.created_at)}</span>
                      </td>
                      <td>
                        <strong>{order.customer_name}</strong>
                        <br />
                        <span className="order-muted">
                          {[order.phone !== "—" ? order.phone : "", contactLine(order)]
                            .filter(Boolean)
                            .join(" · ")}
                        </span>
                      </td>
                      <td className="price">{money(order.total_amount, order.currency)}</td>
                      <td>
                        <span className={statusClass(order.status)}>
                          {STATUS_LABELS[order.status] ?? order.status}
                        </span>
                        {order.payment_proof && (
                          <>
                            <br />
                            <span className="order-muted">есть чек</span>
                          </>
                        )}
                      </td>
                      <td>
                        <div className="heading-actions">
                          {NEXT_ACTIONS[order.status]?.map((action) => (
                            <button
                              key={action.to}
                              className="btn btn-light"
                              disabled={busyId === order.id}
                              onClick={() => void changeStatus(order, action.to)}
                            >
                              {action.label}
                            </button>
                          ))}
                        </div>
                      </td>
                    </tr>

                    {isOpen && (
                      <tr className="order-details-row">
                        <td colSpan={6}>
                          <div className="order-details">
                            <div>
                              <h4>Доставка и оплата</h4>
                              {order.delivery_method !== "chat" && (
                                <p>
                                  {DELIVERY_LABELS[order.delivery_method] ?? order.delivery_method},{" "}
                                  {order.city}
                                  {order.address ? `, ${order.address}` : ""}
                                </p>
                              )}
                              <p>
                                Оплата:{" "}
                                {order.payment_method === "receipt"
                                  ? "по чеку (чек у покупателя в чате и у администратора)"
                                  : (PAYMENT_LABELS[order.payment_method] ?? order.payment_method)}
                              </p>
                              {order.payment_proof === "upload" && (
                                <button
                                  className="btn btn-light"
                                  onClick={() => void openReceipt(order)}
                                >
                                  Открыть чек
                                </button>
                              )}
                              {order.delivery_method !== "pickup" && (
                                <p>
                                  Трек-номер: {order.tracking_number || "не указан"}{" "}
                                  <button
                                    className="link-button"
                                    disabled={busyId === order.id}
                                    onClick={() => void editTracking(order)}
                                  >
                                    {order.tracking_number ? "Изменить" : "Добавить"}
                                  </button>
                                </p>
                              )}
                              <p>Источник: {SOURCE_LABELS[order.source] ?? order.source}</p>
                              {order.comment && <p>Комментарий: {order.comment}</p>}
                            </div>

                            <div>
                              <h4>Состав заказа</h4>
                              {order.items.map((item) => (
                                <p key={`${item.product_id}-${item.size ?? ""}`}>
                                  {item.product_name}
                                  {item.size ? ` / ${item.size}` : ""} × {item.quantity} —{" "}
                                  {money(item.line_total, order.currency)}
                                </p>
                              ))}
                            </div>
                          </div>
                        </td>
                      </tr>
                    )}
                  </Fragment>
                );
              })}

              {orders.length === 0 && (
                <tr>
                  <td colSpan={6}>
                    <div className="empty-state">
                      {search || filter ? "По фильтру заказов нет" : "Заказов пока нет"}
                    </div>
                  </td>
                </tr>
              )}
            </tbody>
          </table>
        </div>
      )}

      {!loading && hasMore && (
        <div className="load-more">
          <button className="btn btn-light" disabled={loadingMore} onClick={() => void loadMore()}>
            {loadingMore ? "Загружаем…" : "Показать ещё"}
          </button>
        </div>
      )}

      <div className="panel-footer">
        <span>Показано: {orders.length}</span>
        <span>Источник: VITA STORE API</span>
      </div>
    </section>
  );
}
