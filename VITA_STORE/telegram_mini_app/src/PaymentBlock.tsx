import { useEffect, useRef, useState } from "react";

import { Copy, Paperclip } from "lucide-react";

import { telegramApi } from "./api";
import type { Order, PaymentInfo } from "./api";
import { formatPrice, haptic, preparePhoto } from "./utils";

interface PaymentBlockProps {
  order: Order;
  onUpdated: (order: Order) => void;
}

// Реквизиты, QR-код и загрузка чека для одного заказа.
export default function PaymentBlock({ order, onUpdated }: PaymentBlockProps) {
  const inputRef = useRef<HTMLInputElement>(null);
  const [info, setInfo] = useState<PaymentInfo | null>(null);
  const [qrUrl, setQrUrl] = useState("");
  const [copied, setCopied] = useState(false);
  const [sending, setSending] = useState(false);
  const [error, setError] = useState("");

  useEffect(() => {
    let cancelled = false;
    let objectUrl = "";

    telegramApi
      .getPayment()
      .then(async (loaded) => {
        if (cancelled) return;
        setInfo(loaded);
        if (!loaded.has_qr) return;

        const blob = await telegramApi.getPaymentQr();
        if (cancelled) return;
        objectUrl = URL.createObjectURL(blob);
        setQrUrl(objectUrl);
      })
      .catch((err) => {
        if (!cancelled) {
          setError(err instanceof Error ? err.message : "Не удалось загрузить реквизиты");
        }
      });

    return () => {
      cancelled = true;
      if (objectUrl) URL.revokeObjectURL(objectUrl);
    };
  }, []);

  async function copy(text: string) {
    try {
      await navigator.clipboard.writeText(text);
      setCopied(true);
      haptic("light");
    } catch {
      setError("Не удалось скопировать. Выделите текст вручную");
    }
  }

  async function send(file: File) {
    setSending(true);
    setError("");

    try {
      onUpdated(await telegramApi.uploadReceipt(order.id, await preparePhoto(file)));
      haptic("success");
    } catch (err) {
      haptic("error");
      setError(err instanceof Error ? err.message : "Не удалось отправить чек");
    } finally {
      setSending(false);
    }
  }

  if (order.payment_proof) {
    return <p className="payment-done">Чек получен, проверяем оплату</p>;
  }

  return (
    <div className="payment-block">
      <strong>К оплате: {formatPrice(order.total_amount, order.currency)}</strong>

      {info?.text && (
        <>
          <p className="payment-text">{info.text}</p>
          <button type="button" className="payment-link" onClick={() => void copy(info.text)}>
            <Copy size={15} /> {copied ? "Скопировано" : "Скопировать реквизиты"}
          </button>
        </>
      )}

      {qrUrl && <img className="payment-qr" src={qrUrl} alt="QR-код для оплаты через СБП" />}

      {info && !info.text && !info.has_qr && (
        <p className="payment-text">Реквизиты пришлём после подтверждения заказа.</p>
      )}

      <input
        ref={inputRef}
        type="file"
        accept="image/*,application/pdf"
        hidden
        onChange={(event) => {
          const file = event.target.files?.[0];
          event.target.value = "";
          if (file) void send(file);
        }}
      />
      <button
        type="button"
        className="primary-button"
        disabled={sending}
        onClick={() => inputRef.current?.click()}
      >
        <Paperclip size={16} /> {sending ? "Отправляем…" : "Приложить чек"}
      </button>

      {error && <div className="form-error">{error}</div>}
    </div>
  );
}
