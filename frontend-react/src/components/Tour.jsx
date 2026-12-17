import { useEffect, useState } from "react";
import { useData } from "../App.jsx";
import Icon from "./Icons.jsx";

const SHOWCASE = "XRP Directional";

export const TOUR = [
  { path: () => "overview", title: "The problem",
    say: "Delta's cards show the last 7 days. From Delta's own trades: most strategies looked fine on that card right before a week that lost 5% or more." },
  { path: s => "check" + (s ? "/" + s : ""), title: "Check before you subscribe",
    say: "For one strategy: what a bad day would cost, whether it still behaves like itself, what it falls together with, and your own limit." },
  { path: () => "delta", title: "For Delta",
    say: "The same engine as products for Delta: a risk label for every card, a risk desk for its team, a check before a strategy is listed." },
  { path: () => "ai", title: "Is it right?",
    say: "On trades it never saw, the crash engine lands inside its range about 9 times in 10. The early-warning tests that failed are shown too, as they came out." },
  { path: () => "rules", title: "Act on it",
    say: "A limit becomes a rule; a fired rule becomes a stop-loss on Delta (demo account), only when the trader confirms. Q-Helios never recommends." },
];

const read = () => { const v = sessionStorage.getItem("qh_tour"); return v == null ? null : +v; };

export function startTour(showcaseId) {
  sessionStorage.setItem("qh_tour", "0");
  sessionStorage.setItem("qh_tour_sid", showcaseId ?? "");
  location.hash = "#/" + TOUR[0].path();
  window.dispatchEvent(new Event("qh-tour"));
}

export function useShowcaseId() {
  const { strategies } = useData();
  return (strategies.find(s => s.name === SHOWCASE) || strategies[0])?.id;
}

export function TourButton({ big }) {
  const sid = useShowcaseId();
  return <button className={big ? "btn" : "btn small"} onClick={() => startTour(sid)}><Icon name="play" size={big ? 16 : 13} />3-minute tour</button>;
}

export function TourBar() {
  const [step, setStep] = useState(read);
  useEffect(() => {
    const on = () => setStep(read());
    window.addEventListener("qh-tour", on);
    return () => window.removeEventListener("qh-tour", on);
  }, []);
  if (step == null) return null;
  const sid = sessionStorage.getItem("qh_tour_sid") || "";
  const goTo = i => {
    if (i < 0 || i >= TOUR.length) { sessionStorage.removeItem("qh_tour"); setStep(null); if (i >= TOUR.length) location.hash = "#/overview"; return; }
    sessionStorage.setItem("qh_tour", String(i)); setStep(i);
    location.hash = "#/" + TOUR[i].path(sid);
  };
  const t = TOUR[step];
  return (
    <div className="tour" role="region" aria-label="Tour">
      <div className="tour-steps">{TOUR.map((x, i) =>
        <button key={i} className={i === step ? "on" : i < step ? "done" : ""} onClick={() => goTo(i)} title={x.title}>{i + 1}</button>)}</div>
      <div className="tour-text"><b>{t.title}{/[?.!]$/.test(t.title) ? "" : "."}</b> {t.say}</div>
      <div className="tour-nav">
        <button className="btn small ghost" onClick={() => goTo(step - 1)} disabled={step === 0}><Icon name="back" size={14} />Back</button>
        <button className="btn small primary" onClick={() => goTo(step + 1)}>{step === TOUR.length - 1 ? <>Finish<Icon name="check" size={14} /></> : <>Next<Icon name="arrow" size={14} /></>}</button>
        <button className="btn small ghost" onClick={() => goTo(-1)} aria-label="End the tour"><Icon name="close" size={14} /></button>
      </div>
    </div>
  );
}
