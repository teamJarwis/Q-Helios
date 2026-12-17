import { useEffect, useState } from "react";
import { api, money, pct, shortName } from "../api.js";
import { CrashChart } from "../components/charts.jsx";
import { ExplainPanel } from "../components/Explain.jsx";
import { StopLossPanel } from "../components/StopLoss.jsx";
import { Badge, BusyButton, ErrorBox, HowItWorks, InShort, Loaded, Note, Tile, useApi, useToast , Select } from "../components/ui.jsx";
import Icon from "../components/Icons.jsx";
import { go, useData } from "../App.jsx";
import { DriftPanel } from "./Alarms.jsx";
import { FallTogether } from "./Portfolio.jsx";

function Step({ n, title, children, sub }) {
  return (
    <div className="card stack step">
      <div className="row"><span className="stepno">{n}</span><h3 style={{ margin: 0 }}>{title}</h3></div>
      {sub && <span className="note">{sub}</span>}
      {children}
    </div>
  );
}

export default function Check({ arg }) {
  const { strategies, byId, holdings, shocksById } = useData();
  const [id, setId] = useState(arg ? +arg : null);
  const [amount, setAmount] = useState(300);
  useEffect(() => { if (!id && strategies.length) setId(strategies[0].id); }, [strategies, id]);
  useEffect(() => { if (arg) setId(+arg); }, [arg]);
  const s = id ? byId[id] : null;
  const card = useApi(id ? `/strategies/${id}/risk-card` : null);

  return (
    <section>
      <h2>Check a strategy before you subscribe</h2>
      <p className="lead">Pick a strategy and an amount. Q-Helios measures; you decide.</p>
      <div className="controls">
        <label className="row note">Strategy
          <Select value={id || ""} onChange={e => { setId(+e.target.value); go("check/" + e.target.value); }}>
            {strategies.map(x => <option key={x.id} value={x.id}>{x.name}</option>)}</Select></label>
        <label className="row note">Amount ($)<input type="number" min="10" step="10" value={amount} onChange={e => setAmount(Math.max(1, +e.target.value || 0))} style={{ width: 110 }} /></label>
        {s && <a className="btn small ghost" href={`#/strategies/${s.id}`}>Full strategy page<Icon name="arrow" size={14} /></a>}
      </div>
      {s && <div className="stack">
        <CheckInShort s={s} amount={amount} card={card.data} />
        <HowItWorks title="Read it in plain English (written by the AI, checked number by number)"><ExplainPanel strategyId={s.id} /></HowItWorks>
        <Step n="1" title="How it would lose" sub="Its recent trades replayed on bad days: fixed 5–10% moves, the year's worst real days, and a 1-in-100 day.">
          <Loaded result={card}>{c => <HowItDies c={c} s={s} amount={amount} shocksById={shocksById} />}</Loaded>
          {card.error?.status === 404 && <Note>No risk card yet (scored every hour).</Note>}
          {card.data && <SizeToLimit s={s} amount={amount} setAmount={setAmount} />}
        </Step>
        <Step n="2" title="Is it acting differently?" sub="Its last 10 results compared with its own past.">
          <DriftPanel strategyId={s.id} compact />
          <a className="note" href={`#/strategies/${s.id}/alarm`}>How it trades, the similar past markets and the alarm's own track record →</a>
        </Step>
        <Step n="3" title="Does it fall on the same days as what you hold?">
          <FallsTogether s={s} amount={amount} holdings={holdings} />
        </Step>
        <Step n="4" title="Set your own limit" sub="Your rule: if a bad day could cost this much, stop at your %. Q-Helios never writes one for you.">
          <LimitStep s={s} amount={amount} card={card.data} />
        </Step>
        <Step n="5" title="Put the stop on Delta" sub="Your rule as a stop order on Delta's demo account: preview, then confirm.">
          <StopLossPanel strategyId={s.id} />
          <a className="note" href="#/my-delta">Or hedge instead of stopping: buy options against your open futures, only when the crash test is beyond your limit →</a>
          <a className="note" href="#/my-delta">Placing your own futures order? The order guard blocks one that would take your account past your limit →</a>
        </Step>
        <div className="row">
          <a className="btn" href={`#/checklist/${s.id}`}>One-page checklist to print</a>
          <a className="btn" href={`#/compare/${s.id}`}>Compare with other strategies</a>
        </div>
      </div>}
    </section>
  );
}

function CheckInShort({ s, amount, card }) {
  const r = useApi(`/label/strategies/${s.id}`);
  const l = r.data;
  if (!l || !card) return null;
  const dollars = p => p == null ? "" : ` (about $${Math.round(Math.abs(amount * p / 100)).toLocaleString("en-US")} of your $${amount.toLocaleString("en-US")})`;
  const alarm = { changed: "yes, its results changed", watch: "maybe (worth watching)", normal: "no" }[l.behaviour_alarm] || "no number";
  const together = l.falls_together_with.length ? l.falls_together_with.map(t => t.strategy_name).join(", ") : "no other strategy";
  return (
    <InShort>
      <b>{s.name}</b> loses <b>{pct(card.worst_scenario_loss_pct)}</b>{dollars(card.worst_scenario_loss_pct)} on its worst tested day,
      and <b>{pct(card.es_99_pct)}</b> on an average 1-in-100 day. Acting differently: <b>{alarm}</b>. Loses 20%+ on the same days
      as: <b>{together}</b>.
    </InShort>
  );
}

function HowItDies({ c, s, amount, shocksById }) {
  const lines = (c.crash || []).filter(l => l.has_enough_data && l.loss_pct != null);
  const worst = [...lines].sort((a, b) => a.loss_pct - b.loss_pct)[0];
  const near = lines.filter(l => l.scenario_name.startsWith(s.underlying + " ")).reduce((n, l) => n + (l.near_miss_count || 0), 0);
  const $ = v => v == null ? "no number" : "−$" + Math.round(Math.abs(Math.min(v, 0)) * amount / 100).toLocaleString("en-US");
  return <>
    <div className="tiles">
      <Tile big={worst ? pct(worst.loss_pct) : "no number"} what={worst ? `Worst scenario: ${shortName(worst.scenario_name)} (${$(worst.loss_pct)} of ${money(amount)})` : "Worst scenario"} />
      <Tile big={worst ? `${pct(worst.loss_low_pct, 0)} to ${pct(worst.loss_high_pct, 0)}` : "–"} what="Its range across trades and estimates" />
      <Tile big={pct(c.es_99_pct)} what={`Average loss on its worst 1 day in 100 (${$(c.es_99_pct)})`} />
      <Tile big={near} what={`Near misses: ${s.underlying} moved that far while it was out`} />
    </div>
    <details><summary>Every scenario</summary><CrashChart lines={c.crash || []} coin={s.underlying} shocksById={shocksById} /></details>
  </>;
}

function SizeToLimit({ s, amount, setAmount }) {
  const [limit, setLimit] = useState(50), [stop, setStop] = useState("");
  const q = new URLSearchParams({ max_loss_usd: String(limit), amount_usd: String(amount) });
  if (stop) q.set("stop_loss_pct", stop);
  const r = useApi(limit > 0 ? `/strategies/${s.id}/size?${q}` : null);
  const d = r.data;
  return (
    <div className="stack sizebox">
      <h4 style={{ margin: 0 }}>Size it to your limit</h4>
      <div className="controls">
        <label className="row note">Most I can lose on a bad day ($)
          <input type="number" min="1" step="5" value={limit} onChange={e => setLimit(Math.max(0, +e.target.value || 0))} style={{ width: 100 }} /></label>
        <label className="row note">Stop-loss
          <Select value={stop} onChange={e => setStop(e.target.value)}>
            <option value="">none</option>{[10, 20, 30, 50].map(v => <option key={v} value={v}>{v}%</option>)}</Select></label>
      </div>
      {r.error && <ErrorBox error={r.error} />}
      {d && <>
        <div className="row">
          <Badge kind={d.decision === "resize" ? "critical" : d.decision === "fits" ? "good" : ""}>
            {d.decision === "resize" ? "Bigger than your limit" : d.decision === "fits" ? "Fits your limit" : d.decision === "no_ceiling" ? "No ceiling" : "No number"}</Badge>
          {d.max_amount_usd != null && <span className="num"><b>At most {money(Math.floor(d.max_amount_usd))}</b></span>}
          {d.decision === "resize" && d.max_amount_usd >= 1 &&
            <button className="btn small" onClick={() => setAmount(Math.floor(d.max_amount_usd))}>Use {money(Math.floor(d.max_amount_usd))} instead of {money(amount)}</button>}
        </div>
        <span className="note">{d.explanation}</span>
        <details><summary>Each measure</summary><table><tbody>
          <tr><th>Measure</th><th className="r">Loss</th><th className="r">Most money inside {money(limit)}</th></tr>
          {d.lines.map(l => <tr key={l.measure}><td>{l.measure_words}</td><td className="r num">{pct(l.loss_pct)}</td>
            <td className="r num">{l.max_amount_usd == null ? (l.loss_pct == null ? "no number" : "no ceiling") : money(Math.floor(l.max_amount_usd))}</td></tr>)}
        </tbody></table></details>
      </>}
    </div>
  );
}

function FallsTogether({ s, amount, holdings }) {
  const others = holdings.filter(h => h.strategy_id !== s.id).map(h => ({ strategy_id: h.strategy_id, amount_usd: h.amount_usd }));
  const [r, setR] = useState(null), [err, setErr] = useState(null);
  useEffect(() => {
    setR(null); setErr(null);
    if (!others.length) return;
    let alive = true;
    const t = setTimeout(() => {
      api("/portfolio/crash-test", { method: "POST", body: { holdings: others, candidate: { strategy_id: s.id, amount_usd: amount } } })
        .then(d => alive && setR(d)).catch(e => alive && setErr(e));
    }, 300);
    return () => { alive = false; clearTimeout(t); };
  }, [s.id, amount, JSON.stringify(others)]);
  if (!others.length) return <Note>Your portfolio is empty, so there's nothing to fall together with. Add the strategies you hold
    in <a href="#/portfolio">My portfolio</a> (or with “+ Add to portfolio” on a strategy page) and come back.</Note>;
  if (err) return <ErrorBox error={err} />;
  if (!r) return <div className="skeleton" style={{ minHeight: 80 }} />;
  return <>
    {r.candidate_warning ? <div className="warnbox"><Icon name="warn" size={16} /> {r.candidate_warning}</div>
      : <div className="row"><Badge kind="good">No fall-together</Badge><span className="note">{s.name} doesn't lose 20% or more on the same scenario as any of the {others.length} strategies you hold</span></div>}
    {r.fall_together.length > 0 && <details><summary>Pairs among everything (yours and this one) that fall together</summary>
      <FallTogether list={r.fall_together} total={r.fall_together_total} /></details>}
  </>;
}

function LimitStep({ s, amount, card }) {
  const subs = useApi("/subscribers");
  const { scenarios } = useData();
  const toast = useToast();
  const worst = [...(card?.crash || [])].filter(l => l.has_enough_data && l.loss_pct != null).sort((a, b) => a.loss_pct - b.loss_pct)[0];
  const [sub, setSub] = useState(""), [scenario, setScenario] = useState(""), [threshold, setThreshold] = useState(10), [stop, setStop] = useState(20);
  const [check, setCheck] = useState(null), [err, setErr] = useState(null);
  useEffect(() => { if (worst && !scenario) setScenario(String(worst.scenario_id)); }, [worst, scenario]);
  const subscriber = subs.data?.find(x => String(x.id) === sub);
  const subscribed = subscriber?.subscriptions.find(x => x.strategy_id === s.id);

  const record = async () => {
    try { setErr(null); await api(`/subscribers/${sub}/subscriptions`, { method: "POST", body: { strategy_id: s.id, amount_usd: amount } });
      toast("Subscription recorded in Q-Helios"); subs.reload(); } catch (e) { setErr(e); }
  };
  const save = async () => {
    try {
      setErr(null);
      await api("/rules", { method: "POST", body: { name: `${s.name}: stop at ${stop}% (${subscriber.name})`, subscriber_id: +sub,
        strategy_id: s.id, scenario_id: +scenario, metric: "loss_pct", threshold: +threshold, action: "stop_loss", stop_loss_pct: +stop } });
      toast("Rule saved");
      const r = await api("/rules/check", { method: "POST", body: { subscriber_id: +sub } });
      setCheck(r.results.filter(x => x.strategy_id === s.id));
    } catch (e) { setErr(e); }
  };
  return <>
    <div className="form">
      <label>Whose rule<Select value={sub} onChange={e => { setSub(e.target.value); setCheck(null); }}>
        <option value="">Pick a subscriber…</option>{(subs.data || []).map(x => <option key={x.id} value={x.id}>{x.name}</option>)}</Select></label>
      <label>Scenario to watch<Select value={scenario} onChange={e => setScenario(e.target.value)}>
        {scenarios.map(x => <option key={x.id} value={x.id}>{x.name}</option>)}</Select></label>
      <label>Fires at a loss of (%)<input type="number" min="1" max="100" value={threshold} onChange={e => setThreshold(e.target.value)} /></label>
      <label>Stop-loss slider: <b>{stop}%</b> ({money(amount * stop / 100)})<input type="range" min="5" max="95" value={stop} onChange={e => setStop(+e.target.value)} /></label>
    </div>
    {sub && !subscribed && <div className="row"><span className="note">{subscriber?.name} isn't subscribed to {s.name} in Q-Helios yet.</span>
      <BusyButton className="btn small" onClick={record}>Record a {money(amount)} subscription</BusyButton></div>}
    <div className="row"><BusyButton className="btn primary" disabled={!sub || !scenario || !subscribed} onClick={save}>Save rule and check it</BusyButton>
      {worst && <span className="note">Its worst scenario now: {pct(worst.loss_pct)} in {shortName(worst.scenario_name)}.</span>}</div>
    {err && <ErrorBox error={err} />}
    {check && (check.length ? check.map(c => <div key={c.rule_id} className={c.status === "triggered" ? "warnbox" : "note"}>
      <Badge kind={c.status === "triggered" ? "critical" : c.status === "ok" ? "good" : ""}>{c.status === "triggered" ? "Fired" : c.status === "ok" ? "Not fired" : "No number"}</Badge> {c.message}
      {c.slider_pct != null && <> → step 5 can put this {c.slider_pct}% stop on Delta.</>}</div>)
      : <Note>No stored crash-test result to check yet: run a crash test on the strategy page, then check again.</Note>)}
  </>;
}
