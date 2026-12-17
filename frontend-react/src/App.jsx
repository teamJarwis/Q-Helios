import { createContext, lazy, Suspense, useCallback, useContext, useEffect, useMemo, useRef, useState } from "react";
import { api, authHeaders, inrRate, pct, setInrRate, setKey, when } from "./api.js";
import { Defs, Lens, Mercury, MorphSheet, ToastProvider, Tooltip, useApi } from "./components/ui.jsx";
import Icon, { Mark } from "./components/Icons.jsx";
import { DockGlyph, DockProvider, DockTip, useMagDock } from "./components/MagDock.jsx";
import Overview from "./pages/Overview.jsx";
import Strategies from "./pages/Strategies.jsx";
import StrategyDetail from "./pages/StrategyDetail.jsx";
import Check from "./pages/Check.jsx";
import HowAI from "./pages/HowAI.jsx";
import ForDelta from "./pages/ForDelta.jsx";
import Portfolio from "./pages/Portfolio.jsx";
import AboutStops from "./pages/AboutStops.jsx";
import Alarms from "./pages/Alarms.jsx";
import { EmbedLabel } from "./components/Label.jsx";
import { TourBar, TourButton } from "./components/Tour.jsx";
import { DeltaKeyPopup } from "./components/DeltaKeyPopup.jsx";
const lazyPage = load => lazy(() => load().then(m => { sessionStorage.removeItem("qh_chunk_reload"); return m; }).catch(err => {
  if (!sessionStorage.getItem("qh_chunk_reload")) { sessionStorage.setItem("qh_chunk_reload", "1"); location.reload(); return new Promise(() => {}); }
  sessionStorage.removeItem("qh_chunk_reload");
  return { default: () => <div className="errbox" role="alert">This page couldn't be loaded ({err.message}). Reload the page to try again.</div> };
}));
const Builder = lazyPage(() => import("./pages/Builder.jsx"));
const Subscribers = lazyPage(() => import("./pages/Subscribers.jsx"));
const Rules = lazyPage(() => import("./pages/Rules.jsx"));
const Marketplace = lazyPage(() => import("./pages/Marketplace.jsx"));
const Scenarios = lazyPage(() => import("./pages/Scenarios.jsx"));
const Prices = lazyPage(() => import("./pages/Prices.jsx"));
const Accuracy = lazyPage(() => import("./pages/Accuracy.jsx"));
const Survey = lazyPage(() => import("./pages/Survey.jsx"));
const Wording = lazyPage(() => import("./pages/Wording.jsx"));
const MyDelta = lazyPage(() => import("./pages/MyDelta.jsx"));
const MyAccount = lazyPage(() => import("./pages/MyAccount.jsx"));
const Brief = lazyPage(() => import("./pages/Brief.jsx"));
const Compare = lazyPage(() => import("./pages/Compare.jsx"));
const Checklist = lazyPage(() => import("./pages/Checklist.jsx"));

const PAGES = [
  ["overview", "Overview", Overview],
  ["check", "Check before you subscribe", Check],
  ["strategies", "Strategies", Strategies],
  ["delta", "For Delta", ForDelta],
  ["ai", "How the AI works", HowAI],
  ["my-delta", "My Delta account", MyDelta, "Act on Delta"],
  ["my-account", "Analyze my own account", MyAccount, "Act on Delta"],
  ["about-stops", "How to set your stop-loss", AboutStops, "Act on Delta"],
  ["rules", "Your rules & stops", Rules, "Act on Delta"],
  ["brief", "Daily brief", Brief, "Act on Delta"],
  ["checklist", "Checklist to print", Checklist, "Act on Delta"],
  ["compare", "Compare strategies", Compare, "Compare & proof"],
  ["alarms", "Is it acting differently?", Alarms, "Compare & proof"],
  ["accuracy", "How accurate is it?", Accuracy, "Compare & proof"],
  ["portfolio", "My portfolio", Portfolio, "All tools"],
  ["builder", "Build a portfolio", Builder, "All tools"],
  ["marketplace", "Risk across the Marketplace", Marketplace, "All tools"],
  ["scenarios", "The bad days we test", Scenarios, "All tools"],
  ["prices", "Prices", Prices, "All tools"],
  ["subscribers", "Subscribers", Subscribers, "All tools"],
  ["survey", "Trader survey", Survey, "All tools"],
  ["wording", "Wording (legal)", Wording, "All tools"],
];

const SHORT = { overview: ["Overview", "sun", "Home"], check: ["Check", "shield", "Check"], strategies: ["Strategies", "layers", "Cards"], delta: ["For Delta", "delta", "Delta"], ai: ["How AI works", "spark", "AI"], "my-delta": ["My Delta", "wallet", "My Delta"] };
const MAIN = 6;
const parseHash = () => location.hash.replace(/^#\/?/, "").split("/").filter(Boolean);
export const go = path => { location.hash = "#/" + path; };

const DataContext = createContext(null);
export const useData = () => useContext(DataContext);

function useSharedData() {
  const [strategies, setStrategies] = useState([]);
  const [scenarios, setScenarios] = useState([]);
  const [error, setError] = useState(null);
  const [holdings, setHoldingsRaw] = useState(() => {
    try { return JSON.parse(localStorage.getItem("qh-holdings")) || []; } catch { return []; }
  });
  const setHoldings = useCallback(h => setHoldingsRaw(prev => {
    const next = typeof h === "function" ? h(prev) : h;
    localStorage.setItem("qh-holdings", JSON.stringify(next));
    return next;
  }), []);
  const reloadStrategies = useCallback(() => api("/strategies?limit=200").then(setStrategies).catch(setError), []);
  const reloadScenarios = useCallback(() => api("/scenarios?limit=500").then(setScenarios).catch(setError), []);
  useEffect(() => { reloadStrategies(); reloadScenarios(); }, [reloadStrategies, reloadScenarios]);
  return useMemo(() => {
    const byId = Object.fromEntries(strategies.map(s => [s.id, s]));
    return {
      strategies, scenarios, error, byId, holdings, setHoldings, reloadScenarios, reloadStrategies,
      strategyName: id => byId[id]?.name || `Strategy ${id}`,
      shocksById: Object.fromEntries(scenarios.map(s => [s.id, s.shocks])),
      addHolding: (id, amount = 300, stop = null) => setHoldings(h =>
        h.some(x => x.strategy_id === id) ? h : [...h, { strategy_id: id, amount_usd: amount, stop_loss_pct: stop }]),
    };
  }, [strategies, scenarios, error, holdings, setHoldings, reloadScenarios, reloadStrategies]);
}

function DbStatus() {
  const [s, setS] = useState({ ok: null, text: "Checking…", title: "" });
  useEffect(() => {
    api("/status").then(d => d.database === "ok"
        ? setS({ ok: true, text: "Database connected", title: `${d.postgres_version} · checked ${d.age_s} s ago` })
        : setS({ ok: false, text: "Database offline", title: "The server can't reach the database right now." }))
      .catch(e => setS({ ok: false, text: "Database offline", title: e.message }));
  }, []);
  return <span className="status" title={s.title} role="status"><span className={"dot " + (s.ok === true ? "ok" : s.ok === false ? "bad" : "")} /><span className="txt">{s.text}</span></span>;
}

function Logo() {
  return <a className="logo" href="#/overview" aria-label="Q-Helios, home"><Mark size={30} />Q-Helios</a>;
}

function Field() {
  return <div className="field" aria-hidden="true" />;
}

function Ticker() {
  const { strategyName } = useData();
  const cards = useApi("/risk-cards");
  const items = (cards.data || []).filter(c => c.es_99_pct != null).sort((a, b) => a.es_99_pct - b.es_99_pct).slice(0, 12);
  const row = (k, aria) => items.map(c => (
    <a key={k + c.strategy_id} href={"#/check/" + c.strategy_id} tabIndex={aria ? -1 : 0}>
      <span>{strategyName(c.strategy_id)}</span><b className="loss">{pct(c.es_99_pct, 0)}</b><span className="sep">on a 1-in-100 day</span></a>));
  const [paused, setPaused] = useState(() => sessionStorage.getItem("qh_ticker") === "paused");
  const toggle = () => { sessionStorage.setItem("qh_ticker", paused ? "on" : "paused"); setPaused(!paused); };
  return (
    <div className={"ticker" + (paused ? " paused" : "")} role="region" aria-label="Average loss on each strategy's worst 1 day in 100">
      <button type="button" className="ticker-pause" onClick={toggle} aria-pressed={paused}>
        {paused ? "Play" : "Pause"}<span className="sr-only"> the moving strip</span></button>
      <div className="track">
        {items.length ? <>{row("a", false)}<span aria-hidden="true" style={{ display: "contents" }}>{row("b", true)}</span></>
          : <span>Numbers only, never advice &nbsp;·&nbsp; Q-Helios crash test for Delta Exchange Algo Marketplace strategies &nbsp;·&nbsp; “no number” means not enough data, never a guess</span>}
      </div>
    </div>
  );
}

function More({ pages, current }) {
  const inside = pages.find(p => p[0] === current);
  return (
    <MorphSheet title="Everything else" width={360} trigger={({ ref, open, expanded }) =>
      <button type="button" ref={ref} onClick={open} aria-expanded={expanded} aria-haspopup="dialog" aria-current={inside ? "page" : undefined} data-morph-open={expanded}>
        <DockGlyph><Icon name="grid" /></DockGlyph><span className="lbl">{inside ? inside[1] : "More"}</span><span className="lbl-s" aria-hidden="true">More</span></button>}>
      {({ close }) => <nav aria-label="More pages" className="more-list">
        {pages.map(([key, title, , group], i) => <span key={key} style={{ display: "contents" }}>
          {group !== pages[i - 1]?.[3] && <div className="group" role="presentation">{group}</div>}
          <a href={"#/" + key} onClick={close} aria-current={current === key ? "page" : undefined}>{title}</a></span>)}
      </nav>}
    </MorphSheet>
  );
}

function Settings({ theme, setTheme }) {
  const r = inrRate();
  const [on, setOn] = useState(!!r), [rate, setRate] = useState(r ?? "");
  const [auth, setAuth] = useState(null), [key, setKeyText] = useState("");
  useEffect(() => { fetch("/auth/status", { headers: authHeaders() }).then(x => x.json()).then(setAuth).catch(() => {}); }, []);
  const saveRate = v => { const n = parseFloat(v); setInrRate(n > 0 && n < 1000 ? n : null); location.reload(); };
  return (
    <MorphSheet title="Settings" width={400} trigger={({ ref, open, expanded }) =>
      <button type="button" ref={ref} onClick={open} className="btn small ghost icon" aria-label="Settings" aria-expanded={expanded} aria-haspopup="dialog" data-morph-open={expanded}><Icon name="sliders" /></button>}>
      <div>
        <div className="setting"><div><b>Light mode</b><div className="note">Daylight glass instead of night glass.</div></div>
          <Mercury label="Light mode" checked={theme === "light"} onChange={v => setTheme(v ? "light" : "dark")} /></div>
        <div className="setting"><div><b>Show rupees</b><div className="note">Uses the ₹-per-$ rate Delta shows you. Never a rate we made up.</div></div>
          <Mercury label="Show rupees" checked={on} onChange={v => { setOn(v); if (!v) saveRate(""); }} /></div>
        {on && <form className="row" style={{ marginTop: 2 }} onSubmit={e => { e.preventDefault(); saveRate(rate); }}>
          <input type="number" step="0.01" min="1" max="999" placeholder="₹ per $1" aria-label="Rupees per dollar" value={rate} onChange={e => setRate(e.target.value)} style={{ width: 140 }} />
          <button className="btn small primary" type="submit">Save rate</button></form>}
        {auth?.enabled && <div className="setting" style={{ flexDirection: "column", alignItems: "stretch" }}>
          <div><b>Access key</b><div className="note">{auth.role && auth.role !== "public" ? `Signed in as ${auth.role}.` : auth.role === null ? "That key isn't valid. Sign in again." : "Delta or provider key, kept for this browser tab only."}</div></div>
          {auth.role && auth.role !== "public"
            ? <button className="btn small" onClick={() => { setKey(""); location.reload(); }}>Sign out</button>
            : <form className="row" onSubmit={e => { e.preventDefault(); if (key.trim()) { setKey(key.trim()); location.reload(); } }}>
                <input type="password" placeholder="Access key" aria-label="Access key" value={key} onChange={e => setKeyText(e.target.value)} style={{ flex: 1, minWidth: 0 }} />
                <button className="btn small primary" type="submit">Sign in</button></form>}
        </div>}
        <div className="row" style={{ marginTop: 12 }}>
          <a className="btn small" href="/docs" target="_blank" rel="noopener">API docs <Icon name="external" size={14} /></a>
        </div>
      </div>
    </MorphSheet>
  );
}

function useLook() {
  const sys = () => matchMedia("(prefers-color-scheme: light)").matches ? "light" : "dark";
  const [theme, setThemeRaw] = useState(() => localStorage.getItem("qh_theme") || sys());
  useEffect(() => { document.documentElement.dataset.theme = theme; }, [theme]);
  return { theme,
    setTheme: t => { localStorage.setItem("qh_theme", t); setThemeRaw(t); } };
}

function usePointerLight() {
  useEffect(() => {
    let raf = 0, ev = null;
    const run = () => {
      raf = 0; if (!ev) return;
      const root = document.documentElement.style;
      root.setProperty("--mx", ev.clientX + "px"); root.setProperty("--my", ev.clientY + "px");
      const el = ev.target.closest?.(".card, .pill, .dock, .tile, .summary");
      if (el) { const r = el.getBoundingClientRect(); el.style.setProperty("--px", ev.clientX - r.left + "px"); el.style.setProperty("--py", ev.clientY - r.top + "px"); }
    };
    const move = e => { ev = e; if (!raf) raf = requestAnimationFrame(run); };
    addEventListener("pointermove", move, { passive: true });
    return () => { removeEventListener("pointermove", move); cancelAnimationFrame(raf); };
  }, []);
}

export default function App() {
  const [route, setRoute] = useState(parseHash);
  useEffect(() => {
    const on = () => { setRoute(parseHash()); window.scrollTo(0, 0); };
    addEventListener("hashchange", on);
    return () => removeEventListener("hashchange", on);
  }, []);
  const data = useSharedData();
  const look = useLook();
  usePointerLight();
  const navRef = useRef(null);
  const dock = useMagDock();
  const [page, arg, extra] = route;
  if (page === "embed" && arg) return <EmbedLabel id={+arg} />;
  const known = PAGES.find(p => p[0] === page) ? page : "overview";
  let body;
  if (known === "strategies" && arg) body = <StrategyDetail id={+arg} tab={extra} />;
  else { const Page = PAGES.find(p => p[0] === known)[2]; body = <Page arg={arg} />; }

  return (
    <DataContext.Provider value={data}>
      <ToastProvider>
        <Defs />
        <a className="skip" href="#main" onClick={e => { e.preventDefault(); document.getElementById("main")?.focus(); }}>Skip to content</a>
        <Field />
        <Ticker />
        <header className="top">
          <div className="pill"><Logo /></div>
          <nav className="dock" aria-label="Sections" ref={navRef} {...dock.props}>
            <DockProvider value={dock.mouseX}>
              <Lens root={navRef} dep={known} />
              {PAGES.slice(0, MAIN).map(([key]) => (
                <a key={key} href={"#/" + key} aria-current={known === key ? "page" : undefined}
                  onPointerEnter={e => dock.showTip(e, PAGES.find(p => p[0] === key)[1])} onPointerLeave={dock.hideTip}>
                  <DockGlyph><Icon name={SHORT[key][1]} /></DockGlyph><span className="lbl">{SHORT[key][0]}</span><span className="lbl-s" aria-hidden="true">{SHORT[key][2]}</span>
                  {key === "strategies" && data.strategies.length > 0 && <span className="count">{data.strategies.length}</span>}
                </a>
              ))}
              <More pages={PAGES.slice(MAIN)} current={known} />
            </DockProvider>
            <DockTip tip={dock.tip} />
          </nav>
          <div className="pill tools"><DbStatus /><span className="tour-btn"><TourButton /></span><Settings {...look} /></div>
        </header>
        <main id="main" tabIndex={-1}>
          <div className="sr-only" aria-live="polite">{PAGES.find(p => p[0] === known)?.[1]} page</div>
          <DemoBanner />
          <TourBar />
          {data.error && <div className="errbox" style={{ marginBottom: 14 }}>{data.error.message}</div>}
          <div key={known + (arg || "")} className="page"><Suspense fallback={<div className="skeleton" style={{ minHeight: 160 }} />}>{body}</Suspense></div>
          <p className="disclaimer">Q-Helios never recommends a strategy or a trade. It acts on Delta only as you set it: orders reach
            Delta's demo account when you press confirm, or, if you switch the stop-loss autopilot on, as reduce-only
            stops by your own rules; a real account only through scripts/delta_stop_loss.py, when you run it. Crash-test percentages are of a $1,000 stake; risk labels and
            the risk desk turn them into % of the money put in, using each strategy's margin learned from its trades. “No number” means there wasn't enough data, and Q-Helios won't guess.</p>
        </main>
        <Tooltip />
        <DeltaKeyPopup />
      </ToastProvider>
    </DataContext.Provider>
  );
}

function DemoBanner() {
  const [st, setSt] = useState(null);
  useEffect(() => { fetch("/demo/status").then(r => r.json()).then(setSt).catch(() => {}); }, []);
  if (!st?.offline) return null;
  return <div className="demo-banner">Offline demo: every number here was recorded from the live system
    {st.saved_at ? ` on ${when(st.saved_at)}` : ""}.
    Nothing can be saved or sent to Delta until it's back online.</div>;
}
