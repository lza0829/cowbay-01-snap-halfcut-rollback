# -*- coding: utf-8 -*-
"""夹具卷号分袋十六进制对拍：SHA256SUMS 字节清单 + 袋内层哈希不得漂。"""
from __future__ import annotations

from app.modules.快照半截回滚 import 夹具
from 夹具袋 import FIX根


def test_夹具目录存在且按卷号分袋():
    assert (FIX根 / "卷甲" / "snap_half_ok.json").exists()
    assert (FIX根 / "卷甲" / "snap_half_torn.json").exists()
    assert (FIX根 / "卷乙" / "snap_half_torn.json").exists()
    assert (FIX根 / "SHA256SUMS").exists()
    卷袋 = {p.parent.name for p in FIX根.rglob("*.json")}
    assert {"卷甲", "卷乙"} <= 卷袋


def test_全部袋十六进制对拍不漂():
    ok, 报告 = 夹具.对拍全部(FIX根)
    assert ok, "\n".join(报告)


def test_主负袋层哈希规则可复算():
    袋 = 夹具.读袋(FIX根 / "卷甲" / "层落成功快照回滚.json")
    assert 夹具.校验袋哈希(袋) == []
    层 = 袋["层行"][0]
    登记 = next(x["哈希"] for x in 袋["层哈希"] if x["层号"] == 层["层号"])
    assert 登记 == 夹具.层哈希值(层)
    assert len(登记) == 64  # SHA-256 十六进制
    # 改一个字段就必须对不上（证明对拍真的在钉内容）。
    漂移 = dict(层, 摘要="被改过")
    assert 夹具.层哈希值(漂移) != 登记
