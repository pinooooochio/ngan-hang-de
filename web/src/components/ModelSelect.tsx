import { useEffect, useState } from "react";
import type { AiModel } from "../api";

const KEY = "nhd:ai-model";
const EVENT = "nhd:ai-model";

/** Mô hình AI đã chọn (lưu trong trình duyệt, dùng chung các trang sinh). null = mặc định của máy chủ. */
export function chosenModel(): string | null {
  try {
    return localStorage.getItem(KEY);
  } catch {
    return null;
  }
}

function save(id: string | null) {
  try {
    if (id) localStorage.setItem(KEY, id);
    else localStorage.removeItem(KEY);
  } catch {
    /* trình duyệt chặn lưu: dùng mặc định */
  }
  window.dispatchEvent(new Event(EVENT));
}

/** Tên hãng của mô hình đang chọn ("Claude", "Gemini", "DeepSeek") để ghi trên nút. */
export function useModelName(models: AiModel[] | undefined, fallback: string | undefined): string {
  const [id, setId] = useState(chosenModel);
  useEffect(() => {
    const on = () => setId(chosenModel());
    window.addEventListener(EVENT, on);
    return () => window.removeEventListener(EVENT, on);
  }, []);
  const m = models?.find((x) => x.id === id) ?? models?.find((x) => x.id === fallback) ?? models?.[0];
  return m ? m.label.split(" · ")[0] : "AI";
}

/** Ô chọn mô hình AI (Claude / Gemini / DeepSeek) có khoá API trên máy chủ. */
export default function ModelSelect({ models, fallback }: { models?: AiModel[]; fallback?: string }) {
  const [id, setId] = useState(chosenModel);
  useEffect(() => {
    const on = () => setId(chosenModel());
    window.addEventListener(EVENT, on);
    return () => window.removeEventListener(EVENT, on);
  }, []);
  // mô hình đã lưu không còn trên máy chủ: về mặc định
  useEffect(() => {
    if (models && id && !models.some((m) => m.id === id)) save(null);
  }, [models, id]);
  if (!models || models.length < 2) return null;
  const value = models.some((m) => m.id === id) ? id! : fallback && models.some((m) => m.id === fallback) ? fallback : models[0].id;
  return (
    <label className="inline model-select" title="Mô hình AI dùng cho các lần sinh gửi từ trình duyệt này">
      Mô hình
      <select value={value} onChange={(e) => save(e.target.value === fallback ? null : e.target.value)}>
        {models.map((m) => (
          <option key={m.id} value={m.id}>
            {m.label}
          </option>
        ))}
      </select>
    </label>
  );
}
