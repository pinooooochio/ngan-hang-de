import { chosenModel } from "./components/ModelSelect";
// Gọi API của máy chủ (FastAPI)

export type Level = "NB" | "TH" | "VD" | "VDC";
export type QType = "mcq" | "tf" | "short" | "essay";
export type Status = "draft" | "approved";

export interface ChoiceData {
  content: string;
  correct: boolean;
  pinned: boolean;
}

export interface TagRef {
  path: string;
  names: string[];
}

export interface QuestionSummary {
  code: string;
  type: QType;
  level: Level | null;
  status: Status;
  stem: string;
  tags: TagRef[];
  updated_at: string | null;
  /** Mã nhóm biến thể (cùng dạng, khác số liệu); null nếu câu đứng riêng. */
  variant_group: string | null;
  /** Cảnh báo lúc sinh (hình lỗi, đáp án tự kiểm không khớp); xoá khi câu được sửa. */
  check_note: string | null;
  /** Số câu trong nhóm biến thể (kể cả câu này). */
  n_variants?: number;
  /** Mô tả dạng bài của nhóm biến thể. */
  variant_label?: string | null;
  /** Câu tham số: các dòng % @thamso / @dieukien / @tinh. */
  params?: string | null;
  /** Câu tham số: một bộ số cố định để hiển thị trong danh sách. */
  sample?: ParamInstance | null;
  /** Câu thuộc đoạn văn dùng chung: mã đoạn (D-000001) và thứ tự câu trong đoạn. */
  passage?: { code: string; pos: number | null } | null;
}

/** Đoạn văn dùng chung (đọc hiểu, điền từ) và các câu của đoạn. */
export interface PassageDetail {
  code: string;
  instruction: string;
  content: string;
  /** Mã nguồn cả cụm (\begin{doanvan} ... các câu ... \end{doanvan}) để sửa. */
  source: string;
  members: Question[];
}

/** Đoạn văn gắn vào câu đầu cụm trong mã đề: chỗ trống đã đổi thành số câu thật. */
export interface ExamPassage {
  code: string;
  instruction: string;
  content: string;
  numbers?: number[];
}

/** Một bản cụ thể của câu tham số (đã thay số). */
export interface ParamInstance {
  values: Record<string, string>;
  stem: string;
  choices?: ChoiceData[];
  short_answer?: string | null;
  solution?: string;
}

export interface ParamReport {
  ok: boolean;
  errors: string[];
  warnings: string[];
  tried: number;
  valid: number;
  distinct: number;
  domain: number;
  reasons: Record<string, number>;
  samples: ParamInstance[];
}

export interface VariantGroup {
  code: string;
  origin_code: string | null;
  label: string | null;
  level: Level | null;
  type: QType | null;
  n: number;
  members?: { code: string; status: Status }[];
}

export interface Question extends QuestionSummary {
  choices: ChoiceData[];
  short_answer: string | null;
  solution: string;
  source: string | null;
  version: number;
  ex_source: string;
  variants?: { code: string; status: Status }[];
  /** Câu gốc của nhóm biến thể. */
  variant_origin?: string | null;
}

export interface Parsed {
  line: number;
  type: QType;
  level: Level | null;
  code: string | null;
  tags: string[][];
  stem: string;
  choices: ChoiceData[];
  short_answer: string | null;
  solution: string;
  errors: string[];
  warnings: string[];
  params?: string | null;
  param_report?: ParamReport | null;
  /** Câu nằm trong \begin{doanvan}: đoạn văn (chung cho cả cụm), thứ tự câu, số câu của đoạn. */
  passage?: { code: string | null; instruction: string; content: string; pos: number; size: number; line: number } | null;
}

export interface ImportPreviewItem extends Parsed {
  index: number;
  state: "new" | "duplicate" | "error";
  duplicate_of: string | null;
}

export interface TagNode {
  path: string;
  name: string;
  depth: number;
  count: number;
  names: string[];
}

export interface PickRow {
  tag?: string;
  level?: Level;
  count: number;
  /** Lấy trọn số đoạn văn này (chủ đề đọc hiểu / điền từ), bỏ qua mức độ. */
  passages?: number;
}

export interface SectionSpec {
  name: string;
  type: QType;
  points?: number;
  pick: PickRow[];
  ids: string[];
}

export interface ExamSpec {
  folder_id?: number | null;
  title: string;
  /** Môn học: dòng "Mọi thẻ" chỉ lấy câu của môn này. */
  mon?: string;
  vary?: boolean;
  /** Bản chữa đề (dòng kẻ chấm sau mỗi câu). */
  chua?: SpaceSize | null;
  date?: string;
  duration?: number;
  variants: number;
  first_code: number;
  seed?: number;
  sections: SectionSpec[];
}

/** Khung đề: ma trận phân bổ dùng lại khi ghép đề (không gồm câu chọn tay). */
export interface ExamTemplate {
  id: number;
  name: string;
  description: string;
  updated_at: string;
  n_questions: number;
  duration?: number;
  variants?: number;
  /** Môn học của khung (khung cũ: Toán). */
  mon?: string;
  sections: SectionSpec[];
}

export type TemplateIn = Omit<ExamTemplate, "id" | "updated_at" | "n_questions">;

export interface TagMove {
  from: string;
  to: string;
  count: number;
}

export type BuildState = "pending" | "running" | "done" | "failed";

export interface ExamFile {
  name: string;
  kind: "de" | "loigiai" | "dapan";
  variant_code: string | null;
  status: BuildState;
  cached: boolean;
  error: string | null;
  error_question: string | null;
  url: string | null;
}

export interface VariantQuestion {
  code: string;
  type: QType;
  level: Level | null;
  stem: string;
  choices: { content: string; correct: boolean }[];
  short_answer: string | null;
  solution: string;
  /** Số câu trong đề (đề mới; đề Tiếng Anh đánh số liên tục). */
  number?: number;
  /** Mã đoạn văn của cụm và thứ tự câu trong đoạn. */
  group?: string;
  pos?: number;
  /** Chỉ có ở câu đầu cụm: đoạn văn hiện trước câu này. */
  passage?: ExamPassage;
}

export interface ExamSummary {
  id: number;
  title: string;
  date: string | null;
  duration: number | null;
  created_at: string;
  n_variants: number;
  n_questions: number;
  builds: Record<BuildState, number>;
  published: boolean;
  /** Đổi biến thể mỗi lần học viên làm đề. */
  vary: boolean;
  /** Mức khoảng chữa bài của bản chữa đề (null: không có bản chữa). */
  chua?: SpaceSize | null;
  /** Môn học của đề (đề cũ: Toán). */
  mon?: string;
  /** Thư mục trong kho đề (null: Chưa phân loại) và đường dẫn tên thư mục (chỉ có ở danh sách). */
  folder_id?: number | null;
  folder?: string[];
  /** Chỉ có khi học viên xem: file được tải và yêu cầu tải đáp án. */
  files?: ExamFile[];
  request?: { status: RequestStatus; note: string | null } | null;
}

export interface ExamDetail extends ExamSummary {
  config: Record<string, unknown>;
  variants: {
    code: string;
    answer_key: { sections: string[][] };
    data: { sections: { name: string; type: QType; points: number | null; questions: VariantQuestion[] }[] };
  }[];
  files: ExamFile[];
}

export type Answer = number | (boolean | null)[] | string | null;

export interface AttemptQuestion {
  code: string;
  type: QType;
  level: Level | null;
  stem: string;
  choices: { content: string; correct?: boolean }[];
  short_answer: string | null;
  solution: string;
  number?: number;
  group?: string;
  pos?: number;
  passage?: ExamPassage;
}

export interface AttemptSummary {
  id: number;
  kind: "exam" | "quick";
  title: string;
  exam_id: number | null;
  variant_code: string | null;
  duration: number | null;
  started_at: string;
  deadline: string | null;
  submitted_at: string | null;
  late: boolean;
  score: number | null;
  max_score: number | null;
  n_questions: number;
  user_id: number | null;
  user_name?: string | null;
}

export interface AttemptResult {
  points: number;
  max_points: number;
  correct: boolean | null;
}

export interface AttemptDetail extends AttemptSummary {
  data: { title: string; seen_before?: number; sections: { name: string; type: QType; points: number | null; questions: AttemptQuestion[] }[] };
  answers: Record<string, Answer>;
  results: Record<string, AttemptResult> | null;
  server_time: string;
  /** Đã nộp: câu -> chủ đề (và dạng bài) có lý thuyết đã duyệt. */
  theory_links?: Record<string, { path: string; ten: string; dang: string | null }>;
}

export interface QuickSpec {
  title?: string;
  tag?: string;
  /** Môn học khi không chọn thẻ. */
  mon?: string;
  level?: Level;
  mcq: number;
  tf: number;
  short: number;
  essay: number;
  duration?: number;
}

export interface StatBucket {
  n: number;
  right: number;
  points: number;
  max_points: number;
  ratio: number | null;
}

export interface PracticeStats {
  attempts: number;
  by_level: Record<string, StatBucket>;
  by_tag: (StatBucket & { path: string; names: string[]; depth: number })[];
}

export interface CurriculumTopic {
  ten: string;
  slug: string;
  names: string[];
  path: string;
  chuong: string;
  label?: string; // dòng gom câu mới gắn tới tầng chương hoặc học phần
  dang: string[];
  ghi_chu: string;
}

/** Số câu đã duyệt theo mức độ của một chủ đề / dạng (tính cả nút con). */
export type PickCount = Record<Level | "all" | "doan" | "le", number>;

/** Chủ đề / dạng chỉ gồm câu đoạn văn: ghép đề lấy theo số đoạn, không theo mức độ. */
export const isPassageNode = (c?: PickCount) => !!c && c.doan > 0 && c.le === 0;

export interface CurriculumGrade {
  ten: string;
  slug: string;
  bac: string;
  ghi_chu: string;
  mon: string;
  chuong: { ten: string; path: string }[];
  chu_de: CurriculumTopic[];
}

/** Mô hình AI có khoá API trên máy chủ. */
export interface AiModel {
  id: string;
  provider: "claude" | "gemini" | "deepseek";
  label: string;
}

export interface AiProviderSettings {
  id: "claude" | "gemini" | "deepseek";
  name: string;
  /** Khoá lấy từ đâu: nhập trên web, biến môi trường, hoặc chưa có. */
  source: "web" | "env" | null;
  /** Bốn ký tự cuối của khoá, ví dụ "…a1b2". */
  hint: string | null;
  env: string[];
  models: string[];
  models_web: boolean;
  default_models: string;
}

export interface AiSettings {
  providers: AiProviderSettings[];
  default: string;
  default_web: boolean;
  effective: string;
  available: AiModel[];
}

export interface Curriculum {
  grades: CurriculumGrade[];
  api: boolean;
  model: string;
  models: AiModel[];
  max_count: number;
  max_total: number;
  /** Tổng số câu tối đa của một prompt dán tay; nhiều hơn thì chia phần. */
  max_prompt: number;
}

export interface CoverageTopic {
  name: string;
  path: string;
  chuong: string;
  label?: string; // dòng gom câu mới gắn tới tầng chương hoặc học phần
  dang: string[];
  in_curriculum: boolean;
  counts: Record<string, { approved: number; draft: number }>;
}

export interface GenParams {
  grade: string;
  topic: string;
  dang?: string;
  level: Level;
  type: QType;
  count: number;
  notes?: string;
  /** Mỗi câu phải có hình vẽ TikZ. */
  figure?: boolean;
  /** Mã câu gốc khi sinh biến thể. */
  variant_of?: string;
  /** Soạn mẫu câu tham số (hoặc chuyển các câu gốc thành câu tham số). */
  param?: boolean;
  /** Sinh biến thể hàng loạt: các câu gốc của lần sinh, mỗi câu `per` biến thể. */
  variants_of?: string[] | null;
  per?: number | null;
}

export interface VariantPlan {
  sources: Question[];
  skipped: { code: string; reason: string }[];
  max_sources: number;
  max_per: number;
  pack: number;
}

export interface VariantRun {
  codes: string[];
  per: number;
  notes?: string;
  /** Chuyển các câu gốc thành câu tham số (mỗi câu một mẫu). */
  param?: boolean;
}

export interface GenItem {
  index: number;
  state: "new" | "duplicate" | "error";
  line: number;
  type: QType;
  stem: string;
  tags: string[][];
  errors: string[];
  warnings: string[];
  /** Hình vẽ không biên dịch được (lần sinh cũ không có). */
  figure_errors?: string[];
  /** Đáp án tự kiểm (dòng @kiemtra) không khớp. */
  answer_errors?: string[];
  /** Có dòng @kiemtra và đã tính lại. */
  answer_checked?: boolean;
  /** Câu gốc của biến thể. */
  variant_of?: string | null;
  /** Câu tham số. */
  param?: boolean;
  /** Câu tham số: đề bài với một bộ số mẫu. */
  sample_stem?: string | null;
  duplicate_of: string | null;
  code: string | null;
}

/** Kiểm tra kết quả dán tay của một đợt nhiều ô. */
export interface GenMultiCheck {
  rows: GenItem[][];
  unmatched: { index: number; stem: string; tags: string[][]; level: Level | null; type: QType }[];
}

export interface FigureResult {
  id: string;
  ok: boolean;
  error: string;
}

export interface GenBatch {
  id: number;
  mode: "api" | "manual";
  status: BuildState;
  params: GenParams;
  model: string | null;
  source: string;
  created_at: string;
  finished_at: string | null;
  error: string | null;
  usage: { input_tokens: number; output_tokens: number; cache_read_input_tokens?: number } | null;
  n_added: number;
  n_duplicate: number;
  n_error: number;
  /** Số câu của lần sinh còn ở trạng thái nháp (chỉ có trong danh sách). */
  n_pending?: number;
  user_id: number | null;
  username: string | null;
  group_id: string | null;
}

export interface GenBatchDetail extends GenBatch {
  system_prompt: string;
  user_prompt: string;
  output: string | null;
  items: GenItem[];
}

export interface StoredBackup {
  name: string;
  size: number;
  modified: string;
  safety: boolean;
}

export interface BackupInfo {
  tables: { name: string; label: string; count: number }[];
  files: number;
  files_size: number;
  folder: string;
  backups: StoredBackup[];
}

export interface BackupSummary {
  created_at: string | null;
  app_version: string | null;
  database: string | null;
  tables: Record<string, number>;
  files: number;
  warnings: string[];
}

export const LEVELS: { value: Level; label: string }[] = [
  { value: "NB", label: "Nhận biết" },
  { value: "TH", label: "Thông hiểu" },
  { value: "VD", label: "Vận dụng" },
  { value: "VDC", label: "Vận dụng cao" },
];

export const TYPES: { value: QType; label: string }[] = [
  { value: "mcq", label: "Trắc nghiệm" },
  { value: "tf", label: "Đúng/sai" },
  { value: "short", label: "Trả lời ngắn" },
  { value: "essay", label: "Tự luận" },
];

export const levelLabel = (l: Level | null) => LEVELS.find((x) => x.value === l)?.label ?? "Chưa có mức độ";
export const typeLabel = (t: QType) => TYPES.find((x) => x.value === t)?.label ?? t;

// ---------- Tài khoản và phân quyền ----------

export type Role = "admin" | "editor" | "student";
export type RequestStatus = "pending" | "approved" | "rejected";

export const ROLES: { value: Role; label: string }[] = [
  { value: "admin", label: "Admin" },
  { value: "editor", label: "Soạn đề" },
  { value: "student", label: "Học viên" },
];
export const roleLabel = (r: Role) => ROLES.find((x) => x.value === r)?.label ?? r;

export interface UserRow {
  id: number;
  username: string;
  display_name: string;
  role: Role;
  role_name: string;
  active: boolean;
  created_at: string | null;
  last_login: string | null;
}

export interface AppSettings {
  student_quick: boolean;
}

export interface Me extends UserRow {
  settings: AppSettings;
  pending_requests?: number;
}

export interface LogEntry {
  id: number;
  code: string;
  username: string | null;
  action: string;
  action_name: string;
  detail: string | null;
  has_before: boolean;
  at: string;
}

export interface AnswerRequestRow {
  id: number;
  status: RequestStatus;
  note: string | null;
  created_at: string;
  decided_at: string | null;
  decided_by: string | null;
  user: { id: number; username: string; display_name: string } | null;
  exam: { id: number; title: string } | null;
}

/** Lỗi từ máy chủ, giữ mã HTTP để phân biệt chưa đăng nhập (401) hay không có quyền (403). */
// ---------- Lý thuyết ----------

/** Như slugify phía máy chủ: bỏ dấu, chữ thường, nối bằng "-" (dùng làm id neo tới dạng bài). */
export function slugify(name: string): string {
  const s = name
    .replace(/đ/g, "d")
    .replace(/Đ/g, "D")
    .normalize("NFD")
    .replace(/[\u0300-\u036f]/g, "")
    .replace(/[^A-Za-z0-9]+/g, "-")
    .replace(/^-+|-+$/g, "")
    .toLowerCase();
  return s || "khac";
}

export const theoryLink = (path: string, dang?: string | null) =>
  `/ly-thuyet/cd/${path}${dang ? `#dang-${slugify(dang)}` : ""}`;

export type TheoryKind =
  | "dinhnghia" | "dinhly" | "congthuc" | "phuongphap" | "vidu" | "luuy"
  | "cautruc" | "cachdung" | "tuvung" | "doan";

export interface TheoryQuestion {
  code: string;
  type: QType;
  level: Level | null;
  status: Status;
  stem: string;
  choices: ChoiceData[];
  short_answer: string | null;
  solution: string;
  sample?: ParamInstance | null;
}

export interface TheoryBlock {
  kind: TheoryKind;
  kind_name: string;
  title: string | null;
  content: string;
  dang: string | null;
  /** Ví dụ lấy từ câu hỏi trong ngân hàng (\cauhoi{mã}). */
  ref: string | null;
  question: TheoryQuestion | null;
  /** Khối đã lưu. */
  code?: string;
  status?: Status;
  source?: string | null;
  updated_by?: string | null;
  updated_at?: string | null;
  /** Khối vừa đọc từ bài soạn: dòng bắt đầu. */
  line?: number;
}

export interface TheoryTopicInfo {
  path: string;
  ten: string;
  names: string[];
  grade: string;
  chuong: string;
  dang: string[];
  noi_dung: string;
}

export interface TheoryTopicSummary {
  path: string;
  ten: string;
  chuong: string;
  n_dang: number;
  approved: number;
  draft: number;
}

export interface TheoryLogEntry {
  id: number;
  username: string | null;
  action: string;
  detail: string | null;
  at: string;
  has_before: boolean;
}

export interface TheoryTopic {
  topic: TheoryTopicInfo;
  kinds: Record<TheoryKind, string>;
  blocks: TheoryBlock[];
  /** Chỉ Admin / Soạn đề. */
  source?: string;
  logs?: TheoryLogEntry[];
}

export interface TheoryMessage {
  line: number;
  message: string;
}

export interface TheoryParsed {
  errors: TheoryMessage[];
  warnings: TheoryMessage[];
  sections: { topic: TheoryTopicInfo; line: number; blocks: TheoryBlock[]; existing?: number }[];
}

export interface TheorySaveResult {
  added: number;
  kept: number;
  removed: number;
}

export interface TheoryGenBatch {
  id: number;
  mode: "api" | "manual";
  status: BuildState;
  params: { path: string; general: boolean; dang: string[]; examples: number; note: string };
  model: string | null;
  source: string;
  created_at: string;
  finished_at: string | null;
  error: string | null;
  username: string | null;
  group_id: string | null;
  topic: string;
  added: number;
  kinds: Record<string, number>;
}

export interface TheoryGenIn {
  paths: string[];
  general?: boolean;
  dang?: string[];
  all_parts?: boolean;
  examples?: number;
  note?: string;
  mode: "api" | "manual";
  output?: string;
}

export type LevelCounts = Partial<Record<Level, number>>;

/** Mức khoảng chữa bài (dòng kẻ chấm) sau mỗi câu. */
export type SpaceSize = "it" | "vua" | "nhieu";

export interface TopicDocConfig {
  title: string;
  date?: string | null;
  parts: { path: string; general: boolean; dang: string[] }[];
  levels: LevelCounts;
  mixed: LevelCounts;
  types: QType[];
  seed?: number;
  /** Khoảng chữa bài sau mỗi bài tập tự luyện. */
  chua?: SpaceSize | null;
}

export interface TopicDocAvailability {
  path: string;
  ten: string;
  names: string[];
  dang_all: string[];
  general_theory: number;
  dang: { dang: string; theory: number; questions: Record<Level, number> }[];
  topic_questions: Record<Level, number>;
}

export interface TopicDocSummary {
  id: number;
  title: string;
  username: string | null;
  created_at: string;
  finished_at: string | null;
  status: BuildState;
  error: string | null;
  error_question: string | null;
  count: number;
  topics: string[];
  /** Môn học (theo các chủ đề của chuyên đề). */
  mon?: string;
  /** Thư mục trong danh sách chuyên đề (null: Chưa phân loại). */
  folder_id?: number | null;
}

/** Thư mục xếp đề thi (kind "de") hoặc chuyên đề (kind "chuyende"), theo thứ tự cây. */
export type FolderKind = "de" | "chuyende";
export interface FolderRow {
  id: number;
  parent_id: number | null;
  name: string;
  depth: number;
  /** Số mục nằm ngay trong thư mục / kể cả thư mục con. */
  n: number;
  total: number;
}

export interface TopicDocDetail extends TopicDocSummary {
  config: TopicDocConfig;
  notes: string[];
  outline: {
    ten: string;
    path: string;
    general: number;
    mixed: string[];
    dang: { name: string; theory: number; exercises: { code: string; level: Level | null; number: number }[] }[];
  }[];
}

export class ApiError extends Error {
  constructor(
    message: string,
    public status: number,
    public data: unknown = null,
  ) {
    super(message);
  }
}

/** Số câu của một chủ đề / dạng bài / lớp: đã duyệt (theo mức độ) và nháp. */
export interface OverviewCount {
  approved: number;
  draft: number;
  levels: Record<Level, number>;
}

export interface OverviewTheory {
  approved: number;
  draft: number;
}

export interface OverviewDang extends OverviewCount {
  name: string;
  theory: OverviewTheory;
}

export interface OverviewTopic extends OverviewCount {
  path: string;
  ten: string;
  chuong: string;
  theory: OverviewTheory;
  docs: number;
  dang: OverviewDang[];
}

export interface OverviewGrade extends OverviewCount {
  ten: string;
  slug: string;
  bac: string;
  mon: string;
  ghi_chu: string;
  docs: number;
  topics: OverviewTopic[];
}

export interface Overview {
  grades: OverviewGrade[];
  levels: Level[];
  total: { approved: number; draft: number };
  /** Số câu không thuộc lớp / học phần nào của khung chương trình. */
  other: number;
  /** Như total / other, tách theo môn (câu ngoài khung tính vào Toán). */
  by_mon?: Record<string, { total: { approved: number; draft: number }; other: number }>;
}

/** Môn học và gốc thẻ (slug lớp / học phần) của môn. */
export interface Subject {
  ten: string;
  roots: string[];
}

// ---------- Lớp học ----------

/** Một ô lịch cố định hằng tuần: wd 0 = thứ Hai ... 6 = Chủ nhật. */
export interface Slot {
  wd: number;
  start: string;
  end: string;
}

export interface StudentRow {
  id: number;
  name: string;
  /** Các trường dưới chỉ Admin thấy. */
  phone?: string | null;
  parent_name?: string | null;
  parent_phone?: string | null;
  note?: string | null;
  user_id?: number | null;
  classes?: { class_id: number; name: string | null; left_on: string | null }[];
}

export interface ClassMemberRow {
  id: number;
  joined: string;
  left_on: string | null;
  active: boolean;
  student: StudentRow;
}

export interface ClassRow {
  id: number;
  name: string;
  mon: string | null;
  color: string;
  schedule: Slot[];
  schedule_text: string;
  start_date: string;
  end_date: string | null;
  archived: boolean;
  note: string | null;
  n_members: number;
  /** Học phí: chỉ Admin thấy. */
  fee_mode?: "buoi" | "thang";
  absent_charge?: boolean;
  price?: number | null;
  prices?: { id: number; from_date: string; price: number }[];
  members?: ClassMemberRow[];
  removed_sessions?: number;
}

export interface ClassIn {
  name: string;
  mon?: string | null;
  color?: string;
  schedule?: Slot[];
  start_date?: string;
  end_date?: string | null;
  fee_mode?: "buoi" | "thang";
  price?: number;
  absent_charge?: boolean;
  note?: string | null;
  archived?: boolean;
  apply_from?: string;
}

export type AttStatus = "co" | "phep" | "vang";

export interface ClassSessionRow {
  id: number;
  class_id: number;
  day: string;
  time_start: string;
  time_end: string;
  /** Buổi học bù thêm tay (không theo lịch cố định). */
  extra: boolean;
  moved: boolean;
  slot_date: string | null;
  cancelled: boolean;
  cancel_reason: string | null;
  note: string | null;
  homework: string | null;
  /** Đề trong kho giao làm bài tập về nhà, chuyên đề gắn vào buổi, hạn làm đề. */
  exam_ids: number[];
  topic_doc_ids: number[];
  due_date: string | null;
  past: boolean;
  updated_by: string | null;
  updated_at: string | null;
  absent?: { phep: number; vang: number };
  n_members?: number;
}

export interface HomeworkResult {
  /** Học viên đã liên kết tài khoản đăng nhập chưa (chưa thì không làm đề trên web được). */
  linked: boolean;
  done: boolean;
  n?: number;
  best?: number | null;
  max?: number | null;
  first_at?: string;
  attempt_id?: number;
  late?: boolean;
}

export interface ClassSessionDetail extends ClassSessionRow {
  class: ClassRow;
  /** Học viên đã thu tiền buổi này (chỉ Admin thấy). */
  billed: number[];
  /** Các đề giao làm bài tập về nhà; results theo mã học viên. */
  exams: {
    id: number;
    title: string | null;
    published?: boolean;
    missing?: boolean;
    results: Record<string, HomeworkResult>;
  }[];
  topic_docs: { id: number; title: string | null; has_pdf?: boolean; missing?: boolean }[];
  attendance: {
    student_id: number;
    name: string;
    status: AttStatus | null;
    in_class: boolean;
    linked: boolean;
  }[];
}

export interface MyClassSession extends Omit<ClassSessionRow, "updated_by" | "updated_at" | "slot_date"> {
  exams: { id: number; title: string; result: HomeworkResult | null }[];
  topic_docs: { id: number; title: string; pdf: string | null }[];
}

export interface MyClasses {
  linked: boolean;
  classes: { id: number; name: string; color: string; schedule_text: string; joined: string; left_on: string | null }[];
  sessions: MyClassSession[];
}

// ---------- Lớp học: thu tiền ----------

export interface BillingSel {
  class_id: number;
  mode: "all" | "range" | "pick";
  start?: string | null;
  end?: string | null;
  session_ids?: number[];
  months?: string[];
}

export interface BillingPreviewRow {
  student_id: number;
  name: string;
  /** Số buổi (hoặc tháng) sẽ thu. */
  n: number;
  amount: number;
  phep: number;
  vang: number;
  vang_free: number;
  billed: number;
  days: string[];
}

export interface BillingPreview {
  class_id: number;
  fee_mode: "buoi" | "thang";
  absent_charge: boolean;
  n_chosen: number;
  rows: BillingPreviewRow[];
  total: number;
}

export interface BillingOptions {
  fee_mode: "buoi" | "thang";
  sessions?: { id: number; day: string; time_start: string; unbilled: number }[];
  months?: { month: string; unbilled: number }[];
}

export type InvoiceStatus = "chua-thu" | "mot-phan" | "da-thu";

export interface InvoiceRow {
  id: number;
  code: string;
  class_id: number;
  class_name: string;
  student_id: number;
  student_name: string;
  from_date: string;
  to_date: string;
  n_items: number;
  /** Phiếu của lớp trọn gói tháng (mỗi dòng là một tháng). */
  monthly: boolean;
  amount: number;
  discount: number;
  total: number;
  paid: number;
  left: number;
  status: InvoiceStatus;
  status_name: string;
  note: string | null;
  created_by: string | null;
  created_at: string;
}

export interface InvoiceDetail extends InvoiceRow {
  items: { day: string; month: string | null; price: number; session_id: number | null }[];
  payments: { id: number; amount: number; paid_on: string; method: string; note: string | null; created_by: string | null }[];
  message: string;
}

export interface BillingStats {
  start: string;
  end: string;
  paid: number;
  owe: number;
  unbilled: number;
  incurred: number;
  taught: number;
  months: { month: string; incurred: number; paid: number; discount: number }[];
  classes: {
    id: number;
    name: string;
    color: string;
    archived: boolean;
    fee_mode: "buoi" | "thang";
    n_members: number;
    taught: number;
    incurred: number;
    invoiced: number;
    paid: number;
    owe: number;
    unbilled: number;
  }[];
  debts: {
    invoice_id: number;
    code: string;
    student_id: number;
    student_name: string;
    class_id: number;
    class_name: string;
    from_date: string;
    to_date: string;
    left: number;
    total: number;
    days: number;
  }[];
}

async function request<T>(method: string, url: string, body?: unknown): Promise<T> {
  // File (ví dụ bản sao lưu .zip) gửi nguyên nội dung, còn lại gửi JSON
  const raw = body instanceof Blob;
  const res = await fetch(url, {
    method,
    headers: body !== undefined ? { "Content-Type": raw ? "application/zip" : "application/json" } : undefined,
    body: body !== undefined ? (raw ? body : JSON.stringify(body)) : undefined,
  });
  if (!res.ok) {
    let msg = `${res.status} ${res.statusText}`;
    let data: unknown = null;
    try {
      data = await res.json();
      const detail = (data as { detail?: unknown }).detail;
      if (detail) msg = typeof detail === "string" ? detail : JSON.stringify(detail);
    } catch {
      /* giữ thông báo mặc định */
    }
    // phiên hết hạn hoặc bị đăng xuất: báo cho ứng dụng hiện trang đăng nhập
    if (res.status === 401 && !url.startsWith("/api/auth/")) window.dispatchEvent(new Event("nhd:unauthorized"));
    throw new ApiError(msg, res.status, data);
  }
  if (res.status === 204) return undefined as T;
  const type = res.headers.get("content-type") ?? "";
  return (type.includes("application/json") ? res.json() : res.blob()) as Promise<T>;
}

/** Mô hình AI đã chọn ở ô "Mô hình", gửi kèm khi sinh bằng API. */
const withModel = (mode?: string) => {
  const m = mode === "api" ? chosenModel() : null;
  return m ? { model: m } : {};
};

export const api = {
  // Lớp học
  myClasses: () => request<MyClasses>("GET", "/api/my-classes"),
  billingStats: (start: string, end: string) => request<BillingStats>("GET", `/api/billing/stats?start=${start}&end=${end}`),
  billingOptions: (classId: number) => request<BillingOptions>("GET", `/api/billing/options?class_id=${classId}`),
  billingPreview: (sel: BillingSel) => request<BillingPreview>("POST", "/api/billing/preview", sel),
  createInvoices: (body: BillingSel & { students?: number[]; discounts?: Record<number, number>; note?: string }) =>
    request<InvoiceRow[]>("POST", "/api/invoices", body),
  invoices: (params: { class_id?: number; student_id?: number; status?: InvoiceStatus } = {}) => {
    const q = new URLSearchParams(Object.entries(params).filter(([, v]) => v != null).map(([k, v]) => [k, String(v)]));
    return request<InvoiceRow[]>("GET", `/api/invoices?${q}`);
  },
  invoice: (id: number) => request<InvoiceDetail>("GET", `/api/invoices/${id}`),
  deleteInvoice: (id: number) => request<{ deleted: number }>("DELETE", `/api/invoices/${id}`),
  addPayment: (id: number, body: { amount: number; paid_on: string; method: string; note?: string }) =>
    request<InvoiceDetail>("POST", `/api/invoices/${id}/payments`, body),
  deletePayment: (id: number) => request<InvoiceDetail>("DELETE", `/api/payments/${id}`),
  classes: (archived = false) => request<ClassRow[]>("GET", `/api/classes${archived ? "?archived=1" : ""}`),
  getClass: (id: number) => request<ClassRow>("GET", `/api/classes/${id}`),
  createClass: (body: ClassIn) => request<ClassRow>("POST", "/api/classes", body),
  updateClass: (id: number, body: Partial<ClassIn>) => request<ClassRow>("PUT", `/api/classes/${id}`, body),
  importLegacy: (body: { data: unknown; mark_paid: boolean; dry_run: boolean }) =>
    request<LegacyImportResult>("POST", "/api/classes/import-legacy", body),
  deleteClass: (id: number) => request<{ deleted: number }>("DELETE", `/api/classes/${id}`),
  addPrice: (id: number, body: { price: number; from_date: string }) => request<ClassRow>("POST", `/api/classes/${id}/prices`, body),
  deletePrice: (id: number, priceId: number) => request<ClassRow>("DELETE", `/api/classes/${id}/prices/${priceId}`),
  addMember: (id: number, body: { student_id?: number; student?: Partial<StudentRow> & { name: string }; joined?: string }) =>
    request<ClassRow>("POST", `/api/classes/${id}/members`, body),
  updateMember: (id: number, memberId: number, body: { joined?: string; left_on?: string | null }) =>
    request<ClassRow>("PUT", `/api/classes/${id}/members/${memberId}`, body),
  removeMember: (id: number, memberId: number) => request<ClassRow>("DELETE", `/api/classes/${id}/members/${memberId}`),
  students: () => request<StudentRow[]>("GET", "/api/students"),
  createStudent: (body: Partial<StudentRow> & { name: string }) => request<StudentRow>("POST", "/api/students", body),
  updateStudent: (id: number, body: Partial<StudentRow>) => request<StudentRow>("PUT", `/api/students/${id}`, body),
  deleteStudent: (id: number) => request<{ deleted: number }>("DELETE", `/api/students/${id}`),
  classCalendar: (start: string, end: string, classId?: number) =>
    request<ClassSessionRow[]>("GET", `/api/class-calendar?start=${start}&end=${end}${classId ? `&class_id=${classId}` : ""}`),
  classSession: (id: number) => request<ClassSessionDetail>("GET", `/api/class-sessions/${id}`),
  updateClassSession: (
    id: number,
    body: Partial<
      Pick<
        ClassSessionRow,
        "day" | "time_start" | "time_end" | "note" | "homework" | "cancelled" | "cancel_reason" | "exam_ids" | "topic_doc_ids" | "due_date"
      >
    >,
  ) => request<ClassSessionDetail>("PUT", `/api/class-sessions/${id}`, body),
  saveAttendance: (id: number, items: Record<number, AttStatus | null>) =>
    request<ClassSessionDetail>("PUT", `/api/class-sessions/${id}/attendance`, { items }),
  addClassSession: (classId: number, body: { day: string; time_start: string; time_end: string; note?: string }) =>
    request<ClassSessionDetail>("POST", `/api/classes/${classId}/sessions`, body),
  deleteClassSession: (id: number) => request<{ deleted: number }>("DELETE", `/api/class-sessions/${id}`),
  subjects: () => request<Subject[]>("GET", "/api/subjects"),
  listQuestions: (params: Record<string, string | number | undefined>) => {
    const qs = new URLSearchParams();
    for (const [k, v] of Object.entries(params)) if (v !== undefined && v !== "") qs.set(k, String(v));
    return request<{ total: number; items: QuestionSummary[] }>("GET", `/api/questions?${qs}`);
  },
  questionCodes: (params: Record<string, string | number | undefined>) => {
    const qs = new URLSearchParams();
    for (const [k, v] of Object.entries(params)) if (v !== undefined && v !== "") qs.set(k, String(v));
    return request<string[]>("GET", `/api/questions/codes?${qs}`);
  },
  getQuestion: (code: string) => request<Question>("GET", `/api/questions/${encodeURIComponent(code)}`),
  getPassage: (code: string) => request<PassageDetail>("GET", `/api/passages/${encodeURIComponent(code)}`),
  savePassage: (code: string, source: string, status?: Status) =>
    request<PassageDetail>("PUT", `/api/passages/${encodeURIComponent(code)}`, { source, status }),
  createQuestion: (source: string, status?: Status) => request<Question>("POST", "/api/questions", { source, status }),
  updateQuestion: (code: string, source: string, status?: Status) =>
    request<Question>("PUT", `/api/questions/${encodeURIComponent(code)}`, { source, status }),
  deleteQuestion: (code: string) => request<void>("DELETE", `/api/questions/${encodeURIComponent(code)}`),
  bulkDelete: (codes: string[]) => request<{ deleted: number; kept: string[] }>("POST", "/api/questions/bulk-delete", { codes }),
  moveTag: (source: string, target: string) => request<{ moved: number }>("POST", "/api/tags/move", { source, target }),
  tagMoves: () => request<TagMove[]>("GET", "/api/tags/moves"),
  applyTagMoves: () => request<{ moved: number }>("POST", "/api/tags/moves/apply"),
  splitTags: () => request<{ before: string[]; after: string[]; codes: string[] }[]>("GET", "/api/tags/split"),
  repairSplitTags: () => request<{ fixed: number }>("POST", "/api/tags/split/repair"),
  listTemplates: () => request<ExamTemplate[]>("GET", "/api/exam-templates"),
  createTemplate: (t: TemplateIn) => request<ExamTemplate>("POST", "/api/exam-templates", t),
  updateTemplate: (id: number, t: TemplateIn) => request<ExamTemplate>("PUT", `/api/exam-templates/${id}`, t),
  deleteTemplate: (id: number) => request<void>("DELETE", `/api/exam-templates/${id}`),
  bulk: (body: { codes: string[]; add_tag?: string; set_tag?: string; level?: Level; status?: Status }) =>
    request<{ updated: number }>("POST", "/api/questions/bulk", body),
  template: () => request<{ source: string }>("GET", "/api/template"),
  parse: (source: string) => request<Parsed[]>("POST", "/api/parse", { source }),
  /** `khung`: hiện đủ khung chương trình, cả các chủ đề chưa có câu. */
  tags: (khung = false) => request<TagNode[]>("GET", `/api/tags${khung ? "?khung=1" : ""}`),
  stats: () => request<{ total: number; by_level: Record<string, number>; by_status: Record<string, number> }>("GET", "/api/stats"),
  importPreview: (source: string) => request<ImportPreviewItem[]>("POST", "/api/import/preview", { source }),
  importCommit: (body: {
    source: string;
    filename?: string;
    only?: number[];
    extra_tag?: string;
    default_level?: Level;
    status?: Status;
  }) => request<{ added: string[]; duplicates: number; failed: number }>("POST", "/api/import/commit", body),
  previewPdf: (source: string) => request<Blob>("POST", "/api/preview/pdf", { source }),
  availability: (sections: SectionSpec[], mon?: string) =>
    request<{ sections: { rows: number[]; unused: number[]; problems: string[] }[] }>("POST", "/api/exams/availability", { sections, mon }),
  me: () => request<Me>("GET", "/api/auth/me"),
  setup: (body: { username: string; password: string; display_name?: string }) =>
    request<UserRow>("POST", "/api/auth/setup", body),
  login: (username: string, password: string) => request<UserRow>("POST", "/api/auth/login", { username, password }),
  logout: () => request<void>("POST", "/api/auth/logout"),
  changePassword: (old_password: string, new_password: string) =>
    request<void>("POST", "/api/auth/password", { old_password, new_password }),
  updateMe: (display_name: string) => request<UserRow>("PUT", "/api/auth/me", { display_name }),
  listUsers: () => request<UserRow[]>("GET", "/api/users"),
  createUser: (body: { username: string; password: string; role: Role; display_name?: string }) =>
    request<UserRow>("POST", "/api/users", body),
  updateUser: (id: number, body: { display_name?: string; role?: Role; active?: boolean; password?: string }) =>
    request<UserRow>("PUT", `/api/users/${id}`, body),
  getSettings: () => request<AppSettings>("GET", "/api/settings"),
  getAiSettings: () => request<AiSettings>("GET", "/api/settings/ai"),
  saveAiSettings: (body: { provider?: string; key?: string; models?: string; default?: string }) =>
    request<AiSettings>("PUT", "/api/settings/ai", body),
  testAi: (body: { provider?: string; model?: string }) =>
    request<{ model: string; reply: string }>("POST", "/api/settings/ai/test", body),
  saveSettings: (body: Partial<AppSettings>) => request<AppSettings>("PUT", "/api/settings", body),
  questionLog: (code: string) => request<LogEntry[]>("GET", `/api/questions/${encodeURIComponent(code)}/log`),
  logEntry: (id: number) => request<LogEntry & { before: string | null }>("GET", `/api/question-logs/${id}`),
  allLogs: (offset = 0, username?: string) =>
    request<{ total: number; items: LogEntry[] }>(
      "GET",
      `/api/question-logs?offset=${offset}${username ? `&username=${encodeURIComponent(username)}` : ""}`,
    ),
  variantParams: (code: string, count: number) =>
    request<GenParams>("GET", `/api/questions/${encodeURIComponent(code)}/variant-params?count=${count}`),
  approveGroup: (group: string) =>
    request<{ approved: number; skipped: string[] }>("POST", `/api/questions/group/${encodeURIComponent(group)}/approve`),
  variantGroup: (code: string) => request<VariantGroup>("GET", `/api/variant-groups/${encodeURIComponent(code)}`),
  labelGroup: (code: string, label: string) =>
    request<VariantGroup>("PUT", `/api/variant-groups/${encodeURIComponent(code)}`, { label }),
  mergeGroup: (codes: string[], label?: string) => request<VariantGroup>("POST", "/api/variant-groups/merge", { codes, label }),
  setQuestionGroup: (code: string, group: string | null) =>
    request<{ code: string; variant_group: string | null }>("PUT", `/api/questions/${encodeURIComponent(code)}/variant-group`, { group }),
  setExamSpace: (id: number, size: SpaceSize | null) => request<ExamDetail>("PUT", `/api/exams/${id}/chua`, { size }),
  setExamVary: (id: number, vary: boolean) => request<ExamSummary>("PUT", `/api/exams/${id}/vary`, { vary }),
  publishExam: (id: number, published: boolean) => request<ExamSummary>("PUT", `/api/exams/${id}/published`, { published }),
  pickCounts: (type: string) => request<Record<string, PickCount>>("GET", `/api/exams/pick-counts?type=${encodeURIComponent(type)}`),
  publishExams: (ids: number[], published: boolean) =>
    request<{ ids: number[]; published: boolean }>("POST", "/api/exams/publish-many", { ids, published }),
  requestAnswers: (id: number) => request<ExamSummary>("POST", `/api/exams/${id}/answer-request`),
  listRequests: (status?: RequestStatus) =>
    request<AnswerRequestRow[]>("GET", `/api/answer-requests${status ? `?status=${status}` : ""}`),
  decideRequest: (id: number, status: "approved" | "rejected", note?: string) =>
    request<{ id: number; status: RequestStatus }>("PUT", `/api/answer-requests/${id}`, { status, note }),
  listExams: () => request<ExamSummary[]>("GET", "/api/exams"),
  createExam: (spec: ExamSpec) => request<ExamDetail>("POST", "/api/exams", spec),
  getExam: (id: number) => request<ExamDetail>("GET", `/api/exams/${id}`),
  rebuildExam: (id: number) => request<ExamDetail>("POST", `/api/exams/${id}/rebuild`),
  deleteExam: (id: number) => request<void>("DELETE", `/api/exams/${id}`),
  startAttempt: (body: { exam_id?: number; variant?: string; timed?: boolean; quick?: QuickSpec; retry_of?: number }) =>
    request<AttemptDetail>("POST", "/api/attempts", body),
  listAttempts: (examId?: number, all = false) => {
    const qs = new URLSearchParams();
    if (examId) qs.set("exam_id", String(examId));
    if (all) qs.set("all", "true");
    return request<AttemptSummary[]>("GET", `/api/attempts?${qs}`);
  },
  attemptStats: () => request<PracticeStats>("GET", "/api/attempts/stats"),
  getAttempt: (id: number) => request<AttemptDetail>("GET", `/api/attempts/${id}`),
  saveAnswers: (id: number, answers: Record<string, Answer>) => request<void>("PUT", `/api/attempts/${id}/answers`, { answers }),
  submitAttempt: (id: number, answers: Record<string, Answer>) =>
    request<AttemptDetail>("POST", `/api/attempts/${id}/submit`, { answers }),
  genCurriculum: () => request<Curriculum>("GET", "/api/gen/curriculum"),
  genCoverage: (grade: string) =>
    request<{ grade: string; slug: string; topics: CoverageTopic[] }>("GET", `/api/gen/coverage?grade=${encodeURIComponent(grade)}`),
  figure: (code: string) => request<FigureResult>("POST", "/api/figures", { code }),
  genPrompt: (p: GenParams) => request<{ system: string; user: string; combined: string }>("POST", "/api/gen/prompt", p),
  genCheck: (params: GenParams, output: string) => request<GenItem[]>("POST", "/api/gen/check", { params, output }),
  genCreate: (params: GenParams, mode: "api" | "manual", output?: string) =>
    request<GenBatchDetail>("POST", "/api/gen/batches", { params, mode, output, ...withModel(mode) }),
  genBatches: () => request<GenBatch[]>("GET", "/api/gen/batches"),
  genPromptMulti: (rows: GenParams[]) =>
    request<{ system: string; user: string; combined: string }>("POST", "/api/gen/prompt/multi", { rows }),
  genCheckMulti: (rows: GenParams[], output: string) => request<GenMultiCheck>("POST", "/api/gen/check/multi", { rows, output }),
  genCreateMulti: (rows: GenParams[], mode: "api" | "manual", output?: string, group_id?: string) =>
    request<{ group_id: string; batches: GenBatch[] }>("POST", "/api/gen/batches/multi", { rows, mode, output, group_id, ...withModel(mode) }),
  variantPlan: (body: {
    tag?: string;
    levels?: Level[];
    types?: QType[];
    exam_id?: number;
    codes?: string[];
    q?: string;
    computational_only?: boolean;
  }) => request<VariantPlan>("POST", "/api/gen/variants/plan", body),
  variantPrompts: (body: VariantRun) =>
    request<{ parts: { codes: string[]; count: number; combined: string }[] }>("POST", "/api/gen/variants/prompts", body),
  variantCheck: (body: VariantRun, output: string) => request<GenItem[]>("POST", "/api/gen/variants/check", { ...body, output }),
  variantBatches: (body: VariantRun, mode: "api" | "manual", output?: string, group_id?: string) =>
    request<{ group_id: string; batches: GenBatch[] }>("POST", "/api/gen/variants/batches", { ...body, mode, output, group_id, ...withModel(mode) }),
  genBatch: (id: number) => request<GenBatchDetail>("GET", `/api/gen/batches/${id}`),
  genRetry: (id: number) => request<GenBatchDetail>("POST", `/api/gen/batches/${id}/retry`),
  backupInfo: () => request<BackupInfo>("GET", "/api/backup/info"),
  backupSave: (files: boolean) => request<{ name: string }>("POST", `/api/backup/save?files=${files}`),
  backupDelete: (name: string) => request<void>("DELETE", `/api/backup/stored/${encodeURIComponent(name)}`),
  // Truyền file .zip tải lên, hoặc tên một bản trong thư mục sao lưu trên máy chủ
  backupInspect: (src: File | string) =>
    typeof src === "string"
      ? request<BackupSummary>("POST", `/api/backup/inspect?name=${encodeURIComponent(src)}`)
      : request<BackupSummary>("POST", "/api/backup/inspect", src),
  backupRestore: (src: File | string) =>
    typeof src === "string"
      ? request<BackupSummary & { safety_backup: string | null; relogin: boolean }>(
          "POST",
          `/api/backup/restore?name=${encodeURIComponent(src)}`,
        )
      : request<BackupSummary & { safety_backup: string | null; relogin: boolean }>("POST", "/api/backup/restore", src),
  deleteAttempt: (id: number) => request<void>("DELETE", `/api/attempts/${id}`),
  overview: () => request<Overview>("GET", "/api/overview"),
  theoryTopics: () =>
    request<{
      grades: { ten: string; slug: string; bac: string; mon: string; topics: TheoryTopicSummary[] }[];
      kinds: Record<TheoryKind, string>;
    }>("GET", "/api/theory/topics"),
  theoryTopic: (path: string) => request<TheoryTopic>("GET", `/api/theory/topic?path=${encodeURIComponent(path)}`),
  theoryParse: (source: string, path?: string) => request<TheoryParsed>("POST", "/api/theory/parse", { source, path }),
  theorySave: (path: string, source: string, approve = false) =>
    request<TheoryTopic & TheorySaveResult>("PUT", "/api/theory/topic", { path, source, approve }),
  theoryApprove: (path: string) => request<{ approved: number }>("POST", "/api/theory/topic/approve", { path }),
  theoryLog: (id: number) => request<{ id: number; path: string; before: string }>("GET", `/api/theory/logs/${id}`),
  theoryImportPreview: (source: string, path?: string) =>
    request<TheoryParsed>("POST", "/api/theory/import/preview", { source, path }),
  theoryImportCommit: (body: {
    source: string;
    path?: string;
    filename?: string;
    mode: "append" | "replace";
    approve: boolean;
    only?: string[];
  }) => request<{ topics: ({ path: string; ten: string } & TheorySaveResult)[] }>("POST", "/api/theory/import/commit", body),
  theoryGenPrompt: (body: Omit<TheoryGenIn, "mode">) =>
    request<{ params: TheoryGenBatch["params"]; combined: string }>("POST", "/api/theory/gen/prompt", { ...body, mode: "manual" }),
  theoryGen: (body: TheoryGenIn) => request<TheoryGenBatch[]>("POST", "/api/theory/gen", { ...body, ...withModel(body.mode) }),
  theoryGenList: (path?: string) =>
    request<{ api: boolean; model: string; models: AiModel[]; batches: TheoryGenBatch[] }>(
      "GET",
      `/api/theory/gen${path ? `?path=${encodeURIComponent(path)}` : ""}`,
    ),
  theoryGenRetry: (id: number) => request<unknown>("POST", `/api/gen/batches/${id}/retry`),
  topicDocs: () => request<TopicDocSummary[]>("GET", "/api/topic-docs"),
  topicDoc: (id: number) => request<TopicDocDetail>("GET", `/api/topic-docs/${id}`),
  topicDocAvailability: (cfg: TopicDocConfig) => request<TopicDocAvailability[]>("POST", "/api/topic-docs/availability", cfg),
  createTopicDoc: (cfg: TopicDocConfig & { folder_id?: number | null }) => request<TopicDocDetail>("POST", "/api/topic-docs", cfg),
  folders: (kind: FolderKind, mon: string) =>
    request<FolderRow[]>("GET", `/api/folders?kind=${kind}&mon=${encodeURIComponent(mon)}`),
  createFolder: (body: { kind: FolderKind; mon: string; name: string; parent_id?: number | null }) =>
    request<{ id: number; name: string; parent_id: number | null }>("POST", "/api/folders", body),
  updateFolder: (id: number, body: { name?: string; parent_id?: number | null }) =>
    request<{ id: number; name: string; parent_id: number | null }>("PUT", `/api/folders/${id}`, body),
  deleteFolder: (id: number) => request<{ moved: number; subfolders: number }>("DELETE", `/api/folders/${id}`),
  quickFolders: (kind: FolderKind, mon: string) => request<{ created: string[] }>("POST", "/api/folders/quick", { kind, mon }),
  moveManyToFolder: (kind: FolderKind, ids: number[], folder_id: number | null) =>
    request<{ moved: number; folder_id: number | null }>("PUT", "/api/folders/items", { kind, ids, folder_id }),
  moveToFolder: (kind: FolderKind, id: number, folder_id: number | null) =>
    request<{ id: number; folder_id: number | null }>(
      "PUT",
      kind === "de" ? `/api/exams/${id}/folder` : `/api/topic-docs/${id}/folder`,
      { folder_id },
    ),
  refreshTopicDoc: (id: number, reselect: boolean) =>
    request<TopicDocDetail>("POST", `/api/topic-docs/${id}/refresh?reselect=${reselect}`),
  setTopicDocSpace: (id: number, size: SpaceSize | null) => request<TopicDocDetail>("PUT", `/api/topic-docs/${id}/chua`, { size }),
  deleteTopicDoc: (id: number) => request<void>("DELETE", `/api/topic-docs/${id}`),
};

export interface LegacyClassPlan {
  legacy_id: string;
  name: string;
  rate: number;
  color: string;
  sessions: number;
  off_days: number;
  first: string | null;
  last: string | null;
  amount: number;
  paid_sessions: number;
  paid_amount: number;
  exists: boolean;
}

export interface LegacyImportResult {
  classes?: LegacyClassPlan[];
  created?: { id: number; name: string; sessions: number; invoices: number }[];
  warnings: string[];
}
