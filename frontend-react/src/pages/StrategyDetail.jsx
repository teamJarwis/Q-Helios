import { useState } from "react";
import { api, day, money, pct, usd, when } from "../api.js";
import { CrashChart } from "../components/charts.jsx";
import { ExplainPanel, TradeWhyPanel } from "../components/Explain.jsx";
import { Badge, BusyButton, Empty, ErrorBox, Loaded, Note, Tile, useApi, useToast , Select } from "../components/ui.jsx";
import { useData } from "../App.jsx";
import Icon from "../components/Icons.jsx";
import { LeveragePanel } from "./Leverage.jsx";
import { DriftBadge, DriftPanel } from "./Alarms.jsx";

const TABS = [["crash", "Crash test"], ["alarm", "Acting differently?"], ["why", "Why each trade"], ["risk", "Bad-day risk"], ["leverage", "Leverage"], ["trades", "Trades"], ["results", "Saved results"], ["about", "Details"]];

export default function StrategyDetail({ id, tab: startTab }) {
  const { byId, addHolding, holdings } = useData();
  const s = byId[id];
  const card = useApi(`/strategies/${id}/risk-card`);
  const [tab, setTab] = useState(TABS.some(t => t[0] === startTab) ? startTab : "crash");
  const drift = useApi(`/strategies/${id}/drift`);
  const toast = useToast();
  if (!s) return <section><a className="crumb" href="#/strategies"><Icon name="back" size={16} />All strategies</a><div className="skeleton" /></section>;
  const c = card.data;
  const held = holdings.some(h => h.strategy_id === id);
  return (
    <section>
      <a className="crumb" href="#/strategies"><Icon name="back" size={16} />All strategies</a>
      <div className="page-head">
        <div><h2>{s.name}</h2><div className="meta">{s.provider} · {s.underlying} {s.instrument_type}{s.style ? " · " + s.style : ""}{s.leverage ? ` · ${s.leverage}× leverage` : ""}</div>
          {drift.data && <button className="btn small ghost" onClick={() => setTab("alarm")} style={{ paddingLeft: 0 }}>
            <DriftBadge status={drift.data.status} /> <span className="note">{drift.data.headline}</span></button>}</div>
        <button className="btn" disabled={held} onClick={() => { addHolding(id); toast(`${s.name} added to your portfolio`); }}>
          {held ? <><Icon name="check" size={16} />In your portfolio</> : <><Icon name="plus" size={16} />Add to portfolio</>}</button>
      </div>
      {card.error?.status === 404 ? <div className="warnbox" style={{ margin: "12px 0" }}>No risk card yet: it's scored every hour. You can still run a crash test below.</div>
        : card.error ? <ErrorBox error={card.error} /> : c ? <>
          <div className="summary" style={{ margin: "12px 0" }}>{c.summary}</div>
          <div className="tiles">
            <Tile big={pct(c.var_99_pct)} what="1-in-100 day: it loses at least this (VaR 99%)" />
            <Tile big={pct(c.es_99_pct)} what="Average of its worst 1-in-100 days (ES 99%)" />
            <Tile big={pct(c.worst_day_pct)} what={`Worst real day (${day(c.worst_day_end)})`} />
            <Tile big={usd(c.money_at_risk_99_usd)} what="Subscribers' money at risk on a 1-in-100 day" />
          </div>
          <ExplainPanel strategyId={id} /></> : <div className="skeleton" />}
      <div className="subtabs" role="tablist">
        {TABS.map(([k, t]) => <button key={k} role="tab" aria-selected={tab === k} onClick={() => setTab(k)}>{t}</button>)}
      </div>
      {tab === "crash" && <CrashTab s={s} card={c} />}
      {tab === "alarm" && <DriftPanel strategyId={id} />}
      {tab === "why" && <TradeWhyPanel strategyId={id} />}
      {tab === "risk" && <RiskTab s={s} card={c} />}
      {tab === "leverage" && <LeveragePanel strategyId={id} />}
      {tab === "trades" && <TradesTab id={id} />}
      {tab === "results" && <ResultsTab id={id} />}
      {tab === "about" && <AboutTab s={s} />}
    </section>
  );
}

function CrashTab({ s, card }) {
  const { shocksById } = useData();
  const [stop, setStop] = useState(0), [n, setN] = useState(10), [method, setMethod] = useState("expiry");
  const [run, setRun] = useState(null), [err, setErr] = useState(null);
  const lines = run ? run.results : card?.crash || [];
  const worst = run?.results.filter(x => x.loss_pct != null).sort((a, b) => a.loss_pct - b.loss_pct)[0];
  const go = async () => {
    const body = { trades_to_test: n, method };
    if (stop >= 5) body.stop_loss_pct = stop;
    try { setErr(null); setRun(await api(`/strategies/${s.id}/crash-test`, { method: "POST", body })); }
    catch (e) { setErr(e); }
  };
  return (
    <div className="card">
      <div className="row" style={{ justifyContent: "space-between" }}><h3>Crash test</h3>
        <span className="note">{run ? `Just now · ${run.took_ms.toFixed(0)} ms` : card ? "From the hourly scoring, " + when(card.calculated_at) : ""}</span></div>
      <div className="row note" style={{ marginBottom: 8 }}>
        <label>Stop-loss <b>{stop ? stop + "%" : "off"}</b> <input type="range" min="0" max="95" step="5" value={stop} onChange={e => setStop(+e.target.value)} /></label>
        <label>Trades tested <Select value={n} onChange={e => setN(+e.target.value)}>{[5, 10, 20, 30].map(v => <option key={v}>{v}</option>)}</Select></label>
        <label>Method <Select value={method} onChange={e => setMethod(e.target.value)}>
          <option value="expiry">Held to expiry</option><option value="horizon">Repriced at the scenario's end</option></Select></label>
        <BusyButton className="btn primary small" onClick={go}>Run crash test now</BusyButton>
      </div>
      {err ? <ErrorBox error={err} /> : lines.length ? <CrashChart lines={lines} coin={s.underlying} shocksById={shocksById} />
        : <Empty>No crash test yet. Press “Run crash test now”.</Empty>}
      {run && <Note>{run.results.length} scenarios tested and saved. </Note>}
      {worst && <details><summary>How this was worked out (worst scenario)</summary><p className="note">{worst.explanation}</p></details>}
    </div>
  );
}

function Greeks({ g }) {
  if (!g) return null;
  return (
    <div className="card"><h3>How much it moves with the market right now (the Greeks)</h3>
      <table><tbody>
        <tr><th>If…</th><th className="r">Result</th></tr>
        <tr><td>{g.asset} rises 1%</td><td className="r num">{usd(g.delta_usd_per_1pct)}</td></tr>
        <tr><td>…and how that changes after another 1% (gamma)</td><td className="r num">{usd(g.gamma_usd_per_1pct)}</td></tr>
        <tr><td>Volatility goes up 1 point</td><td className="r num">{usd(g.vega_usd_per_vol_point)}</td></tr>
        <tr><td>One day passes</td><td className="r num">{usd(g.theta_usd_per_day)}</td></tr>
      </tbody></table>
      <Note>Per $1,000 stake, {g.asset} at {money(g.spot)}.</Note>
    </div>
  );
}

function RiskTab({ s, card }) {
  const [form, setForm] = useState({ horizon_hours: 24, days: 365, trades_to_test: 10, stop_loss_pct: "" });
  const [r, setR] = useState(null), [err, setErr] = useState(null);
  const set = k => e => setForm({ ...form, [k]: e.target.value });
  const run = async () => {
    const body = { horizon_hours: +form.horizon_hours, days: +form.days, trades_to_test: +form.trades_to_test };
    if (form.stop_loss_pct !== "") body.stop_loss_pct = +form.stop_loss_pct;
    try { setErr(null); setR(await api(`/strategies/${s.id}/risk`, { method: "POST", body })); } catch (e) { setErr(e); }
  };
  return (
    <div className="stack">
      <div className="card stack">
        <h3>Value at Risk and Expected Shortfall</h3>
        <Note>Every real {form.horizon_hours}-hour move of the last {form.days} days (one per hour, all coins together) replayed on the
          strategy's recent trades. <b>VaR 99%</b>: on 1 day in 100 it loses at least this. <b>ES 99%</b>: the average of those worst days.</Note>
        <div className="form">
          <label>Horizon (hours, 1–168)<input type="number" min="1" max="168" value={form.horizon_hours} onChange={set("horizon_hours")} /></label>
          <label>Days of history (30–730)<input type="number" min="30" max="730" value={form.days} onChange={set("days")} /></label>
          <label>Trades tested (1–100)<input type="number" min="1" max="100" value={form.trades_to_test} onChange={set("trades_to_test")} /></label>
          <label>Stop-loss % (5–95, empty = none)<input type="number" min="5" max="95" placeholder="none" value={form.stop_loss_pct} onChange={set("stop_loss_pct")} /></label>
          <BusyButton className="btn primary" onClick={run}>Measure risk</BusyButton>
        </div>
        {err && <ErrorBox error={err} />}
      </div>
      {r && (r.has_enough_data ? <>
        <div className="tiles">
          <Tile big={pct(r.var_95_pct)} what="1-in-20 day: it loses at least this (VaR 95%)" />
          <Tile big={pct(r.es_95_pct)} what="ES 95%" />
          <Tile big={pct(r.var_99_pct)} what={`1-in-100 day, range ${pct(r.var_99_low_pct)} to ${pct(r.var_99_high_pct)} (VaR 99%)`} />
          <Tile big={pct(r.es_99_pct)} what="ES 99%" />
          <Tile big={pct(r.worst_pct)} what={`Worst stretch (${day(r.worst_day_end)})`} />
          <Tile big={pct(r.best_pct)} what="Best stretch" />
        </div>
        <Note>{r.explanation} {r.based_on} · {r.days_used} stretches from {day(r.period_start)} to {day(r.period_end)} · {r.took_ms.toFixed(0)} ms</Note>
        <Greeks g={r.greeks[0]} />
      </> : <div className="warnbox">{r.explanation}</div>)}
      {!r && <Greeks g={card?.greeks?.[0]} />}
    </div>
  );
}

function TradesTab({ id }) {
  const [openOnly, setOpenOnly] = useState(false), [limit, setLimit] = useState(50);
  const res = useApi(`/strategies/${id}/positions?limit=${limit}&open_only=${openOnly}`);
  return (
    <div className="card">
      <div className="row" style={{ justifyContent: "space-between", marginBottom: 8 }}>
        <h3>Published trades (one row per leg)</h3>
        <div className="row note">
          <label className="row"><input type="checkbox" checked={openOnly} onChange={e => setOpenOnly(e.target.checked)} /> Open only</label>
          <label>Show <Select value={limit} onChange={e => setLimit(+e.target.value)}>{[20, 50, 100, 500].map(v => <option key={v}>{v}</option>)}</Select> newest</label>
        </div>
      </div>
      <Loaded result={res}>{rows => rows.length ? (
        <div className="scroll"><table><tbody>
          <tr><th>Contract</th><th>Type</th><th>Side</th><th className="r">Strike</th><th className="r">Lots</th><th className="r">Entry</th><th>Opened</th><th>Closed</th><th className="r">Trade ROI</th></tr>
          {rows.map(p => <tr key={p.id}>
            <td className="mono">{p.symbol}</td><td>{p.contract_type}</td><td>{p.side}</td>
            <td className="r num">{p.strike ?? "–"}</td><td className="r num">{p.quantity_lots}</td><td className="r num">{money(p.entry_price)}</td>
            <td>{when(p.opened_at)}</td><td>{p.closed_at ? when(p.closed_at) : <Badge kind="warning">Open</Badge>}</td>
            <td className="r num">{p.pnl_pct == null ? "–" : pct(p.pnl_pct, 2)}</td></tr>)}
        </tbody></table></div>) : <Empty>{openOnly ? "No open positions right now." : "No published trades."}</Empty>}</Loaded>
      <Note>From Delta's public Marketplace data. Trade ROI is the whole trade's result as Delta published it.</Note>
    </div>
  );
}

function ResultsTab({ id }) {
  const { scenarios } = useData();
  const name = Object.fromEntries(scenarios.map(s => [s.id, s.name]));
  const res = useApi(`/crash-test-results?strategy_id=${id}&latest_only=true&limit=200`);
  return (
    <div className="card">
      <h3>Saved crash-test results (newest per scenario)</h3>
      <Loaded result={res}>{rows => rows.length ? (
        <div className="scroll"><table><tbody>
          <tr><th>Scenario</th><th className="r">Typical trade</th><th className="r">Range</th><th className="r">Near misses</th><th>Saved</th><th>Engine</th></tr>
          {rows.map(r => <tr key={r.id}>
            <td>{name[r.scenario_id] || `Scenario ${r.scenario_id}`}
              {r.explanation && <details><summary>Explanation</summary><p className="note">{r.explanation}</p></details>}</td>
            <td className="r num">{r.has_enough_data ? pct(r.loss_pct) : "no number"}</td>
            <td className="r num">{r.has_enough_data ? `${pct(r.loss_low_pct)} to ${pct(r.loss_high_pct)}` : "–"}</td>
            <td className="r num">{r.near_miss_count}{r.near_miss_window_days ? <span className="note"> / {r.near_miss_window_days} d</span> : ""}</td>
            <td>{when(r.calculated_at)}</td><td className="mono">{r.engine_version}</td></tr>)}
        </tbody></table></div>) : <Empty>No saved results yet.</Empty>}</Loaded>
    </div>
  );
}

function AboutTab({ s }) {
  const rows = [
    ["Provider", s.provider], ["Coin", s.underlying], ["Instrument", s.instrument_type], ["Style", s.style || "–"],
    ["Leverage", s.leverage ? s.leverage + "×" : "–"], ["Tags", s.tags?.length ? s.tags.join(", ") : "–"],
    ["Subscribers on Delta", s.subscribers ?? "–"], ["Money subscribed", s.total_subscribed_usd == null ? "–" : usd(s.total_subscribed_usd, false)],
    ["7-day return", pct(s.returns_7d_pct, 2)], ["Drawdown (largest fall from a peak)", s.drawdown_pct == null ? "no number" : Math.abs(s.drawdown_pct).toFixed(2) + "%"], ["Worst trade", pct(s.worst_trade_pct, 2)],
    ["Position model: next side", s.model_side ? `${s.model_side} (right ${s.model_side_accuracy_pct?.toFixed(0)}% on unseen trades, ${when(s.model_side_at)})` : "no usable guess"],
    ["Position model: size", s.model_size_lots != null ? `${s.model_size_lots} lots by ${s.model_size_method} (typical error ${s.model_size_error_pct?.toFixed(1)}%)` : "no usable guess"],
    ["Updated", when(s.updated_at)],
  ];
  return (
    <div className="card"><h3>Details</h3>
      <table><tbody>{rows.map(([k, v]) => <tr key={k}><th style={{ width: 240 }}>{k}</th><td>{v}</td></tr>)}</tbody></table>
      <Note>"no number" = Delta reported no live trades that week, so Q-Helios doesn't guess.</Note>
    </div>
  );
}
