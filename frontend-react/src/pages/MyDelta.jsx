import { useState } from "react";
import { api, usd } from "../api.js";
import { BusyButton, ErrorBox, Note, Tile, useApi, useToast, InShort } from "../components/ui.jsx";
import Icon from "../components/Icons.jsx";
import { HedgePanel } from "../components/Hedge.jsx";
import { GuardPanel } from "../components/Guard.jsx";
import { StopHealthPanel } from "../components/StopHealth.jsx";
import { AutopilotPanel } from "../components/Autopilot.jsx";

function AutopilotInShort() {
  const a = useApi("/autopilot").data;
  if (!a) return null;
  const stop = { max_loss_usd: `at most $${a.default_value} lost per position`, pct_from_entry: `a stop ${a.default_value}% from entry`,
    swing_low: `a stop under the recent swing low${a.trail_on_delta ? ", trailed by Delta 24/7" : ""}` }[a.default_kind];
  const tp = { aggressive: "aggressive", short_term: "short-term", balanced: "balanced", loss_cover: "loss covering" }[a.tp_style];
  return <InShort>{a.enabled
    ? <>The <b>autopilot is on</b>: every open futures position gets {stop}{tp ? <>, and a <b>{tp}</b> take-profit</> : ""}, checked every minute.</>
    : <>The <b>autopilot is off</b>: nothing is placed until you confirm an order below or switch the autopilot on.</>}
    {" "}Demo account only.</InShort>;
}

export default function MyDelta() {
  const demo = useApi("/delta/status");
  const live = useApi("/delta/live/status");
  const [res, setRes] = useState(null), [err, setErr] = useState(null);
  const read = async account => {
    try { setErr(null); setRes(await api(account === "live" ? "/delta/live/account-risk" : "/delta/account-risk")); }
    catch (e) { setErr(e); }
  };
  const bad = res?.scenarios.filter(s => s.pnl_usd != null).slice(0, 10) || [];
  return (
    <section>
      <h2>My Delta account</h2>
      <p className="lead">Your demo positions, what a bad day would cost, and the tools that act on them.</p>
      <AutopilotInShort />
      <div className="row" style={{ marginBottom: 12 }}>
        <BusyButton className="btn primary" onClick={() => read("demo")} disabled={demo.data && !demo.data.configured}>Read my demo account</BusyButton>
        {live.data?.allowed && <BusyButton className="btn" onClick={() => read("live")}>Read my real account</BusyButton>}
      </div>
      {demo.data && !demo.data.configured && <Note>{demo.data.note}</Note>}
      {err && <ErrorBox error={err} />}
      {res && <div className="stack">
        {res.legs.length === 0 ? <Note>No open positions Q-Helios can test on your {res.account} account.</Note> : <>
          <div className="tiles">
            <Tile big={res.legs.length} what={`open position(s) on your ${res.account} account`} />
            {res.worst && <Tile big={usd(res.worst.pnl_usd)} what={`worst tested day: ${res.worst.scenario_name}`} />}
          </div>
          <div className="card"><table><tbody>
            <tr><th>Position</th><th>Coin</th><th>Kind</th><th>Side</th><th className="r">Lots</th></tr>
            {res.legs.map(l => <tr key={l.symbol}><td><b>{l.symbol}</b></td><td>{l.coin}</td><td>{l.kind}</td><td>{l.side}</td>
              <td className="r num">{l.lots}</td></tr>)}
          </tbody></table></div>
          <div className="card"><b>The 10 costliest tested days for these positions</b><table><tbody>
            {bad.map(s => <tr key={s.scenario_name}><td>{s.scenario_name}</td><td className="r num">{usd(s.pnl_usd)}</td></tr>)}
          </tbody></table></div>
        </>}
        {res.stops?.length > 0 && <Note>Your open stop orders are counted: {res.stops.join(" ")}</Note>}
        {res.skipped.length > 0 && <Note>Not tested: {res.skipped.join("; ")}.</Note>}
      </div>}
      <AutopilotPanel />
      <StopHealthPanel />
      <GuardPanel />
      <HedgePanel />
      <div className="card stack" style={{ marginTop: 16 }}>
        <b>Stops on your real account</b>
        {live.data && (live.data.allowed
          ? <span><Icon name="unlock" size={16} /> Unlocked. The stop-loss box (Rules & stops) shows a "Real" choice; every send needs a fresh preview and
              the typed phrase PLACE REAL ORDERS.</span>
          : <><span><Icon name="lock" size={16} /> Locked (the safe default). To unlock, all of these are needed in <code>.env.local</code>:</span>
              <ul>{live.data.reasons.map((r, i) => <li key={i}>{r}</li>)}</ul></>)}
      </div>
      <Alerts />
    </section>
  );
}

function Alerts() {
  const st = useApi("/alerts/status");
  const pv = useApi("/alerts/preview");
  const [err, setErr] = useState(null);
  const toast = useToast();
  const test = async () => {
    try { setErr(null); await api("/alerts/test", { method: "POST" }); toast("Test alert sent to your Telegram"); }
    catch (e) { setErr(e); }
  };
  return (
    <div className="card stack" style={{ marginTop: 16 }}>
      <b>Phone alerts (Telegram)</b>
      {st.data && <span><Icon name={st.data.configured ? "bell" : "bell-off"} size={16} /> {st.data.note}</span>}
      {st.data?.configured
        ? <div className="row"><BusyButton className="btn" onClick={test}>Send a test alert</BusyButton></div>
        : <ol className="note">
            <li>In Telegram, message <b>@BotFather</b>, send <code>/newbot</code>, and follow it: it gives you a bot token.</li>
            <li>Send your new bot any message. Then open <code>https://api.telegram.org/bot&lt;token&gt;/getUpdates</code> and copy the
              number after <code>"chat":{"{"}"id":</code>.</li>
            <li>Put both in <code>.env.local</code>: <code>TELEGRAM_BOT_TOKEN=…</code> and <code>TELEGRAM_CHAT_ID=…</code>, then restart the server.</li>
          </ol>}
      {err && <ErrorBox error={err} />}
      {pv.data && <span className="note">On right now: {pv.data.on_now.length} alert(s) ({pv.data.would_send.length} not sent yet).
        They're checked after every hourly refresh; each is sent once while it stays on.</span>}
    </div>
  );
}
