# -*- coding: utf-8 -*-
"""测试共用：卷号分袋夹具定位/读取（与 scripts/夹具对拍.py 同一套哈希规则）。

pytest 以 prepend 导入模式把本目录加入 sys.path，测试文件可直接 ``from 夹具袋 import ...``。
"""
from __future__ import annotations

import json
from pathlib import Path

# backend/tests/夹具袋.py -> parents[1] = backend ; parents[2] = 仓库根 /workspace
FIX根 = Path(__file__).resolve().parents[2] / "fixtures" / "snap_half"

# 全部撕裂负袋（卷号, 袋名），snap_half_ok 是正袋不在此列。
撕裂袋清单 = [
    ("卷甲", "snap_half_torn"),
    ("卷甲", "层落成功快照回滚"),
    ("卷甲", "快照落成功层回滚"),
    ("卷甲", "半截与正常打交错"),
    ("卷乙", "snap_half_torn"),
    ("卷乙", "邻卷半截票串本卷"),
]


def 袋路径(袋名: str, 卷号: str | None = None, 根: Path | str | None = None) -> Path:
    根 = Path(根) if 根 else FIX根
    if 袋名.endswith(".json"):
        袋名 = 袋名[:-5]
    if 卷号:
        直 = 根 / 卷号 / f"{袋名}.json"
        if 直.exists():
            return 直
    命中 = sorted(根.glob(f"*/{袋名}.json"))
    if 卷号:
        卷命中 = [p for p in 命中 if p.parent.name == 卷号]
        if 卷命中:
            return 卷命中[0]
    if len(命中) == 1:
        return 命中[0]
    raise FileNotFoundError(f"夹具袋定位失败: {袋名} 卷号={卷号} 根={根} 命中={命中}")


def 读袋(路径: Path | str) -> dict:
    return json.loads(Path(路径).read_text(encoding="utf-8"))
