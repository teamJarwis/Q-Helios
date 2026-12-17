import { day, pct, when } from "../api.js";
import { ResultsChart } from "../components/charts.jsx";
import { Badge, Empty, Loaded, Note, Tile, useApi, InShort } from "../components/ui.jsx";
import { go } from "../App.jsx";

const LOOK = {
  changed: ["critical", "Behaviour changed"], watch: ["warning", "Watch"],
  normal: ["good", "Usual self"], "no number": ["", "No number"],
};
const MARKET = { watch: ["warning", "Unfamiliar market"], normal: ["good", "Familiar market"], "no number": ["", "No number"] };
export function DriftBadge({ status, market = false }) {
  const [kind, word] = (market ? MARKET : LOOK)[status] || LOOK["no number"];
  return <Badge kind={kind}>{word}</Badge>;
}

export function DriftPanel({ strategyId, compact = false }) {
  const r = useApi(`/strategies/${strategyId}/drift`);
  return <Loaded result={r}>{d => {
    const res = d.results, c = d.conditions;
    return (
      <div className="stack">
        <div className="row"><DriftBadge status={d.status} /><b>{d.headline}</b></div>
        {res.has_enough_data && <div className="tiles">
          <Tile big={pct(res.recent_avg_pct, 2)} what={`Average of its last ${res.recent_trades} trades`} />
          <Tile big={pct(res.baseline_avg_pct, 2)} what={`Average of its ${res.baseline_trades} trades before`} />
          <Tile big={`${res.recent_win_pct?.toFixed(0)}% vs ${res.baseline_win_pct?.toFixed(0)}%`} what="Trades won: recent vs before" />
          <Tile big={res.p_value == null ? "–" : res.p_value < 0.001 ? "< 0.001" : res.p_value.toFixed(3)} what="Chance of a drop this big with nothing changed (p)" />
        </div>}
        <div className="card"><h3>1 · Its results</h3>
          <ResultsChart trades={d.trades} recent={d.recent_trades} beforeAvg={res.baseline_avg_pct} recentAvg={res.recent_avg_pct} />
          <p className="note">{res.text}</p></div>
        {!compact && <div className="card"><h3>2 · How it trades</h3>
          {d.behaviour.length ? <div className="scroll"><table><tbody>
            <tr><th>What</th><th className="r">Recently</th><th className="r">Before</th><th>Verdict</th></tr>
            {d.behaviour.map(b => <tr key={b.what}><td>{b.what}</td>
              <td className="r num">{b.recent.toLocaleString("en-US", { maximumFractionDigits: 1 })} {b.unit}</td>
              <td className="r num">{b.before.toLocaleString("en-US", { maximumFractionDigits: 1 })} {b.unit}</td>
              <td>{!b.counts ? <span className="note">information only</span> : b.changed ? <Badge kind="warning">Changed</Badge> : <span className="note">no clear change</span>}
                <span className="note"> (p {b.p_value < 0.001 ? "< 0.001" : "= " + b.p_value.toFixed(3)})</span></td></tr>)}
          </tbody></table></div> : <Empty>Not enough trades to compare.</Empty>}
          <Note>Each check must pass a stricter bar (5% ÷ the number of checks) so several tests at once don't raise false alarms.
            Size follows the money subscribed, so it never raises the alarm.</Note></div>}
        <div className="card"><h3>{compact ? "2" : "3"} · Today's market vs the markets it traded in <DriftBadge status={c.status} market /></h3>
          <p className="note">{c.text}</p>
          {!compact && c.similar_trades.length > 0 && <details><summary>The {c.similar_trades.length} past trades opened in the most similar markets</summary>
            <div className="scroll"><table><tbody>
              <tr><th>Opened</th><th className="r">Result</th><th className="r">Hourly swings</th><th className="r">24 h move</th><th className="r">7-day move</th></tr>
              {c.similar_trades.map((n, i) => <tr key={i}><td>{day(n.opened_at)}</td><td className="r num">{pct(n.roi_pct, 2)}</td>
                <td className="r num">{n.vol_24h.toFixed(2)}%</td><td className="r num">{pct(n.ret_24h)}</td><td className="r num">{pct(n.ret_7d)}</td></tr>)}
            </tbody></table></div></details>}</div>
        {!compact && <div className="card"><h3>4 · Does the alarm work? (checked on its own past)</h3>
          <p className="note">{d.alarm_history.text}</p></div>}
        <Note>{d.explanation}</Note>
      </div>
    );
  }}</Loaded>;
}

export default function Alarms() {
  const r = useApi("/drift");
  return (
    <section>
      <h2>Is it acting differently?</h2>
      <p className="lead">Each strategy compared only with its own past (a statistical test, not a feeling). Click a row for details.</p>
      <Loaded result={r} skeletons={2}>{d => <>
        <InShort>{(() => { const n = k => d.strategies.filter(s => s.status === k).length;
          return <><b>{n("changed")}</b> of {d.strategies.length} strategies have changed from their own past, <b>{n("watch")}</b> are worth
            watching, {n("normal")} act as usual.</>; })()}</InShort>
        <div className="tiles">
          <Tile big={d.counts.changed} what="Results changed (statistically)" />
          <Tile big={d.counts.watch} what="Worth watching" />
          <Tile big={d.counts.normal} what="Acting like usual" />
          <Tile big={d.alarm_history.alarms ? `${pct(d.alarm_history.next_avg_when_alarm, 2)} vs ${pct(d.alarm_history.next_avg_otherwise, 2)}` : "–"}
            what="Next 5 trades after a past alarm vs without one (average)" />
          <Tile big={d.alarm_history.luck_p == null ? "–" : `${Math.round(d.alarm_history.luck_p * 100)}%`}
            what={d.alarm_history.luck_p == null ? "Luck test: not enough alarms"
              : d.alarm_history.luck_p < 0.05 ? "Luck test: a gap this big by chance (unlikely to be luck)"
              : "Luck test: a gap this big by chance (not yet proven better than luck)"} />
        </div>
        <div className="card"><div className="scroll"><table><tbody>
          <tr><th>Strategy</th><th>Alarm</th><th>What it found</th><th className="r">Recent avg</th><th className="r">Before</th></tr>
          {d.strategies.map(s => <tr key={s.strategy_id} style={{ cursor: "pointer" }} onClick={() => go(`strategies/${s.strategy_id}/alarm`)}>
            <td><a href={`#/strategies/${s.strategy_id}/alarm`}>{s.strategy_name}</a> <span className="chip blue">{s.coin}</span></td>
            <td><DriftBadge status={s.status} /></td><td className="note">{s.headline}</td>
            <td className="r num">{pct(s.recent_avg_pct, 2)}</td><td className="r num">{pct(s.baseline_avg_pct, 2)}</td></tr>)}
        </tbody></table></div></div>
        <Note style={{ marginTop: 10 }}>{d.alarm_history.text} {d.explanation}</Note>
      </>}</Loaded>
    </section>
  );
}
