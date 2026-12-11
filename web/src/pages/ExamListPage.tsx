import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { api, type ExamSummary } from "../api";
import { useSubject } from "../subject";
import FolderBoard from "../components/FolderBoard";

export function buildSummary(b: ExamSummary["builds"]) {
  const total = b.pending + b.running + b.done + b.failed;
  if (b.failed) return <span className="badge state-error">{b.failed} file lỗi</span>;
  if (b.pending + b.running) return <span className="badge draft">Đang biên dịch {b.done}/{total}</span>;
  return <span className="badge approved">Đủ {total} PDF</span>;
}

export default function ExamListPage() {
  const [all, setExams] = useState<ExamSummary[] | null>(null);
  const [error, setError] = useState("");
  const { mon } = useSubject();
  const exams = all?.filter((e) => (e.mon ?? "Toán") === mon) ?? null;

  useEffect(() => {
    api
      .listExams()
      .then(setExams)
      .catch((e) => setError(String(e.message)));
  }, []);

  return (
    <div className="exam-list">
      <div className="editor-head">
        <h2>Kho đề · {mon}</h2>
      </div>
      {error && <div className="alert error">{error}</div>}
      {exams && (
        <FolderBoard
          kind="de"
          mon={mon}
          noun="đề"
          items={exams}
          onMoved={(ids, folder_id) => setExams((xs) => xs && xs.map((e) => (ids.includes(e.id) ? { ...e, folder_id } : e)))}
          actions={
            <Link to="/de/moi" className="button primary">
              Ghép đề mới
            </Link>
          }
          emptyText={
            <>
              Chưa có đề {mon} nào. <Link to="/de/moi">Ghép đề đầu tiên</Link>.
            </>
          }
          bulkActions={(picked) => {
            const nOpen = picked.filter((e) => e.published).length;
            const setPub = (published: boolean) => {
              const ids = picked.filter((e) => e.published !== published).map((e) => e.id);
              setError("");
              api
                .publishExams(ids, published)
                .then(() => setExams((xs) => xs && xs.map((e) => (ids.includes(e.id) ? { ...e, published } : e))))
                .catch((err) => setError(String(err.message || err)));
            };
            return (
              <>
                {nOpen < picked.length && (
                  <button className="primary" onClick={() => setPub(true)}>
                    Mở cho học viên{nOpen > 0 ? ` (${picked.length - nOpen})` : ""}
                  </button>
                )}
                {nOpen > 0 && (
                  <button onClick={() => setPub(false)}>Đóng với học viên{nOpen < picked.length ? ` (${nOpen})` : ""}</button>
                )}
              </>
            );
          }}
          renderItem={(e) => (
            <>
              <Link to={`/de/${e.id}`} className="folder-item-title">
                {e.title}
              </Link>
              {e.published && <span className="badge approved">Mở cho học viên</span>}
              <div className="muted small">
                {e.date ? `${e.date} · ` : ""}
                {e.n_questions} câu · {e.n_variants} mã đề · tạo {e.created_at.replace("T", " ").slice(0, 16)}{" "}
                {buildSummary(e.builds)}
              </div>
            </>
          )}
        />
      )}
    </div>
  );
}
