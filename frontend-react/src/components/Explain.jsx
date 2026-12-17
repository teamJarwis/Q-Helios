<<<<<<< HEAD
import { useEffect, useState } from "react";
import { api, pct } from "../api.js";
import { Badge, BusyButton, ErrorBox, Note, useApi } from "./ui.jsx";

function paragraphs(sentences) {
  const out = [];
  for (const x of sentences) { if (x.fixed || !out.length) out.push([]); out[out.length - 1].push(x); }
  return out;
}

export function ExplainPanel({ strategyId }) {
  const status = useApi("/explain/status");
  const [answer, setAnswer] = useState(null);
  const [error, setError] = useState(null);
  useEffect(() => {
    let alive = true;
    setAnswer(null); setError(null);
    api(`/explain/strategies/${strategyId}`).then(a => alive && setAnswer(a)).catch(e => alive && setError(e));
    return () => { alive = false; };
  }, [strategyId]);

  const write = async () => {
    setError(null);
    try { setAnswer(await api(`/explain/strategies/${strategyId}`)); } catch (e) { setError(e); }
  };
  const ready = status.data?.running && status.data?.has_model;

  return (
    <div className="card stack explain">
      <div className="row" style={{ justifyContent: "space-between" }}>
        <h3 style={{ margin: 0 }}>In plain English</h3>
        {answer && <Badge kind={answer.source === "rules" ? "" : "good"}>
          {answer.source === "rules" ? "Written by Q-Helios rules" : `Written by local AI (${answer.model}), every number checked`}</Badge>}
      </div>
      {!answer && <>
        <Note>A language model running on this computer rewords this strategy's numbers in simple words. It can only reword:
          each sentence is checked against Q-Helios' own fact (same numbers, same direction, no advice) before you see it.</Note>
        {!error && <div className="row"><span className="spin" /><span className="note">{status.data && !ready
          ? (status.data.running ? `Ollama is running but doesn't have ${status.data.model}: you'll get the rules' wording.`
            : "The local model (Ollama) isn't running: you'll get the rules' wording.")
          : "Reading the explanation… (if the numbers changed in the last few minutes it is being written now, about 10 s)"}</span></div>}
        {error && <BusyButton onClick={write}>Try again</BusyButton>}
      </>}
      {error && <ErrorBox error={error} />}
      {answer && <ExplainBody answer={answer} />}
    </div>
  );
}

function ExplainBody({ answer }) {
  return <>
    {paragraphs(answer.sentences).map((group, g) => <p key={g} className="explain-text">{group.map((x, i) =>
      x.fixed ? <b key={i}>{x.text} </b>
        : <span key={i} className={x.source === "rules" ? "by-rules" : ""}>{x.text} </span>)}</p>)}
    {answer.source === "local AI + rules" && <Note>Grey sentences failed a check twice, so they are shown as Q-Helios wrote them.</Note>}
    <details>
      <summary className="note">What the AI was given and how it was checked</summary>
      <div className="stack" style={{ marginTop: 8 }}>
        <div><b>Facts (from Q-Helios' engines):</b><ol className="note">{answer.facts.map((f, i) => <li key={i}>{f}</li>)}</ol></div>
        <div><b>Checks on every sentence:</b><ul className="note">{answer.checks.map((c, i) => <li key={i}>{c}</li>)}</ul></div>
        {answer.problems.length > 0 && <div><b>Not used:</b><ul className="note">{answer.problems.map((p, i) => <li key={i}>{p}</li>)}</ul></div>}
      </div>
    </details>
    <Note>{answer.note}</Note>
  </>;
}

const EXPLAINED = { yes: ["good", "Price move explains it"], mostly: ["warning", "Explains most of it"],
                    no: ["critical", "Not explained by the move"], "not re-run": ["", "Not re-run yet"] };

export function TradeWhyPanel({ strategyId }) {
  const list = useApi(`/explain/strategies/${strategyId}/trades`);
  const [open, setOpen] = useState(null);
  const [answer, setAnswer] = useState(null);
  const [error, setError] = useState(null);
  useEffect(() => { setOpen(null); setAnswer(null); }, [strategyId]);

  const show = async k => {
    setOpen(k); setAnswer(null); setError(null);
    try { setAnswer(await api(`/explain/strategies/${strategyId}/trades/${k}`)); } catch (e) { setError(e); }
  };
  const d = list.data;
  return (
    <div className="stack">
      <div className="card">
        <h3>Why each trade made or lost money</h3>
        <p className="note">Each of its newest finished trades, re-run by Q-Helios with the coin's real price move while it was open.
          If the re-run lands where Delta's result did, the price move explains it; if not, something Q-Helios can't see
          (a stop-loss exit, fees, slippage) made the difference. Click a trade to read it in plain English.</p>
        {list.error && <ErrorBox error={list.error} />}
        {!d && !list.error && <div className="skeleton" />}
        {d && <>
          <div className="tiles">
            <div className="card tile"><div className="big num">{d.counts.yes}</div><div className="what">explained by the price move</div></div>
            <div className="card tile"><div className="big num">{d.counts.mostly}</div><div className="what">mostly explained</div></div>
            <div className="card tile"><div className="big num">{d.counts.no}</div><div className="what">not explained by the move</div></div>
          </div>
          <div className="scroll"><table><tbody>
            <tr><th>Opened (UTC)</th><th>Held</th><th className="r">Coin moved</th><th className="r">Delta's result</th>
              <th className="r">Q-Helios re-run</th><th>Verdict</th></tr>
            {d.trades.map(t => <tr key={t.index} style={{ cursor: "pointer" }} aria-selected={open === t.index}
              className={open === t.index ? "selected" : ""} onClick={() => show(t.index)}>
              <td><a href="#" onClick={e => e.preventDefault()}>{t.opened_at.slice(0, 16).replace("T", " ")}</a></td>
              <td className="num">{t.hours.toFixed(1)} h</td>
              <td className="r num">{pct(t.move_pct)}</td>
              <td className="r num">{pct(t.roi_pct, 2)}</td>
              <td className="r num">{pct(t.engine_pct, 2)}</td>
              <td><Badge kind={EXPLAINED[t.explained][0]}>{EXPLAINED[t.explained][1]}</Badge></td></tr>)}
          </tbody></table></div>
          <Note>{d.note}</Note>
        </>}
      </div>
      {open !== null && <div className="card stack explain">
        <div className="row" style={{ justifyContent: "space-between" }}>
          <h3 style={{ margin: 0 }}>This trade in plain English</h3>
          {answer && <Badge kind={answer.source === "rules" ? "" : "good"}>
            {answer.source === "rules" ? "Written by Q-Helios rules" : `Written by local AI (${answer.model}), every number checked`}</Badge>}
        </div>
        {!answer && !error && <div className="row"><span className="spin" /><span className="note">Writing it… (the 3 newest are ready; older ones take a few seconds)</span></div>}
        {error && <ErrorBox error={error} />}
        {answer && <ExplainBody answer={answer} />}
      </div>}
    </div>
  );
}
=======
import { useEffect, useState } from "react";
import { api, pct } from "../api.js";
import { Badge, BusyButton, ErrorBox, Note, useApi } from "./ui.jsx";

function paragraphs(sentences) {
  const out = [];
  for (const x of sentences) { if (x.fixed || !out.length) out.push([]); out[out.length - 1].push(x); }
  return out;
}

export function ExplainPanel({ strategyId }) {
  const status = useApi("/explain/status");
  const [answer, setAnswer] = useState(null);
  const [error, setError] = useState(null);
  useEffect(() => {
    let alive = true;
    setAnswer(null); setError(null);
    api(`/explain/strategies/${strategyId}`).then(a => alive && setAnswer(a)).catch(e => alive && setError(e));
    return () => { alive = false; };
  }, [strategyId]);

  const write = async () => {
    setError(null);
    try { setAnswer(await api(`/explain/strategies/${strategyId}`)); } catch (e) { setError(e); }
  };
  const ready = status.data?.running && status.data?.has_model;

  return (
    <div className="card stack explain">
      <div className="row" style={{ justifyContent: "space-between" }}>
        <h3 style={{ margin: 0 }}>In plain English</h3>
        {answer && <Badge kind={answer.source === "rules" ? "" : "good"}>
          {answer.source === "rules" ? "Written by Q-Helios rules" : `Written by local AI (${answer.model}), every number checked`}</Badge>}
      </div>
      {!answer && <>
        <Note>A language model running on this computer rewords this strategy's numbers in simple words. It can only reword:
          each sentence is checked against Q-Helios' own fact (same numbers, same direction, no advice) before you see it.</Note>
        {!error && <div className="row"><span className="spin" /><span className="note">{status.data && !ready
          ? (status.data.running ? `Ollama is running but doesn't have ${status.data.model}: you'll get the rules' wording.`
            : "The local model (Ollama) isn't running: you'll get the rules' wording.")
          : "Reading the explanation… (if the numbers changed in the last few minutes it is being written now, about 10 s)"}</span></div>}
        {error && <BusyButton onClick={write}>Try again</BusyButton>}
      </>}
      {error && <ErrorBox error={error} />}
      {answer && <ExplainBody answer={answer} />}
    </div>
  );
}

function ExplainBody({ answer }) {
  return <>
    {paragraphs(answer.sentences).map((group, g) => <p key={g} className="explain-text">{group.map((x, i) =>
      x.fixed ? <b key={i}>{x.text} </b>
        : <span key={i} className={x.source === "rules" ? "by-rules" : ""}>{x.text} </span>)}</p>)}
    {answer.source === "local AI + rules" && <Note>Grey sentences failed a check twice, so they are shown as Q-Helios wrote them.</Note>}
    <details>
      <summary className="note">What the AI was given and how it was checked</summary>
      <div className="stack" style={{ marginTop: 8 }}>
        <div><b>Facts (from Q-Helios' engines):</b><ol className="note">{answer.facts.map((f, i) => <li key={i}>{f}</li>)}</ol></div>
        <div><b>Checks on every sentence:</b><ul className="note">{answer.checks.map((c, i) => <li key={i}>{c}</li>)}</ul></div>
        {answer.problems.length > 0 && <div><b>Not used:</b><ul className="note">{answer.problems.map((p, i) => <li key={i}>{p}</li>)}</ul></div>}
      </div>
    </details>
    <Note>{answer.note}</Note>
  </>;
}

const EXPLAINED = { yes: ["good", "Price move explains it"], mostly: ["warning", "Explains most of it"],
                    no: ["critical", "Not explained by the move"], "not re-run": ["", "Not re-run yet"] };

export function TradeWhyPanel({ strategyId }) {
  const list = useApi(`/explain/strategies/${strategyId}/trades`);
  const [open, setOpen] = useState(null);
  const [answer, setAnswer] = useState(null);
  const [error, setError] = useState(null);
  useEffect(() => { setOpen(null); setAnswer(null); }, [strategyId]);

  const show = async k => {
    setOpen(k); setAnswer(null); setError(null);
    try { setAnswer(await api(`/explain/strategies/${strategyId}/trades/${k}`)); } catch (e) { setError(e); }
  };
  const d = list.data;
  return (
    <div className="stack">
      <div className="card">
        <h3>Why each trade made or lost money</h3>
        <p className="note">Each of its newest finished trades, re-run by Q-Helios with the coin's real price move while it was open.
          If the re-run lands where Delta's result did, the price move explains it; if not, something Q-Helios can't see
          (a stop-loss exit, fees, slippage) made the difference. Click a trade to read it in plain English.</p>
        {list.error && <ErrorBox error={list.error} />}
        {!d && !list.error && <div className="skeleton" />}
        {d && <>
          <div className="tiles">
            <div className="card tile"><div className="big num">{d.counts.yes}</div><div className="what">explained by the price move</div></div>
            <div className="card tile"><div className="big num">{d.counts.mostly}</div><div className="what">mostly explained</div></div>
            <div className="card tile"><div className="big num">{d.counts.no}</div><div className="what">not explained by the move</div></div>
          </div>
          <div className="scroll"><table><tbody>
            <tr><th>Opened (UTC)</th><th>Held</th><th className="r">Coin moved</th><th className="r">Delta's result</th>
              <th className="r">Q-Helios re-run</th><th>Verdict</th></tr>
            {d.trades.map(t => <tr key={t.index} style={{ cursor: "pointer" }} aria-selected={open === t.index}
              className={open === t.index ? "selected" : ""} onClick={() => show(t.index)}>
              <td><a href="#" onClick={e => e.preventDefault()}>{t.opened_at.slice(0, 16).replace("T", " ")}</a></td>
              <td className="num">{t.hours.toFixed(1)} h</td>
              <td className="r num">{pct(t.move_pct)}</td>
              <td className="r num">{pct(t.roi_pct, 2)}</td>
              <td className="r num">{pct(t.engine_pct, 2)}</td>
              <td><Badge kind={EXPLAINED[t.explained][0]}>{EXPLAINED[t.explained][1]}</Badge></td></tr>)}
          </tbody></table></div>
          <Note>{d.note}</Note>
        </>}
      </div>
      {open !== null && <div className="card stack explain">
        <div className="row" style={{ justifyContent: "space-between" }}>
          <h3 style={{ margin: 0 }}>This trade in plain English</h3>
          {answer && <Badge kind={answer.source === "rules" ? "" : "good"}>
            {answer.source === "rules" ? "Written by Q-Helios rules" : `Written by local AI (${answer.model}), every number checked`}</Badge>}
        </div>
        {!answer && !error && <div className="row"><span className="spin" /><span className="note">Writing it… (the 3 newest are ready; older ones take a few seconds)</span></div>}
        {error && <ErrorBox error={error} />}
        {answer && <ExplainBody answer={answer} />}
      </div>}
    </div>
  );
}
>>>>>>> 6488a95ea83919792cde70b174690809fc3504c8
