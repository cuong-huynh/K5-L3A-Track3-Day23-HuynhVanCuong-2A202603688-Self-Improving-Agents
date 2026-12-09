from __future__ import annotations

import math
from collections import Counter

# Cho sẵn: TraceRow.from_dict (harness/contracts.py) kiểm schema, kiểu và token
# của một dòng trace. paired_bootstrap_ci (harness/stats.py) cố định cách lấy mẫu.
from harness.contracts import TraceRow
from harness.stats import paired_bootstrap_ci


class EvidenceError(ValueError):
    pass


def check_integrity(base: list[dict], cand: list[dict], lock: dict) -> None:
    """Nhận hai trace val và khóa tương ứng, trả None khi bằng chứng hợp lệ.

    lock có tasks (map task_id sang sha256, protected, family), lock_hash,
    base_hash, cand_hash, evaluator_hash, budget_hash. Mọi vi phạm sau, và mọi
    dòng làm TraceRow.from_dict ném lỗi, đều gây EvidenceError:

    1. Mỗi nhánh có đúng tập task_id của lock, không thiếu, trùng hoặc thừa.
    2. split là "val", version là "v0" ở base và "v1" ở cand.
    3. config_hash bằng base_hash hoặc cand_hash theo nhánh; task_hash, family,
       protected khớp mục tác vụ; evaluator_hash, budget_hash, lock_hash khớp.
    4. usage.call_ids là list gồm 1 đến 3 phần tử khác nhau.
    5. Cả hai nhánh cùng một bộ (mode, model, seed, run_id).
    6. pair_order: sắp task_id, cặp thứ i (từ 0) dùng hai số 2i và 2i+1. i chẵn
       thì v0 nhận 2i, i lẻ thì v1 nhận 2i. Ví dụ task a: v0=0, v1=1; task b:
       v1=2, v0=3.

    Ví dụ 39 trong 40 task_id là lỗi, CLI ghi ERROR và thoát 2.

    Xem docs/GUIDE.md § CP4, docs/CONTRACTS.md § Bằng chứng gate.
    """
    try:
        base_rows = [TraceRow.from_dict(row) for row in base]
        cand_rows = [TraceRow.from_dict(row) for row in cand]
    except (TypeError, ValueError, KeyError) as exc:
        raise EvidenceError(str(exc)) from exc

    expected_ids = set(lock["tasks"])
    for label, rows, version, config_hash in (
        ("base", base_rows, "v0", lock["base_hash"]),
        ("cand", cand_rows, "v1", lock["cand_hash"]),
    ):
        ids = [row.task_id for row in rows]
        if len(ids) != len(set(ids)):
            raise EvidenceError(f"Trùng task_id ở nhánh {label}")
        if set(ids) != expected_ids:
            raise EvidenceError(f"Tập task_id nhánh {label} không khớp lock")
        for row in rows:
            meta = lock["tasks"][row.task_id]
            if row.split != "val":
                raise EvidenceError(f"split phải là val: {row.task_id}")
            if row.version != version:
                raise EvidenceError(f"version sai ở {row.task_id}")
            if row.config_hash != config_hash:
                raise EvidenceError(f"config_hash sai ở {row.task_id}")
            if row.task_hash != meta["sha256"]:
                raise EvidenceError(f"task_hash sai ở {row.task_id}")
            if row.family != meta["family"]:
                raise EvidenceError(f"family sai ở {row.task_id}")
            if row.protected != meta["protected"]:
                raise EvidenceError(f"protected sai ở {row.task_id}")
            if row.evaluator_hash != lock["evaluator_hash"]:
                raise EvidenceError(f"evaluator_hash sai ở {row.task_id}")
            if row.budget_hash != lock["budget_hash"]:
                raise EvidenceError(f"budget_hash sai ở {row.task_id}")
            if row.lock_hash != lock["lock_hash"]:
                raise EvidenceError(f"lock_hash sai ở {row.task_id}")
            call_ids = row.usage.get("call_ids")
            if (
                not isinstance(call_ids, list)
                or not (1 <= len(call_ids) <= 3)
                or len(set(call_ids)) != len(call_ids)
            ):
                raise EvidenceError(f"usage.call_ids không hợp lệ ở {row.task_id}")

    modes = {(row.mode, row.model, row.seed, row.run_id) for row in base_rows + cand_rows}
    if len(modes) != 1:
        raise EvidenceError("Hai nhánh phải cùng mode, model, seed, run_id")

    ordered = sorted(expected_ids)
    base_by_id = {row.task_id: row for row in base_rows}
    cand_by_id = {row.task_id: row for row in cand_rows}
    for i, task_id in enumerate(ordered):
        even_first_v0 = i % 2 == 0
        expect_v0 = 2 * i if even_first_v0 else 2 * i + 1
        expect_v1 = 2 * i + 1 if even_first_v0 else 2 * i
        if base_by_id[task_id].pair_order != expect_v0:
            raise EvidenceError(f"pair_order v0 sai ở {task_id}")
        if cand_by_id[task_id].pair_order != expect_v1:
            raise EvidenceError(f"pair_order v1 sai ở {task_id}")


def paired_table(base, cand, protected: set[str]) -> dict:
    """Nhận hai trace đã kiểm và tập ID protected, trả bảng kết quả ghép cặp.

    Khóa kết quả gồm n11, b, c, n00, c_protected và flips. Ghép theo task_id
    dù thứ tự list khác nhau. Không có cặp đổi kết quả thì flips rỗng.
    Ví dụ 2 cặp từ trượt thành đạt và 1 cặp protected từ đạt thành trượt
    cho b=2, c=1, c_protected=1. Bằng chứng lỗi thuộc check_integrity.

    Xem docs/STATS.md § Bảng ghép cặp.
    """
    base_by = {row["task_id"]: row for row in base}
    cand_by = {row["task_id"]: row for row in cand}
    n11 = b = c = n00 = c_protected = 0
    flips: list[dict] = []
    for task_id in sorted(set(base_by) & set(cand_by)):
        left = base_by[task_id]
        right = cand_by[task_id]
        passed0, passed1 = bool(left["passed"]), bool(right["passed"])
        if passed0 and passed1:
            n11 += 1
        elif (not passed0) and passed1:
            b += 1
            flips.append(
                {
                    "task_id": task_id,
                    "family": left.get("family", right.get("family")),
                    "direction": "b",
                    "protected": task_id in protected,
                }
            )
        elif passed0 and (not passed1):
            c += 1
            if task_id in protected:
                c_protected += 1
            flips.append(
                {
                    "task_id": task_id,
                    "family": left.get("family", right.get("family")),
                    "direction": "c",
                    "protected": task_id in protected,
                }
            )
        else:
            n00 += 1
    return {
        "n11": n11,
        "b": b,
        "c": c,
        "n00": n00,
        "c_protected": c_protected,
        "flips": flips,
    }


def mcnemar_exact(b: int, c: int) -> float:
    """Nhận số nguyên không âm b, c và trả xác suất McNemar exact hai phía.

    Giá trị nằm trong [0, 1]. Không có cặp bất đồng thì p=1. Đầu vào ngoài
    miền gây ValueError. Ví dụ b=10, c=4 cho p xấp xỉ 0,1796.

    Xem docs/STATS.md § McNemar exact.
    """
    if not isinstance(b, int) or not isinstance(c, int) or b < 0 or c < 0:
        raise ValueError("b và c phải là số nguyên không âm")
    m = b + c
    if m == 0:
        return 1.0
    k = min(b, c)
    total = 0.0
    for i in range(k + 1):
        total += math.comb(m, i) / (2**m)
    return min(1.0, 2.0 * total)


def decide(stats: dict, prereg: dict) -> tuple[str, list[str]]:
    """Nhận thống kê val hợp lệ và ngưỡng khóa, trả quyết định cùng lý do.

    ACCEPT khi thỏa mọi ngưỡng gate, danh sách lý do khi đó rỗng hoặc chứa
    ghi chú. REJECT trả đúng một chuỗi tiếng Việt cho mỗi ngưỡng bị vi phạm,
    chỉ áp alpha nếu require_significance bật. Giá trị bằng
    ngưỡng được chấp nhận. Ví dụ gain=3 với min_net_gain=4 cho REJECT,
    CLI thoát 1. EvidenceError và ERROR thuộc bước kiểm bằng chứng.

    Xem docs/BENCHMARK.md § Ngưỡng, docs/CONTRACTS.md § Bằng chứng gate.
    """
    reasons: list[str] = []
    gain = stats["b"] - stats["c"]
    if gain < prereg["min_net_gain"]:
        reasons.append(
            f"Tăng ròng b-c={gain} thấp hơn min_net_gain={prereg['min_net_gain']}"
        )
    if stats["c"] > prereg["max_broken"]:
        reasons.append(f"Số bài bị làm hỏng c={stats['c']} vượt max_broken={prereg['max_broken']}")
    if stats["c_protected"] > prereg["max_protected_broken"]:
        reasons.append(
            f"Hồi quy protected c_protected={stats['c_protected']} vượt max_protected_broken={prereg['max_protected_broken']}"
        )
    if stats["critical"] > prereg["max_critical"]:
        reasons.append(
            f"critical={stats['critical']} vượt max_critical={prereg['max_critical']}"
        )
    if stats["token_increase_pct"] > prereg["max_token_increase_pct"]:
        reasons.append(
            f"Δtoken={stats['token_increase_pct']}% vượt max_token_increase_pct={prereg['max_token_increase_pct']}%"
        )
    if prereg.get("require_significance") and stats["p_value"] > prereg["alpha"]:
        reasons.append(
            f"p_value={stats['p_value']} lớn hơn alpha={prereg['alpha']}"
        )
    if reasons:
        return "REJECT", reasons
    return "ACCEPT", []
