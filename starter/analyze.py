from __future__ import annotations

import json
from collections import defaultdict
from dataclasses import dataclass
from pathlib import Path


class SplitError(ValueError):
    pass


@dataclass
class Cluster:
    key: str
    task_ids: list[str]
    evidence: list[dict]
    hypothesis: str = ""
    split: str = "dev"


def load_dev_trace(path: str) -> list[dict]:
    """Đọc tệp UTF-8 JSONL tại path, trả danh sách object theo thứ tự tệp.

    Bỏ dòng trắng, tệp rỗng cho danh sách rỗng. Một dòng thiếu split hoặc
    có split khác dev làm hỏng cả lượt đọc và gây SplitError. Tệp thiếu gây
    OSError, JSON lỗi gây ValueError. Ví dụ 2 dòng dev và 1 dòng trắng cho 2 row.

    Xem docs/GUIDE.md § CP1, docs/CONTRACTS.md § Tác vụ và trace.
    """
    text = Path(path).read_text(encoding="utf-8")
    rows: list[dict] = []
    for line in text.splitlines():
        if not line.strip():
            continue
        row = json.loads(line)
        if not isinstance(row, dict) or row.get("split") != "dev":
            raise SplitError("Trace phải chỉ gồm split=dev")
        rows.append(row)
    return rows


def cluster_failures(rows: list[dict], min_size: int = 3) -> list[Cluster]:
    """Nhận trace dev và kích thước cụm tối thiểu, trả các Cluster tất định.

    Cụm dùng khóa family:tag đầu tiên, chỉ gồm tác vụ trượt, tính task_id
    duy nhất. Evidence lưu tối thiểu 2 event test_result thật dưới dạng
    {task_id, split, event}. hypothesis ban đầu rỗng. Loại cụm nhỏ hoặc
    thiếu evidence. Từ chối split khác dev bằng SplitError và min_size < 1
    bằng ValueError. Ví dụ 3 tác vụ cùng họ và tag đủ evidence tạo 1 cụm
    với min_size=3, còn 2 tác vụ tạo 0 cụm.

    Xem docs/GUIDE.md § CP1, docs/CONTRACTS.md § Hàm học viên.
    """
    if min_size < 1:
        raise ValueError("min_size phải >= 1")
    for row in rows:
        if row.get("split") != "dev":
            raise SplitError("cluster_failures chỉ nhận split=dev")

    buckets: dict[str, dict] = defaultdict(lambda: {"task_ids": [], "evidence": []})
    seen_tasks: dict[str, set[str]] = defaultdict(set)

    for row in rows:
        if row.get("passed"):
            continue
        tags = row.get("failed_tags") or []
        if not tags:
            continue
        key = f"{row['family']}:{tags[0]}"
        task_id = row["task_id"]
        if task_id not in seen_tasks[key]:
            buckets[key]["task_ids"].append(task_id)
            seen_tasks[key].add(task_id)
        for event in row.get("events") or []:
            if event.get("type") == "test_result":
                buckets[key]["evidence"].append(
                    {"task_id": task_id, "split": row["split"], "event": event}
                )

    clusters: list[Cluster] = []
    for key in sorted(buckets):
        data = buckets[key]
        if len(data["task_ids"]) < min_size or len(data["evidence"]) < 2:
            continue
        clusters.append(
            Cluster(
                key=key,
                task_ids=list(data["task_ids"]),
                evidence=list(data["evidence"]),
                hypothesis="",
                split="dev",
            )
        )
    return clusters
