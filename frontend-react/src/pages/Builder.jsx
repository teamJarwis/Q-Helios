import { useState } from "react";
import { api, pct, usd } from "../api.js";
import { FrontierChart } from "../components/charts.jsx";
import { BusyButton, Empty, ErrorBox, Note, Tile, useToast } from "../components/ui.jsx";
import { go, useData } from "../App.jsx";

export default function Builder() {
  const { strategies } = useData();
  const [form, setForm] = useState({ budget_usd: 1000, max_loss_99_usd: "", max_share_pct: 50, stop_loss_pct: "" });
  const [pool, setPool] = useState(null);
  const [r, setR] = useState(null), [err, setErr] = useState(null), [sel, setSel] = useState(null);
  const set = k => e => setForm({ ...form, [k]: e.target.value });
  const chosen = pool ?? strategies.map(s => s.id);

  const run = async () => {
    const body = { budget_usd: +form.budget_usd, max_share_pct: +form.max_share_pct };
    if (form.max_loss_99_usd !== "") body.max_loss_99_usd = +form.max_loss_99_usd;
    if (form.stop_loss_pct !== "") body.stop_loss_pct = +form.stop_loss_pct;
    if (pool) body.strategy_ids = pool;
    try { setErr(null); const d = await api("/portfolio/builder", { method: "POST", body }); setR(d); setSel(d.best_within_limit ? "best" : 0); }
    catch (e) { setErr(e); }
  };
  const point = r && (sel === "best" ? r.best_within_limit : r.points[sel]);

  return (
    <section>
      <h2>Build a portfolio</h2>
      <p className="lead">Your budget in; for each level of risk, the mix of strategies that earned the most in the past (the efficient
        frontier). You pick; past returns are not a forecast.</p>
      <div className="card stack">
        <div className="form">
          <label>Budget ($)<input type="number" min="1" value={form.budget_usd} onChange={set("budget_usd")} /></label>
          <label>Most I accept losing on a 1-in-100 day ($, optional)<input type="number" min="1" placeholder="no limit" value={form.max_loss_99_usd} onChange={set("max_loss_99_usd")} /></label>
          <label>Most in one strategy (%)<input type="number" min="5" max="100" value={form.max_share_pct} onChange={set("max_share_pct")} /></label>
          <label>Same stop-loss on all (%, optional)<input type="number" min="5" max="95" placeholder="none" value={form.stop_loss_pct} onChange={set("stop_loss_pct")} /></label>
          <BusyButton className="btn primary" onClick={run}>Build the frontier</BusyButton>
        </div>
        <details>
          <summary>Strategies it may use ({chosen.length} of {strategies.length})</summary>
          <div className="row" style={{ marginBottom: 6 }}>
            <button className="btn small" onClick={() => setPool(null)}>All</button>
            <button className="btn small" onClick={() => setPool([])}>None</button>
          </div>
          <div className="grid" style={{ gridTemplateColumns: "repeat(auto-fill, minmax(230px, 1fr))", gap: 4 }}>
            {strategies.map(s => <label key={s.id} className="row note">
              <input type="checkbox" checked={chosen.includes(s.id)} onChange={e => setPool(e.target.checked ? [...chosen, s.id] : chosen.filter(i => i !== s.id))} />
              {s.name}</label>)}
          </div>
        </details>
        {err && <ErrorBox error={err} />}
      </div>

      {r && !r.has_enough_data && <div className="warnbox" style={{ marginTop: 14 }}>{r.explanation}</div>}
      {r && r.has_enough_data && <>
        <div className="tiles" style={{ marginTop: 14 }}>
          <Tile big={usd(r.points[0].es_99_usd)} what={`Least risky mix, on a 1-in-100 day (past return ${usd(r.points[0].past_return_30d_usd)} / 30 days)`} />
          <Tile big={usd(r.points.at(-1).past_return_30d_usd)} what={`Highest past return per 30 days (risk ${usd(r.points.at(-1).es_99_usd)} on a 1-in-100 day)`} />
          {r.best_within_limit
            ? <Tile big={usd(r.best_within_limit.past_return_30d_usd)} what={`Highest past return inside your $${(+form.max_loss_99_usd).toLocaleString()} limit`} />
            : form.max_loss_99_usd !== "" && <Tile big="none" what="No mix stays inside your limit" />}
        </div>
        <div className="card">
          <h3>Risk against past return</h3>
          <FrontierChart points={r.points} best={r.best_within_limit} selected={sel} onSelect={setSel}
            limit={form.max_loss_99_usd !== "" ? +form.max_loss_99_usd : null} />
          <p className="note">{r.explanation}</p>
        </div>
        {point && <PointCard p={point} />}
        <div className="card" style={{ marginTop: 14 }}>
          <h3>Every mix on the frontier</h3>
          <div className="scroll"><table><tbody>
            <tr><th>Mix</th><th className="r">Loss on a 1-in-100 day</th><th className="r">Past return / 30 days</th><th>Strategies</th><th /></tr>
            {[...(r.best_within_limit ? [["best", r.best_within_limit]] : []), ...r.points.map((p, i) => [i, p])].map(([k, p]) => (
              <tr key={k} style={sel === k ? { background: "var(--accent-soft)" } : undefined}>
                <td><b>{p.label}</b>{p.within_limit === false && <span className="note"> · over your limit</span>}</td>
                <td className="r num">{usd(p.es_99_usd)}</td>
                <td className="r num">{usd(p.past_return_30d_usd)} <span className="note">({pct(p.past_return_30d_pct, 1)})</span></td>
                <td className="note">{p.holdings.map(h => h.strategy_name).join(", ")}</td>
                <td className="r"><button className="btn small" onClick={() => { setSel(k); window.scrollTo({ top: 300, behavior: "smooth" }); }}>Show</button></td>
              </tr>))}
          </tbody></table></div>
        </div>
        <details className="card" style={{ marginTop: 14 }}>
          <summary>Strategies used and their past returns</summary>
          <table><tbody><tr><th>Strategy</th><th className="r">Past return / 30 days</th><th className="r">Trades (90 days)</th></tr>
            {r.strategies_used.map(s => <tr key={s.strategy_id}><td>{s.strategy_name}</td><td className="r num">{pct(s.past_return_30d_pct, 2)}</td><td className="r num">{s.trades}</td></tr>)}</tbody></table>
          {Object.keys(r.left_out).length > 0 && <Note>Left out: {Object.entries(r.left_out).map(([id, why]) => `${strategies.find(s => s.id === +id)?.name || id} (${why})`).join("; ")}</Note>}
        </details>
      </>}
      {!r && !err && <Empty style={{ marginTop: 14 }}>Set your budget and press <b>Build the frontier</b>.</Empty>}
    </section>
  );
}

function PointCard({ p }) {
  const { setHoldings } = useData();
  const [name, setName] = useState(""), [msg, setMsg] = useState("");
  const toast = useToast();
  const holdings = p.holdings.map(h => ({ strategy_id: h.strategy_id, amount_usd: Math.round(h.amount_usd), stop_loss_pct: h.stop_loss_pct }));
  return (
    <div className="card stack" style={{ marginTop: 14 }}>
      <div className="row" style={{ justifyContent: "space-between" }}><h3>{p.label}</h3>
        <span className="note">{usd(p.es_99_usd)} on an average worst 1-in-100 day · at least {usd(p.var_99_usd)} on a 1-in-100 day · past return {usd(p.past_return_30d_usd)} / 30 days</span></div>
      <table><tbody><tr><th>Strategy</th><th className="r">Amount</th><th className="r">Share</th></tr>
        {p.holdings.map(h => { const total = p.holdings.reduce((t, x) => t + x.amount_usd, 0); return (
          <tr key={h.strategy_id}><td>{h.strategy_name}</td><td className="r num">{usd(h.amount_usd, false)}</td>
            <td className="r num">{(100 * h.amount_usd / total).toFixed(0)}%</td></tr>); })}</tbody></table>
      {p.notes.map((n, i) => <div key={i} className="warnbox note">{n}</div>)}
      <div className="row">
        <button className="btn" onClick={() => { setHoldings(holdings); localStorage.removeItem("qh-loaded"); toast("Loaded into My portfolio"); go("portfolio"); }}>
          Open in My portfolio</button>
        <input type="text" maxLength={200} placeholder="Name to save it under" aria-label="Portfolio name" value={name} onChange={e => setName(e.target.value)} />
        <BusyButton className="btn" disabled={!name.trim()} onClick={async () => {
          try { setMsg(""); const s = await api("/portfolios", { method: "POST", body: { name, holdings } }); toast(`Saved “${s.name}”`); setName(""); }
          catch (e) { setMsg(e.message); }
        }}>Save as portfolio</BusyButton>
      </div>
      <div className="field-err">{msg}</div>
      <Note>An option to compare, not advice. Measured on past moves and past trade results; the future can differ.</Note>
    </div>
  );
}
