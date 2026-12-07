import { useRef, useState } from "react";
import type { FormEvent } from "react";

import { ArrowLeft } from "lucide-react";

import { telegramApi } from "./api";
import type { Order, OrderPayload, Product, TelegramUser } from "./api";
import { loadProfile, saveProfile } from "./cart";
import { DELIVERY_LABELS, formatPrice, haptic } from "./utils";

export interface CartItem {
  product: Product;
  quantity: number;
  size: string | null;
}

interface CheckoutProps {
  items: CartItem[];
  total: number;
  user: TelegramUser | null;
  onBack: () => void;
  onDone: (order: Order) => void;
}

function newKey(): string {
  if (typeof crypto !== "undefined" && "randomUUID" in crypto) {
    return crypto.randomUUID();
  }

  return `${Date.now()}-${Math.random().toString(36).slice(2)}`;
}

export default function Checkout({
  items,
  total,
  user,
  onBack,
  onDone,
}: CheckoutProps) {
  const saved = loadProfile();

  const [name, setName] = useState(
    saved.name ||
      [user?.first_name, user?.last_name].filter(Boolean).join(" ")
  );
  const [phone, setPhone] = useState(saved.phone);
  const [city, setCity] = useState(saved.city || "Санкт-Петербург");
  const [delivery, setDelivery] =
    useState<OrderPayload["delivery_method"]>("courier");
  const [address, setAddress] = useState(saved.address);
  const [payment, setPayment] =
    useState<OrderPayload["payment_method"]>("transfer");
  const [comment, setComment] = useState("");

  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState("");

  // Один и тот же ключ для повторной отправки того же заказа: если ответ потерялся
  // из-за плохой связи, сервер не создаст дубль.
  const keyRef = useRef({ signature: "", key: "" });

  const needsAddress = delivery !== "pickup";

  async function handleSubmit(event: FormEvent) {
    event.preventDefault();

    if (submitting) return;

    const phoneDigits = phone.replace(/\D/g, "");

    if (name.trim().length < 2) {
      setError("Укажите имя");
      return;
    }

    if (phoneDigits.length < 10) {
      setError("Укажите телефон полностью, не менее 10 цифр");
      return;
    }

    if (city.trim().length < 2) {
      setError("Укажите город");
      return;
    }

    if (needsAddress && !address.trim()) {
      setError("Укажите адрес доставки");
      return;
    }

    const payload: OrderPayload = {
      customer_name: name.trim(),
      phone: phone.trim(),
      city: city.trim(),
      delivery_method: delivery,
      payment_method: payment,
      address: needsAddress ? address.trim() : null,
      comment: comment.trim() || null,
      items: items.map((item) => ({
        product_id: item.product.id,
        quantity: item.quantity,
        size: item.size,
      })),
    };

    const signature = JSON.stringify(payload);

    if (keyRef.current.signature !== signature) {
      keyRef.current = { signature, key: newKey() };
    }

    setError("");
    setSubmitting(true);

    try {
      const order = await telegramApi.createOrder(payload, keyRef.current.key);

      saveProfile({
        name: payload.customer_name,
        phone: payload.phone,
        city: payload.city,
        address: address.trim(),
      });

      haptic("success");
      onDone(order);
    } catch (err) {
      haptic("error");
      setError(
        err instanceof Error ? err.message : "Не удалось оформить заказ"
      );
      setSubmitting(false);
    }
  }

  return (
    <div className="tab-page">
      <button className="back-link" onClick={onBack} type="button">
        <ArrowLeft size={18} />
        Назад в корзину
      </button>

      <h2 className="page-title">Оформление заказа</h2>

      <form onSubmit={handleSubmit} className="checkout-form">
        <label className="form-field">
          Имя
          <input
            value={name}
            onChange={(e) => setName(e.target.value)}
            autoComplete="name"
            maxLength={120}
          />
        </label>

        <label className="form-field">
          Телефон
          <input
            value={phone}
            onChange={(e) => setPhone(e.target.value)}
            type="tel"
            inputMode="tel"
            autoComplete="tel"
            placeholder="+7 900 000-00-00"
            maxLength={40}
          />
        </label>

        <label className="form-field">
          Город
          <input
            value={city}
            onChange={(e) => setCity(e.target.value)}
            autoComplete="address-level2"
            maxLength={100}
          />
        </label>

        <label className="form-field">
          Способ получения
          <select
            value={delivery}
            onChange={(e) =>
              setDelivery(e.target.value as OrderPayload["delivery_method"])
            }
          >
            {Object.entries(DELIVERY_LABELS).map(([value, label]) => (
              <option key={value} value={value}>
                {label}
              </option>
            ))}
          </select>
        </label>

        {needsAddress && (
          <label className="form-field">
            Адрес доставки
            <input
              value={address}
              onChange={(e) => setAddress(e.target.value)}
              autoComplete="street-address"
              placeholder="Улица, дом, квартира"
              maxLength={300}
            />
          </label>
        )}

        <label className="form-field">
          Оплата
          <select
            value={payment}
            onChange={(e) =>
              setPayment(e.target.value as OrderPayload["payment_method"])
            }
          >
            <option value="transfer">Переводом</option>
            <option value="online">Онлайн</option>
          </select>
          <small>Способ и реквизиты оплаты мы уточним после подтверждения заказа.</small>
        </label>

        <label className="form-field">
          Комментарий
          <textarea
            value={comment}
            onChange={(e) => setComment(e.target.value)}
            rows={2}
            maxLength={500}
            placeholder="Необязательно"
          />
        </label>

        <div className="checkout-summary">
          {items.map((item) => (
            <div key={`${item.product.id}-${item.size ?? ""}`} className="summary-row">
              <span>
                {item.product.name}
                {item.size ? ` / ${item.size}` : ""} × {item.quantity}
              </span>
              <span>
                {formatPrice(
                  Number(item.product.price) * item.quantity,
                  item.product.currency
                )}
              </span>
            </div>
          ))}

          <div className="summary-row summary-total">
            <span>Итого</span>
            <span>{formatPrice(total)}</span>
          </div>
        </div>

        {error && <div className="form-error">{error}</div>}

        <button className="primary-button" type="submit" disabled={submitting}>
          {submitting ? "Отправляем…" : "Оформить заказ"}
        </button>
      </form>
    </div>
  );
}
