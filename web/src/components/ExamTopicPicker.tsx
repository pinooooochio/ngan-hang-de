import { useEffect, useMemo, useState } from "react";
import { api, isPassageNode, slugify, type CurriculumGrade, type Level, type PickCount } from "../api";

export type Counts = Record<Level | "ANY", number>;

export interface PickedTag {
  /** Đường dẫn thẻ (chủ đề hoặc dạng). */
  tag: string;
  counts: Counts;
  /** Chủ đề / dạng chỉ có đoạn văn: thêm dòng lấy số đoạn này (trọn cụm). */
  doan?: number;
}

interface Props {
  grades: CurriculumGrade[];
  /** Loại câu của phần đề (số câu có sẵn tính theo loại này). */
  type: string;
  onAdd: (rows: PickedTag[]) => void;
  onClose: () => void;
}

const LEVEL_KEYS: Level[] = ["NB", "TH", "VD", "VDC"];
const DEFAULT: Counts = { NB: 2, TH: 2, VD: 2, VDC: 2, ANY: 0 };

const fold = (s: string) =>
  s
    .normalize("NFD")
    .replace(/[̀-ͯ]/g, "")
    .replace(/đ/g, "d")
    .replace(/Đ/g, "D")
    .toLowerCase();

/** Hộp chọn nhiều chủ đề / dạng bài cho một phần đề. Tick cả chủ đề thành một dòng (câu lấy từ dạng bất kỳ của
 *  chủ đề); tick riêng vài dạng thì mỗi dạng một dòng. Mỗi dòng nhận cùng số câu theo mức độ. */
const TYPE_NAMES: Record<string, string> = { mcq: "trắc nghiệm", tf: "đúng/sai", short: "trả lời ngắn", essay: "tự luận" };

/** Dòng (chủ đề / dạng) có đủ câu cho số câu mỗi mức không. "Bất kỳ" lấy từ phần còn lại sau các mức. */
function shortOf(have: PickCount | undefined, want: Counts, doan = false): Level[] | "ANY" | "DOAN" | null {
  if (doan || isPassageNode(have)) return have?.doan ? null : "DOAN"; // đoạn văn: lấy 1 đoạn, cần ít nhất 1
  const h = have ?? { NB: 0, TH: 0, VD: 0, VDC: 0, all: 0, doan: 0, le: 0 };
  const lack = LEVEL_KEYS.filter((l) => want[l] > h[l]);
  if (lack.length) return lack;
  const need = LEVEL_KEYS.reduce((s, l) => s + want[l], 0) + want.ANY;
  return need > h.all ? "ANY" : null;
}

/** Số câu có sẵn theo mức độ, ô thiếu (so với số câu mỗi dòng) tô đỏ. */
function HaveChips({ have, want, show, doan }: { have: PickCount | undefined; want: Counts; show: boolean; doan?: boolean }) {
  const h = have ?? { NB: 0, TH: 0, VD: 0, VDC: 0, all: 0, doan: 0, le: 0 };
  const short = shortOf(have, want);
  if (doan || isPassageNode(have))
    return (
      <span className="etp-have" title="Chủ đề đoạn văn: ghép đề lấy trọn cả đoạn, không chia theo mức độ">
        <span className={show && !h.doan ? "short" : h.doan ? "doan" : "zero"}>
          {h.doan} đoạn · {h.all} câu
        </span>
      </span>
    );
  return (
    <span className="etp-have" title="Số câu đã duyệt có sẵn theo mức độ (tính cả các dạng con)">
      {LEVEL_KEYS.map((l) => (
        <span key={l} className={show && Array.isArray(short) && short.includes(l) ? "short" : h[l] ? "" : "zero"}>
          {l} {h[l]}
        </span>
      ))}
      {want.ANY > 0 && <span className={show && short === "ANY" ? "short" : ""}>Σ {h.all}</span>}
    </span>
  );
}

export default function ExamTopicPicker({ grades, type, onAdd, onClose }: Props) {
  const [grade, setGrade] = useState(grades.find((g) => g.ten === "Lớp 12")?.ten ?? grades[0]?.ten ?? "");
  const [search, setSearch] = useState("");
  // đường dẫn đã tick: chủ đề (cả chủ đề) hoặc dạng
  const [picked, setPicked] = useState<Set<string>>(new Set());
  const [open, setOpen] = useState<Set<string>>(new Set());
  const [counts, setCounts] = useState<Counts>(DEFAULT);
  const [have, setHave] = useState<Record<string, PickCount> | null>(null);

  useEffect(() => {
    let live = true;
    api
      .pickCounts(type)
      .then((r) => live && setHave(r))
      .catch(() => live && setHave({}));
    return () => {
      live = false;
    };
  }, [type]);

  useEffect(() => {
    const esc = (e: KeyboardEvent) => e.key === "Escape" && onClose();
    document.addEventListener("keydown", esc);
    return () => document.removeEventListener("keydown", esc);
  }, [onClose]);

  const g = grades.find((x) => x.ten === grade);
  const q = fold(search.trim());
  const topics = useMemo(
    () =>
      (g?.chu_de ?? []).filter(
        (t) => !t.label && (!q || fold(t.ten).includes(q) || fold(t.chuong).includes(q) || t.dang.some((d) => fold(d).includes(q))),
      ),
    [g, q],
  );
  const dangPath = (path: string, d: string) => `${path}/${slugify(d)}`;

  const toggleTopic = (path: string, dang: string[], on: boolean) =>
    setPicked((s) => {
      const n = new Set(s);
      for (const d of dang) n.delete(dangPath(path, d));
      if (on) n.add(path);
      else n.delete(path);
      return n;
    });
  const toggleDang = (path: string, dang: string[], d: string, on: boolean) =>
    setPicked((s) => {
      const n = new Set(s);
      const dp = dangPath(path, d);
      if (n.has(path)) {
        // đang chọn cả chủ đề: bỏ một dạng thì giữ các dạng còn lại
        n.delete(path);
        for (const x of dang) n.add(dangPath(path, x));
      }
      if (on) n.add(dp);
      else n.delete(dp);
      // tick từng dạng (kể cả đủ mọi dạng) thì vẫn mỗi dạng một dòng; muốn gộp thì tick ô chủ đề
      return n;
    });

  const perRow = LEVEL_KEYS.reduce((s, l) => s + counts[l], 0) + counts.ANY;
  // chủ đề chỉ có đoạn văn: chủ đề và mọi dạng con của nó (kể cả dạng chưa có câu) lấy theo đoạn
  const doanPaths = useMemo(() => {
    const out = new Set<string>();
    if (!have) return out;
    for (const gr of grades)
      for (const t of gr.chu_de)
        if (isPassageNode(have[t.path])) {
          out.add(t.path);
          for (const d of t.dang) out.add(`${t.path}/${slugify(d)}`);
        }
    for (const [p, c] of Object.entries(have)) if (isPassageNode(c)) out.add(p);
    return out;
  }, [have, grades]);
  const shortRows = have ? [...picked].filter((p) => shortOf(have[p], counts, doanPaths.has(p))) : [];
  const add = () => onAdd([...picked].map((tag) => (doanPaths.has(tag) ? { tag, counts: { ...counts }, doan: 1 } : { tag, counts: { ...counts } })));
  const nDoanRows = [...picked].filter((p) => doanPaths.has(p)).length;

  let chapter: string | null = null;
  return (
    <div className="etp-overlay" onMouseDown={(e) => e.target === e.currentTarget && onClose()}>
      <div className="etp" role="dialog" aria-modal="true" aria-label="Chọn nhiều chủ đề / dạng">
        <div className="etp-head">
          <b>Chọn nhiều chủ đề / dạng</b>
          <span className="spacer" />
          <button className="link" onClick={onClose}>
            Đóng
          </button>
        </div>
        <div className="etp-body">
          <div className="etp-tree">
            <div className="toolbar">
              <select value={grade} onChange={(e) => setGrade(e.target.value)}>
                {[...new Set(grades.map((x) => x.bac))].map((bac) => (
                  <optgroup key={bac} label={bac}>
                    {grades
                      .filter((x) => x.bac === bac)
                      .map((x) => (
                        <option key={x.slug} value={x.ten}>
                          {x.ten}
                        </option>
                      ))}
                  </optgroup>
                ))}
              </select>
              <input placeholder="Tìm chủ đề, dạng…" value={search} onChange={(e) => setSearch(e.target.value)} autoFocus />
            </div>
            <div className="muted small">
              Tick ô chủ đề: một dòng, câu lấy từ mọi dạng. Bấm ▸ rồi tick từng dạng: mỗi dạng một dòng. Số bên phải là câu{" "}
              {TYPE_NAMES[type] ?? ""} đã duyệt có sẵn theo mức độ; chỗ đã tick mà không đủ sẽ tô đỏ. Chủ đề đoạn văn (đọc hiểu, điền từ) lấy
              theo số đoạn, mỗi dòng một đoạn trọn vẹn.
            </div>
            {topics.length === 0 && <p className="muted">Không có chủ đề nào khớp.</p>}
            {topics.map((t) => {
              const whole = picked.has(t.path);
              const nDang = whole ? t.dang.length : t.dang.filter((d) => picked.has(dangPath(t.path, d))).length;
              const isOpen = open.has(t.path) || !!q;
              const head =
                t.chuong && t.chuong !== chapter ? (
                  <div className="etp-chap" key={`c-${t.chuong}`}>
                    {t.chuong}
                  </div>
                ) : null;
              chapter = t.chuong || chapter;
              return (
                <div key={t.path}>
                  {head}
                  <div className="etp-topic">
                    <button
                      className="etp-caret"
                      aria-label={isOpen ? "Thu các dạng" : "Mở các dạng"}
                      disabled={!t.dang.length}
                      onClick={() =>
                        setOpen((s) => {
                          const n = new Set(s);
                          if (n.has(t.path)) n.delete(t.path);
                          else n.add(t.path);
                          return n;
                        })
                      }
                    >
                      {t.dang.length ? (isOpen ? "▾" : "▸") : ""}
                    </button>
                    <label>
                      <input
                        type="checkbox"
                        checked={whole}
                        ref={(el) => {
                          if (el) el.indeterminate = !whole && nDang > 0;
                        }}
                        onChange={(e) => toggleTopic(t.path, t.dang, e.target.checked)}
                      />{" "}
                      {t.ten}
                    </label>
                    <span className="etp-count">
                      {whole ? "cả chủ đề" : nDang ? `${nDang}/${t.dang.length} dạng` : `${t.dang.length} dạng`}
                    </span>
                    {have && <HaveChips have={have[t.path]} want={counts} show={whole} doan={doanPaths.has(t.path)} />}
                  </div>
                  {isOpen &&
                    t.dang
                      .filter((d) => !q || fold(t.ten).includes(q) || fold(d).includes(q))
                      .map((d) => (
                        <div key={d} className="etp-dang">
                          <label>
                            <input
                              type="checkbox"
                              checked={whole || picked.has(dangPath(t.path, d))}
                              onChange={(e) => toggleDang(t.path, t.dang, d, e.target.checked)}
                            />{" "}
                            {d}
                          </label>
                          {have && (
                            <HaveChips
                              have={have[dangPath(t.path, d)]}
                              want={counts}
                              show={picked.has(dangPath(t.path, d))}
                              doan={doanPaths.has(dangPath(t.path, d))}
                            />
                          )}
                        </div>
                      ))}
                </div>
              );
            })}
          </div>
          <div className="etp-opts">
            <b>Số câu mỗi dòng</b>
            <div className="etp-levels">
              {[...LEVEL_KEYS, "ANY" as const].map((l) => (
                <label key={l}>
                  {l === "ANY" ? "Bất kỳ" : l}
                  <input
                    type="number"
                    min={0}
                    max={200}
                    value={counts[l]}
                    onChange={(e) => setCounts({ ...counts, [l]: Math.max(0, Math.min(200, Number(e.target.value) || 0)) })}
                  />
                </label>
              ))}
            </div>
            <div className="etp-sum">
              {picked.size ? (
                <>
                  Sẽ thêm <b>{picked.size} dòng</b>
                  {nDoanRows < picked.size && (
                    <>
                      , mỗi dòng {perRow} câu, tổng <b>{(picked.size - nDoanRows) * perRow} câu</b>
                    </>
                  )}
                  {nDoanRows > 0 && (
                    <>
                      {nDoanRows < picked.size ? " và " : ", "}
                      <b>{nDoanRows} đoạn văn</b> (lấy trọn đoạn)
                    </>
                  )}
                  . Dòng trùng thẻ đã có thì cộng thêm.
                  {shortRows.length > 0 && (
                    <div className="etp-short">
                      <b>{shortRows.length} dòng không đủ câu</b> (ô đỏ bên trái). Giảm số câu, chọn chủ đề khác hoặc sinh thêm câu trước.
                    </div>
                  )}
                </>
              ) : (
                "Chưa tick chủ đề hay dạng nào."
              )}
            </div>
          </div>
        </div>
        <div className="etp-foot">
          <button disabled={!picked.size} onClick={() => setPicked(new Set())}>
            Bỏ chọn hết
          </button>
          <button className="primary" disabled={!picked.size || !perRow} onClick={add}>
            Thêm vào phần
          </button>
        </div>
      </div>
    </div>
  );
}
