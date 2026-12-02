"""缆绳计量与对账计算（被报告/手册接口调用）。"""
from __future__ import annotations

import math
from typing import Any

from backend.domain_ref import meters_to_kg, suggest_break_kn, twist_multiplier


def reel_mass(length_m: float, diameter_mm: float, fiber: str) -> dict[str, Any]:
    density = {
        "PA6": 1.14,
        "PET": 1.38,
        "PP": 0.91,
        "HMPE": 0.97,
        "ARAMID": 1.44,
    }.get(fiber.upper(), 1.0)
    kg = meters_to_kg(length_m, diameter_mm, density)
    return {
        "length_m": length_m,
        "diameter_mm": diameter_mm,
        "fiber": fiber,
        "density": density,
        "mass_kg": kg,
    }


def packing_factor(reels: list[dict[str, Any]], bay_capacity: int) -> dict[str, Any]:
    n = len(reels)
    return {
        "reel_count": n,
        "bay_capacity": bay_capacity,
        "fill_ratio": round(n / bay_capacity, 3) if bay_capacity else None,
        "over_capacity": n > bay_capacity if bay_capacity else False,
    }


def twist_health(target_tpi: float, readings: list[float]) -> dict[str, Any]:
    if not readings:
        return {"ok": False, "reason": "无读数", "cv": None, "avg": None}
    avg = sum(readings) / len(readings)
    var = sum((x - avg) ** 2 for x in readings) / len(readings)
    cv = math.sqrt(var) / avg if avg else 999
    ok = abs(avg - target_tpi) / target_tpi <= 0.08 and cv <= 0.05
    return {
        "ok": ok,
        "avg": round(avg, 3),
        "cv": round(cv, 4),
        "target": target_tpi,
        "n": len(readings),
        "multiplier": twist_multiplier(avg, 16.0),
    }


def shipping_plan(residual_m: float, cut_requests: list[float]) -> dict[str, Any]:
    left = residual_m
    accepted: list[float] = []
    rejected: list[float] = []
    for c in cut_requests:
        if c <= left + 1e-9:
            accepted.append(c)
            left -= c
        else:
            rejected.append(c)
    return {
        "start_residual_m": residual_m,
        "accepted": accepted,
        "rejected": rejected,
        "end_residual_m": round(left, 2),
    }


def compare_to_suggest(diameter_mm: float, fiber: str, actual_break_kn: float) -> dict[str, Any]:
    sug = suggest_break_kn(diameter_mm, fiber)
    if sug is None:
        return {"suggest_kn": None, "actual_kn": actual_break_kn, "ratio": None}
    return {
        "suggest_kn": sug,
        "actual_kn": actual_break_kn,
        "ratio": round(actual_break_kn / sug, 3) if sug else None,
        "above_suggest": actual_break_kn >= sug * 0.95,
    }


def batch_rollforward(
    opening_m: float, produced_m: float, shipped_m: float, scrap_m: float
) -> dict[str, Any]:
    closing = opening_m + produced_m - shipped_m - scrap_m
    return {
        "opening_m": opening_m,
        "produced_m": produced_m,
        "shipped_m": shipped_m,
        "scrap_m": scrap_m,
        "closing_m": round(closing, 2),
        "balanced": closing >= -1e-6,
    }


# 预置场景卡（前端手册可展示）
SCENARIO_CARDS: list[dict[str, Any]] = [
    {
        "id": "SC-01",
        "title": "未锁批开机次",
        "expect": "拒绝",
        "hint": "先锁定配组再开捻绳机次",
    },
    {
        "id": "SC-02",
        "title": "未结批正式检",
        "expect": "拒绝",
        "hint": "结批或改走影子检定",
    },
    {
        "id": "SC-03",
        "title": "无合格检裁切",
        "expect": "拒绝",
        "hint": "先出合格正式破断检",
    },
    {
        "id": "SC-04",
        "title": "超余长裁切",
        "expect": "拒绝",
        "hint": "裁切米不得超过卷盘余长",
    },
    {
        "id": "SC-05",
        "title": "影子检升正",
        "expect": "结批后可升正",
        "hint": "升正时校验机次已结批",
    },
    {
        "id": "SC-06",
        "title": "扭矩仪未接读数",
        "expect": "拒绝",
        "hint": "空桩 fail-closed",
    },
]


def scenarios() -> list[dict[str, Any]]:
    return list(SCENARIO_CARDS)
