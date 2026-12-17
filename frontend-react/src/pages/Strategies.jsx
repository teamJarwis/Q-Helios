import { useMemo, useState } from "react";
import { pct } from "../api.js";
import { Dm, Empty, Loaded, MorphSheet, RiskBadge, Seg, useApi, Select, InShort } from "../components/ui.jsx";
import Icon from "../components/Icons.jsx";
import { go, useData } from "../App.jsx";
import { DriftBadge } from "./Alarms.jsx";

export default function Strategies() {
  const { strategies } = useData();
  const cards = useApi("/risk-cards");
  const drift = useApi("/drift");
  const labels = useApi("/label");
  const [q, setQ] = useState(""), [coin, setCoin] = useState(""), [sort, setSort] = useState("risk");
  const coins = useMemo(() => [...new Set(strategies.map(s => s.underlying))].sort(), [strategies]);

  return (
    <section>
      <h2>Strategy cards</h2>
      <p className="lead">Every Marketplace strategy and what a bad day would cost it. Click a card for the details.</p>
      {cards.data && (() => {
        const cs = cards.data.filter(c => c.worst_scenario_loss_pct != null);
        const wiped = cs.filter(c => c.worst_scenario_loss_pct <= -99.5).length;
        const calm = [...cs].sort((a, b) => b.worst_scenario_loss_pct - a.worst_scenario_loss_pct)[0];
        const name = id => strategies.find(s => s.id === id)?.name || "";
        return <InShort><b>{wiped} of {cs.length}</b> strategies could lose everything on one of the bad days we test.
          The calmest, {name(calm?.strategy_id)}, loses at most <b>{pct(calm?.worst_scenario_loss_pct)}</b>.</InShort>;
      })()}
      <div className="controls flat">
        <input type="search" placeholder="Search strategies…" aria-label="Search strategies" value={q} onChange={e => setQ(e.target.value)} />
        <Seg label="Coin" value={coin} onChange={setCoin} options={[["", "All"], ...coins.map(c => [c, c])]} />
        <label className="row note">Sort
          <Select value={sort} onChange={e => setSort(e.target.value)}>
            <option value="risk">Riskiest first</option><option value="safe">Least risky first</option>
            <option value="subs">Most money subscribed</option><option value="name">Name</option>
          </Select></label>
      </div>
      <Loaded result={cards} skeletons={3}>{list => {
        const cardFor = Object.fromEntries(list.map(c => [c.strategy_id, c]));
        const es = s => cardFor[s.id]?.es_99_pct ?? 0;
        const sorts = { risk: (a, b) => es(a) - es(b), safe: (a, b) => es(b) - es(a),
          subs: (a, b) => (b.total_subscribed_usd || 0) - (a.total_subscribed_usd || 0), name: (a, b) => a.name.localeCompare(b.name) };
        const shown = strategies.filter(s => (!coin || s.underlying === coin) && s.name.toLowerCase().includes(q.trim().toLowerCase())).sort(sorts[sort]);
        if (!shown.length) return <Empty>No strategy matches.</Empty>;
        const alarm = Object.fromEntries((drift.data?.strategies || []).map(d => [d.strategy_id, d]));
        const line = Object.fromEntries((labels.data || []).map(l => [l.strategy_id, l.summary]));
        return <div className="grid">{shown.map(s => <Card key={s.id} s={s} c={cardFor[s.id]} alarm={alarm[s.id]} summary={line[s.id]} />)}</div>;
      }}</Loaded>
    </section>
  );
}

function Card({ s, c, alarm, summary }) {
  const fixed = (c?.crash || []).filter(l => /^\w+ [+−-]\d+% in a day$/.test(l.scenario_name) && l.scenario_name.startsWith(s.underlying));
  const worst10 = fixed.filter(l => /10%/.test(l.scenario_name) && l.loss_pct != null).sort((a, b) => a.loss_pct - b.loss_pct)[0];
  const near = fixed.reduce((n, l) => n + (l.near_miss_count || 0), 0);
  const body = (
    <>
      <div className="top"><div><div className="name">{s.name}</div><div className="meta">{s.provider} · {s.instrument_type}</div></div>
        <span className="chip blue">{s.underlying}</span></div>
      {summary && <div className="note card-summary">{summary}</div>}
      {c ? <>
        <div className="hero"><span className="big num"><Dm>{pct(c.es_99_pct)}</Dm></span><span className="what">average loss on its worst 1 day in 100</span></div>
        <div className="row"><RiskBadge es99={c.es_99_pct} />
          {alarm && alarm.status !== "normal" && <span title={alarm.headline}><DriftBadge status={alarm.status} /></span>}
          {c.model_side && <span className="chip" title={`The position model's guess for its next trade, right ${c.model_side_accuracy_pct?.toFixed(0)}% of the time on unseen trades`}>Next guess: {c.model_side}</span>}</div>
        <div className="kv">
          <div><b className="num">{worst10 ? pct(worst10.loss_pct, 0) : "–"}</b><span>a 10% move</span></div>
          <div><b className="num">{near}</b><span>near misses</span></div>
          <div><b className="num">{s.subscribers ?? "–"}</b><span>subscribers</span></div>
        </div>
      </> : <div className="note">No risk card yet: it's scored every hour.</div>}
    </>
  );
  if (!c) return <button className="card scard" onClick={() => go("strategies/" + s.id)} aria-label={"Open " + s.name}>{body}</button>;
  const lines = [...(c.crash || [])].filter(l => l.loss_pct != null).sort((a, b) => a.loss_pct - b.loss_pct).slice(0, 6);
  return (
    <MorphSheet title={s.name} width={560} mode="center" trigger={({ ref, open, expanded }) =>
      <button className="card scard" ref={ref} onClick={open} aria-haspopup="dialog" aria-expanded={expanded} data-morph-open={expanded} aria-label={"Quick look at " + s.name}>{body}</button>}>
      {({ close }) => <div className="stack">
        <div className="row"><RiskBadge es99={c.es_99_pct} /><span className="chip blue">{s.underlying}</span><span className="meta">{s.provider} · {s.instrument_type}</span></div>
        {c.summary && <div className="summary">{c.summary}</div>}
        <div className="hero"><span className="big num"><Dm>{pct(c.es_99_pct)}</Dm></span><span className="what">average loss on its worst 1 day in 100</span></div>
        <div className="scroll"><table><tbody>
          <tr><th>Worst tested days</th><th className="r">Loss</th><th className="r">Near misses</th></tr>
          {lines.map(l => <tr key={l.scenario_id ?? l.scenario_name}><td>{l.scenario_name}</td>
            <td className="r num">{pct(l.loss_pct, 0)}</td><td className="r num">{l.near_miss_count ?? "–"}</td></tr>)}
        </tbody></table></div>
        <div className="row">
          <button className="btn primary" onClick={() => { close(); setTimeout(() => go("strategies/" + s.id), 380); }}>Open the full crash test<Icon name="arrow" size={16} /></button>
          <button className="btn" onClick={() => { close(); setTimeout(() => go("check/" + s.id), 380); }}>Check before subscribing</button>
        </div>
      </div>}
    </MorphSheet>
  );
}
