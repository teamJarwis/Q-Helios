import { useEffect, useState } from "react";
import { api, when } from "../api.js";
import { Badge, BusyButton, ErrorBox, HowItWorks, Note, useApi, Select } from "./ui.jsx";

const ACTION = { skipped: ["", "no order"], keep: ["good", "in place"], place: ["serious", "will place"], replace: ["serious", "will replace"], cancel: ["serious", "will cancel"],
  done: ["good", "sent"], blocked: ["critical", "not sent"], paused: ["serious", "paused"], failed: ["critical", "failed"] };

function Lines({ c }) {
  if (!c) return null;
  return <div className="stack">
    {c.lines.length === 0 ? <span className="note">No futures positions are open on the demo account.</span> :
      <div className="scroll"><table><tbody>
        <tr><th>Contract</th><th>Rule used</th><th>Result</th><th>What</th></tr>
        {c.lines.map((l, i) => <tr key={i}><td><b>{l.symbol}</b></td><td className="note">{l.source}</td>
          <td><Badge kind={ACTION[l.action][0]}>{ACTION[l.action][1]}</Badge></td><td className="note">{l.text}</td></tr>)}
      </tbody></table></div>}
    <span className="note">{when(c.at)} · {c.note}</span>
  </div>;
}

export function AutopilotPanel() {
  const [s, setS] = useState(null), [stErr, setStErr] = useState(null);
  const [subs, setSubs] = useState([]);
  const [form, setForm] = useState(null), [ack, setAck] = useState(false);
  const [err, setErr] = useState(null), [dry, setDry] = useState(null), [ran, setRan] = useState(null);
  const reload = async () => {
    try { const r = await api("/autopilot"); setS(r); setStErr(null); setForm(f => f || { default_kind: r.default_kind, default_value: r.default_value, trail_on_delta: r.trail_on_delta, tp_style: r.tp_style, links: r.links }); }
    catch (e) { setStErr(e); }
  };
  useEffect(() => {
    reload();
    api("/subscribers").then(setSubs).catch(() => {});
    const t = setInterval(reload, 30000);
    return () => clearInterval(t);
  }, []);
  const save = async enabled => {
    try { setErr(null); setS(await api("/autopilot", { method: "PUT", body: { ...form, enabled, acknowledge: enabled ? ack : false } })); }
    catch (e) { setErr(e); }
  };
  const call = async (path, set) => { try { setErr(null); set(await api(path, { method: "POST" })); reload(); } catch (e) { setErr(e); } };
  const subOptions = [];
  for (const x of subs || []) for (const h of x.subscriptions || []) {
    subOptions.push([x.id, h.strategy_id, `${x.name}: ${h.strategy_name || "strategy " + h.strategy_id} ($${h.amount_usd})`]);
  }
  const setLink = (i, patch) => setForm(f => ({ ...f, links: f.links.map((l, k) => k === i ? { ...l, ...patch } : l) }));
  return (
    <div className="card stack" style={{ marginTop: 16 }}>
      <div className="row"><b>Stop-loss autopilot (demo account)</b>
        {s && <Badge kind={s.enabled ? "good" : ""}>{s.enabled ? `ON · checks every ${s.every_s} s` : "OFF"}</Badge>}</div>
      <span className="note">Switched on once, it keeps a stop (and, if you choose, a take-profit) on every open futures position,
        by your rules, every minute.</span>
      {stErr && <ErrorBox error={stErr} />}
      {s?.switched_off_reason && <div className="warnbox">{s.switched_off_reason}</div>}
      {s?.enabled && s.last_error && <div className="warnbox">The last cycle couldn't run: {s.last_error}. It tries again every minute.</div>}
      {s && !s.keys_configured && <div className="warnbox">The autopilot runs only on the site owner's own computer, with the owner's key. Here, use "Set my stop-loss and take-profit" with your own key, and tick trailing stop so Delta keeps it moving 24/7.</div>}
      {form && <div className="stack">
        <div className="controls">
          <label className="row note">Default rule for every position
            <Select value={form.default_kind} onChange={e => setForm({ ...form, default_kind: e.target.value })}>
              <option value="max_loss_usd">at most $ loss per position</option>
              <option value="pct_from_entry">stop % from the entry price</option>
              <option value="swing_low">chart: past the recent swing low (trails up)</option></Select></label>
          <label className="row note">{form.default_kind === "max_loss_usd" ? "$" : form.default_kind === "pct_from_entry" ? "%" : "hours of chart"}
            <input type="number" min={form.default_kind === "swing_low" ? 3 : 0.1} max={form.default_kind === "swing_low" ? 168 : undefined}
              step={form.default_kind === "swing_low" ? 1 : 0.1} value={form.default_value}
              onChange={e => setForm({ ...form, default_value: Math.max(form.default_kind === "swing_low" ? 3 : 0.1, +e.target.value || 0.1) })} style={{ width: 80 }} /></label>
        </div>
        {form.default_kind === "swing_low" && <span className="note">Just under the lowest price of the last {form.default_value} hours,
          moving up with higher lows, never down.</span>}
        {form.default_kind === "swing_low" && <label className="row"><input type="checkbox" checked={!!form.trail_on_delta}
          onChange={e => setForm({ ...form, trail_on_delta: e.target.checked })} />
          Let Delta trail it: place Delta's own trailing stop, which Delta's servers move up with the price 24/7, even with this
          computer off (it trails by a fixed distance from the best price, set from the chart when placed).</label>}
        <div className="controls">
          <label className="row note">Take profit
            <Select value={form.tp_style || "none"} onChange={e => setForm({ ...form, tp_style: e.target.value })}>
              <option value="none">off</option>
              <option value="aggressive">aggressive: let winners run</option>
              <option value="short_term">short-term: quick exit</option>
              <option value="balanced">balanced: half at 1:1, rest trails</option>
              <option value="loss_cover">loss covering: out at break-even</option></Select></label>
        </div>
        {(form.tp_style || "none") !== "none" && <span className="note">{{
          aggressive: "Sells when the price reaches the highest price of the last 48 hours (where the market last turned); if it is already above that, 2 average hourly ranges above today's price.",
          short_term: "Sells one average hourly range above your entry (never closer than a quarter range above today's price): small, quick profits.",
          balanced: "Sells half your lots at a 1:1 target (as far above entry as your stop is below it); the other half stays with the stop or Delta's trailing stop.",
          loss_cover: "While the trade is below entry + 0.2% (fees), sells when it climbs back there; once above, nothing to cover.",
        }[form.tp_style]} Your rule, not advice.</span>}
        <span className="note">Contracts that came from a subscription (Delta can't tell which did), so its fired rule decides their stop:</span>
        {form.links.map((l, i) => <div key={i} className="controls">
          <Select value={`${l.subscriber_id}:${l.strategy_id}`}
            onChange={e => { const [a, b] = e.target.value.split(":").map(Number); setLink(i, { subscriber_id: a, strategy_id: b }); }}>
            {subOptions.map(([a, b, t]) => <option key={`${a}:${b}`} value={`${a}:${b}`}>{t}</option>)}</Select>
          <input value={l.symbols.join(",")} placeholder="BTCUSD" style={{ width: 160 }}
            onChange={e => setLink(i, { symbols: e.target.value.split(",").map(x => x.trim().toUpperCase()).filter(Boolean) })} />
          <button className="btn small" onClick={() => setForm({ ...form, links: form.links.filter((_, k) => k !== i) })}>Remove</button></div>)}
        {subOptions.length > 0 && <div><button className="btn small"
          onClick={() => setForm({ ...form, links: [...form.links, { subscriber_id: subOptions[0][0], strategy_id: subOptions[0][1], symbols: ["BTCUSD"] }] })}>
          + Link contracts to a subscription</button></div>}
        <div className="row">
          <BusyButton className="btn" onClick={() => call("/autopilot/dry-run", setDry)}>Dry run: what would it do now?</BusyButton>
          <span className="note">Nothing is sent by a dry run.</span></div>
        <Lines c={dry} />
        {!s?.enabled ? <>
          <label className="row"><input type="checkbox" checked={ack} onChange={e => setAck(e.target.checked)} />
            I understand: while it's on, it places and replaces stop orders on my Delta demo account without asking each time.</label>
          <div className="row"><BusyButton className="btn primary" disabled={!ack} onClick={() => save(true)}>Switch the autopilot on</BusyButton>
            <BusyButton className="btn" onClick={() => save(false)}>Save rules only</BusyButton></div>
        </> : <div className="row">
          <BusyButton className="btn" onClick={() => call("/autopilot/run-now", setRan)}>Run a cycle now</BusyButton>
          <BusyButton className="btn" onClick={() => { setAck(true); return api("/autopilot", { method: "PUT", body: { ...form, enabled: true, acknowledge: true } }).then(setS).catch(setErr); }}>Save rule changes</BusyButton>
          <BusyButton className="btn primary" onClick={() => save(false)}>Switch it off</BusyButton></div>}
        {err && <ErrorBox error={err} />}
        {(ran || s?.last_result) && <div className="stack"><b>Last cycle</b><Lines c={ran || s.last_result} /></div>}
        {s && <span className="note">Changes left this hour: {s.actions_left_this_hour} of {s.max_actions_per_hour}.
          {s.enabled && !s.loop_running && " The clock isn't running in this server (restart it)."}</span>}
      </div>}
      {s && <HowItWorks title="The autopilot's rules and limits"><p>{s.note}</p>
        <p>A fired Q-Helios rule decides the stop for the contracts you link to its subscription; your default rule decides every other
          position. Take-profit targets come from the demo market's own hourly chart; nobody knows the best price in advance.</p></HowItWorks>}
    </div>
  );
}
