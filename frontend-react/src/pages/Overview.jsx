import { pct, usd, when } from "../api.js";
import { Dm, Note, Tile, useApi } from "../components/ui.jsx";
import { useData } from "../App.jsx";
import { TourButton } from "../components/Tour.jsx";
import Icon from "../components/Icons.jsx";
import { HoverExpand } from "../components/HoverExpand.jsx";

const STEPS = [
  ["overview", "See the problem", "Above: what the 7-day numbers hid, from Delta's own published trades."],
  ["check/300", "Check one strategy", "How it would lose, near misses, the behaviour alarm, whether it falls with what you hold, and the most to put in for your limit."],
  ["my-delta", "Act on Delta's demo account", "Stop-loss and take-profit autopilot, an order guard that blocks orders past your limit, a hedge with options, stop health."],
  ["ai", "Is it right?", "Every model tested on trades it never saw, with the results that failed shown too."],
  ["delta", "What it gives Delta", "A risk label for every Marketplace card, a risk desk, and what stops would have saved on a real crash day."],
];

const ON_DELTA = [
  ["Place orders", "Stop-loss and take-profit autopilot by your own rules; or a stop you confirm", "my-delta"],
  ["Resize", "The most to put in for your $ limit; stops resized when your lots change", "check/300"],
  ["Hedge", "Buy options against open futures, only when the crash test is past your limit", "my-delta"],
  ["Block", "Order guard: an order that would take the account past your limit is refused", "my-delta"],
];

const FEATURES = [
  ["alarms", "alarm", "Behaviour alarm", "Each strategy against its own past: results that changed (statistical test), how it trades, and whether today's market is unlike the ones it traded in."],
  ["strategies", "bolt", "Crash test every strategy", "What a 5% or 10% move, a real bad day or a 1-in-100 day would cost, as a range; plus near misses."],
  ["strategies", "gauge", "VaR, ES and Greeks", "A year of real moves replayed on each strategy's recent trades: the 1-in-20 and 1-in-100 day losses."],
  ["portfolio", "wallet", "Your saved portfolios", "Save portfolios, crash-test them, see which strategies fall together, what they earned, and options that would have lost less."],
  ["builder", "compass", "Build a portfolio", "Your budget and loss limit in; the best risk vs. past-return trade-offs out (the efficient frontier). You pick."],
  ["subscribers", "users", "Subscribers", "Each subscriber's holdings, rules and report: the same check for everyone."],
  ["rules", "flag", "Rules and stops", "Alerts and stop-losses that fire on a crash-test loss or on near misses; a fired stop goes to Delta (demo) after you confirm."],
  ["marketplace", "layers", "Marketplace risk", "Money at risk across all strategies and the crowded pairs that fall together."],
  ["scenarios", "bolt", "Scenarios", "Fixed shocks, real days from the last year and sampled tail days, plus your own."],
  ["prices", "chart", "Prices and volatility", "The stored Delta prices and implied volatility the engines run on."],
  ["accuracy", "target", "Accuracy", "The engine re-run on Delta's real trades: how often the result lands inside our range."],
];

export default function Overview() {
  const { strategies, scenarios } = useData();
  const mkt = useApi("/marketplace/risk");
  const acc = useApi("/accuracy");
  const ev = useApi("/evidence");
  const m = mkt.data, a = acc.data;
  return (
    <section>
      <Stage ev={ev.data} />
      <div className="tiles">
        <Tile big={strategies.length || "–"} what={`Strategies tested against ${scenarios.length || "–"} ${scenarios.length === 1 ? "scenario" : "scenarios"}`}
          info={{ title: "Scenarios", body: <p>A scenario is a made-up or real market day: a fixed 5% or 10% move, one of the biggest real days of the last year, or a sampled 1-in-20 / 1-in-100 day. Every strategy's usual trades are replayed on each one.</p> }} />
        <Tile big={m ? usd(m.total_subscribed_usd, false) : "…"} what="Subscribed on the Marketplace" />
        <Tile big={m ? usd(m.total_money_at_risk_99_usd) : "…"} what="At risk if every strategy had its 1-in-100 day"
          info={{ title: "1-in-100 day", body: <p>The average loss on the worst 1 day in 100 of the last year's real price moves, applied to what subscribers have put in. It is a measured size of a bad day, not a forecast and not advice.</p> }} />
        <Tile big={a ? (a.available ? a.overall.in_range_pct + "%" : "not run") : "…"}
          what={a?.available ? `Real trades inside our range (target ${a.target_pct}%)` : "Accuracy check"}
          info={{ title: "Accuracy", body: <p>Each finished Delta trade is re-run with the real price move and compared with what Delta recorded. The share that lands inside our loss range is shown here, on trades the engine never saw while it learned.</p> }} />
      </div>
      <Evidence ev={ev.data} />
      <div className="section-title"><h3>See it in five steps</h3></div>
      <ol className="judge-path">
        {STEPS.map(([href, title, text], i) => (
          <li key={title}>
            <span className="num" aria-hidden="true">{i + 1}</span>
            <div><b>{title}</b><p className="note">{text}</p></div>
            {i > 0 && <a className="btn" href={"#/" + href}>Open<span className="sr-only">: {title}</span> <Icon name="arrow" size={16} /></a>}
          </li>
        ))}
      </ol>
      <div className="section-title"><h3>What it does on Delta</h3></div>
      <div className="card scroll">
        <table>
          <caption className="sr-only">Orders Q-Helios can place, resize, hedge or block on Delta's demo account</caption>
          <tbody>
            {ON_DELTA.map(([what, how, href]) => (
              <tr key={what}><th scope="row">{what}</th><td>{how}</td>
                <td className="r"><a href={"#/" + href}>Open<span className="sr-only">: {what}</span></a></td></tr>
            ))}
          </tbody>
        </table>
        <span className="note">Signed orders on Delta's demo (testnet) account through its real API; nothing reaches a real account.</span>
      </div>
      <div className="section-title"><h3>Every other tool</h3></div>
      <HoverExpand items={FEATURES.map(([page, icon, label]) => ({ label, icon, sublabel: "Open", href: "#/" + page }))} />
      <Note style={{ marginTop: 18 }}>Prices refresh every hour (Windows task "Q-Helios price refresh"); risk cards are re-scored after each refresh.</Note>
    </section>
  );
}

function Stage({ ev }) {
  const t = ev?.today?.filter(x => x.worst_scenario_loss_pct != null).sort((a, b) => a.worst_scenario_loss_pct - b.worst_scenario_loss_pct)[0];
  return (
    <div className="stage">
      <div>
        <h1><span>Crash&#8209;test it</span> <em>before you</em> <span className="loss">subscribe</span></h1>
        <p className="lead">For every Delta Exchange Algo Marketplace strategy: what a bad day would cost, how often the market came close
          while it was out, and whether strategies you hold would lose on the same day. Numbers only, never advice.</p>
        <div className="cta">
          <a className="btn primary" href="#/check">Check a strategy<Icon name="arrow" size={16} /></a>
          <TourButton big />
        </div>
      </div>
      <div className="duel" aria-label="The Marketplace card compared with the crash test">
        <span className="sticker">Same strategy, today</span>
        <div className="card says">
          <div className="name">{t ? t.strategy_name : "A strategy that looks fine"}: the card</div>
          <span className="fig num"><Dm>{t ? pct(t.returns_7d_pct, 2) : "+0.00%"}</Dm></span>
          <span className="note">{t ? `7-day return · drawdown ${t.drawdown_pct == null ? "no number" : t.drawdown_pct.toFixed(2) + "%"}` : "7-day return, drawdown 0%"}</span>
        </div>
        <div className="card tests">
          <div className="name">{t ? "Worst tested day: Q-Helios" : "The same strategy on a bad day: Q-Helios"}</div>
          <span className="fig num"><Dm>{t ? pct(t.worst_scenario_loss_pct, 1) : "no number"}</Dm></span>
          <span className="note">{t ? `1-in-100 day: ${pct(t.var_99_pct, 1)} · from ${usd(t.total_subscribed_usd, false)} subscribed` : "Loading real numbers from the crash test…"}</span>
        </div>
      </div>
    </div>
  );
}

function Evidence({ ev }) {
  if (!ev) return null;
  const worst = ev.per_strategy[0];
  return (
    <div className="card stack">
      <h3 style={{ margin: 0 }}>Why this matters: what the 7-day numbers hid</h3>
      <p className="note" style={{ margin: 0 }}>From Delta's own published trades, every day of every strategy's history.</p>
      <div className="tiles">
        <Tile big={`${ev.strategies_with_hidden_bad_week} of ${ev.strategies}`}
          what={`strategies showed a fine 7-day result (0% or better), then lost ${-ev.bad_week_pct}% or more the next week`} />
        <Tile big={ev.hidden_subscribers.toLocaleString()}
          what={`subscribers (${usd(ev.hidden_usd, false)}) are in those ${ev.strategies_with_hidden_bad_week} strategies today`} />
        <Tile big={`${ev.hidden_share_pct}%`}
          what={`of ${ev.looked_fine_days} days that looked fine were followed by such a week (${ev.hidden_bad_weeks} days)`} />
        {worst && <Tile big={pct(worst.worst_next_week_pct, 1)}
          what={`worst next week after a fine-looking one: ${worst.strategy_name}${worst.worst_next_week_day ? ", from " + when(worst.worst_next_week_day) : ""}`} />}
        <Tile big={usd(ev.today_usd, false)} what={`of ${ev.today_subscribers.toLocaleString()} subscribers is in strategies whose card shows 0% or better today`} />
      </div>
      {ev.today.length > 0 && <div className="scroll"><table><tbody>
        <tr><th>Today, the card shows…</th><th className="r">7-day return</th><th className="r">Drawdown</th>
          <th className="r">Q-Helios: worst tested day</th><th className="r">1-in-100 day</th><th className="r">Subscribed</th></tr>
        {ev.today.map(t => <tr key={t.strategy_id}>
          <td><a href={`#/check/${t.strategy_id}`}>{t.strategy_name}</a></td>
          <td className="r num">{pct(t.returns_7d_pct, 2)}</td><td className="r num">{t.drawdown_pct == null ? "–" : t.drawdown_pct.toFixed(2) + "%"}</td>
          <td className="r num">{pct(t.worst_scenario_loss_pct, 1)}</td><td className="r num">{pct(t.var_99_pct, 1)}</td>
          <td className="r num">{usd(t.total_subscribed_usd, false)}</td></tr>)}
      </tbody></table></div>}
      <details><summary className="note">How this was counted</summary><p className="note">{ev.method}</p></details>
    </div>
  );
}
