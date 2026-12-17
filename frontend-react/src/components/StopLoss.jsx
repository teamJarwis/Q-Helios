import { useEffect, useState } from "react";
import { api, money } from "../api.js";
import { Badge, BusyButton, ErrorBox, Note, useApi, useToast , Select } from "./ui.jsx";
import Icon from "./Icons.jsx";

export function StopLossPanel({ subscriberId, strategyId, onDone }) {
  const status = useApi("/delta/status");
  const live = useApi("/delta/live/status");
  const [account, setAccount] = useState("demo"), [phrase, setPhrase] = useState("");
  const base = account === "live" ? "/delta/live" : "/delta";
  const subs = useApi("/subscribers");
  const [sub, setSub] = useState(subscriberId ? String(subscriberId) : "");
  const [strat, setStrat] = useState(strategyId ? String(strategyId) : "");
  const [positions, setPositions] = useState(null), [picked, setPicked] = useState([]);
  const [plan, setPlan] = useState(null), [checked, setChecked] = useState(false);
  const [sent, setSent] = useState(null), [err, setErr] = useState(null);
  const toast = useToast();
  useEffect(() => { if (subscriberId) setSub(String(subscriberId)); }, [subscriberId]);
  useEffect(() => { if (strategyId) setStrat(String(strategyId)); }, [strategyId]);
  useEffect(() => { setPlan(null); setChecked(false); setSent(null); setPhrase(""); }, [sub, strat, picked, account]);
  useEffect(() => { setPositions(null); setPicked([]); }, [account]);

  if (status.data && !status.data.configured) return <Note>{status.data.note} (Delta demo-account keys go in .env.local.)</Note>;
  const subscriber = subs.data?.find(s => String(s.id) === sub);
  const holdings = subscriber?.subscriptions || [];
  const body = { subscriber_id: +sub, strategy_id: +strat, symbols: picked };

  const loadPositions = async () => {
    try { setErr(null); const p = await api(base + "/positions"); setPositions(p); if (p.length === 1) setPicked([p[0].symbol]); }
    catch (e) { setErr(e); }
  };
  const preview = async () => { try { setErr(null); setPlan(await api(base + "/stop-loss/preview", { method: "POST", body })); } catch (e) { setErr(e); } };
  const send = async () => {
    try {
      setErr(null);
      const extra = account === "live" ? { typed_confirmation: phrase } : {};
      const r = await api(base + "/stop-loss/send", { method: "POST", body: { ...body, confirm_token: plan.confirm_token, ...extra } });
      setSent(r); toast(account === "live" ? "Sent to your REAL Delta account" : "Sent to Delta's demo account"); onDone?.(r);
    } catch (e) { setErr(e); if (e.status === 409) setPlan(null); }
  };

  return (
    <div className="stack">
      {live.data?.allowed && <div className="row"><span className="note">Account</span>
        <div className="seg">{[["demo", "Demo"], ["live", "Real (real money)"]].map(([v, t]) =>
          <button key={v} type="button" aria-pressed={account === v} onClick={() => setAccount(v)}>{t}</button>)}</div></div>}
      <div className="form">
        <label>Subscriber<Select value={sub} onChange={e => {
          const picked = subs.data?.find(s => String(s.id) === e.target.value);
          setSub(e.target.value);
          setStrat(strategyId && picked?.subscriptions.some(h => h.strategy_id === strategyId) ? String(strategyId) : "");
        }}>
          <option value="">Pick…</option>{(subs.data || []).map(s => <option key={s.id} value={s.id}>{s.name}</option>)}</Select></label>
        <label>Their subscription<Select value={strat} onChange={e => setStrat(e.target.value)} disabled={!sub}>
          <option value="">Pick…</option>{holdings.map(h => <option key={h.strategy_id} value={h.strategy_id}>{h.strategy_name} ({money(h.amount_usd)})</option>)}</Select></label>
        <BusyButton className="btn" onClick={loadPositions}>Read my Delta positions</BusyButton>
      </div>
      {positions && (positions.length ? <div className="stack">
        <span className="note">Tick the positions that came from this subscription (Delta can't tell which ones did):</span>
        {positions.map(p => <label key={p.symbol} className="row">
          <input type="checkbox" checked={picked.includes(p.symbol)}
            onChange={e => setPicked(e.target.checked ? [...picked, p.symbol] : picked.filter(x => x !== p.symbol))} />
          <b>{p.symbol}</b><span className="note">{p.size > 0 ? "long" : "short"} {Math.abs(p.size)} lots at {p.entry_price.toLocaleString("en-US")}
            {p.liquidation_price ? ` · liquidated at ${p.liquidation_price.toLocaleString("en-US")}` : ""}</span></label>)}
      </div> : <Note>No open positions on your Delta {account === "live" ? "real" : "demo"} account.</Note>)}
      <div className="row"><BusyButton className="btn primary" onClick={preview} disabled={!sub || !strat || !picked.length}>Preview the stop orders</BusyButton>
        <span className="note">Nothing is sent by a preview.</span></div>
      {err && <ErrorBox error={err} />}
      {plan && <div className="card stack">
        <div className="row"><Badge kind={account === "live" ? "critical" : "warning"}>{account === "live" ? "REAL account" : "Demo account"}</Badge><b>{plan.strategy_name}: stop at {plan.slider_pct}% = at most {money(plan.max_loss_usd)} lost</b></div>
        <span className="note">Rule: {plan.rule_message}</span>
        <div className="scroll"><table><tbody>
          <tr><th>Position</th><th>Order</th><th className="r">Stop price</th><th className="r">Price now</th><th>What happens</th></tr>
          {plan.orders.map(o => <tr key={o.symbol}><td><b>{o.symbol}</b></td><td>{o.side} {o.size} (reduce-only)</td>
            <td className="r num">{o.stop_price.toLocaleString("en-US")}</td><td className="r num">{o.mark_price?.toLocaleString("en-US") ?? "–"}</td>
            <td className="note">{o.text}</td></tr>)}
        </tbody></table></div>
        {plan.blockers.map((b, i) => <div key={i} className="warnbox"><Icon name="warn" size={16} /> {b}</div>)}
        {plan.nothing_to_send && !plan.blockers.length && <Note>Everything is already in place on Delta: nothing to send.</Note>}
        {plan.can_send && !sent && <>
          <label className="row"><input type="checkbox" checked={checked} onChange={e => setChecked(e.target.checked)} />
            I checked these orders and want them on my Delta {account === "live" ? "REAL" : "demo"} account.</label>
          {account === "live" && <label className="note">Real money: type <b>PLACE REAL ORDERS</b>
            <input value={phrase} onChange={e => setPhrase(e.target.value)} autoComplete="off" /></label>}
          <BusyButton className="btn primary" disabled={!checked || (account === "live" && phrase !== "PLACE REAL ORDERS")} onClick={send}>
            {account === "live" ? "Place on my REAL Delta account" : "Place on Delta (demo)"}</BusyButton></>}
        {sent && <div className="stack">{sent.done.map((d, i) => <span key={i}><Icon name="check" size={16} /> {d}</span>)}</div>}
        <Note>{plan.explanation} {account === "demo" && (live.data?.allowed ? "Switch to Real above for your real account."
          : <>Real accounts are locked by default: see the "My Delta account" page for the locks, or use <code>scripts/delta_stop_loss.py --send --live</code>.</>)}</Note>
      </div>}
    </div>
  );
}
