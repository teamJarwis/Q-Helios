import { useState } from "react";
import { api, usd } from "../api.js";
import { Badge, BusyButton, ErrorBox, Note, Tile } from "./ui.jsx";
import Icon from "./Icons.jsx";

const LABEL = { hedge: ["critical", "Beyond your limit: hedge prepared"], inside_limit: ["good", "Inside your limit: no hedge"],
  no_positions: ["", "No open positions"], no_option: ["", "No suitable option"] };

export function HedgePanel() {
  const [limit, setLimit] = useState(50), [protect, setProtect] = useState(5);
  const [plan, setPlan] = useState(null), [err, setErr] = useState(null), [checked, setChecked] = useState(false), [sent, setSent] = useState(null);
  const body = { max_loss_usd: limit, protect_pct: protect };
  const preview = async () => {
    try { setErr(null); setSent(null); setChecked(false); setPlan(await api("/delta/hedge/preview", { method: "POST", body })); }
    catch (e) { setErr(e); setPlan(null); }
  };
  const send = async () => {
    try { setErr(null); const r = await api("/delta/hedge/send", { method: "POST", body: { ...body, confirm_token: plan.confirm_token } }); setSent(r); setPlan(r.plan); }
    catch (e) { setErr(e); }
  };
  return (
    <div className="card stack" style={{ marginTop: 16 }}>
      <b>Hedge my open futures with options (demo account)</b>
      <span className="note">Only when a bad day would cost more than your limit: buy options that pay if the price moves against you.</span>
      <div className="controls">
        <label className="row note">Most I can lose on a bad day ($)
          <input type="number" min="1" value={limit} onChange={e => { setLimit(Math.max(1, +e.target.value || 1)); setPlan(null); }} style={{ width: 100 }} /></label>
        <label className="row note">Protection starts {protect}% from today's price
          <input type="range" min="1" max="20" value={protect} onChange={e => { setProtect(+e.target.value); setPlan(null); }} /></label>
      </div>
      <div className="row"><BusyButton className="btn primary" onClick={preview}>Check and prepare a hedge</BusyButton>
        <span className="note">Nothing is sent by this.</span></div>
      {err && <ErrorBox error={err} />}
      {plan && <div className="stack">
        <div className="row"><Badge kind={LABEL[plan.decision][0]}>{LABEL[plan.decision][1]}</Badge></div>
        {plan.worst_before_usd != null && <div className="tiles">
          <Tile big={usd(plan.worst_before_usd)} what={`worst tested day now: ${plan.worst_before_scenario}`} />
          {plan.worst_after_usd != null && <Tile big={usd(plan.worst_after_usd)} what={`with the hedge: ${plan.worst_after_scenario}`} />}
          {plan.cost_usd != null && <Tile big={usd(-plan.cost_usd)} what="what the options cost now (at the ask)" />}
        </div>}
        {plan.orders.length > 0 && <div className="scroll"><table><tbody>
          <tr><th>Your position</th><th>Buy</th><th className="r">Lots</th><th className="r">Price</th><th>Why this one</th></tr>
          {plan.orders.map((o, i) => <tr key={i}><td>{o.coin} {o.position}</td><td><b>{o.symbol || "–"}</b></td><td className="r num">{o.symbol ? o.lots : "–"}</td>
            <td className="r num">{o.limit_price ?? "–"}</td><td className="note">{o.reason}</td></tr>)}
        </tbody></table></div>}
        <span className="note">{plan.explanation}</span>
        {plan.can_send && !sent && <>
          <label className="row"><input type="checkbox" checked={checked} onChange={e => setChecked(e.target.checked)} />
            I checked these options and want to buy them on my Delta demo account.</label>
          <BusyButton className="btn primary" disabled={!checked} onClick={send}>Buy the hedge on Delta (demo)</BusyButton></>}
        {sent && <div className="stack">{sent.done.map((d, i) => <span key={i}><Icon name="check" size={16} /> {d}</span>)}</div>}
      </div>}
      <Note>Bought at the ask of the moment or not at all (the order never waits in the book). Demo account only.</Note>
    </div>
  );
}
