"""缆绳行业参考表与计算辅助（页面手册/规格匹配调用）。"""
from __future__ import annotations

from typing import Any

# 常见缆绳直径与建议破断力参考（kN，近似工程表，非认证值）
DIAMETER_BREAK_TABLE: list[dict[str, Any]] = [
    {"diameter_mm": 8, "pa6_kn": 12, "pet_kn": 11, "pp_kn": 9, "hmpe_kn": 28},
    {"diameter_mm": 10, "pa6_kn": 18, "pet_kn": 16, "pp_kn": 13, "hmpe_kn": 42},
    {"diameter_mm": 12, "pa6_kn": 26, "pet_kn": 23, "pp_kn": 18, "hmpe_kn": 58},
    {"diameter_mm": 14, "pa6_kn": 34, "pet_kn": 30, "pp_kn": 24, "hmpe_kn": 76},
    {"diameter_mm": 16, "pa6_kn": 44, "pet_kn": 38, "pp_kn": 30, "hmpe_kn": 96},
    {"diameter_mm": 18, "pa6_kn": 54, "pet_kn": 47, "pp_kn": 37, "hmpe_kn": 118},
    {"diameter_mm": 20, "pa6_kn": 66, "pet_kn": 57, "pp_kn": 45, "hmpe_kn": 142},
    {"diameter_mm": 22, "pa6_kn": 78, "pet_kn": 68, "pp_kn": 53, "hmpe_kn": 168},
    {"diameter_mm": 24, "pa6_kn": 92, "pet_kn": 80, "pp_kn": 62, "hmpe_kn": 196},
    {"diameter_mm": 28, "pa6_kn": 120, "pet_kn": 105, "pp_kn": 80, "hmpe_kn": 255},
    {"diameter_mm": 32, "pa6_kn": 152, "pet_kn": 132, "pp_kn": 100, "hmpe_kn": 320},
    {"diameter_mm": 36, "pa6_kn": 188, "pet_kn": 162, "pp_kn": 122, "hmpe_kn": 390},
    {"diameter_mm": 40, "pa6_kn": 228, "pet_kn": 196, "pp_kn": 148, "hmpe_kn": 470},
]

TWIST_PROCESS_STEPS = [
    {"step": 1, "name": "并线", "desc": "多股单丝并成股线，核对锭数与张力一致。"},
    {"step": 2, "name": "初捻", "desc": "股线加捻至目标捻度的七成，观察气圈稳定。"},
    {"step": 3, "name": "复捻", "desc": "合股成绳，记录瞬时捻度与张力。"},
    {"step": 4, "name": "定型", "desc": "热定型或冷定型，稳定捻回。"},
    {"step": 5, "name": "卷盘", "desc": "按米长计量落盘，写入卷盘台账。"},
    {"step": 6, "name": "破断抽检", "desc": "按卷抽样夹具破断，分级入库。"},
    {"step": 7, "name": "裁切发运", "desc": "按订单米长裁切，扣减余长。"},
]

DEFECT_CODES = [
    {"code": "D01", "name": "起毛", "action": "降级或复检"},
    {"code": "D02", "name": "捻度不均", "action": "禁正式检前复跑读数"},
    {"code": "D03", "name": "接头过多", "action": "截断分卷"},
    {"code": "D04", "name": "油污", "action": "隔离清洗"},
    {"code": "D05", "name": "直径超差", "action": "禁发运"},
    {"code": "D06", "name": "伸长超标", "action": "判不合格"},
    {"code": "D07", "name": "色差", "action": "分拣另置"},
    {"code": "D08", "name": "芯线外露", "action": "返工"},
]

CUSTOMER_SEGMENTS = [
    {"seg": "港作系泊", "prefer": ["PA6", "PET"], "note": "耐磨耐盐雾"},
    {"seg": "渔业拖网", "prefer": ["PP", "PA6"], "note": "浮力与耐海水"},
    {"seg": "电力牵引", "prefer": ["HMPE", "ARAMID"], "note": "高强轻质"},
    {"seg": "建筑吊装", "prefer": ["HMPE", "PET"], "note": "低伸长"},
    {"seg": "救援绳", "prefer": ["PA6", "ARAMID"], "note": "冲击吸收"},
]


def suggest_break_kn(diameter_mm: float, fiber: str) -> float | None:
    key = {
        "PA6": "pa6_kn",
        "PET": "pet_kn",
        "PP": "pp_kn",
        "HMPE": "hmpe_kn",
        "ARAMID": "hmpe_kn",
    }.get(fiber.upper())
    if not key:
        return None
    best = None
    best_gap = 1e9
    for row in DIAMETER_BREAK_TABLE:
        gap = abs(float(row["diameter_mm"]) - float(diameter_mm))
        if gap < best_gap:
            best_gap = gap
            best = float(row[key])
    return best


def meters_to_kg(meters: float, diameter_mm: float, density: float = 0.91) -> float:
    """按圆截面近似估算重量（演示用）。"""
    r = diameter_mm / 2000.0  # m
    volume = 3.1415926535 * r * r * meters
    return round(volume * density * 1000.0, 3)


def twist_multiplier(tpi: float, diameter_mm: float) -> float:
    """捻系数示意：捻度 × 根号直径。"""
    if diameter_mm <= 0:
        return 0.0
    return round(tpi * (diameter_mm ** 0.5), 3)


def elongation_band(grade: str) -> tuple[float, float]:
    bands = {
        "特级": (0.0, 12.0),
        "一级": (0.0, 14.0),
        "合格": (0.0, 16.0),
        "不合格": (16.0, 99.0),
    }
    return bands.get(grade, (0.0, 99.0))


def process_checklist() -> list[dict[str, Any]]:
    return [
        {**step, "required_fields": _fields_for(step["step"])}
        for step in TWIST_PROCESS_STEPS
    ]


def _fields_for(step: int) -> list[str]:
    mapping = {
        1: ["lot_code", "spool_codes"],
        2: ["target_tpi", "tension_n"],
        3: ["tpi_value", "machine_code"],
        4: ["note"],
        5: ["reel_code", "length_m", "diameter_mm"],
        6: ["break_kn", "elongation_pct", "grade"],
        7: ["cut_m", "dest", "order_code"],
    }
    return mapping.get(step, [])


def reference_pack() -> dict[str, Any]:
    return {
        "diameter_break_table": DIAMETER_BREAK_TABLE,
        "process_steps": TWIST_PROCESS_STEPS,
        "defect_codes": DEFECT_CODES,
        "customer_segments": CUSTOMER_SEGMENTS,
        "checklist": process_checklist(),
    }


def explain_grade(break_kn: float, elongation_pct: float) -> dict[str, Any]:
    from backend.rules import grade_from_break

    g = grade_from_break(break_kn, elongation_pct)
    lo, hi = elongation_band(g)
    return {
        "grade": g,
        "break_kn": break_kn,
        "elongation_pct": elongation_pct,
        "elongation_band": [lo, hi],
        "pass_ship": g != "不合格",
    }
