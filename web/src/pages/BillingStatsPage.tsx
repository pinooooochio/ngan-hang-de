import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { api, type BillingStats } from "../api";
import { dm, dmy, ymd } from "./ClassCalendarPage";
import { money } from "./ClassListPage";

type Preset = "thang" | "thang-truoc" | "nam" | "12-thang" | "tuy-chon";

function presetRange(p: Preset): [string, string] {
  const d = new Date();
  const y = d.getFullYear();
  const m = d.getMonth();
  if (p === "thang") return [ymd(new Date(y, m, 1)), ymd(new Date(y, m + 1, 0))];
  if (p === "thang-truoc") return [ymd(new Date(y, m - 1, 1)), ymd(new Date(y, m, 0))];
  if (p === "nam") return [`${y}-01-01`, `${y}-12-31`];
  return [ymd(new Date(y, m - 11, 1)), ymd(new Date(y, m + 1, 0))];
}

const PRESETS: [Preset, string][] = [
  ["thang", "Tháng này"],
  ["thang-truoc", "Tháng trước"],
  ["nam", "Năm nay"],
  ["12-thang", "12 tháng gần đây"],
  ["tuy-chon", "Tuỳ chọn"],
];

/** Thống kê thu tiền (Admin): đã thu, phát sinh, còn nợ, chưa lập phiếu; theo tháng, theo lớp; xuất CSV. */
export default function BillingStatsPage() {
  const [preset, setPreset] = useState<Preset>("thang");
  const [range, setRange] = useState(() => presetRange("thang"));
  const [s, setS] = useState<BillingStats | null>(null);
  const [error, setError] = useState("");
  useEffect(() => {
    if (!range[0] || !range[1]) return;
    api
      .billingStats(range[0], range[1])
      .then((x) => (setS(x), setError("")))
      .catch((e) => setError(String(e.message)));
  }, [range]);
  const choose = (p: Preset) => {
    setPreset(p);
    if (p !== "tuy-chon") setRange(presetRange(p));
  };
  const max = Math.max(1, ...(s?.months ?? []).map((m) => Math.max(m.incurred, m.paid)));
  const csv = (kind: string) => `/api/billing/export.csv?start=${range[0]}&end=${range[1]}&kind=${kind}`;
  const goClass = (id: number) => sessionStorage.setItem("nhd:thu-lop", String(id));

  return (
    <div className="stats-page">
      <h2>Thống kê thu tiền</h2>
      <div className="row-inline">
        <span className="segmented">
          {PRESETS.map(([k, t]) => (
            <button key={k} className={preset === k ? "active" : ""} onClick={() => choose(k)}>
              {t}
            </button>
          ))}
        </span>
        {preset === "tuy-chon" && (
          <>
            <input type="date" value={range[0]} onChange={(e) => setRange([e.target.value, range[1]])} />
            <span>đến</span>
            <input type="date" value={range[1]} onChange={(e) => setRange([range[0], e.target.value])} />
          </>
        )}
        <span className="muted small">
          {dmy(range[0])} – {dmy(range[1])}
        </span>
      </div>
      {error && <div className="alert error">{error}</div>}
      {s && (
        <>
          <div className="kpi-grid">
            <div className="section-card kpi">
              <span>Đã thu trong kỳ</span>
              <b className="ok-text">{money(s.paid)}</b>
            </div>
            <div className="section-card kpi">
              <span>Học phí phát sinh trong kỳ</span>
              <b>{money(s.incurred)}</b>
              <small className="muted">{s.taught} buổi đã dạy</small>
            </div>
            <div className="section-card kpi">
              <span>Còn nợ trên phiếu (đến hôm nay)</span>
              <b className="bad-text">{money(s.owe)}</b>
              <small className="muted">{s.debts.length} phiếu chưa thu đủ</small>
            </div>
            <div className="section-card kpi">
              <span>Buổi đã dạy chưa lập phiếu</span>
              <b className="warn-text">{money(s.unbilled)}</b>
              <small>
                <Link to="/lop/thu-tien">Lập phiếu thu</Link>
              </small>
            </div>
          </div>

          <div className="stats-two">
            <section className="section-card">
              <h3>Theo tháng</h3>
              {s.months.slice(Math.max(0, Math.min(s.months.length - 1, s.months.findIndex((m) => m.incurred || m.paid)))).map((m) => (
                <div key={m.month} className="bar-row">
                  <span>
                    {Number(m.month.slice(5))}/{m.month.slice(0, 4)}
                  </span>
                  <span className="bar-track" title={`Phát sinh ${money(m.incurred)}, đã thu ${money(m.paid)}`}>
                    <i style={{ width: `${(m.incurred / max) * 100}%` }} />
                    <u style={{ width: `${(m.paid / max) * 100}%` }} />
                  </span>
                  <span className="num small">
                    <b>{money(m.paid)}</b>
                    <br />
                    <span className="muted">/ {money(m.incurred)}</span>
                  </span>
                </div>
              ))}
              <p className="muted small">Không hiện các tháng đầu kỳ chưa có số liệu. Đậm: tiền đã thu (theo ngày thu). Nhạt: học phí phát sinh (theo ngày buổi học).</p>
            </section>
            <section className="section-card">
              <h3>Học viên còn nợ</h3>
              {s.debts.length === 0 ? (
                <p className="muted">Không ai còn nợ.</p>
              ) : (
                <div className="debt-list">
                  {s.debts.map((d) => (
                    <Link key={d.invoice_id} to="/lop/thu-tien" onClick={() => goClass(d.class_id)} className="debt-row">
                      <span>
                        <b>{d.student_name}</b>
                        <br />
                        <span className="muted small">
                          {d.class_name} · {dm(d.from_date)}–{dmy(d.to_date)} · {d.code}
                          {d.days > 0 && ` · lập ${d.days} ngày trước`}
                        </span>
                      </span>
                      <b className="bad-text">{money(d.left)}</b>
                    </Link>
                  ))}
                </div>
              )}
            </section>
          </div>

          <section className="section-card">
            <h3>Theo lớp</h3>
            <div className="scroll-x">
              <table className="table stack-table">
                <thead>
                  <tr>
                    <th>Lớp</th>
                    <th className="num">Sĩ số</th>
                    <th className="num">Buổi đã dạy</th>
                    <th className="num">Phát sinh</th>
                    <th className="num">Đã lập phiếu</th>
                    <th className="num">Đã thu</th>
                    <th className="num">Còn nợ</th>
                    <th className="num">Chưa lập phiếu</th>
                  </tr>
                </thead>
                <tbody>
                  {s.classes.map((c) => (
                    <tr key={c.id} className={c.archived ? "muted" : ""}>
                      <td data-l="Lớp">
                        <span className="cal-dot" style={{ background: c.color }} />{" "}
                        <Link to="/lop/thu-tien" onClick={() => goClass(c.id)}>
                          {c.name}
                        </Link>
                      </td>
                      <td data-l="Sĩ số" className="num">{c.n_members}</td>
                      <td data-l="Buổi đã dạy" className="num">{c.taught}</td>
                      <td data-l="Phát sinh" className="num">{money(c.incurred)}</td>
                      <td data-l="Đã lập phiếu" className="num">{money(c.invoiced)}</td>
                      <td data-l="Đã thu" className="num">{money(c.paid)}</td>
                      <td data-l="Còn nợ" className="num">{c.owe ? <b className="bad-text">{money(c.owe)}</b> : money(0)}</td>
                      <td data-l="Chưa lập phiếu" className="num">{c.unbilled ? <span className="warn-text">{money(c.unbilled)}</span> : money(0)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
            <p className="muted small">"Còn nợ" và "Chưa lập phiếu" tính đến hôm nay; các cột khác theo khoảng ngày đã chọn.</p>
          </section>

          <section className="section-card">
            <h3>Xuất file (mở bằng Excel)</h3>
            <div className="row-inline">
              <a className="button" href={csv("thu")} download>
                Sổ thu tiền ({dmy(range[0])} – {dmy(range[1])})
              </a>
              <a className="button" href={csv("phieu")} download>
                Danh sách phiếu thu lập trong kỳ
              </a>
            </div>
          </section>
        </>
      )}
    </div>
  );
}
