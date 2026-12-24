import { useEffect, useState } from "react";
import { useNavigate } from "react-router-dom";
import { api, type MyClasses, type MyClassSession } from "../api";
import { toLunar } from "../lunar";
import { dm, dmy, parseDay, scoreText, sessionState, STATE_SHORT, ymd } from "./ClassCalendarPage";

const dayName = (s: string) => {
  const d = parseDay(s);
  return d.getDay() === 0 ? "Chủ nhật" : `Thứ ${d.getDay() + 1}`;
};

/** Học viên: lớp của mình, bài tập về nhà còn hạn, lịch sắp tới, nội dung các buổi đã học. */
export default function MyClassPage() {
  const [data, setData] = useState<MyClasses | null>(null);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const navigate = useNavigate();
  useEffect(() => {
    api.myClasses().then(setData).catch((e) => setError(String(e.message)));
  }, []);
  const today = ymd(new Date());

  const start = async (examId: number) => {
    setBusy(true);
    try {
      const a = await api.startAttempt({ exam_id: examId, timed: true });
      navigate(`/luyen/${a.id}`);
    } catch (e) {
      setError(String((e as Error).message));
      setBusy(false);
    }
  };

  if (error) return <div className="alert error">{error}</div>;
  if (!data) return <p className="muted">Đang tải…</p>;
  if (!data.linked)
    return (
      <div>
        <h2>Lớp của tôi</h2>
        <p className="muted">Tài khoản của bạn chưa được gắn với lớp nào. Hãy nhờ thầy cô thêm bạn vào lớp.</p>
      </div>
    );

  const color = new Map(data.classes.map((c) => [c.id, c]));
  const live = data.sessions.filter((s) => !s.cancelled);
  const todo = live
    .flatMap((s) => s.exams.filter((e) => !e.result?.done).map((e) => ({ s, e })))
    .sort((a, b) => (a.s.due_date ?? "").localeCompare(b.s.due_date ?? ""));
  const upcoming = data.sessions.filter((s) => s.day >= today).slice(0, 8);
  const past = data.sessions.filter((s) => s.day < today).reverse();

  const Card = ({ s }: { s: MyClassSession }) => {
    const c = color.get(s.class_id);
    const lu = toLunar(...(s.day.split("-").reverse().map(Number) as [number, number, number]));
    return (
      <div className="cal-sess" style={{ borderLeftColor: c?.color }}>
        <div className="cal-sess-head">
          <b>
            {dayName(s.day)}, {dmy(s.day)}
          </b>
          <span className={`st-${sessionState(s, !!c?.schedule_text)}`}>
            <span className="cal-tag big">{STATE_SHORT[sessionState(s, !!c?.schedule_text)]}</span>
          </span>
        </div>
        <div className="muted small">
          {c?.name} · {s.time_start}–{s.time_end} · âm lịch {lu.day}/{lu.month}
        </div>
        {s.cancelled && s.cancel_reason && <p>{s.cancel_reason}</p>}
        {s.note && (
          <p style={{ margin: "6px 0" }}>
            <span className="muted small">Nội dung: </span>
            {s.note}
          </p>
        )}
        {s.homework && (
          <p style={{ margin: "6px 0" }}>
            <span className="muted small">Bài tập về nhà: </span>
            {s.homework}
          </p>
        )}
        {s.exams.map((e) => (
          <div key={`e${e.id}`} className="hw-box row-inline">
            <span>
              Đề: <b>{e.title}</b>
              {s.due_date && <span className="muted small"> · hạn {dmy(s.due_date)}</span>}
            </span>
            <span className="spacer" />
            {e.result?.done ? (
              <span className={e.result.late ? "warn-text" : "ok-text"}>
                Đã làm: {scoreText(e.result)}
                {e.result.late && " · nộp muộn"}
              </span>
            ) : (
              <button className="primary" disabled={busy} onClick={() => start(e.id)}>
                Làm bài
              </button>
            )}
          </div>
        ))}
        {s.topic_docs.map((d) => (
          <div key={`d${d.id}`} className="hw-box row-inline">
            <span>
              Chuyên đề: <b>{d.title}</b>
            </span>
            <span className="spacer" />
            {d.pdf ? (
              <a className="button" href={d.pdf} target="_blank" rel="noreferrer">
                Xem PDF
              </a>
            ) : (
              <span className="muted small">đang chuẩn bị file</span>
            )}
          </div>
        ))}
      </div>
    );
  };

  return (
    <div className="my-class">
      <h2>Lớp của tôi</h2>
      <div className="cal-chips">
        {data.classes.map((c) => (
          <span key={c.id} className="chip-btn on" style={{ cursor: "default" }}>
            <span className="cal-dot" style={{ background: c.color }} />
            {c.name} <span className="muted small">· {c.schedule_text}</span>
          </span>
        ))}
      </div>
      <section className="section-card">
        <h3>Bài tập cần làm {todo.length > 0 && <span className="badge bad">{todo.length}</span>}</h3>
        {todo.length === 0 ? (
          <p className="muted">Không còn đề nào cần làm.</p>
        ) : (
          todo.map(({ s, e }) => (
            <div key={`${s.id}-${e.id}`} className="hw-row todo-row">
              <span>
                <b>{e.title}</b>
                <br />
                <span className="muted small">
                  giao buổi {dm(s.day)}
                  {s.due_date && (
                    <>
                      {" · "}
                      <span className={s.due_date < today ? "bad-text" : ""}>
                        hạn {dmy(s.due_date)}
                        {s.due_date < today && " (quá hạn)"}
                      </span>
                    </>
                  )}
                </span>
              </span>
              <button className="primary" disabled={busy} onClick={() => start(e.id)}>
                Làm bài
              </button>
            </div>
          ))
        )}
      </section>
      <div className="stats-two">
        <section className="section-card">
          <h3>Lịch sắp tới</h3>
          {upcoming.length === 0 ? <p className="muted">Chưa có buổi học sắp tới.</p> : upcoming.map((s) => <Card key={s.id} s={s} />)}
        </section>
        <section className="section-card">
          <h3>Các buổi đã học</h3>
          {past.length === 0 ? <p className="muted">Chưa có buổi nào.</p> : past.map((s) => <Card key={s.id} s={s} />)}
        </section>
      </div>
    </div>
  );
}
