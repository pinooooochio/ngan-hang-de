"""Lập đề từ file cấu hình và sinh các mã đề có đảo câu, đảo đáp án.

Cấu hình đề (TOML):

    title = "Kiểm tra Vectơ trong không gian"
    date = "2026-10-22"
    duration = 45          # phút
    variants = 4           # số mã đề
    first_code = 101
    seed = 2026

    [[section]]
    name = "PHẦN I. Câu trắc nghiệm nhiều phương án lựa chọn"
    type = "mcq"           # mcq | tf | short | essay
    points = 0.25          # điểm mỗi câu (tuỳ chọn)
    pick = [ { tag = "lop-12/vecto-trong-khong-gian", level = "NB", count = 2 } ]
    # hoặc chọn tay: ids = ["2H3-001", "2H3-002"]

Câu thuộc đoạn văn dùng chung (đọc hiểu, điền từ) được lấy theo cả cụm: một câu của đoạn khớp dòng ma
trận thì cả đoạn (mọi câu đã duyệt cùng loại) vào đề, tính đủ số câu của cụm; cụm không bị tách hay đảo
thứ tự câu bên trong. Đề môn Tiếng Anh đánh số câu liên tục qua các phần (`lien_tuc = true`).
"""

from __future__ import annotations

import random
import re
import tomllib
from collections import Counter
from collections.abc import Callable
from pathlib import Path
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from . import params
from .bank import find_questions, passage_members
from .models import AttemptItem, Exam, ExamItem, ExamVariant, Level, Question, QuestionType

LETTERS = "ABCD"
MAX_RUN = 3  # không quá 3 câu liên tiếp cùng chữ cái đáp án


class SpecError(Exception):
    pass


def load_spec(path: str | Path) -> dict:
    with open(path, "rb") as f:
        return tomllib.load(f)


def usage_counts(session: Session) -> dict[str, int]:
    """Số lần mỗi câu đã được dùng: có trong đề đã ghép, hoặc đã được làm trong một lượt luyện."""
    counts: Counter[str] = Counter()
    for code, n in session.execute(
        select(Question.code, func.count()).join(ExamItem, ExamItem.question_id == Question.id).group_by(Question.code)
    ):
        counts[code] += n
    for code, n in session.execute(select(AttemptItem.question_code, func.count()).group_by(AttemptItem.question_code)):
        counts[code] += n
    return dict(counts)


def pick(pool: list[Question], count: int, rng: random.Random, rank: Callable[[Question], Any] | None,
         groups: set[str]) -> list[Question]:
    """Chọn `count` câu: ưu tiên theo `rank` (nhỏ trước, cùng hạng thì ngẫu nhiên), mỗi nhóm biến thể
    tối đa một câu; nếu không đủ nhóm khác nhau thì mới lấy thêm câu cùng nhóm."""
    pool = list(pool)
    rng.shuffle(pool)
    if rank is not None:
        pool.sort(key=rank)
    picked = []
    for q in pool:
        if len(picked) == count:
            break
        if q.variant_group and q.variant_group in groups:
            continue
        picked.append(q)
        if q.variant_group:
            groups.add(q.variant_group)
    for q in pool:
        if len(picked) == count:
            break
        if q not in picked:
            picked.append(q)
    return picked


def pick_units(units: list[list[Question]], count: int, rng: random.Random,
               rank: Callable[[Question], Any] | None, groups: set[str]) -> list[Question] | None:
    """Như `pick` nhưng theo cụm (đoạn văn cả cụm, câu lẻ một câu): chọn các cụm sao cho tổng số câu đúng
    bằng `count`, ưu tiên cụm đứng trước theo `rank` và mỗi nhóm biến thể một câu lẻ. Không ghép vừa thì
    trả về None."""
    units = list(units)
    rng.shuffle(units)
    if rank is not None:
        units.sort(key=lambda u: min(rank(q) for q in u))

    def search(strict: bool) -> list[int] | None:
        # tìm theo thứ tự ưu tiên (lấy cụm trước rồi mới thử bỏ), giới hạn số bước
        steps = [0]
        sizes = [len(u) for u in units]
        tail = [0] * (len(units) + 1)
        for i in range(len(units) - 1, -1, -1):
            tail[i] = tail[i + 1] + sizes[i]

        def go(i: int, left: int, taken: list[int], used_groups: set[str]) -> list[int] | None:
            if left == 0:
                return list(taken)
            if i == len(units) or tail[i] < left or steps[0] > 20000:
                return None
            steps[0] += 1
            u = units[i]
            g = u[0].variant_group if len(u) == 1 else None
            if sizes[i] <= left and not (strict and g and g in used_groups):
                taken.append(i)
                found = go(i + 1, left - sizes[i], taken, used_groups | ({g} if g else set()))
                if found is not None:
                    return found
                taken.pop()
            return go(i + 1, left, taken, used_groups)

        return go(0, count, [], set(groups))

    chosen = search(True)
    if chosen is None:
        chosen = search(False)  # chưa đủ: cho phép câu lẻ cùng nhóm biến thể
    if chosen is None:
        return None
    for i in chosen:
        if len(units[i]) == 1 and units[i][0].variant_group:
            groups.add(units[i][0].variant_group)
    return [q for i in chosen for q in units[i]]


def _units(session: Session, pool: list[Question], qtype: QuestionType, used: set[int]) -> list[list[Question]]:
    """Gom câu thành cụm: câu thuộc đoạn văn thành cả đoạn (các câu đã duyệt cùng loại, theo thứ tự)."""
    units: list[list[Question]] = []
    seen: set[str] = set()
    for q in pool:
        if not q.passage_code:
            units.append([q])
        elif q.passage_code not in seen:
            seen.add(q.passage_code)
            members = [m for m in passage_members(session, q.passage_code, approved_only=True)
                       if m.type == qtype and m.id not in used]
            if members:
                units.append(members)
    return units


def passage_units(session: Session, tag: str | None, qtype: QuestionType, used: set[int] | None = None,
                  mon: str | None = None) -> list[list[Question]]:
    """Các đoạn văn (trọn cụm câu đã duyệt cùng loại) có câu gắn thẻ `tag`, bỏ đoạn có câu đã dùng."""
    used = used or set()
    pool = [q for q in find_questions(session, tag=tag, type=qtype, approved_only=True, mon=mon) if q.passage_code]
    units = _units(session, pool, qtype, set())
    return [u for u in units if not any(q.id in used for q in u)]


def select_questions(session: Session, spec: dict, rank: Callable[[Question], Any] | None = None) -> list[list[Question]]:
    """Chọn câu cho từng phần. Kết quả giống nhau cho mọi mã đề. Mặc định ưu tiên câu ít được dùng
    (ít có trong đề cũ và ít được làm) để học viên ít gặp lại câu cũ."""
    rng = random.Random(f"{spec.get('seed', 0)}-chon-cau")
    if rank is None:
        usage = usage_counts(session)
        rank = lambda q: usage.get(q.code, 0)  # noqa: E731
    used: set[int] = set()
    groups: set[str] = set()
    sections: list[list[Question]] = []
    problems: list[str] = []
    for si, sec in enumerate(spec.get("section", []), 1):
        try:
            qtype = QuestionType(sec.get("type", "mcq"))
        except ValueError:
            raise SpecError(f"Phần {si}: loại câu không hợp lệ {sec.get('type')!r}")
        chosen: list[Question] = []
        for code in sec.get("ids", []):
            q = session.scalar(select(Question).where(Question.code == code))
            if q is None:
                problems.append(f"Phần {si}: không có câu {code}")
            elif q.type != qtype:
                problems.append(f"Phần {si}: câu {code} là loại {q.type.value}, phần này cần {qtype.value}")
            else:
                chosen.append(q)
                used.add(q.id)
                if q.variant_group:
                    groups.add(q.variant_group)
        for cell in sec.get("pick", []):
            if cell.get("passages"):
                n = int(cell["passages"])
                units = passage_units(session, cell.get("tag"), qtype, used, mon=None if cell.get("tag") else spec.get("mon"))
                if len(units) < n:
                    problems.append(f"Phần {si}: thẻ {cell.get('tag') or '(mọi)'} cần {n} đoạn văn, ngân hàng chỉ còn "
                                    f"{len(units)} đoạn")
                    continue
                rng.shuffle(units)
                units.sort(key=lambda u: min(rank(q) for q in u))
                for u in units[:n]:
                    chosen.extend(u)
                    used.update(q.id for q in u)
                continue
            level = Level(cell["level"]) if cell.get("level") else None
            count = int(cell.get("count", 1))
            pool = [
                q
                for q in find_questions(session, tag=cell.get("tag"), level=level, type=qtype, approved_only=True,
                                        mon=None if cell.get("tag") else spec.get("mon"))
                if q.id not in used
            ]
            label = f"thẻ {cell.get('tag') or '(mọi)'}, mức {cell.get('level') or '(mọi)'}"
            if any(q.passage_code for q in pool):
                units = _units(session, pool, qtype, used)
                total = sum(len(u) for u in units)
                picked = pick_units(units, count, rng, rank, groups) if total >= count else None
                if picked is None:
                    sizes = sorted({len(u) for u in units if len(u) > 1})
                    problems.append(f"Phần {si}: {label} cần {count} câu, ngân hàng còn {total} câu nhưng không ghép "
                                    f"vừa đủ (đoạn văn lấy cả cụm, cụm có {', '.join(map(str, sizes))} câu)"
                                    if total >= count else
                                    f"Phần {si}: {label} cần {count} câu, ngân hàng chỉ còn {total}")
                    continue
                chosen.extend(picked)
                used.update(q.id for q in picked)
                continue
            if len(pool) < count:
                problems.append(f"Phần {si}: {label} cần {count} câu, ngân hàng chỉ còn {len(pool)}")
                continue
            picked = pick(pool, count, rng, rank, groups)
            chosen.extend(picked)
            used.update(q.id for q in picked)
        sections.append(chosen)
    if problems:
        raise SpecError("\n".join(problems))
    return sections


def balanced_targets(n: int, fixed: dict[int, str], rng: random.Random) -> list[str | None]:
    """Chọn chữ cái đáp án đích cho n câu sao cho số lần A/B/C/D chênh nhau tối đa 1
    (tính cả các câu có đáp án cố định trong `fixed`) và không có chuỗi dài hơn MAX_RUN."""
    counts = Counter({L: 0 for L in LETTERS})
    counts.update(fixed.values())
    free = [i for i in range(n) if i not in fixed]
    pool: list[str] = []
    for _ in free:
        low = min(counts.values())
        letter = rng.choice([L for L in LETTERS if counts[L] == low])
        counts[letter] += 1
        pool.append(letter)
    best: list[str | None] = []
    for _ in range(500):
        rng.shuffle(pool)
        seq: list[str | None] = [fixed.get(i) for i in range(n)]
        for i, letter in zip(free, pool):
            seq[i] = letter
        best = seq
        if longest_run(seq) <= MAX_RUN:
            break
    return best


def longest_run(seq: list) -> int:
    best = run = 0
    prev = object()
    for x in seq:
        run = run + 1 if x == prev else 1
        prev = x
        best = max(best, run)
    return best


def permute_choices(q: Question, rng: random.Random, target: int | None = None) -> list[int]:
    """Trả về hoán vị: perm[vị trí mới] = vị trí gốc. Lựa chọn `pinned` giữ nguyên chỗ.
    Nếu có `target`, đặt đáp án đúng vào vị trí đó (khi vị trí đó không bị ghim)."""
    n = len(q.choices)
    perm: list[int | None] = [None] * n
    free_slots = []
    movable = []
    for c in q.choices:
        if c.pinned:
            perm[c.position] = c.position
        else:
            free_slots.append(c.position)
            movable.append(c.position)
    correct = next((c.position for c in q.choices if c.is_correct and not c.pinned), None)
    if target is not None and correct is not None and target in free_slots:
        perm[target] = correct
        free_slots.remove(target)
        movable.remove(correct)
    rng.shuffle(movable)
    for slot, orig in zip(free_slots, movable):
        perm[slot] = orig
    return [p for p in perm if p is not None]


def snapshot(q: Question, perm: list[int] | None, rng: random.Random | None = None) -> dict:
    """Nội dung câu lúc ra đề. Câu tham số thì bốc một bộ số (theo `rng`) và thay vào."""
    if q.params:
        inst = params.instantiate_question(q, rng or random.Random())
        choices = [{"content": c, "correct": ok} for c, ok, _ in inst.choices]
        if perm is not None:
            choices = [choices[i] for i in perm]
        return {
            "code": q.code,
            "type": q.type.value,
            "level": q.level.value if q.level else None,
            "stem": inst.stem,
            "choices": choices,
            "short_answer": inst.short_answer,
            "solution": inst.solution,
            "values": inst.values_text(),
        }
    choices = list(q.choices)
    if perm is not None:
        choices = [choices[i] for i in perm]
    return {
        "code": q.code,
        "type": q.type.value,
        "level": q.level.value if q.level else None,
        "stem": q.stem_latex,
        "choices": [{"content": c.content_latex, "correct": c.is_correct} for c in choices],
        "short_answer": q.short_answer,
        "solution": q.solution_latex,
        **_group_of(q),
    }


def _group_of(q: Question) -> dict:
    """Câu thuộc đoạn văn: mã đoạn và thứ tự câu trong đoạn (đoạn văn gắn vào câu đầu cụm ở `attach_passages`)."""
    if not q.passage_code:
        return {}
    return {"group": q.passage_code, "pos": q.passage_pos}


BLANK_RE = re.compile(r"\\cho\{\s*(\d*)\s*\}")


def attach_passages(sections: list[dict], passages: dict[str, dict]) -> None:
    """Gắn đoạn văn vào câu đầu tiên của mỗi cụm; chỗ trống \\cho{k} đổi thành số câu thật trong đề
    (câu thứ k của đoạn không có trong đề thì để trống không số)."""
    for sec in sections:
        first: dict[str, dict] = {}
        numbers: dict[str, dict[int, int]] = {}
        for it in sec["questions"]:
            code = it.get("group")
            if not code or code not in passages:
                continue
            first.setdefault(code, it)
            if it.get("pos") is not None:
                numbers.setdefault(code, {})[it["pos"]] = it["number"]
        for code, it in first.items():
            p = passages[code]
            nums = numbers.get(code, {})
            content = BLANK_RE.sub(lambda m: "\\cho{%s}" % (nums.get(int(m.group(1))) if m.group(1) and
                                                              int(m.group(1)) in nums else ""), p["content"])
            it["passage"] = {"code": code, "instruction": p["instruction"], "content": content,
                             "numbers": sorted(nums.values())}


def number_questions(spec: dict, sections: list[dict]) -> None:
    """Số thứ tự câu: theo từng phần, hoặc liên tục cả đề (`lien_tuc`; mặc định với môn Tiếng Anh)."""
    from . import subjects

    continuous = spec.get("lien_tuc", subjects.normalize(spec.get("mon")) == subjects.ANH)
    n = 0
    for sec in sections:
        if not continuous:
            n = 0
        for it in sec["questions"]:
            n += 1
            it["number"] = n


def _shuffle(qs: list[Question], rng: random.Random) -> None:
    """Đảo thứ tự câu; câu cùng đoạn văn đi cùng nhau, giữ thứ tự trong đoạn."""
    if not any(q.passage_code for q in qs):
        rng.shuffle(qs)
        return
    units: dict[str, list[Question]] = {}
    for q in qs:
        units.setdefault(q.passage_code or f"#{q.id}", []).append(q)
    order = list(units.values())
    rng.shuffle(order)
    qs[:] = [q for u in order for q in sorted(u, key=lambda x: (x.passage_pos or 0, x.id))]


def _shuffle_none(qs: list[Question]) -> None:
    """Không đảo câu: vẫn xếp các câu cùng đoạn văn liền nhau theo thứ tự trong đoạn."""
    units: dict[str, list[Question]] = {}
    for q in qs:
        units.setdefault(q.passage_code or f"#{q.id}", []).append(q)
    qs[:] = [q for u in units.values() for q in sorted(u, key=lambda x: (x.passage_pos or 0, x.id))]


def key_for(item: dict) -> str:
    if item["type"] == "mcq":
        return LETTERS[next(i for i, c in enumerate(item["choices"]) if c["correct"])]
    if item["type"] == "tf":
        return "".join("Đ" if c["correct"] else "S" for c in item["choices"])
    if item["type"] == "short":
        return item["short_answer"] or ""
    return ""


def make_variant(spec: dict, sections: list[list[Question]], code: str) -> tuple[dict, dict]:
    seed = f"{spec.get('seed', 0)}-{code}"
    rng = random.Random(seed)
    out_sections = []
    keys = []
    for sec, questions in zip(spec.get("section", []), sections):
        qs = list(questions)
        if sec.get("shuffle", True):
            _shuffle(qs, rng)
        elif any(q.passage_code for q in qs):
            _shuffle_none(qs)
        qtype = QuestionType(sec.get("type", "mcq"))
        items = []
        if qtype == QuestionType.MCQ:
            fixed = {
                i: LETTERS[c.position]
                for i, q in enumerate(qs)
                for c in q.choices
                if c.is_correct and c.pinned
            }
            targets = balanced_targets(len(qs), fixed, rng)
            for q, t in zip(qs, targets):
                perm = permute_choices(q, rng, LETTERS.index(t) if t else None)
                items.append(snapshot(q, perm, rng))
        elif qtype == QuestionType.TRUE_FALSE:
            items = [snapshot(q, permute_choices(q, rng), rng) for q in qs]
        else:
            items = [snapshot(q, None, rng) for q in qs]
        out_sections.append({"name": sec.get("name", ""), "type": qtype.value, "points": sec.get("points"), "questions": items})
        keys.append([key_for(it) for it in items])
    number_questions(spec, out_sections)
    passages = {q.passage_code: q.passage for qs in sections for q in qs if q.passage_code and q.passage}
    attach_passages(out_sections, {c: {"instruction": p.instruction, "content": p.content}
                                   for c, p in passages.items()})
    data = {
        "title": spec.get("title", "Đề kiểm tra"),
        "date": str(spec.get("date", "")),
        "duration": spec.get("duration"),
        "code": code,
        "sections": out_sections,
    }
    return data, {"sections": keys}


def build_exam(session: Session, spec: dict) -> Exam:
    sections = select_questions(session, spec)
    exam = Exam(
        title=spec.get("title", "Đề kiểm tra"),
        exam_date=str(spec.get("date", "")) or None,
        duration=spec.get("duration"),
        config=spec,
        vary=bool(spec.get("vary", True)),
    )
    for si, (sec, qs) in enumerate(zip(spec.get("section", []), sections)):
        for pi, q in enumerate(qs):
            exam.items.append(ExamItem(question=q, section=si, position=pi, points=sec.get("points")))
    first = int(spec.get("first_code", 101))
    for k in range(int(spec.get("variants", 1))):
        code = str(first + k)
        data, key = make_variant(spec, sections, code)
        exam.variants.append(ExamVariant(code=code, seed=f"{spec.get('seed', 0)}-{code}", data=data, answer_key=key))
    session.add(exam)
    session.commit()
    return exam
