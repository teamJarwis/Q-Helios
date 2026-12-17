import { useState } from "react";
import { api } from "../api.js";
import { BusyButton, ErrorBox, Note, Tile, useApi } from "../components/ui.jsx";
import { RiskLabel } from "../components/Label.jsx";
import { useData } from "../App.jsx";

const Q = [
  ["experience", "How long have you been trading?", [["none", "Not yet"], ["lt1", "Under 1 year"], ["1to3", "1–3 years"], ["3plus", "3+ years"]]],
  ["uses_algo", "Have you subscribed to (or considered) an algo or copy-trading strategy?", [["yes", "Yes, subscribed"], ["considered", "Considered it"], ["no", "No"]]],
  ["lost_after_good", "Have you lost money on a strategy that looked good when you joined?", [["yes", "Yes"], ["no", "No"], ["never", "Never subscribed"]]],
  ["want_crash_test", "Would you want to see what a 10% market fall would cost you before subscribing?", [["yes", "Yes"], ["maybe", "Maybe"], ["no", "No"]]],
  ["fall_together", "Would a warning that two of your strategies lose on the same day change what you pick?", [["yes", "Yes"], ["maybe", "Maybe"], ["no", "No"]]],
  ["would_set_stop", "Would you set an automatic stop if the tool showed you where it would fire?", [["yes", "Yes"], ["maybe", "Maybe"], ["no", "No"]]],
];
const LOOKED = [["returns", "Returns"], ["drawdown", "Drawdown"], ["win_rate", "Win rate"], ["subscribers", "Number of subscribers"], ["worst_trade", "Worst trade"], ["nothing", "Nothing in particular"]];

export default function Survey({ arg }) {
  return arg === "results" ? <Results /> : <Form />;
}

function Choice({ name, options, value, onChange }) {
  return <div className="seg" role="radiogroup">{options.map(([v, t]) =>
    <button key={v} type="button" role="radio" aria-checked={value === v} aria-pressed={value === v} onClick={() => onChange(v)}>{t}</button>)}</div>;
}

function Form() {
  const { strategies } = useData();
  const sample = strategies.find(s => s.name === "BTC Intraday Option Scalper") || strategies[0];
  const label = useApi(sample ? `/label/strategies/${sample.id}` : null);
  const [a, setA] = useState({ looked_at: [], source: new URLSearchParams(location.search).get("event") ? "event" : "app" });
  const [done, setDone] = useState(null), [err, setErr] = useState(null);
  const set = (k, v) => setA({ ...a, [k]: v });
  const missing = Q.filter(([k]) => !a[k]).length;
  const send = async () => {
    setErr(null);
    try { setDone(await api("/survey/answers", { method: "POST", body: a })); } catch (e) { setErr(e); }
  };
  if (done) return <section><h2>Thank you!</h2><p className="lead">{done.thanks}</p>
    <button className="btn" onClick={() => { setDone(null); setA({ looked_at: [], source: a.source }); }}>Another person answers</button></section>;
  return (
    <section>
      <h2>Trader survey: 1 minute</h2>
      <p className="lead">Help us check whether this solves a real problem. No name, email or contact is asked.</p>
      <div className="card stack">
        {Q.slice(0, 2).map(([k, q, opts]) => <div key={k}><b>{q}</b><Choice name={k} options={opts} value={a[k]} onChange={v => set(k, v)} /></div>)}
        <div><b>Which numbers did you (or would you) look at before subscribing?</b>
          <div className="seg">{LOOKED.map(([v, t]) => <button key={v} type="button" aria-pressed={a.looked_at.includes(v)}
            onClick={() => set("looked_at", a.looked_at.includes(v) ? a.looked_at.filter(x => x !== v) : [...a.looked_at, v])}>{t}</button>)}</div></div>
        {Q.slice(2).map(([k, q, opts]) => <div key={k}><b>{q}</b><Choice name={k} options={opts} value={a[k]} onChange={v => set(k, v)} /></div>)}
      </div>
      <div className="card stack" style={{ marginTop: 14 }}>
        <b>Here is a Q-Helios risk label for a real Delta strategy. How clear is it?</b>
        {label.data && <RiskLabel label={label.data} compact />}
        <Choice name="label_clear" options={[1, 2, 3, 4, 5].map(n => [n, n === 1 ? "1 · not clear" : n === 5 ? "5 · very clear" : String(n)])}
          value={a.label_clear} onChange={v => set("label_clear", v)} />
        <label className="note">Anything else? (optional, no personal details please)
          <textarea rows={2} maxLength={500} value={a.comment || ""} onChange={e => set("comment", e.target.value || null)} style={{ width: "100%" }} /></label>
        {err && <ErrorBox error={err} />}
        <BusyButton className="btn primary" onClick={send} disabled={missing > 0}>{missing ? `${missing} question(s) left` : "Send my answers"}</BusyButton>
      </div>
    </section>
  );
}

const WORDS = { yes: "Yes", maybe: "Maybe", no: "No", considered: "Considered", never: "Never subscribed", none: "Not yet",
  lt1: "Under 1 year", "1to3": "1–3 years", "3plus": "3+ years", returns: "Returns", drawdown: "Drawdown", win_rate: "Win rate",
  subscribers: "Subscribers", worst_trade: "Worst trade", nothing: "Nothing", app: "In the app", event: "At the event" };

function Results() {
  const res = useApi("/survey/results");
  if (res.error) return <section><h2>Survey results</h2><ErrorBox error={res.error} /></section>;
  const d = res.data;
  if (!d) return <section><h2>Survey results</h2><div className="skeleton" /></section>;
  const share = (k, v) => { const c = d.counts[k] || {}; const n = Object.values(c).reduce((x, y) => x + y, 0); return n ? Math.round((c[v] || 0) / n * 100) : 0; };
  return (
    <section>
      <h2>Survey results</h2>
      <div className="tiles">
        <Tile big={d.answers} what="answers so far" />
        <Tile big={`${share("want_crash_test", "yes")}%`} what="want to see what a 10% fall would cost them (yes)" />
        <Tile big={`${share("lost_after_good", "yes")}%`} what="lost money on a strategy that looked good" />
        <Tile big={d.label_clear_avg ?? "–"} what="how clear the risk label was (1–5)" />
      </div>
      <div className="card"><table><tbody>
        {Object.entries(d.questions).map(([k, q]) => <tr key={k}><td>{q}</td><td className="note">{Object.entries(d.counts[k] || {})
          .sort((x, y) => y[1] - x[1]).map(([v, n]) => `${WORDS[v] || v}: ${n}`).join(" · ") || "–"}</td></tr>)}
      </tbody></table></div>
      {d.comments.length > 0 && <div className="card"><b>Comments</b><ul className="note">{d.comments.map((c, i) => <li key={i}>{c}</li>)}</ul></div>}
      <Note>{d.note}</Note>
    </section>
  );
}
