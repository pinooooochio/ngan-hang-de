import { useCallback, useEffect, useLayoutEffect, useMemo, useRef, useState, type DragEvent, type MouseEvent, type ReactNode } from "react";
import { api, type FolderKind, type FolderRow } from "../api";

/** Một mục xếp được vào thư mục: đề thi hoặc chuyên đề. */
export interface FolderItem {
  id: number;
  title: string;
  folder_id?: number | null;
  created_at: string;
}

type View = "recent" | "all" | "none" | number;
/** Đang kéo: một hay nhiều mục, hoặc một thư mục. */
type Drag = { type: "items"; ids: number[] } | { type: "folder"; id: number } | null;

const RECENT = 10;
const PAGE = 50;
const OPEN_KEY = "nhd:folders-open";
const LAST_KEY = "nhd:folder-last";

function readStore<T>(key: string, fallback: T): T {
  try {
    const v = localStorage.getItem(key);
    return v ? (JSON.parse(v) as T) : fallback;
  } catch {
    return fallback;
  }
}
function writeStore(key: string, value: unknown) {
  try {
    localStorage.setItem(key, JSON.stringify(value));
  } catch {
    /* không lưu được thì thôi */
  }
}

/** Chiều cao thanh menu dính trên cùng, để thanh thư mục và tiêu đề danh sách dính ngay dưới nó. */
function useTopbarHeight(): number {
  const [h, setH] = useState(0);
  useLayoutEffect(() => {
    const el = document.querySelector<HTMLElement>(".topbar");
    if (!el) return;
    const ro = new ResizeObserver(() => setH(el.offsetHeight));
    ro.observe(el);
    setH(el.offsetHeight);
    return () => ro.disconnect();
  }, []);
  return h;
}

interface Props<T extends FolderItem> {
  kind: FolderKind;
  mon: string;
  /** Các mục của môn, mới nhất trước. */
  items: T[];
  /** Nội dung một dòng (tiêu đề có link, nhãn, thông tin phụ). */
  renderItem: (item: T) => ReactNode;
  /** Báo các mục đã chuyển thư mục để trang cập nhật danh sách. */
  onMoved: (ids: number[], folderId: number | null) => void;
  /** Nút ở đầu bảng (ví dụ "Ghép đề mới"). */
  actions?: ReactNode;
  /** Chữ khi môn chưa có mục nào. */
  emptyText: ReactNode;
  noun: string;
  /** Nút thêm ở thanh "Đã chọn N" (ví dụ mở / đóng đề cho học viên). */
  bulkActions?: (selected: T[]) => ReactNode;
}

/** Danh sách có thư mục: bên trái các mục (gần đây / tất cả / chưa phân loại / trong thư mục), bên phải cây thư mục
 * tự tạo nhiều cấp, dính dưới thanh menu khi cuộn. Kéo mục (hoặc cả nhóm đã tick) thả lên thư mục để chuyển vào,
 * kéo ra ô đỏ hoặc bấm nút để bỏ khỏi thư mục; kéo thư mục lên thư mục khác để lồng vào. Ô "Chuyển vào…" có lọc tên
 * và chuyển nhanh vào thư mục vừa dùng. */
export default function FolderBoard<T extends FolderItem>({ kind, mon, items, renderItem, onMoved, actions, emptyText, noun, bulkActions }: Props<T>) {
  const [folders, setFolders] = useState<FolderRow[]>([]);
  const [view, setView] = useState<View>("recent");
  const [q, setQ] = useState("");
  const [limit, setLimit] = useState(PAGE);
  const [sel, setSel] = useState<Set<number>>(new Set());
  const anchor = useRef<number | null>(null);
  const [drag, setDrag] = useState<Drag>(null);
  const [over, setOver] = useState<string | null>(null);
  const [open, setOpen] = useState<Set<number>>(() => new Set(readStore<number[]>(OPEN_KEY, [])));
  const lastKey = `${LAST_KEY}:${kind}:${mon}`;
  const [last, setLast] = useState<number | null>(() => readStore<number | null>(lastKey, null));
  const [renaming, setRenaming] = useState<{ id: number; name: string } | null>(null);
  const [confirmDel, setConfirmDel] = useState(false);
  const [msg, setMsg] = useState("");
  const [error, setError] = useState("");
  const top = useTopbarHeight();
  const Noun = noun[0].toUpperCase() + noun.slice(1);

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
    setLast(readStore<number | null>(lastKey, null));
  }, [reload, lastKey]);
  useEffect(() => writeStore(OPEN_KEY, [...open]), [open]);
  useEffect(() => {
    if (!msg) return;
    const t = setTimeout(() => setMsg(""), 2500);
    return () => clearTimeout(t);
  }, [msg]);
  useEffect(() => {
    setConfirmDel(false);
    setSel(new Set());
    setLimit(PAGE);
    anchor.current = null;
  }, [view, q]);

  const byId = useMemo(() => new Map(folders.map((f) => [f.id, f])), [folders]);
  // số mục tính ngay từ danh sách đang có: chuyển mục không cần tải lại cây thư mục
  const counts = useMemo(() => {
    const direct = new Map<number, number>();
    for (const it of items) if (it.folder_id) direct.set(it.folder_id, (direct.get(it.folder_id) ?? 0) + 1);
    const total = new Map<number, number>();
    for (const f of [...folders].reverse()) {
      // cây theo thứ tự cha trước con: duyệt ngược để con có tổng trước cha
      total.set(f.id, (total.get(f.id) ?? 0) + (direct.get(f.id) ?? 0));
      if (f.parent_id != null) total.set(f.parent_id, (total.get(f.parent_id) ?? 0) + total.get(f.id)!);
    }
    return { direct, total };
  }, [items, folders]);
  const pathOf = useCallback(
    (id: number | null | undefined): FolderRow[] => {
      const out: FolderRow[] = [];
      const seen = new Set<number>();
      let cur = id != null ? byId.get(id) : undefined;
      while (cur && !seen.has(cur.id)) {
        seen.add(cur.id);
        out.unshift(cur);
        cur = cur.parent_id != null ? byId.get(cur.parent_id) : undefined;
      }
      return out;
    },
    [byId],
  );
  const pathText = (id: number | null | undefined) => pathOf(id).map((p) => p.name).join(" › ");
  const hasKids = (id: number) => folders.some((f) => f.parent_id === id);
  const visible = folders.filter((f) => pathOf(f.parent_id).every((p) => open.has(p.id)));
  const selected = typeof view === "number" ? byId.get(view) : undefined;
  useEffect(() => {
    if (typeof view === "number" && folders.length && !byId.has(view)) setView("recent");
  }, [folders, byId, view]);
  const lastFolder = last != null ? byId.get(last) : undefined;

  const fail = (e: unknown) => setError(String((e as Error).message));
  const run = async (fn: () => Promise<unknown>, done?: string, reloadTree = true) => {
    setError("");
    try {
      await fn();
      if (done) setMsg(done);
      if (reloadTree) reload();
    } catch (e) {
      fail(e);
    }
  };

  const moveItems = (ids: number[], folderId: number | null) => {
    const moving = items.filter((x) => ids.includes(x.id) && (x.folder_id ?? null) !== folderId);
    if (!moving.length) return;
    const name = folderId ? byId.get(folderId)?.name : "";
    const label = moving.length === 1 ? `“${moving[0].title}”` : `${moving.length} ${noun}`;
    if (folderId) {
      setLast(folderId);
      writeStore(lastKey, folderId);
    }
    run(
      async () => {
        await api.moveManyToFolder(kind, moving.map((x) => x.id), folderId);
        onMoved(moving.map((x) => x.id), folderId);
        setSel((s) => {
          const n = new Set(s);
          moving.forEach((x) => n.delete(x.id));
          return n;
        });
      },
      folderId ? `Đã chuyển ${label} vào ${name}` : `Đã bỏ ${label} khỏi thư mục`,
      false,
    );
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
      onMoved(items.filter((x) => x.folder_id === f.id).map((x) => x.id), f.parent_id);
      return r;
    }, `Đã xoá thư mục ${f.name}`);

  // ----- danh sách bên trái -----
  const list = useMemo(() => {
    const needle = q.trim().toLowerCase();
    if (view === "recent") return items.slice(0, RECENT);
    if (view === "all") return items.filter((x) => !needle || x.title.toLowerCase().includes(needle));
    if (view === "none") return items.filter((x) => !x.folder_id);
    return items.filter((x) => x.folder_id === view);
  }, [items, view, q]);
  const shown = list.slice(0, limit);
  const subfolders = selected ? folders.filter((f) => f.parent_id === selected.id) : [];
  const nNone = items.filter((x) => !x.folder_id).length;
  const selIds = [...sel];

  const toggle = (id: number, ev: MouseEvent) => {
    const ids = shown.map((x) => x.id);
    const from = anchor.current;
    const range = ev.shiftKey && from != null && ids.includes(from);
    setSel((s) => {
      const n = new Set(s);
      if (range) {
        // Shift: chọn cả đoạn từ dòng bấm trước tới dòng này
        const [a, b] = [ids.indexOf(from!), ids.indexOf(id)].sort((x, y) => x - y);
        ids.slice(a, b + 1).forEach((x) => n.add(x));
      } else if (n.has(id)) n.delete(id);
      else n.add(id);
      return n;
    });
    anchor.current = id;
  };
  const allShown = shown.length > 0 && shown.every((x) => sel.has(x.id));

  // ----- kéo thả -----
  const startItemDrag = (id: number) => (ev: DragEvent) => {
    const ids = sel.has(id) ? selIds : [id];
    setDrag({ type: "items", ids });
    ev.dataTransfer.effectAllowed = "move";
    ev.dataTransfer.setData("text/plain", ids.join(","));
    if (ids.length > 1) {
      // hình kéo: một nhãn "N đề" thay cho cả dòng
      const ghost = document.createElement("div");
      ghost.className = "folder-ghost";
      ghost.textContent = `${ids.length} ${noun}`;
      document.body.appendChild(ghost);
      ev.dataTransfer.setDragImage(ghost, 10, 10);
      setTimeout(() => ghost.remove(), 0);
    }
  };
  const startFolderDrag = (id: number) => (ev: DragEvent) => {
    ev.stopPropagation();
    setDrag({ type: "folder", id });
    ev.dataTransfer.effectAllowed = "move";
    ev.dataTransfer.setData("text/plain", `folder:${id}`);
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
      (d) => d.type === "items" || (d.id !== f.id && !pathOf(f.id).some((p) => p.id === d.id)),
      (d) => (d.type === "items" ? moveItems(d.ids, f.id) : moveFolder(d.id, f.id)),
    );
  const dragCount = drag?.type === "items" ? drag.ids.length : 0;

  const head =
    view === "recent" ? (
      <h3>{Noun} gần đây</h3>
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
    <div className="folder-board" style={{ ["--folder-top" as string]: `${top + 8}px` }}>
      <section className="folder-main">
        <div className="folder-head sticky">
          {shown.length > 0 && (
            <input
              type="checkbox"
              className="folder-check"
              aria-label="Chọn tất cả đang hiện"
              checked={allShown}
              onChange={() => setSel(allShown ? new Set() : new Set(shown.map((x) => x.id)))}
            />
          )}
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
                onDragStart={startFolderDrag(f.id)}
                onDragEnd={endDrag}
                {...intoFolder(f)}
              >
                <FolderIcon /> {f.name} <span className="muted">{counts.total.get(f.id) ?? 0}</span>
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
                : `Thư mục trống. Kéo ${noun} từ “${Noun} gần đây” hoặc “Tất cả ${noun}” thả vào tên thư mục bên phải.`
              : `Không có ${noun} nào.`}
          </div>
        ) : (
          <ul className="folder-items">
            {shown.map((it) => {
              const dragging = drag?.type === "items" && drag.ids.includes(it.id);
              return (
                <li
                  key={it.id}
                  className={`folder-item${dragging ? " dragging" : ""}${sel.has(it.id) ? " picked" : ""}`}
                  draggable
                  onDragStart={startItemDrag(it.id)}
                  onDragEnd={endDrag}
                >
                  <input
                    type="checkbox"
                    className="folder-check"
                    aria-label={`Chọn ${it.title}`}
                    checked={sel.has(it.id)}
                    onClick={(e) => toggle(it.id, e)}
                    onChange={() => undefined}
                    title="Giữ Shift để chọn cả đoạn"
                  />
                  <div className="folder-item-body">
                    {renderItem(it)}
                    {typeof view !== "number" && it.folder_id ? (
                      <button className="badge folder-badge" onClick={() => setView(it.folder_id!)}>
                        {pathText(it.folder_id)}
                      </button>
                    ) : null}
                  </div>
                  <div className="folder-item-acts">
                    {lastFolder && lastFolder.id !== it.folder_id && (
                      <button className="folder-quick" title={`Chuyển vào ${pathText(lastFolder.id)}`} onClick={() => moveItems([it.id], lastFolder.id)}>
                        → {lastFolder.name}
                      </button>
                    )}
                    {typeof view === "number" && <button onClick={() => moveItems([it.id], null)}>Bỏ khỏi thư mục</button>}
                    <FolderPicker folders={folders} current={it.folder_id ?? null} last={lastFolder} pathText={pathText} onPick={(f) => moveItems([it.id], f)} />
                  </div>
                </li>
              );
            })}
          </ul>
        )}
        {list.length > shown.length && (
          <div className="folder-more">
            <button onClick={() => setLimit((n) => n + PAGE)}>
              Xem thêm {Math.min(PAGE, list.length - shown.length)} {noun} (còn {list.length - shown.length})
            </button>
          </div>
        )}
        {typeof view === "number" && dragCount > 0 && (
          <div
            className={`folder-dropout${over === "out" ? " over" : ""}`}
            {...target("out", (d) => d.type === "items", (d) => d.type === "items" && moveItems(d.ids, null))}
          >
            Thả vào đây để bỏ {dragCount > 1 ? `${dragCount} ${noun}` : ""} khỏi thư mục
          </div>
        )}
        {sel.size > 0 && (
          <div className="folder-bulk">
            <b>Đã chọn {sel.size}</b>
            {lastFolder && (
              <button className="primary" onClick={() => moveItems(selIds, lastFolder.id)}>
                → {lastFolder.name}
              </button>
            )}
            <FolderPicker folders={folders} current={null} last={lastFolder} pathText={pathText} onPick={(f) => moveItems(selIds, f)} label={`Chuyển ${sel.size} ${noun} vào…`} up />
            {items.some((x) => sel.has(x.id) && x.folder_id) && <button onClick={() => moveItems(selIds, null)}>Bỏ khỏi thư mục</button>}
            {bulkActions?.(items.filter((x) => sel.has(x.id)))}
            <span className="spacer" />
            <button className="link" onClick={() => setSel(new Set())}>
              Bỏ chọn
            </button>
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
            {...target("none", (d) => d.type === "items", (d) => d.type === "items" && moveItems(d.ids, null))}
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
              onDragStart={startFolderDrag(f.id)}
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
              <span className="n" title={`${counts.direct.get(f.id) ?? 0} ${noun} ngay trong thư mục, ${counts.total.get(f.id) ?? 0} kể cả thư mục con`}>
                {counts.total.get(f.id) ?? 0}
              </span>
            </div>
          ))}
          {drag?.type === "folder" && byId.get(drag.id)?.parent_id != null && (
            <div
              className={`folder-dropout${over === "root" ? " over" : ""}`}
              {...target("root", (d) => d.type === "folder", (d) => d.type === "folder" && moveFolder(d.id, null))}
            >
              Thả vào đây để đưa lên cấp gốc
            </div>
          )}
        </div>
        <p className="hint small">
          Kéo {noun} (hoặc cả nhóm đã tick) thả vào tên thư mục để chuyển vào; kéo thư mục lên thư mục khác để lồng vào.{" "}
          <button
            className="link"
            onClick={() =>
              run(async () => {
                const r = await api.quickFolders(kind, mon);
                setMsg(r.created.length ? `Đã tạo ${r.created.length} thư mục theo khung ${mon}` : "Đã có đủ thư mục theo khung");
              })
            }
          >
            Tạo nhanh theo khung chương trình
          </button>
        </p>
      </aside>
      {msg && <div className={`folder-toast${sel.size ? " raised" : ""}`}>{msg}</div>}
    </div>
  );
}

/** Nút "Chuyển vào…": bấm mở hộp có ô gõ lọc tên thư mục (theo cả đường dẫn), thư mục vừa dùng đứng đầu.
 * Enter chọn dòng đầu, mũi tên lên / xuống để chọn, Esc đóng. */
function FolderPicker({
  folders,
  current,
  last,
  pathText,
  onPick,
  label = "Chuyển vào…",
  up = false,
}: {
  folders: FolderRow[];
  current: number | null;
  last?: FolderRow;
  pathText: (id: number) => string;
  onPick: (id: number | null) => void;
  label?: string;
  up?: boolean;
}) {
  const [open, setOpen] = useState(false);
  const [q, setQ] = useState("");
  const [hi, setHi] = useState(0);
  const box = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (!open) return;
    const close = (e: globalThis.MouseEvent) => {
      if (box.current && !box.current.contains(e.target as Node)) setOpen(false);
    };
    document.addEventListener("mousedown", close);
    return () => document.removeEventListener("mousedown", close);
  }, [open]);
  const options = useMemo(() => {
    const needle = q.trim().toLowerCase();
    const rows = folders
      .filter((f) => f.id !== current)
      .map((f) => ({ id: f.id as number | null, text: pathText(f.id), depth: f.depth, name: f.name }))
      .filter((o) => !needle || o.text.toLowerCase().includes(needle));
    if (!needle && last && last.id !== current) {
      const i = rows.findIndex((o) => o.id === last.id);
      if (i > 0) rows.unshift(...rows.splice(i, 1));
    }
    if (current !== null && (!needle || "chưa phân loại".includes(needle))) rows.push({ id: null, text: "Bỏ khỏi thư mục", depth: 0, name: "Bỏ khỏi thư mục" });
    return rows;
  }, [folders, current, q, last, pathText]);
  useEffect(() => setHi(0), [q, open]);
  const pick = (id: number | null) => {
    setOpen(false);
    setQ("");
    onPick(id);
  };
  return (
    <div className="folder-picker" ref={box}>
      <button onClick={() => setOpen((o) => !o)} aria-expanded={open}>
        {label} ▾
      </button>
      {open && (
        <div className={`folder-pop${up ? " up" : ""}`}>
          <input
            autoFocus
            placeholder="Gõ để lọc thư mục"
            value={q}
            onChange={(e) => setQ(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === "Escape") setOpen(false);
              if (e.key === "ArrowDown") {
                e.preventDefault();
                setHi((h) => Math.min(options.length - 1, h + 1));
              }
              if (e.key === "ArrowUp") {
                e.preventDefault();
                setHi((h) => Math.max(0, h - 1));
              }
              if (e.key === "Enter" && options[hi]) pick(options[hi].id);
            }}
          />
          <div className="folder-pop-list">
            {options.length === 0 && <div className="muted small">Không có thư mục khớp</div>}
            {options.map((o, i) => (
              <button
                key={o.id ?? "none"}
                className={`${i === hi ? "hi" : ""}${o.id === null ? " rm" : ""}`}
                onMouseEnter={() => setHi(i)}
                onClick={() => pick(o.id)}
                title={o.text}
              >
                {q.trim() ? o.text : <span style={{ paddingLeft: o.depth * 14 }}>{o.name}</span>}
                {!q.trim() && last && o.id === last.id && <span className="muted small"> · vừa dùng</span>}
              </button>
            ))}
          </div>
        </div>
      )}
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
