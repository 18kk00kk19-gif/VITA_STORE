import { useRef, useState } from "react";
import type { DragEvent } from "react";
import { ImageUp, Package, Trash2 } from "lucide-react";

import { uploadProductPhoto } from "./api";

const MAX_SIDE = 1600;
const TARGET_BYTES = 900 * 1024;

// Уменьшаем фото прямо в браузере: снимок с телефона на 5–8 МБ превращается в несколько сотен КБ,
// быстрее загружается и не нагружает сервер.
async function shrinkPhoto(file: File): Promise<Blob> {
  let bitmap: ImageBitmap;

  try {
    bitmap = await createImageBitmap(file, { imageOrientation: "from-image" });
  } catch {
    throw new Error("Не удалось открыть фото. Подойдут файлы JPG, PNG и WEBP");
  }

  const scale = Math.min(1, MAX_SIDE / Math.max(bitmap.width, bitmap.height));
  const canvas = document.createElement("canvas");
  canvas.width = Math.max(1, Math.round(bitmap.width * scale));
  canvas.height = Math.max(1, Math.round(bitmap.height * scale));

  const context = canvas.getContext("2d");
  if (!context) throw new Error("Браузер не смог обработать фото");

  context.fillStyle = "#fff";
  context.fillRect(0, 0, canvas.width, canvas.height);
  context.drawImage(bitmap, 0, 0, canvas.width, canvas.height);
  bitmap.close();

  let result: Blob | null = null;
  for (const quality of [0.88, 0.75, 0.6, 0.45]) {
    result = await new Promise<Blob | null>((resolve) =>
      canvas.toBlob(resolve, "image/jpeg", quality)
    );
    if (result && result.size <= TARGET_BYTES) break;
  }

  if (!result) throw new Error("Браузер не смог обработать фото");
  return result;
}

interface PhotoFieldProps {
  value: string;
  onChange: (url: string) => void;
  onBusyChange: (busy: boolean) => void;
}

export default function PhotoField({ value, onChange, onBusyChange }: PhotoFieldProps) {
  const inputRef = useRef<HTMLInputElement>(null);
  const [uploading, setUploading] = useState(false);
  const [dragging, setDragging] = useState(false);
  const [error, setError] = useState("");
  const [brokenUrl, setBrokenUrl] = useState("");

  const url = value.trim();

  async function upload(file: File | undefined) {
    if (!file || uploading) return;

    setUploading(true);
    onBusyChange(true);
    setError("");

    try {
      const { url: uploaded } = await uploadProductPhoto(await shrinkPhoto(file));
      onChange(uploaded);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Не удалось загрузить фото");
    } finally {
      setUploading(false);
      onBusyChange(false);
    }
  }

  function handleDrop(event: DragEvent) {
    event.preventDefault();
    setDragging(false);
    void upload(event.dataTransfer.files[0]);
  }

  return (
    <>
      <div
        className={`product-image-preview ${dragging ? "dragging" : ""}`}
        onDragOver={(event) => {
          event.preventDefault();
          setDragging(true);
        }}
        onDragLeave={() => setDragging(false)}
        onDrop={handleDrop}
      >
        {url && brokenUrl !== url ? (
          <img src={url} alt="Предпросмотр товара" onError={() => setBrokenUrl(url)} />
        ) : (
          <div className="image-placeholder">
            <Package size={36} />
            <span>{url ? "Фото по этой ссылке не открывается" : "Перетащите фото сюда"}</span>
          </div>
        )}
      </div>

      <input
        ref={inputRef}
        id="product-photo-file"
        type="file"
        accept="image/jpeg,image/png,image/webp"
        hidden
        onChange={(event) => {
          const file = event.target.files?.[0];
          event.target.value = ""; // чтобы можно было выбрать тот же файл ещё раз
          void upload(file);
        }}
      />

      <div className="photo-actions">
        <button
          type="button"
          className="btn btn-light"
          disabled={uploading}
          onClick={() => inputRef.current?.click()}
        >
          <ImageUp size={16} /> {uploading ? "Загружаем…" : url ? "Заменить фото" : "Загрузить фото"}
        </button>

        {url && (
          <button
            type="button"
            className="btn btn-light"
            disabled={uploading}
            onClick={() => onChange("")}
          >
            <Trash2 size={15} /> Убрать
          </button>
        )}
      </div>

      {error && (
        <div className="field-error" role="alert">
          {error}
        </div>
      )}

      <div className="editor-field">
        <label htmlFor="product-image">Или ссылка на изображение</label>
        <input
          id="product-image"
          type="url"
          value={value}
          onChange={(event) => onChange(event.target.value)}
          placeholder="https://example.com/image.jpg"
          maxLength={500}
        />
        <span className="field-hint">JPG, PNG или WEBP. Для ВК Маркета нужно фото не меньше 400×400</span>
      </div>
    </>
  );
}
