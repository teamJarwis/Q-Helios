import { ErrorBox, Note, useApi } from "../components/ui.jsx";

export default function Wording() {
  const w = useApi("/wording");
  return (
    <section>
      <h2>Wording for legal review</h2>
      <p className="lead">Every fixed sentence Q-Helios shows customers, read from the same code the pages use.</p>
      {w.error && <ErrorBox error={w.error} />}
      {w.data && <>
        <div className="card"><table><thead><tr><th>#</th><th>Where</th><th>Shown on</th><th>Sentence</th></tr></thead><tbody>
          {w.data.sentences.map((s, i) => <tr key={i}><td>{i + 1}</td><td>{s.where}</td><td className="note">{s.shown_on}</td><td>{s.text}</td></tr>)}
        </tbody></table></div>
        <Note>{w.data.note}</Note>
      </>}
    </section>
  );
}
