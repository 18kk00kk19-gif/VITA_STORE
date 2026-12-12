import { LogOut } from "lucide-react";

import type { Admin, VkStatus } from "./api";

interface SettingsPageProps {
  admin: Admin;
  vkStatus: VkStatus | null;
  onLogout: () => void;
}

function State({ on, yes, no }: { on: boolean; yes: string; no: string }) {
  return <span className={`status ${on ? "status-active" : "status-demo"}`}>{on ? yes : no}</span>;
}

export default function SettingsPage({ admin, vkStatus, onLogout }: SettingsPageProps) {
  return (
    <section className="panel settings-panel">
      <h2>Администратор</h2>
      <div className="settings-row">
        <span>Вы вошли как</span>
        <strong>{admin.username}</strong>
      </div>
      <button className="btn btn-light" onClick={onLogout}>
        <LogOut size={15} /> Выйти
      </button>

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
  );
}
