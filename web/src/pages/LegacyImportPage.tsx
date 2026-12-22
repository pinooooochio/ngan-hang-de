import { useState } from "react";
import { Link } from "react-router-dom";
import { api, type LegacyImportResult } from "../api";
import { dmy } from "./ClassCalendarPage";
import { money } from "./ClassListPage";

/** Nhập lớp + buổi dạy từ file sao lưu (.json) của ứng dụng giảng dạy cũ. */
export default function LegacyImportPage() {
  const [data, setData] = useState<unknown>(null);
  const [fileName, setFileName] = useState("");
  const [markPaid, setMarkPaid] = useState(false);
  const [preview, setPreview] = useState<LegacyImportResult | null>(null);
  const [done, setDone] = useState<LegacyImportResult | null>(null);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  const load = async (d: unknown, mp: boolean) => {
    setError("");
    try {
      setPreview(await api.importLegacy({ data: d, mark_paid: mp, dry_run: true }));
    } catch (e) {
      setPreview(null);
      setError(String((e as Error).message));
    }
  };

  const pick = async (f: File | undefined) => {
    if (!f) return;
    setDone(null);
    setFileName(f.name);
    try {
      const d = JSON.parse(await f.text());
      setData(d);
      await load(d, markPaid);
    } catch {
      setError("File không phải JSON hợp lệ.");
    }
  };

  const go = async () => {
    setBusy(true);
    setError("");
    try {
      setDone(await api.importLegacy({ data, mark_paid: markPaid, dry_run: false }));
      setPreview(null);
    } catch (e) {
      setError(String((e as Error).message));
    }
    setBusy(false);
  };

  const list = preview?.classes ?? [];
  const fresh = list.filter((c) => !c.exists);
  return (
    <div>
      <h2>Nhập lịch dạy từ ứng dụng cũ</h2>
      <p className="muted">
        Chọn file sao lưu (.json) của ứng dụng giảng dạy cũ. Mỗi mục trong <b>modules</b> thành một lớp (giá mỗi buổi =
        rate), mỗi ngày trong <b>sessions</b> thành buổi đã dạy (số 2 là hai buổi trong ngày, số 0 là ngày nghỉ). Giờ học
        không có trong file nên đặt tạm 18:00. Mỗi lớp có một học viên cùng tên lớp, là người trả tiền, để trang Thu tiền
        tính số buổi × giá. Ghi chú bài giảng, tài liệu thì không nhập.
      </p>
      <div className="toolbar">
        <input type="file" accept=".json,application/json" onChange={(e) => pick(e.target.files?.[0])} />
        <label className="row-inline small">
          <input
            type="checkbox"
            checked={markPaid}
            onChange={(e) => {
              setMarkPaid(e.target.checked);
              if (data) load(data, e.target.checked);
            }}
          />
          Đánh dấu đã thu các khoảng ngày đã thu ở ứng dụng cũ (paymentRanges)
        </label>
      </div>
      {error && <div className="alert error">{error}</div>}
      {preview && (
        <section className="section-card">
          <h3>
            Xem trước: {fileName} · {fresh.length} lớp mới
          </h3>
          <div className="scroll-x">
            <table className="table stack-table">
              <thead>
                <tr>
                  <th>Lớp</th>
                  <th className="num">Giá / buổi</th>
                  <th>Từ – đến</th>
                  <th className="num">Số buổi</th>
                  <th className="num">Ngày nghỉ</th>
                  <th className="num">Thành tiền</th>
                  {markPaid && <th className="num">Đã thu</th>}
                  {markPaid && <th className="num">Còn lại</th>}
                </tr>
              </thead>
              <tbody>
                {list.map((c) => (
                  <tr key={c.legacy_id} style={c.exists ? { opacity: 0.5 } : undefined}>
                    <td data-label="Lớp">
                      <span className="cal-dot" style={{ background: c.color }} /> <b>{c.name}</b>
                      {c.exists && <span className="badge"> đã nhập, bỏ qua</span>}
                    </td>
                    <td className="num" data-label="Giá / buổi">{money(c.rate)}</td>
                    <td data-label="Từ – đến">
                      {c.first && dmy(c.first)} – {c.last && dmy(c.last)}
                    </td>
                    <td className="num" data-label="Số buổi">{c.sessions}</td>
                    <td className="num" data-label="Ngày nghỉ">{c.off_days || ""}</td>
                    <td className="num" data-label="Thành tiền">{money(c.amount)}</td>
                    {markPaid && <td className="num" data-label="Đã thu">{c.paid_sessions} buổi · {money(c.paid_amount)}</td>}
                    {markPaid && <td className="num" data-label="Còn lại">{money(c.amount - c.paid_amount)}</td>}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          {preview.warnings.length > 0 && (
            <ul className="small muted">
              {preview.warnings.map((w, i) => (
                <li key={i}>{w}</li>
              ))}
            </ul>
          )}
          <button className="primary" disabled={busy || fresh.length === 0} onClick={go}>
            Nhập {fresh.length} lớp
          </button>
        </section>
      )}
      {done && (
        <div className="alert ok">
          Đã nhập {done.created?.length ?? 0} lớp:{" "}
          {done.created?.map((c) => `${c.name} (${c.sessions} buổi${c.invoices ? `, ${c.invoices} phiếu đã thu` : ""})`).join("; ")}.{" "}
          <Link to="/lop">Xem lịch</Link> · <Link to="/lop/thu-tien">Thu tiền</Link>
          {done.warnings.length > 0 && <div className="small">{done.warnings.join("; ")}</div>}
        </div>
      )}
    </div>
  );
}
