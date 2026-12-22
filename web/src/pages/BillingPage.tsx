import { useEffect, useMemo, useState } from "react";
import { Link } from "react-router-dom";
import {
  api,
  type BillingOptions,
  type BillingPreview,
  type BillingSel,
  type ClassRow,
  type InvoiceDetail,
  type InvoiceRow,
  type InvoiceStatus,
} from "../api";
import { dm, dmy, parseDay, ymd } from "./ClassCalendarPage";
import { money } from "./ClassListPage";

const WD = ["CN", "T2", "T3", "T4", "T5", "T6", "T7"];
const monthLabel = (m: string) => `Tháng ${Number(m.slice(5))}/${m.slice(0, 4)}`;
const STATUS_CLASS: Record<InvoiceStatus, string> = { "chua-thu": "bad", "mot-phan": "warn", "da-thu": "ok" };

/** Thu tiền (Admin): chọn lớp, chọn buổi, xem số tiền từng học viên, tạo phiếu thu, ghi nhận đã thu. */
export default function BillingPage() {
  const [classes, setClasses] = useState<ClassRow[]>([]);
  const [cid, setCid] = useState<number | null>(() => Number(sessionStorage.getItem("nhd:thu-lop")) || null);
  const [error, setError] = useState("");
  const [msg, setMsg] = useState("");
  const [version, setVersion] = useState(0); // tăng khi phiếu thay đổi để tải lại

  useEffect(() => {
    api
      .classes()
      .then((rows) => {
        setClasses(rows);
        if (!rows.some((c) => c.id === cid)) setCid(rows[0]?.id ?? null);
      })
      .catch((e) => setError(String(e.message)));
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);
  useEffect(() => {
    if (cid) sessionStorage.setItem("nhd:thu-lop", String(cid));
    setMsg("");
  }, [cid]);
  const cls = classes.find((c) => c.id === cid) ?? null;

  return (
    <div className="billing-page">
      <h2>Thu tiền</h2>
      <p className="muted small">
        Chọn lớp và các buổi cần thu. Chỉ tính buổi đã dạy; nghỉ có phép không tính. Mỗi buổi của một học viên chỉ nằm trong một
        phiếu, nên không thu trùng.
      </p>
      {error && <div className="alert error">{error}</div>}
      {classes.length === 0 ? (
        <p className="muted">
          Chưa có lớp nào. <Link to="/lop/ds/moi">Tạo lớp</Link>
        </p>
      ) : (
        <div className="cal-chips">
          {classes.map((c) => (
            <button key={c.id} className={`chip-btn${c.id === cid ? " on" : ""}`} onClick={() => setCid(c.id)}>
              <span className="cal-dot" style={{ background: c.color }} />
              {c.name} · {money(c.price)}/{c.fee_mode === "thang" ? "tháng" : "buổi"}
            </button>
          ))}
        </div>
      )}
      {msg && <div className="alert ok">{msg}</div>}
      {cls && (
        <NewInvoices
          key={`${cls.id}-${version}`}
          cls={cls}
          onCreated={(n, total) => {
            setMsg(`Đã tạo ${n} phiếu thu, tổng ${money(total)}. Bấm vào từng phiếu ở dưới để ghi nhận đã thu hoặc chép tin nhắn gửi phụ huynh.`);
            setVersion((v) => v + 1);
          }}
        />
      )}
      {cls && <InvoiceList classId={cls.id} version={version} onChanged={() => setVersion((v) => v + 1)} />}
    </div>
  );
}

function NewInvoices({ cls, onCreated }: { cls: ClassRow; onCreated: (n: number, total: number) => void }) {
  const today = ymd(new Date());
  const monthly = cls.fee_mode === "thang";
  const [mode, setMode] = useState<BillingSel["mode"]>("all");
  const [start, setStart] = useState(today.slice(0, 8) + "01");
  const [end, setEnd] = useState(today);
  const [pick, setPick] = useState<(number | string)[]>([]);
  const [opts, setOpts] = useState<BillingOptions | null>(null);
  const [pv, setPv] = useState<BillingPreview | null>(null);
  const [skip, setSkip] = useState<Set<number>>(new Set());
  const [disc, setDisc] = useState<Record<number, string>>({});
  const [note, setNote] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    api.billingOptions(cls.id).then(setOpts).catch((e) => setError(String(e.message)));
  }, [cls.id]);

  const sel: BillingSel = useMemo(
    () => ({
      class_id: cls.id,
      mode,
      start: mode === "range" ? start || null : null,
      end: mode === "range" ? end || null : null,
      session_ids: mode === "pick" && !monthly ? (pick as number[]) : [],
      months: mode === "pick" && monthly ? (pick as string[]) : [],
    }),
    [cls.id, mode, start, end, pick, monthly],
  );
  useEffect(() => {
    let live = true;
    api
      .billingPreview(sel)
      .then((p) => live && (setPv(p), setError("")))
      .catch((e) => live && setError(String(e.message)));
    return () => {
      live = false;
    };
  }, [sel]);

  const quick = (which: "this" | "last") => {
    const d = new Date();
    const m = which === "this" ? d.getMonth() : d.getMonth() - 1;
    setStart(ymd(new Date(d.getFullYear(), m, 1)));
    setEnd(which === "this" ? today : ymd(new Date(d.getFullYear(), m + 1, 0)));
  };
  const rows = pv?.rows ?? [];
  const amountOf = (r: (typeof rows)[number]) => Math.max(0, r.amount - (Number(disc[r.student_id]) || 0));
  const chosen = rows.filter((r) => r.n > 0 && !skip.has(r.student_id));
  const total = chosen.reduce((s, r) => s + amountOf(r), 0);
  const unbilledAll = monthly
    ? (opts?.months ?? []).filter((o) => o.unbilled > 0).length
    : (opts?.sessions ?? []).filter((o) => o.unbilled > 0).length;
  const unit = monthly ? "tháng" : "buổi";

  const create = async () => {
    setBusy(true);
    setError("");
    try {
      const discounts: Record<number, number> = {};
      for (const r of chosen) if (Number(disc[r.student_id])) discounts[r.student_id] = Number(disc[r.student_id]);
      const made = await api.createInvoices({ ...sel, students: chosen.map((r) => r.student_id), discounts, note: note || undefined });
      onCreated(made.length, made.reduce((s, x) => s + x.total, 0));
    } catch (e) {
      setError(String((e as Error).message));
    } finally {
      setBusy(false);
    }
  };

  return (
    <section className="section-card">
      <h3>1. Chọn {unit} cần thu</h3>
      <div className="bill-modes">
        <label className={mode === "all" ? "on" : ""}>
          <input type="radio" checked={mode === "all"} onChange={() => setMode("all")} /> Tất cả {unit} chưa thu
          <span className="badge">{unbilledAll}</span>
        </label>
        <label className={mode === "range" ? "on" : ""}>
          <input type="radio" checked={mode === "range"} onChange={() => setMode("range")} /> Từ ngày A đến ngày B
        </label>
        <label className={mode === "pick" ? "on" : ""}>
          <input type="radio" checked={mode === "pick"} onChange={() => setMode("pick")} /> Chọn từng {unit}
        </label>
      </div>
      {mode === "range" && (
        <div className="row-inline">
          <span>Từ</span>
          <input type="date" value={start} onChange={(e) => setStart(e.target.value)} />
          <span>đến</span>
          <input type="date" value={end} onChange={(e) => setEnd(e.target.value)} />
          <button onClick={() => quick("this")}>Tháng này</button>
          <button onClick={() => quick("last")}>Tháng trước</button>
        </div>
      )}
      {mode === "pick" && (
        <>
          <div className="row-inline">
            <button
              onClick={() =>
                setPick(
                  monthly
                    ? (opts?.months ?? []).filter((o) => o.unbilled > 0).map((o) => o.month)
                    : (opts?.sessions ?? []).filter((o) => o.unbilled > 0).map((o) => o.id),
                )
              }
            >
              Chọn mọi {unit} chưa thu
            </button>
            <button onClick={() => setPick([])}>Bỏ chọn</button>
            <span className="muted small">Đã chọn {pick.length}</span>
          </div>
          <div className="bill-pick">
            {monthly
              ? (opts?.months ?? []).map((o) => (
                  <label key={o.month} className={o.unbilled ? "" : "done"}>
                    <input
                      type="checkbox"
                      checked={pick.includes(o.month)}
                      onChange={(e) => setPick(e.target.checked ? [...pick, o.month] : pick.filter((x) => x !== o.month))}
                    />
                    {monthLabel(o.month)}
                    {!o.unbilled && <span className="small"> · đã thu</span>}
                  </label>
                ))
              : [...(opts?.sessions ?? [])].reverse().map((o) => (
                  <label key={o.id} className={o.unbilled ? "" : "done"}>
                    <input
                      type="checkbox"
                      checked={pick.includes(o.id)}
                      onChange={(e) => setPick(e.target.checked ? [...pick, o.id] : pick.filter((x) => x !== o.id))}
                    />
                    {WD[parseDay(o.day).getDay()]} {dm(o.day)}
                    {!o.unbilled && <span className="small"> · đã thu</span>}
                  </label>
                ))}
            {(monthly ? opts?.months : opts?.sessions)?.length === 0 && <span className="muted">Lớp chưa dạy buổi nào.</span>}
          </div>
        </>
      )}
      <p className="muted small">
        {monthly
          ? "Lớp trọn gói tháng: mỗi tháng đã có buổi dạy tính một lần cho học viên đang học trong tháng."
          : `Nghỉ có phép không tính; vắng không phép ${cls.absent_charge ? "vẫn tính" : "không tính"} (đổi ở trang lớp). Buổi chưa tới giờ học không thu.`}
      </p>

      <h3>2. Kiểm tra số tiền</h3>
      {error && <div className="alert error">{error}</div>}
      {pv && (
        <div className="scroll-x">
          <table className="table stack-table">
            <thead>
              <tr>
                <th></th>
                <th>Học viên</th>
                <th className="num">{monthly ? "Tháng" : "Buổi"} tính tiền</th>
                {!monthly && <th className="num">Nghỉ không tính</th>}
                <th className="num">Đã thu trước đó</th>
                <th className="num">Giảm trừ</th>
                <th className="num">Thành tiền</th>
              </tr>
            </thead>
            <tbody>
              {rows.map((r) => (
                <tr key={r.student_id} className={r.n === 0 || skip.has(r.student_id) ? "muted" : ""}>
                  <td>
                    <input
                      type="checkbox"
                      aria-label={`Thu ${r.name}`}
                      disabled={r.n === 0}
                      checked={r.n > 0 && !skip.has(r.student_id)}
                      onChange={(e) => {
                        const s = new Set(skip);
                        if (e.target.checked) s.delete(r.student_id);
                        else s.add(r.student_id);
                        setSkip(s);
                      }}
                    />
                  </td>
                  <td data-l="Học viên">{r.name}</td>
                  <td data-l="Tính tiền" className="num" title={r.days.map((d) => (d.length === 7 ? monthLabel(d) : dm(d))).join(", ")}>
                    {r.n}
                    {r.vang > 0 && <span className="badge bad"> {r.vang} vắng</span>}
                  </td>
                  {!monthly && (
                    <td data-l="Nghỉ không tính" className="num">
                      {r.phep + r.vang_free || ""}
                    </td>
                  )}
                  <td data-l="Đã thu trước" className="num">
                    {r.billed || ""}
                  </td>
                  <td data-l="Giảm trừ" className="num">
                    <input
                      type="number"
                      min={0}
                      step={10000}
                      inputMode="numeric"
                      value={disc[r.student_id] ?? ""}
                      placeholder="0"
                      disabled={r.n === 0}
                      onChange={(e) => setDisc({ ...disc, [r.student_id]: e.target.value })}
                      style={{ width: 110, textAlign: "right" }}
                    />
                  </td>
                  <td data-l="Thành tiền" className="num">
                    <b>{money(amountOf(r))}</b>
                  </td>
                </tr>
              ))}
            </tbody>
            <tfoot>
              <tr>
                <td></td>
                <td>
                  <b>Tổng</b>
                </td>
                <td className="num">
                  <b>{chosen.reduce((s, r) => s + r.n, 0)}</b>
                </td>
                {!monthly && <td></td>}
                <td></td>
                <td></td>
                <td className="num">
                  <b>{money(total)}</b>
                </td>
              </tr>
            </tfoot>
          </table>
        </div>
      )}
      <div className="row-inline" style={{ marginTop: 10 }}>
        <input value={note} onChange={(e) => setNote(e.target.value)} placeholder="Ghi chú phiếu (không bắt buộc)" style={{ flex: "1 1 220px" }} />
        <button className="primary" disabled={!chosen.length || busy} onClick={create}>
          Tạo {chosen.length} phiếu thu · {money(total)}
        </button>
      </div>
    </section>
  );
}

function InvoiceList({ classId, version, onChanged }: { classId: number; version: number; onChanged: () => void }) {
  const [rows, setRows] = useState<InvoiceRow[]>([]);
  const [status, setStatus] = useState<InvoiceStatus | "">("");
  const [open, setOpen] = useState<number | null>(null);
  const [limit, setLimit] = useState(20);
  useEffect(() => {
    api.invoices({ class_id: classId }).then(setRows).catch(() => {});
  }, [classId, version]);
  const shown = rows.filter((r) => !status || r.status === status);
  const count = (s: InvoiceStatus) => rows.filter((r) => r.status === s).length;
  const owe = rows.reduce((s, r) => s + r.left, 0);

  return (
    <section className="section-card">
      <div className="toolbar" style={{ margin: 0 }}>
        <h3 style={{ margin: 0 }}>Phiếu thu của lớp</h3>
        {owe > 0 && <span className="badge bad">còn phải thu {money(owe)}</span>}
        <span className="spacer" />
        <span className="segmented">
          {(
            [
              ["", `Tất cả ${rows.length}`],
              ["chua-thu", `Chưa thu ${count("chua-thu")}`],
              ["mot-phan", `Một phần ${count("mot-phan")}`],
              ["da-thu", `Đã thu ${count("da-thu")}`],
            ] as [InvoiceStatus | "", string][]
          ).map(([k, t]) => (
            <button key={k} className={status === k ? "active" : ""} onClick={() => setStatus(k)}>
              {t}
            </button>
          ))}
        </span>
      </div>
      {shown.length === 0 && <p className="muted">Chưa có phiếu nào.</p>}
      <div className="inv-list">
        {shown.slice(0, limit).map((r) => (
          <div key={r.id} className={`inv-row${open === r.id ? " open" : ""}`}>
            <button className="inv-head" onClick={() => setOpen(open === r.id ? null : r.id)} aria-expanded={open === r.id}>
              <span className="inv-code">{r.code}</span>
              <span className="inv-name">{r.student_name}</span>
              <span className="muted small">
                {dm(r.from_date)}–{dmy(r.to_date)} · {r.n_items} {r.monthly ? "tháng" : "buổi"}
              </span>
              <span className="spacer" />
              <b>{money(r.total)}</b>
              <span className={`badge ${STATUS_CLASS[r.status]}`}>{r.status === "mot-phan" ? `còn ${money(r.left)}` : r.status_name}</span>
            </button>
            {open === r.id && <InvoicePanel id={r.id} onChanged={onChanged} />}
          </div>
        ))}
      </div>
      {shown.length > limit && <button onClick={() => setLimit(limit + 50)}>Xem thêm ({shown.length - limit})</button>}
    </section>
  );
}

function InvoicePanel({ id, onChanged }: { id: number; onChanged: () => void }) {
  const [d, setD] = useState<InvoiceDetail | null>(null);
  const [amount, setAmount] = useState("");
  const [paidOn, setPaidOn] = useState(ymd(new Date()));
  const [method, setMethod] = useState("Chuyển khoản");
  const [error, setError] = useState("");
  const [copied, setCopied] = useState(false);
  const apply = (x: InvoiceDetail) => {
    setD(x);
    setAmount(String(x.left || ""));
  };
  useEffect(() => {
    api.invoice(id).then(apply).catch((e) => setError(String(e.message)));
  }, [id]);
  const run = async (fn: () => Promise<InvoiceDetail | unknown>) => {
    setError("");
    try {
      const x = await fn();
      if (x && typeof x === "object" && "payments" in x) apply(x as InvoiceDetail);
      onChanged();
    } catch (e) {
      setError(String((e as Error).message));
    }
  };
  if (!d) return <div className="inv-body muted">{error || "Đang tải…"}</div>;
  const monthly = d.items.some((x) => x.month);
  return (
    <div className="inv-body">
      <div className="small">
        {monthly ? "Tháng: " : "Các buổi: "}
        {d.items.map((x) => (x.month ? monthLabel(x.month) : dm(x.day))).join(", ")}
      </div>
      <div className="small">
        Tiền học {money(d.amount)}
        {d.discount > 0 && ` − giảm ${money(d.discount)}`} = <b>{money(d.total)}</b>
        {d.note && ` · ${d.note}`}
        <span className="muted"> · lập bởi {d.created_by}</span>
      </div>
      {d.payments.length > 0 && (
        <ul className="inv-pays">
          {d.payments.map((p) => (
            <li key={p.id}>
              {dmy(p.paid_on)}: {money(p.amount)} · {p.method}
              {p.note && ` · ${p.note}`}{" "}
              <button
                className="link danger"
                onClick={() => {
                  if (window.confirm("Xoá lần thu này?")) run(() => api.deletePayment(p.id));
                }}
              >
                Xoá
              </button>
            </li>
          ))}
        </ul>
      )}
      {d.left > 0 && (
        <div className="row-inline">
          <span>Ghi nhận thu</span>
          <input type="number" min={0} step={10000} inputMode="numeric" value={amount} onChange={(e) => setAmount(e.target.value)} style={{ width: 130 }} />
          <span>ngày</span>
          <input type="date" value={paidOn} onChange={(e) => setPaidOn(e.target.value)} />
          <select value={method} onChange={(e) => setMethod(e.target.value)}>
            <option>Chuyển khoản</option>
            <option>Tiền mặt</option>
          </select>
          <button className="primary" disabled={!Number(amount)} onClick={() => run(() => api.addPayment(id, { amount: Number(amount), paid_on: paidOn, method }))}>
            {Number(amount) === d.left ? "Đã thu đủ" : "Ghi nhận"}
          </button>
        </div>
      )}
      <textarea className="inv-msg" readOnly rows={5} value={d.message} onFocus={(e) => e.target.select()} />
      <div className="row-inline">
        <button
          onClick={async () => {
            try {
              await navigator.clipboard.writeText(d.message);
              setCopied(true);
              setTimeout(() => setCopied(false), 2000);
            } catch {
              setError("Trình duyệt không cho chép tự động, hãy bôi đen đoạn tin nhắn ở trên để chép.");
            }
          }}
        >
          {copied ? "Đã chép" : "Chép tin nhắn gửi phụ huynh"}
        </button>
        {d.payments.length === 0 && (
          <button
            className="danger"
            onClick={() => {
              if (window.confirm(`Xoá phiếu ${d.code}? Các buổi trong phiếu sẽ trở lại "chưa thu".`)) run(() => api.deleteInvoice(id));
            }}
          >
            Xoá phiếu
          </button>
        )}
      </div>
      {error && <div className="error-text">{error}</div>}
    </div>
  );
}
