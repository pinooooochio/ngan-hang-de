import React from "react";
import ReactDOM from "react-dom/client";
import {
  BrowserRouter,
  Navigate,
  Route,
  Routes,
  useLocation,
} from "react-router-dom";
import { AuthProvider, homeOf, useAuth } from "./auth";
import ErrorBoundary from "./components/ErrorBoundary";
import Nav, { allowed } from "./components/Nav";
import AccountPage from "./pages/AccountPage";
import AttemptPage from "./pages/AttemptPage";
import BackupPage from "./pages/BackupPage";
import BankPage from "./pages/BankPage";
import OverviewPage from "./pages/OverviewPage";
import EditorPage from "./pages/EditorPage";
import ExamDetailPage from "./pages/ExamDetailPage";
import ExamListPage from "./pages/ExamListPage";
import ExamNewPage from "./pages/ExamNewPage";
import GenBatchPage from "./pages/GenBatchPage";
import VariantPage from "./pages/VariantPage";
import BulkVariantPage from "./pages/BulkVariantPage";
import GeneratePage from "./pages/GeneratePage";
import ImportPage from "./pages/ImportPage";
import LoginPage from "./pages/LoginPage";
import LogPage from "./pages/LogPage";
import PracticeHomePage, {
  PracticeResultsPage,
} from "./pages/PracticeHomePage";
import RequestsPage from "./pages/RequestsPage";
import SettingsPage from "./pages/SettingsPage";
import AiSettingsPage from "./pages/AiSettingsPage";
import TagsPage from "./pages/TagsPage";
import TheoryHomePage from "./pages/TheoryHomePage";
import TheoryImportPage from "./pages/TheoryImportPage";
import TheoryTopicPage from "./pages/TheoryTopicPage";
import TopicDocNewPage from "./pages/TopicDocNewPage";
import TopicDocPage, { TopicDocListPage } from "./pages/TopicDocPage";
import UsersPage from "./pages/UsersPage";
import BillingPage from "./pages/BillingPage";
import BillingStatsPage from "./pages/BillingStatsPage";
import ClassCalendarPage from "./pages/ClassCalendarPage";
import ClassEditPage from "./pages/ClassEditPage";
import ClassListPage from "./pages/ClassListPage";
import MyClassPage from "./pages/MyClassPage";
import LegacyImportPage from "./pages/LegacyImportPage";
import StudentsPage from "./pages/StudentsPage";
import { SubjectProvider } from "./subject";
import "./styles.css";

/** Trang không thuộc quyền của vai trò hiện tại thì chuyển về trang đầu của vai trò đó. */
function Guarded() {
  const { me } = useAuth();
  const { pathname } = useLocation();
  if (!allowed(me.role, pathname))
    return <Navigate to={homeOf(me.role)} replace />;
  return (
    <ErrorBoundary resetKey={pathname}>
      <Routes>
        <Route path="/" element={<BankPage />} />
        <Route path="/chu-de" element={<OverviewPage />} />
        <Route path="/chu-de/:slug" element={<OverviewPage />} />
        <Route path="/cau/moi" element={<EditorPage />} />
        <Route path="/cau/:code" element={<EditorPage />} />
        <Route path="/import" element={<ImportPage />} />
        <Route path="/the" element={<TagsPage />} />
        <Route path="/de" element={<ExamListPage />} />
        <Route path="/de/moi" element={<ExamNewPage />} />
        <Route path="/de/:id" element={<ExamDetailPage />} />
        <Route path="/sinh" element={<GeneratePage />} />
        <Route path="/sinh/:id" element={<GenBatchPage />} />
        <Route path="/sinh/bien-the" element={<BulkVariantPage />} />
        <Route path="/sinh/bien-the/:code" element={<VariantPage />} />
        <Route path="/ly-thuyet" element={<TheoryHomePage />} />
        <Route path="/ly-thuyet/import" element={<TheoryImportPage />} />
        <Route path="/ly-thuyet/cd/*" element={<TheoryTopicPage />} />
        <Route path="/chuyen-de" element={<TopicDocListPage />} />
        <Route path="/chuyen-de/moi" element={<TopicDocNewPage />} />
        <Route path="/chuyen-de/:id" element={<TopicDocPage />} />
        <Route path="/luyen" element={<PracticeHomePage />} />
        <Route path="/luyen/ket-qua" element={<PracticeResultsPage />} />
        <Route path="/luyen/:id" element={<AttemptPage />} />
        <Route path="/lop" element={<ClassCalendarPage />} />
        <Route path="/lop/ds" element={<ClassListPage />} />
        <Route path="/lop/ds/:id" element={<ClassEditPage />} />
        <Route path="/lop/thu-tien" element={<BillingPage />} />
        <Route path="/lop/thong-ke" element={<BillingStatsPage />} />
        <Route path="/lop/ds/nhap" element={<LegacyImportPage />} />
        <Route path="/lop/cua-toi" element={<MyClassPage />} />
        <Route path="/lop/hoc-vien" element={<StudentsPage />} />
        <Route path="/tai-khoan" element={<AccountPage />} />
        <Route path="/cai-dat" element={<SettingsPage />} />
        <Route path="/cai-dat/ai" element={<AiSettingsPage />} />
        <Route path="/cai-dat/nguoi-dung" element={<UsersPage />} />
        <Route path="/cai-dat/yeu-cau" element={<RequestsPage />} />
        <Route path="/cai-dat/nhat-ky" element={<LogPage />} />
        <Route path="/sao-luu" element={<BackupPage />} />
        <Route path="*" element={<Navigate to={homeOf(me.role)} replace />} />
      </Routes>
    </ErrorBoundary>
  );
}

function App() {
  return (
    <BrowserRouter>
      <AuthProvider
        login={(setup, done) => <LoginPage setup={setup} onDone={done} />}
      >
        <SubjectProvider>
          <Nav />
          <main>
            <Guarded />
          </main>
        </SubjectProvider>
      </AuthProvider>
    </BrowserRouter>
  );
}

ReactDOM.createRoot(document.getElementById("root")!).render(
  <React.StrictMode>
    <App />
  </React.StrictMode>,
);
