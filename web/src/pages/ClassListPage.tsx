import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { api, type ClassRow } from "../api";
import { dmy } from "./ClassCalendarPage";

export const money = (n: number | null | undefined) => (n == null ? "" : `${n.toLocaleString("vi-VN")}đ`);

/** Danh sách lớp (Admin): lịch cố định, sĩ số, học phí; tạo lớp mới. */
export default function ClassListPage() {
  const [rows, setRows] = useState<ClassRow[]>([]);
  const [archived, setArchived] = useState(false);
  const [error, setError] = useState("");
  useEffect(() => {
    api.classes(archived).then(setRows).catch((e) => setError(String(e.message)));
  }, [archived]);

  return (
    <div>
      <div className="toolbar">
        <h2 style={{ margin: 0 }}>Lớp học</h2>
        <span className="spacer" />
        <label className="row-inline small">
          <input type="checkbox" checked={archived} onChange={(e) => setArchived(e.target.checked)} /> Hiện cả lớp đã lưu trữ
        </label>
        <Link className="button" to="/lop/ds/nhap">
          Nhập từ ứng dụng cũ
        </Link>
        <Link className="button primary" to="/lop/ds/moi">
          + Tạo lớp
        </Link>
      </div>
      {error && <div className="alert error">{error}</div>}
      {rows.length === 0 ? (
        <p className="muted">Chưa có lớp nào. Bấm "Tạo lớp" để bắt đầu.</p>
      ) : (
        <div className="scroll-x">
          <table className="table stack-table">
            <thead>
              <tr>
                <th>Lớp</th>
                <th>Lịch cố định</th>
                <th>Thời gian</th>
                <th className="num">Sĩ số</th>
                <th className="num">Học phí</th>
              </tr>
            </thead>
            <tbody>
              {rows.map((c) => (
                <tr key={c.id} className={c.archived ? "muted" : ""}>
                  <td data-l="Lớp">
                    <span className="cal-dot" style={{ background: c.color }} />{" "}
                    <Link to={`/lop/ds/${c.id}`}>{c.name}</Link>
                    {c.mon && <span className="muted small"> · {c.mon}</span>}
                    {c.archived && <span className="badge">lưu trữ</span>}
                  </td>
                  <td data-l="Lịch">{c.schedule_text || <span className="muted">chưa đặt</span>}</td>
                  <td data-l="Thời gian">
                    {dmy(c.start_date)} – {c.end_date ? dmy(c.end_date) : "chưa định"}
                  </td>
                  <td data-l="Sĩ số" className="num">
                    {c.n_members}
                  </td>
                  <td data-l="Học phí" className="num">
                    {money(c.price)}/{c.fee_mode === "thang" ? "tháng" : "buổi"}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </div>
  );
}
