import { useCallback, useEffect, useMemo, useState, type DragEvent, type ReactNode } from "react";
import { api, type FolderKind, type FolderRow } from "../api";

/** Một mục xếp được vào thư mục: đề thi hoặc chuyên đề. */
export interface FolderItem {
  id: number;
  title: string;
  folder_id?: number | null;
  created_at: string;
}

type View = "recent" | "all" | "none" | number;
type Drag = { type: "item" | "folder"; id: number } | null;

const RECENT = 10;
const OPEN_KEY = "nhd:folders-open";

function loadOpen(): Set<number> {
  try {
    return new Set(JSON.parse(localStorage.getItem(OPEN_KEY) || "[]") as number[]);
  } catch {
    return new Set();
  }
}

interface Props<T extends FolderItem> {
  kind: FolderKind;
  mon: string;
  /** Các mục của môn, mới nhất trước. */
  items: T[];
  /** Nội dung một dòng (tiêu đề có link, nhãn, thông tin phụ). */
  renderItem: (item: T) => ReactNode;
  /** Báo mục đã chuyển thư mục để trang cập nhật danh sách. */
  onMoved: (id: number, folderId: number | null) => void;
  /** Nút ở đầu bảng (ví dụ "Ghép đề mới"). */
  actions?: ReactNode;
  /** Chữ khi môn chưa có mục nào. */
  emptyText: ReactNode;
  noun: string;
}

/** Danh sách có thư mục: bên trái các mục (gần đây / tất cả / chưa phân loại / trong thư mục), bên phải cây thư mục
 * tự tạo nhiều cấp. Kéo mục thả lên thư mục để chuyển vào, kéo ra ô đỏ hoặc bấm nút để bỏ khỏi thư mục; kéo thư mục
 * lên thư mục khác để lồng vào. Trên điện thoại dùng ô "Chuyển vào…". */
export default function FolderBoard<T extends FolderItem>({ kind, mon, items, renderItem, onMoved, actions, emptyText, noun }: Props<T>) {
  const [folders, setFolders] = useState<FolderRow[]>([]);
  const [view, setView] = useState<View>("recent");
  const [q, setQ] = useState("");
  const [drag, setDrag] = useState<Drag>(null);
  const [over, setOver] = useState<string | null>(null);
  const [open, setOpen] = useState<Set<number>>(loadOpen);
  const [renaming, setRenaming] = useState<{ id: number; name: string } | null>(null);
  const [confirmDel, setConfirmDel] = useState(false);
  const [msg, setMsg] = useState("");
  const [error, setError] = useState("");

  const reload = useCallback(
    () =>
      api
        .folders(kind, mon)
        .then((rows) => {
          setFolders(rows);
          return rows;
        })
        .catch((e: Error) => {
          setError(e.message);
          return null;
        }),
    [kind, mon],
  );
  useEffect(() => {
    reload();
    setView("recent");
    setQ("");
  }, [reload]);
  useEffect(() => {
    try {
      localStorage.setItem(OPEN_KEY, JSON.stringify([...open]));
    } catch {
      /* không lưu được thì thôi */
    }
  }, [open]);
  useEffect(() => {
    if (!msg) return;
    const t = setTimeout(() => setMsg(""), 2500);
    return () => clearTimeout(t);
  }, [msg]);
  useEffect(() => setConfirmDel(false), [view]);

  const byId = useMemo(() => new Map(folders.map((f) => [f.id, f])), [folders]);
  const pathOf = (id: number | null | undefined): FolderRow[] => {
    const out: FolderRow[] = [];
    const seen = new Set<number>();
    let cur = id != null ? byId.get(id) : undefined;
    while (cur && !seen.has(cur.id)) {
      seen.add(cur.id);
      out.unshift(cur);
      cur = cur.parent_id != null ? byId.get(cur.parent_id) : undefined;
    }
    return out;
  };
  const hasKids = (id: number) => folders.some((f) => f.parent_id === id);
  const visible = folders.filter((f) => pathOf(f.parent_id).every((p) => open.has(p.id)));
  const selected = typeof view === "number" ? byId.get(view) : undefined;
  useEffect(() => {
    if (typeof view === "number" && folders.length && !byId.has(view)) setView("recent");
  }, [folders, byId, view]);

  const fail = (e: unknown) => setError(String((e as Error).message));
  const run = async (fn: () => Promise<unknown>, done?: string) => {
    setError("");
    try {
      await fn();
      if (done) setMsg(done);
      reload();
    } catch (e) {
      fail(e);
    }
  };

  const moveItem = (id: number, folderId: number | null) => {
    const it = items.find((x) => x.id === id);
    if (!it || (it.folder_id ?? null) === folderId) return;
    run(async () => {
      await api.moveToFolder(kind, id, folderId);
      onMoved(id, folderId);
    }, folderId ? `Đã chuyển “${it.title}” vào ${byId.get(folderId)?.name}` : `Đã bỏ “${it.title}” khỏi thư mục`);
  };
  const moveFolder = (id: number, parent: number | null) => {
    const f = byId.get(id);
    if (!f || f.parent_id === parent || id === parent) return;
    run(() => api.updateFolder(id, { parent_id: parent }), parent ? `Đã chuyển thư mục ${f.name} vào ${byId.get(parent)?.name}` : `Đã đưa ${f.name} lên cấp gốc`);
    if (parent) setOpen((s) => new Set(s).add(parent));
  };
  const addFolder = async (parent: number | null) => {
    setError("");
    try {
      const f = await api.createFolder({ kind, mon, name: "Thư mục mới", parent_id: parent });
      if (parent) setOpen((s) => new Set(s).add(parent));
      // chờ cây thư mục có thư mục mới rồi mới mở nó, kèm ô đổi tên
      await reload();
      setView(f.id);
      setRenaming({ id: f.id, name: "" });
    } catch (e) {
      fail(e);
    }
  };
  const saveName = () => {
    if (!renaming) return;
    const name = renaming.name.trim();
    const old = byId.get(renaming.id)?.name;
    setRenaming(null);
    if (name && name !== old) run(() => api.updateFolder(renaming.id, { name }));
  };
  const removeFolder = (f: FolderRow) =>
    run(async () => {
      const r = await api.deleteFolder(f.id);
      setView(f.parent_id ?? "recent");
      // mục bên trong chuyển lên thư mục cha
      items.filter((x) => x.folder_id === f.id).forEach((x) => onMoved(x.id, f.parent_id));
      return r;
    }, `Đã xoá thư mục ${f.name}`);

  // ----- kéo thả -----
  const startDrag = (d: Drag) => (ev: DragEvent) => {
    setDrag(d);
    ev.dataTransfer.effectAllowed = "move";
    ev.dataTransfer.setData("text/plain", `${d!.type}:${d!.id}`);
  };
  const endDrag = () => {
    setDrag(null);
    setOver(null);
  };
  const target = (key: string, accept: (d: NonNullable<Drag>) => boolean, drop: (d: NonNullable<Drag>) => void) => ({
    onDragOver: (ev: DragEvent) => {
      if (!drag || !accept(drag)) return;
      ev.preventDefault();
      if (over !== key) setOver(key);
    },
    onDragLeave: () => setOver((o) => (o === key ? null : o)),
    onDrop: (ev: DragEvent) => {
      ev.preventDefault();
      const d = drag;
      endDrag();
      if (d && accept(d)) drop(d);
    },
  });
  const intoFolder = (f: FolderRow) =>
    target(
      `f${f.id}`,
      (d) => d.type === "item" || (d.id !== f.id && !pathOf(f.id).some((p) => p.id === d.id)),
      (d) => (d.type === "item" ? moveItem(d.id, f.id) : moveFolder(d.id, f.id)),
    );

  // ----- danh sách bên trái -----
  const shown =
    view === "recent"
      ? items.slice(0, RECENT)
      : view === "all"
        ? items.filter((x) => !q.trim() || x.title.toLowerCase().includes(q.trim().toLowerCase()))
        : view === "none"
          ? items.filter((x) => !x.folder_id)
          : items.filter((x) => x.folder_id === view);
  const subfolders = selected ? folders.filter((f) => f.parent_id === selected.id) : [];
  const nNone = items.filter((x) => !x.folder_id).length;

  const folderOptions = (
    <>
      <option value="">Chưa phân loại</option>
      {folders.map((f) => (
        <option key={f.id} value={f.id}>
          {"   ".repeat(f.depth)}
          {f.name}
        </option>
      ))}
    </>
  );

  const head =
    view === "recent" ? (
      <h3>{noun[0].toUpperCase() + noun.slice(1)} gần đây</h3>
    ) : view === "all" ? (
      <>
        <h3>Tất cả {noun}</h3>
        <input type="search" placeholder={`Tìm tên ${noun}`} value={q} onChange={(e) => setQ(e.target.value)} />
      </>
    ) : view === "none" ? (
      <h3>Chưa phân loại</h3>
    ) : selected ? (
      <>
        <div className="folder-title">
          <div className="folder-crumbs small muted">
            {pathOf(selected.parent_id).map((p) => (
              <span key={p.id}>
                <button className="link" onClick={() => setView(p.id)}>
                  {p.name}
                </button>{" "}
                ›{" "}
              </span>
            ))}
          </div>
          {renaming?.id === selected.id ? (
            <input
              autoFocus
              placeholder="Tên thư mục, Enter để lưu"
              value={renaming.name}
              onChange={(e) => setRenaming({ id: selected.id, name: e.target.value })}
              onBlur={saveName}
              onKeyDown={(e) => {
                if (e.key === "Enter") saveName();
                if (e.key === "Escape") setRenaming(null);
              }}
            />
          ) : (
            <h3>{selected.name}</h3>
          )}
        </div>
        <span className="spacer" />
        <button onClick={() => setRenaming({ id: selected.id, name: selected.name })}>Đổi tên</button>
        <button onClick={() => addFolder(selected.id)}>+ Thư mục con</button>
        <button
          className={confirmDel ? "danger" : ""}
          onClick={() => (confirmDel ? removeFolder(selected) : setConfirmDel(true))}
          title="Thư mục con và các mục bên trong chuyển lên thư mục cha"
        >
          {confirmDel ? "Bấm lần nữa để xoá" : "Xoá thư mục"}
        </button>
      </>
    ) : null;

  return (
    <div className="folder-board">
      <section className="folder-main">
        <div className="folder-head">
          {head}
          {typeof view !== "number" && <span className="spacer" />}
          {typeof view !== "number" && actions}
        </div>
        {error && <div className="alert error">{error}</div>}
        {subfolders.length > 0 && (
          <div className="folder-subs">
            {subfolders.map((f) => (
              <button
                key={f.id}
                className={`folder-chip${over === `f${f.id}` ? " over" : ""}`}
                onClick={() => setView(f.id)}
                draggable
                onDragStart={startDrag({ type: "folder", id: f.id })}
                onDragEnd={endDrag}
                {...intoFolder(f)}
              >
                <FolderIcon /> {f.name} <span className="muted">{f.total}</span>
              </button>
            ))}
          </div>
        )}
        {items.length === 0 ? (
          <div className="empty">{emptyText}</div>
        ) : shown.length === 0 ? (
          <div className="empty">
            {selected
              ? subfolders.length
                ? "Không có mục nào nằm ngay trong thư mục này; xem các thư mục con ở trên."
                : `Thư mục trống. Kéo ${noun} từ “${noun[0].toUpperCase() + noun.slice(1)} gần đây” hoặc “Tất cả ${noun}” thả vào tên thư mục bên phải.`
              : `Không có ${noun} nào.`}
          </div>
        ) : (
          <ul className="folder-items">
            {shown.map((it) => (
              <li
                key={it.id}
                className={`folder-item${drag?.type === "item" && drag.id === it.id ? " dragging" : ""}`}
                draggable
                onDragStart={startDrag({ type: "item", id: it.id })}
                onDragEnd={endDrag}
              >
                <span className="grip" aria-hidden title="Kéo thả vào thư mục">
                  ⋮⋮
                </span>
                <div className="folder-item-body">
                  {renderItem(it)}
                  {typeof view !== "number" && it.folder_id ? (
                    <button className="badge folder-badge" onClick={() => setView(it.folder_id!)}>
                      {pathOf(it.folder_id).map((p) => p.name).join(" › ")}
                    </button>
                  ) : null}
                </div>
                <div className="folder-item-acts">
                  {typeof view === "number" && <button onClick={() => moveItem(it.id, null)}>Bỏ khỏi thư mục</button>}
                  <select
                    aria-label="Chuyển vào thư mục"
                    value=""
                    onChange={(e) => moveItem(it.id, e.target.value ? Number(e.target.value) : null)}
                  >
                    <option value="" disabled hidden>
                      Chuyển vào…
                    </option>
                    {folderOptions}
                  </select>
                </div>
              </li>
            ))}
          </ul>
        )}
        {typeof view === "number" && drag?.type === "item" && (
          <div
            className={`folder-dropout${over === "out" ? " over" : ""}`}
            {...target("out", (d) => d.type === "item", (d) => moveItem(d.id, null))}
          >
            Thả vào đây để bỏ khỏi thư mục
          </div>
        )}
      </section>

      <aside className="folder-rail">
        <div className="folder-head">
          <h3>Thư mục</h3>
          <span className="spacer" />
          <button onClick={() => addFolder(null)}>+ Thư mục</button>
        </div>
        <div className="folder-tree">
          <button className={`folder-node${view === "recent" ? " sel" : ""}`} onClick={() => setView("recent")}>
            <span className="name">Gần đây</span>
            <span className="n">{Math.min(RECENT, items.length)}</span>
          </button>
          <button className={`folder-node${view === "all" ? " sel" : ""}`} onClick={() => setView("all")}>
            <span className="name">Tất cả {noun}</span>
            <span className="n">{items.length}</span>
          </button>
          <button
            className={`folder-node${view === "none" ? " sel" : ""}${over === "none" ? " over" : ""}`}
            onClick={() => setView("none")}
            {...target(
              "none",
              (d) => d.type === "item",
              (d) => moveItem(d.id, null),
            )}
          >
            <span className="name">Chưa phân loại</span>
            <span className="n">{nNone}</span>
          </button>
          <div className="folder-sep" />
          {visible.map((f) => (
            <div
              key={f.id}
              className={`folder-node${view === f.id ? " sel" : ""}${over === `f${f.id}` ? " over" : ""}`}
              style={{ paddingLeft: 8 + f.depth * 16 }}
              role="button"
              tabIndex={0}
              onClick={() => setView(f.id)}
              onDoubleClick={() => {
                setView(f.id);
                setRenaming({ id: f.id, name: f.name });
              }}
              title="Bấm đúp để đổi tên"
              onKeyDown={(e) => e.key === "Enter" && setView(f.id)}
              draggable
              onDragStart={startDrag({ type: "folder", id: f.id })}
              onDragEnd={endDrag}
              {...intoFolder(f)}
            >
              {hasKids(f.id) ? (
                <button
                  className="caret"
                  aria-label={open.has(f.id) ? "Thu gọn" : "Mở rộng"}
                  onClick={(e) => {
                    e.stopPropagation();
                    setOpen((s) => {
                      const n = new Set(s);
                      if (n.has(f.id)) n.delete(f.id);
                      else n.add(f.id);
                      return n;
                    });
                  }}
                >
                  {open.has(f.id) ? "▾" : "▸"}
                </button>
              ) : (
                <span className="caret" />
              )}
              <FolderIcon />
              <span className="name">{f.name}</span>
              <span className="n" title={`${f.n} ${noun} ngay trong thư mục, ${f.total} kể cả thư mục con`}>
                {f.total}
              </span>
            </div>
          ))}
          {drag?.type === "folder" && byId.get(drag.id)?.parent_id != null && (
            <div
              className={`folder-dropout${over === "root" ? " over" : ""}`}
              {...target("root", (d) => d.type === "folder", (d) => moveFolder(d.id, null))}
            >
              Thả vào đây để đưa lên cấp gốc
            </div>
          )}
        </div>
        <p className="hint small">
          Kéo {noun} thả vào tên thư mục để chuyển vào; kéo thư mục lên thư mục khác để lồng vào.{" "}
          <button className="link" onClick={() => run(async () => {
            const r = await api.quickFolders(kind, mon);
            setMsg(r.created.length ? `Đã tạo ${r.created.length} thư mục theo khung ${mon}` : "Đã có đủ thư mục theo khung");
          })}>
            Tạo nhanh theo khung chương trình
          </button>
        </p>
      </aside>
      {msg && <div className="folder-toast">{msg}</div>}
    </div>
  );
}

function FolderIcon() {
  return (
    <svg className="folder-icon" viewBox="0 0 20 20" aria-hidden>
      <path
        d="M2 5.5A1.5 1.5 0 0 1 3.5 4h4l2 2h7A1.5 1.5 0 0 1 18 7.5v7a1.5 1.5 0 0 1-1.5 1.5h-13A1.5 1.5 0 0 1 2 14.5z"
        fill="none"
        stroke="currentColor"
        strokeWidth="1.5"
      />
    </svg>
  );
}

/** Ô chọn thư mục khi tạo đề / chuyên đề. */
export function FolderSelect({ kind, mon, value, onChange }: { kind: FolderKind; mon: string; value: number | null; onChange: (v: number | null) => void }) {
  const [folders, setFolders] = useState<FolderRow[]>([]);
  useEffect(() => {
    api.folders(kind, mon).then(setFolders).catch(() => setFolders([]));
  }, [kind, mon]);
  useEffect(() => {
    if (value != null && folders.length && !folders.some((f) => f.id === value)) onChange(null);
  }, [folders, value, onChange]);
  return (
    <select value={value ?? ""} onChange={(e) => onChange(e.target.value ? Number(e.target.value) : null)}>
      <option value="">Chưa phân loại</option>
      {folders.map((f) => (
        <option key={f.id} value={f.id}>
          {"   ".repeat(f.depth)}
          {f.name}
        </option>
      ))}
    </select>
  );
}
