import { useCallback, useEffect, useState } from "react";

import { RefreshCw } from "lucide-react";

import { telegramApi } from "./api";
import type { Order } from "./api";
import { DELIVERY_LABELS, STATUS_LABELS, formatDate, formatPrice } from "./utils";

interface OrdersTabProps {
  active: boolean;
  refreshKey: number;
}

export default function OrdersTab({ active, refreshKey }: OrdersTabProps) {
  const [orders, setOrders] = useState<Order[]>([]);
  const [loading, setLoading] = useState(false);
  const [loaded, setLoaded] = useState(false);
  const [error, setError] = useState("");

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
        </article>
      ))}
    </div>
  );
}
