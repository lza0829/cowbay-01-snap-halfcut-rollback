# -*- coding: utf-8 -*-
"""交付件 1/3 · 正例：test_打快照正例.py

钉死正常道（快照簿权威 · 同票）：
1. 打快照正例打完，层序与快照号/票号同屏（/同票打快照 回执 + /影卷核 同轮）；
2. 总览台活快照徽与影卷核占用同一计数源；
3. 连点两次（同幂等键，含真并发）回放同一票，绝不冒充双线程对撞；
4. 正常道注入故障（簿后炸/层后炸）整票回滚打前水位，随后新键仍从水位长序；
5. 真双线程打同卷（不同键 + 重叠窗）败方失败闭、空手无票；
6. 正常道键只收 ``正常:`` 命名空间，``半截:`` 键不得混入。
"""
from __future__ import annotations

import threading

import pytest

from app.db import 连接
from app.modules.快照半截回滚 import 半截错
from app.modules import 快照半截回滚 as 半


# ---------------------------------------------------------------- 正例主链

def test_正例_打完层序与快照号同屏(client):
    assert client.post("/演示清台").status_code == 200

    键 = "正常:正例:卷甲:001"
    r = client.post("/同票打快照", json={"卷号": "卷甲", "幂等键": 键})
    assert r.status_code == 200, r.text
    d = r.json()

    # 回执同时给出票号（交卷号）、快照号、层号与本卷层序——同屏可核。
    assert d["ok"] is True and d["重放"] is False
    assert d["路径键"] == "正常"
    assert d["票号"].startswith("票-") or d["票号"].startswith("票")
    assert d["快照号"] and d["层号"]
    assert d["本票层序"] == 1
    assert d["层序"] == [1]
    明细 = d["层序明细"]
    assert len(明细) == 1
    assert 明细[0]["序"] == 1
    assert 明细[0]["快照号"] == d["快照号"]
    assert 明细[0]["票号"] == d["票号"]

    # 核证页数据源 /影卷核：四字段与错码同轮，且卷册/快照簿/COW层叠同轮在场。
    核 = client.get("/影卷核").json()
    证 = 核["核证"]
    assert 证["交卷号"]
    assert 证["四字段"] == ["票号", "快照有无", "层序", "核对点"]
    行 = next(x for x in 证["票证"] if x["票号"] == d["票号"])
    assert 行["快照有无"] == "有"
    assert 行["层序"] == "1"
    assert 行["核对点"] == "通过"
    assert 行["错码"] == ""
    # 同轮三册能切开互证：簿行、层行都绑同一票号与快照号。
    簿行 = next(b for b in 证["快照簿"] if b["快照号"] == d["快照号"])
    层行 = next(l for l in 证["COW层叠"] if l["层号"] == d["层号"])
    assert 簿行["票号"] == d["票号"] and 簿行["态"] == "活" and 簿行["源卷"] == "卷甲"
    assert 层行["票号"] == d["票号"] and 层行["卷号"] == "卷甲" and 层行["序"] == 1
    assert 证["卷册"] and any(v["卷号"] == "卷甲" for v in 证["卷册"])

    # 总览活快照徽与核证占用同一计数源（均出自 半截.计数源）。
    概 = client.get("/总览").json()
    assert 概["活快照"] == 1
    assert 核["活快照"] == 1
    assert 证["汇总"]["活快照"] == 1


def test_正例_多快照层序按卷递增且邻卷独立(client, c):
    client.post("/演示清台")
    r1 = client.post("/同票打快照", json={"卷号": "卷甲", "幂等键": "正常:正例:卷甲:a"}).json()
    r2 = client.post("/同票打快照", json={"卷号": "卷甲", "幂等键": "正常:正例:卷甲:b"}).json()
    rb = client.post("/同票打快照", json={"卷号": "卷乙", "幂等键": "正常:正例:卷乙:a"}).json()

    assert r1["层序"] == [1]
    assert r2["层序"] == [1, 2] and r2["层代"] == 2
    assert rb["层序"] == [1]  # 卷乙自己的层序，不串卷甲的 1,2

    甲层 = [dict(x) for x in c.execute(
        "SELECT 序,卷号,票号 FROM cow层叠 WHERE 卷号='卷甲' ORDER BY 序")]
    乙层 = [dict(x) for x in c.execute(
        "SELECT 序,卷号,票号 FROM cow层叠 WHERE 卷号='卷乙' ORDER BY 序")]
    assert [x["序"] for x in 甲层] == [1, 2]
    assert [x["序"] for x in 乙层] == [1]
    assert all(x["票号"] for x in 甲层 + 乙层)

    证甲 = 半.核证一轮(c, "卷甲")
    assert [x["核对点"] for x in 证甲["票证"]] == ["通过", "通过"]
    assert 半.活快照计数(c, "卷甲") == 2
    assert 半.活快照计数(c, "卷乙") == 1


# ---------------------------------------------------------------- 连点幂等

def test_连点两次同键_回放同一票不冒充对撞(client, c):
    client.post("/演示清台")
    键 = "正常:连点:卷甲:双击-001"

    # 顺序连点两次（模拟连点/重试）：同键回放，票号不变，不多写簿层。
    a = client.post("/同票打快照", json={"卷号": "卷甲", "幂等键": 键})
    b = client.post("/同票打快照", json={"卷号": "卷甲", "幂等键": 键})
    assert a.status_code == 200 and b.status_code == 200
    da, db = a.json(), b.json()
    assert da["重放"] is False and db["重放"] is True
    assert da["票号"] == db["票号"] == da["交卷号"]
    assert da["快照号"] == db["快照号"] and da["层号"] == db["层号"]
    assert db["层序"] == [1]

    assert c.execute("SELECT COUNT(*) FROM 快照票 WHERE 幂等键=?", (键,)).fetchone()[0] == 1
    assert c.execute("SELECT COUNT(*) FROM 快照簿 WHERE 票号=?", (da["票号"],)).fetchone()[0] == 1
    assert c.execute("SELECT COUNT(*) FROM cow层叠 WHERE 票号=?", (da["票号"],)).fetchone()[0] == 1
    assert client.get("/总览").json()["活快照"] == 1

    # 真并发连点（两线程同时用同一键）：键锁串行 + 唯一键，仍只成一票，双方同票。
    键2 = "正常:连点:卷甲:并发-002"
    出: dict[str, dict] = {}
    闸2 = threading.Barrier(2)

    def 同键工人2(名):
        闸2.wait()
        conn = 连接()
        try:
            出[名] = 半.正常打快照(conn, "卷甲", 幂等键=键2)
        except 半截错 as e:
            出[名] = {"错码": e.错码}
        finally:
            conn.close()

    ts = [threading.Thread(target=同键工人2, args=(n,)) for n in ("p", "q")]
    for t in ts:
        t.start()
    for t in ts:
        t.join(10)
    assert set(出) == {"p", "q"}
    assert "错码" not in 出["p"] and "错码" not in 出["q"], 出
    assert 出["p"]["票号"] == 出["q"]["票号"]
    assert c.execute("SELECT COUNT(*) FROM 快照票 WHERE 幂等键=?", (键2,)).fetchone()[0] == 1
    # 连点绝不能产出对撞错码。
    assert all(v.get("错码") != 半.错码_对撞 for v in 出.values())


# ---------------------------------------------------------------- 正常道故障回滚

@pytest.mark.parametrize("故障点", ["簿后炸", "层后炸"])
def test_正常道故障_整票退回打前水位(c, 故障点):
    半.初始化(c)
    c.execute("DELETE FROM 快照票")
    c.execute("DELETE FROM cow层叠")
    c.execute("DELETE FROM 快照簿")
    c.commit()
    # 先放一张正常票把水位抬到 序1/代1。
    基线 = 半.正常打快照(c, "卷甲", 幂等键="正常:回滚:卷甲:基线")
    assert 基线["层序"] == [1]
    水位前 = 半.计数源(c, "卷甲")

    with pytest.raises(半截错) as ei:
        半.正常打快照(
            c, "卷甲", 幂等键=f"正常:回滚:卷甲:炸-{故障点}", 故障=故障点
        )
    assert ei.value.错码 == 半.错码_回滚

    # 整票退回：故障键无票、无簿、无层；计数与打前水位完全一致。
    assert c.execute(
        "SELECT COUNT(*) FROM 快照票 WHERE 幂等键=?", (f"正常:回滚:卷甲:炸-{故障点}",)
    ).fetchone()[0] == 0
    assert 半.计数源(c, "卷甲") == 水位前
    assert c.execute("SELECT COALESCE(MAX(序),0) FROM cow层叠 WHERE 卷号='卷甲'").fetchone()[0] == 1

    # 退回后新正常票从水位继续长序（仍是 2），链路不断。
    续 = 半.正常打快照(c, "卷甲", 幂等键=f"正常:回滚:卷甲:续-{故障点}")
    assert 续["本票层序"] == 2
    assert 续["层序"] == [1, 2]


def test_半截键禁走正常道(c):
    with pytest.raises(半截错) as ei:
        半.正常打快照(c, "卷甲", 幂等键="半截:卷甲:混键-001")
    assert ei.value.错码 == "路径键混写"


# ---------------------------------------------------------------- 真双线程对撞

def test_真双线程同卷_败方失败闭空手(c):
    c.execute("DELETE FROM 快照票")
    c.execute("DELETE FROM cow层叠")
    c.execute("DELETE FROM 快照簿")
    c.execute("DELETE FROM 卷锁")
    c.commit()

    结果: dict[str, dict] = {}
    败方闭 = threading.Event()
    窗 = threading.Event()
    屏障 = threading.Barrier(2)

    def 工人(名: str, 键: str):
        屏障.wait()
        conn = 连接()
        try:
            r = 半.正常打快照(conn, "卷甲", 幂等键=键, 对撞窗=窗)
            结果[名] = {"ok": True, "票号": r["票号"], "快照号": r["快照号"]}
        except 半截错 as e:
            结果[名] = {"ok": False, "错码": e.错码, "消息": str(e)}
            if e.错码 == 半.错码_对撞:
                败方闭.set()
        finally:
            conn.close()

    ta = threading.Thread(target=工人, args=("甲", "正常:对撞:卷甲:线程A"))
    tb = threading.Thread(target=工人, args=("乙", "正常:对撞:卷甲:线程B"))
    ta.start()
    tb.start()

    # 胜者已占卷进入重叠窗；等败方确定性撞上非阻塞闸，再放行胜者提交。
    assert 半.等待窗内(1, 超时=5), "胜者未进入对撞窗"
    assert 败方闭.wait(5), "败方未在重叠窗口内失败闭"
    窗.set()
    ta.join(10)
    tb.join(10)

    assert set(结果) == {"甲", "乙"}
    胜 = [v for v in 结果.values() if v.get("ok")]
    败 = [v for v in 结果.values() if not v.get("ok")]
    assert len(胜) == 1 and len(败) == 1, 结果
    assert 败[0]["错码"] == 半.错码_对撞
    assert "票号" not in 败[0] and "快照号" not in 败[0]  # 败方空手

    # 库里同卷只成一票一对簿层；卷锁无残留（正常道不持持久锁）。
    assert c.execute(
        "SELECT COUNT(*) FROM 快照票 WHERE 卷号='卷甲' AND 幂等键 LIKE '正常:对撞:%' AND 态='已成'"
    ).fetchone()[0] == 1
    胜票 = 胜[0]["票号"]
    assert c.execute("SELECT COUNT(*) FROM 快照簿 WHERE 票号=?", (胜票,)).fetchone()[0] == 1
    assert c.execute("SELECT COUNT(*) FROM cow层叠 WHERE 票号=?", (胜票,)).fetchone()[0] == 1
    assert c.execute("SELECT COUNT(*) FROM 卷锁").fetchone()[0] == 0
