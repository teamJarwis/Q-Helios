import { useState } from "react";
import { api } from "../api.js";
import { Badge, BusyButton, ErrorBox, Note } from "./ui.jsx";

const LABEL = { ok: ["good", "OK"], near: ["serious", "Very close"], passed: ["critical", "Already passed"],
  beyond_liquidation: ["critical", "Past liquidation: never fires"], partial: ["serious", "Covers only part"],
  no_stop: ["critical", "No stop"], orphan: ["", "No position"] };

export function StopHealthTable({ res }) {
  return res.lines.length === 0 ? <span className="note">No futures positions or stop orders are open.</span> :
    <div className="scroll"><table><tbody>
      <tr><th>Contract</th><th>Check</th><th className="r">Stop</th><th className="r">Away</th><th className="r">Lots</th>
        <th className="r">Near / reached (7 days)</th><th>What it means</th></tr>
      {res.lines.map((l, i) => <tr key={i}><td><b>{l.symbol}</b></td>
        <td><Badge kind={LABEL[l.status][0]}>{LABEL[l.status][1]}</Badge></td>
        <td className="r num">{l.stop_price ?? "–"}</td>
        <td className="r num">{l.distance_pct == null ? "–" : `${l.distance_pct.toFixed(2)}%`}</td>
        <td className="r num">{l.stop_lots != null ? `${l.stop_lots} of ${Math.abs(l.position_lots)}` : l.position_lots != null ? `0 of ${Math.abs(l.position_lots)}` : "–"}</td>
        <td className="r num">{l.hours_looked_at ? `${l.near_hours} / ${l.reached_hours} h` : "–"}</td>
        <td className="note">{l.text}</td></tr>)}
    </tbody></table></div>;
}

export function StopHealthPanel() {
  const [res, setRes] = useState(null), [err, setErr] = useState(null);
  const read = async () => { try { setErr(null); setRes(await api("/delta/stop-health")); } catch (e) { setErr(e); setRes(null); } };
  return (
    <div className="card stack" style={{ marginTop: 16 }}>
      <b>Stop health: are my stops where they should be? (demo account)</b>
      <span className="note">Checks each stop on Delta: how far away, how many lots, and whether it can fire. Nothing is changed.</span>
      <div className="row"><BusyButton className="btn" onClick={read}>Check my stops</BusyButton></div>
      {err && <ErrorBox error={err} />}
      {res && <StopHealthTable res={res} />}
      {res && <Note>{res.note}</Note>}
    </div>
  );
}
