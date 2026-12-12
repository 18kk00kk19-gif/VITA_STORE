import { useEffect, useRef, useState } from "react";
import type { FormEvent } from "react";
import { ImageUp, LogOut, Trash2 } from "lucide-react";

import { changePassword, deletePaymentQr, getPaymentQr, uploadPaymentQr } from "./api";
import type { Admin, VkStatus } from "./api";

interface SettingsPageProps {
  admin: Admin;
  vkStatus: VkStatus | null;
  onLogout: () => void;
  onNotice: (message: string) => void;
  onError: (message: string) => void;
}

function State({ on, yes, no }: { on: boolean; yes: string; no: string }) {
  return <span className={`status ${on ? "status-active" : "status-demo"}`}>{on ? yes : no}</span>;
}

type Messages = Pick<SettingsPageProps, "onNotice" | "onError">;

function PaymentQr({ onNotice, onError }: Messages) {
  const inputRef = useRef<HTMLInputElement>(null);
  const [preview, setPreview] = useState<string | null>(null);
  const [version, setVersion] = useState(0);
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    let cancelled = false;
    let objectUrl = "";

    getPaymentQr()
      .then((blob) => {
        if (cancelled) return;
        objectUrl = blob ? URL.createObjectURL(blob) : "";
        setPreview(objectUrl || null);
      })
      .catch((e) => {
        if (!cancelled) onError(e instanceof Error ? e.message : "Не удалось загрузить QR-код");
      })
      .finally(() => {
        if (!cancelled) setLoading(false);
      });

    return () => {
      cancelled = true;
      if (objectUrl) URL.revokeObjectURL(objectUrl);
    };
  }, [version, onError]);

  async function run(action: () => Promise<void>, message: string) {
    setBusy(true);
    onError("");
    try {
      await action();
      setVersion((old) => old + 1);
      onNotice(message);
    } catch (e) {
      onError(e instanceof Error ? e.message : "Не удалось сохранить QR-код");
    } finally {
      setBusy(false);
    }
  }

  return (
    <>
      <h2>QR-код для оплаты через СБП</h2>
      <p className="order-muted">
        Боты в Telegram и ВК показывают его покупателю при оплате. Проверьте код своим банком перед
        загрузкой.
      </p>

      {preview && <img className="qr-preview" src={preview} alt="QR-код для оплаты" />}
      {!preview && !loading && (
        <p className="status status-warn">QR-код не загружен: покупатели его не видят</p>
      )}

      <input
        ref={inputRef}
        id="qr-file"
        type="file"
        accept="image/png,image/jpeg,image/webp"
        hidden
        onChange={(event) => {
          const file = event.target.files?.[0];
          event.target.value = "";
          if (file) void run(() => uploadPaymentQr(file), "QR-код сохранён: боты уже показывают его");
        }}
      />
      <div className="photo-actions">
        <button className="btn btn-light" disabled={busy} onClick={() => inputRef.current?.click()}>
          <ImageUp size={16} /> {busy ? "Сохраняем…" : preview ? "Заменить QR-код" : "Загрузить QR-код"}
        </button>
        {preview && (
          <button
            className="btn btn-light"
            disabled={busy}
            onClick={() => {
              if (window.confirm("Удалить QR-код? Покупатели не смогут оплатить по нему.")) {
                void run(deletePaymentQr, "QR-код удалён");
              }
            }}
          >
            <Trash2 size={15} /> Удалить
          </button>
        )}
      </div>
    </>
  );
}

function PasswordForm({ onNotice, onError }: Messages) {
  const [current, setCurrent] = useState("");
  const [next, setNext] = useState("");
  const [repeat, setRepeat] = useState("");
  const [busy, setBusy] = useState(false);

  async function submit(event: FormEvent) {
    event.preventDefault();
    onError("");

    if (next !== repeat) {
      onError("Новые пароли не совпадают");
      return;
    }

    setBusy(true);
    try {
      await changePassword(current, next);
      setCurrent("");
      setNext("");
      setRepeat("");
      onNotice("Пароль изменён. При следующем входе используйте новый");
    } catch (e) {
      onError(e instanceof Error ? e.message : "Не удалось изменить пароль");
    } finally {
      setBusy(false);
    }
  }

  return (
    <>
      <h2>Смена пароля</h2>
      <form className="password-form" onSubmit={submit}>
        <label>
          Текущий пароль
          <input
            type="password"
            autoComplete="current-password"
            value={current}
            onChange={(event) => setCurrent(event.target.value)}
            required
          />
        </label>
        <label>
          Новый пароль, от 10 символов
          <input
            type="password"
            autoComplete="new-password"
            minLength={10}
            value={next}
            onChange={(event) => setNext(event.target.value)}
            required
          />
        </label>
        <label>
          Новый пароль ещё раз
          <input
            type="password"
            autoComplete="new-password"
            minLength={10}
            value={repeat}
            onChange={(event) => setRepeat(event.target.value)}
            required
          />
        </label>
        <button className="btn btn-primary" disabled={busy}>
          {busy ? "Сохраняем…" : "Изменить пароль"}
        </button>
      </form>
    </>
  );
}

export default function SettingsPage({ admin, vkStatus, onLogout, onNotice, onError }: SettingsPageProps) {
  return (
    <div className="settings-grid">
      <section className="panel settings-panel">
        <PaymentQr onNotice={onNotice} onError={onError} />
      </section>

      <section className="panel settings-panel">
        <h2>Администратор</h2>
        <div className="settings-row">
          <span>Вы вошли как</span>
          <strong>{admin.username}</strong>
        </div>
        <button className="btn btn-light" onClick={onLogout}>
          <LogOut size={15} /> Выйти
        </button>
        <PasswordForm onNotice={onNotice} onError={onError} />
      </section>

      <section className="panel settings-panel">
        <h2>ВК Маркет</h2>
        {vkStatus ? (
          <>
            <div className="settings-row">
              <span>Импорт товаров из ВК</span>
              <State on={vkStatus.import_ready} yes="Готов" no="Не настроен" />
            </div>
            <div className="settings-row">
              <span>Отправка товаров в ВК</span>
              <State on={vkStatus.push_ready} yes="Готова" no="Не настроена" />
            </div>
            {vkStatus.missing.length > 0 && (
              <p className="order-muted">
                Чтобы включить, заполните на сервере в файле backend/.env: {vkStatus.missing.join(", ")}
              </p>
            )}
          </>
        ) : (
          <p className="order-muted">Не удалось получить состояние. Нажмите «Обновить данные».</p>
        )}
      </section>
    </div>
  );
}
