import { useState } from "react";
import { api } from "../api.js";
import { Badge, BusyButton, ErrorBox, Note, Select } from "./ui.jsx";
import { deltaKey, forgetDeltaKey } from "./DeltaKeyPopup.jsx";

const num = v => v == null ? "–" : Number(v).toLocaleString("en-US", { maximumFractionDigits: v >= 10 ? 2 : 4 });
const cents = v => v == null ? "–" : (v < 0 ? "−" : v > 0 ? "+" : "") + "$" + Math.abs(v).toLocaleString("en-US", { minimumFractionDigits: 2, maximumFractionDigits: 2 });

export function Position({ s, base = "/delta/sltp", headers }) {
  const [stop, setStop] = useState(s.stop_price ?? "");
  const [choice, setChoice] = useState(s.targets.find(t => t.style === "balanced")?.style || s.targets[0]?.style || "custom");
  const [tp, setTp] = useState((s.targets.find(t => t.style === "balanced") || s.targets[0])?.price ?? "");
  const [lots, setLots] = useState(String(s.lots));
  const [trail, setTrail] = useState(false);
  const [forgot, setForgot] = useState(false);
  const [plan, setPlan] = useState(null), [done, setDone] = useState(null), [err, setErr] = useState(null);

  const body = () => {
    const b = { symbol: s.symbol, trail };
    if (String(stop).trim()) b.stop_price = +stop;
    if (String(tp).trim()) { b.take_profit_price = +tp; b.take_profit_lots = Math.max(1, Math.floor(+lots || 1)); }
    return b;
  };
  const pick = v => {
    setChoice(v); setPlan(null);
    const t = s.targets.find(x => x.style === v);
    if (t) { setTp(t.price); setLots(String(t.lots)); }
  };
  const preview = async () => {
    setErr(null); setDone(null);
    try { setPlan(await api(base + "/preview", { method: "POST", body: body(), headers })); } catch (e) { setErr(e); setPlan(null); }
  };
  const send = async () => {
    setErr(null);
    try {
      const r = await api(base + "/send", { method: "POST", body: { ...body(), confirm_token: plan.confirm_token }, headers });
      const visitor = !!headers || !!deltaKey();
      setDone(r.done); setPlan(null); setForgot(visitor);
      if (visitor) { window.dispatchEvent(new CustomEvent("qh-delta-placed", { detail: r.done })); forgetDeltaKey(); }
    }
    catch (e) { setErr(e); }
  };
  const edit = f => v => { f(v); setPlan(null); setDone(null); };

  return (
    <div className="copy-row">
      <div className="copy-head"><b>{s.symbol}</b> · {s.side} {s.lots} lot{s.lots === 1 ? "" : "s"} · entry {num(s.entry_price)} · now {num(s.mark_price)}
        {s.current_stop != null && <span className="note"> · stop on Delta now at {num(s.current_stop)}</span>}</div>
      {s.warning && <div className="warnbox">{s.warning}</div>}
      <div className="form">
        <label>Stop-loss price<input type="number" step="any" value={stop} placeholder="leave empty to skip"
          onChange={e => edit(setStop)(e.target.value)} /></label>
        <label>Take-profit<Select value={choice} onChange={e => pick(e.target.value)}>
          {s.targets.map(t => <option key={t.style} value={t.style}>{t.label}: {num(t.price)}</option>)}
          <option value="custom">My own price</option></Select></label>
        <label>Take-profit price<input type="number" step="any" value={tp} placeholder="leave empty to skip"
          onChange={e => { setChoice("custom"); edit(setTp)(e.target.value); }} /></label>
        <label>Take-profit lots<input type="number" min="1" max={s.lots} step="1" value={lots}
          onChange={e => edit(setLots)(e.target.value)} /></label>
      </div>
      <label className="row note"><input type="checkbox" checked={trail} onChange={e => { setTrail(e.target.checked); setPlan(null); }} />
        Make the stop a trailing stop (Delta moves it up with the price, 24/7)</label>
      {s.stop_price != null && <span className="note">Suggested stop: {s.stop_why}.</span>}
      <div className="row"><BusyButton className="btn" onClick={preview}>Preview</BusyButton></div>
      {err && <ErrorBox error={err} />}
      {plan && <div className="stack">
        {plan.lines.length > 0 && <table><tbody>
          <tr><th>Order</th><th className="r">Price</th><th className="r">Lots</th><th className="r">From today's price</th><th className="r">If it fills</th><th>What happens</th></tr>
          {plan.lines.map(l => <tr key={l.kind}><td>{l.kind === "stop" ? "Stop-loss" : "Take-profit"}</td>
            <td className="r num">{num(l.price)}</td><td className="r num">{l.lots}</td>
            <td className="r num">{l.gap_pct == null ? "–" : `${l.gap_pct.toFixed(2)}%`}</td>
            <td className="r num">{cents(l.usd_if_filled)}</td>
            <td className="note">{l.action === "replace" ? `places this, then cancels order ${l.cancels.join(", ")}` : "places this"}</td></tr>)}
        </tbody></table>}
        {plan.blockers.map((b, i) => <div key={i} className="warnbox">{b}</div>)}
        {plan.notes.map((n, i) => <Note key={i}>{n}</Note>)}
        {plan.can_send && <div className="row">
          <BusyButton className="btn primary" onClick={send}>Place on Delta (demo)</BusyButton>
          <button className="btn ghost" type="button" onClick={() => setPlan(null)}>Cancel</button></div>}
      </div>}
      {done && <div className="stack"><Badge kind="good">Sent to your demo account</Badge>
        <ul className="note" style={{ margin: 0 }}>{done.map((d, i) => <li key={i}>{d}</li>)}</ul>
        {forgot && <span className="note">Done: your Delta key has been removed from this browser. Connect it again to make more changes.</span>}</div>}
    </div>
  );
}

export function SlTpPanel() {
  const [list, setList] = useState(null), [err, setErr] = useState(null);
  const load = async () => {
    setErr(null);
    try { setList(await api("/delta/sltp/suggest")); } catch (e) { setErr(e); setList(null); }
  };
  return (
    <div className="card stack" style={{ marginTop: 16 }}>
      <b>Set my stop-loss and take-profit (demo account)</b>
      <span className="note">Suggested prices from your chart, which you can change. Preview first; nothing is sent until you press
        Place. Reduce-only: these orders can only close your position.</span>
      <div className="row"><BusyButton className="btn" onClick={load}>{list ? "Reload my positions" : "Load my positions"}</BusyButton></div>
      {err && <ErrorBox error={err} />}
      {list && (list.length === 0 ? <span className="note">No open futures positions on your demo account.</span>
        : list.map(s => <Position key={s.symbol + s.lots + s.entry_price} s={s} />))}
      {list && list.length > 0 && <span className="note">If the autopilot is on, it keeps a tighter stop than its rule but replaces a
        looser one, and it replaces a take-profit that differs from its style. Switch it off (or set Take profit to off) to keep
        your own prices.</span>}
    </div>
  );
}
