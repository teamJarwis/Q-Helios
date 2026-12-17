import { useState } from "react";
import { api } from "../api.js";
import { Badge, BusyButton, Empty, ErrorBox, Loaded, Note, useApi, useToast , Select } from "../components/ui.jsx";
import { useData } from "../App.jsx";
import { RuleResults } from "./Subscribers.jsx";
import { StopLossPanel } from "../components/StopLoss.jsx";

export function RuleText({ r }) {
  const { strategyName, scenarios } = useData();
  const sc = scenarios.find(s => s.id === r.scenario_id)?.name;
  const what = r.metric === "loss_pct"
    ? `loses ${r.threshold}% or more${sc ? ` in “${sc}”` : " in any scenario"}`
    : `has ${r.threshold} or more near misses`;
  const then = r.action === "stop_loss" ? `stop-loss at ${r.stop_loss_pct}%` : "alert me";
  return <span><b>{r.name}</b>: when {r.strategy_id ? strategyName(r.strategy_id) : "any strategy"} {what} → {then}
    {!r.enabled && <span className="note"> (switched off)</span>}</span>;
}

const EMPTY = { name: "", subscriber_id: "", strategy_id: "", scenario_id: "", metric: "loss_pct", threshold: 40, action: "alert", stop_loss_pct: 20, note: "" };

export default function Rules() {
  const { strategies, scenarios } = useData();
  const rules = useApi("/rules");
  const subs = useApi("/subscribers");
  const [form, setForm] = useState(EMPTY), [err, setErr] = useState(null);
  const [checkFor, setCheckFor] = useState(""), [check, setCheck] = useState(null), [checkErr, setCheckErr] = useState(null);
  const [stopFor, setStopFor] = useState(null);
  const toast = useToast();
  const set = k => e => setForm({ ...form, [k]: e.target.value });
  const subName = id => subs.data?.find(s => s.id === id)?.name;

  const create = async () => {
    const num = v => v === "" ? null : +v;
    const body = { name: form.name, subscriber_id: num(form.subscriber_id), strategy_id: num(form.strategy_id),
      scenario_id: num(form.scenario_id), metric: form.metric, threshold: +form.threshold, action: form.action,
      stop_loss_pct: form.action === "stop_loss" ? +form.stop_loss_pct : null, note: form.note || null };
    try { setErr(null); await api("/rules", { method: "POST", body }); toast(`Rule “${form.name}” saved`); setForm(EMPTY); rules.reload(); }
    catch (e) { setErr(e); }
  };
  const patch = async (r, body, msg) => { try { await api(`/rules/${r.id}`, { method: "PATCH", body }); toast(msg); rules.reload(); } catch (e) { toast(e.message); } };
  const del = async r => {
    if (!confirm(`Delete the rule “${r.name}”? This can't be undone.`)) return;
    try { await api(`/rules/${r.id}`, { method: "DELETE" }); toast("Rule deleted"); rules.reload(); } catch (e) { toast(e.message); }
  };
  const runCheck = async () => {
    try { setCheckErr(null); setCheck(await api("/rules/check", { method: "POST", body: checkFor ? { subscriber_id: +checkFor } : {} })); }
    catch (e) { setCheckErr(e); }
  };

  return (
    <section>
      <h2>Rules you set yourself</h2>
      <p className="lead">“When THIS happens, do THAT.” A rule watches a strategy's bad-day loss (or its near misses) and alerts you or sets a
        stop-loss. Q-Helios never writes one for you.</p>
      <div className="card stack">
        <h3>New rule</h3>
        <div className="form">
          <label>Name<input type="text" maxLength={200} placeholder="e.g. Strangles: stop at 20%" value={form.name} onChange={set("name")} /></label>
          <label>Whose rule<Select value={form.subscriber_id} onChange={set("subscriber_id")}>
            <option value="">General (everyone)</option>{(subs.data || []).map(s => <option key={s.id} value={s.id}>{s.name}</option>)}</Select></label>
          <label>Strategy<Select value={form.strategy_id} onChange={set("strategy_id")}>
            <option value="">Any strategy</option>{strategies.map(s => <option key={s.id} value={s.id}>{s.name}</option>)}</Select></label>
          <label>Watch<Select value={form.metric} onChange={set("metric")}>
            <option value="loss_pct">Crash-test loss %</option><option value="near_miss_count">Near misses</option></Select></label>
          {form.metric === "loss_pct" && <label>In scenario (needed)<Select value={form.scenario_id} onChange={set("scenario_id")}>
            <option value="">Pick a scenario…</option>{scenarios.map(s => <option key={s.id} value={s.id}>{s.name}</option>)}</Select></label>}
          <label>{form.metric === "loss_pct" ? "Fires at a loss of (%)" : "Fires at this many near misses"}
            <input type="number" min="0" step={form.metric === "loss_pct" ? "1" : "1"} value={form.threshold} onChange={set("threshold")} /></label>
          <label>Then<Select value={form.action} onChange={set("action")}>
            <option value="alert">Alert me</option><option value="stop_loss">Stop-loss</option></Select></label>
          {form.action === "stop_loss" && <label>Stop-loss % (5–95, Delta's slider)<input type="number" min="5" max="95" value={form.stop_loss_pct} onChange={set("stop_loss_pct")} /></label>}
          <label>Note (optional)<input type="text" value={form.note} onChange={set("note")} /></label>
          <BusyButton className="btn primary" onClick={create}>Save rule</BusyButton>
        </div>
        {err && <ErrorBox error={err} />}
      </div>

      <div className="card" style={{ marginTop: 14 }}>
        <h3>All rules</h3>
        <Loaded result={rules}>{list => list.length ? (
          <div className="scroll"><table><tbody>
            <tr><th>Rule</th><th>Whose</th><th>On</th><th /></tr>
            {list.map(r => <tr key={r.id}>
              <td><RuleText r={r} />{r.note && <div className="note">{r.note}</div>}</td>
              <td>{r.subscriber_id ? subName(r.subscriber_id) || `Subscriber ${r.subscriber_id}` : "General"}</td>
              <td><button className="btn small" onClick={() => patch(r, { enabled: !r.enabled }, r.enabled ? "Switched off" : "Switched on")}
                aria-label={r.enabled ? "Switch off" : "Switch on"}>{r.enabled ? <span className="pill-on"><i className="led on" />On</span> : <span className="pill-off"><i className="led" />Off</span>}</button></td>
              <td className="r"><button className="btn small ghost danger" onClick={() => del(r)}>Delete</button></td></tr>)}
          </tbody></table></div>) : <Empty>No rules yet. Make one above.</Empty>}</Loaded>
      </div>

      <div className="card stack" style={{ marginTop: 14 }}>
        <h3>Check the rules now</h3>
        <Note>Checks the newest stored crash-test results. “No number” results are never checked.</Note>
        <div className="row">
          <Select value={checkFor} onChange={e => setCheckFor(e.target.value)} aria-label="Whose rules">
            <option value="">Every enabled rule</option>{(subs.data || []).map(s => <option key={s.id} value={s.id}>{s.name}'s rules (strategies they hold)</option>)}</Select>
          <BusyButton className="btn primary" onClick={runCheck}>Check</BusyButton>
        </div>
        {checkErr && <ErrorBox error={checkErr} />}
        {check && <>
          <div className="row"><Badge kind={check.triggered ? "critical" : "good"}>{check.triggered} fired</Badge><span className="note">{check.checked} checked</span></div>
          <RuleResults results={check.results} notTested={check.not_tested} />
          {check.results.some(r => r.slider_pct != null) && <div className="stack">
            <Note>A fired stop-loss shows the value to set on Delta's own slider. You can also put it on Delta as stop orders (demo account):</Note>
            <div className="row">{[...new Map(check.results.filter(r => r.slider_pct != null).map(r => [r.strategy_id, r])).values()].map(r =>
              <button key={r.strategy_id} className="btn small" onClick={() => setStopFor(r.strategy_id)} aria-pressed={stopFor === r.strategy_id}>
                Put the {r.slider_pct}% stop for {r.strategy_name} on Delta</button>)}</div>
            {stopFor && <StopLossPanel subscriberId={checkFor ? +checkFor : null} strategyId={stopFor} />}
          </div>}
        </>}
      </div>
    </section>
  );
}
