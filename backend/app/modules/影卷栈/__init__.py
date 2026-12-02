"""卷快照 COW 层叠主链。

本模块保留卷册/快照簿/层叠/克隆/删账/回滚点的主链台账；
“打快照同票、半截回滚、核证清残”的权威实现收在
:mod:`app.modules.快照半截回滚`（快照簿权威，全链一条故事）。
"""
from __future__ import annotations

import uuid
from datetime import datetime, timezone

from app.modules import 快照半截回滚 as 半截


class 影卷异常(Exception):
    pass


def 现在() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def 新号(前缀: str) -> str:
    return f"{前缀}-{uuid.uuid4().hex[:10]}"


def 初始化(c) -> None:
    c.executescript(
        """
CREATE TABLE IF NOT EXISTS 卷册 (
  卷号 TEXT PRIMARY KEY,
  名 TEXT NOT NULL,
  态 TEXT NOT NULL,
  父快照 TEXT NOT NULL DEFAULT '',
  入册时 TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS 快照簿 (
  快照号 TEXT PRIMARY KEY,
  源卷 TEXT NOT NULL,
  层代 INTEGER NOT NULL DEFAULT 1,
  态 TEXT NOT NULL DEFAULT '活',
  引用数 INTEGER NOT NULL DEFAULT 0,
  摘要 TEXT NOT NULL DEFAULT '',
  打时 TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS cow层叠 (
  层号 TEXT PRIMARY KEY,
  快照号 TEXT NOT NULL,
  父层 TEXT NOT NULL DEFAULT '',
  序 INTEGER NOT NULL,
  摘要 TEXT NOT NULL,
  落时 TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS 克隆册 (
  克隆号 TEXT PRIMARY KEY,
  卷号 TEXT NOT NULL,
  来源快照 TEXT NOT NULL,
  启时 TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS 回滚点 (
  点号 TEXT PRIMARY KEY,
  卷号 TEXT NOT NULL,
  目标快照 TEXT NOT NULL,
  封印 TEXT NOT NULL DEFAULT '否',
  落时 TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS 删账 (
  删号 TEXT PRIMARY KEY,
  快照号 TEXT NOT NULL,
  仍引用克隆 TEXT NOT NULL DEFAULT '',
  错码 TEXT NOT NULL,
  记时 TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS 空桩 (
  名 TEXT PRIMARY KEY,
  说明 TEXT NOT NULL DEFAULT '',
  态 TEXT NOT NULL DEFAULT '空'
);
"""
    )
    # 同票链：快照票/卷锁/核证记录 + 簿/层同票列迁移 + 空桩实装台账。
    半截.初始化(c)


def 演示清台(c) -> dict:
    初始化(c)
    for t in ("核证记录", "卷锁", "快照票", "删账", "回滚点", "克隆册", "cow层叠", "快照簿", "卷册"):
        c.execute(f"DELETE FROM {t}")
    ts = 现在()
    c.execute(
        "INSERT INTO 卷册(卷号,名,态,父快照,入册时) VALUES(?,?,?,?,?)",
        ("卷甲", "业务数据甲", "源", "", ts),
    )
    c.execute(
        "INSERT INTO 卷册(卷号,名,态,父快照,入册时) VALUES(?,?,?,?,?)",
        ("卷乙", "日志卷乙", "源", "", ts),
    )
    c.commit()
    return 总览(c)


def 总览(c) -> dict:
    # 活快照徽与核证占用同一计数源（快照簿权威：同票已成的活簿行才计数）。
    源 = 半截.计数源(c)
    return {
        "卷数": 源["卷数"],
        "快照数": 源["快照数"],
        "活快照": 源["活快照"],
        "层数": 源["层数"],
        "同票层数": 源["同票层数"],
        "半截票": 源["半截票"],
        "卷锁占用": 源["卷锁占用"],
        "克隆数": 源["克隆数"],
        "回滚点": 源["回滚点"],
        "删账行": 源["删账行"],
    }


def 演示快照(c, 卷号: str = "卷甲") -> dict:
    """兼容旧入口 /演示快照：改走同票原子道（每次调用新键，即正常 sequential 快照）。"""
    回执 = 半截.正常打快照(c, 卷号, 幂等键=f"{半截.路径_正常}:演示:{卷号}:{uuid.uuid4().hex[:10]}")
    return {
        "快照号": 回执["快照号"],
        "层号": 回执["层号"],
        "层代": 回执["层代"],
        "票号": 回执["票号"],
        "层序": 回执["层序"],
        "总览": 总览(c),
    }


def 自快照克隆(c, 快照号: str) -> dict:
    快 = c.execute("SELECT * FROM 快照簿 WHERE 快照号=?", (快照号,)).fetchone()
    if not 快:
        raise 影卷异常("快照不存在")
    if 快["态"] == "作废":
        raise 影卷异常("作废快照不可克隆")
    ts = 现在()
    卷号 = 新号("克卷")
    克隆号 = 新号("克")
    c.execute(
        "INSERT INTO 卷册(卷号,名,态,父快照,入册时) VALUES(?,?,?,?,?)",
        (卷号, f"克隆自{快照号[-6:]}", "克隆", 快照号, ts),
    )
    c.execute(
        "INSERT INTO 克隆册(克隆号,卷号,来源快照,启时) VALUES(?,?,?,?)",
        (克隆号, 卷号, 快照号, ts),
    )
    c.execute("UPDATE 快照簿 SET 引用数=引用数+1 WHERE 快照号=?", (快照号,))
    c.commit()
    return {"克隆号": 克隆号, "卷号": 卷号, "总览": 总览(c)}


def 强删快照(c, 快照号: str) -> dict:
    快 = c.execute("SELECT * FROM 快照簿 WHERE 快照号=?", (快照号,)).fetchone()
    if not 快:
        raise 影卷异常("快照不存在")
    if 快["引用数"] and 快["引用数"] > 0:
        克隆 = c.execute(
            "SELECT 卷号 FROM 克隆册 WHERE 来源快照=? ORDER BY 启时 DESC LIMIT 1",
            (快照号,),
        ).fetchone()
        仍 = 克隆["卷号"] if 克隆 else "引用中"
        删号 = 新号("删")
        c.execute(
            "INSERT INTO 删账(删号,快照号,仍引用克隆,错码,记时) VALUES(?,?,?,?,?)",
            (删号, 快照号, 仍, "忙点仍引用", 现在()),
        )
        c.commit()
        return {"ok": False, "删号": 删号, "错码": "忙点仍引用", "总览": 总览(c)}
    c.execute("UPDATE 快照簿 SET 态='作废' WHERE 快照号=?", (快照号,))
    c.commit()
    return {"ok": True, "快照号": 快照号, "总览": 总览(c)}


def 封印回滚点(c, 卷号: str, 目标快照: str) -> dict:
    卷 = c.execute("SELECT * FROM 卷册 WHERE 卷号=?", (卷号,)).fetchone()
    快 = c.execute("SELECT * FROM 快照簿 WHERE 快照号=?", (目标快照,)).fetchone()
    if not 卷 or not 快:
        raise 影卷异常("卷或快照不存在")
    if 快["源卷"] != 卷号 and 卷["父快照"] != 目标快照:
        # 允许源卷回滚到本卷快照；克隆卷也可钉到来源快照
        if 快["源卷"] != 卷["父快照"] and 卷["态"] == "源" and 快["源卷"] != 卷号:
            raise 影卷异常("快照不属于该卷链")
    点号 = 新号("回")
    c.execute(
        "INSERT INTO 回滚点(点号,卷号,目标快照,封印,落时) VALUES(?,?,?,?,?)",
        (点号, 卷号, 目标快照, "是", 现在()),
    )
    c.execute("UPDATE 快照簿 SET 态='封印' WHERE 快照号=?", (目标快照,))
    c.commit()
    return {"点号": 点号, "总览": 总览(c)}


def 影卷核(c) -> dict:
    卷数 = c.execute("SELECT COUNT(*) FROM 卷册").fetchone()[0]
    活快 = c.execute("SELECT COUNT(*) FROM 快照簿 WHERE 态 IN ('活','封印')").fetchone()[0]
    层 = c.execute("SELECT COUNT(*) FROM cow层叠").fetchone()[0]
    引用和 = c.execute("SELECT COALESCE(SUM(引用数),0) FROM 快照簿").fetchone()[0]
    克隆 = c.execute("SELECT COUNT(*) FROM 克隆册").fetchone()[0]
    封印点 = c.execute("SELECT COUNT(*) FROM 回滚点 WHERE 封印='是'").fetchone()[0]
    旧核对 = (
        卷数 >= 1
        and 活快 >= 1
        and 层 >= 1
        and 引用和 == 克隆
        and (封印点 >= 1 or 克隆 >= 1)
    )
    # 同票核证同轮：四字段（票号/快照有无/层序/核对点）+ 错码，
    # 并带卷册/快照簿/COW层叠同轮快照；活快照占用与总览同一计数源。
    核证 = 半截.核证一轮(c)
    源 = 半截.计数源(c)
    return {
        "卷数": 卷数,
        "有效快照": 活快,
        "层数": 层,
        "引用和": 引用和,
        "克隆数": 克隆,
        "封印回滚点": 封印点,
        "核对位": "通过" if 旧核对 and 核证["核对位"] == "通过" else "未齐",
        "活快照": 源["活快照"],
        "半截票": 源["半截票"],
        "卷锁占用": 源["卷锁占用"],
        "核证": 核证,
    }
