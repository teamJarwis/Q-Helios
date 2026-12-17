import { pct, usd } from "../api.js";
import { BarChart } from "../components/charts.jsx";
import { Badge, Loaded, Note, Tile, useApi, InShort } from "../components/ui.jsx";

export default function Marketplace() {
  const res = useApi("/marketplace/risk");
  return (
    <section>
      <h2>Marketplace</h2>
      <p className="lead">Risk across every strategy, weighted by the money Delta's subscribers have put in.</p>
      <Loaded result={res} skeletons={2}>{m => {
        const byMoney = m.by_strategy.filter(s => s.money_at_risk_99_usd != null);
        return <>
          <InShort>Subscribers have <b>{usd(m.total_subscribed_usd, false)}</b> in these strategies; about
            <b> {usd(-m.total_money_at_risk_99_usd, false)}</b> would be lost if each had its 1-in-100 day.</InShort>
          <div className="tiles">
            <Tile big={usd(m.total_subscribed_usd, false)} what={`Subscribed across ${m.strategies} strategies`} />
            <Tile big={usd(m.total_money_at_risk_99_usd)} what="At risk if every strategy had its 1-in-100 day" />
            <Tile big={usd(m.worst_scenarios[0]?.marketplace_pnl_usd)} what={`Costliest scenario: ${m.worst_scenarios[0]?.scenario_name || "–"}`} />
            <Tile big={m.crowded_pairs_total} what="Pairs of strategies that lose 20%+ on the same day" />
          </div>
          <div className="stack">
            <div className="card"><h3>Subscribers' money at risk on a 1-in-100 day</h3>
              <BarChart items={byMoney} label={s => s.strategy_name} value={s => s.money_at_risk_99_usd} fmt={v => usd(v)}
                tip={s => `${s.strategy_name}\nSubscribed: ${usd(s.total_subscribed_usd, false)}\nVaR 99%: ${pct(s.var_99_pct)}\nAt risk: ${usd(s.money_at_risk_99_usd)}`} /></div>
            <div className="card"><h3>Scenarios that would cost the Marketplace most</h3>
              <BarChart items={m.worst_scenarios} label={s => s.scenario_name} value={s => s.marketplace_pnl_usd} fmt={v => usd(v)}
                tip={s => `${s.scenario_name}\n${usd(s.marketplace_pnl_usd)} for all subscribers\n${s.strategies_losing} strategies lose`} /></div>
            <div className="card"><h3>Crowded fall-together</h3>
              {m.crowded_pairs.length ? m.crowded_pairs.map((p, i) => (
                <div key={i} className="row" style={{ padding: "8px 0", borderBottom: "1px solid var(--line)", flexWrap: "nowrap", alignItems: "flex-start" }}>
                  <Badge kind="serious">{usd(p.together_usd)}</Badge><span>{p.message}</span></div>)) : <Note>None.</Note>}
              {m.crowded_pairs_total > m.crowded_pairs.length && <Note style={{ marginTop: 6 }}>Showing the {m.crowded_pairs.length} costliest of {m.crowded_pairs_total}.</Note>}
            </div>
          </div>
          <p className="note">{m.caveat}</p>
        </>;
      }}</Loaded>
    </section>
  );
}
