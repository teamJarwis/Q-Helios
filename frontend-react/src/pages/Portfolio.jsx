import { useState } from "react";
import { api, pct, usd } from "../api.js";
import { BarChart } from "../components/charts.jsx";
import { Badge, BusyButton, Empty, ErrorBox, Note, Tile, useApi, useToast , Select } from "../components/ui.jsx";
import { useData } from "../App.jsx";
import Icon from "../components/Icons.jsx";

export function FallTogether({ list, total }) {
  if (!list.length) return <div className="row"><Badge kind="good">No fall-together</Badge><span className="note">No two holdings lose 20% or more in the same scenario.</span></div>;
  return (
    <div className="warnbox stack">
      <div className="row"><Badge kind="serious">Fall together</Badge><b>{total} pair{total > 1 ? "s lose" : " loses"} on the same kind of day</b></div>
      {list.map((f, i) => <div key={i} className="note">{f.message}</div>)}
    </div>
  );
}

export function Plans({ r, onUse }) {
  if (!r.has_enough_data) return <div className="warnbox">{r.explanation}</div>;
  return (
    <div className="card stack"><h3>Ways it would have lost less</h3>
      <p className="note" style={{ margin: 0 }}>{r.explanation}</p>
      <Note>Average loss on the worst 1 day in 100 (ES 99%), in dollars. Grey = what you hold now.</Note>
      <BarChart items={r.plans} label={p => p.title} value={p => p.es_99_usd} fmt={v => usd(v)} highlight={p => p.kind === "current"}
        tip={p => `${p.title}\nES 99%: ${usd(p.es_99_usd)}\nVaR 99%: ${usd(p.var_99_usd)}\nvs now: ${usd(p.es_99_change_usd)}`} />
      <div className="grid">{r.plans.map((p, i) => (
        <div key={i} className={"card plan" + (p.kind === "current" ? " current" : "")}>
          <div className="row" style={{ justifyContent: "space-between" }}><b>{p.title}</b>{p.kind === "current" && <span className="chip">Now</span>}</div>
          <div className="row num"><span className="delta">{usd(p.es_99_usd)}</span><span className="note">on a 1-in-100 day</span></div>
          {p.kind !== "current"
            ? <Note>{p.es_99_change_usd >= 0 ? `Loses ${usd(p.es_99_change_usd, false)} less` : `Loses ${usd(-p.es_99_change_usd, false)} more`} than now
                {p.past_trade_roi_pct != null && ` · past trades averaged ${pct(p.past_trade_roi_pct, 2)}`}</Note>
            : p.past_trade_roi_pct != null && <Note>Past trades averaged {pct(p.past_trade_roi_pct, 2)}</Note>}
          <ul>{p.holdings.map(h => <li key={h.strategy_id}>{h.strategy_name}: {usd(h.amount_usd, false)}{h.stop_loss_pct ? ` · stop ${h.stop_loss_pct}%` : ""}</li>)}</ul>
          {p.notes.length > 0 && <Note>{p.notes.join(" ")}</Note>}
          {onUse && p.kind !== "current" && <button className="btn small" onClick={() => onUse(p)}>Load this into my holdings</button>}
        </div>))}
      </div>
    </div>
  );
}

export default function Portfolio() {
  const { strategies, holdings, setHoldings, addHolding, strategyName } = useData();
  const [cap, setCap] = useState(50), [others, setOthers] = useState(true);
  const [out, setOut] = useState(null), [err, setErr] = useState(null), [problem, setProblem] = useState("");
  const toast = useToast();
  const saved = useApi("/portfolios");
  const [loaded, setLoadedRaw] = useState(() => { try { return JSON.parse(localStorage.getItem("qh-loaded")); } catch { return null; } });
  const setLoaded = v => { setLoadedRaw(v); localStorage.setItem("qh-loaded", JSON.stringify(v)); };
  const unchanged = loaded && sameHoldings(holdings, loaded.holdings);
  const total = holdings.reduce((t, h) => t + (+h.amount_usd || 0), 0);
  const edit = (i, f, v) => setHoldings(hs => hs.map((h, j) => j !== i ? h : { ...h, [f]: f === "stop_loss_pct" ? (v === "" ? null : +v) : +v }));

  const check = () => {
    if (!holdings.length) return "Add at least one strategy.";
    const ids = holdings.map(h => h.strategy_id);
    if (new Set(ids).size !== ids.length) return "Each strategy can appear only once: change the amount instead.";
    for (const h of holdings) {
      if (!(h.amount_usd > 0)) return `${strategyName(h.strategy_id)}: the amount must be above $0.`;
      if (h.stop_loss_pct != null && (h.stop_loss_pct < 5 || h.stop_loss_pct > 95)) return `${strategyName(h.strategy_id)}: a stop-loss is between 5% and 95% (like Delta's slider), or empty.`;
    }
    return "";
  };
  const run = async () => {
    const p = check(); setProblem(p); if (p) return;
    const plain = holdings.map(h => ({ strategy_id: h.strategy_id, amount_usd: h.amount_usd }));
    try {
      setErr(null);
      if (unchanged) {
        const a = await api(`/portfolios/${loaded.id}/analysis?include_other_strategies=${others}&max_share_pct=${cap}`);
        setOut({ crash: a.crash, risk: a.risk, plans: a.what_if, past: a });
        return;
      }
      const [crash, risk, plans] = await Promise.all([
        api("/portfolio/crash-test", { method: "POST", body: { holdings: plain } }),
        api("/portfolio/risk", { method: "POST", body: { holdings: plain } }),
        api("/portfolio/what-if", { method: "POST", body: { holdings, max_share_pct: cap, include_other_strategies: others } }),
      ]);
      setOut({ crash, risk, plans });
    } catch (e) { setErr(e); }
  };

  return (
    <section>
      <h2>My portfolio</h2>
      <p className="lead">Add the strategies you hold or are considering: what a bad day would cost them together, and which ones fall on
        the same days. Options to compare, not advice.</p>
      <div className="side">
        <div className="stack">
        <SavedBar saved={saved} loaded={loaded} setLoaded={setLoaded} unchanged={unchanged} holdings={holdings}
          setHoldings={setHoldings} check={check} setProblem={setProblem} onLoad={() => setOut(null)} />
        <div className="card stack">
          <h3>Holdings{loaded && <span className="note" style={{ fontWeight: 400 }}> · {loaded.name}{unchanged ? "" : " (changed, not saved)"}</span>}</h3>
          {holdings.length ? holdings.map((h, i) => (
            <div className="holding" key={i}>
              <div><label>Strategy</label><Select style={{ width: "100%" }} value={h.strategy_id} onChange={e => edit(i, "strategy_id", e.target.value)}>
                {strategies.map(s => <option key={s.id} value={s.id}>{s.name}</option>)}</Select></div>
              <div><label>Amount $</label><input type="number" min="1" step="50" style={{ width: "100%" }} value={h.amount_usd} onChange={e => edit(i, "amount_usd", e.target.value)} /></div>
              <div><label>Stop-loss %</label><input type="number" min="5" max="95" placeholder="none" style={{ width: "100%" }} value={h.stop_loss_pct ?? ""} onChange={e => edit(i, "stop_loss_pct", e.target.value)} /></div>
              <button className="btn ghost small" aria-label="Remove" style={{ marginTop: 16 }} onClick={() => setHoldings(hs => hs.filter((_, j) => j !== i))}><Icon name="close" size={14} /></button>
            </div>)) : <Note>No holdings yet.</Note>}
          <button className="btn" onClick={() => {
            const free = strategies.find(s => !holdings.some(h => h.strategy_id === s.id));
            if (free) addHolding(free.id); }}>+ Add a strategy</button>
          {holdings.length > 0 && <Note>Total: ${total.toLocaleString()}</Note>}
          <label className="row note"><input type="checkbox" checked={others} onChange={e => setOthers(e.target.checked)} /> Also try mixes with strategies I don't hold</label>
          <label className="note">Most in one strategy: <b>{cap}%</b>
            <input type="range" min="20" max="100" step="5" value={cap} onChange={e => setCap(+e.target.value)} style={{ width: "100%" }} /></label>
          <BusyButton className="btn primary" onClick={run}>Crash-test my portfolio</BusyButton>
          <div className="field-err">{problem}</div>
        </div>
        </div>
        <div className="stack">
          {err ? <ErrorBox error={err} /> : !out ? <Empty>Add a strategy on the left, then press <b>Crash-test my portfolio</b>.<br />
            <span className="note">Tip: open any strategy and press “Add to portfolio”.</span></Empty> : <>
            {out.past ? <PastCard a={out.past} /> : <Note>Save this portfolio to also see what these amounts earned in the past.</Note>}
            <CrashCard r={out.crash} />
            <RiskCard r={out.risk} />
            <Plans r={out.plans} onUse={p => {
              setHoldings(p.holdings.map(h => ({ strategy_id: h.strategy_id, amount_usd: Math.round(h.amount_usd), stop_loss_pct: h.stop_loss_pct })));
              toast(`Loaded “${p.title}”. Press Crash-test to check it.`); window.scrollTo({ top: 0, behavior: "smooth" });
            }} />
          </>}
        </div>
      </div>
    </section>
  );
}

function CrashCard({ r }) {
  const { strategyName } = useData();
  const worst = r.scenarios.find(s => s.scenario_id === r.worst_scenario_id);
  const sorted = [...r.scenarios].sort((a, b) => a.pnl_usd - b.pnl_usd).slice(0, 8);
  return (
    <div className="card stack"><h3>Crash test of your portfolio</h3>
      <div className="tiles">
        <Tile big={usd(r.worst_pnl_usd)} what={`Worst scenario: ${worst?.scenario_name || "–"}`} />
        <Tile big={"$" + r.total_invested_usd.toLocaleString()} what="Invested" />
        <Tile big={r.diversification_ratio == null ? "–" : r.diversification_ratio.toFixed(2)} what="Fall-together ratio (1.00 = all lose on the same day)" />
      </div>
      <FallTogether list={r.fall_together} total={r.fall_together_total} />
      <Note style={{ margin: "8px 0 4px" }}>The 8 costliest scenarios for this portfolio</Note>
      <BarChart items={sorted} label={s => s.scenario_name} value={s => s.pnl_usd} fmt={v => usd(v)}
        tip={s => `${s.scenario_name}\nPortfolio: ${usd(s.pnl_usd)} (${pct(s.pnl_pct)})\n` +
          Object.entries(s.by_strategy_usd).map(([id, v]) => `${strategyName(+id)}: ${usd(v)}`).join("\n")} />
      {r.strategies_without_data.length > 0 && <Note>No number for: {r.strategies_without_data.map(strategyName).join(", ")} (not enough data).</Note>}
    </div>
  );
}

function RiskCard({ r }) {
  if (!r.has_enough_data) return <div className="warnbox">{r.explanation}</div>;
  return (
    <div className="card stack"><h3>Value at Risk of the whole portfolio</h3>
      <div className="tiles">
        <Tile big={usd(r.var_99_usd)} what={`1-in-100 day: the portfolio loses at least this, ${pct(r.var_99_pct)} (VaR 99%)`} />
        <Tile big={usd(r.es_99_usd)} what="Average of its worst 1-in-100 days (ES 99%)" />
        <Tile big={usd(r.var_95_usd)} what="1-in-20 day: it loses at least this (VaR 95%)" />
        <Tile big={r.diversification_benefit_pct == null ? "no number" : r.diversification_benefit_pct.toFixed(1) + "%"} what={`Diversification benefit vs. ${usd(r.standalone_var_99_sum_usd)} if each were measured alone`} />
      </div>
      <Note>How much each strategy adds to the loss on the worst days (ES 99%); the shares add up to the whole.</Note>
      <BarChart items={[...r.contributions].sort((a, b) => a.es_99_contribution_usd - b.es_99_contribution_usd)}
        label={c => c.strategy_name} value={c => c.es_99_contribution_usd} fmt={v => usd(v)}
        tip={c => `${c.strategy_name}\nAmount: ${usd(c.amount_usd, false)}\nAdds to ES 99%: ${usd(c.es_99_contribution_usd)} (${c.share_of_es_pct?.toFixed(0) ?? "–"}%)\nAlone, VaR 99%: ${usd(c.var_99_usd)}`} />
      <Note>{r.explanation} · {r.days_used} real stretches · {r.took_ms.toFixed(0)} ms</Note>
    </div>
  );
}

const sameHoldings = (a, b) => a.length === b.length && a.every((h, i) => h.strategy_id === b[i].strategy_id &&
  +h.amount_usd === +b[i].amount_usd && (h.stop_loss_pct ?? null) === (b[i].stop_loss_pct ?? null));
const toHoldings = p => p.holdings.map(h => ({ strategy_id: h.strategy_id, amount_usd: h.amount_usd, stop_loss_pct: h.stop_loss_pct }));

function SavedBar({ saved, loaded, setLoaded, unchanged, holdings, setHoldings, check, setProblem, onLoad }) {
  const [name, setName] = useState(""), [msg, setMsg] = useState("");
  const toast = useToast();
  const list = saved.data || [];
  const remember = p => setLoaded({ id: p.id, name: p.name, holdings: toHoldings(p) });
  const save = async asNew => {
    const p = check(); setProblem(p); if (p) return;
    try {
      setMsg("");
      const r = asNew
        ? await api("/portfolios", { method: "POST", body: { name, holdings } })
        : await api(`/portfolios/${loaded.id}`, { method: "PATCH", body: { holdings } });
      remember(r); setName(""); saved.reload(); toast(asNew ? `Saved “${r.name}”` : `Saved changes to “${r.name}”`);
    } catch (e) { setMsg(e.message); }
  };
  return (
    <div className="card stack">
      <h3>Saved portfolios</h3>
      {list.length ? <div className="sublist">{list.map(p => (
        <button key={p.id} aria-current={loaded?.id === p.id} onClick={() => { setHoldings(toHoldings(p)); remember(p); onLoad(); }}>
          <span>{p.name}</span><span className="note num">${p.total_usd.toLocaleString()} · {p.holdings.length}</span></button>))}</div>
        : <Note>None yet. Build one below (or on the Build page) and save it.</Note>}
      {loaded && <div className="row">
        <button className="btn small" disabled={unchanged} onClick={() => save(false)}>Save changes</button>
        <button className="btn small danger" onClick={async () => {
          if (!confirm(`Delete the saved portfolio “${loaded.name}”? This can't be undone.`)) return;
          try { await api(`/portfolios/${loaded.id}`, { method: "DELETE" }); toast(`Deleted “${loaded.name}”`); setLoaded(null); saved.reload(); }
          catch (e) { setMsg(e.message); }
        }}>Delete</button>
        <button className="btn small ghost" onClick={() => setLoaded(null)}>Start a new one</button>
      </div>}
      <div className="row">
        <input type="text" maxLength={200} placeholder="Name, e.g. My BTC mix" aria-label="Portfolio name" value={name}
          onChange={e => setName(e.target.value)} style={{ flex: 1, minWidth: 120 }} />
        <button className="btn small" disabled={!name.trim()} onClick={() => save(true)}>Save as new</button>
      </div>
      <div className="field-err">{msg}</div>
    </div>
  );
}

function PastCard({ a }) {
  return (
    <div className="card stack"><h3>What these amounts earned in the past</h3>
      <div className="tiles">
        <Tile big={usd(a.past_return_30d_usd)} what="Per 30 days, from the strategies' real trade results over the last 90 days" />
      </div>
      <table><tbody><tr><th>Strategy</th><th className="r">Past return / 30 days</th><th className="r">Trades counted</th></tr>
        {a.past_returns.map(x => <tr key={x.strategy_id}><td>{x.strategy_name}</td>
          <td className="r num">{pct(x.past_return_30d_pct, 2)}</td><td className="r num">{x.trades}</td></tr>)}</tbody></table>
      <Note>Past results, not a forecast. “no number” = fewer than 3 trades closed in the last 90 days.</Note>
    </div>
  );
}
