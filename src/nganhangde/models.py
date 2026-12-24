"""Mô hình dữ liệu: câu hỏi, lựa chọn, cây thẻ, lý thuyết, đề, khung đề, mã đề, lượt luyện đề, tài khoản và lớp học."""

from __future__ import annotations

import enum
from datetime import date, datetime

from sqlalchemy import (
    JSON,
    Boolean,
    Date,
    DateTime,
    Enum,
    Float,
    ForeignKey,
    Integer,
    String,
    Text,
    UniqueConstraint,
    false,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship


class Base(DeclarativeBase):
    pass


class QuestionType(str, enum.Enum):
    MCQ = "mcq"  # trắc nghiệm 4 lựa chọn
    TRUE_FALSE = "tf"  # đúng/sai 4 ý
    SHORT = "short"  # trả lời ngắn
    ESSAY = "essay"  # tự luận


class Level(str, enum.Enum):
    NB = "NB"  # nhận biết
    TH = "TH"  # thông hiểu
    VD = "VD"  # vận dụng
    VDC = "VDC"  # vận dụng cao


LEVEL_NAMES = {
    Level.NB: "Nhận biết",
    Level.TH: "Thông hiểu",
    Level.VD: "Vận dụng",
    Level.VDC: "Vận dụng cao",
}


class Status(str, enum.Enum):
    DRAFT = "draft"
    APPROVED = "approved"


class VariantGroup(Base):
    """Nhóm biến thể: các câu cùng dạng, cùng cách hỏi, chỉ khác số liệu. Mã nhóm cố định, không đổi
    khi câu gốc bị xoá hay chuyển nhóm."""

    __tablename__ = "variant_groups"

    id: Mapped[int] = mapped_column(primary_key=True)
    code: Mapped[str] = mapped_column(String(32), unique=True, index=True)
    origin_code: Mapped[str | None] = mapped_column(String(64))  # câu gốc của nhóm
    label: Mapped[str | None] = mapped_column(Text)  # mô tả dạng bài, ví dụ "Độ dài vectơ từ toạ độ"
    tag_id: Mapped[int | None] = mapped_column(ForeignKey("taxonomy_nodes.id", ondelete="SET NULL"))
    level: Mapped[Level | None] = mapped_column(Enum(Level))
    type: Mapped[QuestionType | None] = mapped_column(Enum(QuestionType))
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.now)


class Passage(Base):
    """Đoạn văn dùng chung cho nhiều câu (đọc hiểu, điền từ vào đoạn văn). Các câu của đoạn có
    `Question.passage_code` trỏ tới mã đoạn (D-000001) và `passage_pos` là thứ tự câu trong đoạn (1, 2...);
    chỗ trống \\cho{k} trong đoạn ứng với câu thứ k."""

    __tablename__ = "passages"

    id: Mapped[int] = mapped_column(primary_key=True)
    code: Mapped[str] = mapped_column(String(32), unique=True, index=True)
    instruction: Mapped[str] = mapped_column(Text, default="")  # dòng hướng dẫn, ví dụ "Read the following..."
    content: Mapped[str] = mapped_column(Text)  # nội dung đoạn văn (LaTeX), có các chỗ trống \cho{k}
    content_hash: Mapped[str] = mapped_column(String(64), index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.now)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.now, onupdate=datetime.now)


class TaxonomyNode(Base):
    """Một nút trong cây thẻ: lớp > chủ đề > dạng bài."""

    __tablename__ = "taxonomy_nodes"
    __table_args__ = (UniqueConstraint("parent_id", "slug"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    parent_id: Mapped[int | None] = mapped_column(ForeignKey("taxonomy_nodes.id"))
    slug: Mapped[str] = mapped_column(String(100))
    name: Mapped[str] = mapped_column(String(200))
    # Đường dẫn đầy đủ, ví dụ "lop12/vecto-khong-gian/tich-vo-huong"
    path: Mapped[str] = mapped_column(String(500), unique=True, index=True)

    parent: Mapped[TaxonomyNode | None] = relationship(remote_side=[id], back_populates="children")
    children: Mapped[list[TaxonomyNode]] = relationship(back_populates="parent")


class QuestionTag(Base):
    __tablename__ = "question_tags"

    question_id: Mapped[int] = mapped_column(ForeignKey("questions.id"), primary_key=True)
    node_id: Mapped[int] = mapped_column(ForeignKey("taxonomy_nodes.id"), primary_key=True)


class Question(Base):
    __tablename__ = "questions"

    id: Mapped[int] = mapped_column(primary_key=True)
    code: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    type: Mapped[QuestionType] = mapped_column(Enum(QuestionType))
    level: Mapped[Level | None] = mapped_column(Enum(Level))
    stem_latex: Mapped[str] = mapped_column(Text)
    solution_latex: Mapped[str] = mapped_column(Text, default="")
    short_answer: Mapped[str | None] = mapped_column(String(200))
    source: Mapped[str | None] = mapped_column(String(300))
    ex_id: Mapped[str | None] = mapped_column(String(64))  # mã ID kiểu ex_test, ví dụ 0D1N1-1
    status: Mapped[Status] = mapped_column(Enum(Status), default=Status.APPROVED)
    version: Mapped[int] = mapped_column(Integer, default=1)
    content_hash: Mapped[str] = mapped_column(String(64), index=True)
    # nhóm biến thể: các câu cùng dạng, chỉ khác số liệu; giá trị là `VariantGroup.code` (ví dụ N-000012)
    variant_group: Mapped[str | None] = mapped_column(String(64), index=True)
    # câu tham số: các dòng khai báo % @thamso / @dieukien / @tinh; đề, phương án, lời giải có chỗ {{...}}
    params: Mapped[str | None] = mapped_column(Text)
    # cảnh báo lúc sinh bằng AI (hình lỗi, đáp án tính lại không khớp); xoá khi câu được sửa
    check_note: Mapped[str | None] = mapped_column(Text)
    # đoạn văn dùng chung (Passage.code, ví dụ D-000012) và thứ tự câu trong đoạn (1, 2...)
    passage_code: Mapped[str | None] = mapped_column(String(32), index=True)
    passage_pos: Mapped[int | None] = mapped_column(Integer)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.now)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.now, onupdate=datetime.now)

    choices: Mapped[list[Choice]] = relationship(
        back_populates="question", order_by="Choice.position", cascade="all, delete-orphan"
    )
    tags: Mapped[list[TaxonomyNode]] = relationship(secondary="question_tags")
    passage: Mapped[Passage | None] = relationship(
        primaryjoin="foreign(Question.passage_code) == Passage.code", viewonly=True
    )


class Choice(Base):
    """Một lựa chọn (MCQ) hoặc một mệnh đề (đúng/sai)."""

    __tablename__ = "choices"

    id: Mapped[int] = mapped_column(primary_key=True)
    question_id: Mapped[int] = mapped_column(ForeignKey("questions.id"))
    position: Mapped[int] = mapped_column(Integer)  # thứ tự gốc, từ 0
    content_latex: Mapped[str] = mapped_column(Text)
    is_correct: Mapped[bool] = mapped_column(Boolean, default=False)
    pinned: Mapped[bool] = mapped_column(Boolean, default=False)

    question: Mapped[Question] = relationship(back_populates="choices")


class Exam(Base):
    __tablename__ = "exams"

    id: Mapped[int] = mapped_column(primary_key=True)
    title: Mapped[str] = mapped_column(String(300))
    exam_date: Mapped[str | None] = mapped_column(String(20))
    duration: Mapped[int | None] = mapped_column(Integer)  # phút
    config: Mapped[dict] = mapped_column(JSON, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.now)
    # học viên chỉ thấy và làm được đề đã mở
    published: Mapped[bool] = mapped_column(Boolean, default=False, server_default=false())
    # mỗi lượt làm, câu có nhóm biến thể được đổi sang biến thể người làm chưa gặp
    vary: Mapped[bool] = mapped_column(Boolean, default=True, server_default=false())
    # thư mục trong kho đề (Folder kind="de"); trống là "Chưa phân loại"
    folder_id: Mapped[int | None] = mapped_column(Integer, index=True)

    items: Mapped[list[ExamItem]] = relationship(
        back_populates="exam", order_by="ExamItem.position", cascade="all, delete-orphan"
    )
    variants: Mapped[list[ExamVariant]] = relationship(
        back_populates="exam", order_by="ExamVariant.code", cascade="all, delete-orphan"
    )
    builds: Mapped[list[Build]] = relationship(
        back_populates="exam", order_by="Build.id", cascade="all, delete-orphan"
    )


class ExamTemplate(Base):
    """Khung đề dùng lại khi ghép đề: các phần, loại câu, điểm và ma trận thẻ × mức độ × số câu.
    `config` cùng dạng với phần gửi lên khi tạo đề (duration, variants, sections[].pick),
    không gồm câu chọn tay vì đó là câu của riêng từng đề."""

    __tablename__ = "exam_templates"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(200), unique=True)
    description: Mapped[str] = mapped_column(Text, default="")
    config: Mapped[dict] = mapped_column(JSON, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.now)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.now, onupdate=datetime.now)


class ExamItem(Base):
    __tablename__ = "exam_items"

    id: Mapped[int] = mapped_column(primary_key=True)
    exam_id: Mapped[int] = mapped_column(ForeignKey("exams.id"))
    question_id: Mapped[int] = mapped_column(ForeignKey("questions.id"))
    section: Mapped[int] = mapped_column(Integer)
    position: Mapped[int] = mapped_column(Integer)
    points: Mapped[float | None] = mapped_column(Float)

    exam: Mapped[Exam] = relationship(back_populates="items")
    question: Mapped[Question] = relationship()


class ExamVariant(Base):
    """Một mã đề. `data` lưu bản chụp nội dung đã hoán vị, nên sửa câu hỏi
    trong ngân hàng không làm đổi đề đã phát."""

    __tablename__ = "exam_variants"
    __table_args__ = (UniqueConstraint("exam_id", "code"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    exam_id: Mapped[int] = mapped_column(ForeignKey("exams.id"))
    code: Mapped[str] = mapped_column(String(20))
    seed: Mapped[str] = mapped_column(String(100))
    data: Mapped[dict] = mapped_column(JSON)
    answer_key: Mapped[dict] = mapped_column(JSON)

    exam: Mapped[Exam] = relationship(back_populates="variants")


class BuildStatus(str, enum.Enum):
    PENDING = "pending"
    RUNNING = "running"
    DONE = "done"
    FAILED = "failed"


class Build(Base):
    """Một file PDF cần biên dịch của một đề (đề / lời giải của từng mã đề, bảng đáp án).
    Bảng này cũng là hàng đợi cho worker biên dịch."""

    __tablename__ = "builds"

    id: Mapped[int] = mapped_column(primary_key=True)
    exam_id: Mapped[int] = mapped_column(ForeignKey("exams.id"), index=True)
    name: Mapped[str] = mapped_column(String(100))  # ví dụ "de-101"
    kind: Mapped[str] = mapped_column(String(20))  # de | loigiai | chua (bản chữa đề) | dapan
    variant_code: Mapped[str | None] = mapped_column(String(20))
    status: Mapped[BuildStatus] = mapped_column(Enum(BuildStatus), default=BuildStatus.PENDING, index=True)
    tex: Mapped[str] = mapped_column(Text)
    tex_hash: Mapped[str] = mapped_column(String(64), index=True)
    pdf_path: Mapped[str | None] = mapped_column(String(500))
    cached: Mapped[bool] = mapped_column(Boolean, default=False)
    error: Mapped[str | None] = mapped_column(Text)
    error_question: Mapped[str | None] = mapped_column(String(64))
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.now)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime)

    exam: Mapped[Exam] = relationship(back_populates="builds")


class Attempt(Base):
    """Một lượt luyện đề: làm một mã đề trong kho đề, hoặc luyện nhanh câu lấy từ ngân hàng.
    `data` là bản chụp đề (cùng dạng ExamVariant.data, có đáp án), nên xoá đề hay sửa câu
    hỏi không làm đổi lượt đã làm."""

    __tablename__ = "attempts"

    id: Mapped[int] = mapped_column(primary_key=True)
    exam_id: Mapped[int | None] = mapped_column(ForeignKey("exams.id"), index=True)
    kind: Mapped[str] = mapped_column(String(20))  # exam | quick
    user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"), index=True)
    title: Mapped[str] = mapped_column(String(300))
    variant_code: Mapped[str | None] = mapped_column(String(20))
    data: Mapped[dict] = mapped_column(JSON)
    answers: Mapped[dict] = mapped_column(JSON, default=dict)  # "phần.câu" -> câu trả lời
    duration: Mapped[int | None] = mapped_column(Integer)  # phút, None = không giới hạn
    started_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.now)
    submitted_at: Mapped[datetime | None] = mapped_column(DateTime)
    score: Mapped[float | None] = mapped_column(Float)
    max_score: Mapped[float | None] = mapped_column(Float)

    items: Mapped[list[AttemptItem]] = relationship(
        back_populates="attempt", order_by="AttemptItem.id", cascade="all, delete-orphan"
    )


class AttemptItem(Base):
    """Kết quả chấm một câu trong lượt luyện; dùng để thống kê theo chủ đề và mức độ."""

    __tablename__ = "attempt_items"

    id: Mapped[int] = mapped_column(primary_key=True)
    attempt_id: Mapped[int] = mapped_column(ForeignKey("attempts.id"), index=True)
    section: Mapped[int] = mapped_column(Integer)
    position: Mapped[int] = mapped_column(Integer)
    question_code: Mapped[str] = mapped_column(String(64), index=True)
    type: Mapped[str] = mapped_column(String(10))
    level: Mapped[str | None] = mapped_column(String(10))
    tags: Mapped[list] = mapped_column(JSON, default=list)  # đường dẫn thẻ của câu lúc nộp
    points: Mapped[float] = mapped_column(Float, default=0)
    max_points: Mapped[float] = mapped_column(Float, default=0)
    correct: Mapped[bool | None] = mapped_column(Boolean)  # None: tự luận, không chấm

    attempt: Mapped[Attempt] = relationship(back_populates="items")


class GenerationBatch(Base):
    """Một lần sinh câu hỏi bằng AI. `mode`: "api" (máy chủ gọi Claude) hoặc "manual"
    (người dùng chép prompt sang Claude rồi dán kết quả lại). Câu sinh ra vào ngân hàng ở
    trạng thái nháp, nguồn "AI #<id>". Bảng này cũng là hàng đợi cho worker sinh câu."""

    __tablename__ = "generation_batches"

    id: Mapped[int] = mapped_column(primary_key=True)
    mode: Mapped[str] = mapped_column(String(10))
    status: Mapped[BuildStatus] = mapped_column(Enum(BuildStatus), default=BuildStatus.PENDING, index=True)
    params: Mapped[dict] = mapped_column(JSON)  # lớp, chủ đề, dạng, mức độ, loại câu, số câu, ghi chú
    system_prompt: Mapped[str] = mapped_column(Text)
    user_prompt: Mapped[str] = mapped_column(Text)
    model: Mapped[str | None] = mapped_column(String(100))
    output: Mapped[str | None] = mapped_column(Text)
    items: Mapped[list] = mapped_column(JSON, default=list)  # kết quả kiểm tra từng câu
    usage: Mapped[dict | None] = mapped_column(JSON)
    error: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.now)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime)
    # người tạo lần sinh (như nhật ký sửa câu: giữ tên kể cả khi tài khoản bị xoá)
    user_id: Mapped[int | None] = mapped_column(Integer)
    username: Mapped[str | None] = mapped_column(String(100))
    group_id: Mapped[str | None] = mapped_column(String(32), index=True)  # mã đợt khi sinh nhiều ô một lần
    kind: Mapped[str | None] = mapped_column(String(20))  # "theory": Claude soạn lý thuyết; trống: sinh câu hỏi

    @property
    def source(self) -> str:
        return f"AI #{self.id}"


class Role(str, enum.Enum):
    ADMIN = "admin"  # toàn quyền
    EDITOR = "editor"  # soạn đề: soạn, import, ghép đề; không xoá, không duyệt câu, không cài đặt
    STUDENT = "student"  # học viên: chỉ làm các đề đã mở


ROLE_NAMES = {Role.ADMIN: "Admin", Role.EDITOR: "Soạn đề", Role.STUDENT: "Học viên"}


class User(Base):
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(primary_key=True)
    username: Mapped[str] = mapped_column(String(64), unique=True)
    display_name: Mapped[str] = mapped_column(String(200))
    role: Mapped[Role] = mapped_column(Enum(Role))
    password_hash: Mapped[str] = mapped_column(String(300))
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.now)
    last_login: Mapped[datetime | None] = mapped_column(DateTime)
    failed_logins: Mapped[int] = mapped_column(Integer, default=0)
    locked_until: Mapped[datetime | None] = mapped_column(DateTime)


class UserSession(Base):
    """Phiên đăng nhập; cookie giữ mã ngẫu nhiên, bảng chỉ lưu băm của mã. Không đưa vào sao lưu."""

    __tablename__ = "user_sessions"

    token_hash: Mapped[str] = mapped_column(String(64), primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.now)
    expires_at: Mapped[datetime] = mapped_column(DateTime)


class QuestionLog(Base):
    """Nhật ký thay đổi câu hỏi: ai làm gì, lúc nào, kèm nội dung câu trước khi sửa.
    Giữ theo mã câu (không khoá ngoại) để vẫn còn sau khi xoá câu hay xoá tài khoản."""

    __tablename__ = "question_logs"

    id: Mapped[int] = mapped_column(primary_key=True)
    code: Mapped[str] = mapped_column(String(64), index=True)
    user_id: Mapped[int | None] = mapped_column(Integer)
    username: Mapped[str | None] = mapped_column(String(64))
    action: Mapped[str] = mapped_column(String(20))  # tao | sua | duyet | bo-duyet | xoa | import | hang-loat | the
    detail: Mapped[str | None] = mapped_column(String(500))
    before: Mapped[str | None] = mapped_column(Text)  # câu ở định dạng soạn trước khi sửa
    at: Mapped[datetime] = mapped_column(DateTime, default=datetime.now, index=True)


class AnswerRequest(Base):
    """Học viên xin tải PDF đáp án / lời giải của một đề; admin đồng ý thì tải được."""

    __tablename__ = "answer_requests"
    __table_args__ = (UniqueConstraint("user_id", "exam_id"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    exam_id: Mapped[int] = mapped_column(ForeignKey("exams.id"), index=True)
    status: Mapped[str] = mapped_column(String(10), default="pending")  # pending | approved | rejected
    note: Mapped[str | None] = mapped_column(String(500))
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.now)
    decided_at: Mapped[datetime | None] = mapped_column(DateTime)
    decided_by: Mapped[str | None] = mapped_column(String(64))


class TheoryBlock(Base):
    """Một khối lý thuyết (định nghĩa, định lý, công thức, phương pháp, ví dụ, lưu ý, đoạn văn) của một chủ đề
    trong khung chương trình, có thể gắn với một dạng bài. Các khối của chủ đề xếp theo `position`."""

    __tablename__ = "theory_blocks"

    id: Mapped[int] = mapped_column(primary_key=True)
    code: Mapped[str] = mapped_column(String(32), unique=True, index=True)  # L-000001
    topic_path: Mapped[str] = mapped_column(String(500), index=True)  # đường dẫn slug của chủ đề
    dang: Mapped[str | None] = mapped_column(String(300))  # tên dạng bài trong khung, trống = kiến thức chung
    kind: Mapped[str] = mapped_column(String(20))
    title: Mapped[str | None] = mapped_column(Text)
    content: Mapped[str] = mapped_column(Text, default="")
    ref_code: Mapped[str | None] = mapped_column(String(64))  # ví dụ lấy từ câu hỏi trong ngân hàng
    position: Mapped[int] = mapped_column(Integer, default=0)
    status: Mapped[Status] = mapped_column(Enum(Status), default=Status.DRAFT)
    source: Mapped[str | None] = mapped_column(String(300))  # tay | tên file import | AI #n
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.now)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.now, onupdate=datetime.now)
    updated_by: Mapped[str | None] = mapped_column(String(64))


class TheoryLog(Base):
    """Nhật ký sửa lý thuyết theo chủ đề, kèm toàn bộ bài trước khi sửa để xem lại hoặc khôi phục."""

    __tablename__ = "theory_logs"

    id: Mapped[int] = mapped_column(primary_key=True)
    topic_path: Mapped[str] = mapped_column(String(500), index=True)
    username: Mapped[str | None] = mapped_column(String(64))
    action: Mapped[str] = mapped_column(String(20))  # sua | duyet | import
    detail: Mapped[str | None] = mapped_column(String(500))
    before: Mapped[str | None] = mapped_column(Text)
    at: Mapped[datetime] = mapped_column(DateTime, default=datetime.now, index=True)


class TopicDoc(Base):
    """Chuyên đề: lý thuyết đã duyệt và bài tập tự luyện chọn từ ngân hàng theo chủ đề / dạng bài, đáp án và
    lời giải ở cuối quyển. `config` là lựa chọn của người soạn, `data` là nội dung lúc tạo (không đổi khi câu
    hay lý thuyết được sửa sau đó, trừ khi bấm cập nhật). Một file PDF, biên dịch nền như đề thi."""

    __tablename__ = "topic_docs"

    id: Mapped[int] = mapped_column(primary_key=True)
    title: Mapped[str] = mapped_column(String(300))
    config: Mapped[dict] = mapped_column(JSON, default=dict)
    data: Mapped[dict] = mapped_column(JSON, default=dict)
    username: Mapped[str | None] = mapped_column(String(64))
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.now)
    status: Mapped[BuildStatus] = mapped_column(Enum(BuildStatus), default=BuildStatus.PENDING, index=True)
    tex: Mapped[str] = mapped_column(Text, default="")
    pdf_path: Mapped[str | None] = mapped_column(String(500))
    error: Mapped[str | None] = mapped_column(Text)
    error_question: Mapped[str | None] = mapped_column(String(64))
    finished_at: Mapped[datetime | None] = mapped_column(DateTime)
    # thư mục trong danh sách chuyên đề (Folder kind="chuyende"); trống là "Chưa phân loại"
    folder_id: Mapped[int | None] = mapped_column(Integer, index=True)


class Folder(Base):
    """Thư mục do người soạn tự tạo để xếp đề thi (kind="de") hoặc chuyên đề (kind="chuyende"), riêng từng
    môn, lồng nhiều cấp (parent_id). Mỗi đề / chuyên đề nằm trong tối đa một thư mục."""

    __tablename__ = "folders"

    id: Mapped[int] = mapped_column(primary_key=True)
    kind: Mapped[str] = mapped_column(String(16), index=True)
    mon: Mapped[str] = mapped_column(String(32), index=True)
    parent_id: Mapped[int | None] = mapped_column(Integer, index=True)  # không khoá ngoại: dễ chuyển / khôi phục
    name: Mapped[str] = mapped_column(String(200))
    position: Mapped[int] = mapped_column(Integer, default=0)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.now)


class Setting(Base):
    """Cài đặt chung dạng khoá -> giá trị JSON."""

    __tablename__ = "settings"

    key: Mapped[str] = mapped_column(String(64), primary_key=True)
    value: Mapped[dict | list | str | int | bool | None] = mapped_column(JSON)


class AiConfig(Base):
    """Khoá API và danh sách mô hình AI nhập ở trang Cài đặt (ưu tiên hơn biến môi trường).
    Không đưa vào bản sao lưu, khôi phục không xoá."""

    __tablename__ = "ai_config"

    name: Mapped[str] = mapped_column(String(64), primary_key=True)
    value: Mapped[str] = mapped_column(Text)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.now, onupdate=datetime.now)


# ---------- Lớp học: lịch, học viên, điểm danh ----------


class ClassRoom(Base):
    """Một lớp học. Lịch cố định hằng tuần (`schedule`: [{"wd": 0..6 (0 = thứ Hai), "start": "18:00", "end": "19:30"}])
    tự sinh các buổi học từ `start_date` đến `end_date` (trống: kéo dài dần theo lịch xem tới)."""

    __tablename__ = "classes"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(200))
    mon: Mapped[str | None] = mapped_column(String(32))
    color: Mapped[str] = mapped_column(String(16), default="#1f5fbf")
    schedule: Mapped[list] = mapped_column(JSON, default=list)
    start_date: Mapped[date] = mapped_column(Date)
    end_date: Mapped[date | None] = mapped_column(Date)
    # học phí: "buoi" (giá mỗi buổi) hoặc "thang" (trọn gói mỗi tháng); giá theo thời gian ở class_prices
    fee_mode: Mapped[str] = mapped_column(String(8), default="buoi")
    absent_charge: Mapped[bool] = mapped_column(Boolean, default=True)  # vắng không phép vẫn tính tiền
    note: Mapped[str | None] = mapped_column(Text)
    archived: Mapped[bool] = mapped_column(Boolean, default=False)
    generated_until: Mapped[date | None] = mapped_column(Date)  # đã sinh buổi theo lịch cố định tới ngày này
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.now)


class ClassPrice(Base):
    """Học phí của lớp áp dụng từ một ngày; buổi học tính theo mức giá gần nhất trước hoặc đúng ngày đó."""

    __tablename__ = "class_prices"

    id: Mapped[int] = mapped_column(primary_key=True)
    class_id: Mapped[int] = mapped_column(Integer, index=True)
    from_date: Mapped[date] = mapped_column(Date)
    price: Mapped[int] = mapped_column(Integer)


class Student(Base):
    """Học viên của các lớp (không bắt buộc có tài khoản đăng nhập; `user_id` liên kết tài khoản Học viên)."""

    __tablename__ = "students"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(200))
    phone: Mapped[str | None] = mapped_column(String(40))
    parent_name: Mapped[str | None] = mapped_column(String(200))
    parent_phone: Mapped[str | None] = mapped_column(String(40))
    note: Mapped[str | None] = mapped_column(Text)
    user_id: Mapped[int | None] = mapped_column(Integer, index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.now)


class ClassMember(Base):
    """Học viên trong lớp từ ngày `joined` đến `left_on` (trống: vẫn đang học)."""

    __tablename__ = "class_members"
    __table_args__ = (UniqueConstraint("class_id", "student_id"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    class_id: Mapped[int] = mapped_column(Integer, index=True)
    student_id: Mapped[int] = mapped_column(Integer, index=True)
    joined: Mapped[date] = mapped_column(Date)
    left_on: Mapped[date | None] = mapped_column(Date)


class ClassSession(Base):
    """Một buổi học. Buổi sinh từ lịch cố định giữ `slot_date`/`slot_start` gốc để không sinh lại khi dời buổi;
    buổi học bù thêm tay có `slot_date` trống."""

    __tablename__ = "class_sessions"

    id: Mapped[int] = mapped_column(primary_key=True)
    class_id: Mapped[int] = mapped_column(Integer, index=True)
    day: Mapped[date] = mapped_column(Date, index=True)
    time_start: Mapped[str] = mapped_column(String(5))
    time_end: Mapped[str] = mapped_column(String(5))
    slot_date: Mapped[date | None] = mapped_column(Date)
    slot_start: Mapped[str | None] = mapped_column(String(5))
    cancelled: Mapped[bool] = mapped_column(Boolean, default=False)
    cancel_reason: Mapped[str | None] = mapped_column(String(300))
    note: Mapped[str | None] = mapped_column(Text)  # nội dung buổi học
    homework: Mapped[str | None] = mapped_column(Text)  # bài tập về nhà (chữ; đợt sau gắn đề trong kho)
    exam_id: Mapped[int | None] = mapped_column(Integer)  # đề trong kho làm bài tập về nhà (tự mở cho học viên của lớp)
    topic_doc_id: Mapped[int | None] = mapped_column(Integer)  # chuyên đề gắn vào buổi (học viên của lớp xem được PDF)
    # nhiều đề / chuyên đề mỗi buổi; trống thì dùng exam_id / topic_doc_id cũ (exam_id giữ phần tử đầu)
    exam_ids: Mapped[list | None] = mapped_column(JSON)
    topic_doc_ids: Mapped[list | None] = mapped_column(JSON)
    due_date: Mapped[date | None] = mapped_column(Date)  # hạn làm đề bài tập về nhà
    updated_by: Mapped[str | None] = mapped_column(String(64))
    updated_at: Mapped[datetime | None] = mapped_column(DateTime)


class Attendance(Base):
    """Điểm danh: "co" (có mặt), "phep" (nghỉ có phép), "vang" (vắng không phép)."""

    __tablename__ = "attendance"

    session_id: Mapped[int] = mapped_column(Integer, primary_key=True)
    student_id: Mapped[int] = mapped_column(Integer, primary_key=True)
    status: Mapped[str] = mapped_column(String(8))
    note: Mapped[str | None] = mapped_column(String(300))


# ---------- Lớp học: thu tiền ----------


class Invoice(Base):
    """Phiếu thu học phí của một học viên trong một lớp, gồm các dòng (buổi học hoặc tháng trọn gói)."""

    __tablename__ = "invoices"

    id: Mapped[int] = mapped_column(primary_key=True)
    class_id: Mapped[int] = mapped_column(Integer, index=True)
    student_id: Mapped[int] = mapped_column(Integer, index=True)
    from_date: Mapped[date] = mapped_column(Date)
    to_date: Mapped[date] = mapped_column(Date)
    amount: Mapped[int] = mapped_column(Integer)  # tổng các dòng, trước giảm trừ
    discount: Mapped[int] = mapped_column(Integer, default=0)
    note: Mapped[str | None] = mapped_column(Text)
    created_by: Mapped[str | None] = mapped_column(String(64))
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.now)


class InvoiceItem(Base):
    """Một dòng phiếu thu: một buổi học (`session_id`) hoặc một tháng trọn gói (`month` dạng YYYY-MM) của một học viên.
    Mỗi buổi / tháng của một học viên chỉ nằm trong một phiếu nên không thu trùng."""

    __tablename__ = "invoice_items"
    __table_args__ = (
        UniqueConstraint("session_id", "student_id"),
        UniqueConstraint("class_id", "month", "student_id"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    invoice_id: Mapped[int] = mapped_column(Integer, index=True)
    class_id: Mapped[int] = mapped_column(Integer, index=True)
    student_id: Mapped[int] = mapped_column(Integer, index=True)
    session_id: Mapped[int | None] = mapped_column(Integer, index=True)
    month: Mapped[str | None] = mapped_column(String(7))
    day: Mapped[date] = mapped_column(Date)  # ngày buổi học, hoặc ngày 1 của tháng
    price: Mapped[int] = mapped_column(Integer)


class Payment(Base):
    """Một lần thu tiền cho phiếu (thu một lần hoặc nhiều lần)."""

    __tablename__ = "payments"

    id: Mapped[int] = mapped_column(primary_key=True)
    invoice_id: Mapped[int] = mapped_column(Integer, index=True)
    amount: Mapped[int] = mapped_column(Integer)
    paid_on: Mapped[date] = mapped_column(Date)
    method: Mapped[str] = mapped_column(String(32), default="Tiền mặt")
    note: Mapped[str | None] = mapped_column(String(300))
    created_by: Mapped[str | None] = mapped_column(String(64))
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.now)
