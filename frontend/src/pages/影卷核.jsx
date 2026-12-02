import React, { useEffect, useState } from "react";
import { get, post, 错误文案 } from "../api.js";

const 卷选项 = [
  ["卷甲", "卷甲（主演示）"],
  ["卷乙", "卷乙（邻卷隔离）"],
  ["", "全卷"],
];

export default function 影卷核() {
  const [总核, set总核] = useState(null); // /影卷核：旧核对字段 + 同源计数 + 全局核证
  const [证, set证] = useState(null); // /核证?卷号=：本页核证表数据源
  const [卷号, set卷号] = useState("卷甲");
  const [错, set错] = useState("");
  const [动作报, set动作报] = useState("");
  const [对拍, set对拍] = useState(null);
  const [忙, set忙] = useState(""); // 当前在途动作名，防重复点

  const 拉核证 = async (卷 = 卷号) => {
    const q = 卷 ? `?卷号=${encodeURIComponent(卷)}` : "";
    const [总, 证报] = await Promise.all([get("/影卷核"), get(`/核证${q}`)]);
    set总核(总);
    set证(证报);
  };

  useEffect(() => {
    拉核证("卷甲").catch((e) => set错(错误文案(e)));
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const 换卷 = async (v) => {
    set卷号(v);
    set错("");
    set动作报("");
    try {
      await 拉核证(v);
    } catch (e) {
      set错(错误文案(e));
    }
  };

  const 动作 = async (名, fn, 报) => {
    if (忙) return;
    set忙(名);
    set错("");
    set动作报("");
    try {
      const r = await fn();
      set动作报(报(r));
      await 拉核证(卷号);
    } catch (e) {
      set错(错误文案(e));
    } finally {
      set忙("");
    }
  };

  const 跑对拍 = async () => {
    if (忙) return;
    set忙("对拍");
    set错("");
    try {
      const r = await get("/夹具对拍");
      set对拍(r);
      set动作报(`夹具十六进制对拍：${r.ok ? "PASS 不漂" : "FAIL"}（${r.报告.length} 条报告）`);
    } catch (e) {
      set错(错误文案(e));
    } finally {
      set忙("");
    }
  };

  const 当前卷提交 = 卷号 || "卷甲";

  return (
    <div className="卡">
      <h2>影卷核 · 快照半截回滚同票核证</h2>
      <p>
        权威归属：<b>快照簿权威</b>——快照对外宣称成功时，快照簿行与 COW 层必须同票可核。
        核证表四字段（票号/快照有无/层序/核对点）与错码
        <code> 快照半截</code> 同屏；卷册、快照簿、COW 层叠为同一轮核证快照。
      </p>

      <div className="钮行">
        <label className="卷选">
          核证范围
          <select value={卷号} onChange={(e) => 换卷(e.target.value)} data-testid="卷选择">
            {卷选项.map(([v, t]) => (
              <option value={v} key={v || "全"}>{t}</option>
            ))}
          </select>
        </label>
        <button
          className="主"
          onClick={() =>
            动作("注入", () => post("/半截注入", { 袋: "snap_half_torn", 卷号: 当前卷提交 }),
              (r) => `已注入半截袋 ${r.袋号 || r.袋文件}：票=${r.票号} 簿行=${r.簿行} 层行=${r.层行} 卷锁=${r.卷锁}（错码应点名 快照半截）`)
          }
          disabled={!!忙}
          data-testid="按钮-注入半截"
        >
          {忙 === "注入" ? "注入中…" : "注入半截负例"}
        </button>
        <button
          onClick={() =>
            动作("拉起", () => post("/半截拉起", { 卷号: 卷号 || null }),
              (r) => `拉起核清：空闲=${r.空闲} 卷锁占用=${r.卷锁占用}；隔离假活票=[${(r.隔离票 || []).join(", ")}]；残证保留可点验`)
          }
          disabled={!!忙}
          data-testid="按钮-拉起"
        >
          {忙 === "拉起" ? "拉起中…" : "半截拉起（禁假活）"}
        </button>
        <button
          onClick={() =>
            动作("清残", () => post("/半截清残", { 卷号: 卷号 || null }),
              (r) => `半截清残：清残票=[${(r.清残票 || []).join(", ")}] 删除簿=${r.删除簿} 删除层=${r.删除层} 删除锁=${r.删除锁}，已退回打前水位`)
          }
          disabled={!!忙}
          data-testid="按钮-清残"
        >
          {忙 === "清残" ? "清残中…" : "半截清残（退水位）"}
        </button>
        <button onClick={() => 拉核证(卷号).catch((e) => set错(错误文案(e)))}>刷新</button>
        <button onClick={跑对拍} disabled={!!忙} data-testid="按钮-夹具对拍">
          {忙 === "对拍" ? "对拍中…" : "夹具对拍"}
        </button>
      </div>

      {错 && <p className="错" data-testid="核证错">{错}</p>}
      {动作报 && <p className="动作报" data-testid="动作报">{动作报}</p>}
      {对拍 && (
        <pre className="对拍报" data-testid="对拍报告">{对拍.报告.join("\n")}
        </pre>
      )}

      {证 && (
        <>
          <div className="核顶" data-testid="核顶">
            <div className="核顶项">
              <span className="核顶签">交卷号</span>
              <b className="码" data-testid="交卷号">{证.交卷号}</b>
            </div>
            <div className="核顶项">
              <span className="核顶签">核对位</span>
              <span className={`pill ${证.核对位 === "通过" ? "绿" : "红"}`} data-testid="核对位">
                {证.核对位}
              </span>
            </div>
            <div className="核顶项">
              <span className="核顶签">错码</span>
              <span className={`pill ${证.错码 ? "红" : "灰"}`} data-testid="页错码">
                {证.错码 || "无"}
              </span>
            </div>
            <div className="核顶项">
              <span className="核顶签">范围</span>
              <b>{证.卷号}</b>
            </div>
          </div>

          {总核 && (
            <div className="徽行 徽行-小">
              <div className="徽 活徽">
                <div className="徽签">活快照徽（与总览台同源）</div>
                <div className="徽数" data-testid="核页活快照">{总核.活快照}</div>
              </div>
              <div className="徽 层徽">
                <div className="徽签">层数</div>
                <div className="徽数" data-testid="核页层数">{总核.层数}</div>
              </div>
              <div className="徽 警徽">
                <div className="徽签">半截票 / 卷锁占用</div>
                <div className="徽数">
                  <span data-testid="核页半截票">{总核.半截票}</span>
                  <span className="徽隔">/</span>
                  <span data-testid="核页卷锁">{总核.卷锁占用}</span>
                </div>
              </div>
              <div className="徽">
                <div className="徽签">旧核对位（影卷栈全链）</div>
                <div className="徽数 徽数-字">
                  <span className={`pill ${总核.核对位 === "通过" ? "绿" : "锈"}`}>{总核.核对位}</span>
                </div>
              </div>
            </div>
          )}

          <h3>核证票表 · 四字段与错码同屏（可断言）</h3>
          <div className="表壳">
            <table data-testid="核证表">
              <thead>
                <tr>
                  <th>票号（交卷号）</th>
                  <th>卷号</th>
                  <th>快照有无</th>
                  <th>层序</th>
                  <th>核对点</th>
                  <th>错码</th>
                </tr>
              </thead>
              <tbody>
                {证.票证.length === 0 && (
                  <tr><td colSpan={6} className="空">该范围暂无快照票（清台后为干净水位）。</td></tr>
                )}
                {证.票证.map((r) => (
                  <tr
                    key={r.票号}
                    className={r.错码 ? "行-错配" : r.核对点 === "已退回水位" ? "行-退回" : "行-通过"}
                    data-票号={r.票号}
                    data-错码={r.错码 || ""}
                  >
                    <td className="码">{r.票号}</td>
                    <td>{r.卷号}</td>
                    <td>
                      <span className={`pill ${r.快照有无 === "有" ? "绿" : r.快照有无 === "无" ? "灰" : "红"}`}>
                        {r.快照有无}
                      </span>
                    </td>
                    <td className="码">{r.层序}</td>
                    <td>{r.核对点}</td>
                    <td>{r.错码 ? <span className="pill 红">{r.错码}</span> : <span className="空">—</span>}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <p className="空 注">
            切开验法：抽掉半截证后再读活快照与层序——活快照只认「快照簿.态=活 JOIN 快照票.态=已成」；
            邻卷半截票按票卷号/簿源卷/层卷号三方对账，串卷行点名「邻卷串票」且不进本卷票证。
            游离簿 {证.游离簿} 行 · 游离层 {证.游离层} 行。
          </p>

          <h3>同轮三册 · 卷册</h3>
          <div className="表壳">
            <table>
              <thead><tr><th>卷号</th><th>名</th><th>态</th><th>父快照</th></tr></thead>
              <tbody>
                {证.卷册.map((v) => (
                  <tr key={v.卷号}><td className="码">{v.卷号}</td><td>{v.名}</td><td>{v.态}</td><td className="码">{v.父快照 || "—"}</td></tr>
                ))}
              </tbody>
            </table>
          </div>

          <h3>同轮三册 · 快照簿（票号绑定）</h3>
          <div className="表壳">
            <table>
              <thead><tr><th>快照号</th><th>源卷</th><th>票号</th><th>态</th><th>层代</th><th>引用数</th></tr></thead>
              <tbody>
                {证.快照簿.length === 0 && <tr><td colSpan={6} className="空">空</td></tr>}
                {证.快照簿.map((b) => (
                  <tr key={b.快照号} className={b.态 === "半截" ? "行-错配" : ""}>
                    <td className="码">{b.快照号}</td><td>{b.源卷}</td><td className="码">{b.票号 || "（无票）"}</td>
                    <td><span className={`pill ${b.态 === "活" ? "绿" : b.态 === "半截" ? "红" : "灰"}`}>{b.态}</span></td>
                    <td>{b.层代}</td><td>{b.引用数}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>

          <h3>同轮三册 · COW 层叠（按卷号 + 序）</h3>
          <div className="表壳">
            <table>
              <thead><tr><th>卷号</th><th>序</th><th>层号</th><th>快照号</th><th>票号</th><th>父层</th></tr></thead>
              <tbody>
                {证.COW层叠.length === 0 && <tr><td colSpan={6} className="空">空</td></tr>}
                {证.COW层叠.map((l) => (
                  <tr key={l.层号} className={l.票号 && 证.票证.find((r) => r.票号 === l.票号 && r.错码) ? "行-错配" : ""}>
                    <td>{l.卷号}</td><td>{l.序}</td><td className="码">{l.层号}</td>
                    <td className="码">{l.快照号}</td><td className="码">{l.票号 || "（无票）"}</td>
                    <td className="码">{l.父层 || "—"}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </>
      )}
    </div>
  );
}
