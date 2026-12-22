import { useEffect, useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { api, type ClassIn, type ClassRow, type Slot, type StudentRow, type Subject } from "../api";
import { dmy, ymd } from "./ClassCalendarPage";
import { money } from "./ClassListPage";

const WEEKDAYS = ["Thứ 2", "Thứ 3", "Thứ 4", "Thứ 5", "Thứ 6", "Thứ 7", "Chủ nhật"];
const COLORS = ["#1f5fbf", "#1d7a46", "#b5179e", "#c2410c", "#0e7490", "#7c3aed", "#a16207", "#be123c"];

const sameSlots = (a: Slot[], b: Slot[]) => JSON.stringify(a) === JSON.stringify(b);

/** Tạo / sửa lớp (Admin): thông tin, lịch cố định, học phí theo ngày áp dụng, học viên trong lớp. */
export default function ClassEditPage() {
  const { id } = useParams();
  const isNew = id === "moi";
  const nav = useNavigate();
  const today = ymd(new Date());
  const [cls, setCls] = useState<ClassRow | null>(null);
  const [form, setForm] = useState<ClassIn>({
    name: "",
    mon: "",
    color: COLORS[0],
    schedule: [{ wd: 1, start: "18:00", end: "19:30" }],
    start_date: today,
    end_date: null,
    fee_mode: "buoi",
    price: 0,
    absent_charge: true,
    note: "",
  });
  const [applyFrom, setApplyFrom] = useState(today);
  const [subjects, setSubjects] = useState<Subject[]>([]);
  const [msg, setMsg] = useState("");
  const [error, setError] = useState("");

  const fill = (c: ClassRow) => {
    setCls(c);
    setForm({
      name: c.name,
      mon: c.mon ?? "",
      color: c.color,
      schedule: c.schedule,
      start_date: c.start_date,
      end_date: c.end_date,
      fee_mode: c.fee_mode,
      absent_charge: c.absent_charge,
      note: c.note ?? "",
    });
  };
  useEffect(() => {
    api.subjects().then(setSubjects).catch(() => {});
    if (!isNew) api.getClass(Number(id)).then(fill).catch((e) => setError(String(e.message)));
  }, [id, isNew]);

  const run = async (fn: () => Promise<string | void>) => {
    setMsg("");
    setError("");
    try {
      const m = await fn();
      if (m) setMsg(m);
    } catch (e) {
      setError(String((e as Error).message));
    }
  };

  const slots = form.schedule ?? [];
  const setSlot = (i: number, patch: Partial<Slot>) =>
    setForm({ ...form, schedule: slots.map((s, j) => (j === i ? { ...s, ...patch } : s)) });
  const lichChanged =
    cls &&
    (!sameSlots(slots, cls.schedule) || form.start_date !== cls.start_date || (form.end_date || null) !== cls.end_date);

  const save = () =>
    run(async () => {
      const body: ClassIn = { ...form, end_date: form.end_date || null, mon: form.mon || null };
      if (isNew) {
        const c = await api.createClass(body);
        nav(`/lop/ds/${c.id}`, { replace: true });
        return "Đã tạo lớp. Thêm học viên ở mục bên dưới.";
      }
      delete body.price;
      const c = await api.updateClass(cls!.id, { ...body, apply_from: applyFrom });
      fill(c);
      return `Đã lưu.${c.removed_sessions ? ` Đã bỏ ${c.removed_sessions} buổi không còn khớp lịch mới.` : ""}`;
    });

  if (!isNew && !cls) return <div>{error ? <div className="alert error">{error}</div> : "Đang tải…"}</div>;

  return (
    <div className="class-edit">
      <div className="toolbar">
        <Link to="/lop/ds">← Danh sách lớp</Link>
        <h2 style={{ margin: 0 }}>{isNew ? "Tạo lớp mới" : cls!.name}</h2>
        <span className="spacer" />
        {!isNew && <Link to="/lop">Xem lịch</Link>}
      </div>
      {msg && <div className="alert ok">{msg}</div>}
      {error && <div className="alert error">{error}</div>}

      <section className="section-card">
        <h3>Thông tin lớp</h3>
        <div className="form-grid-2">
          <label>
            Tên lớp
            <input value={form.name} onChange={(e) => setForm({ ...form, name: e.target.value })} placeholder="Toán 12A · Luyện thi" />
          </label>
          <label>
            Môn
            <input
              list="mon-list"
              value={form.mon ?? ""}
              onChange={(e) => setForm({ ...form, mon: e.target.value })}
              placeholder="Toán"
            />
            <datalist id="mon-list">
              {subjects.map((s) => (
                <option key={s.ten} value={s.ten} />
              ))}
            </datalist>
          </label>
          <label>
            Ngày bắt đầu
            <input type="date" value={form.start_date} onChange={(e) => setForm({ ...form, start_date: e.target.value })} />
          </label>
          <label>
            Ngày kết thúc <span className="muted small">(để trống nếu chưa định)</span>
            <input type="date" value={form.end_date ?? ""} onChange={(e) => setForm({ ...form, end_date: e.target.value || null })} />
          </label>
        </div>
        <div className="cal-label">Màu trên lịch</div>
        <div className="row-inline">
          {COLORS.map((c) => (
            <button
              key={c}
              type="button"
              className={`color-swatch${form.color === c ? " on" : ""}`}
              style={{ background: c }}
              aria-label={`Màu ${c}`}
              onClick={() => setForm({ ...form, color: c })}
            />
          ))}
        </div>

        <h3>Lịch cố định hằng tuần</h3>
        {slots.map((s, i) => (
          <div key={i} className="row-inline slot-row">
            <select value={s.wd} onChange={(e) => setSlot(i, { wd: Number(e.target.value) })}>
              {WEEKDAYS.map((w, k) => (
                <option key={k} value={k}>
                  {w}
                </option>
              ))}
            </select>
            <input type="time" value={s.start} onChange={(e) => setSlot(i, { start: e.target.value })} />
            <span>đến</span>
            <input type="time" value={s.end} onChange={(e) => setSlot(i, { end: e.target.value })} />
            <button type="button" className="link" onClick={() => setForm({ ...form, schedule: slots.filter((_, j) => j !== i) })}>
              Bỏ
            </button>
          </div>
        ))}
        <button
          type="button"
          onClick={() => setForm({ ...form, schedule: [...slots, { ...(slots[slots.length - 1] ?? { wd: 1, start: "18:00", end: "19:30" }), wd: ((slots[slots.length - 1]?.wd ?? 0) + 2) % 7 }] })}
        >
          + Thêm một buổi trong tuần
        </button>
        {lichChanged && (
          <div className="alert warn" style={{ marginTop: 10 }}>
            Lịch thay đổi. Áp dụng từ ngày{" "}
            <input type="date" value={applyFrom} onChange={(e) => setApplyFrom(e.target.value)} />. Buổi trước ngày này giữ
            nguyên; buổi sau đó đã có ghi chú, điểm danh hoặc đã dời thì vẫn giữ.
          </div>
        )}

        <h3>Học phí</h3>
        <div className="row-inline">
          <label className="row-inline">
            <input type="radio" checked={form.fee_mode === "buoi"} onChange={() => setForm({ ...form, fee_mode: "buoi" })} /> Theo buổi
          </label>
          <label className="row-inline">
            <input type="radio" checked={form.fee_mode === "thang"} onChange={() => setForm({ ...form, fee_mode: "thang" })} /> Trọn gói
            tháng
          </label>
          {isNew && (
            <label className="row-inline">
              Mức phí
              <input
                type="number"
                min={0}
                step={10000}
                inputMode="numeric"
                value={form.price || ""}
                onChange={(e) => setForm({ ...form, price: Number(e.target.value) })}
                style={{ width: 140 }}
              />
              đ/{form.fee_mode === "thang" ? "tháng" : "buổi"}
            </label>
          )}
        </div>
        <label className="row-inline" style={{ marginTop: 8 }}>
          <input type="checkbox" checked={!!form.absent_charge} onChange={(e) => setForm({ ...form, absent_charge: e.target.checked })} />
          Vắng không phép vẫn tính tiền <span className="muted small">(nghỉ có phép không tính)</span>
        </label>
        {!isNew && <PriceHistory cls={cls!} onChange={fill} run={run} />}

        <label className="cal-label">
          Ghi chú
          <textarea rows={2} value={form.note ?? ""} onChange={(e) => setForm({ ...form, note: e.target.value })} />
        </label>
        <div className="row-inline" style={{ marginTop: 10 }}>
          <button className="primary" onClick={save} disabled={!form.name.trim() || !form.start_date}>
            {isNew ? "Tạo lớp" : "Lưu thay đổi"}
          </button>
        </div>
      </section>

      {!isNew && <Members cls={cls!} onChange={fill} run={run} />}

      {!isNew && (
        <section className="section-card">
          <h3>Lưu trữ hoặc xoá lớp</h3>
          <p className="muted small">Lớp lưu trữ ẩn khỏi lịch nhưng giữ nguyên dữ liệu. Xoá lớp xoá luôn mọi buổi học và điểm danh.</p>
          <div className="row-inline">
            <button
              onClick={() =>
                run(async () => {
                  fill(await api.updateClass(cls!.id, { archived: !cls!.archived }));
                  return cls!.archived ? "Đã đưa lớp trở lại." : "Đã lưu trữ lớp.";
                })
              }
            >
              {cls!.archived ? "Bỏ lưu trữ" : "Lưu trữ lớp"}
            </button>
            <button
              className="danger"
              onClick={() => {
                if (!window.confirm(`Xoá hẳn lớp "${cls!.name}" cùng mọi buổi học và điểm danh?`)) return;
                run(async () => {
                  await api.deleteClass(cls!.id);
                  nav("/lop/ds");
                });
              }}
            >
              Xoá lớp
            </button>
          </div>
        </section>
      )}
    </div>
  );
}

type Run = (fn: () => Promise<string | void>) => Promise<void>;

function PriceHistory({ cls, onChange, run }: { cls: ClassRow; onChange: (c: ClassRow) => void; run: Run }) {
  const [price, setPrice] = useState("");
  const [from, setFrom] = useState(ymd(new Date()));
  return (
    <div className="price-box">
      <table className="table">
        <thead>
          <tr>
            <th>Áp dụng từ</th>
            <th className="num">Mức phí</th>
            <th></th>
          </tr>
        </thead>
        <tbody>
          {(cls.prices ?? []).map((p) => (
            <tr key={p.id}>
              <td>{dmy(p.from_date)}</td>
              <td className="num">{money(p.price)}</td>
              <td>
                {(cls.prices ?? []).length > 1 && (
                  <button className="link" onClick={() => run(async () => onChange(await api.deletePrice(cls.id, p.id)))}>
                    Xoá
                  </button>
                )}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
      <div className="row-inline" style={{ marginTop: 6 }}>
        <span>Đổi học phí:</span>
        <input type="number" min={0} step={10000} inputMode="numeric" value={price} onChange={(e) => setPrice(e.target.value)} placeholder="Mức mới" style={{ width: 130 }} />
        <span>từ ngày</span>
        <input type="date" value={from} onChange={(e) => setFrom(e.target.value)} />
        <button
          disabled={price === ""}
          onClick={() =>
            run(async () => {
              onChange(await api.addPrice(cls.id, { price: Number(price), from_date: from }));
              setPrice("");
              return `Học phí mới áp dụng từ ${dmy(from)}; các buổi trước giữ giá cũ.`;
            })
          }
        >
          Thêm mức phí
        </button>
      </div>
    </div>
  );
}

function Members({ cls, onChange, run }: { cls: ClassRow; onChange: (c: ClassRow) => void; run: Run }) {
  const [all, setAll] = useState<StudentRow[]>([]);
  const [mode, setMode] = useState<"new" | "old">("new");
  const [pick, setPick] = useState<number | "">("");
  const [st, setSt] = useState({ name: "", phone: "", parent_name: "", parent_phone: "" });
  const [joined, setJoined] = useState(() => (cls.start_date > ymd(new Date()) ? cls.start_date : ymd(new Date())));
  const [leaving, setLeaving] = useState<{ id: number; day: string } | null>(null);
  const members = cls.members ?? [];
  useEffect(() => {
    api.students().then(setAll).catch(() => {});
  }, [members.length]);
  const inClass = new Set(members.map((m) => m.student.id));
  const others = all.filter((s) => !inClass.has(s.id));

  return (
    <section className="section-card">
      <h3>Học viên ({members.filter((m) => m.active).length} đang học)</h3>
      {members.length > 0 && (
        <div className="scroll-x">
          <table className="table stack-table">
            <thead>
              <tr>
                <th>Học viên</th>
                <th>Phụ huynh</th>
                <th>Vào lớp</th>
                <th>Nghỉ học từ</th>
                <th></th>
              </tr>
            </thead>
            <tbody>
              {members.map((m) => (
                <tr key={m.id} className={m.active ? "" : "muted"}>
                  <td data-l="Học viên">
                    {m.student.name}
                    {m.student.phone && <div className="small muted">{m.student.phone}</div>}
                  </td>
                  <td data-l="Phụ huynh">
                    {m.student.parent_name}
                    {m.student.parent_phone && <div className="small">{m.student.parent_phone}</div>}
                  </td>
                  <td data-l="Vào lớp">
                    <input
                      type="date"
                      value={m.joined}
                      onChange={(e) => run(async () => onChange(await api.updateMember(cls.id, m.id, { joined: e.target.value })))}
                    />
                  </td>
                  <td data-l="Nghỉ từ">
                    {leaving?.id === m.id ? (
                      <span className="row-inline">
                        <input type="date" value={leaving.day} onChange={(e) => setLeaving({ id: m.id, day: e.target.value })} />
                        <button
                          onClick={() =>
                            run(async () => {
                              onChange(await api.updateMember(cls.id, m.id, { left_on: leaving.day }));
                              setLeaving(null);
                            })
                          }
                        >
                          Lưu
                        </button>
                      </span>
                    ) : m.left_on ? (
                      <span>
                        {dmy(m.left_on)}{" "}
                        <button className="link" onClick={() => run(async () => onChange(await api.updateMember(cls.id, m.id, { left_on: null })))}>
                          Học lại
                        </button>
                      </span>
                    ) : (
                      <button className="link" onClick={() => setLeaving({ id: m.id, day: ymd(new Date()) })}>
                        Cho nghỉ học
                      </button>
                    )}
                  </td>
                  <td>
                    <button
                      className="link danger"
                      title="Chỉ xoá được khi học viên chưa có điểm danh trong lớp"
                      onClick={() => {
                        if (window.confirm(`Bỏ ${m.student.name} khỏi lớp?`))
                          run(async () => onChange(await api.removeMember(cls.id, m.id)));
                      }}
                    >
                      Bỏ khỏi lớp
                    </button>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      <h4 style={{ marginBottom: 6 }}>Thêm học viên</h4>
      <div className="row-inline">
        <label className="row-inline">
          <input type="radio" checked={mode === "new"} onChange={() => setMode("new")} /> Học viên mới
        </label>
        <label className="row-inline">
          <input type="radio" checked={mode === "old"} onChange={() => setMode("old")} disabled={!others.length} /> Chọn học viên có sẵn
          {!others.length && <span className="muted small">(chưa có)</span>}
        </label>
      </div>
      <div className="form-grid-2" style={{ marginTop: 6 }}>
        {mode === "new" ? (
          <>
            <label>
              Họ tên
              <input value={st.name} onChange={(e) => setSt({ ...st, name: e.target.value })} />
            </label>
            <label>
              SĐT học viên
              <input value={st.phone} onChange={(e) => setSt({ ...st, phone: e.target.value })} inputMode="tel" />
            </label>
            <label>
              Tên phụ huynh
              <input value={st.parent_name} onChange={(e) => setSt({ ...st, parent_name: e.target.value })} />
            </label>
            <label>
              SĐT phụ huynh
              <input value={st.parent_phone} onChange={(e) => setSt({ ...st, parent_phone: e.target.value })} inputMode="tel" />
            </label>
          </>
        ) : (
          <label>
            Học viên
            <select value={pick} onChange={(e) => setPick(e.target.value ? Number(e.target.value) : "")}>
              <option value="">Chọn…</option>
              {others.map((s) => (
                <option key={s.id} value={s.id}>
                  {s.name}
                  {s.classes?.length ? ` (${s.classes.map((c) => c.name).join(", ")})` : ""}
                </option>
              ))}
            </select>
          </label>
        )}
        <label>
          Vào lớp từ ngày
          <input type="date" value={joined} onChange={(e) => setJoined(e.target.value)} />
        </label>
      </div>
      <button
        className="primary"
        style={{ marginTop: 8 }}
        disabled={mode === "new" ? !st.name.trim() : pick === ""}
        onClick={() =>
          run(async () => {
            const body =
              mode === "new"
                ? { student: { name: st.name, phone: st.phone || null, parent_name: st.parent_name || null, parent_phone: st.parent_phone || null }, joined }
                : { student_id: Number(pick), joined };
            onChange(await api.addMember(cls.id, body));
            setSt({ name: "", phone: "", parent_name: "", parent_phone: "" });
            setPick("");
          })
        }
      >
        Thêm vào lớp
      </button>
      <p className="muted small">
        Sửa số điện thoại, liên kết tài khoản đăng nhập ở trang <Link to="/lop/hoc-vien">Học viên</Link>.
      </p>
    </section>
  );
}
