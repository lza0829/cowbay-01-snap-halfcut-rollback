"""快照半截回滚 · 同票链路（权威归属：快照簿权威）。

一条故事，不许混写双真相：

* **快照票**（``快照票`` 表，票号即交卷号）是一次打快照的同票票据，
  承载幂等键、分道路径键、打前水位与终态；
* **快照簿行**是“活快照”的唯一权威真相——只有 ``票态='已成'`` 且
  ``簿态='活'`` 的同票行才允许被计数/对外宣称成功；
* **COW 层叠行**是同票落层证据，与簿行同 ``票号`` 绑定、带 ``卷号``，
  层序按卷可切开、按卷号回翻。

正常道（键前缀 ``正常:``）：票→簿→层在**同一事务**内提交，
任一步失败整票 ``rollback`` 退回打前水位，绝不留半截。
半截道（键前缀 ``半截:``，独立函数 + 卷号分袋夹具）：显式注入
“簿活层断档 / 层在簿空 / 邻卷串票”等撕裂态；``拉起核清`` 只隔离
假活（活簿翻 ``半截``、清卷锁、记核证），``清残`` 再整票删除残簿
残层、退回打前水位。核证四字段（票号/快照有无/层序/核对点）与错码
``快照半截`` 同轮同屏可断言。

并发：真双线程同卷（不同键、在途重叠）由进程内每卷非阻塞闸
``acquire(blocking=False)`` 败方闭，错码 ``同卷打快照对撞``；
连点两次同幂等键由每键串行锁 + 票唯一键回放为同一票，绝不冒充对撞。
"""
from __future__ import annotations

import sqlite3
import threading
import uuid
from datetime import datetime, timezone
from typing import Any

from . import 夹具

# ---------------------------------------------------------------- 常量

错码_半截 = "快照半截"
错码_对撞 = "同卷打快照对撞"
错码_回滚 = "同票回滚"
错码_串卷 = "邻卷串票"

路径_正常 = "正常"
路径_半截 = "半截"

态_进行 = "进行"
态_已成 = "已成"
态_半截 = "半截"
态_已清残 = "已清残"

核证字段 = ("票号", "快照有无", "层序", "核对点")


class 半截错(Exception):
    """链路业务错；``错码`` 是核证页与对撞脚本共同断言的稳定 token。"""

    def __init__(self, 消息: str, 错码: str = 错码_半截):
        super().__init__(消息)
        self.错码 = 错码


# ---------------------------------------------------------------- 基础工具

def 现在() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def 新号(前缀: str) -> str:
    return f"{前缀}-{uuid.uuid4().hex[:10]}"


# 进程内并发闸（scripts/同卷打快照对撞.py 与对撞测试用真线程打同一进程）。
_卷锁表: dict[str, threading.Lock] = {}
_卷锁守护 = threading.Lock()
_键锁表: dict[str, threading.Lock] = {}
_键锁守护 = threading.Lock()

# 对撞演练同步窗：胜者占卷后进入窗内等待，让败方确定性地撞上非阻塞闸。
_窗条件 = threading.Condition()
_窗内计数 = 0


def _卷进程锁(卷号: str) -> threading.Lock:
    with _卷锁守护:
        return _卷锁表.setdefault(卷号, threading.Lock())


def _键进程锁(幂等键: str) -> threading.Lock:
    with _键锁守护:
        return _键锁表.setdefault(幂等键, threading.Lock())


def 等待窗内(至少: int = 1, 超时: float = 5.0) -> bool:
    """供对撞演练调用：等待胜者进入对撞窗。"""
    with _窗条件:
        return _窗条件.wait_for(lambda: _窗内计数 >= 至少, timeout=超时)


# ---------------------------------------------------------------- 建表/迁移

def _列存在(c: sqlite3.Connection, 表: str, 列: str) -> bool:
    return any(r[1] == 列 for r in c.execute(f"PRAGMA table_info({表})").fetchall())


def 初始化(c: sqlite3.Connection) -> None:
    c.executescript(
        """
CREATE TABLE IF NOT EXISTS 快照票 (
  票号 TEXT PRIMARY KEY,
  卷号 TEXT NOT NULL,
  幂等键 TEXT NOT NULL UNIQUE,
  路径键 TEXT NOT NULL DEFAULT '正常',
  水位序 INTEGER NOT NULL DEFAULT 0,
  水位代 INTEGER NOT NULL DEFAULT 0,
  快照号 TEXT NOT NULL DEFAULT '',
  层号 TEXT NOT NULL DEFAULT '',
  态 TEXT NOT NULL DEFAULT '进行',
  错码 TEXT NOT NULL DEFAULT '',
  错配 TEXT NOT NULL DEFAULT '',
  袋 TEXT NOT NULL DEFAULT '',
  打时 TEXT NOT NULL,
  决时 TEXT NOT NULL DEFAULT ''
);
CREATE TABLE IF NOT EXISTS 卷锁 (
  卷号 TEXT PRIMARY KEY,
  票号 TEXT NOT NULL,
  持时 TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS 核证记录 (
  核号 TEXT PRIMARY KEY,
  轮次 TEXT NOT NULL,
  卷号 TEXT NOT NULL,
  票号 TEXT NOT NULL DEFAULT '',
  快照有无 TEXT NOT NULL DEFAULT '',
  层序 TEXT NOT NULL DEFAULT '',
  核对点 TEXT NOT NULL DEFAULT '',
  错码 TEXT NOT NULL DEFAULT '',
  核时 TEXT NOT NULL
);
"""
    )
    # 既有库平滑加列（脚手架旧表没有同票绑定列）。
    for 表, 列, 定义 in (
        ("快照簿", "票号", "TEXT NOT NULL DEFAULT ''"),
        ("快照簿", "路径键", "TEXT NOT NULL DEFAULT ''"),
        ("cow层叠", "票号", "TEXT NOT NULL DEFAULT ''"),
        ("cow层叠", "卷号", "TEXT NOT NULL DEFAULT ''"),
    ):
        if not _列存在(c, 表, 列):
            c.execute(f"ALTER TABLE {表} ADD COLUMN {列} {定义}")
    # 旧层行按快照簿回填卷号。
    c.execute(
        """
UPDATE cow层叠 SET 卷号=(
  SELECT b.源卷 FROM 快照簿 b WHERE b.快照号=cow层叠.快照号
) WHERE 卷号='' AND 快照号 IN (SELECT 快照号 FROM 快照簿)
"""
    )
    # 空桩台账把本模块钉为实装（INSERT OR IGNORE 之外的权威更新）。
    c.execute(
        """
INSERT INTO 空桩(名, 说明, 态) VALUES(?,?,?)
ON CONFLICT(名) DO UPDATE SET 说明=excluded.说明, 态='实装'
""",
        ("快照半截回滚", "已实装：同票原子打快照 / 半截核证 / 拉起隔离 / 清残退回", "实装"),
    )


# ---------------------------------------------------------------- 同一计数源

def 计数源(c: sqlite3.Connection, 卷号: str | None = None) -> dict[str, Any]:
    """总览台活快照徽与影卷核占用共用的唯一计数来源。"""
    卷参 = (卷号,) if 卷号 else ()
    卷谓 = " WHERE 卷号=?" if 卷号 else ""
    源谓 = " WHERE 源卷=?" if 卷号 else ""
    层谓 = " WHERE 卷号=?" if 卷号 else ""

    卷数 = c.execute(f"SELECT COUNT(*) FROM 卷册{卷谓}", 卷参).fetchone()[0]
    快照数 = c.execute(f"SELECT COUNT(*) FROM 快照簿{源谓}", 卷参).fetchone()[0]
    活快照 = c.execute(
        """
SELECT COUNT(*) FROM 快照簿 b JOIN 快照票 t ON t.票号 = b.票号
WHERE b.态='活' AND t.态='已成'
"""
        + (" AND b.源卷=?" if 卷号 else ""),
        卷参,
    ).fetchone()[0]
    层数 = c.execute(f"SELECT COUNT(*) FROM cow层叠{层谓}", 卷参).fetchone()[0]
    同票层数 = c.execute(
        """
SELECT COUNT(*) FROM cow层叠 l JOIN 快照票 t ON t.票号 = l.票号
WHERE t.态='已成'
"""
        + (" AND l.卷号=?" if 卷号 else ""),
        卷参,
    ).fetchone()[0]
    半截票 = c.execute(
        f"SELECT COUNT(*) FROM 快照票 WHERE 态 IN ('半截','进行')" + (" AND 卷号=?" if 卷号 else ""),
        卷参,
    ).fetchone()[0]
    卷锁占用 = c.execute(f"SELECT COUNT(*) FROM 卷锁{卷谓}", 卷参).fetchone()[0]
    克隆数 = c.execute("SELECT COUNT(*) FROM 克隆册").fetchone()[0]
    回滚点 = c.execute("SELECT COUNT(*) FROM 回滚点").fetchone()[0]
    删账行 = c.execute("SELECT COUNT(*) FROM 删账").fetchone()[0]
    return {
        "卷数": 卷数,
        "快照数": 快照数,
        "活快照": 活快照,
        "层数": 层数,
        "同票层数": 同票层数,
        "半截票": 半截票,
        "卷锁占用": 卷锁占用,
        "克隆数": 克隆数,
        "回滚点": 回滚点,
        "删账行": 删账行,
    }


def 活快照计数(c: sqlite3.Connection, 卷号: str | None = None) -> int:
    return 计数源(c, 卷号)["活快照"]


# ---------------------------------------------------------------- 正常道：同票原子打快照

def _取卷(c: sqlite3.Connection, 卷号: str):
    卷 = c.execute("SELECT * FROM 卷册 WHERE 卷号=?", (卷号,)).fetchone()
    if not 卷:
        raise 半截错(f"源卷不存在: {卷号}", "卷不存在")
    if 卷["态"] not in ("源", "克隆"):
        raise 半截错(f"卷态 {卷['态']} 不可打快照: {卷号}", "卷态不可打快照")
    return 卷


def _层序明细(c: sqlite3.Connection, 卷号: str, 票号: str | None = None) -> list[dict[str, Any]]:
    if 票号:
        rows = c.execute(
            "SELECT 序,层号,快照号,票号 FROM cow层叠 WHERE 卷号=? AND 票号=? ORDER BY 序",
            (卷号, 票号),
        ).fetchall()
    else:
        rows = c.execute(
            "SELECT 序,层号,快照号,票号 FROM cow层叠 WHERE 卷号=? ORDER BY 序", (卷号,)
        ).fetchall()
    return [dict(r) for r in rows]


def _幂等回放(c: sqlite3.Connection, 旧票: sqlite3.Row) -> dict[str, Any]:
    票号 = 旧票["票号"]
    卷号 = 旧票["卷号"]
    簿 = c.execute("SELECT * FROM 快照簿 WHERE 票号=?", (票号,)).fetchone()
    层 = c.execute("SELECT * FROM cow层叠 WHERE 票号=?", (票号,)).fetchone()
    return {
        "ok": True,
        "重放": True,
        "票号": 票号,
        "交卷号": 票号,
        "卷号": 卷号,
        "幂等键": 旧票["幂等键"],
        "路径键": 旧票["路径键"],
        "快照号": 簿["快照号"] if 簿 else 旧票["快照号"],
        "层号": 层["层号"] if 层 else 旧票["层号"],
        "层代": 簿["层代"] if 簿 else 0,
        "本票层序": 层["序"] if 层 else None,
        "层序": [r["序"] for r in c.execute(
            "SELECT 序 FROM cow层叠 WHERE 卷号=? ORDER BY 序", (卷号,)
        ).fetchall()],
        "层序明细": _层序明细(c, 卷号),
        "打前水位序": 旧票["水位序"],
        "打前水位代": 旧票["水位代"],
    }


def 正常打快照(
    c: sqlite3.Connection,
    卷号: str = "卷甲",
    幂等键: str | None = None,
    *,
    对撞窗: threading.Event | None = None,
    故障: str | None = None,
) -> dict[str, Any]:
    """正常道同票打快照。

    票/簿/层单事务同成败；同 ``幂等键`` 连点回放同票；同卷不同键真并发
    由非阻塞卷闸败方闭。``对撞窗``/``故障`` 仅为对撞演练与回滚测试的
    同步/注入钩子，HTTP 层不暴露。
    """
    _取卷(c, 卷号)
    if not 幂等键:
        幂等键 = f"{路径_正常}:{卷号}:{uuid.uuid4().hex[:12]}"
    if not 幂等键.startswith(f"{路径_正常}:"):
        # 分键纪律：正常道键必须带 正常: 命名空间；半截键不得走此道。
        raise 半截错(
            f"正常打快照键必须以 '{路径_正常}:' 开头，收到 {幂等键!r}；半截路径请走夹具注入",
            "路径键混写",
        )

    键锁 = _键进程锁(幂等键)
    with 键锁:
        旧票 = c.execute("SELECT * FROM 快照票 WHERE 幂等键=?", (幂等键,)).fetchone()
        if 旧票 is not None:
            if 旧票["态"] == 态_已成:
                return _幂等回放(c, 旧票)
            raise 半截错(
                f"幂等键 {幂等键} 对应票态 {旧票['态']}，不可当成功票回放",
                "幂等键票态冲突",
            )

        卷锁 = _卷进程锁(卷号)
        if not 卷锁.acquire(blocking=False):
            # 真双线程/多请求在途同卷：败方空手闭，绝不排队伪装成功。
            raise 半截错(
                f"卷 {卷号} 已有打快照在途，同卷真并发对撞失败闭",
                错码_对撞,
            )
        try:
            return _同票提交(c, 卷号, 幂等键, 对撞窗=对撞窗, 故障=故障)
        except 半截错:
            raise
        except Exception as e:  # 任何落层/提交异常：整票退回打前水位
            c.rollback()
            raise 半截错(
                f"同票打快照失败，票/簿/层已整票退回打前水位：{e}",
                错码_回滚,
            ) from e
        finally:
            卷锁.release()


def _同票提交(
    c: sqlite3.Connection,
    卷号: str,
    幂等键: str,
    *,
    对撞窗: threading.Event | None,
    故障: str | None,
) -> dict[str, Any]:
    global _窗内计数
    ts = 现在()
    票号 = 新号("票")
    快照号 = 新号("快")
    层号 = 新号("层")

    水位序 = c.execute(
        "SELECT COALESCE(MAX(序),0) FROM cow层叠 WHERE 卷号=?", (卷号,)
    ).fetchone()[0]
    水位代 = c.execute(
        "SELECT COALESCE(MAX(层代),0) FROM 快照簿 WHERE 源卷=?", (卷号,)
    ).fetchone()[0]
    代 = 水位代 + 1
    序 = 水位序 + 1
    摘要 = f"cow:{卷号}:{ts[-8:]}"

    # 父层只认已成票的同票层——半截残层永远不进正常链的父序。
    上行 = c.execute(
        """
SELECT l.层号 FROM cow层叠 l
JOIN 快照票 t ON t.票号 = l.票号
WHERE l.卷号=? AND t.态='已成'
ORDER BY l.序 DESC LIMIT 1
""",
        (卷号,),
    ).fetchone()
    父层 = 上行["层号"] if 上行 else ""

    c.execute(
        """
INSERT INTO 快照票(票号,卷号,幂等键,路径键,水位序,水位代,快照号,层号,态,错码,错配,袋,打时,决时)
VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)
""",
        (票号, 卷号, 幂等键, 路径_正常, 水位序, 水位代, 快照号, 层号,
         态_进行, "", "", "", ts, ""),
    )

    if 对撞窗 is not None:
        with _窗条件:
            _窗内计数 += 1
            _窗条件.notify_all()
        try:
            对撞窗.wait(timeout=10.0)
        finally:
            with _窗条件:
                _窗内计数 -= 1
                _窗条件.notify_all()

    # 第一写：快照簿（权威真相）。
    c.execute(
        """
INSERT INTO 快照簿(快照号,源卷,层代,态,引用数,摘要,打时,票号,路径键)
VALUES(?,?,?,?,?,?,?,?,?)
""",
        (快照号, 卷号, 代, "活", 0, 摘要, ts, 票号, 路径_正常),
    )
    if 故障 == "簿后炸":
        raise RuntimeError("注入故障：快照簿已落，COW 层写入前中断")

    # 第二写：COW 层落库（同票绑定）。
    c.execute(
        """
INSERT INTO cow层叠(层号,快照号,父层,序,摘要,落时,票号,卷号)
VALUES(?,?,?,?,?,?,?,?)
""",
        (层号, 快照号, 父层, 序, 摘要, ts, 票号, 卷号),
    )
    if 故障 == "层后炸":
        raise RuntimeError("注入故障：层已落，事务提交前中断")

    c.execute(
        "UPDATE 快照票 SET 态=?, 决时=? WHERE 票号=?",
        (态_已成, 现在(), 票号),
    )
    c.commit()  # 票/簿/层同成败的唯一提交点

    return {
        "ok": True,
        "重放": False,
        "票号": 票号,
        "交卷号": 票号,
        "卷号": 卷号,
        "幂等键": 幂等键,
        "路径键": 路径_正常,
        "快照号": 快照号,
        "层号": 层号,
        "层代": 代,
        "本票层序": 序,
        "层序": [r["序"] for r in c.execute(
            "SELECT 序 FROM cow层叠 WHERE 卷号=? ORDER BY 序", (卷号,)
        ).fetchall()],
        "层序明细": _层序明细(c, 卷号),
        "打前水位序": 水位序,
        "打前水位代": 水位代,
    }


# ---------------------------------------------------------------- 半截道：夹具注入

def 载入袋(c: sqlite3.Connection, 袋: dict[str, Any]) -> dict[str, Any]:
    """把卷号分袋夹具描述的撕裂态物化进库（显式越过原子道，用于负例/演练）。

    袋内所有行仍走参数化 SQL；层哈希先对拍，漂移即拒载。
    """
    哈希错 = 夹具.校验袋哈希(袋)
    if 哈希错:
        raise 半截错("夹具十六进制对拍失败，拒载: " + "；".join(哈希错), "夹具哈希漂移")

    t = 袋["票"]
    卷号 = 袋["卷号"]

    def _插票(票: dict[str, Any]) -> None:
        c.execute(
            """
INSERT INTO 快照票(票号,卷号,幂等键,路径键,水位序,水位代,快照号,层号,态,错码,错配,袋,打时,决时)
VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)
""",
            (
                票["票号"], 卷号, 票["幂等键"], 票.get("路径键", 袋.get("路径", 路径_半截)),
                票.get("水位序", 袋.get("打前水位", {}).get("序", 0)),
                票.get("水位代", 袋.get("打前水位", {}).get("代", 0)),
                票.get("快照号", ""), 票.get("层号", ""),
                票.get("态", 态_半截), 票.get("错码", 错码_半截), 票.get("错配", ""),
                票.get("袋", 袋.get("袋号", "")), 票.get("打时", 现在()), 票.get("决时", ""),
            ),
        )

    _插票(t)
    for 票 in 袋.get("额外票", []):
        _插票(票)
    for b in 袋.get("快照簿行", []):
        c.execute(
            """
INSERT INTO 快照簿(快照号,源卷,层代,态,引用数,摘要,打时,票号,路径键)
VALUES(?,?,?,?,?,?,?,?,?)
""",
            (
                b["快照号"], b.get("源卷", 卷号), b.get("层代", 1), b.get("态", "活"),
                b.get("引用数", 0), b.get("摘要", ""), b.get("打时", 现在()),
                b.get("票号", t["票号"]), b.get("路径键", 袋.get("路径", 路径_半截)),
            ),
        )
    for l in 袋.get("层行", []):
        c.execute(
            """
INSERT INTO cow层叠(层号,快照号,父层,序,摘要,落时,票号,卷号)
VALUES(?,?,?,?,?,?,?,?)
""",
            (
                l["层号"], l["快照号"], l.get("父层", ""), l["序"], l.get("摘要", ""),
                l.get("落时", 现在()), l.get("票号", t["票号"]), l.get("卷号", 卷号),
            ),
        )
    z = 袋.get("卷锁行")
    if z:
        c.execute(
            "INSERT OR REPLACE INTO 卷锁(卷号,票号,持时) VALUES(?,?,?)",
            (z["卷号"], z["票号"], z.get("持时", 现在())),
        )
    c.commit()
    return {
        "袋号": 袋.get("袋号", ""),
        "票号": t["票号"],
        "卷号": 卷号,
        "簿行": len(袋.get("快照簿行", [])),
        "层行": len(袋.get("层行", [])),
        "卷锁": 1 if z else 0,
    }


def 注入半截袋(
    c: sqlite3.Connection,
    袋名: str = "snap_half_torn",
    卷号: str | None = "卷甲",
    根: str | None = None,
) -> dict[str, Any]:
    路径 = 夹具.找袋(袋名, 卷号, 根)
    袋 = 夹具.读袋(路径)
    载入 = 载入袋(c, 袋)
    return {"袋文件": str(路径), **载入, "核证": 核证一轮(c, 袋["卷号"])}


# ---------------------------------------------------------------- 核证：切开验

def _核一票(c: sqlite3.Connection, t: sqlite3.Row) -> dict[str, Any]:
    票号 = t["票号"]
    卷号 = t["卷号"]
    簿 = c.execute("SELECT * FROM 快照簿 WHERE 票号=?", (票号,)).fetchall()
    层 = c.execute("SELECT * FROM cow层叠 WHERE 票号=?", (票号,)).fetchall()

    物理标签: list[str] = []
    for b in 簿:
        if b["源卷"] != 卷号:
            物理标签.append(错码_串卷)
    for l in 层:
        if l["卷号"] and l["卷号"] != 卷号:
            物理标签.append(错码_串卷)

    层序文本 = ",".join(
        str(x["序"]) for x in sorted(层, key=lambda x: (x["序"] is None, x["序"] or 0))
    ) or "空"

    # 已成票：必须簿一、层一、同号、同卷、簿态在册 —— 唯一通过形态。
    if t["态"] == 态_已成:
        if (
            len(簿) == 1 and len(层) == 1 and not 物理标签
            and 簿[0]["快照号"] == 层[0]["快照号"]
            and 簿[0]["态"] in ("活", "封印")
        ):
            return {
                "票号": 票号, "卷号": 卷号, "快照有无": "有",
                "层序": 层序文本, "核对点": "通过", "错码": "", "错配": "",
                "物理标签": [],
            }
        # 已成票却对不齐：按撕裂分类继续点名。

    if t["态"] == 态_已清残:
        return {
            "票号": 票号, "卷号": 卷号, "快照有无": "无",
            "层序": "空", "核对点": "已退回水位", "错码": "",
            "错配": "", "物理标签": 物理标签, "存档错码": t["错码"],
        }

    # 半截 / 进行 / 已成但失配：从物理形态切出错配标签。
    簿活 = any(b["态"] == "活" for b in 簿)
    if len(簿) == 0 and len(层) == 0:
        物理标签.append("票空无物")
    elif len(簿) == 0 and len(层) >= 1:
        物理标签.append("层在簿空")
    elif len(簿) >= 1 and len(层) == 0:
        物理标签.append("簿活层断档" if 簿活 else "簿在层缺")
    elif len(簿) == 1 and len(层) == 1:
        if 簿[0]["快照号"] != 层[0]["快照号"]:
            物理标签.append("票层错绑")
        if 簿[0]["态"] not in ("活", "封印"):
            物理标签.append("簿已隔离")
    else:
        if len(簿) > 1:
            物理标签.append("簿多行")
        if len(层) > 1:
            物理标签.append("层多行")

    去重: list[str] = []
    for x in 物理标签:
        if x not in 去重:
            去重.append(x)
    # 诊断主标签以票上登记的错配为准（拉起隔离后物理簿态变化也不改口），
    # 物理标签作为同屏佐证；两者都空才用“票态未决”。
    主标签 = t["错配"] or (去重[0] if 去重 else "票态未决")
    return {
        "票号": 票号,
        "卷号": 卷号,
        "快照有无": "半截",
        "层序": 层序文本,
        "核对点": f"错配:{主标签}",
        "错码": 错码_半截,
        "错配": 主标签,
        "物理标签": 去重,
        "存档错码": t["错码"],
    }


def 核证一轮(
    c: sqlite3.Connection,
    卷号: str | None = None,
    轮次: str | None = None,
) -> dict[str, Any]:
    """同轮交卷：票证四字段+错码，并带卷册/快照簿/COW层叠/计数源同轮快照。"""
    轮次号 = 轮次 or 新号("核轮")
    if 卷号:
        票rows = c.execute(
            "SELECT * FROM 快照票 WHERE 卷号=? ORDER BY 打时, 票号", (卷号,)
        ).fetchall()
        卷册行 = [dict(r) for r in c.execute(
            "SELECT 卷号,名,态,父快照,入册时 FROM 卷册 WHERE 卷号=? ORDER BY 入册时", (卷号,)
        )]
        簿行 = [dict(r) for r in c.execute(
            "SELECT * FROM 快照簿 WHERE 源卷=? ORDER BY 打时 DESC, 快照号", (卷号,)
        )]
        层行 = [dict(r) for r in c.execute(
            "SELECT * FROM cow层叠 WHERE 卷号=? ORDER BY 序, 层号", (卷号,)
        )]
    else:
        票rows = c.execute("SELECT * FROM 快照票 ORDER BY 打时, 票号").fetchall()
        卷册行 = [dict(r) for r in c.execute(
            "SELECT 卷号,名,态,父快照,入册时 FROM 卷册 ORDER BY 入册时, 卷号"
        )]
        簿行 = [dict(r) for r in c.execute(
            "SELECT * FROM 快照簿 ORDER BY 打时 DESC, 快照号"
        )]
        层行 = [dict(r) for r in c.execute(
            "SELECT * FROM cow层叠 ORDER BY 卷号, 序, 层号"
        )]

    票证 = [_核一票(c, t) for t in 票rows]
    游离簿 = c.execute(
        """
SELECT COUNT(*) FROM 快照簿 b
WHERE b.票号='' OR b.票号 NOT IN (SELECT 票号 FROM 快照票)
"""
    ).fetchone()[0]
    游离层 = c.execute(
        """
SELECT COUNT(*) FROM cow层叠 l
WHERE l.票号='' OR l.票号 NOT IN (SELECT 票号 FROM 快照票)
"""
    ).fetchone()[0]

    活动错 = [r for r in 票证 if r["错码"]]
    核对位 = "通过" if not 活动错 and 游离簿 == 0 and 游离层 == 0 else "有错配"
    报告 = {
        "交卷号": 轮次号,
        "轮次": 轮次号,
        "卷号": 卷号 or "全卷",
        "四字段": list(核证字段),
        "票证": 票证,
        "卷册": 卷册行,
        "快照簿": 簿行,
        "COW层叠": 层行,
        "汇总": 计数源(c, 卷号),
        "游离簿": 游离簿,
        "游离层": 游离层,
        "错码": 活动错[0]["错码"] if 活动错 else "",
        "核对位": 核对位,
    }

    for 项 in 票证:
        c.execute(
            """
INSERT INTO 核证记录(核号,轮次,卷号,票号,快照有无,层序,核对点,错码,核时)
VALUES(?,?,?,?,?,?,?,?,?)
""",
            (新号("核记"), 轮次号, 项["卷号"], 项["票号"], 项["快照有无"],
             项["层序"], 项["核对点"], 项["错码"], 现在()),
        )
    c.commit()
    return 报告


# ---------------------------------------------------------------- 拉起隔离 + 清残退回

def 拉起核清(c: sqlite3.Connection, 卷号: str | None = None) -> dict[str, Any]:
    """服务拉起/演示负例后的第一道处置：检测并隔离假活，不清残。

    * 同票但票未成功的 ``活`` 簿行一律翻 ``半截`` —— 任何读路径都不再有假活；
    * 票态收敛为 ``半截`` 并钉错码；清除该票/该卷的在途卷锁 —— 卷回到空闲；
    * 残簿残层原样保留，核证页可逐条点验错配。
    """
    报前 = 核证一轮(c, 卷号)
    隔离票: list[str] = []
    for 项 in 报前["票证"]:
        if not 项["错码"]:
            continue
        t = c.execute("SELECT * FROM 快照票 WHERE 票号=?", (项["票号"],)).fetchone()
        if t is None or t["态"] == 态_已清残:
            continue
        c.execute("UPDATE 快照簿 SET 态='半截' WHERE 票号=? AND 态='活'", (项["票号"],))
        c.execute(
            "UPDATE 快照票 SET 态=?, 错码=?, 错配=?, 决时=? WHERE 票号=?",
            (态_半截, 错码_半截, 项["错配"] or t["错配"] or "票态未决", 现在(), 项["票号"]),
        )
        c.execute("DELETE FROM 卷锁 WHERE 票号=?", (项["票号"],))
        隔离票.append(项["票号"])
    if 卷号:
        c.execute(
            "DELETE FROM 卷锁 WHERE 卷号=? AND 票号 NOT IN "
            "(SELECT 票号 FROM 快照票 WHERE 态='已成')",
            (卷号,),
        )
    else:
        c.execute(
            "DELETE FROM 卷锁 WHERE 票号 NOT IN (SELECT 票号 FROM 快照票 WHERE 态='已成')"
        )
    c.commit()

    核证后 = 核证一轮(c, 卷号)
    占用 = 计数源(c, 卷号)["卷锁占用"]
    return {
        "动作": "拉起核清",
        "隔离票": 隔离票,
        "空闲": 占用 == 0,
        "卷锁占用": 占用,
        "核证": 核证后,
    }


def 清残(c: sqlite3.Connection, 票号: str | None = None, 卷号: str | None = None) -> dict[str, Any]:
    """半截清残函数（单独可绿）：整票删除残簿/残层/卷锁，票置已清残，退回打前水位。

    只清 ``半截/进行`` 票；``已成`` 同票对不动（交错袋里的正常票由此存活）。
    可重复调用：第二次没有选中票时返回空清单且不报错。
    """
    if 票号:
        t = c.execute("SELECT * FROM 快照票 WHERE 票号=?", (票号,)).fetchone()
        选中 = [t] if t is not None else []
    else:
        sql = "SELECT * FROM 快照票 WHERE 态 IN ('半截','进行')"
        params: list[Any] = []
        if 卷号:
            sql += " AND 卷号=?"
            params.append(卷号)
        sql += " ORDER BY 打时, 票号"
        选中 = c.execute(sql, params).fetchall()

    清残票: list[str] = []
    删层 = 删簿 = 删锁 = 0
    for t in 选中:
        pid = t["票号"]
        删层 += c.execute("DELETE FROM cow层叠 WHERE 票号=?", (pid,)).rowcount
        删簿 += c.execute("DELETE FROM 快照簿 WHERE 票号=?", (pid,)).rowcount
        删锁 += c.execute("DELETE FROM 卷锁 WHERE 票号=?", (pid,)).rowcount
        c.execute("UPDATE 快照票 SET 态=?, 决时=? WHERE 票号=?", (态_已清残, 现在(), pid))
        清残票.append(pid)
    c.commit()

    return {
        "动作": "半截清残",
        "清残票": 清残票,
        "删除层": 删层,
        "删除簿": 删簿,
        "删除锁": 删锁,
        "水位": 计数源(c, 卷号),
        "核证": 核证一轮(c, 卷号),
    }
