import { useState } from "react";
import { pct, usd, whenFull } from "../api.js";
import { ErrorBox, Note, useApi, Select } from "../components/ui.jsx";

export default function Checklist({ arg }) {
  const list = useApi("/strategies");
  const id = +arg || null;
  const [amount, setAmount] = useState(1000), [limit, setLimit] = useState(50);
  const label = useApi(id ? `/label/strategies/${id}` : null);
  const size = useApi(id ? `/strategies/${id}/size?${new URLSearchParams({ max_loss_usd: String(limit), amount_usd: String(amount) })}` : null);
  const drift = useApi(id ? `/strategies/${id}/drift` : null);
  const l = label.data, z = size.data, d = drift.data;
  const inDollars = p => p == null ? "no number" : usd(amount * p / 100);
  return (
    <section className="checklist">
      <div className="noprint">
        <h2>Subscribe checklist</h2>
        <p className="lead">The Check answers on one sheet to print or save as PDF, with the questions only you can answer.</p>
        <div className="controls">
          <label className="row note">Strategy <Select value={id || ""} onChange={e => { location.hash = e.target.value ? `#/checklist/${e.target.value}` : "#/checklist"; }}>
            <option value="">Pick…</option>{(list.data || []).map(s => <option key={s.id} value={s.id}>{s.name}</option>)}</Select></label>
          <label className="row note">I'd put in ($) <input type="number" min="1" value={amount} onChange={e => setAmount(Math.max(1, +e.target.value || 1))} style={{ width: 100 }} /></label>
          <label className="row note">Most I can lose on a bad day ($) <input type="number" min="1" value={limit} onChange={e => setLimit(Math.max(1, +e.target.value || 1))} style={{ width: 90 }} /></label>
          {l && <button className="btn primary" onClick={() => window.print()}>Print or save as PDF</button>}
        </div>
      </div>
      {!id && <Note>Pick a strategy.</Note>}
      {label.error && <ErrorBox error={label.error} />}
      {id && !l && !label.error && <div className="skeleton" style={{ minHeight: 300 }} />}
      {l && <div className="card stack sheet">
        <div><h3 style={{ margin: 0 }}>{l.strategy_name}</h3>
          <span className="note">{l.coin} · checked {whenFull(l.as_of)} · Q-Helios crash test · for ${amount.toLocaleString("en-US")} put in</span></div>

        <b>1. What the Marketplace card shows</b>
        <ul><li>7-day return {pct(l.card_returns_7d_pct, 2)}, drawdown {l.card_drawdown_pct == null ? "no number" : `${l.card_drawdown_pct.toFixed(2)}%`}{l.subscribers != null && `, ${l.subscribers} subscribers (${usd(l.subscribed_usd, false)})`}.</li></ul>

        <b>2. How it could lose</b>
        <ul>
          <li>Worst tested day ({l.worst_tested_day}): {pct(l.worst_tested_day_pct)} of a $1,000 stake, about <b>{inDollars(l.worst_tested_day_pct)}</b> of yours
            {l.worst_tested_day_delta_pct != null && <> (in Delta's terms, with its margin learned from its trades: {pct(l.worst_tested_day_delta_pct)}, about {inDollars(l.worst_tested_day_delta_pct)})</>}.</li>
          <li>Average of its worst 1 day in 100 (a year of real moves): {pct(l.one_in_100_day_pct)}, about <b>{inDollars(l.one_in_100_day_pct)}</b>
            {l.one_in_100_day_delta_pct != null && <> (Delta's terms: {pct(l.one_in_100_day_delta_pct)})</>}.</li>
          <li>Can lose everything on a tested day: <b>{l.can_lose_everything == null ? "no number" : l.can_lose_everything ? "yes" : "no"}</b>.</li>
          {l.summary && <li>{l.summary}</li>}
        </ul>

        <b>3. Does that fit my limit of {usd(limit, false)}?</b>
        <ul><li>{size.error ? "No number." : z ? z.explanation : "…"}</li></ul>

        <b>4. Is it acting like its usual self?</b>
        <ul><li>Behaviour alarm: <b>{d ? d.status : drift.error ? "no number" : "…"}</b>{d && ` · ${d.headline}`}</li></ul>

        <b>5. What the 7-day card can hide</b>
        <ul>
          <li>Near misses (the market moved 10%+ against its coin while it held nothing, last 30 days): {l.near_misses ?? "no number"}.</li>
          <li>Days its last week looked fine and the next week lost 5%+: {l.hidden_bad_weeks == null ? "no number" : `${l.hidden_bad_weeks} of ${l.looked_fine_days}`}
            {l.worst_hidden_week_pct != null && ` (worst such week ${pct(l.worst_hidden_week_pct)})`}.</li>
        </ul>

        <b>6. Falls on the same days as</b>
        <ul>{l.falls_together_with.length ? l.falls_together_with.map(t => <li key={t.strategy_id}>{t.strategy_name}: both lose 20%+ on {t.shared_scenarios} tested day{t.shared_scenarios === 1 ? "" : "s"}.</li>)
          : <li>No other strategy loses 20%+ on the same tested days.</li>}</ul>

        <b>7. Only I can answer</b>
        <ul className="ticks">
          <li>☐ Can I afford to lose {l.worst_tested_day_pct == null ? "a worst tested day" : usd(Math.abs(amount * l.worst_tested_day_pct / 100), false)}
            {l.worst_tested_day_delta_pct != null && l.worst_tested_day_delta_pct < l.worst_tested_day_pct && <> (up to {usd(Math.abs(amount * l.worst_tested_day_delta_pct / 100), false)} in Delta's terms)</>} on one day?</li>
          <li>☐ Do I already hold any strategy listed in 6?</li>
          <li>☐ Will I set Delta's stop-loss slider for this subscription? At ____ %.</li>
          <li>☐ Have I read what happens when the behaviour alarm changes, and will I check it again?</li>
        </ul>
        <span className="note">{l.note} Q-Helios never recommends a strategy. Full details: {location.origin}/app/#/check/{l.strategy_id}</span>
      </div>}
    </section>
  );
}
