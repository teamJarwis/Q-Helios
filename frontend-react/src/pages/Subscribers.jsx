import { useState } from "react";
import { api, usd } from "../api.js";
import { Badge, BusyButton, Empty, ErrorBox, Loaded, Note, SliderView, useApi, useToast , Select } from "../components/ui.jsx";
import { useData } from "../App.jsx";
import { FallTogether, Plans } from "./Portfolio.jsx";
import { RuleText } from "./Rules.jsx";
import Icon from "../components/Icons.jsx";

export default function Subscribers({ arg }) {
  const list = useApi("/subscribers");
  const [selected, setSelected] = useState(arg ? +arg : null);
  const [name, setName] = useState(""), [err, setErr] = useState("");
  const toast = useToast();
  const add = async e => {
    e.preventDefault();
    if (!name.trim()) { setErr("Type a name."); return; }
    try { const s = await api("/subscribers", { method: "POST", body: { name } }); setName(""); setErr(""); toast(`Added ${s.name}`); list.reload(); setSelected(s.id); }
    catch (e2) { setErr(e2.message); }
  };
  return (
    <section>
      <h2>Subscribers</h2>
      <p className="lead">Each subscriber gets the same check: what their holdings would lose together, their own rules, and options that would have lost less.</p>
      <div className="side">
        <div className="card stack">
          <form className="stack" noValidate onSubmit={add}>
            <h3>Add a subscriber</h3>
            <input type="text" placeholder="Name, e.g. Asha" aria-label="Subscriber name" maxLength={200} value={name}
              aria-invalid={!!err} onChange={e => setName(e.target.value)} />
            <div className="field-err">{err}</div>
            <button className="btn primary">Add</button>
          </form>
          <Loaded result={list}>{subs => subs.length ? (
            <div className="sublist">{subs.map(s => (
              <button key={s.id} aria-current={s.id === selected} onClick={() => setSelected(s.id)}>
                <span>{s.name}</span><span className="note num">${s.total_usd.toLocaleString()} · {s.subscriptions.length}</span></button>))}
            </div>) : <Note>No subscribers yet.</Note>}</Loaded>
        </div>
        <div className="stack">
          {selected ? <Detail key={selected} id={selected} onChange={list.reload} onDeleted={() => { setSelected(null); list.reload(); }} />
            : <Empty>Pick or add a subscriber.</Empty>}
        </div>
      </div>
    </section>
  );
}

function Detail({ id, onChange, onDeleted }) {
  const { strategies } = useData();
  const sub = useApi(`/subscribers/${id}`);
  const rules = useApi("/rules");
  const [pick, setPick] = useState(""), [amt, setAmt] = useState(300), [rowErr, setRowErr] = useState("");
  const [edits, setEdits] = useState({});
  const [report, setReport] = useState(null), [repErr, setRepErr] = useState(null);
  const toast = useToast();
  const refresh = () => { sub.reload(); onChange(); };

  return (
    <Loaded result={sub}>{s => {
      const held = new Set(s.subscriptions.map(x => x.strategy_id));
      const free = strategies.filter(x => !held.has(x.id));
      const choice = pick && !held.has(+pick) ? +pick : free[0]?.id;
      const own = (rules.data || []).filter(r => r.subscriber_id === id);
      const act = async (fn, msg) => { try { setRowErr(""); await fn(); toast(msg); refresh(); } catch (e) { setRowErr(e.message); } };
      return <>
        <div className="card stack">
          <div className="row" style={{ justifyContent: "space-between" }}><h3>{s.name}</h3>
            <button className="btn small danger" onClick={async () => {
              if (!confirm(`Delete ${s.name}, their subscriptions and rules? This can't be undone.`)) return;
              try { await api(`/subscribers/${id}`, { method: "DELETE" }); toast(`Deleted ${s.name}`); onDeleted(); } catch (e) { toast(e.message); }
            }}>Delete subscriber</button></div>
          <table><tbody>
            <tr><th>Strategy</th><th className="r">Amount $</th><th className="r">Stop-loss %</th><th /></tr>
            {s.subscriptions.length ? s.subscriptions.map(x => {
              const e = edits[x.id] || { amount_usd: x.amount_usd, stop_loss_pct: x.stop_loss_pct ?? "" };
              const setE = (k, v) => setEdits({ ...edits, [x.id]: { ...e, [k]: v } });
              return <tr key={x.id}><td>{x.strategy_name}</td>
                <td className="r"><input type="number" min="1" style={{ width: 100 }} value={e.amount_usd} onChange={ev => setE("amount_usd", ev.target.value)} /></td>
                <td className="r"><input type="number" min="5" max="95" placeholder="none" style={{ width: 80 }} value={e.stop_loss_pct} onChange={ev => setE("stop_loss_pct", ev.target.value)} /></td>
                <td className="r"><button className="btn small" onClick={() => act(() => api(`/subscriptions/${x.id}`, { method: "PATCH",
                    body: { amount_usd: +e.amount_usd, stop_loss_pct: e.stop_loss_pct === "" ? null : +e.stop_loss_pct } }), "Saved")}>Save</button>{" "}
                  <button className="btn small ghost" aria-label="Unsubscribe" onClick={() => act(() => api(`/subscriptions/${x.id}`, { method: "DELETE" }), "Unsubscribed")}><Icon name="close" size={14} /></button></td></tr>;
            }) : <tr><td colSpan="4" className="note">Not subscribed to anything yet.</td></tr>}
          </tbody></table>
          {free.length > 0 && <div className="row">
            <Select value={choice} onChange={e => setPick(e.target.value)} aria-label="Strategy">{free.map(x => <option key={x.id} value={x.id}>{x.name}</option>)}</Select>
            <input type="number" min="1" style={{ width: 110 }} aria-label="Amount in dollars" value={amt} onChange={e => setAmt(e.target.value)} />
            <button className="btn" onClick={() => act(() => api(`/subscribers/${id}/subscriptions`, { method: "POST", body: { strategy_id: choice, amount_usd: +amt } }), "Subscribed")}>Subscribe</button>
          </div>}
          <div className="field-err">{rowErr}</div>
          <div><h3 style={{ marginTop: 6 }}>{s.name}'s rules</h3>
            {own.length ? <ul style={{ margin: 0, paddingLeft: 18 }}>{own.map(r => <li key={r.id}><RuleText r={r} /></li>)}</ul>
              : <Note>No rules of their own yet (general rules still apply).</Note>}
            <a className="note" href="#/rules">Add or change rules on the Rules page →</a></div>
          <div className="row"><BusyButton className="btn primary" disabled={!s.subscriptions.length} onClick={async () => {
              try { setRepErr(null); setReport(await api(`/subscribers/${id}/report`)); } catch (e) { setRepErr(e); } }}>Run {s.name}'s report</BusyButton>
            <span className="note">Fall-together, their rules, and options that would have lost less.</span></div>
        </div>
        {repErr && <ErrorBox error={repErr} />}
        {report && <Report r={report} />}
      </>;
    }}</Loaded>
  );
}

export function RuleResults({ results, notTested = [] }) {
  if (!results.length) return <Note>No rules to check{notTested.length ? ": " + notTested.join("; ") : "."}</Note>;
  return (
    <table><tbody>{results.map((x, i) => <tr key={i}>
      <td style={{ width: 110 }}>{x.status === "triggered" ? <Badge kind="critical">Fired</Badge> : x.status === "ok" ? <Badge kind="good">OK</Badge> : <Badge>No number</Badge>}</td>
      <td><b>{x.rule_name}</b> · {x.strategy_name}<div>{x.message}</div><SliderView value={x.slider_pct} strategy={x.strategy_name} /></td></tr>)}
    </tbody></table>
  );
}

function Report({ r }) {
  return <>
    <div className="card stack"><h3>Report</h3>
      <div className="row"><span className="note">Worst scenario:</span><b>{r.worst_scenario_name || "–"}</b><b className="num">{usd(r.worst_scenario_usd)}</b></div>
      <FallTogether list={r.fall_together} total={r.fall_together_total} />
      <div><h3 style={{ marginTop: 6 }}>Their rules</h3><RuleResults results={r.rules.results} notTested={r.rules.not_tested} /></div>
      <Note>Report took {r.took_ms.toFixed(0)} ms.</Note>
    </div>
    <Plans r={r.what_if} />
  </>;
}
