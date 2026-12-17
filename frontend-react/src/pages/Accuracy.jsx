import { useState } from "react";
import { whenFull } from "../api.js";
import { AccuracyBars, TradeChart } from "../components/charts.jsx";
import { Empty, Loaded, Tile, useApi, Select, InShort } from "../components/ui.jsx";
import Icon from "../components/Icons.jsx";

export default function Accuracy() {
  const res = useApi("/accuracy");
  return (
    <section>
      <h2>How accurate is the engine?</h2>
      <p className="lead">Every finished trade re-run with the real price move and compared with Delta's published result, on trades the
        engine never learned from.</p>
      <Loaded result={res} skeletons={2}>{r => {
        if (!r.available) return <Empty>{r.explanation}</Empty>;
        const o = r.overall, target = r.target_pct;
        const vs = v => v == null ? "" : v >= target ? ` · meets the ${target}% target` : ` · below the ${target}% target`;
        const list = [...r.strategies].sort((a, b) => (b.in_range_pct ?? -1) - (a.in_range_pct ?? -1));
        return <>
          <InShort>Delta's real result landed inside our predicted range in <b>{o.in_range_pct}%</b> of {o.trades} trades
            (target {target}%), and we called gain or loss right <b>{o.direction_right_pct}%</b> of the time.</InShort>
          <div className="tiles">
            <Tile big={o.in_range_pct + "%"} what={"Delta's real result inside our range" + vs(o.in_range_pct)} />
            <Tile big={(o.in_calibrated_pct ?? "–") + "%"} what={`Inside the calibrated range (about ${o.calibrated_width_pts} pts wide)${vs(o.in_calibrated_pct)}`} />
            <Tile big={o.direction_right_pct + "%"} what="Gain or loss called right" />
            <Tile big={o.median_error_pts + " pts"} what={`Typical miss, on ${o.trades} unseen trades`} />
          </div>
          <div className="card"><h3>Inside our range, by strategy</h3>
            <div className="legend"><span><i style={{ background: "var(--accent)" }} />Share of unseen trades inside our range</span>
              <span><i className="whisker" style={{ background: "none", borderTop: "2px dashed var(--text)" }} />Target: {target}% (8 in 10)</span></div>
            <AccuracyBars list={list} target={target} /></div>
          <Trades names={list.map(a => a.strategy)} />
          <p className="note">{r.explanation} Trades held 4 hours or more: {r.longer_trades.in_range_pct}% inside ({r.longer_trades.trades} trades).
            Checked {whenFull(r.checked_at)}. To refresh: <code>python -m app.evaluation.check_accuracy</code></p>
        </>;
      }}</Loaded>
    </section>
  );
}

function Trades({ names }) {
  const [strategy, setStrategy] = useState(names[0]), [n, setN] = useState(40);
  const res = useApi(`/accuracy/trades?strategy=${encodeURIComponent(strategy)}&limit=${n}`);
  return (
    <div className="card" style={{ marginTop: 14 }}><h3>Trade by trade</h3>
      <div className="row" style={{ marginBottom: 6 }}>
        <label className="row note">Strategy <Select value={strategy} onChange={e => setStrategy(e.target.value)}>{names.map(s => <option key={s}>{s}</option>)}</Select></label>
        <label className="row note">Show <Select value={n} onChange={e => setN(+e.target.value)}>{[20, 40, 100].map(v => <option key={v}>{v}</option>)}</Select> newest</label>
      </div>
      <div className="legend"><span><i className="whisker" />Our range</span><span><i className="band" />Calibrated range</span>
        <span><i className="dot-in" />Delta's result: inside</span><span><i className="dot-out"><Icon name="close" size={12} /></i>Delta's result: outside</span></div>
      <Loaded result={res}>{t => <>
        <div className="note">{t.filter(x => x.inside_range).length} of these {t.length} trades inside our range.</div>
        <TradeChart trades={t} /></>}</Loaded>
    </div>
  );
}
