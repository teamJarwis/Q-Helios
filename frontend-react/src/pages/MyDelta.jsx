import { deltaKey, deltaKeyHint, forgetDeltaKey, openDeltaKeyPopup } from "../components/DeltaKeyPopup.jsx";
import { SlTpPanel } from "../components/SlTpPanel.jsx";
import { useEffect, useState } from "react";
import { api } from "../api.js";
import { BusyButton, ErrorBox, Note, Select, InShort } from "../components/ui.jsx";

const STATUS = { placed: "Placed", kept: "Kept", skipped: "Skipped", failed: "Failed" };

function ProtectAll({ connected }) {
  const [tp, setTp] = useState("balanced");
  const [trail, setTrail] = useState(true);
  const [res, setRes] = useState(null), [err, setErr] = useState(null);
  const run = async () => {
    try {
      setErr(null); setRes(null);
      const r = await api("/delta/sltp/auto", { method: "POST", body: { tp_style: tp, trail } });
      setRes(r);
      if (r.lines.some(l => l.status === "placed")) forgetDeltaKey();
    } catch (e) { setErr(e); }
  };
  return (
    <div className="card stack">
      <b>Protect my positions automatically</b>
      <span className="note">One click: Q-Helios reads every open futures position on your demo account, works out a stop-loss under
        the last 24 hours' swing low and a take-profit from the same chart, and places them on Delta. Stops you already have are kept.</span>
      <div className="row">
        <label className="stack" style={{ gap: 4 }}>Take-profit
          <Select value={tp} onChange={e => setTp(e.target.value)} aria-label="Take-profit style">
            <option value="balanced">Balanced (1:1 with the stop)</option>
            <option value="short_term">Short-term (nearest high)</option>
            <option value="aggressive">Aggressive (2:1)</option>
            <option value="none">No take-profit</option>
          </Select>
        </label>
        <label className="row" style={{ gap: 6 }}>
          <input type="checkbox" checked={trail} onChange={e => setTrail(e.target.checked)} />
          Trailing stop (Delta moves it up for you 24/7)
        </label>
      </div>
      <div className="row">
        {connected
          ? <BusyButton className="btn primary" onClick={run}>Protect my positions</BusyButton>
          : <button className="btn primary" type="button" onClick={openDeltaKeyPopup}>Connect my demo key to start</button>}
      </div>
      {err && <ErrorBox error={err} />}
      {res && <div className="stack" role="status">
        {res.lines.length === 0 ? <Note>{res.note}</Note> : <>
          <table><tbody>
            <tr><th>Position</th><th>Result</th><th>What happened</th></tr>
            {res.lines.map(l => <tr key={l.symbol}><td><b>{l.symbol}</b></td><td>{STATUS[l.status]}</td><td>{l.text}</td></tr>)}
          </tbody></table>
          <span className="note">{res.note}</span>
          {res.lines.some(l => l.status === "placed") &&
            <span className="note">Done: your Delta key has been removed from this browser. Check Stop Orders on demo.delta.exchange.</span>}
        </>}
      </div>}
    </div>
  );
}

export default function MyDelta() {
  const [, setTick] = useState(0);
  useEffect(() => {
    const on = () => setTick(t => t + 1);
    window.addEventListener("qh-delta-key-connected", on);
    window.addEventListener("qh-delta-key-removed", on);
    return () => { window.removeEventListener("qh-delta-key-connected", on); window.removeEventListener("qh-delta-key-removed", on); };
  }, []);
  const connected = deltaKey();
  return (
    <section>
      <h2>My Delta account</h2>
      <p className="lead">Set a stop-loss and take-profit on your Delta demo positions automatically, using your own demo key.</p>
      <InShort>Connect your <b>demo</b> key, press <b>Protect my positions</b>, and the orders appear on Delta. They can only close a
        position, never open one. Your key is <b>never saved</b> and is removed from this browser once the orders are placed.
        New here? Read <a href="#/about-stops">How to set your stop-loss</a>.</InShort>
      <div className="row" style={{ marginBottom: 12 }}>
        {connected
          ? <><span className="note">Using the Delta demo key you entered (ending …{deltaKeyHint()}).</span>
              <button className="btn small ghost" type="button" onClick={() => { forgetDeltaKey(); setTick(t => t + 1); }}>Disconnect</button></>
          : <button className="btn small" type="button" onClick={openDeltaKeyPopup}>Connect my demo key</button>}
      </div>
      <ProtectAll connected={!!connected} />
      {connected && <details className="card" style={{ marginTop: 16 }}>
        <summary><b>Or change one position yourself</b></summary>
        <SlTpPanel />
      </details>}
    </section>
  );
}
