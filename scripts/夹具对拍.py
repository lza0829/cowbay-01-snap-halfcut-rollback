#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""夹具卷号分袋十六进制对拍：SHA256SUMS 字节清单 + 袋内层哈希。

用法：
  python3 scripts/夹具对拍.py                 # 对拍默认 fixtures/snap_half
  python3 scripts/夹具对拍.py <袋根目录>
  python3 scripts/夹具对拍.py --更新哈希      # 重算层哈希并重建 SHA256SUMS
"""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from app.modules.快照半截回滚 import 夹具  # noqa: E402


def main() -> int:
    参数 = sys.argv[1:]
    更新 = "--更新哈希" in 参数
    位置 = [a for a in 参数 if not a.startswith("--")]
    根 = Path(位置[0]) if 位置 else None

    if 更新:
        改 = 夹具.更新袋哈希(根)
        print(f"已重算 {len(改)} 个袋的层哈希并重建 {夹具.清单路径(根)}")

    ok, 报告 = 夹具.对拍全部(根)
    print("\n".join(报告))
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
