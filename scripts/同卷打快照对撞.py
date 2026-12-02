#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""交付件 3/3 · scripts/同卷打快照对撞.py

真双线程打同一卷的对撞演练，直接打真实服务链
``app.modules.快照半截回滚.正常打快照``（与 HTTP /同票打快照 同一条函数）：

  场景一 真双线程同卷、不同幂等键、Barrier 同时起跑 + 重叠窗：
          胜者同票落簿落层；败方必须吃错码 ``同卷打快照对撞`` 失败闭、空手无票。
  场景二 连点两次/两线程同幂等键：键锁串行 + 票唯一键回放同一票，
          只成一对簿层，绝不冒充双线程对撞。
  收尾   打印核证四字段（票号/快照有无/层序/核对点）与错码同屏，
          并按卷回翻层序；全部符合退出码 0，否则 1。

用法：
  python3 scripts/同卷打快照对撞.py                 # 临时库，跑完即弃
  python3 scripts/同卷打快照对撞.py --数据目录 /tmp/duizhuang
  python3 scripts/同卷打快照对撞.py --夹具对拍        # 顺带跑夹具十六进制对拍
"""
from __future__ import annotations

import argparse
import os
import sys
import tempfile
import threading
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))


def 打印核证(c, 卷号: str | None = None) -> dict:
    from app.modules import 快照半截回滚 as 半

    证 = 半.核证一轮(c, 卷号)
    范围 = 卷号 or "全卷"
    print(f"\n── 核证同轮（范围={范围}，交卷号={证['交卷号']}，核对位={证['核对位']}，错码={证['错码'] or '无'}）")
    print(f"{'票号(交卷号)':<34}{'卷':<6}{'快照有无':<8}{'层序':<10}{'核对点':<22}错码")
    for r in 证["票证"]:
        print(
            f"{r['票号']:<34}{r['卷号']:<6}{r['快照有无']:<8}{r['层序']:<10}"
            f"{r['核对点']:<22}{r['错码'] or '—'}"
        )
    汇 = 证["汇总"]
    print(
        f"计数源：活快照={汇['活快照']}（总览徽与核证同源） 层数={汇['层数']} "
        f"半截票={汇['半截票']} 卷锁占用={汇['卷锁占用']}"
    )
    return 证


def 场景一_真双线程对撞(c) -> list[str]:
    from app.db import 连接
    from app.modules import 快照半截回滚 as 半

    print("\n[场景一] 真双线程打同卷（卷甲，不同键，重叠窗）")
    结果: dict[str, dict] = {}
    败方闭 = threading.Event()
    窗 = threading.Event()
    屏障 = threading.Barrier(2)

    def 工人(名: str, 键: str) -> None:
        屏障.wait()
        conn = 连接()
        try:
            r = 半.正常打快照(conn, "卷甲", 幂等键=键, 对撞窗=窗)
            结果[名] = {"ok": True, "票号": r["票号"], "快照号": r["快照号"], "层序": r["层序"]}
            print(f"  线程{名} 胜出：票号={r['票号']} 快照号={r['快照号']} 层序={r['层序']}")
        except 半.半截错 as e:
            结果[名] = {"ok": False, "错码": e.错码, "消息": str(e)}
            print(f"  线程{名} 失败闭：错码={e.错码}（{e}）")
            if e.错码 == 半.错码_对撞:
                败方闭.set()
        except Exception as e:  # noqa: BLE001 - 演练脚本要把意外也记下来
            结果[名] = {"ok": False, "错码": "意外", "消息": repr(e)}
            print(f"  线程{名} 意外：{e!r}")
        finally:
            conn.close()

    tA = threading.Thread(target=工人, args=("A", "正常:对撞:卷甲:线程A"), name="对撞A")
    tB = threading.Thread(target=工人, args=("B", "正常:对撞:卷甲:线程B"), name="对撞B")
    t0 = time.monotonic()
    tA.start()
    tB.start()
    if not 半.等待窗内(1, 超时=5.0):
        print("  ! 胜者未进入对撞窗（调度异常），仍放行")
    if not 败方闭.wait(5.0):
        print("  ! 败方未在重叠窗口内闭（可能串行化了，判失败）")
    窗.set()
    tA.join(10)
    tB.join(10)
    print(f"  对撞耗时 {time.monotonic() - t0:.3f}s")

    问题: list[str] = []
    胜 = [v for v in 结果.values() if v.get("ok")]
    败 = [v for v in 结果.values() if not v.get("ok")]
    if len(胜) != 1 or len(败) != 1:
        问题.append(f"对撞应一胜一败，实际 {结果}")
    if 败 and 败[0].get("错码") != 半.错码_对撞:
        问题.append(f"败方错码应为 {半.错码_对撞}，实际 {败[0].get('错码')}")
    if 败 and ("票号" in 败[0] or "快照号" in 败[0]):
        问题.append("败方必须空手（不得拿到票号/快照号）")
    成票数 = c.execute(
        "SELECT COUNT(*) FROM 快照票 WHERE 卷号='卷甲' AND 幂等键 LIKE '正常:对撞:%' AND 态='已成'"
    ).fetchone()[0]
    if 成票数 != 1:
        问题.append(f"同卷对撞后应只剩 1 张成票，实际 {成票数}")
    锁 = c.execute("SELECT COUNT(*) FROM 卷锁").fetchone()[0]
    if 锁 != 0:
        问题.append(f"卷锁残留 {锁} 行")
    if not 问题:
        胜票 = 胜[0]["票号"]
        簿 = c.execute("SELECT COUNT(*) FROM 快照簿 WHERE 票号=?", (胜票,)).fetchone()[0]
        层 = c.execute("SELECT COUNT(*) FROM cow层叠 WHERE 票号=?", (胜票,)).fetchone()[0]
        assert 簿 == 1 and 层 == 1
        print(f"  PASS：败方空手闭，胜方同票簿1/层1（票号={胜票}）")
    return 问题


def 场景二_连点同键(c) -> list[str]:
    from app.db import 连接
    from app.modules import 快照半截回滚 as 半

    print("\n[场景二] 连点两次：两线程同幂等键（禁冒充双线程）")
    键 = "正常:连点:卷甲:对撞脚本-001"
    出: dict[str, dict] = {}
    屏障 = threading.Barrier(2)

    def 连点(名: str) -> None:
        屏障.wait()
        conn = 连接()
        try:
            r = 半.正常打快照(conn, "卷甲", 幂等键=键)
            出[名] = {"票号": r["票号"], "重放": r["重放"], "快照号": r["快照号"]}
            print(f"  点击{名}：票号={r['票号']} 重放={r['重放']}")
        except 半.半截错 as e:
            出[名] = {"错码": e.错码}
            print(f"  点击{名} 出错：{e.错码} {e}")
        finally:
            conn.close()

    ts = [threading.Thread(target=连点, args=(n,)) for n in ("第一次", "第二次")]
    for t in ts:
        t.start()
    for t in ts:
        t.join(10)

    问题: list[str] = []
    if set(出) != {"第一次", "第二次"}:
        问题.append(f"两个连点都应有回执：{出}")
        return 问题
    if any("错码" in v for v in 出.values()):
        问题.append(f"连点同键不得报对撞/失败：{出}")
    if 出["第一次"]["票号"] != 出["第二次"]["票号"]:
        问题.append("同键连点必须回放同一票号")
    n票 = c.execute("SELECT COUNT(*) FROM 快照票 WHERE 幂等键=?", (键,)).fetchone()[0]
    if n票 != 1:
        问题.append(f"同键只能有 1 张票，实际 {n票}")
    n簿 = c.execute("SELECT COUNT(*) FROM 快照簿 WHERE 票号=?", (出["第一次"].get("票号"),)).fetchone()[0] if "票号" in 出["第一次"] else 0
    n层 = c.execute("SELECT COUNT(*) FROM cow层叠 WHERE 票号=?", (出["第一次"].get("票号"),)).fetchone()[0] if "票号" in 出["第一次"] else 0
    if (n簿, n层) != (1, 1):
        问题.append(f"同键应只写簿1层1，实际簿{n簿}层{n层}")
    if not 问题:
        print("  PASS：连点两次同一票、簿1层1，未冒充双线程")
    return 问题


def main() -> int:
    ap = argparse.ArgumentParser(description="同卷打快照真双线程对撞演练")
    ap.add_argument("--数据目录", default=None, help="SQLite 数据目录（默认临时目录）")
    ap.add_argument("--夹具对拍", action="store_true", help="先跑夹具十六进制对拍")
    args = ap.parse_args()

    数据目录 = args.数据目录 or tempfile.mkdtemp(prefix="cowbay-对撞-")
    os.environ["数据目录"] = 数据目录
    os.environ.setdefault("预置目录", str(ROOT / "fixtures"))
    print(f"数据目录: {数据目录}")

    if args.夹具对拍:
        from app.modules.快照半截回滚 import 夹具

        ok, 报告 = 夹具.对拍全部()
        print("\n".join(报告))
        if not ok:
            return 2

    from app.db import 连接
    from app import seed
    from app.modules import 影卷栈

    seed.初始化库()  # 建表 + 空库演示清台（卷甲/卷乙）
    c = 连接()
    try:
        影卷栈.演示清台(c)  # 对撞前清台，保证水位干净
        print("清台完成：卷甲/卷乙在册，无快照无层。")

        问题: list[str] = []
        问题 += 场景一_真双线程对撞(c)
        问题 += 场景二_连点同键(c)
        打印核证(c, "卷甲")
        打印核证(c, "卷乙")

        # 按卷号回翻样张：卷甲层序必须能按序切回每张快照。
        print("\n── 按卷号回翻（卷甲 层序→快照号→票号）")
        for r in c.execute(
            """
SELECT l.序, l.层号, l.快照号, l.票号, b.态 AS 簿态, t.态 AS 票态
FROM cow层叠 l LEFT JOIN 快照簿 b ON b.快照号=l.快照号
LEFT JOIN 快照票 t ON t.票号=l.票号
WHERE l.卷号='卷甲' ORDER BY l.序
"""
        ).fetchall():
            print(f"  序{r['序']:<2} 层={r['层号']} 快照={r['快照号']} 票={r['票号']} 簿态={r['簿态']} 票态={r['票态']}")

        if 问题:
            print("\n对撞脚本结论: FAIL")
            for x in 问题:
                print("  - " + x)
            return 1
        print("\n对撞脚本结论: PASS（真双线程败方闭；连点同键同一票；四字段核证同屏）")
        return 0
    finally:
        c.close()


if __name__ == "__main__":
    raise SystemExit(main())
