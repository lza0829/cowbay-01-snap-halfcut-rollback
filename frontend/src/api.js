const 基 = "/api";

export async function get(path) {
  const r = await fetch(基 + path);
  if (!r.ok) throw new Error(await r.text());
  return r.json();
}

export async function post(path, body = {}) {
  const r = await fetch(基 + path, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
  if (!r.ok) throw new Error(await r.text());
  return r.json();
}

// 后端半截错统一返回 {"detail":{"错码":"快照半截","消息":"..."}}（对撞为 409）。
// 页面把错码与消息同屏展示，便于断言与演示。
export function 错误文案(e) {
  const raw = e instanceof Error ? e.message : String(e);
  try {
    const j = JSON.parse(raw);
    const d = j && j.detail;
    if (d && typeof d === "object" && d.错码) {
      return `[${d.错码}] ${d.消息 || ""}`.trim();
    }
    if (typeof d === "string" && d) return d;
    if (j && j.错码) return `[${j.错码}] ${j.消息 || ""}`.trim();
  } catch {
    // 非 JSON 文本，原样返回
  }
  return raw;
}

// 前端生成的幂等键只走 ``正常:界面:`` 命名空间，与 ``半截:`` 注入道严格分键。
export function 新界面键(用途 = "打快照") {
  const 随机 =
    (globalThis.crypto && typeof globalThis.crypto.randomUUID === "function"
      ? globalThis.crypto.randomUUID().replace(/-/g, "")
      : Math.random().toString(36).slice(2, 12)) +
    Date.now().toString(36);
  return `正常:界面:卷甲:${用途}:${随机}`;
}
