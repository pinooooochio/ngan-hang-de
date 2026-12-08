import { createContext, useCallback, useContext, useEffect, useMemo, useRef, useState, type ReactNode } from "react";
import { useNavigate } from "react-router-dom";
import { api, slugify, type Subject } from "./api";

export const TOAN = "Toán";
export const ANH = "Tiếng Anh";
const FALLBACK: Subject[] = [
  { ten: TOAN, roots: [] },
  { ten: ANH, roots: [] },
];
const KEY = "nhd:mon";

interface SubjectState {
  /** Môn đang chọn ở thanh trên cùng. */
  mon: string;
  setMon: (m: string) => void;
  subjects: Subject[];
  /** Môn của một đường dẫn thẻ (slug hoặc tên, "Tiếng Anh 12 / Ngữ pháp"): theo gốc thẻ; ngoài khung là Toán. */
  monOf: (path: string | null | undefined) => string;
  /** Đường dẫn thẻ có thuộc môn đang chọn không. */
  inMon: (path: string | null | undefined) => boolean;
  english: boolean;
  /** Đã tải danh sách gốc thẻ của các môn. */
  ready: boolean;
}

const Ctx = createContext<SubjectState | null>(null);

function stored(): string {
  try {
    return localStorage.getItem(KEY) || TOAN;
  } catch {
    return TOAN;
  }
}

/** Môn học đang làm việc (Toán | Tiếng Anh): mọi trang lọc theo môn này. Nhớ theo trình duyệt. */
export function SubjectProvider({ children }: { children: ReactNode }) {
  const [subjects, setSubjects] = useState<Subject[]>(FALLBACK);
  const [ready, setReady] = useState(false);
  const [mon, setMonState] = useState<string>(stored);

  useEffect(() => {
    api
      .subjects()
      .then(setSubjects)
      .catch(() => undefined)
      .finally(() => setReady(true));
  }, []);

  const setMon = useCallback((m: string) => {
    setMonState(m);
    try {
      localStorage.setItem(KEY, m);
    } catch {
      /* bỏ qua */
    }
  }, []);

  const rootMon = useMemo(() => {
    const out = new Map<string, string>();
    for (const s of subjects) for (const r of s.roots) out.set(r, s.ten);
    return out;
  }, [subjects]);

  const monOf = useCallback(
    (path: string | null | undefined) => {
      if (!path) return TOAN;
      const root = path.split("/")[0].trim();
      return rootMon.get(root) ?? rootMon.get(slugify(root)) ?? TOAN;
    },
    [rootMon],
  );
  const inMon = useCallback((path: string | null | undefined) => monOf(path) === mon, [monOf, mon]);

  const value = useMemo(
    () => ({ mon, setMon, subjects, monOf, inMon, english: mon === ANH, ready }),
    [mon, setMon, subjects, monOf, inMon, ready],
  );
  return <Ctx.Provider value={value}>{children}</Ctx.Provider>;
}

export function useSubject(): SubjectState {
  const ctx = useContext(Ctx);
  if (!ctx) throw new Error("useSubject dùng ngoài SubjectProvider");
  return ctx;
}

/** Trang của một thẻ cụ thể (lớp, chủ đề...): mở trang thì chuyển sang môn của thẻ đó; đang ở trang mà đổi
 * môn khác thì về trang danh sách `home`. */
export function useFollowSubject(path: string | null | undefined, home: string) {
  const { monOf } = useSubject();
  useFollowMon(path ? monOf(path) : null, path, home);
}

/** Như useFollowSubject, khi đã biết môn của trang (đề, chuyên đề). `key` đổi là mở trang khác. */
export function useFollowMon(own: string | null | undefined, key: string | number | null | undefined, home: string) {
  const { mon, setMon, ready } = useSubject();
  const navigate = useNavigate();
  const opened = useRef<string | number | null>(null);
  useEffect(() => {
    if (!own || key == null || !ready) return;
    if (opened.current !== key) {
      opened.current = key;
      if (own !== mon) setMon(own);
      return;
    }
    if (own !== mon) navigate(home);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [own, key, mon, ready]);
}

/** Nút chọn môn trên thanh trên cùng. */
export function SubjectSwitch() {
  const { mon, setMon, subjects } = useSubject();
  return (
    <div className="subject-switch" role="group" aria-label="Môn học">
      {subjects.map((s) => (
        <button key={s.ten} type="button" className={s.ten === mon ? "active" : ""} aria-pressed={s.ten === mon} onClick={() => setMon(s.ten)}>
          {s.ten}
        </button>
      ))}
    </div>
  );
}
