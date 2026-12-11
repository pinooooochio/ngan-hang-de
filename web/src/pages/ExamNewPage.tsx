import { useEffect, useRef, useState } from "react";
import { useNavigate, useSearchParams } from "react-router-dom";
import {
  api,
  type ExamTemplate,
  type TemplateIn,
  LEVELS,
  TYPES,
  typeLabel,
  type Level,
  type PickRow,
  type QType,
  type QuestionSummary,
  type SectionSpec,
  type SpaceSize,
  type TagNode,
  type CurriculumGrade,
  type PickCount,
  isPassageNode,
} from "../api";
import { TagSelect } from "../components/TagTree";
import ExamTopicPicker, { type Counts, type PickedTag } from "../components/ExamTopicPicker";
import { useSubject } from "../subject";
import SpaceOption from "../components/SpaceOption";
import { FolderSelect } from "../components/FolderBoard";
import { useAuth } from "../auth";
import Tex from "../components/Tex";

const SECTION_NAMES: Record<QType, string> = {
  mcq: "Câu trắc nghiệm nhiều phương án lựa chọn",
  tf: "Câu trắc nghiệm đúng sai",
  short: "Câu trắc nghiệm trả lời ngắn",
  essay: "Tự luận",
};

const ROMAN = ["I", "II", "III", "IV", "V", "VI"];

/** Ma trận một phần: mỗi thẻ một dòng, số câu theo từng mức độ ("ANY" = mức bất kỳ). */
interface MRow {
  tag?: string;
  counts: Counts;
  /** Dòng đoạn văn: số đoạn lấy trọn cụm (khi đó bỏ qua counts). */
  doan?: number;
}
type Section = Omit<SectionSpec, "pick"> & { rows: MRow[] };

const CELLS: (Level | "ANY")[] = ["NB", "TH", "VD", "VDC", "ANY"];
const CELL_LABEL: Record<Level | "ANY", string> = { NB: "NB", TH: "TH", VD: "VD", VDC: "VDC", ANY: "Bất kỳ" };
const zero = (): Counts => ({ NB: 0, TH: 0, VD: 0, VDC: 0, ANY: 0 });
const rowTotal = (r: MRow) => (r.doan ? 0 : CELLS.reduce((n, l) => n + (r.counts[l] || 0), 0));

/** Dòng ma trận dạng cũ (thẻ × mức độ × số câu) -> mỗi thẻ một dòng, gộp các mức. */
function toRows(pick: PickRow[]): MRow[] {
  const out: MRow[] = [];
  for (const p of pick) {
    if (p.passages) {
      out.push({ tag: p.tag, counts: zero(), doan: p.passages });
      continue;
    }
    let r = out.find((x) => !x.doan && (x.tag ?? "") === (p.tag ?? ""));
    if (!r) out.push((r = { tag: p.tag, counts: zero() }));
    r.counts[p.level ?? "ANY"] += p.count;
  }
  return out;
}

/** Ngược lại: gửi cho máy chủ (và lưu khung) theo dạng thẻ × mức độ × số câu, bỏ ô 0. */
const toPick = (rows: MRow[]): PickRow[] =>
  rows.flatMap((r) =>
    r.doan ? [{ ...(r.tag ? { tag: r.tag } : {}), passages: r.doan, count: 1 }] :
    CELLS.filter((l) => r.counts[l] > 0).map((l) => ({ ...(r.tag ? { tag: r.tag } : {}), ...(l !== "ANY" ? { level: l } : {}), count: r.counts[l] })),
  );

const toSpec = (s: Section): SectionSpec => {
  const { rows, ...rest } = s;
  return { ...rest, pick: toPick(rows) };
};

/** "12 câu", "2 đoạn văn" hoặc "12 câu + 2 đoạn văn". */
const countText = (n: number, doan: number) => (doan ? `${n ? `${n} câu + ` : ""}${doan} đoạn văn` : `${n} câu`);

const anyRow = (n: number): MRow[] => [{ counts: { ...zero(), ANY: n } }];

// Cấu trúc đề tốt nghiệp THPT môn Toán từ 2025
const THPT_2025: Section[] = [
  { name: `PHẦN I. ${SECTION_NAMES.mcq}`, type: "mcq", points: 0.25, rows: anyRow(12), ids: [] },
  { name: `PHẦN II. ${SECTION_NAMES.tf}`, type: "tf", rows: anyRow(4), ids: [] },
  { name: `PHẦN III. ${SECTION_NAMES.short}`, type: "short", points: 0.5, rows: anyRow(6), ids: [] },
];

/** Đề thi tốt nghiệp THPT môn Tiếng Anh từ 2025: 40 câu trắc nghiệm, 50 phút. */
const THPT_2025_ANH: Section[] = [{ name: `PHẦN I. ${SECTION_NAMES.mcq}`, type: "mcq", points: 0.25, rows: anyRow(40), ids: [] }];
const defaultFrame = (mon: string) => (mon === "Tiếng Anh" ? THPT_2025_ANH : THPT_2025);
const defaultDuration = (mon: string) => (mon === "Tiếng Anh" ? 50 : 90);

const today = () => new Date().toISOString().slice(0, 10);

/** Phần của khung đề: bỏ câu chọn tay và dòng ma trận trống, để so sánh và lưu. */
const frameOf = (sections: Section[]) =>
  sections.map(({ name, type, points, rows }) => ({
    name,
    type,
    ...(points !== undefined ? { points } : {}),
    pick: toPick(rows),
  }));

const toSections = (sections: { name?: string; type: QType; points?: number; pick?: PickRow[] }[]): Section[] =>
  sections.map((s) => ({ name: s.name ?? "", type: s.type, points: s.points ?? undefined, rows: toRows(s.pick ?? []), ids: [] }));

const FILE_KIND = "nhd-khung-de";

export default function ExamNewPage() {
  const { me } = useAuth();
  const { mon, inMon } = useSubject();
  const navigate = useNavigate();
  const [title, setTitle] = useState("");
  const [date, setDate] = useState(today());
  const [duration, setDuration] = useState<number | "">(() => defaultDuration(mon));
  const [variants, setVariants] = useState(4);
  const [firstCode, setFirstCode] = useState(101);
  const [vary, setVary] = useState(true);
  const [chua, setChua] = useState<SpaceSize | null>(null);
  const [folderId, setFolderId] = useState<number | null>(null);
  const [sections, setSections] = useState<Section[]>(() => defaultFrame(mon));
  const [allGrades, setGrades] = useState<CurriculumGrade[]>([]);
  const grades = allGrades.filter((g) => (g.mon ?? "Toán") === mon);
  const [pickerFor, setPickerFor] = useState<number | null>(null);
  const [allTags, setTags] = useState<TagNode[]>([]);
  const tags = allTags.filter((t) => inMon(t.path));
  // đổi môn khi khung đề còn để mặc định: dùng khung mặc định của môn mới
  const lastMon = useRef(mon);
  useEffect(() => {
    const prev = lastMon.current;
    lastMon.current = mon;
    if (prev === mon || tplId !== null) return;
    if (JSON.stringify(frameOf(sections)) === JSON.stringify(frameOf(defaultFrame(prev)))) {
      setSections(defaultFrame(mon));
      if (duration === defaultDuration(prev)) setDuration(defaultDuration(mon));
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [mon]);
  const [avail, setAvail] = useState<{ rows: number[]; unused?: number[]; problems: string[] }[]>([]);
  const [picked, setPicked] = useState<Record<string, QuestionSummary>>({});
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [templates, setTemplates] = useState<ExamTemplate[]>([]);
  const [tplId, setTplId] = useState<number | null>(null);
  const [message, setMessage] = useState("");
  const [searchParams] = useSearchParams();

  useEffect(() => {
    api.tags(true).then(setTags);
    api.genCurriculum().then((c) => setGrades(c.grades));
    api.listTemplates().then((list) => {
      setTemplates(list);
      const k = Number(searchParams.get("khung"));
      const t = list.find((x) => x.id === k);
      if (t) applyTemplate(t);
    });
    // Ghép đề mới theo khung của một đề trong kho
    const fromExam = Number(searchParams.get("tu_de"));
    if (fromExam)
      api.getExam(fromExam).then((e) => {
        const secs = (e.config.section ?? []) as Parameters<typeof toSections>[0];
        if (secs.length) setSections(toSections(secs));
        if (e.duration) setDuration(e.duration);
        setVariants(e.n_variants || variants);
        setChua(e.chua ?? null);
        setFolderId(e.folder_id ?? null);
        setMessage(`Đã lấy khung của đề "${e.title}" (bỏ các câu chọn tay). Có thể lưu thành khung để dùng lại.`);
      });
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const current = templates.find((t) => t.id === tplId) ?? null;
  const dirty =
    !!current &&
    (JSON.stringify(frameOf(sections)) !== JSON.stringify(frameOf(toSections(current.sections))) ||
      (current.duration ?? "") !== duration ||
      (current.variants ?? variants) !== variants);

  function applyTemplate(t: ExamTemplate) {
    setTplId(t.id);
    setSections(toSections(t.sections));
    if (t.duration) setDuration(t.duration);
    if (t.variants) setVariants(t.variants);
    setMessage("");
  }

  const templateBody = (name: string, description: string): TemplateIn => ({
    name,
    description,
    duration: duration === "" ? undefined : duration,
    variants,
    mon,
    sections: frameOf(sections).map((s) => ({ ...s, ids: [] })),
  });

  const runTpl = async (fn: () => Promise<void>) => {
    setError("");
    setMessage("");
    try {
      await fn();
    } catch (e) {
      setError(String((e as Error).message));
    }
  };

  const saveAsNew = () =>
    runTpl(async () => {
      const name = window.prompt("Tên khung đề mới", current ? `${current.name} (bản sửa)` : title.trim())?.trim();
      if (!name) return;
      const t = await api.createTemplate(templateBody(name, current?.description ?? ""));
      setTemplates([...templates, t].sort((a, b) => a.name.localeCompare(b.name)));
      setTplId(t.id);
      setMessage(`Đã lưu khung "${t.name}".`);
    });

  const saveOver = () =>
    runTpl(async () => {
      if (!current) return;
      const name = window.prompt("Lưu đè khung đề (có thể đổi tên)", current.name)?.trim();
      if (!name) return;
      const t = await api.updateTemplate(current.id, templateBody(name, current.description));
      setTemplates(templates.map((x) => (x.id === t.id ? t : x)));
      setMessage(`Đã cập nhật khung "${t.name}".`);
    });

  const removeTpl = () =>
    runTpl(async () => {
      if (!current || !window.confirm(`Xoá khung "${current.name}"? Các đề đã ghép không bị ảnh hưởng.`)) return;
      await api.deleteTemplate(current.id);
      setTemplates(templates.filter((x) => x.id !== current.id));
      setTplId(null);
    });

  const exportTpl = () => {
    const name = current?.name ?? (title.trim() || "khung-de");
    const data = { kind: FILE_KIND, version: 1, ...templateBody(name, current?.description ?? "") };
    const url = URL.createObjectURL(new Blob([JSON.stringify(data, null, 2)], { type: "application/json" }));
    const a = document.createElement("a");
    a.href = url;
    a.download = `${name}.json`;
    a.click();
    URL.revokeObjectURL(url);
  };

  const importTpl = (file: File) =>
    runTpl(async () => {
      let data: TemplateIn & { kind?: string };
      try {
        data = JSON.parse(await file.text());
      } catch {
        throw new Error("File không phải JSON hợp lệ");
      }
      if (data.kind !== FILE_KIND || !Array.isArray(data.sections)) throw new Error("File không phải khung đề xuất từ trang này");
      let name = data.name?.trim() || file.name.replace(/\.json$/i, "");
      while (templates.some((t) => t.name === name)) {
        const next = window.prompt(`Đã có khung tên "${name}". Đặt tên khác cho khung nhập vào:`, `${name} (2)`)?.trim();
        if (!next) return;
        name = next;
      }
      const t = await api.createTemplate({ ...data, name, sections: frameOf(toSections(data.sections)).map((s) => ({ ...s, ids: [] })) });
      setTemplates([...templates, t].sort((a, b) => a.name.localeCompare(b.name)));
      applyTemplate(t);
      setMessage(`Đã nhập khung "${t.name}".`);
    });

  // Kiểm tra số câu còn trong ngân hàng mỗi khi ma trận đổi
  useEffect(() => {
    const t = setTimeout(() => {
      // mỗi ô (thẻ × mức độ) hỏi riêng số câu có sẵn, kể cả ô đang để 0
      api
        .availability(
          sections.map((s) => ({
            ...toSpec(s),
            pick: s.rows.flatMap((r) =>
              CELLS.map((l) => ({
                ...(r.tag ? { tag: r.tag } : {}),
                ...(r.doan ? { passages: 1 } : l !== "ANY" ? { level: l } : {}),
                count: 1,
              })),
            ),
          })),
          mon,
        )
        .then((r) => setAvail(r.sections))
        .catch(() => setAvail([]));
    }, 300);
    return () => clearTimeout(t);
  }, [sections, mon]);

  // Số câu / đoạn văn có sẵn theo thẻ, cho từng loại câu: biết thẻ nào chỉ có đoạn văn
  const [pcs, setPcs] = useState<Record<string, Record<string, PickCount>>>({});
  const typesKey = [...new Set(sections.map((s) => s.type))].sort().join(",");
  useEffect(() => {
    for (const t of typesKey.split(",")) {
      if (!t || pcs[t]) continue;
      api
        .pickCounts(t)
        .then((r) => setPcs((m) => ({ ...m, [t]: r })))
        .catch(() => undefined);
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [typesKey]);
  const passageTag = (type: string, tag?: string) => !!tag && isPassageNode(pcs[type]?.[tag]);

  const updateSection = (i: number, patch: Partial<Section>) =>
    setSections(sections.map((s, k) => (k === i ? { ...s, ...patch } : s)));
  const updateRow = (i: number, r: number, patch: Partial<MRow>) =>
    updateSection(i, { rows: sections[i].rows.map((row, k) => (k === r ? { ...row, ...patch } : row)) });

  // Thêm các dòng từ hộp chọn nhiều chủ đề: thẻ đã có dòng thì cộng thêm số câu
  const addPicked = (i: number, add: PickedTag[]) => {
    const rows = sections[i].rows.map((r) => ({ ...r, counts: { ...r.counts } }));
    for (const a of add) {
      if (a.doan) {
        const d = rows.find((x) => x.doan && x.tag === a.tag);
        if (d) d.doan = (d.doan ?? 0) + a.doan;
        else rows.push({ tag: a.tag, counts: zero(), doan: a.doan });
        continue;
      }
      const r = rows.find((x) => !x.doan && (x.tag ?? "") === a.tag);
      if (r) for (const l of CELLS) r.counts[l] += a.counts[l];
      else rows.push({ tag: a.tag, counts: { ...a.counts } });
    }
    // bỏ dòng giữ chỗ "Mọi thẻ, mức bất kỳ" (như cấu trúc THPT 2025 điền sẵn): đã chọn chủ đề cụ thể thì thay nó
    updateSection(i, { rows: rows.filter((r) => r.tag || r.doan || CELLS.some((l) => l !== "ANY" && r.counts[l] > 0)) });
    setPickerFor(null);
  };

  const addSection = () => {
    const type: QType = "essay";
    setSections([...sections, { name: `PHẦN ${ROMAN[sections.length] ?? sections.length + 1}. ${SECTION_NAMES[type]}`, type, rows: [], ids: [] }]);
  };

  const tagName = (path?: string) => (path ? tags.find((t) => t.path === path)?.names.join(" › ") ?? path : "Mọi thẻ");
  const totalOf = (s: Section) => s.ids.length + s.rows.reduce((n, r) => n + rowTotal(r), 0);
  const total = sections.reduce((n, s) => n + totalOf(s), 0);
  const doanOf = (s: Section) => s.rows.reduce((n, r) => n + (r.doan ?? 0), 0);
  const totalDoan = sections.reduce((n, s) => n + doanOf(s), 0);
  const haveOf = (i: number, k: number, l: Level | "ANY") => avail[i]?.rows[k * CELLS.length + CELLS.indexOf(l)];
  const shortages = sections.flatMap((s, i) =>
    s.rows.flatMap((r, k) =>
      r.doan ? (() => {
        const have = haveOf(i, k, "NB");
        return have !== undefined && have < r.doan
          ? [`${s.name || `Phần ${i + 1}`}: ${tagName(r.tag)} cần ${r.doan} đoạn văn, chỉ có ${have}`]
          : [];
      })() :
      CELLS.flatMap((l) => {
        const have = haveOf(i, k, l);
        const want = r.counts[l];
        return want > 0 && have !== undefined && have < want
          ? [`${s.name || `Phần ${i + 1}`}: ${tagName(r.tag)}, ${CELL_LABEL[l]} cần ${want} câu, chỉ có ${have}`]
          : [];
      }),
    ),
  );
  const problems = [...shortages, ...avail.flatMap((a) => a.problems)];

  const submit = async () => {
    setBusy(true);
    setError("");
    try {
      const exam = await api.createExam({
        title: title.trim(),
        mon,
        date: date || undefined,
        duration: duration === "" ? undefined : duration,
        variants,
        first_code: firstCode,
        vary,
        chua,
        folder_id: folderId,
        sections: sections.map(toSpec),
      });
      navigate(`/de/${exam.id}`);
    } catch (e) {
      setError(String((e as Error).message));
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="exam-new">
      <h2>Ghép đề mới · {mon}</h2>
      <div className="form-grid">
        <label>
          Tiêu đề (chủ đề)
          <input value={title} onChange={(e) => setTitle(e.target.value)} placeholder="Ví dụ: Kiểm tra giữa kỳ Vectơ trong không gian" />
        </label>
        <label>
          Ngày
          <input type="date" value={date} onChange={(e) => setDate(e.target.value)} />
        </label>
        <label>
          Thời gian (phút)
          <input type="number" min={1} value={duration} onChange={(e) => setDuration(e.target.value === "" ? "" : Number(e.target.value))} />
        </label>
        <label>
          Số mã đề
          <input type="number" min={1} max={30} value={variants} onChange={(e) => setVariants(Number(e.target.value))} />
        </label>
        <label>
          Mã đề đầu tiên
          <input type="number" value={firstCode} onChange={(e) => setFirstCode(Number(e.target.value))} />
        </label>
      </div>
      <label className="inline vary-toggle">
        <input type="checkbox" checked={vary} onChange={(e) => setVary(e.target.checked)} /> Đổi biến thể mỗi lần làm
        <span className="muted small">
          {" "}
          (khi học viên luyện đề này, câu có nhóm biến thể được thay bằng biến thể họ chưa làm; bản PDF in ra vẫn giữ nguyên)
        </span>
      </label>
      <div className="vary-toggle">
        <SpaceOption value={chua} onChange={setChua} label="Xuất thêm bản chữa đề (dòng kẻ chấm sau mỗi câu, PDF riêng mỗi mã đề)" />
      </div>
      <label className="inline folder-pick">
        Lưu vào thư mục <FolderSelect kind="de" mon={mon} value={folderId} onChange={setFolderId} />
      </label>
      <p className="hint">
        Mỗi đề lấy tối đa một câu của một nhóm biến thể, và ưu tiên câu ít được dùng nhất (trong các đề đã ghép và các lượt
        luyện).
      </p>

      <section className="section-card template-bar">
        <div className="toolbar">
          <b>Khung đề</b>
          <select
            value={tplId ?? ""}
            onChange={(e) => {
              const t = templates.find((x) => x.id === Number(e.target.value));
              if (t) applyTemplate(t);
              else setTplId(null);
            }}
          >
            <option value="">{templates.length ? "Chọn khung đã lưu…" : "Chưa có khung nào"}</option>
            {templates.filter((t) => (t.mon ?? "Toán") === mon || t.id === tplId).map((t) => (
              <option key={t.id} value={t.id}>
                {t.name} ({t.n_questions} câu)
              </option>
            ))}
          </select>
          {current && dirty && <span className="muted small">đã sửa so với khung</span>}
          <span className="spacer" />
          {current && (
            <button disabled={!dirty} onClick={saveOver} title="Ghi phần đang sửa vào khung này">
              Lưu đè khung
            </button>
          )}
          <button onClick={saveAsNew}>Lưu thành khung mới</button>
          <button onClick={exportTpl} title="Tải khung hiện tại về máy dưới dạng file .json">
            Xuất file
          </button>
          <label className="button">
            Nhập file
            <input
              type="file"
              accept=".json,application/json"
              hidden
              onChange={(e) => {
                const f = e.target.files?.[0];
                e.target.value = "";
                if (f) importTpl(f);
              }}
            />
          </label>
          {current && me.role === "admin" && (
            <button className="link danger" onClick={removeTpl}>
              Xoá khung
            </button>
          )}
        </div>
        <div className="hint">
          Khung lưu các phần, loại câu, điểm, ma trận thẻ × mức độ × số câu, thời gian và số mã đề; không lưu câu chọn tay.
        </div>
        {message && <div className="alert ok">{message}</div>}
      </section>

      <div className="toolbar">
        <button onClick={() => { setSections(defaultFrame(mon)); setDuration(defaultDuration(mon)); setTplId(null); }}>
          Điền cấu trúc THPT 2025{mon === "Tiếng Anh" ? " (40 câu, 50 phút)" : ""}
        </button>
        <button onClick={addSection}>+ Thêm phần</button>
      </div>

      {sections.map((s, i) => (
        <section key={i} className="section-card">
          <div className="section-head">
            <input className="section-name" value={s.name} onChange={(e) => updateSection(i, { name: e.target.value })} />
            <select
              value={s.type}
              onChange={(e) => updateSection(i, { type: e.target.value as QType, ids: [] })}
              title="Loại câu của phần này"
            >
              {TYPES.map((t) => (
                <option key={t.value} value={t.value}>
                  {t.label}
                </option>
              ))}
            </select>
            <label className="inline">
              Điểm mỗi câu
              <input
                type="number"
                step={0.05}
                min={0}
                value={s.points ?? ""}
                onChange={(e) => updateSection(i, { points: e.target.value === "" ? undefined : Number(e.target.value) })}
              />
            </label>
            <span className="muted">
              {countText(totalOf(s), doanOf(s))}
            </span>
            <button className="link danger" onClick={() => setSections(sections.filter((_, k) => k !== i))}>
              Xoá phần
            </button>
          </div>

          <div className="matrix-box">
            <table className="matrix level-matrix">
              <thead>
                <tr>
                  <th>Thẻ (lớp / chủ đề / dạng)</th>
                  {CELLS.map((l) => (
                    <th key={l} className="num">
                      {CELL_LABEL[l]}
                    </th>
                  ))}
                  <th className="num">Cộng</th>
                  <th />
                </tr>
              </thead>
              <tbody>
                {s.rows.map((r, k) => (
                  <tr key={k}>
                    <td>
                      <TagSelect
                        tags={tags}
                        value={r.tag ?? ""}
                        placeholder="Mọi thẻ"
                        onChange={(p) => updateRow(i, k, { tag: p || undefined, doan: passageTag(s.type, p) ? r.doan ?? 1 : undefined })}
                      />
                    </td>
                    {r.doan ? (
                      <td colSpan={CELLS.length} className="doan-cell">
                        <label className="inline">
                          Số đoạn văn
                          <input
                            type="number"
                            min={1}
                            max={20}
                            className="count"
                            value={r.doan}
                            onChange={(e) => updateRow(i, k, { doan: Math.max(1, Math.min(20, Number(e.target.value) || 1)) })}
                          />
                        </label>
                        <span className={`have ${(haveOf(i, k, "NB") ?? 99) < r.doan ? "short" : ""}`}>
                          {haveOf(i, k, "NB") === undefined ? "…" : `có ${haveOf(i, k, "NB")} đoạn`}
                        </span>
                        <span className="muted small">lấy trọn cả đoạn (mọi câu của đoạn, không chia theo mức độ)</span>
                      </td>
                    ) : CELLS.map((l) => {
                      const have = haveOf(i, k, l);
                      const want = r.counts[l];
                      const unused = avail[i]?.unused?.[k * CELLS.length + CELLS.indexOf(l)];
                      return (
                        <td key={l} className="num">
                          <input
                            type="number"
                            min={0}
                            className={`count ${want ? "" : "zero"}`}
                            aria-label={`${tagName(r.tag)} ${CELL_LABEL[l]}`}
                            value={want}
                            onChange={(e) => updateRow(i, k, { counts: { ...r.counts, [l]: Math.max(0, Number(e.target.value) || 0) } })}
                          />
                          <span
                            className={`have ${want > 0 && have !== undefined && have < want ? "short" : ""}`}
                            title={unused !== undefined ? `${unused} câu chưa dùng trong đề hay lượt luyện nào` : undefined}
                          >
                            {have === undefined ? "…" : `có ${have}`}
                          </span>
                        </td>
                      );
                    })}
                    <td className="num">
                      <b>{r.doan ? `${r.doan} đoạn` : rowTotal(r)}</b>
                    </td>
                    <td>
                      <button className="link" onClick={() => updateSection(i, { rows: s.rows.filter((_, x) => x !== k) })}>
                        Xoá
                      </button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <div className="toolbar">
            <button className="primary" onClick={() => setPickerFor(i)} disabled={!grades.length}>
              + Chọn nhiều chủ đề / dạng
            </button>
            <button className="link" onClick={() => updateSection(i, { rows: [...s.rows, { counts: zero() }] })}>
              + Thêm một dòng
            </button>
            <span className="muted small">Số "có N" là câu {typeLabel(s.type).toLowerCase()} đã duyệt trong ngân hàng; đỏ là không đủ.</span>
          </div>

          {s.ids.length > 0 && (
            <div className="picked">
              <div className="muted">Câu chọn tay:</div>
              {s.ids.map((code) => (
                <div key={code} className="picked-item">
                  <span className="code">{code}</span>
                  <span className="picked-stem">{picked[code] ? <Tex source={picked[code].sample?.stem ?? picked[code].stem} inline /> : null}</span>
                  <button className="link" onClick={() => updateSection(i, { ids: s.ids.filter((c) => c !== code) })}>
                    Bỏ
                  </button>
                </div>
              ))}
            </div>
          )}
          <QuestionPicker
            type={s.type}
            tags={tags}
            exclude={new Set(sections.flatMap((x) => x.ids))}
            onPick={(q) => {
              setPicked({ ...picked, [q.code]: q });
              updateSection(i, { ids: [...s.ids, q.code] });
            }}
          />
        </section>
      ))}

      {pickerFor !== null && <ExamTopicPicker grades={grades} type={sections[pickerFor]?.type ?? "mcq"} onAdd={(rows) => addPicked(pickerFor, rows)} onClose={() => setPickerFor(null)} />}

      <div className="submit-bar">
        <div>
          <b>
            Tổng {countText(total, totalDoan)}
          </b>
          , {variants} mã đề.
          {problems.length > 0 && (
            <div className="submit-problems">
              {problems.map((p) => (
                <div key={p} className="alert warn">
                  {p}
                </div>
              ))}
            </div>
          )}
          {error && <div className="alert error">{error}</div>}
        </div>
        <button className="primary" disabled={busy || !title.trim() || total + totalDoan === 0 || problems.length > 0} onClick={submit}>
          {busy ? "Đang tạo…" : "Tạo đề"}
        </button>
      </div>
    </div>
  );
}

/** Tìm và chọn tay câu đã duyệt trong ngân hàng cho một phần. */
function QuestionPicker({
  type,
  tags,
  exclude,
  onPick,
}: {
  type: QType;
  tags: TagNode[];
  exclude: Set<string>;
  onPick: (q: QuestionSummary) => void;
}) {
  const [open, setOpen] = useState(false);
  const [q, setQ] = useState("");
  const [tag, setTag] = useState("");
  const [items, setItems] = useState<QuestionSummary[]>([]);
  const { mon } = useSubject();

  useEffect(() => {
    if (!open) return;
    const t = setTimeout(() => {
      api
        .listQuestions({ type, status: "approved", q, tag, limit: 10, mon: tag || /[,;\n]/.test(q) ? undefined : mon })
        .then((r) => setItems(r.items));
    }, 250);
    return () => clearTimeout(t);
  }, [open, q, tag, type, mon]);

  if (!open)
    return (
      <button className="link" onClick={() => setOpen(true)}>
        + Chọn tay câu từ ngân hàng
      </button>
    );
  return (
    <div className="picker">
      <div className="picker-head">
        <input placeholder="Tìm theo nội dung hoặc mã câu" value={q} onChange={(e) => setQ(e.target.value)} autoFocus />
        <TagSelect tags={tags} value={tag} placeholder="Mọi thẻ" onChange={setTag} />
        <button className="link" onClick={() => setOpen(false)}>
          Đóng
        </button>
      </div>
      {items
        .filter((it) => !exclude.has(it.code))
        .map((it) => (
          <div key={it.code} className="picker-item" onClick={() => onPick(it)}>
            <span className="code">{it.code}</span>
            <Tex source={it.sample?.stem ?? it.stem} inline />
          </div>
        ))}
      {items.length === 0 && <div className="muted">Không có câu {typeLabel(type).toLowerCase()} đã duyệt nào khớp.</div>}
    </div>
  );
}
