import { useCallback, useEffect, useState } from "react";

import { RefreshCw } from "lucide-react";

import { telegramApi } from "./api";
import type { Order } from "./api";
import PaymentBlock from "./PaymentBlock";
import { DELIVERY_LABELS, STATUS_LABELS, formatDate, formatPrice } from "./utils";

interface OrdersTabProps {
  active: boolean;
  refreshKey: number;
  onRepeat: (order: Order) => void;
  onCancelled: () => void;
}

export default function OrdersTab({ active, refreshKey, onRepeat, onCancelled }: OrdersTabProps) {
  const [orders, setOrders] = useState<Order[]>([]);
  const [loading, setLoading] = useState(false);
  const [loaded, setLoaded] = useState(false);
  const [error, setError] = useState("");
  const [actionError, setActionError] = useState("");
  const [payingId, setPayingId] = useState<number | null>(null);
  // Первое нажатие «Отменить» только просит подтверждение: window.confirm работает не во всех Telegram
  const [cancelId, setCancelId] = useState<number | null>(null);
  const [busyId, setBusyId] = useState<number | null>(null);

  function replaceOrder(updated: Order) {
    setOrders((old) => old.map((item) => (item.id === updated.id ? updated : item)));
  }

  async function cancel(order: Order) {
    setBusyId(order.id);
    setActionError("");

    try {
      replaceOrder(await telegramApi.cancelOrder(order.id));
      onCancelled();
    } catch (err) {
      setActionError(err instanceof Error ? err.message : "Не удалось отменить заказ");
      void load();
    } finally {
      setBusyId(null);
      setCancelId(null);
    }
  }

  const load = useCallback(async () => {
    setLoading(true);
    setError("");

    try {
      setOrders(await telegramApi.getMyOrders());
      setLoaded(true);
    } catch (err) {
      setError(
        err instanceof Error ? err.message : "Не удалось загрузить заказы"
      );
    } finally {
      setLoading(false);
    }
  }, []);

  // Обновляем список при каждом открытии вкладки и после нового заказа.
  useEffect(() => {
    if (active) {
      void load();
    }
  }, [active, refreshKey, load]);

  return (
    <div className="tab-page">
      <div className="page-heading-row">
        <h2 className="page-title">Мои заказы</h2>

        <button
          className="icon-button"
          onClick={() => void load()}
          aria-label="Обновить"
          disabled={loading}
        >
          <RefreshCw size={18} />
        </button>
      </div>

      {loading && !loaded && (
        <div className="store-state">
          <div className="loader" />
          <p>Загружаем заказы...</p>
        </div>
      )}

      {error && <div className="form-error">{error}</div>}
      {actionError && <div className="form-error">{actionError}</div>}

      {loaded && !error && orders.length === 0 && (
        <div className="store-state">
          <h3>Заказов пока нет</h3>
          <p>Оформленные заказы появятся здесь.</p>
        </div>
      )}

      {orders.map((order) => (
        <article className="order-card" key={order.id}>
          <div className="order-card-head">
            <strong>Заказ №{order.id}</strong>
            <span className={`status-chip status-${order.status}`}>
              {STATUS_LABELS[order.status] ?? order.status}
            </span>
          </div>

          <div className="order-card-date">{formatDate(order.created_at)}</div>

          <ul className="order-card-items">
            {order.items.map((item) => (
              <li key={`${item.product_id}-${item.size ?? ""}`}>
                <span>
                  {item.product_name}
                  {item.size ? ` / ${item.size}` : ""} × {item.quantity}
                </span>
                <span>{formatPrice(item.line_total, order.currency)}</span>
              </li>
            ))}
          </ul>

          <div className="order-card-foot">
            <span>
              {DELIVERY_LABELS[order.delivery_method] ?? order.delivery_method}
              {order.address ? `, ${order.address}` : ""}
            </span>
            <strong>{formatPrice(order.total_amount, order.currency)}</strong>
          </div>

          {order.tracking_number && (
            <p className="order-tracking">
              Трек-номер: <strong>{order.tracking_number}</strong>
            </p>
          )}

          {order.payment_proof === "upload" &&
            (order.status === "pending" || order.status === "confirmed") && (
              <p className="payment-done">Чек получен</p>
            )}

          {payingId === order.id && !order.payment_proof && (
            <PaymentBlock order={order} onUpdated={replaceOrder} />
          )}

          <div className="order-actions">
            {!order.payment_proof &&
              payingId !== order.id &&
              (order.status === "pending" || order.status === "confirmed") && (
                <button onClick={() => setPayingId(order.id)}>Оплатить</button>
              )}

            <button onClick={() => onRepeat(order)}>Повторить</button>

            {order.status === "pending" &&
              !order.payment_proof &&
              (cancelId === order.id ? (
                <>
                  <button
                    className="danger"
                    disabled={busyId === order.id}
                    onClick={() => void cancel(order)}
                  >
                    Да, отменить
                  </button>
                  <button onClick={() => setCancelId(null)}>Нет</button>
                </>
              ) : (
                <button className="danger" onClick={() => setCancelId(order.id)}>
                  Отменить
                </button>
              ))}
          </div>
        </article>
      ))}
    </div>
  );
}
