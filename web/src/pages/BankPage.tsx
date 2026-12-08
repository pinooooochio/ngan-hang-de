import { useCallback, useEffect, useState } from "react";
import { Link, useNavigate, useSearchParams } from "react-router-dom";
import { PICKED_KEY } from "./BulkVariantPage";
import {
  api,
  LEVELS,
  levelLabel,
  TYPES,
  typeLabel,
  type Level,
  type QuestionSummary,
  type Status,
  type TagNode,
  type VariantGroup,
} from "../api";
import TagTree from "../components/TagTree";
import { useFollowSubject, useSubject } from "../subject";
import { useAuth } from "../auth";
import Tex from "../components/Tex";

const PAGE = 20;
/** Các câu đã tick được giữ khi đổi bộ lọc, tìm câu khác, hoặc mở một câu rồi quay lại. */
const SELECTED_KEY = "nhd.bank.selected";

function readSelected(): Set<string> {
  try {
    return new Set(JSON.parse(sessionStorage.getItem(SELECTED_KEY) ?? "[]"));
  } catch {
    return new Set();
  }
}

export default function BankPage() {
  const { me } = useAuth();
  const [params, setParams] = useSearchParams();
  const filters = {
    tag: params.get("the") ?? "",
    level: params.get("muc") ?? "",
    type: params.get("loai") ?? "",
    status: params.get("trangthai") ?? "",
    q: params.get("tim") ?? "",
    source: params.get("nguon") ?? "",
    group: params.get("nhom") ?? "",
    page: Number(params.get("trang") ?? "0"),
  };
  const { mon, inMon } = useSubject();
  useFollowSubject(filters.tag || null, "/");
  const [items, setItems] = useState<QuestionSummary[]>([]);
  const [total, setTotal] = useState(0);
  const [tags, setTags] = useState<TagNode[]>([]);
  const [bankTotal, setBankTotal] = useState(0);
  const [selected, setSelected] = useState<Set<string>>(readSelected);
  useEffect(() => {
    try {
      sessionStorage.setItem(SELECTED_KEY, JSON.stringify([...selected]));
    } catch {
      /* không lưu được thì chỉ mất lựa chọn khi rời trang */
    }
  }, [selected]);
  const addCodes = (codes: string[], on: boolean) =>
    setSelected((s) => {
      const n = new Set(s);
      for (const c of codes) {
        if (on) n.add(c);
        else n.delete(c);
      }
      return n;
    });
  const [search, setSearch] = useState(filters.q);
  const [error, setError] = useState("");
  const [message, setMessage] = useState("");
  const [group, setGroup] = useState<VariantGroup | null>(null);
  const navigate = useNavigate();
  const variantSelected = (param = false) => {
    try {
      sessionStorage.setItem(PICKED_KEY, JSON.stringify([...selected]));
    } catch {
      /* không lưu được: trang sinh biến thể sẽ không có câu đã chọn */
    }
    navigate(`/sinh/bien-the?chon=1${param ? "&thamso=1" : ""}`);
  };

  const setFilter = (key: string, value: string) => {
    const next = new URLSearchParams(params);
    if (value) next.set(key, value);
    else next.delete(key);
    if (key !== "trang") next.delete("trang");
    setParams(next);
  };

  const query = {
    tag: filters.tag,
    level: filters.level,
    type: filters.type,
    status: filters.status,
    q: filters.q,
    source: filters.source,
    group: filters.group,
    // tìm theo danh sách mã câu, nhóm biến thể hay thẻ cụ thể thì không lọc theo môn
    mon: filters.tag || filters.group || /[,;\n]/.test(filters.q) ? undefined : mon,
  };

  const selectAll = async () => {
    try {
      addCodes(await api.questionCodes(query), true);
    } catch (e) {
      setError(String((e as Error).message));
    }
  };

  const load = useCallback(async () => {
    try {
      const [list, tagList, stats] = await Promise.all([
        api.listQuestions({
          ...query,
          limit: PAGE,
          offset: filters.page * PAGE,
        }),
        api.tags(true),
        api.listQuestions({ mon, limit: 1 }),
      ]);
      setItems(list.items);
      setTotal(list.total);
      setTags(tagList);
      setBankTotal(stats.total);
      setError("");
    } catch (e) {
      setError(String((e as Error).message));
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [params, mon]);

  useEffect(() => {
    load();
  }, [load]);
  useEffect(() => setSearch(filters.q), [filters.q]);

  // Đang lọc theo nhóm biến thể: tải mô tả dạng và câu gốc của nhóm
  useEffect(() => {
    if (!filters.group) return setGroup(null);
    api.variantGroup(filters.group).then(setGroup).catch(() => setGroup(null));
  }, [filters.group, items]);

  const editLabel = async () => {
    if (!group) return;
    const label = window.prompt("Mô tả dạng bài của nhóm (ví dụ: Độ dài vectơ từ toạ độ)", group.label ?? "");
    if (label === null) return;
    try {
      setGroup({ ...group, ...(await api.labelGroup(group.code, label)) });
    } catch (e) {
      setError(String((e as Error).message));
    }
  };

  const mergeSelected = async () => {
    const label = window.prompt(
      `Gộp ${selected.size} câu thành một nhóm biến thể (các câu cùng dạng, khác số liệu). Mô tả dạng bài (có thể để trống):`,
      "",
    );
    if (label === null) return;
    try {
      const g = await api.mergeGroup([...selected], label || undefined);
      setMessage(`Đã gộp vào nhóm ${g.code} (${g.n} câu).`);
      setSelected(new Set());
      await load();
    } catch (e) {
      setError(String((e as Error).message));
    }
  };

  const toggle = (code: string) => addCodes([code], !selected.has(code));
  // Xem lại các câu đã tick (có thể nằm ở nhiều lần tìm khác nhau)
  const showSelected = () => {
    const next = new URLSearchParams();
    next.set("tim", [...selected].join(", "));
    setParams(next);
  };
  const nOutside = [...selected].filter((c) => !items.some((q) => q.code === c)).length;

  const remove = async () => {
    if (!window.confirm(`Xoá ${selected.size} câu đã chọn? Không hoàn tác được. Câu đã nằm trong đề sẽ được giữ lại.`)) return;
    try {
      const r = await api.bulkDelete([...selected]);
      setMessage(`Đã xoá ${r.deleted} câu.` + (r.kept.length ? ` Giữ lại ${r.kept.join(", ")} vì đã nằm trong đề.` : ""));
      await load();
      setSelected(new Set());
    } catch (e) {
      setError(String((e as Error).message));
    }
  };

  const bulk = async (body: { add_tag?: string; set_tag?: string; level?: Level; status?: Status }) => {
    try {
      const r = await api.bulk({ codes: [...selected], ...body });
      setMessage(`Đã cập nhật ${r.updated} câu.`);
      await load();
      setSelected(new Set());
    } catch (e) {
      setError(String((e as Error).message));
    }
  };

  const approveGroup = async () => {
    try {
      const r = await api.approveGroup(filters.group);
      setMessage(
        `Đã duyệt ${r.approved} câu nháp của nhóm.` +
          (r.skipped.length ? ` Chưa duyệt ${r.skipped.join(", ")} vì còn cảnh báo lúc sinh, cần mở ra xem và sửa.` : ""),
      );
      await load();
    } catch (e) {
      setError(String((e as Error).message));
    }
  };

  const pages = Math.ceil(total / PAGE);

  return (
    <div className="bank">
      <aside className="sidebar">
        <h3>Cây thẻ</h3>
        <TagTree tags={tags.filter((t) => inMon(t.path))} selected={filters.tag} total={bankTotal} onSelect={(p) => setFilter("the", p)} />
      </aside>
      <section className="content">
        <div className="filters">
          <form
            onSubmit={(e) => {
              e.preventDefault();
              setFilter("tim", search.trim());
            }}
          >
            <input
              placeholder="Tìm theo nội dung hoặc mã câu; nhiều mã: Q00001, Q00005, Q00012"
              title="Gõ nhiều mã câu cách nhau bằng dấu phẩy rồi Enter để hiện đúng các câu đó"
              value={search}
              onChange={(e) => setSearch(e.target.value)}
            />
          </form>
          <select value={filters.level} onChange={(e) => setFilter("muc", e.target.value)}>
            <option value="">Mọi mức độ</option>
            {LEVELS.map((l) => (
              <option key={l.value} value={l.value}>
                {l.label}
              </option>
            ))}
          </select>
          <select value={filters.type} onChange={(e) => setFilter("loai", e.target.value)}>
            <option value="">Mọi loại câu</option>
            {TYPES.map((t) => (
              <option key={t.value} value={t.value}>
                {t.label}
              </option>
            ))}
          </select>
          <select value={filters.status} onChange={(e) => setFilter("trangthai", e.target.value)}>
            <option value="">Mọi trạng thái</option>
            <option value="draft">Nháp</option>
            <option value="approved">Đã duyệt</option>
          </select>
        </div>

        {error && <div className="alert error">{error}</div>}
        {message && (
          <div className="alert ok" onClick={() => setMessage("")}>
            {message}
          </div>
        )}

        {selected.size > 0 && selected.size < total && items.every((q) => selected.has(q.code)) && total > items.length && nOutside === 0 && (
          <div className="alert">
            Đã chọn {selected.size} câu trên trang này.{" "}
            <button className="link" onClick={selectAll}>
              Chọn tất cả {total} câu đang lọc
            </button>
          </div>
        )}
        {selected.size > 0 && selected.size === total && total > items.length && (
          <div className="alert">
            Đã chọn tất cả {total} câu đang lọc (mọi trang).{" "}
            <button className="link" onClick={() => setSelected(new Set())}>
              Bỏ chọn
            </button>
          </div>
        )}
        {selected.size > 0 && (
          <BulkBar
            admin={me.role === "admin"}
            count={selected.size}
            tags={tags}
            onApply={bulk}
            onDelete={remove}
            onMerge={mergeSelected}
            onVariants={variantSelected}
            onClear={() => setSelected(new Set())}
            onShow={showSelected}
            nOutside={nOutside}
          />
        )}

        <div className="result-count">
          {items.length > 0 && (
            <input
              type="checkbox"
              title="Chọn tất cả câu trên trang này"
              checked={items.every((q) => selected.has(q.code))}
              onChange={(e) => addCodes(items.map((q) => q.code), e.target.checked)}
            />
          )}{" "}
          {total} câu{filters.tag && <> trong thẻ <code>{filters.tag}</code></>}
          {items.length > 0 && (
            <span className="select-links">
              <button className="link small" onClick={() => addCodes(items.map((q) => q.code), true)}>
                Chọn trang này
              </button>
              {total > items.length && (
                <button className="link small" onClick={selectAll}>
                  Chọn tất cả {total} câu
                </button>
              )}
            </span>
          )}
          {filters.group && (
            <span className="tag">
              Nhóm biến thể {filters.group}
              {group?.label && <> · {group.label}</>}{" "}
              <button className="link" onClick={() => setFilter("nhom", "")}>
                ✕
              </button>
            </span>
          )}
          {group && (
            <button className="link small" onClick={editLabel}>
              {group.label ? "Sửa mô tả dạng" : "Thêm mô tả dạng"}
            </button>
          )}
          {group?.origin_code && (
            <Link className="small" to={`/sinh/bien-the/${encodeURIComponent(group.origin_code)}`}>
              Sinh thêm biến thể
            </Link>
          )}
          {filters.group && me.role === "admin" && items.some((q) => q.status === "draft") && (
            <button className="small" onClick={approveGroup} title="Duyệt mọi câu nháp trong nhóm này">
              Duyệt cả nhóm
            </button>
          )}
          {filters.source && (
            <span className="tag">
              Nguồn: {filters.source.split("|").join(", ")}{" "}
              <button className="link" onClick={() => setFilter("nguon", "")}>
                ✕
              </button>
            </span>
          )}
        </div>

        {items.map((q) => (
          <article key={q.code} className={`card ${selected.has(q.code) ? "selected" : ""}`}>
            <div className="card-head">
              <input type="checkbox" checked={selected.has(q.code)} onChange={() => toggle(q.code)} />
              <Link to={`/cau/${encodeURIComponent(q.code)}`} className="code">
                {q.code}
              </Link>
              <span className={`badge level-${q.level ?? "none"}`}>{levelLabel(q.level)}</span>
              <span className="badge">{typeLabel(q.type)}</span>
              {q.status === "draft" && <span className="badge draft">Nháp</span>}
              {q.params && (
                <span className="badge param" title="Câu tham số: mỗi mã đề, mỗi lượt luyện bốc một bộ số mới. Đang hiện một bộ số mẫu.">
                  Câu tham số
                </span>
              )}
              {q.passage && (
                <Link
                  className="badge passage-badge"
                  to={`/cau/${encodeURIComponent(q.code)}`}
                  title="Câu thuộc đoạn văn dùng chung. Ghép đề lấy nguyên cụm."
                >
                  Đoạn văn {q.passage.code}
                  {q.passage.pos ? ` · câu ${q.passage.pos}` : ""}
                </Link>
              )}
              {q.variant_group && (q.n_variants ?? 1) > 1 && !filters.group && (
                <button
                  className="badge variant"
                  title={`${q.variant_label ? q.variant_label + ". " : ""}Các câu cùng dạng, khác số liệu. Mỗi đề chỉ lấy một câu của nhóm.`}
                  onClick={() => setFilter("nhom", q.variant_group!)}
                >
                  Nhóm biến thể · {q.n_variants}
                </button>
              )}
              <span className="tags">
                {q.tags.map((t) => (
                  <span key={t.path} className="tag" onClick={() => setFilter("the", t.path)}>
                    {t.names.join(" › ")}
                  </span>
                ))}
              </span>
            </div>
            {q.check_note && <div className="alert error small">Cảnh báo lúc sinh: {q.check_note}</div>}
            <Link to={`/cau/${encodeURIComponent(q.code)}`} className="card-body">
              <Tex source={q.sample?.stem ?? q.stem} />
            </Link>
            {!q.params && !q.passage && (
              <div className="card-foot">
                <Link className="small" to={`/sinh/bien-the/${encodeURIComponent(q.code)}`}>
                  Sinh biến thể
                </Link>
              </div>
            )}
          </article>
        ))}
        {items.length === 0 && !error && (
          <div className="empty">
            Chưa có câu nào khớp bộ lọc. <Link to="/cau/moi">Soạn câu mới</Link> hoặc <Link to="/import">import từ file</Link>.
          </div>
        )}

        {pages > 1 && (
          <div className="pager">
            <button disabled={filters.page === 0} onClick={() => setFilter("trang", String(filters.page - 1))}>
              ‹ Trước
            </button>
            <span>
              Trang {filters.page + 1}/{pages}
            </span>
            <button disabled={filters.page + 1 >= pages} onClick={() => setFilter("trang", String(filters.page + 1))}>
              Sau ›
            </button>
          </div>
        )}
      </section>
    </div>
  );
}

function BulkBar({
  count,
  tags,
  onApply,
  onDelete,
  onMerge,
  onVariants,
  onClear,
  onShow,
  nOutside,
  admin,
}: {
  admin: boolean;
  onShow: () => void;
  nOutside: number;
  onMerge: () => void;
  onVariants: (param?: boolean) => void;
  count: number;
  tags: TagNode[];
  onApply: (body: { add_tag?: string; set_tag?: string; level?: Level; status?: Status }) => void;
  onDelete: () => void;
  onClear: () => void;
}) {
  const [tag, setTag] = useState("");
  return (
    <div className="bulkbar">
      <b>Đã chọn {count} câu</b>
      {nOutside > 0 && (
        <span className="muted small">({nOutside} câu không nằm trong kết quả đang xem)</span>
      )}
      <button className="link small" onClick={onShow} title="Hiện đúng các câu đã chọn">
        Xem các câu đã chọn
      </button>
      <input list="bulk-tags" placeholder="Thẻ, ví dụ: Lớp 12 / Vectơ" value={tag} onChange={(e) => setTag(e.target.value)} />
      <datalist id="bulk-tags">
        {tags.map((t) => (
          <option key={t.path} value={t.names.join(" / ")} />
        ))}
      </datalist>
      <button disabled={!tag.trim()} onClick={() => onApply({ add_tag: tag })} title="Giữ các thẻ cũ, gắn thêm thẻ này">
        Gắn thêm thẻ
      </button>
      <button disabled={!tag.trim()} onClick={() => onApply({ set_tag: tag })} title="Bỏ mọi thẻ cũ, chỉ để lại thẻ này">
        Đổi thẻ
      </button>
      <select defaultValue="" onChange={(e) => e.target.value && onApply({ level: e.target.value as Level })}>
        <option value="">Đặt mức độ…</option>
        {LEVELS.map((l) => (
          <option key={l.value} value={l.value}>
            {l.label}
          </option>
        ))}
      </select>
      <button onClick={() => onVariants()} title="Sinh câu cùng dạng, khác số liệu cho các câu đã chọn (chỉ câu đã duyệt)">
        Sinh biến thể
      </button>
      <button
        onClick={() => onVariants(true)}
        title="Claude viết lại các câu đã chọn thành câu tham số (đổi số mỗi lần ra đề); chỉ câu trắc nghiệm, trả lời ngắn đã duyệt"
      >
        Chuyển thành câu tham số
      </button>
      {count > 1 && (
        <button onClick={onMerge} title="Các câu cùng dạng, chỉ khác số liệu: mỗi đề sẽ chỉ lấy một câu của nhóm">
          Gộp thành nhóm biến thể
        </button>
      )}
      {admin && (
        <>
          <button onClick={() => onApply({ status: "approved" })}>Duyệt</button>
          <button onClick={() => onApply({ status: "draft" })}>Chuyển về nháp</button>
          <button className="danger" onClick={onDelete}>
            Xoá
          </button>
        </>
      )}
      <button className="link" onClick={onClear}>
        Bỏ chọn
      </button>
    </div>
  );
}
