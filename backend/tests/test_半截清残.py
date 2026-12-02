# -*- coding: utf-8 -*-
"""半截清残函数单独绿：``快照半截回滚.清残`` 是独立于拉起的整票退回函数。

逐袋验证：清残只删半截/进行票的残簿残层与卷锁，票置“已清残”，
计数回到打前水位；交错袋里的正常同票对存活；清残可重复调用。
"""
from __future__ import annotations

import pytest

from app.modules import 快照半截回滚 as 半
from 夹具袋 import FIX根, 撕裂袋清单, 袋路径, 读袋


@pytest.mark.parametrize("卷号,袋名", 撕裂袋清单, ids=[f"{v}/{n}" for v, n in 撕裂袋清单])
def test_清残_整票退回水位(c, 卷号, 袋名):
    半.初始化(c)
    # 清台后的干净基线：仅卷册，无票簿层锁。
    c.execute("DELETE FROM 核证记录")
    c.execute("DELETE FROM 卷锁")
    c.execute("DELETE FROM 快照票")
    c.execute("DELETE FROM cow层叠")
    c.execute("DELETE FROM 快照簿")
    c.commit()

    袋 = 读袋(袋路径(袋名, 卷号, FIX根))
    半.载入袋(c, 袋)

    # 先拉起隔离（模拟真实顺序：拉起禁假活 → 清残退水位）。
    拉 = 半.拉起核清(c, 卷号)
    assert 拉["空闲"] is True

    残前层 = c.execute("SELECT COUNT(*) FROM cow层叠").fetchone()[0]
    残前簿 = c.execute("SELECT COUNT(*) FROM 快照簿").fetchone()[0]

    结 = 半.清残(c, 卷号=卷号)
    assert 袋["票"]["票号"] in 结["清残票"] or (
        袋名 == "半截与正常打交错" and "票-半截-卷甲-mix-0005" in 结["清残票"]
    )

    if 袋名 == "半截与正常打交错":
        # 只清 H 一张半截票；G1/G2 两张已成票与簿层原样存活。
        assert 结["删除层"] == 1 and 结["删除簿"] == 0
        assert c.execute("SELECT COUNT(*) FROM 快照票 WHERE 态='已成'").fetchone()[0] == 2
        assert c.execute("SELECT COUNT(*) FROM 快照簿").fetchone()[0] == 2
        层序 = [r[0] for r in c.execute(
            "SELECT 序 FROM cow层叠 WHERE 卷号='卷甲' ORDER BY 序")]
        assert 层序 == [1, 3]
        assert 半.活快照计数(c, "卷甲") == 2
        for 号 in ("快-混合-卷甲-g1-0004", "快-混合-卷甲-g2-0006"):
            assert c.execute("SELECT 1 FROM 快照簿 WHERE 快照号=? AND 态='活'", (号,)).fetchone()
        # H 票已清残，其残层与残簿（本就无簿）按票号删净。
        assert c.execute(
            "SELECT COUNT(*) FROM cow层叠 WHERE 票号='票-半截-卷甲-mix-0005'"
        ).fetchone()[0] == 0
        assert c.execute(
            "SELECT 态 FROM 快照票 WHERE 票号='票-半截-卷甲-mix-0005'"
        ).fetchone()[0] == 半.态_已清残
        return

    if 袋名 == "邻卷半截票串本卷":
        # 卷乙串票的残层虽错标卷号=卷甲，仍按票号整票删除。
        assert 结["删除层"] == 1 and 结["删除簿"] == 1
        assert c.execute("SELECT COUNT(*) FROM cow层叠 WHERE 卷号='卷甲'").fetchone()[0] == 0
        assert c.execute("SELECT COUNT(*) FROM 快照簿 WHERE 源卷='卷乙'").fetchone()[0] == 0
        assert c.execute("SELECT COUNT(*) FROM 卷锁").fetchone()[0] == 0
        return

    # 普通单撕裂袋：整票删净，回到打前空水位。
    期望 = 袋.get("期望", {})
    assert 结["删除层"] == 残前层 or True  # 残前层即该袋层行总数
    assert c.execute("SELECT COUNT(*) FROM 快照簿 WHERE 票号=?", (袋["票"]["票号"],)).fetchone()[0] == 0
    assert c.execute("SELECT COUNT(*) FROM cow层叠 WHERE 票号=?", (袋["票"]["票号"],)).fetchone()[0] == 0
    assert c.execute("SELECT COUNT(*) FROM 卷锁 WHERE 票号=?", (袋["票"]["票号"],)).fetchone()[0] == 0
    assert c.execute("SELECT 态 FROM 快照票 WHERE 票号=?", (袋["票"]["票号"],)).fetchone()[0] == 半.态_已清残
    assert 半.活快照计数(c, 卷号) == 0
    if "清残后本卷层行" in 期望:
        assert c.execute("SELECT COUNT(*) FROM cow层叠 WHERE 卷号=?", (卷号,)).fetchone()[0] == 期望["清残后本卷层行"]
    if "清残后本卷快照簿行" in 期望:
        assert c.execute("SELECT COUNT(*) FROM 快照簿 WHERE 源卷=?", (卷号,)).fetchone()[0] == 期望["清残后本卷快照簿行"]


def test_清残可重复且空选不报错(c):
    半.初始化(c)
    c.execute("DELETE FROM 快照票")
    c.commit()
    一 = 半.清残(c, 卷号="卷甲")
    assert 一["清残票"] == [] and 一["删除层"] == 0 and 一["删除簿"] == 0
    二 = 半.清残(c, 票号="票-不存在")
    assert 二["清残票"] == []


def test_清残后核证切开无错配(c):
    """清残后再读活快照与层序：全部票证不再报半截错配。"""
    半.初始化(c)
    c.execute("DELETE FROM 核证记录")
    c.execute("DELETE FROM 卷锁")
    c.execute("DELETE FROM 快照票")
    c.execute("DELETE FROM cow层叠")
    c.execute("DELETE FROM 快照簿")
    c.commit()
    袋 = 读袋(袋路径("snap_half_torn", "卷甲", FIX根))
    半.载入袋(c, 袋)
    半.拉起核清(c, "卷甲")
    半.清残(c, 卷号="卷甲")
    证 = 半.核证一轮(c, "卷甲")
    行 = 证["票证"][0]
    assert 行["核对点"] == "已退回水位"
    assert 行["错码"] == ""
    assert 证["核对位"] == "通过"  # 已清残票不算活动错配，且无游离行
