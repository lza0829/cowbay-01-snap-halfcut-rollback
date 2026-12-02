#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""演示链：清台 → 打快照正例 → 半截负例注入 → 拉起 → 核证空闲/可点验 → 清残退水位。

默认走服务链（临时库，无需起服务）；加 ``--http http://127.0.0.1:12600``
则驱动正在运行的后端（与前端按钮同一条 HTTP 路）。

    python3 scripts/演示链.py
    python3 scripts/演示链.py --http http://127.0.0.1:12600
"""
from __future__ import annotations

import json
import os
import sys
import tempfile
import urllib.request
from pathlib import Path
from urllib.parse import quote

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))


def 打印证(证: dict, 标题: str) -> None:
    print(f"\n=== {标题} ===")
    print(f"交卷号={证.get('交卷号')}  核对位={证.get('核对位')}  错码={证.get('错码') or '无'}")
    print(f"{'票号':<32}{'快照有无':<8}{'层序':<10}{'核对点':<24}错码")
    for r in 证.get("票证", []):
        print(
            f"{r['票号']:<32}{r['快照有无']:<8}{r['层序']:<10}"
            f"{r['核对点']:<24}{r['错码'] or '—'}"
        )
    汇 = 证.get("汇总", {})
    if 汇:
        print(
            f"计数源：活快照徽={汇.get('活快照')} 层数={汇.get('层数')} "
            f"半截票={汇.get('半截票')} 卷锁占用={汇.get('卷锁占用')}"
        )


def 服务链() -> int:
    数据目录 = tempfile.mkdtemp(prefix="cowbay-演示-")
    os.environ["数据目录"] = 数据目录
    os.environ.setdefault("预置目录", str(ROOT / "fixtures"))
    from app.db import 连接
    from app import seed
    from app.modules import 影卷栈
    from app.modules import 快照半截回滚 as 半

    seed.初始化库()
    c = 连接()
    try:
        print("【1/5 清台】", 影卷栈.演示清台(c)["卷数"], "卷在册")

        print("\n【2/5 打快照正例 · 卷甲 · 正常键】")
        正 = 半.正常打快照(c, "卷甲", 幂等键="正常:演示链:卷甲:正例-01")
        print(f"  票号(交卷号)={正['票号']}")
        print(f"  快照号={正['快照号']}  层号={正['层号']}  层序={正['层序']}（层序与快照号同屏）")
        打印证(半.核证一轮(c, "卷甲"), "正例核证")

        print("\n【3/5 半截负例注入 · snap_half_torn（半截键，簿活层断档+残锁）】")
        注 = 半.注入半截袋(c, "snap_half_torn", "卷甲")
        print(f"  载入袋={注['袋号']} 票={注['票号']} 簿行={注['簿行']} 层行={注['层行']} 卷锁={注['卷锁']}")
        打印证(注["核证"], "半截注入后核证（错配必须点名）")

        print("\n【4/5 拉起核清】隔离假活、清卷锁；残证保留可点验")
        拉 = 半.拉起核清(c, "卷甲")
        print(f"  隔离票={拉['隔离票']}  空闲={拉['空闲']}（卷锁占用={拉['卷锁占用']}）")
        打印证(拉["核证"], "拉起后核证：负例活快照空、错码仍同屏")
        print(f"  总览台活快照徽 = {影卷栈.总览(c)['活快照']}（与核证占用同一计数源；正例那张仍活=1，半截假活=0）")

        print("\n【5/5 半截清残】整票退回打前水位（独立函数）")
        清 = 半.清残(c, 卷号="卷甲")
        print(f"  清残票={清['清残票']} 删除簿={清['删除簿']} 删除层={清['删除层']}")
        打印证(清["核证"], "清残后核证：只剩正例同票对")
        print("\n演示链完成：清台→正例同票绿→半截负例拉起禁假活→核证空闲可点验→清残退水位。")
        return 0
    finally:
        c.close()


def http链(base: str) -> int:
    def call(path: str, body: dict | None = None):
        # 中文路由（/演示清台 等）需百分号编码；浏览器 fetch 会自动做这一步。
        url = base + quote(path, safe="/?=&")
        if body is None:
            with urllib.request.urlopen(url, timeout=10) as r:
                return json.loads(r.read().decode("utf-8"))
        req = urllib.request.Request(
            url, data=json.dumps(body).encode("utf-8"),
            headers={"Content-Type": "application/json"}, method="POST",
        )
        with urllib.request.urlopen(req, timeout=10) as r:
            return json.loads(r.read().decode("utf-8"))

    print("【1/5 清台】", call("/演示清台", {}))
    正 = call("/同票打快照", {"卷号": "卷甲", "幂等键": "正常:演示链:HTTP:正例-01"})
    print(f"【2/5 正例】票={正['票号']} 快照={正['快照号']} 层序={正['层序']}")
    打印证(call("/影卷核")["核证"], "正例核证（/影卷核）")
    注 = call("/半截注入", {"袋": "snap_half_torn", "卷号": "卷甲"})
    打印证(注["核证"], "【3/5】半截注入")
    拉 = call("/半截拉起", {"卷号": "卷甲"})
    print(f"【4/5 拉起】空闲={拉['空闲']} 隔离={拉['隔离票']}")
    打印证(拉["核证"], "拉起后核证")
    print("总览活快照 =", call("/总览")["活快照"])
    清 = call("/半截清残", {"卷号": "卷甲"})
    print(f"【5/5 清残】{清['清残票']}")
    打印证(清["核证"], "清残后核证")
    return 0


def main() -> int:
    if "--http" in sys.argv:
        i = sys.argv.index("--http")
        base = sys.argv[i + 1] if i + 1 < len(sys.argv) and not sys.argv[i + 1].startswith("--") else "http://127.0.0.1:12600"
        return http链(base.rstrip("/"))
    return 服务链()


if __name__ == "__main__":
    raise SystemExit(main())
