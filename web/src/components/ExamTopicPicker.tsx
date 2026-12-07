import { useEffect, useMemo, useState } from "react";
import { slugify, type CurriculumGrade, type Level } from "../api";

export type Counts = Record<Level | "ANY", number>;

export interface PickedTag {
  /** Đường dẫn thẻ (chủ đề hoặc dạng). */
  tag: string;
  counts: Counts;
}

interface Props {
  grades: CurriculumGrade[];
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
export default function ExamTopicPicker({ grades, onAdd, onClose }: Props) {
  const [grade, setGrade] = useState(grades.find((g) => g.ten === "Lớp 12")?.ten ?? grades[0]?.ten ?? "");
  const [search, setSearch] = useState("");
  // đường dẫn đã tick: chủ đề (cả chủ đề) hoặc dạng
  const [picked, setPicked] = useState<Set<string>>(new Set());
  const [open, setOpen] = useState<Set<string>>(new Set());
  const [counts, setCounts] = useState<Counts>(DEFAULT);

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
      // tick đủ mọi dạng thì gộp thành cả chủ đề
      if (dang.length > 0 && dang.every((x) => n.has(dangPath(path, x)))) {
        for (const x of dang) n.delete(dangPath(path, x));
        n.add(path);
      }
      return n;
    });

  const perRow = LEVEL_KEYS.reduce((s, l) => s + counts[l], 0) + counts.ANY;
  const add = () => onAdd([...picked].map((tag) => ({ tag, counts: { ...counts } })));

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
            <div className="muted small">Tick chủ đề để lấy câu từ mọi dạng của nó (một dòng), hoặc bấm ▸ để tick từng dạng.</div>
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
                    <span className="etp-count">{whole ? "cả chủ đề" : nDang ? `${nDang}/${t.dang.length} dạng` : `${t.dang.length} dạng`}</span>
                  </div>
                  {isOpen &&
                    t.dang
                      .filter((d) => !q || fold(t.ten).includes(q) || fold(d).includes(q))
                      .map((d) => (
                        <label key={d} className="etp-dang">
                          <input
                            type="checkbox"
                            checked={whole || picked.has(dangPath(t.path, d))}
                            onChange={(e) => toggleDang(t.path, t.dang, d, e.target.checked)}
                          />{" "}
                          {d}
                        </label>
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
                  Sẽ thêm <b>{picked.size} dòng</b>, mỗi dòng {perRow} câu, tổng <b>{picked.size * perRow} câu</b>. Dòng trùng thẻ đã có thì
                  cộng thêm.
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
