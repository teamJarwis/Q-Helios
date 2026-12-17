import { useState } from "react";
import { api, usd } from "../api.js";
import { Badge, BusyButton, ErrorBox, Note, Tile, Select } from "./ui.jsx";
import Icon from "./Icons.jsx";

const SYMBOLS = ["BTCUSD", "ETHUSD", "XRPUSD", "SOLUSD", "XAUTUSD"];
const LABEL = { allowed: ["good", "Allowed: inside your limit"], blocked: ["critical", "Blocked: beyond your limit"],
  no_number: ["", "No number: not allowed"] };

export function GuardPanel() {
  const [symbol, setSymbol] = useState("BTCUSD"), [side, setSide] = useState("buy"), [lots, setLots] = useState(1), [limit, setLimit] = useState(5);
  const [plan, setPlan] = useState(null), [err, setErr] = useState(null), [checked, setChecked] = useState(false), [sent, setSent] = useState(null);
  const body = { symbol, side, lots, max_loss_usd: limit };
  const reset = f => v => { f(v); setPlan(null); setSent(null); };
  const check = async (b = body) => {
    try { setErr(null); setSent(null); setChecked(false); setPlan(await api("/delta/guard/preview", { method: "POST", body: b })); }
    catch (e) { setErr(e); setPlan(null); }
  };
  const send = async () => {
    try { setErr(null); const r = await api("/delta/guard/send", { method: "POST", body: { ...body, confirm_token: plan.confirm_token } }); setSent(r); setPlan(r.plan); }
    catch (e) { setErr(e); }
  };
  return (
    <div className="card stack" style={{ marginTop: 16 }}>
      <b>Order guard: check an order before it reaches Delta (demo account)</b>
      <span className="note">Draft a futures order. If a bad day with it added would cost more than your limit, it is blocked.</span>
      <div className="controls">
        <label className="row note">Contract <Select value={symbol} onChange={e => reset(setSymbol)(e.target.value)}>
          {SYMBOLS.map(s => <option key={s}>{s}</option>)}</Select></label>
        <label className="row note">Side <Select value={side} onChange={e => reset(setSide)(e.target.value)}>
          <option value="buy">buy (long)</option><option value="sell">sell (short)</option></Select></label>
        <label className="row note">Lots <input type="number" min="1" max="100" value={lots}
          onChange={e => reset(setLots)(Math.min(100, Math.max(1, Math.round(+e.target.value) || 1)))} style={{ width: 70 }} /></label>
        <label className="row note">Most the account may lose on a bad day ($) <input type="number" min="0.01" step="0.01" value={limit}
          onChange={e => reset(setLimit)(Math.max(0.01, +e.target.value || 0.01))} style={{ width: 90 }} /></label>
      </div>
      <div className="row"><BusyButton className="btn primary" onClick={() => check()}>Check this order</BusyButton>
        <span className="note">Nothing is sent by this.</span></div>
      {err && <ErrorBox error={err} />}
      {plan && <div className="stack">
        <div className="row"><Badge kind={LABEL[plan.decision][0]}>{LABEL[plan.decision][1]}</Badge></div>
        <div className="tiles">
          {plan.worst_before_usd != null && <Tile big={usd(plan.worst_before_usd)} what={`worst tested day now: ${plan.worst_before_scenario}`} />}
          {plan.worst_after_usd != null && <Tile big={usd(plan.worst_after_usd)} what={`with this order: ${plan.worst_after_scenario}`} />}
          {plan.max_lots_that_fit != null && <Tile big={String(plan.max_lots_that_fit)} what="most lots of this order that fit your limit" />}
        </div>
        <span className="note">{plan.explanation}</span>
        {plan.decision === "blocked" && plan.max_lots_that_fit > 0 &&
          <button className="btn" onClick={() => { setLots(plan.max_lots_that_fit); check({ ...body, lots: plan.max_lots_that_fit }); }}>
            Check {plan.max_lots_that_fit} lot{plan.max_lots_that_fit === 1 ? "" : "s"} instead</button>}
        {plan.can_send && !sent && <>
          <label className="row"><input type="checkbox" checked={checked} onChange={e => setChecked(e.target.checked)} />
            I checked this order and want to place it on my Delta demo account.</label>
          <BusyButton className="btn primary" disabled={!checked} onClick={send}>Place the order on Delta (demo)</BusyButton></>}
        {sent && <div className="stack">{sent.done.map((d, i) => <span key={i}><Icon name="check" size={16} /> {d}</span>)}</div>}
      </div>}
      <Note>A market order (filled at once at Delta's price). The new lots have no stop: add one with the stop-loss or hedge tools. Demo account only.</Note>
    </div>
  );
}
