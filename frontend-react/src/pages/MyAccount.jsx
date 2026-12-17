import { useState } from "react";
import { api, usd } from "../api.js";
import { BusyButton, ErrorBox, InShort, Note, Select, Tile } from "../components/ui.jsx";
import { StopHealthTable } from "../components/StopHealth.jsx";
import { Position } from "../components/SlTpPanel.jsx";
import { analyzeWithKey, deltaKey, deltaKeyHint, forgetDeltaKey, openDeltaKeyPopup } from "../components/DeltaKeyPopup.jsx";
import { useEffect } from "react";

export default function MyAccount() {
  const [env, setEnv] = useState("demo");
  const [key, setKey] = useState(""), [secret, setSecret] = useState("");
  const [res, setRes] = useState(null), [err, setErr] = useState(null);
  const [saved, setSaved] = useState(deltaKey);
  const [placed, setPlaced] = useState(null);
  useEffect(() => {
    const on = e => setPlaced(e.detail || []);
    window.addEventListener("qh-delta-placed", on);
    return () => window.removeEventListener("qh-delta-placed", on);
  }, []);
  useEffect(() => {
    const on = () => setSaved(deltaKey());
    window.addEventListener("qh-delta-key-connected", on);
    window.addEventListener("qh-delta-key-removed", on);
    return () => { window.removeEventListener("qh-delta-key-connected", on); window.removeEventListener("qh-delta-key-removed", on); };
  }, []);
  const analyzeSaved = async () => {
    setErr(null); setRes(null);
    try { setRes(await analyzeWithKey("demo", saved)); } catch (e) { setErr(e); }
  };

  const analyze = async () => {
    const k = key, s = secret;
    setKey(""); setSecret(""); setErr(null); setRes(null);
    try { setRes(await api("/account/analyze", { method: "POST", body: { environment: env }, headers: { "x-delta-key": k, "x-delta-secret": s } })); }
    catch (e) { setErr(e); }
  };

  const bad = res ? res.risk.scenarios.filter(s => s.pnl_usd != null).slice(0, 10) : [];
  return (
    <section>
      <h2>Analyze my own account</h2>
      <p className="lead">Enter your Delta API key to see what a bad day would cost your open positions and whether your stops can fire.</p>
      <InShort>Use a key with <b>Read Data</b> (add <b>Trading</b> to place a stop-loss). Your key is used only while you work,
        <b> never saved</b>, and removed from this browser once your stop is placed. Orders are sent only when you press Place.</InShort>
      {placed && <div className="card stack" role="status">
        <b>Sent to your Delta demo account</b>
        <ul className="note" style={{ margin: 0 }}>{placed.map((d, i) => <li key={i}>{d}</li>)}</ul>
        <span className="note">Done: your Delta key has been removed from this browser. Check Stop Orders on demo.delta.exchange.</span>
      </div>}
      {saved && <div className="card stack">
        <div className="row"><b>Your connected demo key (ending …{deltaKeyHint()})</b></div>
        <div className="row">
          <BusyButton className="btn primary" onClick={analyzeSaved}>Analyze my demo account</BusyButton>
          <button className="btn ghost" type="button" onClick={() => { forgetDeltaKey(); setSaved(null); setRes(null); }}>Disconnect</button>
        </div>
      </div>}
      {!saved && <div className="row" style={{ marginBottom: 12 }}>
        <button className="btn" type="button" onClick={openDeltaKeyPopup}>Connect my demo key</button>
        <span className="note">or enter any key below for a one-off check.</span></div>}
      <form className="card stack" autoComplete="off" onSubmit={e => e.preventDefault()}>
        <div className="form">
          <label>Account<Select value={env} onChange={e => setEnv(e.target.value)}>
            <option value="demo">Demo account (testnet)</option><option value="live">Real account (Delta India)</option></Select></label>
          <label>API key<input type="password" autoComplete="off" spellCheck="false" value={key} onChange={e => setKey(e.target.value)} /></label>
          <label>API secret<input type="password" autoComplete="off" spellCheck="false" value={secret} onChange={e => setSecret(e.target.value)} /></label>
        </div>
        <div className="row">
          <BusyButton className="btn primary" type="button" disabled={key.trim().length < 8 || secret.trim().length < 8} onClick={analyze}>Analyze my account</BusyButton>
          <span className="note">Delta only accepts keys from allowed addresses: add this server's address to the key.</span>
        </div>
      </form>
      {err && <ErrorBox error={err} />}
      {res && <div className="stack">
        <CopyToDelta res={res} placeWith={res.environment === "demo" ? saved : null} />
        <div className="tiles">
          <Tile big={res.risk.legs.length} what={`open position(s) on your ${res.environment === "live" ? "real" : "demo"} account`} />
          {res.risk.worst && <Tile big={usd(res.risk.worst.pnl_usd)} what={`worst tested day: ${res.risk.worst.scenario_name}`} />}
        </div>
        {res.risk.legs.length === 0 ? <Note>No open positions Q-Helios can test on this account.</Note> : <>
          <div className="card scroll"><table><tbody>
            <tr><th>Position</th><th>Coin</th><th>Kind</th><th>Side</th><th className="r">Lots</th></tr>
            {res.risk.legs.map(l => <tr key={l.symbol}><td><b>{l.symbol}</b></td><td>{l.coin}</td><td>{l.kind}</td><td>{l.side}</td>
              <td className="r num">{l.lots}</td></tr>)}
          </tbody></table></div>
          <div className="card"><b>The 10 costliest tested days for these positions</b><table><tbody>
            {bad.map(s => <tr key={s.scenario_name}><td>{s.scenario_name}</td><td className="r num">{usd(s.pnl_usd)}</td></tr>)}
          </tbody></table></div>
        </>}
        <div className="card stack"><b>Are your stops where they should be?</b><StopHealthTable res={res.stops} /></div>
        {res.risk.skipped.length > 0 && <Note>Not tested: {res.risk.skipped.join("; ")}.</Note>}
        <Note>{res.note}</Note>
      </div>}
    </section>
  );
}

const cents = v => v == null ? "–" : (v < 0 ? "−" : v > 0 ? "+" : "") + "$" + Math.abs(v).toLocaleString("en-US", { minimumFractionDigits: 2, maximumFractionDigits: 2 });
const num = v => v == null ? "–" : Number(v).toLocaleString("en-US", { maximumFractionDigits: v >= 10 ? 2 : 4 });

function CopyValue({ value }) {
  const [done, setDone] = useState(false);
  const copy = async () => {
    try { await navigator.clipboard.writeText(String(value)); setDone(true); setTimeout(() => setDone(false), 1500); } catch { setDone(false); }
  };
  return <span className="copy-val"><b className="num">{num(value)}</b>
    <button type="button" className="btn small" onClick={copy} aria-label={`Copy ${value}`}>{done ? "Copied" : "Copy"}</button></span>;
}

function CopyToDelta({ res, placeWith }) {
  const list = res.suggestions || [];
  if (!list.length && !res.suggestions_note) return null;
  return (
    <div className="card stack">
      <b>{placeWith ? "Stop-loss and take-profit: place them on Delta" : "Copy to Delta: stop-loss and take-profit"}</b>
      {placeWith && list.map(s => <Position key={"p" + s.symbol} s={s} base="/account/sltp"
        headers={{ "x-delta-key": placeWith.key, "x-delta-secret": placeWith.secret }} />)}
      {placeWith && <span className="note">Needs a key with Trading permission. Or copy the prices below into Delta yourself.</span>}
      <span className="note">Worked out from your account's own chart, the same way the Q-Helios autopilot does it. Nothing is sent:
        in Delta, open <b>Positions</b>, click <b>Add TP/SL</b> on the position and paste these prices.</span>
      {res.suggestions_note && <Note>{res.suggestions_note}</Note>}
      {list.map(s => <div key={s.symbol} className="copy-row">
        <div className="copy-head"><b>{s.symbol}</b> · {s.side} {s.lots} lot{s.lots === 1 ? "" : "s"} · entry {num(s.entry_price)} · now {num(s.mark_price)}
          {s.current_stop != null && <span className="note"> · stop already on Delta at {num(s.current_stop)}</span>}</div>
        {s.warning && <div className="warnbox">{s.warning}</div>}
        {s.stop_price == null ? <span className="note">{s.stop_why}</span> : <table><tbody>
          <tr><th>Order</th><th>Price to paste</th><th className="r">If it fills</th><th>Why this price</th></tr>
          <tr><td>Stop-loss</td><td><CopyValue value={s.stop_price} /></td>
            <td className="r num">{cents(s.stop_loss_usd)}</td><td className="note">{s.stop_why}</td></tr>
          {s.targets.map(t => <tr key={t.style}><td>Take-profit · {t.label}{t.lots !== s.lots ? ` (${t.lots} lot${t.lots === 1 ? "" : "s"})` : ""}</td>
            <td><CopyValue value={t.price} /></td><td className="r num">{cents(t.gain_usd)}</td><td className="note">{t.why}</td></tr>)}
        </tbody></table>}
      </div>)}
      <span className="note">Pick one take-profit. These are your own rules worked out as numbers, not advice; a very fast move can jump past a stop.</span>
    </div>
  );
}
