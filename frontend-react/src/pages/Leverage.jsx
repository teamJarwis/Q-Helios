import { useState } from "react";
import { api, pct, usd } from "../api.js";
import { LeverageChart } from "../components/charts.jsx";
import { Badge, BusyButton, Empty, ErrorBox, Note, Tile , Select } from "../components/ui.jsx";
import { useData } from "../App.jsx";
import Icon from "../components/Icons.jsx";

const START = [0.5, 1, 2, 3, 5, 10];

export function LeveragePanel({ strategyId }) {
  const [amount, setAmount] = useState(1000), [stop, setStop] = useState(""), [levels, setLevels] = useState(START);
  const [custom, setCustom] = useState(4), [r, setR] = useState(null), [err, setErr] = useState(null);
  const run = async (lv = levels) => {
    const body = { amount_usd: +amount, levels: lv };
    if (stop !== "") body.stop_loss_pct = +stop;
    try { setErr(null); setR(await api(`/strategies/${strategyId}/leverage`, { method: "POST", body })); } catch (e) { setErr(e); }
  };
  const addLevel = () => { const v = +custom; if (v >= 0.1 && v <= 100 && !levels.includes(v) && levels.length < 12) { const lv = [...levels, v].sort((a, b) => a - b); setLevels(lv); run(lv); } };
  const one = r?.levels.find(l => l.leverage === 1);
  const safe = r?.levels.filter(l => l.wipeout_days === 0).at(-1);
  return (
    <div className="stack">
      <div className="card stack">
        <div className="form">
          <label>Amount ($)<input type="number" min="1" value={amount} onChange={e => setAmount(e.target.value)} /></label>
          <label>Stop-loss % (optional, 5–95)<input type="number" min="5" max="95" placeholder="none" value={stop} onChange={e => setStop(e.target.value)} /></label>
          <label>Add a leverage (0.1–100×)<span className="row" style={{ flexWrap: "nowrap" }}>
            <input type="number" min="0.1" max="100" step="0.5" value={custom} onChange={e => setCustom(e.target.value)} style={{ width: "100%" }} />
            <button className="btn small" type="button" onClick={addLevel}>Add</button></span></label>
          <BusyButton className="btn primary" onClick={() => run()}>Compare leverages</BusyButton>
        </div>
        <div className="row note">Comparing: {levels.map(l => <span key={l} className="chip">×{l}
          {levels.length > 1 && <button className="btn ghost small" style={{ minHeight: 0, padding: "0 2px" }} aria-label={`Remove ×${l}`}
            onClick={() => setLevels(levels.filter(x => x !== l))}><Icon name="close" size={14} /></button>}</span>)}</div>
        {err && <ErrorBox error={err} />}
      </div>
      {!r && !err && <Empty>Set an amount and press <b>Compare leverages</b>.</Empty>}
      {r && !r.has_enough_data && <div className="warnbox">{r.explanation}</div>}
      {r?.has_enough_data && <>
        <div className="tiles">
          <Tile big={r.strategy_leverage ? `${r.strategy_leverage}×` : "–"} what={`What ${r.strategy_name} itself uses on Delta (our ×1)`} />
          <Tile big={one ? usd(one.es_99_usd) : "–"} what="At ×1: average loss on the worst 1 day in 100" />
          <Tile big={safe ? `×${safe.leverage}` : "none"} what="Highest level compared with no real day that took the whole amount" />
          <Tile big={r.loss_per_1pct_move_pct != null ? pct(-r.loss_per_1pct_move_pct, 2) : "–"} what={`Of the amount per 1% move of ${r.coin || "its coin"} against it, at ×1`} />
        </div>
        <div className="card"><h3>Bigger size, bigger losses and gains</h3>
          <LeverageChart levels={r.levels} amount={r.amount_usd} />
          <Note><Icon name="warn" size={14} /> = some real days would have taken the whole amount at that size.</Note></div>
        <div className="card scroll"><h3>Level by level</h3>
          <table><tbody>
            <tr><th>Leverage</th><th className="r">1-in-100 day (VaR 99)</th><th className="r">Average of those days (ES 99)</th><th className="r">Worst real day</th>
              <th className="r">Real stretches that took everything</th>{stop !== "" && <th className="r">Stretches hitting your stop</th>}
              <th className="r">Move that wipes it out</th><th className="r">Past return / 30 days</th><th className="r">Past trades that would have wiped it</th></tr>
            {r.levels.map(l => <tr key={l.leverage}>
              <td><b>×{l.leverage}</b>{l.leverage === 1 && <span className="note"> (as it trades)</span>}</td>
              <td className="r num">{usd(l.var_99_usd)}</td><td className="r num">{usd(l.es_99_usd)}</td><td className="r num">{usd(l.worst_day_usd)}</td>
              <td className="r">{l.wipeout_days ? <Badge kind="critical">{l.wipeout_days} ({l.wipeout_share_pct}%)</Badge> : <Badge kind="good">none</Badge>}</td>
              {stop !== "" && <td className="r num">{l.stop_days ?? "–"}</td>}
              <td className="r num">{l.wipeout_move_pct != null ? `${l.wipeout_move_pct.toFixed(1)}%` : "–"}</td>
              <td className="r num">{l.past_return_30d_usd != null ? usd(l.past_return_30d_usd) : "no number"}</td>
              <td className="r num">{l.past_trades_wiped ?? "–"}{l.past_trades_wiped != null && <span className="note"> of {r.past_trades}</span>}</td></tr>)}
          </tbody></table>
          <p className="note">{r.explanation}</p>
          <Note>“Real stretches” = every 24-hour stretch of the period, one starting each hour ({r.days_used.toLocaleString()} in all), the same days VaR uses.</Note>
        </div>
      </>}
    </div>
  );
}

export default function Leverage() {
  const { strategies } = useData();
  const [id, setId] = useState(null);
  const chosen = id ?? strategies[0]?.id;
  return (
    <section>
      <h2>Leverage calculator</h2>
      <p className="lead">At ×2 every gain <i>and every loss</i> is twice as big. See what each level would have done over a year of real
        price moves: worst days, how often everything was lost, past returns. ×1 is how the strategy trades on Delta.</p>
      <div className="controls"><label className="row note">Strategy
        <Select value={chosen ?? ""} onChange={e => setId(+e.target.value)}>{strategies.map(s => <option key={s.id} value={s.id}>{s.name}</option>)}</Select></label></div>
      {chosen ? <LeveragePanel key={chosen} strategyId={chosen} /> : <div className="skeleton" />}
    </section>
  );
}
