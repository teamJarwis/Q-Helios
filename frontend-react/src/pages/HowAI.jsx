import { useEffect, useState } from "react";
import { api, pct } from "../api.js";
import { Badge, Note, useApi, InShort } from "../components/ui.jsx";
import { useData } from "../App.jsx";

function Verdict({ kind, children }) {
  return <Badge kind={kind}>{children}</Badge>;
}

export default function HowAI() {
  const { strategies } = useData();
  const accuracy = useApi("/accuracy");
  const drift = useApi("/drift");
  const status = useApi("/explain/status");
  const rm = useApi("/explain/risk-model");
  const bt = useApi("/evidence/backtest");
  const mt = useApi("/explain/market-type");
  const op = useApi("/explain/option-premium");
  const [knn, setKnn] = useState(null);
  const [how, setHow] = useState(false);
  useEffect(() => {
    if (!strategies.length) return;
    let alive = true;
    Promise.all(strategies.map(s => api(`/strategies/${s.id}/drift`).catch(() => null)))
      .then(all => alive && setKnn(all.filter(d => d?.conditions?.model_usable).length));
    return () => { alive = false; };
  }, [strategies]);

  const n = strategies.length;
  const futures = strategies.filter(s => s.instrument_type === "futures");
  const sides = futures.filter(s => s.model_side);
  const sideAcc = sides.map(s => s.model_side_accuracy_pct).filter(x => x != null).sort((a, b) => a - b);
  const sized = strategies.filter(s => s.model_size_error_pct != null);
  const sizeErr = sized.map(s => s.model_size_error_pct).sort((a, b) => a - b);
  const median = xs => xs.length ? xs[Math.floor((xs.length - 1) / 2)] : null;
  const sizeByModel = strategies.filter(s => s.model_size_method === "model").length;
  const sizeByLast = strategies.filter(s => s.model_size_method === "last trade").length;
  const a = accuracy.data?.overall;
  const h = drift.data?.alarm_history;

  return (
    <section>
      <h2>How the AI works</h2>
      <p className="lead">A few models, each with one job, each tested on trades it never saw. Failures are shown too.
        None of them can place an order or recommend anything.</p>
      {accuracy.data?.available && <InShort>The crash engine's predicted range held Delta's real result in
        <b> {accuracy.data.overall.in_range_pct}%</b> of {accuracy.data.overall.trades} trades it never saw (target {accuracy.data.target_pct}%),
        direction right {accuracy.data.overall.direction_right_pct}%. The position model is used only where it beats simple guesses
        ({sides.length} of {futures.length} futures strategies). Our early-warning ideas did not beat chance, and we say so below.</InShort>}

      <div className="card">
        <button type="button" className="btn small" aria-expanded={how} onClick={() => setHow(!how)} style={{ marginBottom: 10 }}>
          {how ? "Hide how each was tested" : "Show how each was tested"}</button>
        <div className="scroll"><table className={"ai-table" + (how ? "" : " brief")}><tbody>
        <tr><th>Job</th><th>Model</th><th>What it does and how it was tested</th><th>Measured (live)</th><th>Verdict</th></tr>
        <tr><td><b>Measure</b></td><td>Crash-test engine (Black–Scholes + real trades)</td>
          <td className="note">Replays a strategy's own trades through a price move. Checked by re-running every finished trade with
            the real move and comparing with Delta's result.</td>
          <td className="num">{a ? <>{a.in_range_pct}% of {a.trades} unseen trades inside its range · direction right {a.direction_right_pct}% · typical miss {a.median_error_pts} pt</> : "–"}</td>
          <td><Verdict kind="good">Works (target 80%)</Verdict></td></tr>
        <tr><td><b>Measure</b></td><td>Back-test: did the 1-in-100 day warning come before a bad week?</td>
          <td className="note">On every day a card looked fine, Q-Helios' 1-in-100 day loss from only what was known that day. Warning =
            10% or worse. Does a week losing 5%+ follow more often? Settings fixed before the first run.</td>
          <td className="num">{bt.data ? <>bad week after a warning {bt.data.qh_bad_after_warning_pct}% vs {bt.data.qh_bad_without_warning_pct}% without
            ({bt.data.scored_days} days) · the card's own drawdown warning: {bt.data.card_bad_after_warning_pct}% vs {bt.data.card_bad_without_warning_pct}%</> : bt.error ? "–" : "…"}</td>
          <td>{bt.data && (bt.data.works ? <Verdict kind="good">Warns before bad weeks</Verdict>
            : <Verdict kind="critical">No: it sizes a bad day, not when a losing week starts</Verdict>)}</td></tr>
        <tr><td><b>Explain</b></td><td>Trade explainer (rules)</td>
          <td className="note">For each trade: does the real price move explain Delta's result? Decided from the numbers, not by AI.</td>
          <td className="note">See "Why each trade" on any strategy</td>
          <td><Verdict kind="good">Works</Verdict></td></tr>
        <tr><td><b>Explain</b></td><td>Local language model ({status.data?.model || "llama3.2"}, on this computer)</td>
          <td className="note">Rewords Q-Helios' facts into plain sentences. Each sentence is checked against its own fact: same
            numbers, none added or dropped, same direction, "not" kept, no advice words. Fails twice → Q-Helios' own wording.</td>
          <td className="note">{status.data ? (status.data.running && status.data.has_model ? "Running" : "Not running: rules' wording shown") : "–"}</td>
          <td><Verdict kind="good">Works, can only reword</Verdict></td></tr>
        <tr><td><b>Predict</b></td><td>XGBoost position model (long / short)</td>
          <td className="note">Guesses the side of a futures strategy's next trade from the market before it. Used only if it beat
            "same as last", "most common side" and "opposite of last" on its newer 30% of trades.</td>
          <td className="num">beats all 3 rules for {sides.length} of {futures.length} futures strategies
            {sideAcc.length > 0 && <> · right {sideAcc[0]}–{sideAcc[sideAcc.length - 1]}% on unseen trades</>}
            <div className="note">Options strategies ({n - futures.length}) have no long/short side to guess.</div></td>
          <td><Verdict kind="good">Works where it applies</Verdict></td></tr>
        <tr><td><b>Predict</b></td><td>Size forecast (XGBoost vs simple rules)</td>
          <td className="note">Sizes follow subscriber money and drift slowly. For each strategy three methods compete on its newer
            trades (XGBoost, "same as last trade", usual size) and the most accurate one is used.</td>
          <td className="num">typical miss {median(sizeErr) ?? "–"}% · winner: last trade {sizeByLast}, XGBoost {sizeByModel}
            {n - sized.length > 0 && <>, too few trades {n - sized.length}</>}</td>
          <td><Verdict kind="good">Works (a simple rule usually wins)</Verdict></td></tr>
        <tr><td><b>Detect</b></td><td>Behaviour alarm (Mann–Whitney test + CUSUM)</td>
          <td className="note">Compares a strategy's last 10 results with its own past, and dates when a slide began.</td>
          <td className="num">{h ? <>next 5 trades after an alarm {pct(h.next_avg_when_alarm, 2)} vs {pct(h.next_avg_otherwise, 2)} without ({h.alarms} alarms){h.luck_p != null && <> · luck gives that gap {Math.round(h.luck_p * 100)}% of the time</>}</> : "–"}</td>
          <td><Verdict kind="warning">Right direction, not proven</Verdict></td></tr>
        <tr><td><b>Detect</b></td><td>Learned risk model (XGBoost, all strategies pooled)</td>
          <td className="note">Learns which mix of 11 signals (recent results, their spread, holding time, the market) came before a
            losing stretch. Trained on older moments, scored on the newest 30% only; settings fixed before the first run.</td>
          <td className="num">{rm.data?.available ? <>accuracy (Brier) {rm.data.model_brier} vs {rm.data.baseline_brier} for the
            strategy's own loss rate · its {rm.data.alarms} strongest warnings: next 5 trades lost {rm.data.lost_pct_when_alarm}% of the
            time vs {rm.data.lost_pct_otherwise}% (luck: {(rm.data.luck_p * 100).toFixed(2)}%)</> : rm.error ? "–" : "…"}</td>
          <td>{rm.data?.available && (rm.data.usable ? <Verdict kind="good">Beats the simple rule</Verdict>
            : <Verdict kind="warning">Not usable yet: strong warnings promising, too few to trust</Verdict>)}</td></tr>
        <tr><td><b>Detect</b></td><td>Market-type test (trending/choppy × volatile/calm)</td>
          <td className="note">Aimed at losing streaks: a strategy's loss rate in each kind of market, learned on its older 70% of trades
            and scored on the newer 30% against its usual loss rate. Settings fixed before the first run.</td>
          <td className="num">{mt.data ? <>accuracy (Brier) {mt.data.model_brier} vs {mt.data.baseline_brier} for the usual loss rate
            · random market labels do as well {mt.data.luck_p != null ? Math.round(mt.data.luck_p * 100) + "%" : "–"} of the time</> : mt.error ? "–" : "…"}</td>
          <td>{mt.data && (mt.data.works ? <Verdict kind="good">Beats the usual loss rate</Verdict>
            : <Verdict kind="critical">No: market type doesn't predict its next loss</Verdict>)}</td></tr>
        <tr><td><b>Detect</b></td><td>Test 5: was the option seller paid enough? (IV vs real volatility)</td>
          <td className="note">Textbook idea: a trade that sells options should lose more often when the volatility it sold is below
            the market's real volatility of the last 24 h. Rules written down and timestamped before the first run; must pass at
            p &lt; 0.01 because it is the fifth try.</td>
          <td className="num">{op.data ? (op.data.has_enough_data ? <>{op.data.trades} short-option trades · lost {op.data.lost_pct_warned}% after
            a warning vs {op.data.lost_pct_otherwise}% without · luck p {op.data.luck_p}</> : "not enough trades") : op.error ? "–" : "…"}</td>
          <td>{op.data && (op.data.passes ? <Verdict kind="good">Passes</Verdict>
            : <Verdict kind="critical">{op.data.gap_pts != null && op.data.gap_pts <= 0 ? "No: warned trades lost less often, not more" : "No: not better than luck"}</Verdict>)}</td></tr>
        <tr><td><b>Detect</b></td><td>Similar-markets model (k nearest neighbours)</td>
          <td className="note">Finds the 15 past trades opened in markets most like today's. Used only if it beat the strategy's usual
            loss rate on its newer 30% (Brier score).</td>
          <td className="num">{knn == null ? "…" : `usable for ${knn} of ${n} strategies`}</td>
          <td><Verdict kind="warning">Used only where it wins</Verdict></td></tr>
      </tbody></table></div></div>

      <h3 style={{ marginTop: 18 }}>Guardrails: what happens when the AI is wrong</h3>
      <div className="card"><ul className="stack" style={{ margin: 0, paddingLeft: 20 }}>
        <li><b>No invented numbers.</b> Every loss comes from the engines; missing data gives "no number", never a guess. Every sentence
          the language model writes is checked number by number against its fact.</li>
        <li><b>A model is used only after a fair test.</b> Position and similar-market models are tested on newer trades they didn't
          learn from, against simple rules; if they lose, the simple rule (or nothing) is used, and the page says so.</li>
        <li><b>Settings fixed before looking.</b> The alarm's thresholds (5% significance, last 10 trades, at least 20 before) were set
          before its results were seen and are not tuned to look better; the luck test is shown even when it disappoints.</li>
        <li><b>A human decides.</b> Q-Helios never writes a rule or recommends a strategy. It acts on Delta only as you set it: a stop you
          confirm (preview, tick box, click; re-checked against Delta at that moment), or the stop-loss / take-profit autopilot you switched
          on, which follows your own rules. A stop past the liquidation price or already passed by the price is never sent. Demo account only;
          real accounts only by script, after typing YES.</li>
        <li><b>Everything is visible.</b> Each explanation shows the facts it was given, the checks and any sentence that was refused.</li>
      </ul></div>
      <Note style={{ marginTop: 10 }}>Numbers on this page are read live from the API: accuracy from the last accuracy check, models from
        the last hourly run, the alarm and its luck test worked out now.</Note>
    </section>
  );
}
