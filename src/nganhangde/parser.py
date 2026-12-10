"""Đọc câu hỏi soạn theo định dạng gói ex_test.

Mỗi câu nằm trong một khối ``\\begin{ex} ... \\end{ex}``:

    % @tags: Lớp 12 / Vectơ trong không gian / Tích vô hướng ; @level: TH ; @id: 2H3-001
    \\begin{ex}
      Nội dung câu hỏi.
      \\choice{A}{\\True B}{C}{D}
      \\loigiai{Lời giải.}
    \\end{ex}

- ``\\choice`` (4 nhóm): trắc nghiệm, ``\\True`` đánh dấu đáp án đúng.
- ``\\choiceTF`` (4 nhóm): đúng/sai, ``\\True`` đánh dấu mệnh đề đúng.
- ``\\shortans{...}``: trả lời ngắn.
- Chỉ có ``\\loigiai``: tự luận.
- ``\\Pin`` trong một lựa chọn: giữ cố định vị trí khi đảo.

Đoạn văn dùng chung (đọc hiểu, điền từ): các câu đặt trong ``\\begin{doanvan}[hướng dẫn] ... \\end{doanvan}``,
phần chữ trước câu đầu tiên là đoạn văn, ``\\cho{k}`` là chỗ trống ứng với câu thứ k của đoạn. Dòng chú thích
ngay trước ``\\begin{doanvan}`` (``% @doanvan: D-000001 ; @tags: ... ; @level: ...``) áp dụng cho mọi câu trong
đoạn; mỗi câu vẫn có dòng chú thích riêng (ghi đè).
"""

from __future__ import annotations

import hashlib
import re
import unicodedata
from dataclasses import dataclass, field

from .models import Level, QuestionType

BLOCK_RE = re.compile(r"\\begin\{ex\}(.*?)\\end\{ex\}", re.DOTALL)
PASSAGE_RE = re.compile(r"\\begin\{doanvan\}(.*?)\\end\{doanvan\}", re.DOTALL)
BLANK_RE = re.compile(r"\\cho\{\s*(\d*)\s*\}")
META_RE = re.compile(r"^\s*%\s*(@.*)$", re.MULTILINE)
EX_ID_RE = re.compile(r"%\s*\[\s*(\d[A-Z]\d[A-Z]\d(?:-\d+)?)\s*\]")
TRUE_RE = re.compile(r"\\True(?![A-Za-z])\s*")
PIN_RE = re.compile(r"\\Pin(?![A-Za-z])\s*")
LETTER_REF_RE = re.compile(r"(chọn|đáp án)\s*(\\textbf\{)?\s*[ABCD](?![A-Za-z])", re.IGNORECASE)

MACROS = {"choice": 4, "choiceTF": 4, "shortans": 1, "loigiai": 1}

LEVEL_ALIASES = {
    "nb": Level.NB, "nhận biết": Level.NB, "nhan biet": Level.NB,
    "th": Level.TH, "thông hiểu": Level.TH, "thong hieu": Level.TH,
    "vd": Level.VD, "vận dụng": Level.VD, "van dung": Level.VD,
    "vdc": Level.VDC, "vận dụng cao": Level.VDC, "van dung cao": Level.VDC,
}

# Quy ước phổ biến của mã ID ex_test: ký tự 1 là lớp (0/1/2 = 10/11/12),
# ký tự 4 là mức độ (N/H/V/C).
EX_ID_GRADE = {"0": "Lớp 10", "1": "Lớp 11", "2": "Lớp 12"}
EX_ID_LEVEL = {"N": Level.NB, "H": Level.TH, "V": Level.VD, "C": Level.VDC}


@dataclass
class ParsedChoice:
    content: str
    is_correct: bool = False
    pinned: bool = False


@dataclass
class ParsedPassage:
    """Đoạn văn dùng chung của một nhóm câu."""

    line: int
    content: str
    instruction: str = ""
    code: str | None = None  # mã đoạn đã có (D-000001), dùng khi sửa
    size: int = 0  # số câu trong đoạn
    saved_code: str | None = None  # mã sau khi lưu (các câu cùng đoạn dùng chung một bản ghi)

    def content_hash(self) -> str:
        return hashlib.sha256(normalize(self.content).encode()).hexdigest()

    def blanks(self) -> list[int]:
        return [int(m) for m in BLANK_RE.findall(self.content) if m]


@dataclass
class ParsedQuestion:
    line: int
    type: QuestionType
    stem: str
    choices: list[ParsedChoice] = field(default_factory=list)
    short_answer: str | None = None
    solution: str = ""
    code: str | None = None
    level: Level | None = None
    tags: list[list[str]] = field(default_factory=list)  # mỗi thẻ là một đường dẫn tên
    ex_id: str | None = None
    source: str | None = None
    params: str | None = None  # câu tham số: các dòng % @thamso / @dieukien / @tinh
    passage: ParsedPassage | None = None  # đoạn văn dùng chung (nếu câu nằm trong \\begin{doanvan})
    passage_pos: int | None = None  # thứ tự câu trong đoạn (1, 2...)
    errors: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return not self.errors

    def content_hash(self) -> str:
        parts = [normalize(self.stem)] + sorted(normalize(c.content) for c in self.choices)
        if self.params:
            parts.append(normalize(self.params))
        if self.passage is not None:
            # câu điền từ thường chỉ có phương án: phân biệt bằng đoạn văn và vị trí trong đoạn
            parts += [self.passage.content_hash(), str(self.passage_pos)]
        return hashlib.sha256("\x1f".join(parts).encode()).hexdigest()


def normalize(s: str) -> str:
    return re.sub(r"\s+", " ", s).strip()


def clean(s: str) -> str:
    """Bỏ khoảng trắng đầu/cuối mỗi dòng (LaTeX không phân biệt), giữ dòng trống ngăn đoạn."""
    return "\n".join(ln.strip() for ln in s.strip().splitlines())


def slugify(name: str) -> str:
    s = name.replace("đ", "d").replace("Đ", "D")
    s = unicodedata.normalize("NFD", s)
    s = "".join(ch for ch in s if not unicodedata.combining(ch))
    s = re.sub(r"[^A-Za-z0-9]+", "-", s).strip("-").lower()
    return s or "khac"


def strip_comments(s: str) -> str:
    """Bỏ chú thích LaTeX (``%`` đến hết dòng), giữ nguyên ``\\%``."""
    return re.sub(r"(?<!\\)%.*", "", s)


FIXED_ORDERS = (("true", "false", "not given"), ("yes", "no", "not given"))


def _plain(text: str) -> str:
    return re.sub(r"[^a-z ]", "", re.sub(r"\\[a-zA-Z]+", "", text).lower()).strip()


def fixed_order(choices) -> bool:
    """Ba phương án TRUE / FALSE / NOT GIVEN hoặc YES / NO / NOT GIVEN đúng thứ tự: giữ nguyên chỗ khi ra đề."""
    return tuple(_plain(c.content) for c in choices) in FIXED_ORDERS


def read_group(s: str, i: int) -> tuple[str, int]:
    """Đọc nhóm ``{...}`` bắt đầu từ vị trí i (bỏ qua khoảng trắng). Trả về (nội dung, vị trí sau ``}``)."""
    n = len(s)
    while i < n and s[i].isspace():
        i += 1
    if i >= n or s[i] != "{":
        raise ValueError("thiếu nhóm {...}")
    depth, start = 0, i + 1
    while i < n:
        ch = s[i]
        if ch == "\\":
            i += 2
            continue
        if ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
            if depth == 0:
                return s[start:i], i + 1
        i += 1
    raise ValueError("ngoặc { } không cân")


def skip_optional(s: str, i: int) -> int:
    """Bỏ qua tham số tuỳ chọn ``[...]`` nếu có."""
    j = i
    while j < len(s) and s[j].isspace():
        j += 1
    if j < len(s) and s[j] == "[":
        end = s.find("]", j)
        if end != -1:
            return end + 1
    return i


def find_top_macros(s: str) -> list[tuple[str, int, int]]:
    """Tìm các macro trong MACROS ở mức ngoặc 0. Trả về (tên, vị trí bắt đầu, vị trí sau tên)."""
    out, depth, i, n = [], 0, 0, len(s)
    while i < n:
        ch = s[i]
        if ch == "\\":
            m = re.match(r"\\([A-Za-z]+)", s[i:])
            if m:
                name = m.group(1)
                if depth == 0 and name in MACROS:
                    out.append((name, i, i + m.end()))
                i += m.end()
            else:
                i += 2
            continue
        if ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
        i += 1
    return out


def parse_meta(text: str) -> dict[str, str]:
    meta: dict[str, str] = {}
    for line in META_RE.findall(text):
        for part in line.split(";"):
            part = part.strip()
            m = re.match(r"@(\w+)\s*:\s*(.*)", part)
            if m:
                meta[m.group(1).lower()] = m.group(2).strip()
    return meta


def parse_level(value: str) -> Level | None:
    return LEVEL_ALIASES.get(value.strip().lower())


_KNOWN: list[str] | None = None


def _norm(s: str) -> str:
    return " ".join(s.replace(",", " , ").split()).lower()


def known_names() -> list[str]:
    """Tên trong khung chương trình (lớp, chương, chủ đề, dạng) đã chuẩn hoá; nhiều tên có dấu phẩy."""
    global _KNOWN
    if _KNOWN is None:
        try:
            from .aigen import load_curriculum

            names: set[str] = set()
            for g in load_curriculum():
                names.add(g["ten"])
                for t in g["chu_de"]:
                    names.update(t["names"])
                    names.update(t["dang"])
            _KNOWN = sorted(_norm(n) for n in names if n)
        except Exception:  # khung chương trình lỗi: chỉ dùng quy tắc chữ thường
            _KNOWN = []
    return _KNOWN


def split_tags(value: str) -> list[list[str]]:
    """Tách giá trị @tags thành các đường dẫn. Dấu phẩy ngăn các thẻ, nhưng tên chủ đề cũng có thể chứa dấu
    phẩy ("Độc lập tuyến tính, cơ sở và số chiều"): phần sau dấu phẩy được nối vào tên trước nếu ghép lại là
    (đầu của) một tên trong khung chương trình, hoặc bắt đầu bằng chữ thường."""
    paths: list[str] = []
    for tok in value.split(","):
        if paths and tok.strip():
            last = paths[-1].split("/")[-1].strip()
            head = tok.split("/")[0].strip()
            joined = _norm(f"{last}, {head}")
            if head[:1].islower() or any(n.startswith(joined) for n in known_names()):
                paths[-1] += "," + tok
                continue
        paths.append(tok)
    out = []
    for path in paths:
        names = merge_slashes([" ".join(p.split()) for p in path.split("/") if p.strip()])
        if names:
            out.append(names)
    return out


def merge_slashes(names: list[str]) -> list[str]:
    """Ghép lại tên có dấu "/" trong khung chương trình ("True / False / Not Given") bị tách thành nhiều tầng."""
    known = {n for n in known_names() if "/" in n}
    if not known:
        return names
    out: list[str] = []
    i = 0
    while i < len(names):
        for j in range(len(names), i + 1, -1):
            if _norm(" / ".join(names[i:j])) in known:
                out.append(" / ".join(names[i:j]))
                i = j
                break
        else:
            out.append(names[i])
            i += 1
    return out


def parse_block(raw: str, preamble: str, line: int, defaults: dict[str, str] | None = None,
                passage: ParsedPassage | None = None, pos: int | None = None) -> ParsedQuestion:
    meta = dict(defaults or {})
    meta.update(parse_meta(preamble))
    meta.update(parse_meta(raw))
    ex_id_match = EX_ID_RE.search(raw)
    body = strip_comments(raw)

    macros = find_top_macros(body)
    stem_end = macros[0][1] if macros else len(body)
    q = ParsedQuestion(line=line, type=QuestionType.ESSAY, stem=clean(body[:stem_end]), passage=passage,
                       passage_pos=pos)

    seen: set[str] = set()
    pos_after = stem_end
    for name, start, after in macros:
        if start < pos_after:
            continue  # nằm bên trong tham số của macro trước
        if name in seen:
            q.errors.append(f"\\{name} xuất hiện nhiều lần")
            continue
        seen.add(name)
        i = skip_optional(body, after)
        groups = []
        try:
            for k in range(MACROS[name]):
                if name == "choice" and k >= 3 and not body[i:].lstrip().startswith("{"):
                    break  # trắc nghiệm 3 phương án (True/False/Not Given, Yes/No/Not Given)
                g, i = read_group(body, i)
                groups.append(g)
        except ValueError as e:
            q.errors.append(f"\\{name}: {e}")
            pos_after = i
            continue
        pos_after = i
        if name in ("choice", "choiceTF"):
            q.type = QuestionType.MCQ if name == "choice" else QuestionType.TRUE_FALSE
            for g in groups:
                correct = bool(TRUE_RE.search(g))
                pinned = bool(PIN_RE.search(g))
                content = clean(PIN_RE.sub("", TRUE_RE.sub("", g)))
                q.choices.append(ParsedChoice(content, correct, pinned))
            if name == "choice" and fixed_order(q.choices):
                for c in q.choices:
                    c.pinned = True
        elif name == "shortans":
            q.type = QuestionType.SHORT
            q.short_answer = groups[0].strip()
        elif name == "loigiai":
            q.solution = clean(groups[0])

    if "choice" in seen and "choiceTF" in seen:
        q.errors.append("không thể vừa có \\choice vừa có \\choiceTF")

    # Siêu dữ liệu
    q.code = meta.get("id") or None
    q.source = meta.get("source") or meta.get("nguon") or None
    if "level" in meta:
        q.level = parse_level(meta["level"])
        if q.level is None:
            q.warnings.append(f"mức độ không hợp lệ: {meta['level']!r}")
    if "tags" in meta:
        q.tags.extend(split_tags(meta["tags"]))
    if ex_id_match:
        q.ex_id = ex_id_match.group(1)
        if q.level is None:
            q.level = EX_ID_LEVEL.get(q.ex_id[3])
        if not q.tags and q.ex_id[0] in EX_ID_GRADE:
            q.tags.append([EX_ID_GRADE[q.ex_id[0]]])

    from .params import find_lines

    q.params = find_lines(preamble + "\n" + raw) if passage is None else None
    validate(q)
    return q


def validate(q: ParsedQuestion) -> None:
    if not q.stem and q.passage is None:  # câu điền từ trong đoạn văn có thể chỉ có phương án
        q.errors.append("đề bài trống")
    if q.passage is not None and q.passage_pos == 1:
        blanks = q.passage.blanks()
        bad = sorted({k for k in blanks if not 1 <= k <= q.passage.size})
        if bad:
            q.warnings.append(f"đoạn văn có chỗ trống {', '.join(map(str, bad))} nhưng chỉ có {q.passage.size} câu")
        if len(blanks) != len(set(blanks)):
            q.warnings.append("đoạn văn có chỗ trống trùng số")
        if not q.passage.content:
            q.errors.append("đoạn văn trống")
    if q.type == QuestionType.MCQ:
        if len(q.choices) not in (3, 4):
            q.errors.append(f"trắc nghiệm cần 4 lựa chọn (hoặc 3), có {len(q.choices)}")
        n_true = sum(c.is_correct for c in q.choices)
        if n_true != 1:
            q.errors.append(f"trắc nghiệm cần đúng 1 \\True, có {n_true}")
        if q.solution and LETTER_REF_RE.search(q.solution):
            q.warnings.append("lời giải nhắc đến chữ cái đáp án, sẽ sai sau khi đảo")
    elif q.type == QuestionType.TRUE_FALSE:
        if len(q.choices) != 4:
            q.errors.append(f"đúng/sai cần 4 mệnh đề, có {len(q.choices)}")
    elif q.type == QuestionType.SHORT:
        if not q.short_answer:
            q.errors.append("trả lời ngắn chưa có đáp án")
    if any(not c.content for c in q.choices):
        q.errors.append("có lựa chọn trống")
    if not q.tags:
        q.warnings.append("chưa gắn thẻ lớp/chủ đề")
    if q.level is None:
        q.warnings.append("chưa có mức độ")
    if q.params and not q.errors:
        from .params import check

        rep = check(q.type, q.params, q.stem, [(c.content, c.is_correct, c.pinned) for c in q.choices],
                    q.short_answer, q.solution, n=120, n_samples=0)
        q.errors += [f"câu tham số: {e}" for e in rep.errors]
        q.warnings += [f"câu tham số: {w}" for w in rep.warnings]


def mask_comments(s: str) -> str:
    """Thay phần chú thích bằng khoảng trắng cùng độ dài, giữ nguyên vị trí ký tự."""
    return re.sub(r"(?<!\\)%.*", lambda m: " " * len(m.group(0)), s)


def _blocks(text: str):
    """Từng khối \\begin{ex}...\\end{ex}: (match, các dòng chú thích ngay trước khối)."""
    prev_end = 0
    # Tìm khối trên bản đã che chú thích để bỏ qua "\begin{ex}" nằm trong chú thích
    for m in BLOCK_RE.finditer(mask_comments(text)):
        # Chỉ lấy siêu dữ liệu ở các dòng chú thích ngay trước khối
        between = text[prev_end:m.start()]
        lines = between.rstrip().splitlines()
        meta_lines = []
        for ln in reversed(lines):
            if ln.strip().startswith("%"):
                meta_lines.append(ln)
            else:
                break
        yield m, "\n".join(reversed(meta_lines))
        prev_end = m.end()


HTML_ENTITY_RE = re.compile(r"&(?:amp|lt|gt|quot|#39|#x27|nbsp);")


def unescape_html(text: str) -> str:
    """Văn bản chép từ trang web đôi khi còn mã HTML (&amp; thay cho &, &#39; thay cho '): đổi lại về ký tự gốc."""
    if not HTML_ENTITY_RE.search(text):
        return text
    import html

    return html.unescape(text).replace("\xa0", " ")


def _comment_lines_before(text: str, pos: int) -> str:
    """Các dòng chú thích liền ngay trước vị trí `pos`."""
    lines = text[:pos].rstrip().splitlines()
    out = []
    for ln in reversed(lines):
        if ln.strip().startswith("%"):
            out.append(ln)
        else:
            break
    return "\n".join(reversed(out))


def _read_option(s: str, i: int) -> tuple[str, int]:
    """Tham số tuỳ chọn [...] tại vị trí i (bỏ khoảng trắng), cân ngoặc vuông và nhọn."""
    j = i
    while j < len(s) and s[j] in " \t":
        j += 1
    if j >= len(s) or s[j] != "[":
        return "", i
    depth, k = 0, j
    while k < len(s):
        ch = s[k]
        if ch == "\\":
            k += 2
            continue
        if ch in "[{":
            depth += 1
        elif ch in "]}":
            depth -= 1
            if depth == 0:
                return s[j + 1:k], k + 1
        k += 1
    return "", i


def _passages(text: str) -> list[tuple[int, int, ParsedPassage, dict[str, str]]]:
    """Các vùng \\begin{doanvan}...\\end{doanvan}: (đầu, cuối, đoạn văn, siêu dữ liệu chung)."""
    masked = mask_comments(text)
    out = []
    for m in PASSAGE_RE.finditer(masked):
        inner_start = m.start(1)
        instruction, body_start = _read_option(text, inner_start)
        first_ex = masked.find("\\begin{ex}", body_start, m.end(1))
        head = text[body_start:first_ex if first_ex != -1 else m.end(1)]
        # bỏ các dòng chú thích ở cuối (siêu dữ liệu của câu đầu tiên)
        content = clean(strip_comments(head))
        meta = parse_meta(_comment_lines_before(text, m.start()))
        code = meta.pop("doanvan", None) or None
        meta.pop("id", None)
        pp = ParsedPassage(line=text.count("\n", 0, m.start()) + 1, content=content,
                           instruction=clean(instruction), code=code)
        out.append((m.start(), m.end(), pp, meta))
    return out


def parse_text(text: str) -> list[ParsedQuestion]:
    text = unescape_html(text)
    regions = _passages(text)
    blocks = list(_blocks(text))
    for start, end, pp, _ in regions:
        pp.size = sum(1 for m, _ in blocks if start <= m.start() < end)
    out = []
    pos_in: dict[int, int] = {}
    for m, preamble in blocks:
        line = text.count("\n", 0, m.start()) + 1
        region = next((r for r in regions if r[0] <= m.start() < r[1]), None)
        if region is None:
            out.append(parse_block(text[m.start(1):m.end(1)], preamble, line))
            continue
        start, _, pp, defaults = region
        pos_in[start] = pos_in.get(start, 0) + 1
        out.append(parse_block(text[m.start(1):m.end(1)], preamble, line, defaults, pp, pos_in[start]))
    return out


def split_blocks(text: str) -> list[str]:
    """Tách văn bản thành mã nguồn từng câu (dòng chú thích siêu dữ liệu + khối ex). Một đoạn văn dùng chung
    (\\begin{doanvan}...\\end{doanvan}) là một khối, gồm mọi câu của đoạn."""
    text = unescape_html(text)
    regions = _passages(text)
    out = []
    done: set[int] = set()
    for m, preamble in _blocks(text):
        region = next((r for r in regions if r[0] <= m.start() < r[1]), None)
        if region is None:
            out.append(f"{preamble}\n{text[m.start():m.end()]}".strip() + "\n")
        elif region[0] not in done:
            done.add(region[0])
            head = _comment_lines_before(text, region[0])
            out.append(f"{head}\n{text[region[0]:region[1]]}".strip() + "\n")
    return out
