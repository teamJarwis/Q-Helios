import { useState } from "react";
import { api, authHeaders, pct, usd } from "../api.js";
import { Badge, BusyButton, ErrorBox, Note, Tile, useApi, Select, InShort } from "../components/ui.jsx";
import { RiskLabel } from "../components/Label.jsx";
import { useData } from "../App.jsx";

const TABS = [["label", "1 · Risk label on every card"], ["desk", "2 · Risk desk for Delta"], ["provider", "3 · Check before listing"]];

function MarketInShort() {
  const m = useApi("/marketplace/risk").data;
  if (!m) return null;
  return <InShort>Subscribers have <b>{usd(m.total_subscribed_usd, false)}</b> in these strategies. If every strategy had its 1-in-100 day,
    about <b>{usd(-m.total_money_at_risk_99_usd, false)}</b> of it would be lost: the card's 7-day numbers don't show this.</InShort>;
}

export default function ForDelta({ arg }) {
  const [tab, setTab] = useState(TABS.some(t => t[0] === arg) ? arg : "label");
  return (
    <section>
      <h2>Q-Helios for Delta: the risk layer of the Marketplace</h2>
      <p className="lead">Three things for Delta: a <b>risk label</b> on every strategy card, a <b>risk desk</b> for Delta's team, and a
        <b> check before listing</b> for strategy providers. Facts only, never a recommendation.</p>
      <MarketInShort />
      <div className="subtabs" role="tablist">
        {TABS.map(([k, t]) => <button key={k} role="tab" aria-selected={tab === k} onClick={() => setTab(k)}>{t}</button>)}
      </div>
      {tab === "label" && <LabelTab />}
      {tab === "desk" && <DeskTab />}
      {tab === "provider" && <ProviderTab />}
      <div className="card" style={{ marginTop: 18 }}>
        <h3>With Delta's own data</h3>
        <ul className="note" style={{ margin: 0, paddingLeft: 20 }}>
          <li>Real margins: today each strategy's margin is learned from its own published trade results (the label and desk
            already show losses as % of the money put in); Delta's margin data makes them exact for each subscriber.</li>
          <li>Who subscribes to what: subscriptions become people (today one person in two strategies counts twice).</li>
          <li>Live positions: the label and the desk update on every trade instead of every hour.</li>
          <li>Runs on Delta's servers: plain Python and a free language model on the same machine; no paid service.</li>
        </ul>
      </div>
    </section>
  );
}

function LabelTab() {
  const { strategies } = useData();
  const [id, setId] = useState(null);
  const sid = id ?? strategies[0]?.id;
  const res = useApi(sid ? `/label/strategies/${sid}` : null);
  const snippet = `<iframe src="${location.origin}/app/#/embed/${sid}" width="420" height="330" style="border:0"></iframe>`;
  return (
    <div className="stack fd-pair">
      <label className="note">Strategy <Select value={sid || ""} onChange={e => setId(+e.target.value)}>
        {strategies.map(s => <option key={s.id} value={s.id}>{s.name}</option>)}</Select></label>
      {res.error && <ErrorBox error={res.error} />}
      <div className="grid2">
        {res.data ? <RiskLabel label={res.data} /> : !res.error && <div className="skeleton" />}
      <div className="card stack">
        <h3 style={{ margin: 0 }}>Drop it on Delta's card</h3>
        <p className="note" style={{ margin: 0 }}>The same label as data: <a href={`/label/strategies/${sid}`} target="_blank" rel="noopener">GET /label/strategies/{sid}</a> (spec
          q-helios-label/1, in the <a href="/docs#/Risk%20label" target="_blank" rel="noopener">API docs</a>), or drawn on its own at <a href={`#/embed/${sid}`}>#/embed/{sid}</a>:</p>
        <pre className="code">{snippet}</pre>
        <p className="note" style={{ margin: 0 }}>Every number comes from the engines; nothing on it is a grade, a score or a recommendation.
          "Fine week, then −5%+ week" counts the days its last 7 days looked fine and the next 7 lost 5% or more.</p>
      </div>
      </div>
    </div>
  );
}

function DeskTab() {
  const desk = useApi("/risk-desk");
  const [open, setOpen] = useState(null);
  const day = useApi(open ? `/risk-desk/${open}` : null);
  const d = desk.data;
  if (desk.error) return <ErrorBox error={desk.error} />;
  if (!d) return <div className="skeleton" />;
  const worst = d.days[0];
  return (
    <div className="stack">
      <div className="tiles">
        <Tile big={d.total_subscriptions.toLocaleString()} what={`subscriptions on the Marketplace (${usd(d.total_subscribed_usd, false)})`} />
        {worst && <Tile big={`${worst.subscriptions_losing.toLocaleString()}`} what={`lose at the same time on its worst tested day (${worst.scenario_name})`} />}
        {worst && <Tile big={worst.subscriptions_wiped.toLocaleString()} what={`wiped out at once that day (${usd(worst.wiped_usd, false)} subscribed in them)`} />}
        {worst && <Tile big={usd(worst.pnl_usd)} what="subscriber money lost that day, all strategies together" />}
      </div>
      {d.days.length > 0 && <ValueBox days={d.days} />}
      <div className="card"><div className="scroll"><table><tbody>
        <tr><th>Day</th><th className="r">Strategies losing</th><th className="r">Subscriptions losing</th><th className="r">Lose half+</th>
          <th className="r">Wiped out</th><th className="r">Money lost</th></tr>
        {d.days.map(x => <tr key={x.scenario_id} style={{ cursor: "pointer" }} className={open === x.scenario_id ? "selected" : ""}
          onClick={() => setOpen(open === x.scenario_id ? null : x.scenario_id)}>
          <td><a href="#" onClick={e => e.preventDefault()}>{x.scenario_name}</a></td>
          <td className="r num">{x.strategies_losing} of {x.strategies}</td><td className="r num">{x.subscriptions_losing.toLocaleString()}</td>
          <td className="r num">{x.subscriptions_half.toLocaleString()}</td><td className="r num">{x.subscriptions_wiped.toLocaleString()}</td>
          <td className="r num">{usd(x.pnl_usd)}</td></tr>)}
      </tbody></table></div></div>
      {open && <div className="card">
        <h3>{day.data?.scenario_name || "…"}: strategy by strategy</h3>
        {day.error && <ErrorBox error={day.error} />}
        {day.data && <div className="scroll"><table><tbody>
          <tr><th>Strategy</th><th className="r">Result</th><th className="r">Subscribers</th><th className="r">Subscribed</th><th className="r">Money</th></tr>
          {day.data.lines.map(l => <tr key={l.strategy_id}><td><a href={`#/check/${l.strategy_id}`}>{l.strategy_name}</a></td>
            <td className="r num">{pct(l.loss_pct, 1)}</td><td className="r num">{l.subscribers}</td>
            <td className="r num">{usd(l.subscribed_usd, false)}</td><td className="r num">{usd(l.pnl_usd)}</td></tr>)}
        </tbody></table></div>}
      </div>}
      <Note>{d.note}</Note>
    </div>
  );
}

function ValueBox({ days }) {
  const [sid, setSid] = useState(days[0].scenario_id), [stop, setStop] = useState(20);
  const [leave, setLeave] = useState(""), [fee, setFee] = useState("");
  const q = new URLSearchParams({ stop_pct: String(stop) });
  if (leave !== "") q.set("leave_pct", leave);
  if (fee !== "") q.set("order_fee_usd", fee);
  const r = useApi(`/risk-desk/${sid}/value?${q}`);
  const v = r.data;
  return (
    <div className="card stack">
      <h3 style={{ margin: 0 }}>What it is worth to Delta: a stop on every subscription</h3>
      <div className="controls">
        <label className="row note">Day<Select value={sid} onChange={e => setSid(+e.target.value)}>
          {days.map(x => <option key={x.scenario_id} value={x.scenario_id}>{x.scenario_name}</option>)}</Select></label>
        <label className="row note">Stop-loss slider: <b>{stop}%</b><input type="range" min="5" max="95" value={stop} onChange={e => setStop(+e.target.value)} /></label>
      </div>
      <div className="controls">
        <label className="row note">Your assumption: % of wiped-out subscribers who leave
          <input type="number" min="0" max="100" placeholder="none" value={leave} onChange={e => setLeave(e.target.value)} style={{ width: 80 }} /></label>
        <label className="row note">Your assumption: Delta's fee per order ($)
          <input type="number" min="0" step="0.01" placeholder="none" value={fee} onChange={e => setFee(e.target.value)} style={{ width: 80 }} /></label>
      </div>
      {r.error && <ErrorBox error={r.error} />}
      {v && <>
        <div className="tiles">
          <Tile big={`${v.subscriptions_wiped_before.toLocaleString()} → ${v.subscriptions_wiped_after.toLocaleString()}`} what="subscriptions wiped out, without → with the stop" />
          <Tile big={usd(v.money_kept_usd, false)} what="subscriber money not lost that day" />
          <Tile big={v.stop_orders_fired.toLocaleString()} what="subscriptions whose stop fires as an order on Delta" />
          {v.subscriptions_kept_on_marketplace != null && <Tile big={Math.round(v.subscriptions_kept_on_marketplace).toLocaleString()} what="more subscriptions staying (your assumption)" />}
          {v.fees_usd != null && <Tile big={usd(v.fees_usd, false)} what="fees from those orders (your assumption)" />}
        </div>
        <span className="note">{v.explanation}</span>
      </>}
    </div>
  );
}

function ProviderTab() {
  const { strategies } = useData();
  const [name, setName] = useState("My new strategy"), [coin, setCoin] = useState("BTC"), [csv, setCsv] = useState("");
  const [limits, setLimits] = useState({ min_trades: 20, max_worst_day_loss_pct: 100, max_one_in_100_loss_pct: 50 });
  const [res, setRes] = useState(null), [err, setErr] = useState(null);
  const loadSample = async sid => {
    const s = strategies.find(x => x.id === +sid);
    if (!s) return;
    const r = await fetch(`/provider/sample.csv?strategy_id=${s.id}`, { headers: authHeaders() });
    if (!r.ok) { setErr(new Error(r.status === 401 || r.status === 403 ? "This needs a provider or Delta access key: use the key button at the top." : `Couldn't load it (${r.status})`)); return; }
    setErr(null); setCsv(await r.text()); setCoin(s.underlying); setName(`${s.name} (as uploaded)`); setRes(null);
  };
  const run = async () => {
    setErr(null); setRes(null);
    try { setRes(await api("/provider/check", { method: "POST", body: { name, underlying: coin, csv, ...limits } })); } catch (e) { setErr(e); }
  };
  const lim = (k, t) => <label className="note">{t} <input type="number" value={limits[k]} style={{ width: 70 }}
    onChange={e => setLimits({ ...limits, [k]: +e.target.value })} /></label>;
  return (
    <div className="stack">
      <div className="card stack">
        <p className="note" style={{ margin: 0 }}>A provider uploads their trade history before listing and gets the same tests every listed strategy gets.
          Nothing uploaded is saved. The limits are Delta's policy; Q-Helios only measures.</p>
        <div className="row" style={{ flexWrap: "wrap", gap: 10 }}>
          <label className="note">Name <input value={name} onChange={e => setName(e.target.value)} /></label>
          <label className="note">Coin <Select value={coin} onChange={e => setCoin(e.target.value)}>
            {["BTC", "ETH", "XRP", "SOL", "XAUT"].map(c => <option key={c}>{c}</option>)}</Select></label>
          <label className="note">Try with a listed strategy's history <Select defaultValue="" onChange={e => loadSample(e.target.value)}>
            <option value="" disabled>choose…</option>{strategies.map(s => <option key={s.id} value={s.id}>{s.name}</option>)}</Select></label>
          <label className="note">or a CSV file <input type="file" accept=".csv,text/csv"
            onChange={async e => { const f = e.target.files?.[0]; if (f) { setCsv(await f.text()); setRes(null); } }} /></label>
        </div>
        <textarea rows={5} value={csv} onChange={e => setCsv(e.target.value)} className="code"
          placeholder="symbol,underlying,contract_type,side,strike,expiry,quantity_lots,entry_price,opened_at,closed_at,pnl_pct" />
        <div className="row" style={{ flexWrap: "wrap", gap: 10 }}>
          <b className="note">Delta's limits:</b>{lim("min_trades", "at least trades")}
          {lim("max_worst_day_loss_pct", "worst day loses less than %")}{lim("max_one_in_100_loss_pct", "1-in-100 day loses less than %")}
          <BusyButton className="btn primary" onClick={run} disabled={!csv.trim()}>Run the check</BusyButton>
        </div>
        {err && <ErrorBox error={err} />}
      </div>
      {res && <div className="card stack">
        <div className="row" style={{ justifyContent: "space-between" }}><h3 style={{ margin: 0 }}>{res.name}</h3>
          <Badge kind={res.meets_all_limits ? "good" : "critical"}>{res.meets_all_limits ? "Meets all of Delta's limits" : "Doesn't meet Delta's limits"}</Badge></div>
        <div className="tiles">
          <Tile big={`${res.trades}`} what={`finished trades (${res.legs} legs)`} />
          <Tile big={pct(res.worst_tested_day_pct, 1)} what={`worst tested day${res.worst_tested_day ? `: ${res.worst_tested_day}` : ""}`} />
          <Tile big={pct(res.one_in_100_day_pct, 1)} what="1-in-100 day (a year of real moves)" />
          <Tile big={res.hidden_bad_weeks == null ? "no number" : `${res.hidden_bad_weeks}`} what={`days a fine week came before a −5%+ week${res.looked_fine_days != null ? ` (of ${res.looked_fine_days})` : ""}`} />
        </div>
        <table><tbody><tr><th>Delta's limit</th><th>Measured</th><th>Met?</th></tr>
          {res.limits.map(x => <tr key={x.limit}><td>{x.limit}</td><td className="num">{x.value}</td>
            <td><Badge kind={x.met === true ? "good" : x.met === false ? "critical" : ""}>{x.met === true ? "Yes" : x.met === false ? "No" : "No number"}</Badge></td></tr>)}
        </tbody></table>
        <Note>{res.note}</Note>
      </div>}
    </div>
  );
}
