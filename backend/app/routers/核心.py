from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from app.db import 连接
from app.modules import 影卷栈
from app.modules import 快照半截回滚 as 半截
from app.modules.快照半截回滚 import 夹具

api = APIRouter()


def 行(r):
    return dict(r) if r is not None else None


def _半截异常(e: 半截.半截错) -> HTTPException:
    # 对撞闭用 409；其余半截/键混写用 400；响应体同屏带稳定错码。
    状态 = 409 if e.错码 == 半截.错码_对撞 else 400
    return HTTPException(
        status_code=状态,
        detail={"错码": e.错码, "消息": str(e)},
    )


@api.get("/健康")
def 健康():
    return {"ok": True, "服务": "影卷"}


@api.get("/总览")
def 总览():
    c = 连接()
    try:
        return 影卷栈.总览(c)
    finally:
        c.close()


@api.get("/空桩")
def 空桩列表():
    c = 连接()
    rows = [行(r) for r in c.execute("SELECT * FROM 空桩 ORDER BY 名").fetchall()]
    c.close()
    return rows


@api.get("/卷册")
def 列卷():
    c = 连接()
    rows = [行(r) for r in c.execute("SELECT * FROM 卷册 ORDER BY 入册时, 卷号").fetchall()]
    c.close()
    return rows


@api.get("/快照簿")
def 列快照():
    c = 连接()
    rows = [行(r) for r in c.execute("SELECT * FROM 快照簿 ORDER BY 打时 DESC").fetchall()]
    c.close()
    return rows


@api.get("/cow层叠")
def 列层():
    c = 连接()
    rows = [行(r) for r in c.execute("SELECT * FROM cow层叠 ORDER BY 卷号, 序, 层号").fetchall()]
    c.close()
    return rows


@api.get("/克隆册")
def 列克隆():
    c = 连接()
    rows = [行(r) for r in c.execute("SELECT * FROM 克隆册 ORDER BY 启时 DESC").fetchall()]
    c.close()
    return rows


@api.get("/回滚点")
def 列回滚():
    c = 连接()
    rows = [行(r) for r in c.execute("SELECT * FROM 回滚点 ORDER BY 落时 DESC").fetchall()]
    c.close()
    return rows


@api.get("/删账")
def 列删账():
    c = 连接()
    rows = [行(r) for r in c.execute("SELECT * FROM 删账 ORDER BY 记时 DESC").fetchall()]
    c.close()
    return rows


@api.get("/影卷核")
def 核():
    c = 连接()
    try:
        return 影卷栈.影卷核(c)
    finally:
        c.close()


@api.post("/演示清台")
def 清台():
    c = 连接()
    try:
        return 影卷栈.演示清台(c)
    finally:
        c.close()


class 快照体(BaseModel):
    卷号: str = "卷甲"


@api.post("/演示快照")
def 打快照(body: 快照体):
    c = 连接()
    try:
        return 影卷栈.演示快照(c, body.卷号)
    except 影卷栈.影卷异常 as e:
        raise HTTPException(400, str(e)) from e
    finally:
        c.close()


class 同票快照体(BaseModel):
    卷号: str = "卷甲"
    幂等键: str | None = None


@api.post("/同票打快照")
def 同票打快照(body: 同票快照体):
    """正常道同票原子打快照：票/簿/层同成败；同幂等键连点回放同票。"""
    c = 连接()
    try:
        return 半截.正常打快照(c, body.卷号, body.幂等键)
    except 半截.半截错 as e:
        raise _半截异常(e) from e
    finally:
        c.close()


@api.get("/核证")
def 核证(卷号: str | None = None):
    """核证页数据源：交卷号 + 四字段 + 错码，同轮带卷册/快照簿/COW层叠。"""
    c = 连接()
    try:
        return 半截.核证一轮(c, 卷号)
    finally:
        c.close()


class 半截注入体(BaseModel):
    袋: str = "snap_half_torn"
    卷号: str | None = "卷甲"


@api.post("/半截注入")
def 半截注入(body: 半截注入体):
    """按卷号分袋注入半截撕裂态（负例演练，走 半截: 独立键道）。"""
    c = 连接()
    try:
        return 半截.注入半截袋(c, body.袋, body.卷号)
    except (半截.半截错, FileNotFoundError) as e:
        raise HTTPException(400, str(e)) from e
    finally:
        c.close()


class 半截拉起体(BaseModel):
    卷号: str | None = None


@api.post("/半截拉起")
def 半截拉起(body: 半截拉起体):
    """拉起核清：隔离假活、清卷锁、出核证；残证保留可点验。"""
    c = 连接()
    try:
        return 半截.拉起核清(c, body.卷号)
    finally:
        c.close()


class 半截清残体(BaseModel):
    票号: str | None = None
    卷号: str | None = None


@api.post("/半截清残")
def 半截清残端点(body: 半截清残体):
    """半截清残：整票删残簿残层退回打前水位（独立函数，可重复调用）。"""
    c = 连接()
    try:
        return 半截.清残(c, body.票号, body.卷号)
    finally:
        c.close()


@api.get("/夹具对拍")
def 夹具对拍():
    """夹具目录 SHA256SUMS 字节十六进制对拍 + 袋内层哈希对拍。"""
    ok, 报告 = 夹具.对拍全部()
    return {"ok": ok, "报告": 报告}


class 克隆体(BaseModel):
    快照号: str


@api.post("/自快照克隆")
def 克隆(body: 克隆体):
    c = 连接()
    try:
        return 影卷栈.自快照克隆(c, body.快照号)
    except 影卷栈.影卷异常 as e:
        raise HTTPException(400, str(e)) from e
    finally:
        c.close()


class 删体(BaseModel):
    快照号: str


@api.post("/强删快照")
def 强删(body: 删体):
    c = 连接()
    try:
        return 影卷栈.强删快照(c, body.快照号)
    except 影卷栈.影卷异常 as e:
        raise HTTPException(400, str(e)) from e
    finally:
        c.close()


class 回滚体(BaseModel):
    卷号: str
    目标快照: str


@api.post("/封印回滚点")
def 封印(body: 回滚体):
    c = 连接()
    try:
        return 影卷栈.封印回滚点(c, body.卷号, body.目标快照)
    except 影卷栈.影卷异常 as e:
        raise HTTPException(400, str(e)) from e
    finally:
        c.close()
