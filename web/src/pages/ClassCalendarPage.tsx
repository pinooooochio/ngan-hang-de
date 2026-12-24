import { useCallback, useEffect, useMemo, useState } from "react";
import { Link } from "react-router-dom";
import {
  api,
  type AttStatus,
  type ClassRow,
  type ClassSessionDetail,
  type ClassSessionRow,
  type ExamSummary,
  type HomeworkResult,
  type TopicDocSummary,
} from "../api";
import { useAuth } from "../auth";
import { toLunar, yearName } from "../lunar";

// ---------- Ngày tháng (theo giờ máy, không dùng toISOString để khỏi lệch múi giờ) ----------

const pad = (n: number) => String(n).padStart(2, "0");
export const ymd = (d: Date) => `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`;
export const parseDay = (s: string) => {
  const [y, m, d] = s.split("-").map(Number);
  return new Date(y, m - 1, d);
};
export const dm = (s: string) => {
  const d = parseDay(s);
  return `${pad(d.getDate())}/${pad(d.getMonth() + 1)}`;
};
export const dmy = (s: string | null | undefined) => (s ? `${dm(s)}/${s.slice(0, 4)}` : "");
const WD_HEAD = ["T2", "T3", "T4", "T5", "T6", "T7", "CN"];
const dayName = (d: Date) => (d.getDay() === 0 ? "Chủ nhật" : `Thứ ${d.getDay() + 1}`);

export type SessionState = "done" | "upcoming" | "off" | "makeup";
export const STATE_LABEL: Record<SessionState, string> = {
  done: "đã dạy",
  upcoming: "sắp tới",
  off: "cho nghỉ",
  makeup: "dạy bù",
};
export const STATE_SHORT: Record<SessionState, string> = { done: "Đã dạy", upcoming: "Sắp tới", off: "Nghỉ", makeup: "Dạy bù" };
/** Trạng thái hiển thị của buổi: nghỉ > dạy bù (buổi thêm tay ở lớp có lịch cố định) > đã dạy / sắp tới.
 *  Lớp không có lịch cố định (vd. nhập từ ứng dụng cũ) thì mọi buổi đều là buổi thường. */
export function sessionState(
  s: { cancelled: boolean; extra: boolean; past: boolean },
  hasSchedule = true,
): SessionState {
  if (s.cancelled) return "off";
  if (s.extra && hasSchedule) return "makeup";
  return s.past ? "done" : "upcoming";
}

export const ATT_LABEL: Record<AttStatus, string> = { co: "Có", phep: "Phép", vang: "Vắng" };

/** Lịch học: lịch tháng (kèm ngày âm) của mọi lớp hoặc một lớp; bấm ngày để xem và sửa buổi học. */
export default function ClassCalendarPage() {
  const { me } = useAuth();
  const isAdmin = me.role === "admin";
  const today = ymd(new Date());
  const [classes, setClasses] = useState<ClassRow[]>([]);
  const [filter, setFilter] = useState<number | "all">(() => {
    const v = sessionStorage.getItem("nhd:lop");
    return v && v !== "all" ? Number(v) : "all";
  });
  const [month, setMonth] = useState(() => today.slice(0, 7));
  const [sel, setSel] = useState(today);
  const [sessions, setSessions] = useState<ClassSessionRow[]>([]);
  const [error, setError] = useState("");

  useEffect(() => {
    api.classes().then(setClasses).catch((e) => setError(String(e.message)));
  }, []);
  useEffect(() => sessionStorage.setItem("nhd:lop", String(filter)), [filter]);

  // 6 tuần hiển thị, bắt đầu từ thứ Hai
  const grid = useMemo(() => {
    const [y, m] = month.split("-").map(Number);
    const first = new Date(y, m - 1, 1);
    const start = new Date(y, m - 1, 1 - ((first.getDay() + 6) % 7));
    const days: Date[] = [];
    for (let i = 0; i < 42; i++) days.push(new Date(start.getFullYear(), start.getMonth(), start.getDate() + i));
    // bỏ tuần cuối nếu cả tuần thuộc tháng sau
    return days[35].getMonth() !== m - 1 ? days.slice(0, 35) : days;
  }, [month]);

  const load = useCallback(() => {
    const cid = filter === "all" ? undefined : filter;
    return api
      .classCalendar(ymd(grid[0]), ymd(grid[grid.length - 1]), cid)
      .then((rows) => {
        setSessions(rows);
        setError("");
      })
      .catch((e) => setError(String(e.message)));
  }, [grid, filter]);
  useEffect(() => {
    load();
  }, [load]);

  const byId = useMemo(() => new Map(classes.map((c) => [c.id, c])), [classes]);
  const byDay = useMemo(() => {
    const m = new Map<string, ClassSessionRow[]>();
    for (const s of sessions) {
      if (!byId.get(s.class_id) || byId.get(s.class_id)!.archived) continue;
      m.set(s.day, [...(m.get(s.day) ?? []), s]);
    }
    return m;
  }, [sessions, byId]);

  const [y, m] = month.split("-").map(Number);
  const move = (delta: number) => {
    const d = new Date(y, m - 1 + delta, 1);
    setMonth(ymd(d).slice(0, 7));
  };
  const pick = (d: string) => {
    setSel(d);
    if (!d.startsWith(month)) setMonth(d.slice(0, 7));
  };
  const cls = filter === "all" ? null : byId.get(filter);
  const monthRows = sessions.filter((s) => s.day.startsWith(month) && (!cls || s.class_id === cls.id));
  const lunarMid = toLunar(15, m, y);
  const active = classes.filter((c) => !c.archived);

  return (
    <div className="class-cal-page">
      <div className="toolbar">
        <h2 style={{ margin: 0 }}>Lịch học</h2>
        <span className="spacer" />
        {isAdmin && (
          <Link className="button" to="/lop/ds">
            Quản lý lớp
          </Link>
        )}
      </div>
      {error && <div className="alert error">{error}</div>}
      {active.length === 0 ? (
        <div className="section-card">
          <p>Chưa có lớp nào.</p>
          {isAdmin ? (
            <Link className="button primary" to="/lop/ds/moi">
              Tạo lớp đầu tiên
            </Link>
          ) : (
            <p className="muted">Admin tạo lớp và lịch học cố định, lịch sẽ hiện ở đây.</p>
          )}
        </div>
      ) : (
        <>
          <div className="cal-chips">
            <button className={`chip-btn${filter === "all" ? " on" : ""}`} onClick={() => setFilter("all")}>
              Tất cả lớp
            </button>
            {active.map((c) => (
              <button key={c.id} className={`chip-btn${filter === c.id ? " on" : ""}`} onClick={() => setFilter(c.id)}>
                <span className="cal-dot" style={{ background: c.color }} />
                {c.name}
              </button>
            ))}
          </div>
          {cls && (
            <div className="section-card cal-info">
              <b>{cls.name}</b>
              <span>Lịch cố định: {cls.schedule_text || "chưa đặt"}</span>
              {cls.price != null && (
                <span>
                  Học phí: <b>{cls.price.toLocaleString("vi-VN")}đ</b>/{cls.fee_mode === "thang" ? "tháng" : "buổi"}
                </span>
              )}
              <span>Sĩ số: {cls.n_members}</span>
              <span>
                Tháng {m}: {monthRows.filter((s) => s.past && !s.cancelled).length} buổi đã dạy,{" "}
                {monthRows.filter((s) => !s.past && !s.cancelled).length} sắp tới,{" "}
                {monthRows.filter((s) => s.cancelled).length} nghỉ
              </span>
              {isAdmin && <Link to={`/lop/ds/${cls.id}`}>Sửa lớp</Link>}
            </div>
          )}
          <div className="cal-wrap">
            <div>
              <div className="cal-head">
                <button onClick={() => move(-1)} aria-label="Tháng trước">
                  ‹
                </button>
                <b>
                  Tháng {m}/{y}
                </b>
                <span className="muted small">năm {yearName(lunarMid.year)}</span>
                <span className="spacer" />
                <button
                  onClick={() => {
                    setMonth(today.slice(0, 7));
                    setSel(today);
                  }}
                >
                  Hôm nay
                </button>
                <button onClick={() => move(1)} aria-label="Tháng sau">
                  ›
                </button>
              </div>
              <div className="cal-grid">
                {WD_HEAD.map((w) => (
                  <div key={w} className="cal-wd">
                    {w}
                  </div>
                ))}
                {grid.map((d) => {
                  const key = ymd(d);
                  const lu = toLunar(d.getDate(), d.getMonth() + 1, d.getFullYear());
                  const list = byDay.get(key) ?? [];
                  return (
                    <button
                      key={key}
                      className={`cal-day${d.getMonth() !== m - 1 ? " out" : ""}${key === today ? " today" : ""}${key === sel ? " sel" : ""}`}
                      onClick={() => pick(key)}
                    >
                      <span className="cal-dn">
                        <b>{d.getDate()}</b>
                        <i className={lu.day === 1 ? "l1" : ""}>
                          {lu.day === 1 ? `${lu.day}/${lu.month}${lu.leap ? "N" : ""}` : lu.day}
                        </i>
                      </span>
                      {list.map((s) => {
                        const c = byId.get(s.class_id)!;
                        const st = sessionState(s, c.schedule.length > 0);
                        return (
                          <span
                            key={s.id}
                            className={`cal-pill st-${st}`}
                            style={{ ["--c" as string]: c.color }}
                            title={`${STATE_LABEL[st]} · ${c.name} ${s.time_start}–${s.time_end}${s.note ? ": " + s.note : ""}`}
                          >
                            <span className="cal-pill-top">
                              <span>
                                {s.time_start}
                                {(s.homework || s.exam_ids.length > 0) && <b> BT</b>}
                                {s.topic_doc_ids.length > 0 && <b> CĐ</b>}
                              </span>
                              <span className="cal-tag">{STATE_SHORT[st]}</span>
                            </span>
                            <span className="cal-pill-text">{s.note || c.name}</span>
                          </span>
                        );
                      })}
                    </button>
                  );
                })}
              </div>
              <div className="cal-legend muted small">
                <span>Số nhỏ góc phải là ngày âm (mùng 1 ghi cả tháng, N là tháng nhuận)</span>
                <span>
                  <b>BT</b> có bài tập về nhà
                </span>
                <span>
                  <b>CĐ</b> có chuyên đề
                </span>
                {(["done", "upcoming", "off", "makeup"] as const).map((k) => (
                  <span key={k} className={`st-${k}`}>
                    <span className="cal-tag">{STATE_SHORT[k]}</span> {STATE_LABEL[k]}
                  </span>
                ))}
              </div>
            </div>
            <DayPanel
              day={sel}
              rows={byDay.get(sel) ?? []}
              classes={active}
              filter={cls ?? null}
              onChanged={load}
            />
          </div>
        </>
      )}
    </div>
  );
}

function DayPanel({
  day,
  rows,
  classes,
  filter,
  onChanged,
}: {
  day: string;
  rows: ClassSessionRow[];
  classes: ClassRow[];
  filter: ClassRow | null;
  onChanged: () => void;
}) {
  const d = parseDay(day);
  const lu = toLunar(d.getDate(), d.getMonth() + 1, d.getFullYear());
  return (
    <div className="section-card cal-side">
      <h3 style={{ marginTop: 0, marginBottom: 2 }}>
        {dayName(d)}, {dmy(day)}
      </h3>
      <div className="muted small" style={{ marginBottom: 10 }}>
        Âm lịch: {lu.day}/{lu.month}
        {lu.leap ? " (nhuận)" : ""} năm {yearName(lu.year)}
      </div>
      {rows.map((s) => (
        <SessionCard key={s.id} id={s.id} onChanged={onChanged} />
      ))}
      {rows.length === 0 && <p className="muted">Không có buổi học.</p>}
      <AddSession day={day} classes={filter ? [filter] : classes} onAdded={onChanged} />
    </div>
  );
}

function AddSession({ day, classes, onAdded }: { day: string; classes: ClassRow[]; onAdded: () => void }) {
  const [open, setOpen] = useState(false);
  const [cid, setCid] = useState<number>(classes[0]?.id ?? 0);
  const c = classes.find((x) => x.id === cid) ?? classes[0];
  const slot = c?.schedule[0];
  const [start, setStart] = useState(slot?.start ?? "18:00");
  const [end, setEnd] = useState(slot?.end ?? "19:30");
  const [note, setNote] = useState("Học bù");
  const [error, setError] = useState("");
  useEffect(() => {
    if (slot) {
      setStart(slot.start);
      setEnd(slot.end);
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [cid]);
  if (!classes.length) return null;
  if (!open)
    return (
      <button onClick={() => setOpen(true)} style={{ marginTop: 6 }}>
        + Thêm buổi học bù ngày {dm(day)}
      </button>
    );
  return (
    <form
      className="cal-add"
      onSubmit={async (e) => {
        e.preventDefault();
        try {
          await api.addClassSession(c.id, { day, time_start: start, time_end: end, note });
          setOpen(false);
          setError("");
          onAdded();
        } catch (err) {
          setError(String((err as Error).message));
        }
      }}
    >
      <b>Thêm buổi học bù ngày {dm(day)}</b>
      <select value={c.id} onChange={(e) => setCid(Number(e.target.value))}>
        {classes.map((x) => (
          <option key={x.id} value={x.id}>
            {x.name}
          </option>
        ))}
      </select>
      <div className="row-inline">
        <input type="time" value={start} onChange={(e) => setStart(e.target.value)} required />
        <span>đến</span>
        <input type="time" value={end} onChange={(e) => setEnd(e.target.value)} required />
      </div>
      <input value={note} onChange={(e) => setNote(e.target.value)} placeholder="Nội dung" />
      {error && <div className="error-text">{error}</div>}
      <div className="row-inline">
        <button className="primary">Thêm buổi</button>
        <button type="button" onClick={() => setOpen(false)}>
          Huỷ
        </button>
      </div>
    </form>
  );
}

function SessionCard({ id, onChanged }: { id: number; onChanged: () => void }) {
  const [s, setS] = useState<ClassSessionDetail | null>(null);
  const [note, setNote] = useState("");
  const [hw, setHw] = useState("");
  const [saved, setSaved] = useState("");
  const [error, setError] = useState("");
  const [mode, setMode] = useState<"" | "cancel" | "move">("");
  const [reason, setReason] = useState("");
  const [mv, setMv] = useState({ day: "", start: "", end: "" });

  const apply = (d: ClassSessionDetail) => {
    setS(d);
    setNote(d.note ?? "");
    setHw(d.homework ?? "");
    setMv({ day: d.day, start: d.time_start, end: d.time_end });
  };
  useEffect(() => {
    api.classSession(id).then(apply).catch((e) => setError(String(e.message)));
  }, [id]);

  const run = async (fn: () => Promise<ClassSessionDetail | unknown>, msg = "", refresh = false) => {
    setError("");
    try {
      const out = await fn();
      if (out && typeof out === "object" && "attendance" in out) apply(out as ClassSessionDetail);
      setSaved(msg);
      setMode("");
      if (refresh) onChanged();
    } catch (e) {
      setError(String((e as Error).message));
    }
  };

  if (!s) return <div className="cal-sess muted">{error || "Đang tải…"}</div>;
  const c = s.class;
  const st = sessionState(s, (c.schedule ?? []).length > 0);
  const dirty = note !== (s.note ?? "") || hw !== (s.homework ?? "");
  const absent = s.attendance.filter((a) => a.status === "phep" || a.status === "vang").length;

  return (
    <div className="cal-sess" style={{ borderLeftColor: c.color }}>
      <div className="cal-sess-head">
        <b>{c.name}</b>
        <span className={`st-${st}`}>
          <span className="cal-tag big">{STATE_SHORT[st]}</span>
        </span>
        {st === "makeup" && <span className="muted small">{s.past ? "đã dạy" : "sắp tới"}</span>}
        {s.moved && s.slot_date && <span className="badge">dời từ {dm(s.slot_date)}</span>}
      </div>
      <div className="muted small">
        {s.time_start}–{s.time_end}
        {s.updated_by && ` · sửa bởi ${s.updated_by}`}
      </div>
      {s.cancelled ? (
        <>
          <p style={{ margin: "8px 0" }}>{s.cancel_reason || "Buổi này nghỉ."}</p>
          <button onClick={() => run(() => api.updateClassSession(s.id, { cancelled: false }), "Đã khôi phục buổi học.", true)}>
            Khôi phục buổi học
          </button>
        </>
      ) : (
        <>
          <label className="cal-label">
            Nội dung buổi học
            <textarea rows={2} value={note} onChange={(e) => setNote(e.target.value)} placeholder="Học gì, phần nào…" />
          </label>
          <label className="cal-label">
            Bài tập về nhà
            <textarea rows={2} value={hw} onChange={(e) => setHw(e.target.value)} placeholder="Ví dụ: bài 1–5 trang 20, đề luyện số 3" />
          </label>
          {dirty && (
            <button
              className="primary"
              onClick={() => run(() => api.updateClassSession(s.id, { note, homework: hw }), "Đã lưu.", true)}
            >
              Lưu nội dung
            </button>
          )}
          <div className="cal-label">Đề làm bài tập về nhà {s.exams.length > 0 && <span className="muted">({s.exams.length})</span>}</div>
          {s.exams.length > 0 && (
            <div className="hw-box">
              {s.exams.map((e) => (
                <div key={e.id} className="hw-item">
                  <div className="row-inline">
                    <b>{e.title ?? `Đề #${e.id} (đã xoá)`}</b>
                    {e.title && (
                      <Link to={`/de/${e.id}`} className="small">
                        mở đề
                      </Link>
                    )}
                    <span className="spacer" />
                    <button
                      className="link danger"
                      onClick={() =>
                        run(() => api.updateClassSession(s.id, { exam_ids: s.exam_ids.filter((x) => x !== e.id) }), "Đã bỏ đề.", true)
                      }
                    >
                      Bỏ
                    </button>
                  </div>
                  <HomeworkSummary rows={s.attendance} results={e.results} />
                </div>
              ))}
              <label className="row-inline small">
                Hạn làm
                <input
                  type="date"
                  value={s.due_date ?? ""}
                  onChange={(e) => run(() => api.updateClassSession(s.id, { due_date: e.target.value || null }), "Đã đổi hạn làm.")}
                />
              </label>
            </div>
          )}
          <Picker
            label={s.exams.length ? "Giao thêm đề" : "Giao đề trong kho"}
            load={loadExams}
            chosen={s.exam_ids}
            onPick={(id) =>
              run(
                () => api.updateClassSession(s.id, { exam_ids: [...s.exam_ids, id] }),
                "Đã giao đề. Học viên của lớp (đã liên kết tài khoản) thấy đề trong Luyện đề và trang Lớp của tôi.",
                true,
              )
            }
          />
          <div className="cal-label">Chuyên đề {s.topic_docs.length > 0 && <span className="muted">({s.topic_docs.length})</span>}</div>
          {s.topic_docs.length > 0 && (
            <div className="hw-box">
              {s.topic_docs.map((d) => (
                <div key={d.id} className="row-inline">
                  <b>{d.title ?? `Chuyên đề #${d.id} (đã xoá)`}</b>
                  {d.title && (
                    <Link to={`/chuyen-de/${d.id}`} className="small">
                      mở
                    </Link>
                  )}
                  {d.title && !d.has_pdf && <span className="muted small">chưa có PDF</span>}
                  <span className="spacer" />
                  <button
                    className="link danger"
                    onClick={() =>
                      run(
                        () => api.updateClassSession(s.id, { topic_doc_ids: s.topic_doc_ids.filter((x) => x !== d.id) }),
                        "Đã bỏ chuyên đề.",
                        true,
                      )
                    }
                  >
                    Bỏ
                  </button>
                </div>
              ))}
            </div>
          )}
          <Picker
            label={s.topic_docs.length ? "Gắn thêm chuyên đề" : "Gắn chuyên đề"}
            load={loadDocs}
            chosen={s.topic_doc_ids}
            onPick={(id) =>
              run(
                () => api.updateClassSession(s.id, { topic_doc_ids: [...s.topic_doc_ids, id] }),
                "Đã gắn chuyên đề; học viên của lớp xem được PDF.",
                true,
              )
            }
          />
          <div className="cal-label">
            Điểm danh{" "}
            <span className="muted small">
              {s.past ? "· chưa bấm thì tính là có mặt" : "· buổi chưa diễn ra"}
              {absent > 0 && ` · ${absent} nghỉ`}
            </span>
          </div>
          {s.attendance.length === 0 && <div className="muted small">Lớp chưa có học viên vào ngày này.</div>}
          <div className="cal-att">
            {s.attendance.map((a) => {
              const cur = a.status ?? (s.past ? "co" : null);
              return (
                <div key={a.student_id} className="cal-att-row">
                  <span>
                    {a.name}
                    {!a.in_class && <span className="muted small"> (đã rời lớp)</span>}
                    {s.billed?.includes(a.student_id) && <span className="badge ok">đã thu</span>}
                  </span>
                  <span className="segmented att-seg">
                    {(["co", "phep", "vang"] as AttStatus[]).map((k) => (
                      <button
                        key={k}
                        className={`${k}${cur === k ? " active" : ""}${a.status === null && cur === k ? " implied" : ""}`}
                        onClick={() =>
                          run(() => api.saveAttendance(s.id, { [a.student_id]: a.status === k ? null : k }), "", true)
                        }
                      >
                        {ATT_LABEL[k]}
                      </button>
                    ))}
                  </span>
                </div>
              );
            })}
          </div>
          {mode === "cancel" && (
            <div className="cal-add">
              <input value={reason} onChange={(e) => setReason(e.target.value)} placeholder="Lý do nghỉ (không bắt buộc)" />
              <div className="row-inline">
                <button
                  className="danger"
                  onClick={() =>
                    run(() => api.updateClassSession(s.id, { cancelled: true, cancel_reason: reason }), "Đã báo nghỉ.", true)
                  }
                >
                  Báo nghỉ buổi này
                </button>
                <button onClick={() => setMode("")}>Thôi</button>
              </div>
            </div>
          )}
          {mode === "move" && (
            <div className="cal-add">
              <input type="date" value={mv.day} onChange={(e) => setMv({ ...mv, day: e.target.value })} />
              <div className="row-inline">
                <input type="time" value={mv.start} onChange={(e) => setMv({ ...mv, start: e.target.value })} />
                <span>đến</span>
                <input type="time" value={mv.end} onChange={(e) => setMv({ ...mv, end: e.target.value })} />
              </div>
              <div className="row-inline">
                <button
                  className="primary"
                  onClick={() =>
                    run(
                      () => api.updateClassSession(s.id, { day: mv.day, time_start: mv.start, time_end: mv.end }),
                      `Đã dời sang ${dmy(mv.day)}.`,
                      true,
                    )
                  }
                >
                  Dời buổi
                </button>
                <button onClick={() => setMode("")}>Thôi</button>
              </div>
            </div>
          )}
          {mode === "" && (
            <div className="row-inline" style={{ marginTop: 10 }}>
              <button onClick={() => setMode("cancel")}>Báo nghỉ</button>
              <button onClick={() => setMode("move")}>Dời buổi</button>
              {s.extra && (
                <button
                  className="danger"
                  onClick={() => {
                    if (window.confirm("Xoá buổi học bù này?")) run(() => api.deleteClassSession(s.id), "", true);
                  }}
                >
                  Xoá buổi bù
                </button>
              )}
            </div>
          )}
        </>
      )}
      {saved && <div className="ok-text small">{saved}</div>}
      {error && <div className="error-text">{error}</div>}
    </div>
  );
}

// ---------- Chọn đề / chuyên đề để gắn vào buổi ----------

interface PickItem {
  id: number;
  title: string;
  sub: string;
}

let examCache: Promise<PickItem[]> | null = null;
let docCache: Promise<PickItem[]> | null = null;
const loadExams = () =>
  (examCache ??= api.listExams().then((rows: ExamSummary[]) =>
    rows.map((e) => ({ id: e.id, title: e.title, sub: [e.folder?.join(" / "), `${e.n_questions} câu`].filter(Boolean).join(" · ") })),
  ));
const loadDocs = () =>
  (docCache ??= api.topicDocs().then((rows: TopicDocSummary[]) =>
    rows.map((d) => ({ id: d.id, title: d.title, sub: d.topics.slice(0, 2).join(", ") })),
  ));

function Picker({
  label,
  load,
  chosen,
  onPick,
}: {
  label: string;
  load: () => Promise<PickItem[]>;
  chosen: number[];
  onPick: (id: number) => void;
}) {
  const [open, setOpen] = useState(false);
  const [items, setItems] = useState<PickItem[] | null>(null);
  const [q, setQ] = useState("");
  useEffect(() => {
    if (open && !items) load().then(setItems).catch(() => setItems([]));
  }, [open, items, load]);
  if (!open)
    return (
      <button className="small-btn" onClick={() => setOpen(true)}>
        + {label}
      </button>
    );
  const key = q.trim().toLowerCase();
  const shown = (items ?? []).filter((x) => !key || x.title.toLowerCase().includes(key) || x.sub.toLowerCase().includes(key));
  return (
    <div className="cal-add">
      <div className="row-inline">
        <input autoFocus value={q} onChange={(e) => setQ(e.target.value)} placeholder="Tìm theo tên…" style={{ flex: 1 }} />
        <button onClick={() => setOpen(false)}>Đóng</button>
      </div>
      {!items && <span className="muted small">Đang tải…</span>}
      <div className="pick-list">
        {shown.slice(0, 40).map((x) => (
          <button key={x.id} disabled={chosen.includes(x.id)} onClick={() => onPick(x.id)}>
            {chosen.includes(x.id) && "✓ "}
            <b>{x.title}</b>
            {x.sub && <span className="muted small"> · {x.sub}</span>}
          </button>
        ))}
        {items && shown.length === 0 && <span className="muted small">Không có mục nào.</span>}
      </div>
      <div className="muted small">Bấm từng mục để thêm; chọn được nhiều mục, bấm Đóng khi xong.
      </div>
    </div>
  );
}

export function scoreText(r: HomeworkResult) {
  if (!r.done) return "";
  const best = r.best != null ? `${Math.round(r.best * 100) / 100}${r.max ? `/${r.max}` : ""}` : "đã nộp";
  return `${best}${r.n && r.n > 1 ? ` · ${r.n} lượt` : ""}`;
}

function HomeworkSummary({
  rows,
  results,
}: {
  rows: ClassSessionDetail["attendance"];
  results: Record<string, HomeworkResult>;
}) {
  const isAdmin = useAuth().me.role === "admin"; // chỉ admin mở được bài làm của người khác
  const list = rows.filter((a) => a.in_class);
  const res = (id: number): HomeworkResult => results[String(id)] ?? { linked: false, done: false };
  const done = list.filter((a) => res(a.student_id).done).length;
  return (
    <details className="hw-results">
      <summary className="small">
        <b>
          {done}/{list.length}
        </b>{" "}
        học viên đã làm
      </summary>
      {list.map((a) => {
        const r = res(a.student_id);
        return (
          <div key={a.student_id} className="hw-row small">
            <span>{a.name}</span>
            {r.done ? (
              <span className={r.late ? "warn-text" : "ok-text"}>
                {r.attempt_id && isAdmin ? <Link to={`/luyen/${r.attempt_id}`}>{scoreText(r)}</Link> : scoreText(r)}
                {r.late && " · nộp muộn"}
              </span>
            ) : r.linked ? (
              <span className="bad-text">chưa làm</span>
            ) : (
              <span className="muted">chưa có tài khoản</span>
            )}
          </div>
        );
      })}
    </details>
  );
}
