import { useState } from "react";
import { api, pct, when } from "../api.js";
import { Badge, BusyButton, ErrorBox, Note, Tile, useApi, useToast, Select } from "../components/ui.jsx";

export default function Brief() {
  const subs = useApi("/subscribers");
  const tg = useApi("/alerts/status");
  const toast = useToast();
  const [hours, setHours] = useState(24), [sub, setSub] = useState("");
  const q = new URLSearchParams({ hours: String(hours) });
  if (sub) q.set("subscriber_id", sub);
  const r = useApi(`/brief?${q}`);
  const b = r.data;
  const [err, setErr] = useState(null);
  const send = async () => {
    try { setErr(null); await api(`/alerts/brief?${q}`, { method: "POST" }); toast("Brief sent to your Telegram"); }
    catch (e) { setErr(e); }
  };
  return (
    <section>
      <h2>Daily brief</h2>
      <p className="lead">While you were away: the market, your strategies' trades, what changed, and every order sent to Delta, with the reason.</p>
      <div className="controls">
        <label className="row note">For<Select value={sub} onChange={e => setSub(e.target.value)}>
          <option value="">every strategy</option>{(subs.data || []).map(x => <option key={x.id} value={x.id}>{x.name}</option>)}</Select></label>
        <label className="row note">Last<Select value={hours} onChange={e => setHours(+e.target.value)}>
          {[12, 24, 48, 168].map(h => <option key={h} value={h}>{h === 168 ? "7 days" : `${h} hours`}</option>)}</Select></label>
        {tg.data?.configured && <BusyButton className="btn small" onClick={send}>Send to my Telegram</BusyButton>}
      </div>
      {err && <ErrorBox error={err} />}
      {r.error && <ErrorBox error={r.error} />}
      {r.loading && !b && <div className="skeleton" style={{ minHeight: 160 }} />}
      {b && <div className="stack">
        <div className="card"><b>{b.headline}</b><div className="note">{when(b.since)} → {when(b.until)}</div></div>
        <div className="tiles">
          {b.market.map(m => <Tile key={m.coin} big={pct(m.move_pct)} what={`${m.coin}: ${m.from_price?.toLocaleString("en-US") ?? "–"} → ${m.to_price?.toLocaleString("en-US") ?? "–"}`} />)}
        </div>
        <div className="card"><b>Your strategies</b><div className="scroll"><table><tbody>
          <tr><th>Strategy</th><th className="r">Trades closed</th><th className="r">Delta's result</th><th>Behaviour alarm</th></tr>
          {b.strategies.map(s => <tr key={s.strategy_id}><td><a href={`#/check/${s.strategy_id}`}>{s.strategy_name}</a></td>
            <td className="r num">{s.trades_closed}</td><td className="r num">{s.result_pct == null ? "–" : pct(s.result_pct, 2)}</td>
            <td><Badge kind={s.alarm === "changed" ? "critical" : s.alarm === "watch" ? "serious" : s.alarm === "normal" ? "good" : ""}>{s.alarm}</Badge>
              {s.alarm === "changed" && <span className="note"> {s.alarm_headline}</span>}</td></tr>)}
        </tbody></table></div></div>
        <div className="card stack"><b>Rules that fired</b>
          {b.rules_fired.length ? b.rules_fired.map((f, i) => <div key={i} className="warnbox">{f}</div>) : <span className="note">None.</span>}</div>
        <div className="card stack"><b>What Q-Helios sent to Delta (only after you confirmed)</b>
          {b.actions.length ? b.actions.map((a, i) => <div key={i} className="stack">
            <span><Badge kind="">{a.kind} · {a.account}</Badge> <span className="note">{when(a.at)}</span></span>
            {a.what.map((w, j) => <span key={j}>{w}</span>)}<span className="note">Why: {a.why}</span></div>)
            : <span className="note">Nothing in this window.</span>}</div>
        <details><summary>As text (what Telegram gets)</summary><pre style={{ whiteSpace: "pre-wrap" }}>{b.text}</pre></details>
      </div>}
      {tg.data && !tg.data.configured && <Note>Telegram is off, so the brief shows here only. Steps to switch it on are on the
        <a href="#/my-delta"> My Delta account</a> page.</Note>}
    </section>
  );
}
