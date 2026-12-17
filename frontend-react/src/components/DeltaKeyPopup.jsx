import { useEffect, useRef, useState } from "react";
import { api } from "../api.js";
import { BusyButton } from "./ui.jsx";
import Icon from "./Icons.jsx";

const KEY = "qh_delta_demo_key", SECRET = "qh_delta_demo_secret", AT = "qh_delta_demo_at", SKIPPED = "qh_delta_popup_skipped";
export const KEY_MINUTES = 30;

export const forgetDeltaKey = () => {
  const had = !!sessionStorage.getItem(KEY);
  sessionStorage.removeItem(KEY); sessionStorage.removeItem(SECRET); sessionStorage.removeItem(AT);
  if (had) window.dispatchEvent(new Event("qh-delta-key-removed"));
};
export const deltaKey = () => {
  const k = sessionStorage.getItem(KEY), s = sessionStorage.getItem(SECRET), at = +sessionStorage.getItem(AT) || 0;
  if (k && s && Date.now() - at > KEY_MINUTES * 60_000) { [KEY, SECRET, AT].forEach(x => sessionStorage.removeItem(x)); return null; }
  return k && s ? { key: k, secret: s } : null;
};
export const deltaKeyHint = () => (sessionStorage.getItem(KEY) || "").slice(-4);
export const openDeltaKeyPopup = () => window.dispatchEvent(new Event("qh-delta-key"));

export const analyzeWithKey = (environment, k) =>
  api("/account/analyze", { method: "POST", body: { environment }, headers: { "x-delta-key": k.key, "x-delta-secret": k.secret } });

export function DeltaKeyPopup() {
  const [open, setOpen] = useState(() => !deltaKey() && !sessionStorage.getItem(SKIPPED));
  const [key, setKey] = useState(""), [secret, setSecret] = useState("");
  const [err, setErr] = useState(null), [done, setDone] = useState(null);
  const first = useRef(null);
  const [address, setAddress] = useState(null);
  useEffect(() => { if (open && !address) api("/account/server-address").then(d => setAddress(d.address)).catch(() => {}); }, [open, address]);

  useEffect(() => {
    const show = () => { setErr(null); setDone(null); setOpen(true); };
    window.addEventListener("qh-delta-key", show);
    return () => window.removeEventListener("qh-delta-key", show);
  }, []);
  useEffect(() => {
    if (!open) return;
    first.current?.focus();
    const esc = e => { if (e.key === "Escape") skip(); };
    window.addEventListener("keydown", esc);
    return () => window.removeEventListener("keydown", esc);
  }, [open]);

  const skip = () => { sessionStorage.setItem(SKIPPED, "1"); setOpen(false); setKey(""); setSecret(""); };
  const connect = async () => {
    const k = { key: key.trim(), secret: secret.trim() };
    setErr(null);
    try {
      const r = await analyzeWithKey("demo", k);
      sessionStorage.setItem(KEY, k.key); sessionStorage.setItem(SECRET, k.secret); sessionStorage.setItem(AT, String(Date.now()));
      setKey(""); setSecret("");
      setDone(r.risk.legs.length);
      window.dispatchEvent(new Event("qh-delta-key-connected"));
    } catch (e) { setErr(e.message); }
  };

  if (!open) return null;
  const ready = key.trim().length >= 8 && secret.trim().length >= 8;
  return <>
    <div className="scrim open" onClick={skip} />
    <div className="sheet open delta-popup" role="dialog" aria-modal="true" aria-labelledby="dk-title">
      <button className="sheet-close" type="button" aria-label="Close" onClick={skip}><Icon name="close" size={16} /></button>
      <div className="sheet-body">
        {done == null ? <>
          <h3 id="dk-title">Connect your Delta demo account</h3>
          <p className="note" style={{ margin: 0 }}>Q-Helios reads your demo positions and shows what a bad day would cost. It only
            places a stop-loss or take-profit when you press Place, and they can only close a position.</p>
          <ol className="dk-steps note">
            <li>On demo.delta.exchange, open <b>API Keys</b> and create a key with <b>Read Data</b>. Tick <b>Trading</b> too if you
              want Q-Helios to place your stop-loss and take-profit.</li>
            <li>Add {address ? <>this address to the key's allowed list: <b className="mono">{address}</b></> : "this server's internet address to the key's allowed list"}.</li>
            <li>Paste the key and secret here.</li>
          </ol>
          <form className="stack" autoComplete="off" onSubmit={e => { e.preventDefault(); if (ready) connect(); }}>
            <label className="dk-field">API key<input ref={first} type="password" autoComplete="off" spellCheck="false"
              value={key} onChange={e => setKey(e.target.value)} /></label>
            <label className="dk-field">API secret<input type="password" autoComplete="off" spellCheck="false"
              value={secret} onChange={e => setSecret(e.target.value)} /></label>
            {err && <div className="errbox" role="alert">{err}</div>}
            <div className="row">
              <BusyButton className="btn primary" type="button" disabled={!ready} onClick={connect}>Connect</BusyButton>
              <button className="btn ghost" type="button" onClick={skip}>Skip for now</button>
            </div>
          </form>
          <p className="note" style={{ margin: 0 }}><Icon name="lock" size={14} /> Used only while you work: removed from this browser once
            your stop is placed, after {KEY_MINUTES} minutes, or when you close the tab. Never saved on our server.</p>
        </> : <>
          <h3 id="dk-title">Delta demo account connected</h3>
          <p style={{ margin: 0 }}>{done === 0 ? "No open positions right now." : `${done} open position(s) found.`}</p>
          <div className="row">
            <a className="btn primary" href="#/my-account" onClick={() => setOpen(false)}>See my account analysis</a>
            <button className="btn ghost" type="button" onClick={() => setOpen(false)}>Close</button>
          </div>
        </>}
      </div>
    </div>
  </>;
}
