import { useEffect, useMemo, useState } from "react";
import { Search } from "lucide-react";

import { getCustomers } from "./api";
import type { Customer } from "./api";

function contact(customer: Customer) {
  if (customer.telegram_username) return `@${customer.telegram_username}`;
  if (customer.vk_user_id) return `vk.com/id${customer.vk_user_id}`;
  if (customer.telegram_user_id) return `Telegram ID ${customer.telegram_user_id}`;
  return "";
}

function money(value: string | number) {
  return new Intl.NumberFormat("ru-RU", {
    style: "currency",
    currency: "RUB",
    maximumFractionDigits: 2,
  }).format(Number(value));
}

interface CustomersProps {
  refreshKey: number;
  onError: (message: string) => void;
  onOpenOrders: (query: string) => void;
}

export default function Customers({ refreshKey, onError, onOpenOrders }: CustomersProps) {
  const [customers, setCustomers] = useState<Customer[]>([]);
  const [loading, setLoading] = useState(true);
  const [query, setQuery] = useState("");

  useEffect(() => {
    let cancelled = false;
    setLoading(true);

    getCustomers()
      .then((result) => {
        if (!cancelled) setCustomers(result);
      })
      .catch((e) => {
        if (!cancelled) onError(e instanceof Error ? e.message : "Не удалось загрузить клиентов");
      })
      .finally(() => {
        if (!cancelled) setLoading(false);
      });

    return () => {
      cancelled = true;
    };
  }, [refreshKey, onError]);

  const filtered = useMemo(() => {
    const q = query.trim().toLocaleLowerCase("ru");
    if (!q) return customers;
    return customers.filter((customer) =>
      [customer.name, customer.phone, contact(customer)].some((value) =>
        value.toLocaleLowerCase("ru").includes(q)
      )
    );
  }, [customers, query]);

  return (
    <section className="panel">
      <div className="panel-toolbar">
        <div>
          <h2>Клиенты</h2>
          <p>Все, кто оформлял заказы в Telegram, ВК или через администратора</p>
        </div>
        <div className="search-box">
          <Search size={17} />
          <input
            value={query}
            onChange={(event) => setQuery(event.target.value)}
            placeholder="Имя, телефон, @username"
          />
        </div>
      </div>

      {loading ? (
        <div className="empty-state">Загружаем клиентов…</div>
      ) : (
        <div className="table-wrap">
          <table>
            <thead>
              <tr>
                <th>КЛИЕНТ</th>
                <th>КОНТАКТЫ</th>
                <th>ЗАКАЗОВ</th>
                <th>СУММА</th>
                <th>ПОСЛЕДНИЙ ЗАКАЗ</th>
                <th>ДЕЙСТВИЯ</th>
              </tr>
            </thead>
            <tbody>
              {filtered.map((customer) => (
                <tr key={customer.key}>
                  <td>
                    <strong>{customer.name}</strong>
                  </td>
                  <td className="order-muted">
                    {[customer.phone !== "—" ? customer.phone : "", contact(customer)]
                      .filter(Boolean)
                      .join(" · ") || "—"}
                  </td>
                  <td>{customer.orders_count}</td>
                  <td className="price">{money(customer.total_spent)}</td>
                  <td>
                    №{customer.last_order_id}
                    <br />
                    <span className="order-muted">
                      {customer.last_order_at
                        ? new Date(customer.last_order_at).toLocaleDateString("ru-RU")
                        : "—"}
                    </span>
                  </td>
                  <td>
                    <button
                      className="btn btn-light"
                      onClick={() => onOpenOrders(customer.telegram_username ?? customer.name)}
                    >
                      Заказы
                    </button>
                  </td>
                </tr>
              ))}

              {filtered.length === 0 && (
                <tr>
                  <td colSpan={6}>
                    <div className="empty-state">
                      {customers.length ? "Клиенты не найдены" : "Клиентов пока нет"}
                    </div>
                  </td>
                </tr>
              )}
            </tbody>
          </table>
        </div>
      )}

      <div className="panel-footer">
        <span>
          Показано: {filtered.length} из {customers.length}
        </span>
        <span>Сумма без отменённых заказов</span>
      </div>
    </section>
  );
}
