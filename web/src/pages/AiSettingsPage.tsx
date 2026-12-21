import { useEffect, useState } from "react";
import { api, type AiProviderSettings, type AiSettings } from "../api";

const LINKS: Record<string, { url: string; text: string }> = {
  claude: { url: "https://console.anthropic.com/settings/keys", text: "console.anthropic.com" },
  gemini: { url: "https://aistudio.google.com/apikey", text: "aistudio.google.com" },
  deepseek: { url: "https://platform.deepseek.com/api_keys", text: "platform.deepseek.com" },
};

const SOURCE: Record<string, string> = { web: "đã nhập ở đây", env: "lấy từ file .env" };

/** Một hãng: nhập / đổi / xoá khoá, sửa danh sách mô hình, thử kết nối. */
function ProviderCard({ p, onSaved }: { p: AiProviderSettings; onSaved: (s: AiSettings) => void }) {
  const [key, setKey] = useState("");
  const [models, setModels] = useState(p.models.join(", "));
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState<{ ok: boolean; text: string } | null>(null);

  useEffect(() => setModels(p.models.join(", ")), [p.models]);

  const run = async (fn: () => Promise<string>) => {
    setBusy(true);
    setMsg(null);
    try {
      setMsg({ ok: true, text: await fn() });
    } catch (e) {
      setMsg({ ok: false, text: String((e as Error).message) });
    } finally {
      setBusy(false);
    }
  };
  const saveKey = (value: string) =>
    run(async () => {
      onSaved(await api.saveAiSettings({ provider: p.id, key: value }));
      setKey("");
      return value ? "Đã lưu khoá." : "Đã xoá khoá nhập ở đây.";
    });
  const saveModels = (value: string) =>
    run(async () => {
      onSaved(await api.saveAiSettings({ provider: p.id, models: value }));
      return value ? "Đã lưu danh sách mô hình." : "Đã về danh sách mặc định.";
    });
  const test = () =>
    run(async () => {
      const r = await api.testAi({ provider: p.id, model: p.models[0] });
      return `Kết nối được (${r.model} trả lời: "${r.reply}").`;
    });

  return (
    <section className="section-card ai-provider">
      <div className="toolbar">
        <h3>{p.name}</h3>
        <span className={`badge ${p.source ? "approved" : ""}`}>
          {p.source ? `Có khoá ${p.hint ?? ""} · ${SOURCE[p.source]}` : "Chưa có khoá"}
        </span>
      </div>
      <form
        className="toolbar"
        onSubmit={(e) => {
          e.preventDefault();
          if (key.trim()) saveKey(key.trim());
        }}
      >
        <input
          type="password"
          className="grow"
          autoComplete="off"
          placeholder={p.source ? "Dán khoá mới để thay" : `Dán khoá API ${p.name}`}
          value={key}
          onChange={(e) => setKey(e.target.value)}
        />
        <button className="primary" disabled={busy || !key.trim()}>
          Lưu khoá
        </button>
        {p.source === "web" && (
          <button type="button" className="link danger" disabled={busy} onClick={() => saveKey("")}>
            Xoá khoá
          </button>
        )}
        <button type="button" disabled={busy || !p.source} onClick={test} title="Gửi một câu rất ngắn để thử khoá và mô hình đầu tiên">
          Thử kết nối
        </button>
      </form>
      <p className="hint">
        Lấy khoá ở{" "}
        <a href={LINKS[p.id].url} target="_blank" rel="noreferrer">
          {LINKS[p.id].text}
        </a>
        . Khoá nhập ở đây được ưu tiên hơn file .env ({p.env.join(" hoặc ")}), chỉ lưu trên máy chủ này, không đi theo file sao lưu
        và không hiện lại đầy đủ.
      </p>
      <div className="toolbar">
        <label className="grow">
          Mô hình (cách nhau bằng dấu phẩy)
          <input value={models} onChange={(e) => setModels(e.target.value)} />
        </label>
        <button disabled={busy || models.trim() === p.models.join(", ")} onClick={() => saveModels(models)}>
          Lưu
        </button>
        {p.models_web && (
          <button className="link" disabled={busy} onClick={() => saveModels("")} title={p.default_models}>
            Về mặc định
          </button>
        )}
      </div>
      {msg && <div className={`alert ${msg.ok ? "ok" : "error"}`}>{msg.text}</div>}
    </section>
  );
}

export default function AiSettingsPage() {
  const [s, setS] = useState<AiSettings | null>(null);
  const [error, setError] = useState("");

  useEffect(() => {
    api.getAiSettings().then(setS).catch((e: Error) => setError(e.message));
  }, []);

  const setDefault = (id: string) =>
    api
      .saveAiSettings({ default: id })
      .then(setS)
      .catch((e: Error) => setError(e.message));

  if (!s) return error ? <div className="alert error">{error}</div> : null;
  return (
    <div className="narrow-page">
      <h2>Khoá API và mô hình AI</h2>
      <p className="muted">
        Dùng cho sinh câu hỏi, sinh biến thể và soạn lý thuyết. Hãng nào có khoá thì hiện trong ô "Mô hình" ở các trang sinh.
        Không có khoá nào thì vẫn dùng được cách chép prompt.
      </p>
      {error && <div className="alert error">{error}</div>}
      {s.providers.map((p) => (
        <ProviderCard key={p.id} p={p} onSaved={setS} />
      ))}
      <section className="section-card">
        <h3>Mô hình mặc định</h3>
        {s.available.length ? (
          <label className="inline">
            <select value={s.available.some((m) => m.id === s.default) ? s.default : s.effective} onChange={(e) => setDefault(e.target.value)}>
              {s.available.map((m) => (
                <option key={m.id} value={m.id}>
                  {m.label}
                </option>
              ))}
            </select>
          </label>
        ) : (
          <p className="muted">Chưa có khoá nào.</p>
        )}
        <p className="hint">Là lựa chọn ban đầu của ô "Mô hình"; mỗi người vẫn chọn lại được ở trang sinh.</p>
      </section>
    </div>
  );
}
