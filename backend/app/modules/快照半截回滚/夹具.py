"""快照半截任务 · 卷号分袋夹具工具。

夹具目录按卷号分袋：``fixtures/snap_half/<卷号>/<袋名>.json``。
每个袋内的层行带 ``层哈希``（规范字节的 SHA-256 十六进制），
目录下 ``SHA256SUMS`` 记录每个袋文件字节的 SHA-256。
“下载后十六进制对拍不得漂”由 :func:`对拍全部` 与
``scripts/夹具对拍.py`` / ``backend/tests/test_夹具对拍.py`` 共同钉死。

本模块只依赖标准库，可被服务链、测试与 scripts 共用。
"""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
from typing import Any, Iterable

袋根环境变量 = "SNAP_BAG_DIR"
清单名 = "SHA256SUMS"

# 层行参与哈希的身份字段（顺序固定，键排序后序列化）。
层哈希字段 = ("层号", "快照号", "卷号", "父层", "序", "摘要", "票号")


def 仓库根() -> Path:
    """/workspace —— 本文件位于 backend/app/modules/快照半截回滚/夹具.py。"""
    return Path(__file__).resolve().parents[4]


def 袋根目录() -> Path:
    """夹具袋根：``SNAP_BAG_DIR`` > ``预置目录/snap_half`` > 仓库 ``fixtures/snap_half``。"""
    显式 = os.environ.get(袋根环境变量)
    if 显式:
        return Path(显式)
    预置 = os.environ.get("预置目录")
    if 预置:
        return Path(预置) / "snap_half"
    return 仓库根() / "fixtures" / "snap_half"


def 读袋(路径: str | Path) -> dict[str, Any]:
    p = Path(路径)
    return json.loads(p.read_text(encoding="utf-8"))


def 写袋(路径: str | Path, 袋: dict[str, Any]) -> None:
    Path(路径).write_text(
        json.dumps(袋, ensure_ascii=False, indent=2, sort_keys=False) + "\n",
        encoding="utf-8",
    )


def 层规范字节(层行: dict[str, Any]) -> bytes:
    体 = {k: 层行.get(k, "") for k in 层哈希字段}
    return json.dumps(体, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")


def 层哈希值(层行: dict[str, Any]) -> str:
    return hashlib.sha256(层规范字节(层行)).hexdigest()


def 文件哈希(路径: str | Path) -> str:
    h = hashlib.sha256()
    with Path(路径).open("rb") as f:
        for 块 in iter(lambda: f.read(65536), b""):
            h.update(块)
    return h.hexdigest()


def 校验袋哈希(袋: dict[str, Any]) -> list[str]:
    """核对袋内每条层行的 ``层哈希``；返回错误描述列表（空=全对）。"""
    期望表 = {x.get("层号"): x.get("哈希", "") for x in 袋.get("层哈希", []) if isinstance(x, dict)}
    错: list[str] = []
    for 层行 in 袋.get("层行", []):
        实 = 层哈希值(层行)
        期 = 期望表.get(层行.get("层号"), "")
        if not 期:
            错.append(f"层 {层行.get('层号')} 缺层哈希十六进制")
        elif 期 != 实:
            错.append(f"层 {层行.get('层号')} 哈希漂移: 袋={期} 算={实}")
    return 错


def 更新袋哈希(根: str | Path | None = None) -> list[Path]:
    """重算每个袋的层哈希并回写（同时规整 JSON）；返回被更新的袋路径。"""
    根 = Path(根) if 根 else 袋根目录()
    更新: list[Path] = []
    for p in sorted(根.rglob("*.json")):
        袋 = 读袋(p)
        袋["层哈希"] = [
            {"层号": l.get("层号", ""), "哈希": 层哈希值(l)} for l in 袋.get("层行", [])
        ]
        写袋(p, 袋)
        更新.append(p)
    写清单(根)
    return 更新


def 清单路径(根: str | Path | None = None) -> Path:
    根 = Path(根) if 根 else 袋根目录()
    return 根 / 清单名


def 写清单(根: str | Path | None = None) -> Path:
    根 = Path(根) if 根 else 袋根目录()
    行 = []
    for p in sorted(根.rglob("*.json")):
        行.append(f"{文件哈希(p)}  {p.relative_to(根).as_posix()}")
    清单 = 清单路径(根)
    清单.write_text("\n".join(行) + ("\n" if 行 else ""), encoding="utf-8")
    return 清单


def 校验清单(根: str | Path | None = None) -> list[str]:
    """按 SHA256SUMS 做字节级十六进制对拍；返回错误行（空=不漂）。"""
    根 = Path(根) if 根 else 袋根目录()
    清单 = 清单路径(根)
    错: list[str] = []
    if not 清单.exists():
        return [f"缺清单 {清单}"]
    for 行 in 清单.read_text(encoding="utf-8").splitlines():
        if not 行.strip():
            continue
        hex, _, 相对 = 行.partition("  ")
        p = 根 / 相对.strip()
        if not p.exists():
            错.append(f"清单文件缺失: {相对}")
            continue
        实 = 文件哈希(p)
        if 实 != hex.strip():
            错.append(f"字节漂移 {相对}: 清单={hex.strip()} 实算={实}")
    return 错


def 找袋(袋名: str, 卷号: str | None = None, 根: str | Path | None = None) -> Path:
    """按 ``<根>/<卷号>/<袋名>.json`` 定位；不给卷号则全局唯一匹配。"""
    根 = Path(根) if 根 else 袋根目录()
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
    if not 命中:
        raise FileNotFoundError(f"夹具袋不存在: {袋名}（根={根}，卷号={卷号}）")
    raise FileNotFoundError(f"袋名 {袋名} 在多卷下歧义，请指定卷号: {[p.parent.name for p in 命中]}")


def 列袋(根: str | Path | None = None) -> list[Path]:
    根 = Path(根) if 根 else 袋根目录()
    return sorted(根.rglob("*.json"))


def 对拍全部(根: str | Path | None = None) -> tuple[bool, list[str]]:
    """清单字节对拍 + 每袋层哈希对拍。返回 (是否全过, 报告行)。"""
    根 = Path(根) if 根 else 袋根目录()
    报告: list[str] = [f"夹具根: {根}"]
    错: list[str] = []
    清单错 = 校验清单(根)
    if 清单错:
        错.extend(清单错)
        报告.extend("  [清单漂移] " + x for x in 清单错)
    else:
        报告.append(f"  SHA256SUMS 字节十六进制对拍: {len(list(根.rglob('*.json')))} 袋全部一致")
    for p in 列袋(根):
        袋 = 读袋(p)
        哈希错 = 校验袋哈希(袋)
        相对 = p.relative_to(根).as_posix()
        if 哈希错:
            错.extend(f"{相对}: {x}" for x in 哈希错)
            报告.extend(f"  [层哈希漂移] {x}" for x in 哈希错)
        else:
            n = len(袋.get("层行", []))
            报告.append(f"  [层哈希OK] {相对}（{n} 层）")
    报告.append("十六进制对拍结论: " + ("PASS 不漂" if not 错 else f"FAIL {len(错)} 处"))
    return not 错, 报告
