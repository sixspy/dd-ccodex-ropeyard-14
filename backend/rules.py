"""缆绳捻制业务不变量与分级口径。"""
from __future__ import annotations

from typing import Any


class RuleError(ValueError):
    """业务拒绝。"""


GRADE_BANDS = (
    ("特级", 48.0, 12.0),
    ("一级", 40.0, 14.0),
    ("合格", 32.0, 16.0),
)


def grade_from_break(break_kn: float, elongation_pct: float) -> str:
    for name, min_kn, max_el in GRADE_BANDS:
        if break_kn >= min_kn and elongation_pct <= max_el:
            return name
    return "不合格"


def assert_lot_locked_for_run(lot: dict[str, Any] | None) -> None:
    if not lot:
        raise RuleError("纱锭批不存在")
    if not int(lot.get("locked") or 0):
        raise RuleError("纱锭批未锁定，禁止开捻绳机次")


def assert_lot_unlocked_for_edit(lot: dict[str, Any] | None) -> None:
    if not lot:
        raise RuleError("纱锭批不存在")
    if int(lot.get("locked") or 0):
        raise RuleError("纱锭批已锁定，禁止改配组或纤度")


def assert_run_open_for_reading(run: dict[str, Any] | None) -> None:
    if not run:
        raise RuleError("机次不存在")
    if int(run.get("closed") or 0):
        raise RuleError("机次已结批，禁止补记捻度读数")


def assert_run_closed_for_proof(run: dict[str, Any] | None) -> None:
    if not run:
        raise RuleError("机次不存在")
    if not int(run.get("closed") or 0):
        raise RuleError("机次未结批，禁止出具正式破断检定")


def assert_reel_belongs_run(reel: dict[str, Any] | None, run_id: int) -> None:
    if not reel:
        raise RuleError("卷盘不存在")
    if int(reel["run_id"]) != int(run_id):
        raise RuleError("卷盘与机次不匹配")


def assert_cut_within_residual(reel: dict[str, Any] | None, cut_m: float) -> None:
    if not reel:
        raise RuleError("卷盘不存在")
    if cut_m <= 0:
        raise RuleError("裁切长度必须大于零")
    if float(reel["residual_m"]) + 1e-9 < float(cut_m):
        raise RuleError("裁切长度超过卷盘余长")


def assert_proof_grade_ok(grade: str) -> None:
    if grade == "不合格":
        raise RuleError("不合格卷盘禁止进入裁切发运")


def tpi_deviation(target: float, value: float) -> float:
    if target <= 0:
        return 999.0
    return abs(value - target) / target


def assert_tpi_sane(target: float, value: float, max_dev: float = 0.18) -> None:
    if value <= 0:
        raise RuleError("捻度读数无效")
    if tpi_deviation(target, value) > max_dev:
        raise RuleError("捻度偏离目标超过允许带")


def bay_has_room(bay: dict[str, Any] | None) -> None:
    if not bay:
        raise RuleError("线架货位不存在")
    if int(bay["occupied"]) >= int(bay["capacity"]):
        raise RuleError("线架货位已满")


# 行业说明文本（页面与手册引用，避免空壳）
DOMAIN_BLURB = """
缆绳捻制台覆盖纱锭配组、捻绳机次、破断拉力检定、卷盘余长与裁切发运。
配组锁定后纤度与纤维种类不得改口；机次结批后禁止补记捻度；
正式破断检定必须绑定已结批机次与所属卷盘；裁切发运扣减卷盘余长，
余长不足整笔拒绝。外置扭矩仪与线密度仪为空桩，未接通不得用缓存顶替实测。
"""

FIBER_NOTES = {
    "PA6": "锦纶六，耐磨，常作系泊缆芯。",
    "PET": "涤纶，低伸长，适合静载缆。",
    "PP": "丙纶，轻于水，浮力缆常用。",
    "HMPE": "超高分子量聚乙烯，高强轻质。",
    "ARAMID": "芳纶，耐温，特种吊装。",
}

MACHINE_HINTS = [
    "双捻机开机前核对锭脚张力弹簧是否同批。",
    "环锭机停车后须排空导丝器积屑再结批。",
    "搓绳机换向点附近禁止人工补记瞬时捻度。",
    "并线机喂入端余纱不足五十米不得开新机次。",
]

PROOF_HINTS = [
    "破断检夹具钳口间距按直径八倍取值。",
    "伸长率按标距段相对伸长计，不作全长估算。",
    "同卷盘二十四小时内正式检定至多一笔。",
    "不合格卷盘可开复检但不得进入裁切发运。",
]


def handbook_sections() -> list[dict[str, str]]:
    return [
        {"title": "配组锁定", "body": "锁定后禁止改纤维与纤度；未锁定禁止开机次。"},
        {"title": "机次结批", "body": "结批后捻度读数只读；正式破断检必须引用结批机次。"},
        {"title": "破断分级", "body": "特级/一级/合格按破断力与伸长率双门槛；不合格禁裁切。"},
        {"title": "裁切扣减", "body": "裁切长度不得超过余长；正式单立即扣减，影子单升正时扣减。"},
        {"title": "空桩桥", "body": "扭矩仪与线密度仪未接通时，禁止用上次缓存冒充本机次实测。"},
        {"title": "线架货位", "body": "卷盘入架占用容量；发运清空后释放占用。"},
    ]
