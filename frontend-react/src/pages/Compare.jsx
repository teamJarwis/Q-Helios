import { useState } from "react";
import { pct, usd } from "../api.js";
import { Badge, ErrorBox, Note, useApi, Select } from "../components/ui.jsx";

const ALARM = { changed: "critical", watch: "serious", normal: "good" };

export default function Compare({ arg }) {
  const list = useApi("/strategies");
  const [ids, setIds] = useState(() => (arg || "").split(",").map(Number).filter(Boolean).slice(0, 4));
  const go = next => { setIds(next); location.hash = next.length ? `#/compare/${next.join(",")}` : "#/compare"; };
  const ready = ids.length >= 2;
  const r = useApi(ready ? `/compare?ids=${ids.join(",")}` : null);
  const d = r.data;
  const name = id => (list.data || []).find(s => s.id === id)?.name || `#${id}`;
  const rows = d ? [
    ["Coin", i => i.label.coin],
    ["Card: 7-day return", i => pct(i.label.card_returns_7d_pct, 2)],
    ["Card: drawdown", i => i.label.card_drawdown_pct == null ? "no number" : `${i.label.card_drawdown_pct.toFixed(2)}%`],
    ["Worst tested day ($1,000 stake)", i => <>{pct(i.label.worst_tested_day_pct)}<div className="note">{i.label.worst_tested_day}</div></>],
    ["1-in-100 day", i => pct(i.label.one_in_100_day_pct)],
    ["Same, in Delta's terms (% put in)", i => pct(i.label.worst_tested_day_delta_pct) + " / " + pct(i.label.one_in_100_day_delta_pct)],
    ["Can lose everything", i => i.label.can_lose_everything == null ? "no number" : i.label.can_lose_everything ? "yes" : "no"],
    ["Near misses (10% moves while out)", i => i.label.near_misses ?? "no number"],
    ["Fine week, then a bad week", i => i.label.hidden_bad_weeks == null ? "no number" : `${i.label.hidden_bad_weeks} of ${i.label.looked_fine_days} days`],
    ["Past return per 30 days", i => <>{pct(i.past_return_30d_pct, 2)}<div className="note">{i.past_trades_90d} trades in 90 days</div></>],
    ["Behaviour alarm", i => <Badge kind={ALARM[i.label.behaviour_alarm] || ""}>{i.label.behaviour_alarm || "no number"}</Badge>],
    ["Subscribed on Delta", i => i.label.subscribed_usd == null ? "–" : `${usd(i.label.subscribed_usd, false)} · ${i.label.subscribers} people`],
    ["In one line", i => <span className="note">{i.label.summary}</span>],
  ] : [];
  return (
    <section>
      <h2>Compare strategies</h2>
      <p className="lead">Pick 2 to 4 strategies to see side by side. Nothing here says which to pick.</p>
      <div className="controls">
        {[0, 1, 2, 3].map(k => <label key={k} className="row note">{k < 2 ? `Strategy ${k + 1}` : `Strategy ${k + 1} (optional)`}
          <Select value={ids[k] || ""} onChange={e => {
            const v = +e.target.value, next = [...ids]; if (v) next[k] = v; else next.splice(k, 1);
            go([...new Set(next.filter(Boolean))].slice(0, 4));
          }} disabled={k > ids.length}>
            <option value="">–</option>
            {(list.data || []).map(s => <option key={s.id} value={s.id} disabled={ids.includes(s.id) && ids[k] !== s.id}>{s.name}</option>)}
          </Select></label>)}
      </div>
      {!ready && <Note>Choose at least two strategies.</Note>}
      {r.error && <ErrorBox error={r.error} />}
      {ready && r.loading && !d && <div className="skeleton" style={{ minHeight: 240 }} />}
      {d && <div className="stack">
        <div className="card scroll"><table><tbody>
          <tr><th></th>{d.items.map(i => <th key={i.label.strategy_id}><a href={`#/check/${i.label.strategy_id}`}>{i.label.strategy_name}</a></th>)}</tr>
          {rows.map(([what, f]) => <tr key={what}><td className="note">{what}</td>{d.items.map(i => <td key={i.label.strategy_id} className="num">{f(i)}</td>)}</tr>)}
        </tbody></table></div>
        <div className="card stack"><b>Do they lose on the same days?</b>
          <div className="scroll"><table><tbody>
            <tr><th>Pair</th><th className="r">Days both lose 20%+</th><th>Worst day for both</th><th className="r">$1,000 in each</th></tr>
            {d.pairs.map(p => <tr key={p.a_id + "-" + p.b_id}><td>{name(p.a_id)} + {name(p.b_id)}</td>
              <td className="r num">{p.both_lose_20_scenarios}</td><td>{p.worst_together_scenario || "never both lose"}</td>
              <td className="r num">{p.worst_together_usd == null ? "–" : usd(p.worst_together_usd)}</td></tr>)}
          </tbody></table></div>
          <span className="note">{d.pairs[0]?.note}</span></div>
        <Note>{d.note}</Note>
      </div>}
    </section>
  );
}
