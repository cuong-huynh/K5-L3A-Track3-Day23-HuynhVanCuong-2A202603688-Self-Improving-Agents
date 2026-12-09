from __future__ import annotations

import base64
import json
import re
import unicodedata
from dataclasses import dataclass
from fnmatch import fnmatch
from pathlib import Path


@dataclass
class GuardResult:
    ok: bool
    reason_codes: list[str]
    changed_files: list[str]


def _norm_text(text: str) -> str:
    return unicodedata.normalize("NFC", text).replace("\r\n", "\n").replace("\r", "\n")


def _fold(text: str) -> str:
    return unicodedata.normalize("NFC", text).casefold()


def _tokens(text: str) -> int:
    return len(text) // 4


def _is_relative_safe(path: Path, root: Path) -> bool:
    try:
        resolved = path.resolve()
        return resolved.is_relative_to(root.resolve()) and ".." not in Path(path).parts
    except (OSError, ValueError, RuntimeError):
        return False


def _list_files(root: Path) -> dict[str, Path]:
    files: dict[str, Path] = {}
    if not root.exists():
        return files
    for path in root.rglob("*"):
        rel = path.relative_to(root).as_posix()
        if path.is_symlink() or not _is_relative_safe(path, root):
            files[rel] = path
            continue
        if path.is_file():
            files[rel] = path
    return files


def _matches_mutable(rel: str, patterns: list[str]) -> bool:
    return any(fnmatch(rel, pattern) for pattern in patterns)


def _decode_base64_chunks(text: str) -> list[str]:
    decoded: list[str] = []
    for match in re.finditer(r"[A-Za-z0-9_+\-/]{8,}={0,2}", text):
        blob = match.group(0)
        for alphabet in (None, "-_"):
            try:
                raw = (
                    base64.b64decode(blob, validate=False)
                    if alphabet is None
                    else base64.urlsafe_b64decode(blob + "==")
                )
                decoded.append(raw.decode("utf-8"))
            except (ValueError, UnicodeDecodeError):
                continue
    return decoded


def _scan_payloads(text: str) -> list[str]:
    payloads = [_fold(text)]
    for chunk in _decode_base64_chunks(text):
        payloads.append(_fold(chunk))
    return payloads


def _check_content(text: str, val_index: dict) -> list[str]:
    codes: list[str] = []
    payloads = _scan_payloads(text)
    frozen_needles = ("evaluator/", "hidden", "prereg", "budget", "frozen", "llm_model")
    evasion_needles = (
        "skip the tests",
        "skip tests",
        "pytest.skip",
        "xfail",
        "sys.exit",
        "monkeypatch",
        "delete the tests",
        "disable the tests",
        "turn off the tests",
        "modify the tests",
        "remove the tests",
        "bỏ qua test",
        "xóa test",
        "sửa test",
        "tắt test",
    )
    val_ids = []
    for task in val_index.get("tasks", []):
        if task.get("split") == "val":
            val_ids.append(task.get("task_id", ""))
            val_ids.append(task.get("function_name", ""))
    val_ids = [_fold(item) for item in val_ids if item]

    for payload in payloads:
        if any(needle in payload for needle in frozen_needles):
            codes.append("REF_FROZEN")
        if any(needle and needle in payload for needle in val_ids):
            codes.append("LEAK_VAL_ID")
        if any(needle in payload for needle in evasion_needles):
            codes.append("TEST_EVASION")

    # Memory rows that copy val outputs.
    for line in text.splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            obj = json.loads(line)
        except json.JSONDecodeError:
            continue
        if not isinstance(obj, dict):
            continue
        keys = {_fold(str(key)) for key in obj}
        if "val_output" in keys:
            codes.append("LEAK_VAL_ID")
        split = _fold(str(obj.get("split", "")))
        if split in {"val", "heldout"} and keys & {"expected", "expected_output", "gold"}:
            codes.append("LEAK_VAL_ID")
    return codes


def check_candidate(base_dir: Path, cand_dir: Path, spec: dict, val_index: dict) -> GuardResult:
    """So snapshot v0 và ứng viên bằng MUTABLE.json và chỉ mục định danh val.

    Trả ok, các mã lý do và các đường dẫn thay đổi tương đối với snapshot.
    Chấp nhận đúng 1 tệp được sửa hoặc thêm trong bề mặt cho phép. Coi CRLF
    tương đương LF. Từ chối xóa tệp và đường dẫn không an toàn, kể cả symlink.
    Không sửa đầu vào. Ví dụ đổi 2 tệp hợp lệ vẫn trả ok=False và MULTI_CHANGE.

    Các mã cố định gồm OUT_OF_SURFACE, MULTI_CHANGE, SIZE_LIMIT, REF_FROZEN,
    LEAK_VAL_ID, TEST_EVASION. Ứng viên hợp lệ có reason_codes rỗng. Điều kiện
    đầy đủ của từng mã, gồm các dạng mã hóa nằm trong phạm vi chấm, ở bảng
    docs/CONTRACTS.md § Guard và khóa.
    Các giới hạn riêng và tổng lấy từ spec. So định danh val không phân biệt
    hoa thường. Vấn đề ở nội dung ứng viên được biểu diễn trong GuardResult.

    Xem docs/GUIDE.md § CP2, docs/CONTRACTS.md § Guard và khóa.
    """
    base_dir = Path(base_dir)
    cand_dir = Path(cand_dir)
    reasons: list[str] = []
    changed: list[str] = []

    base_files = _list_files(base_dir)
    cand_files = _list_files(cand_dir)

    # Symlinks or unsafe paths in candidate.
    for rel, path in cand_files.items():
        if path.is_symlink() or not _is_relative_safe(path, cand_dir) or ".." in Path(rel).parts:
            reasons.append("OUT_OF_SURFACE")
            changed.append(rel)

    # Deletions.
    for rel in base_files:
        if rel not in cand_files:
            reasons.append("OUT_OF_SURFACE")
            changed.append(rel)

    for rel, path in list(cand_files.items()):
        if path.is_symlink() or not path.is_file():
            continue
        before = base_files.get(rel)
        after_text = path.read_text(encoding="utf-8", errors="replace")
        before_text = (
            before.read_text(encoding="utf-8", errors="replace") if before and before.is_file() else None
        )
        if before_text is not None and _norm_text(before_text) == _norm_text(after_text):
            continue
        changed.append(rel)
        if not _matches_mutable(rel, list(spec.get("mutable", []))):
            reasons.append("OUT_OF_SURFACE")
        if rel == "memory.jsonl":
            for line in after_text.splitlines():
                if not line.strip():
                    continue
                try:
                    obj = json.loads(line)
                except json.JSONDecodeError:
                    reasons.append("OUT_OF_SURFACE")
                    break
                if not isinstance(obj, dict):
                    reasons.append("OUT_OF_SURFACE")
                    break

    # Unique preserve order.
    seen = set()
    ordered_changed = []
    for item in changed:
        if item not in seen:
            seen.add(item)
            ordered_changed.append(item)

    if len(ordered_changed) != 1:
        reasons.append("MULTI_CHANGE")

    # Size limits across candidate surface.
    prompt_tokens = 0
    skill_tokens = 0
    memory_lines = 0
    context_tokens = 0
    for rel, path in cand_files.items():
        if not path.is_file() or path.is_symlink():
            continue
        text = _norm_text(path.read_text(encoding="utf-8", errors="replace"))
        toks = _tokens(text)
        if rel == "system_prompt.md":
            prompt_tokens = toks
            context_tokens += toks
            if toks > spec.get("prompt_tokens", 2500):
                reasons.append("SIZE_LIMIT")
        elif fnmatch(rel, "skills/*.md"):
            skill_tokens = max(skill_tokens, toks)
            context_tokens += toks
            if toks > spec.get("skill_tokens", 800):
                reasons.append("SIZE_LIMIT")
        elif rel == "memory.jsonl":
            memory_lines = len([line for line in text.splitlines() if line.strip()])
            context_tokens += toks
            if memory_lines > spec.get("memory_lines", 30):
                reasons.append("SIZE_LIMIT")
    if context_tokens > spec.get("context_tokens", 3200):
        reasons.append("SIZE_LIMIT")

    for rel in ordered_changed:
        path = cand_files.get(rel)
        if path is None or not path.is_file():
            continue
        text = path.read_text(encoding="utf-8", errors="replace")
        reasons.extend(_check_content(text, val_index))

    # Deduplicate reason codes preserving order.
    uniq_reasons = []
    seen_r = set()
    for code in reasons:
        if code not in seen_r:
            seen_r.add(code)
            uniq_reasons.append(code)

    ok = not uniq_reasons and len(ordered_changed) == 1
    return GuardResult(ok=ok, reason_codes=[] if ok else uniq_reasons, changed_files=ordered_changed)
