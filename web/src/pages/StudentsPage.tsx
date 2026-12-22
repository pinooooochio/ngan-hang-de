import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { api, type StudentRow, type UserRow } from "../api";

type Draft = { name: string; phone: string; parent_name: string; parent_phone: string; note: string; user_id: number | null };
const draftOf = (s: StudentRow): Draft => ({
  name: s.name,
  phone: s.phone ?? "",
  parent_name: s.parent_name ?? "",
  parent_phone: s.parent_phone ?? "",
  note: s.note ?? "",
  user_id: s.user_id ?? null,
});

/** Học viên của các lớp (Admin): liên lạc, lớp đang học, liên kết tài khoản Học viên. */
export default function StudentsPage() {
  const [rows, setRows] = useState<StudentRow[]>([]);
  const [users, setUsers] = useState<UserRow[]>([]);
  const [q, setQ] = useState("");
  const [edit, setEdit] = useState<{ id: number; d: Draft } | null>(null);
  const [error, setError] = useState("");
  const load = () => api.students().then(setRows).catch((e) => setError(String(e.message)));
  useEffect(() => {
    load();
    api.listUsers().then((u) => setUsers(u.filter((x) => x.role === "student"))).catch(() => {});
  }, []);

  const run = async (fn: () => Promise<unknown>) => {
    setError("");
    try {
      await fn();
      await load();
    } catch (e) {
      setError(String((e as Error).message));
    }
  };
  const key = q.trim().toLowerCase();
  const shown = rows.filter(
    (s) => !key || [s.name, s.phone, s.parent_name, s.parent_phone].some((v) => v?.toLowerCase().includes(key)),
  );
  const userName = (id: number | null | undefined) => users.find((u) => u.id === id)?.username;

  return (
    <div>
      <div className="toolbar">
        <h2 style={{ margin: 0 }}>Học viên</h2>
        <span className="spacer" />
        <input value={q} onChange={(e) => setQ(e.target.value)} placeholder="Tìm tên, số điện thoại" />
      </div>
      <p className="muted small">Thêm học viên vào lớp ở trang của từng lớp. Liên kết tài khoản Học viên để về sau học viên xem được lịch và bài tập của lớp mình.</p>
      {error && <div className="alert error">{error}</div>}
      <div className="scroll-x">
        <table className="table stack-table">
          <thead>
            <tr>
              <th>Họ tên</th>
              <th>SĐT</th>
              <th>Phụ huynh</th>
              <th>Lớp</th>
              <th>Tài khoản</th>
              <th></th>
            </tr>
          </thead>
          <tbody>
            {shown.map((s) =>
              edit?.id === s.id ? (
                <tr key={s.id}>
                  <td data-l="Họ tên">
                    <input value={edit.d.name} onChange={(e) => setEdit({ ...edit, d: { ...edit.d, name: e.target.value } })} />
                    <input value={edit.d.note} onChange={(e) => setEdit({ ...edit, d: { ...edit.d, note: e.target.value } })} placeholder="Ghi chú" />
                  </td>
                  <td data-l="SĐT">
                    <input value={edit.d.phone} onChange={(e) => setEdit({ ...edit, d: { ...edit.d, phone: e.target.value } })} />
                  </td>
                  <td data-l="Phụ huynh">
                    <input value={edit.d.parent_name} onChange={(e) => setEdit({ ...edit, d: { ...edit.d, parent_name: e.target.value } })} placeholder="Tên" />
                    <input value={edit.d.parent_phone} onChange={(e) => setEdit({ ...edit, d: { ...edit.d, parent_phone: e.target.value } })} placeholder="SĐT" />
                  </td>
                  <td data-l="Lớp">{s.classes?.map((c) => c.name).join(", ")}</td>
                  <td data-l="Tài khoản">
                    <select
                      value={edit.d.user_id ?? ""}
                      onChange={(e) => setEdit({ ...edit, d: { ...edit.d, user_id: e.target.value ? Number(e.target.value) : null } })}
                    >
                      <option value="">Không liên kết</option>
                      {users.map((u) => (
                        <option key={u.id} value={u.id}>
                          {u.username} ({u.display_name})
                        </option>
                      ))}
                    </select>
                  </td>
                  <td>
                    <div className="row-inline">
                      <button
                        className="primary"
                        onClick={() =>
                          run(async () => {
                            const d = edit.d;
                            await api.updateStudent(s.id, {
                              name: d.name,
                              phone: d.phone || null,
                              parent_name: d.parent_name || null,
                              parent_phone: d.parent_phone || null,
                              note: d.note || null,
                              user_id: d.user_id,
                            });
                            setEdit(null);
                          })
                        }
                      >
                        Lưu
                      </button>
                      <button onClick={() => setEdit(null)}>Huỷ</button>
                    </div>
                  </td>
                </tr>
              ) : (
                <tr key={s.id}>
                  <td data-l="Họ tên">
                    {s.name}
                    {s.note && <div className="small muted">{s.note}</div>}
                  </td>
                  <td data-l="SĐT">{s.phone}</td>
                  <td data-l="Phụ huynh">
                    {s.parent_name}
                    {s.parent_phone && <div className="small">{s.parent_phone}</div>}
                  </td>
                  <td data-l="Lớp">
                    {s.classes?.map((c, i) => (
                      <span key={c.class_id}>
                        {i > 0 && ", "}
                        <Link to={`/lop/ds/${c.class_id}`} className={c.left_on ? "muted" : ""}>
                          {c.name}
                        </Link>
                      </span>
                    ))}
                  </td>
                  <td data-l="Tài khoản">{userName(s.user_id) ?? <span className="muted">—</span>}</td>
                  <td>
                    <div className="row-inline">
                      <button className="link" onClick={() => setEdit({ id: s.id, d: draftOf(s) })}>
                        Sửa
                      </button>
                      <button
                        className="link danger"
                        onClick={() => {
                          if (window.confirm(`Xoá học viên ${s.name}?`)) run(() => api.deleteStudent(s.id));
                        }}
                      >
                        Xoá
                      </button>
                    </div>
                  </td>
                </tr>
              ),
            )}
          </tbody>
        </table>
      </div>
      {rows.length === 0 && <p className="muted">Chưa có học viên. Thêm học viên ở trang của từng lớp.</p>}
    </div>
  );
}
