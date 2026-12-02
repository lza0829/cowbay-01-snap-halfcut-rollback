import React, { useEffect, useRef, useState } from "react";
import { get, post, 错误文案, 新界面键 } from "../api.js";

export default function 总览台() {
  const [概, set概] = useState(null);
  const [空桩, set空桩] = useState([]);
  const [错, set错] = useState("");
  const [最近票, set最近票] = useState(null);
  const [连点报, set连点报] = useState("");
  // 同步 busy 守卫：一次点击意图在途时，后续点击直接忽略（防前端连点）。
  const 打钮忙 = useRef(false);
  const 连点忙 = useRef(false);
  const [打忙态, set打忙态] = useState(false);
  const [连点忙态, set连点忙态] = useState(false);

  const 刷 = async () => {
    set错("");
    const [概数据, 空桩数据] = await Promise.all([get("/总览"), get("/空桩")]);
    set概(概数据);
    set空桩(空桩数据);
  };

  useEffect(() => {
    刷().catch((e) => set错(错误文案(e)));
  }, []);

  const 跑 = async (fn) => {
    try {
      set错("");
      await fn();
      await 刷();
    } catch (e) {
      set错(错误文案(e));
    }
  };

  // 同票原子打快照：每次真实点击意图生成一个新的正常键；
  // 在途期间按钮禁用 + ref 守卫双保险，前端绝不本地加减徽标。
  const 打快照 = async () => {
    if (打钮忙.current) return;
    打钮忙.current = true;
    set打忙态(true);
    set错("");
    try {
      const 键 = 新界面键("打快照");
      const 回执 = await post("/同票打快照", { 卷号: "卷甲", 幂等键: 键 });
      set最近票({
        票号: 回执.票号,
        快照号: 回执.快照号,
        层号: 回执.层号,
        层序: (回执.层序 || []).join(","),
        重放: 回执.重放,
        键,
      });
      await 刷();
    } catch (e) {
      set错(错误文案(e));
    } finally {
      打钮忙.current = false;
      set打忙态(false);
    }
  };

  // 连点两次同键演练：两个请求同一幂等键并发，后端键锁+唯一票回放同一票。
  const 连点同键 = async () => {
    if (连点忙.current) return;
    连点忙.current = true;
    set连点忙态(true);
    set错("");
    set连点报("");
    try {
      const 键 = 新界面键("连点同键");
      const [a, b] = await Promise.all([
        post("/同票打快照", { 卷号: "卷甲", 幂等键: 键 }),
        post("/同票打快照", { 卷号: "卷甲", 幂等键: 键 }),
      ]);
      const 同票 = a.票号 === b.票号;
      set连点报(
        `同键并发两次 → 票号一致：${同票 ? "是" : "否"}（${a.票号}）；` +
          `首打重放=${a.重放} / 次打重放=${b.重放}；后端只成一票一对簿层，未冒充双线程。`
      );
      await 刷();
    } catch (e) {
      set错(错误文案(e));
    } finally {
      连点忙.current = false;
      set连点忙态(false);
    }
  };

  return (
    <div className="卡">
      <h2>总览台</h2>
      <p>
        快照簿权威 · 同票可核：活快照徽与 COW 层数是两个分列计数，全部取自后端同一计数源
        <code> 半截.计数源</code>，前端不做任何本地加减。
      </p>
      <div className="钮行">
        <button
          className="主"
          onClick={打快照}
          disabled={打忙态}
          data-testid="按钮-同票打快照"
        >
          {打忙态 ? "打快照中…" : "打快照（同票原子）"}
        </button>
        <button onClick={连点同键} disabled={连点忙态} data-testid="按钮-连点同键">
          {连点忙态 ? "同键并发中…" : "连点两次同键演练"}
        </button>
        <button onClick={() => 跑(() => post("/演示清台"))}>演示清台</button>
        <button onClick={() => 刷().catch((e) => set错(错误文案(e)))}>刷新</button>
      </div>
      {错 && <p className="错" data-testid="总览错">{错}</p>}
      {连点报 && <p className="动作报" data-testid="连点报">{连点报}</p>}

      {概 && (
        <>
          <div className="徽行" data-testid="徽行">
            <div className={`徽 活徽 ${概.半截票 > 0 || 概.卷锁占用 > 0 ? "徽-警" : ""}`}>
              <div className="徽签">活快照徽（同票已成 · 簿活）</div>
              <div className="徽数" data-testid="活快照徽">{概.活快照}</div>
              <div className="徽注">与核证页占用同一计数源 /总览 → 计数源</div>
            </div>
            <div className="徽 层徽">
              <div className="徽签">COW 层数（按卷序）</div>
              <div className="徽数" data-testid="层数徽">{概.层数}</div>
              <div className="徽注">其中绑已成票同票层 {概.同票层数} 层</div>
            </div>
            <div className="徽 警徽">
              <div className="徽签">半截票 / 卷锁占用</div>
              <div className="徽数">
                <span data-testid="半截票徽">{概.半截票}</span>
                <span className="徽隔">/</span>
                <span data-testid="卷锁徽">{概.卷锁占用}</span>
              </div>
              <div className="徽注">半截未拉起时为非零；拉起核清后锁归零</div>
            </div>
          </div>

          <div className="格">
            {[
              ["卷数", 概.卷数],
              ["快照簿行", 概.快照数],
              ["克隆数", 概.克隆数],
              ["回滚点", 概.回滚点],
              ["删账行", 概.删账行],
            ].map(([k, v]) => (
              <div className="项" key={k}>
                {k}
                <b>{v}</b>
              </div>
            ))}
          </div>
        </>
      )}

      {最近票 && (
        <div className="回执" data-testid="最近回执">
          <h3>最近一张同票快照（层序与快照号同屏）</h3>
          <div className="格">
            <div className="项">票号（交卷号）<b className="码">{最近票.票号}</b></div>
            <div className="项">快照号<b className="码">{最近票.快照号}</b></div>
            <div className="项">COW 层号<b className="码">{最近票.层号}</b></div>
            <div className="项">本卷层序<b>{最近票.层序}</b></div>
            <div className="项">回放<b>{最近票.重放 ? "是（同键回放）" : "否（新票）"}</b></div>
          </div>
        </div>
      )}

      <h2 style={{ marginTop: 18 }}>空桩</h2>
      <p>邻题扩展入口；「快照半截回滚」已实装为同票链路。</p>
      <div className="表壳">
        <table>
          <thead>
            <tr>
              <th>名</th>
              <th>说明</th>
              <th>态</th>
            </tr>
          </thead>
          <tbody>
            {空桩.map((r) => (
              <tr key={r.名}>
                <td>{r.名}</td>
                <td>{r.说明}</td>
                <td>
                  <span className={`pill ${r.态 === "实装" ? "绿" : "灰"}`}>{r.态}</span>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  );
}
