import { useState } from "react";
import { api, COINS, day, isStandardScenario, pct } from "../api.js";
import { BusyButton, Empty, Seg, useToast , Select } from "../components/ui.jsx";
import { useData } from "../App.jsx";
import Icon from "../components/Icons.jsx";

const KIND = { fixed: "Fixed", historical: "Real day", sampled: "Sampled" };

export default function Scenarios() {
  const { scenarios, reloadScenarios } = useData();
  const [kind, setKind] = useState(""), [coin, setCoin] = useState("");
  const toast = useToast();
  const list = scenarios.filter(s => (!kind || s.kind === kind) && (!coin || coin in s.shocks));
  const del = async s => {
    if (!confirm(`Delete “${s.name}” and its saved crash-test results?`)) return;
    try { await api(`/scenarios/${s.id}`, { method: "DELETE" }); toast("Scenario deleted"); reloadScenarios(); } catch (e) { toast(e.message); }
  };
  const missingStandard = COINS.length * 4 > scenarios.filter(s => isStandardScenario(s.name)).length;
  return (
    <section>
      <h2>Scenarios</h2>
      <p className="lead">The bad days every strategy is tested on: fixed 5% and 10% moves, the year's biggest real days, and typical
        1-in-20 / 1-in-100 days. “IV” is the change in option volatility.</p>
      <div className="side">
        <NewScenario />
        <div className="card">
          <div className="controls">
            <Seg label="Kind" value={kind} onChange={setKind} options={[["", "All"], ["fixed", "Fixed"], ["historical", "Real days"], ["sampled", "Sampled"]]} />
            <Select value={coin} onChange={e => setCoin(e.target.value)} aria-label="Coin"><option value="">Any coin</option>{COINS.map(c => <option key={c}>{c}</option>)}</Select>
            {missingStandard && <BusyButton className="btn small" onClick={async () => {
              try { const made = await api("/scenarios/standard", { method: "POST" }); toast(`${made.length} standard scenarios added`); reloadScenarios(); } catch (e) { toast(e.message); }
            }}>Add missing standard scenarios</BusyButton>}
          </div>
          {list.length ? <div className="scroll"><table><tbody>
            <tr><th>Scenario</th><th>Kind</th><th>Moves</th><th className="r">Hours</th><th /></tr>
            {list.map(s => <tr key={s.id}>
              <td><b>{s.name}</b>{s.description && <div className="note">{s.description}</div>}{s.historical_date && <div className="note">Day: {day(s.historical_date)}</div>}</td>
              <td><span className="chip">{KIND[s.kind]}</span></td>
              <td>{Object.entries(s.shocks).map(([k, v]) => <span key={k} className="chip num" style={{ margin: 1, display: "inline-block" }}>{k} {pct(v)}</span>)}</td>
              <td className="r num">{s.horizon_hours}</td>
              <td className="r">{s.kind === "fixed" && !isStandardScenario(s.name) && <button className="btn small ghost danger" onClick={() => del(s)}>Delete</button>}</td></tr>)}
          </tbody></table></div> : <Empty>No scenario matches.</Empty>}
        </div>
      </div>
    </section>
  );
}

function NewScenario() {
  const { reloadScenarios } = useData();
  const [name, setName] = useState(""), [hours, setHours] = useState(24), [moves, setMoves] = useState([["BTC", ""]]);
  const [problems, setProblems] = useState([]);
  const toast = useToast();
  const check = () => {
    const out = [], shocks = {};
    if (!name.trim()) out.push("Give it a name.");
    for (const [c, v] of moves) {
      if (v === "") { out.push(`${c}: type a move.`); continue; }
      if (c in shocks) out.push(`${c} appears twice.`);
      if (+v <= -100) out.push(`${c}: a price can't fall 100% or more.`);
      if (+v > 1000) out.push(`${c}: at most +1000%.`);
      shocks[c] = +v;
    }
    if (!(+hours >= 1 && +hours <= 8760 && Number.isInteger(+hours))) out.push("Hours: a whole number from 1 to 8760.");
    return { out, body: { name, kind: "fixed", shocks, horizon_hours: +hours } };
  };
  const submit = async e => {
    e.preventDefault();
    const { out, body } = check(); setProblems(out); if (out.length) return;
    try { const s = await api("/scenarios", { method: "POST", body }); toast(`Added “${s.name}”. Every crash test will now include it.`);
      setName(""); setMoves([["BTC", ""]]); reloadScenarios(); }
    catch (err) { setProblems([err.message]); }
  };
  return (
    <form className="card stack" noValidate onSubmit={submit}>
      <h3>Add your own scenario</h3>
      <label className="note">Name<input type="text" style={{ width: "100%" }} maxLength={200} placeholder="e.g. BTC −15% and ETH −18%" value={name} onChange={e => setName(e.target.value)} /></label>
      <div className="note">Moves (percent; negative = fall)</div>
      {moves.map(([c, v], i) => (
        <div className="row" key={i}>
          <Select aria-label="Coin" value={c} onChange={e => setMoves(moves.map((m, j) => j === i ? [e.target.value, m[1]] : m))}>{COINS.map(x => <option key={x}>{x}</option>)}</Select>
          <input type="number" step="0.1" placeholder="−10" style={{ width: 100 }} aria-label="Move in percent" value={v}
            onChange={e => setMoves(moves.map((m, j) => j === i ? [m[0], e.target.value] : m))} />
          <button type="button" className="btn ghost small" aria-label="Remove coin" onClick={() => moves.length > 1 && setMoves(moves.filter((_, j) => j !== i))}><Icon name="close" size={14} /></button>
        </div>))}
      <button type="button" className="btn small" onClick={() => setMoves([...moves, [COINS.find(x => !moves.some(m => m[0] === x)) || "BTC", ""]])}>+ Another coin</button>
      <label className="note">Over how many hours<input type="number" min="1" max="8760" style={{ width: "100%" }} value={hours} onChange={e => setHours(e.target.value)} /></label>
      <div className="field-err" role="alert">{problems.join(" ")}</div>
      <button className="btn primary">Add scenario</button>
    </form>
  );
}
