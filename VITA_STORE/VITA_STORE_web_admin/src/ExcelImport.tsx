import { useRef, useState } from "react";
import { Download, FileSpreadsheet, X } from "lucide-react";

import { downloadImportTemplate, importProducts } from "./api";
import type { ProductImportResult } from "./api";

interface ExcelImportProps {
  onClose: () => void;
  onImported: (message: string) => void;
}

export default function ExcelImport({ onClose, onImported }: ExcelImportProps) {
  const inputRef = useRef<HTMLInputElement>(null);
  const [file, setFile] = useState<File | null>(null);
  const [preview, setPreview] = useState<ProductImportResult | null>(null);
  const [busy, setBusy] = useState<"" | "template" | "check" | "import">("");
  const [error, setError] = useState("");

  async function run(step: "template" | "check" | "import", action: () => Promise<void>) {
    setBusy(step);
    setError("");
    try {
      await action();
    } catch (e) {
      setError(e instanceof Error ? e.message : "Не удалось обработать файл");
    } finally {
      setBusy("");
    }
  }

  // Сначала файл только проверяется: каталог меняется после подтверждения.
  function check(selected: File | undefined) {
    if (!selected) return;
    setFile(selected);
    setPreview(null);
    void run("check", async () => setPreview(await importProducts(selected, true)));
  }

  function confirmImport() {
    if (!file) return;
    void run("import", async () => {
      const result = await importProducts(file, false);
      onImported(
        `Импорт завершён. Добавлено: ${result.created}, обновлено: ${result.updated}` +
          (result.unchanged ? `, без изменений: ${result.unchanged}` : "") +
          (result.errors.length ? `, пропущено строк с ошибками: ${result.errors.length}` : "") +
          (result.created ? ". Новые товары созданы черновиками: опубликуйте их в карточке товара" : "")
      );
    });
  }

  const changes = preview ? preview.created + preview.updated : 0;

  return (
    <section className="panel import-panel">
      <div className="import-header">
        <div>
          <h2>Импорт товаров из Excel</h2>
          <p>
            Существующие товары обновятся по артикулу, новые добавятся черновиками. Пустые ячейки
            ничего не стирают.
          </p>
        </div>
        <button type="button" className="more-btn" title="Закрыть" onClick={onClose}>
          <X size={18} />
        </button>
      </div>

      <input
        ref={inputRef}
        id="excel-file"
        type="file"
        accept=".xlsx,application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
        hidden
        onChange={(event) => {
          const selected = event.target.files?.[0];
          event.target.value = "";
          check(selected);
        }}
      />

      <div className="import-actions">
        <button
          type="button"
          className="btn btn-light"
          disabled={busy !== ""}
          onClick={() => void run("template", downloadImportTemplate)}
        >
          <Download size={16} /> {busy === "template" ? "Скачиваем…" : "Скачать шаблон"}
        </button>
        <button
          type="button"
          className={`btn ${preview ? "btn-light" : "btn-primary"}`}
          disabled={busy !== ""}
          onClick={() => inputRef.current?.click()}
        >
          <FileSpreadsheet size={16} />
          {busy === "check" ? "Проверяем…" : file ? "Выбрать другой файл" : "Выбрать файл"}
        </button>
        {file && <span className="order-muted">{file.name}</span>}
      </div>

      {error && (
        <div className="field-error" role="alert">
          {error}
        </div>
      )}

      {preview && (
        <div className="import-preview">
          <div className="import-summary">
            <span>
              Новых товаров: <strong>{preview.created}</strong>
            </span>
            <span>
              Будет обновлено: <strong>{preview.updated}</strong>
            </span>
            <span>
              Без изменений: <strong>{preview.unchanged}</strong>
            </span>
            <span>
              Строк с ошибками: <strong>{preview.errors.length}</strong>
            </span>
          </div>

          {preview.new_categories.length > 0 && (
            <p>Будут созданы категории: {preview.new_categories.join(", ")}</p>
          )}
          {preview.new_brands.length > 0 && (
            <p>Будут созданы бренды: {preview.new_brands.join(", ")}</p>
          )}

          {preview.errors.length > 0 && (
            <>
              <p>Эти строки будут пропущены:</p>
              <ul className="import-errors">
                {preview.errors.map((item) => (
                  <li key={item.row}>
                    <strong>Строка {item.row}:</strong> {item.message}
                  </li>
                ))}
              </ul>
            </>
          )}

          <button
            type="button"
            className="btn btn-primary"
            disabled={busy !== "" || changes === 0}
            onClick={confirmImport}
          >
            {busy === "import"
              ? "Импортируем…"
              : changes
                ? `Импортировать товары (${changes})`
                : "Нечего импортировать"}
          </button>
        </div>
      )}
    </section>
  );
}
