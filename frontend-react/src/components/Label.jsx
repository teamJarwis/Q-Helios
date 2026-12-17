<<<<<<< HEAD
import { pct, usd, when } from "../api.js";
import { Badge, ErrorBox, useApi } from "./ui.jsx";

const ALARM = { changed: ["critical", "Changed"], watch: ["warning", "Watch"], normal: ["good", "Usual self"] };

export function RiskLabel({ label: l, compact = false }) {
  const row = (k, v, strong) => <div className="label-row"><span>{k}</span><b className={"num" + (strong ? " loss" : "")}>{v}</b></div>;
  return (
    <div className="risk-label card">
      <div className="label-head">
        <div><b>{l.strategy_name}</b><div className="note">{l.coin} · Q-Helios risk label</div></div>
        {l.can_lose_everything && <Badge kind="critical">Can lose everything on a tested day</Badge>}
      </div>
      {l.summary && <p className="label-summary">{l.summary}</p>}
      <div className="label-split">
        <div><div className="note">The card shows</div>
          {row("7-day return", pct(l.card_returns_7d_pct, 2))}
          {row("Drawdown", l.card_drawdown_pct == null ? "no number" : l.card_drawdown_pct.toFixed(2) + "%")}</div>
        <div><div className="note">Q-Helios measured</div>
          {row("Worst tested day", pct(l.worst_tested_day_delta_pct ?? l.worst_tested_day_pct, 1), true)}
          {row("1-in-100 day", pct(l.one_in_100_day_delta_pct ?? l.one_in_100_day_pct, 1), true)}
          {row("Fine week, then −5%+ week", l.hidden_bad_weeks == null ? "no number" : `${l.hidden_bad_weeks} of ${l.looked_fine_days} days`)}</div>
      </div>
      {!compact && <>
        {l.worst_tested_day && <div className="note">Worst tested day: {l.worst_tested_day}.
          {l.near_misses != null && ` The market moved 10%+ against it ${l.near_misses} time(s) in 30 days while it had nothing open.`}</div>}
        {l.falls_together_with.length > 0 && <div className="note">Falls together with: {l.falls_together_with.map(t =>
          `${t.strategy_name} (${t.shared_scenarios} shared bad days)`).join(", ")}.</div>}
        {l.behaviour_alarm && <div className="row"><Badge kind={ALARM[l.behaviour_alarm]?.[0] || ""}>{ALARM[l.behaviour_alarm]?.[1] || l.behaviour_alarm}</Badge>
          <span className="note">{l.behaviour_headline}</span></div>}
      </>}
      <div className="note label-foot">{l.subscribers != null && `${l.subscribers} subscribers · ${usd(l.subscribed_usd, false)} · `}
        as of {when(l.as_of)} · facts, not advice · {l.stake_factor != null
          ? `losses are % of the money put in on Delta (margin learned from its published trades; on a $1,000 stake: worst day ${pct(l.worst_tested_day_pct, 1)}, 1-in-100 ${pct(l.one_in_100_day_pct, 1)})`
          : "% of a $1,000 stake"}</div>
    </div>
  );
}

export function EmbedLabel({ id }) {
  const res = useApi(`/label/strategies/${id}`);
  return <div className="embed">{res.error ? <ErrorBox error={res.error} /> : res.data ? <RiskLabel label={res.data} /> : <div className="skeleton" />}</div>;
}
=======
import { pct, usd, when } from "../api.js";
import { Badge, ErrorBox, useApi } from "./ui.jsx";

const ALARM = { changed: ["critical", "Changed"], watch: ["warning", "Watch"], normal: ["good", "Usual self"] };

export function RiskLabel({ label: l, compact = false }) {
  const row = (k, v, strong) => <div className="label-row"><span>{k}</span><b className={"num" + (strong ? " loss" : "")}>{v}</b></div>;
  return (
    <div className="risk-label card">
      <div className="label-head">
        <div><b>{l.strategy_name}</b><div className="note">{l.coin} · Q-Helios risk label</div></div>
        {l.can_lose_everything && <Badge kind="critical">Can lose everything on a tested day</Badge>}
      </div>
      {l.summary && <p className="label-summary">{l.summary}</p>}
      <div className="label-split">
        <div><div className="note">The card shows</div>
          {row("7-day return", pct(l.card_returns_7d_pct, 2))}
          {row("Drawdown", l.card_drawdown_pct == null ? "no number" : l.card_drawdown_pct.toFixed(2) + "%")}</div>
        <div><div className="note">Q-Helios measured</div>
          {row("Worst tested day", pct(l.worst_tested_day_delta_pct ?? l.worst_tested_day_pct, 1), true)}
          {row("1-in-100 day", pct(l.one_in_100_day_delta_pct ?? l.one_in_100_day_pct, 1), true)}
          {row("Fine week, then −5%+ week", l.hidden_bad_weeks == null ? "no number" : `${l.hidden_bad_weeks} of ${l.looked_fine_days} days`)}</div>
      </div>
      {!compact && <>
        {l.worst_tested_day && <div className="note">Worst tested day: {l.worst_tested_day}.
          {l.near_misses != null && ` The market moved 10%+ against it ${l.near_misses} time(s) in 30 days while it had nothing open.`}</div>}
        {l.falls_together_with.length > 0 && <div className="note">Falls together with: {l.falls_together_with.map(t =>
          `${t.strategy_name} (${t.shared_scenarios} shared bad days)`).join(", ")}.</div>}
        {l.behaviour_alarm && <div className="row"><Badge kind={ALARM[l.behaviour_alarm]?.[0] || ""}>{ALARM[l.behaviour_alarm]?.[1] || l.behaviour_alarm}</Badge>
          <span className="note">{l.behaviour_headline}</span></div>}
      </>}
      <div className="note label-foot">{l.subscribers != null && `${l.subscribers} subscribers · ${usd(l.subscribed_usd, false)} · `}
        as of {when(l.as_of)} · facts, not advice · {l.stake_factor != null
          ? `losses are % of the money put in on Delta (margin learned from its published trades; on a $1,000 stake: worst day ${pct(l.worst_tested_day_pct, 1)}, 1-in-100 ${pct(l.one_in_100_day_pct, 1)})`
          : "% of a $1,000 stake"}</div>
    </div>
  );
}

export function EmbedLabel({ id }) {
  const res = useApi(`/label/strategies/${id}`);
  return <div className="embed">{res.error ? <ErrorBox error={res.error} /> : res.data ? <RiskLabel label={res.data} /> : <div className="skeleton" />}</div>;
}
>>>>>>> 6488a95ea83919792cde70b174690809fc3504c8
