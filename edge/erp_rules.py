"""فحوصات الـ ERP نفسه: عمليات غلط / ناقصة / مش مكتملة / مشبوهة.
كل نتيجة = (الفئة، الأولوية، السبب) للمراجعة البشرية فقط، مش اتهام.
القيم الافتراضية مبدئية وتتظبط من general.erp_audit.rules في factory_config.yaml.
"""
from __future__ import annotations

import json
import math
from datetime import datetime, timedelta

DEFAULT_RULES = {
    "required_fields": {
        "stock_withdrawal": ["employee_id", "item_id", "quantity", "reference", "approved_by"],
        "stock_adjustment": ["item_id", "quantity", "reason"],
        "invoice_created": ["customer_id", "reference", "amount"],
        "invoice_deleted": ["reference", "reason"],
        "price_changed": ["item_id", "unit_price", "reason"],
        "permit_created": ["employee_id", "reference"],
    },
    "price_deviation_ratio": 0.30,
    "approval_threshold_qty": 100,
    "split_window_minutes": 60,
    "split_min_count": 3,
    "duplicate_window_minutes": 10,
    "process_chains": {"PO": ["permit_created", "approval_granted", "stock_withdrawal", "goods_received"]},
    "max_open_hours": 24,
    "closed_edit_actions": ["stock_adjustment", "invoice_deleted", "price_changed", "invoice_edited"],
}

HIGH, MED, LOW = "high", "medium", "low"


def merged(cfg: dict | None) -> dict:
    r = dict(DEFAULT_RULES)
    r.update(cfg or {})
    return r


def _num(v):
    try:
        n = float(v)
        return n if math.isfinite(n) else None
    except (TypeError, ValueError):
        return None


def check_wrong(ev: dict, master: dict | None = None) -> list[tuple]:
    out, rules = [], ev.get("_rules", DEFAULT_RULES)
    q = _num(ev.get("quantity"))
    if ev.get("quantity") is not None and (q is None or q <= 0) and ev["action"] != "stock_adjustment":
        out.append(("wrong", HIGH, "كمية صفر أو سالبة أو مش رقم"))
    bal = _num(ev.get("stock_balance"))
    if ev["action"] == "stock_withdrawal" and q and bal is not None and q > bal:
        out.append(("wrong", HIGH, "الكمية المصروفة أكبر من رصيد المخزن"))
    price, avg = _num(ev.get("unit_price")), _num(ev.get("avg_price"))
    if price is not None and avg and abs(price - avg) / avg > float(rules["price_deviation_ratio"]):
        out.append(("wrong", MED, f"السعر بعيد عن متوسط الصنف بأكتر من {int(float(rules['price_deviation_ratio'])*100)}%"))
    if master:
        for key, label in (("item_id", "الصنف"), ("employee_id", "الموظف"), ("zone", "المخزن/المنطقة")):
            known = master.get(key)
            if known and ev.get(key) and ev[key] not in known:
                out.append(("wrong", MED, f"{label} مش موجود في البيانات الأساسية"))
    return out


def check_missing(ev: dict) -> list[tuple]:
    rules = ev.get("_rules", DEFAULT_RULES)
    need = rules["required_fields"].get(ev["action"], [])
    miss = [f for f in need if ev.get(f) is None or (isinstance(ev.get(f), str) and not ev[f].strip())]
    if ev["action"] == "stock_withdrawal" and "approved_by" in miss:
        q = _num(ev.get("quantity")) or 0
        if q < float(rules["approval_threshold_qty"]):
            miss.remove("approved_by")
    return [("missing", MED, "بيانات ناقصة: " + ", ".join(miss))] if miss else []


def check_suspicious(ev: dict, history: list[dict]) -> list[tuple]:
    out, rules = [], ev.get("_rules", DEFAULT_RULES)
    if ev.get("approved_by") and ev.get("approved_by") in (ev.get("requested_by"), ev.get("user_id")):
        out.append(("suspicious", HIGH, "نفس الشخص طلب العملية ووافق عليها"))
    if ev.get("reference_status") == "closed" and ev["action"] in rules["closed_edit_actions"]:
        out.append(("suspicious", HIGH, "تعديل أو حذف بعد قفل العملية"))
    at = datetime.fromisoformat(ev["at"])
    who = ev.get("employee_id") or ev.get("user_id")
    item = ev.get("item_id")
    q = _num(ev.get("quantity"))
    dup_lo = at - timedelta(minutes=float(rules["duplicate_window_minutes"]))
    split_lo = at - timedelta(minutes=float(rules["split_window_minutes"]))
    small = []
    thr = float(rules["approval_threshold_qty"])
    duplicate = False
    for h in history:
        if h["id"] == ev["id"]:
            continue
        t = datetime.fromisoformat(h["at"])
        if h.get("action") != ev["action"] or t > at:
            continue
        same_actor = bool(who) and (h.get("employee_id") or h.get("user_id")) == who
        same_item = bool(item) and h.get("item_id") == item
        hq = _num(h.get("quantity"))
        # Missing fields are not evidence of a match. Different document types
        # require their own reliable identity, not a null item and null quantity.
        stock_match = (ev["action"] in {"stock_withdrawal", "stock_adjustment"}
                       and same_actor and same_item and q is not None and hq == q)
        invoice_match = (ev["action"] == "invoice_created" and bool(ev.get("reference"))
                         and h.get("reference") == ev["reference"] and bool(ev.get("customer_id"))
                         and h.get("customer_id") == ev["customer_id"]
                         and _num(ev.get("amount")) is not None
                         and _num(h.get("amount")) == _num(ev.get("amount")))
        if dup_lo <= t and (stock_match or invoice_match):
            duplicate = True
        if (ev["action"] == "stock_withdrawal" and split_lo <= t
                and same_actor and same_item and hq is not None and 0 < hq < thr):
            small.append(hq)
    if duplicate:
        out.append(("suspicious", MED, "عمليات متشابهة خلال فترة قصيرة، تحتاج مراجعة"))
    if (ev["action"] == "stock_withdrawal" and q is not None and 0 < q < thr
            and len(small) + 1 >= int(rules["split_min_count"]) and sum(small) + q >= thr):
        out.append(("suspicious", HIGH, "صرف كميات صغيرة متكررة تجاوز مجموعها حد الموافقة، يحتاج مراجعة"))
    if ev["action"] == "login" and ev.get("device_known") is False:
        out.append(("suspicious", MED, "دخول من جهاز غير معتاد"))
    return out


def check_sequence(ev: dict, prior_actions: list[str]) -> list[tuple]:
    """هل الخطوة دي جت قبل خطواتها السابقة في سلسلة العملية؟"""
    rules = ev.get("_rules", DEFAULT_RULES)
    for chain in rules["process_chains"].values():
        if ev["action"] in chain:
            idx = chain.index(ev["action"])
            if idx > 0 and chain[idx - 1] not in prior_actions:
                return [("incomplete", HIGH, f"الخطوة {ev['action']} حصلت من غير {chain[idx-1]} قبلها")]
    return []


def stale_processes(refs: dict[str, dict], now: datetime, rules: dict) -> list[tuple]:
    """refs: reference -> {"actions": [...], "last_at": iso}. يرجّع العمليات المفتوحة زيادة عن اللازم."""
    out = []
    limit = timedelta(hours=float(rules["max_open_hours"]))
    for ref, info in refs.items():
        acts = info["actions"]
        for chain in rules["process_chains"].values():
            if any(a in chain for a in acts) and chain[-1] not in acts:
                if now - datetime.fromisoformat(info["last_at"]) > limit:
                    out.append((ref, ("incomplete", MED,
                                f"العملية {ref} مفتوحة أكتر من {rules['max_open_hours']} ساعة ولم تكتمل")))
                break
    return out


def evaluate(ev: dict, history: list[dict], master: dict | None, rules: dict) -> list[tuple]:
    ev = {**ev, "_rules": rules}
    # The bridge normalizes all received timestamps to UTC. A future action
    # arriving first cannot satisfy the prerequisites of an older event.
    at = datetime.fromisoformat(ev["at"])
    prior = [h["action"] for h in history if ev.get("reference")
             and h.get("reference") == ev.get("reference") and h["id"] != ev["id"]
             and datetime.fromisoformat(h["at"]) <= at]
    res = check_wrong(ev, master) + check_missing(ev) + check_suspicious(ev, history)
    if ev.get("reference"):
        res += check_sequence(ev, prior)
    return res


def load_master(path: str | None) -> dict | None:
    if not path:
        return None
    try:
        with open(path, encoding="utf-8") as f:
            d = json.load(f)
        return {k: set(v) for k, v in d.items()}
    except (OSError, ValueError):
        return None
