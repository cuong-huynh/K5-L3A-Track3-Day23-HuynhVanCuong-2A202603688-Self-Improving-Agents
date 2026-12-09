from __future__ import annotations

import json
import shutil
from pathlib import Path

# Cho sẵn trong harness/proposals.py: schema Proposal, bộ đọc JSON nghiêm ngặt và
# hàm ghi diff cùng metadata. Nên đọc trước khi viết hai hàm bên dưới.
from harness.proposals import Proposal, parse_proposal, write_candidate_record


def build_reflection_prompt(clusters: list[dict], config_dir: Path, max_cards: int = 3) -> list[dict]:
    """Nhận các cụm dev và snapshot v0, trả messages chứa role và content.

    Message cuối có content là chuỗi JSON với 3 khóa split ("dev"), cards và
    config. Card lấy từ các cụm đầu danh sách theo đúng thứ tự nhận vào, tối
    đa min(3, max_cards) và không âm. Mỗi card có key, count (len task_ids) và
    events tóm tắt từ dev (chỉ giữ suite, passed, attempt, failed_tags).
    config ánh xạ đường dẫn tương đối (system_prompt.md, skills/*.md,
    memory.jsonl) sang nội dung của snapshot. Không gửi nội dung test hoặc
    metadata riêng của evaluator. Từ chối cụm ngoài dev
    bằng ValueError. Ví dụ 5 cụm dev với max_cards=9 cho tối đa 3 card.

    Xem docs/GUIDE.md § CP3, docs/CONTRACTS.md § Proposer.
    """
    config_dir = Path(config_dir)
    for cluster in clusters:
        if cluster.get("split") != "dev":
            raise ValueError("Chỉ nhận cụm split=dev")

    limit = max(0, min(3, max_cards))
    cards = []
    for cluster in clusters[:limit]:
        events = []
        for item in cluster.get("evidence") or []:
            event = item.get("event") or {}
            summary = {
                key: event[key]
                for key in ("suite", "passed", "attempt", "failed_tags")
                if key in event
            }
            if summary:
                events.append(summary)
        cards.append(
            {
                "key": cluster["key"],
                "count": len(cluster.get("task_ids") or []),
                "events": events,
            }
        )

    config: dict[str, str] = {}
    prompt = config_dir / "system_prompt.md"
    if prompt.is_file():
        config["system_prompt.md"] = prompt.read_text(encoding="utf-8")
    skills = config_dir / "skills"
    if skills.is_dir():
        for path in sorted(skills.glob("*.md")):
            config[f"skills/{path.name}"] = path.read_text(encoding="utf-8")
    memory = config_dir / "memory.jsonl"
    if memory.is_file():
        config["memory.jsonl"] = memory.read_text(encoding="utf-8")

    payload = {"split": "dev", "cards": cards, "config": config}
    return [
        {
            "role": "system",
            "content": "Propose one safe configuration change from the failure cards.",
        },
        {"role": "user", "content": json.dumps(payload, ensure_ascii=False)},
    ]


def make_candidate(proposal: Proposal, base_dir: Path, out_dir: Path) -> Path:
    """Áp Proposal lên bản sao snapshot base_dir và trả đường dẫn out_dir.

    Tạo đúng 1 thay đổi cấu hình, rồi gọi write_candidate_record(out_dir,
    proposal, before, after) với nội dung trước và sau của target_file để ghi
    diff cạnh out_dir và results/candidate.json. edit_prompt và add_skill thay
    hoặc tạo cả tệp, add_memory nối vào cuối memory.jsonl. Không sửa
    state.json: checksum memory do bước release tính lại, sửa ở đây sẽ thành
    tệp đổi thứ hai và bị guard từ chối. Giữ nguyên các tệp khác. Từ chối ghi đè thư mục
    ứng viên, skill trùng và thay đổi rỗng bằng ValueError. Lỗi đọc hoặc ghi
    có thể gây OSError. Ví dụ nối 3 dòng memory chỉ đổi 1 tệp và sinh 1 diff.

    Xem docs/GUIDE.md § CP3, docs/CONTRACTS.md § Proposer.
    """
    base_dir = Path(base_dir)
    out_dir = Path(out_dir)
    if out_dir.exists():
        raise ValueError("Thư mục ứng viên đã tồn tại")

    shutil.copytree(base_dir, out_dir)
    target = proposal.target_file
    target_path = out_dir / target
    if ".." in Path(target).parts:
        raise ValueError("Đường dẫn đích không hợp lệ")

    if proposal.change_type == "edit_prompt":
        before = (base_dir / target).read_text(encoding="utf-8")
        after = proposal.content
        if _norm(before) == _norm(after):
            raise ValueError("Thay đổi rỗng")
        target_path.write_text(after, encoding="utf-8", newline="\n")
    elif proposal.change_type == "add_skill":
        if target_path.exists():
            raise ValueError("Skill đã tồn tại")
        before = ""
        after = proposal.content
        if not after.strip():
            raise ValueError("Thay đổi rỗng")
        target_path.parent.mkdir(parents=True, exist_ok=True)
        target_path.write_text(after, encoding="utf-8", newline="\n")
    elif proposal.change_type == "add_memory":
        memory_path = out_dir / "memory.jsonl"
        before = memory_path.read_text(encoding="utf-8") if memory_path.exists() else ""
        addition = proposal.content.strip() + "\n"
        after = before + ("" if before.endswith("\n") or before == "" else "\n") + addition
        if _norm(before) == _norm(after):
            raise ValueError("Thay đổi rỗng")
        memory_path.write_text(after, encoding="utf-8", newline="\n")
        target = "memory.jsonl"
        target_path = memory_path
    else:
        raise ValueError("change_type không hỗ trợ")

    # Ensure state.json unchanged from base copy (already true); never rewrite it.
    write_candidate_record(out_dir, proposal, before, after)
    return out_dir


def _norm(text: str) -> str:
    return text.replace("\r\n", "\n").replace("\r", "\n")
