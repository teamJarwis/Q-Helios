import { Children, createContext, useCallback, useContext, useEffect, useLayoutEffect, useRef, useState } from "react";
import { createPortal } from "react-dom";
import { api } from "../api.js";
import Icon from "./Icons.jsx";

export function useApi(path) {
  const [state, setState] = useState({ data: null, error: null, loading: !!path });
  const [tick, setTick] = useState(0);
  useEffect(() => {
    if (!path) { setState({ data: null, error: null, loading: false }); return; }
    let alive = true;
    setState(s => ({ ...s, loading: true, error: null }));
    api(path).then(data => alive && setState({ data, error: null, loading: false }))
             .catch(error => alive && setState({ data: null, error, loading: false }));
    return () => { alive = false; };
  }, [path, tick]);
  return { ...state, reload: useCallback(() => setTick(t => t + 1), []) };
}

export function Loaded({ result, children, skeletons = 1 }) {
  if (result.loading && !result.data) return <>{Array.from({ length: skeletons }, (_, i) => <div key={i} className="skeleton" />)}</>;
  if (result.error) return <ErrorBox error={result.error} />;
  if (!result.data) return null;
  return children(result.data);
}

export const ErrorBox = ({ error }) => <div className="errbox" role="alert">{error?.message || String(error)}</div>;
export const Empty = ({ children, style }) => <div className="empty" style={style}>{children}</div>;
export const Note = ({ children, style }) => <div className="note" style={style}>{children}</div>;

export const InShort = ({ children }) => (
  <div className="inshort" role="note"><span className="inshort-k">In short</span><div>{children}</div></div>
);

export const HowItWorks = ({ title = "How this works", children, open = false }) => (
  <details className="how" open={open}><summary>{title}</summary><div className="how-body">{children}</div></details>
);

export function Dm({ children }) {
  return typeof children === "number" ? String(children) : children;
}

export function Tile({ big, what, info }) {
  return (
    <div className="tile">
      <div className="big num"><Dm>{big}</Dm></div><div className="what">{what}</div>
      {info && <InfoChip title={info.title}>{info.body}</InfoChip>}
    </div>
  );
}

export function BusyButton({ onClick, children, className = "btn", ...rest }) {
  const [busy, setBusy] = useState(false);
  const mounted = useRef(true);
  useEffect(() => () => { mounted.current = false; }, []);
  return (
    <button className={className} disabled={busy || rest.disabled} {...rest}
      onClick={async e => { setBusy(true); try { await onClick(e); } finally { if (mounted.current) setBusy(false); } }}>
      {busy ? <><span className="spin" /> Working…</> : children}
    </button>
  );
}

export function Seg({ options, value, onChange, label }) {
  const ref = useRef(null);
  return (
    <div className="seg" role="group" aria-label={label} ref={ref}>
      <Lens root={ref} dep={value} />
      {options.map(([v, t]) => <button key={v} type="button" aria-pressed={v === value} onClick={() => onChange(v)}>{t}</button>)}
    </div>
  );
}

export function Lens({ root, dep }) {
  const [box, setBox] = useState(null);
  const measure = useCallback(() => {
    const el = root.current?.querySelector('[aria-current="page"], [aria-pressed="true"]');
    setBox(el ? { x: el.offsetLeft, w: el.offsetWidth, y: el.offsetTop, h: el.offsetHeight } : null);
  }, [root]);
  useLayoutEffect(measure, [measure, dep]);
  useEffect(() => {
    if (!root.current || !window.ResizeObserver) return;
    const ro = new ResizeObserver(measure); ro.observe(root.current);
    document.fonts?.ready.then(measure);
    return () => ro.disconnect();
  }, [root, measure]);
  return <span className={"lens" + (box ? " on" : "")} aria-hidden="true" style={box ? { transform: `translateX(${box.x}px)`, width: box.w, top: box.y, height: box.h, bottom: "auto" } : undefined} />;
}

export function Mercury({ checked, onChange, label }) {
  return (
    <span className="mq">
      <input type="checkbox" role="switch" checked={checked} aria-label={label} onChange={e => onChange(e.target.checked)} />
      <span className="mq-track" /><span className="mq-goo"><i /><i /></span><span className="mq-spec" />
    </span>
  );
}

export function Defs() {
  return (
    <svg width="0" height="0" style={{ position: "absolute" }} aria-hidden="true" focusable="false">
      <filter id="qh-goo" x="-20%" y="-50%" width="140%" height="200%" colorInterpolationFilters="sRGB">
        <feGaussianBlur in="SourceGraphic" stdDeviation="3.2" result="b" />
        <feColorMatrix in="b" values="1 0 0 0 0  0 1 0 0 0  0 0 1 0 0  0 0 0 22 -9" />
      </filter>
      <filter id="qh-lens" x="0" y="0" width="100%" height="100%">
        <feTurbulence type="fractalNoise" baseFrequency="0.011 0.018" numOctaves="2" seed="7" result="n" />
        <feDisplacementMap in="SourceGraphic" in2="n" scale="14" xChannelSelector="R" yChannelSelector="G" />
      </filter>
    </svg>
  );
}

const reduced = () => matchMedia("(prefers-reduced-motion: reduce)").matches;

export function MorphSheet({ trigger, title, children, width = 440, mode = "dropdown", className = "" }) {
  const [phase, setPhase] = useState("closed");
  const trig = useRef(null), sheet = useRef(null), from = useRef(""), anim = useRef(null);
  const mounted = phase !== "closed";
  const open = useCallback(() => setPhase(p => (p === "closed" ? "opening" : p)), []);
  const close = useCallback(() => {
    setPhase(p => (p === "open" || p === "opening" ? "closing" : p));
  }, []);

  useLayoutEffect(() => {
    if (phase !== "opening") return;
    const el = sheet.current, trg = trig.current.getBoundingClientRect();
    const anchorEl = mode === "center" ? trig.current : (trig.current.closest(".pill, .dock") || trig.current);
    const tr = anchorEl.getBoundingClientRect();
    const vw = innerWidth, vh = innerHeight, W = Math.min(Math.max(width, mode === "center" ? 0 : tr.width), vw - 20);
    el.style.width = W + "px";
    const H = Math.min(el.offsetHeight, vh - 24);
    let left, top;
    if (mode === "center") { left = (vw - W) / 2; top = Math.max(12, (vh - H) / 2); }
    else {
      left = Math.min(Math.max(10, tr.right - W), vw - W - 10);
      top = tr.top > vh / 2 ? Math.max(12, tr.bottom - H) : Math.max(12, Math.min(tr.top, vh - H - 12));
    }
    el.style.left = left + "px"; el.style.top = top + "px";
    const r = el.getBoundingClientRect();
    const rad = parseFloat(getComputedStyle(anchorEl).borderTopLeftRadius) || 20;
    if (mode !== "center") {
      el.dataset.anchor = tr.top > vh / 2 ? "bottom" : "top";
      el.style.setProperty("--cx", trg.left - r.left + "px"); el.style.setProperty("--cy", trg.top - r.top + "px");
      el.style.setProperty("--cw", trg.width + "px"); el.style.setProperty("--ch", trg.height + "px");
      el.style.setProperty("--cr", r.right - trg.left + "px"); el.style.setProperty("--cb", r.bottom - trg.top + "px");
    }
    from.current = `inset(${tr.top - r.top}px ${r.right - tr.right}px ${r.bottom - tr.bottom}px ${tr.left - r.left}px round ${Math.min(rad, tr.height / 2)}px)`;
    const to = "inset(0px 0px 0px 0px round 30px)";
    anim.current?.cancel();
    if (!reduced()) {
      anim.current = el.animate([{ clipPath: from.current }, { clipPath: to }], { duration: 640, easing: "cubic-bezier(.16,1,.3,1)" });
    }
    setPhase("open");
    (el.querySelector("[data-autofocus]") || el.querySelector(".sheet-close"))?.focus({ preventScroll: true });
  }, [phase, width, mode]);

  useLayoutEffect(() => {
    if (phase !== "closing") return;
    const el = sheet.current;
    anim.current?.cancel();
    if (!el || reduced()) { setPhase("closed"); trig.current?.focus({ preventScroll: true }); return; }
    anim.current = el.animate([{ clipPath: "inset(0px 0px 0px 0px round 30px)" }, { clipPath: from.current }], { duration: 420, easing: "cubic-bezier(.5,0,.2,1)", fill: "forwards" });
    anim.current.onfinish = () => { setPhase("closed"); trig.current?.focus({ preventScroll: true }); };
  }, [phase]);

  useEffect(() => {
    if (!mounted) return;
    const key = e => {
      if (e.key === "Escape") close();
      if (e.key === "Tab" && sheet.current) {
        const f = [...sheet.current.querySelectorAll('a[href], button:not([disabled]), input, select, textarea')];
        if (!f.length) return;
        const first = f[0], last = f[f.length - 1];
        if (e.shiftKey && document.activeElement === first) { e.preventDefault(); last.focus(); }
        else if (!e.shiftKey && document.activeElement === last) { e.preventDefault(); first.focus(); }
      }
    };
    addEventListener("keydown", key);
    return () => removeEventListener("keydown", key);
  }, [mounted, close]);

  const shown = phase === "open" || phase === "opening";
  return (
    <>
      {trigger({ ref: trig, open, expanded: mounted })}
      {mounted && createPortal(
        <>
          <div className={"scrim" + (mode === "center" && shown ? " open" : "")} style={mode === "center" ? undefined : { background: "transparent", backdropFilter: "none", WebkitBackdropFilter: "none" }} onClick={close} />
          <div ref={sheet} className={"sheet " + className + (shown ? " open" : "")} role="dialog" aria-label={title} aria-modal={mode === "center" || undefined}>
            <button type="button" className={"sheet-close" + (mode === "center" ? "" : " merged")} onClick={close} aria-label="Close"><Icon name="close" size={16} /></button>
            <div className="sheet-body">
              {title && <h3>{title}</h3>}
              {typeof children === "function" ? children({ close }) : children}
            </div>
          </div>
        </>, document.body)}
    </>
  );
}

export function InfoChip({ title, children }) {
  return (
    <span className="info">
      <MorphSheet title={title} width={400} mode="center" trigger={({ ref, open, expanded }) =>
        <button type="button" ref={ref} onClick={open} aria-expanded={expanded} aria-label={"What is: " + title} className="btn small ghost icon" data-morph-open={expanded}>
          <Icon name="info" size={16} /></button>}>
        <div className="stack">{children}</div>
      </MorphSheet>
    </span>
  );
}

export function Badge({ kind = "", children }) {
  return <span className={"badge " + kind}>{children}</span>;
}

export function RiskBadge({ es99 }) {
  if (es99 == null) return <Badge>No number</Badge>;
  if (es99 <= -50) return <Badge kind="critical">Very high risk</Badge>;
  if (es99 <= -25) return <Badge kind="serious">High risk</Badge>;
  if (es99 <= -10) return <Badge kind="warning">Medium risk</Badge>;
  return <Badge kind="good">Lower risk</Badge>;
}

export function SliderView({ value, strategy }) {
  if (value == null) return null;
  return (
    <div className="slider"><span className="note">Delta's stop-loss slider for {strategy}:</span>
      <input type="range" min="5" max="95" step="1" value={value} disabled aria-label={`Stop-loss to set: ${value}%`} />
      <b className="num">{value}%</b></div>
  );
}

export function Tooltip() {
  const ref = useRef(null);
  const [text, setText] = useState("");
  useEffect(() => {
    const move = e => {
      const t = e.target.closest?.("[data-tip]");
      const el = ref.current;
      if (!t) { el.style.opacity = 0; return; }
      setText(t.dataset.tip);
      const r = el.getBoundingClientRect();
      el.style.left = Math.min(e.clientX + 14, innerWidth - r.width - 8) + "px";
      el.style.top = Math.min(e.clientY + 14, innerHeight - r.height - 8) + "px";
      el.style.opacity = 1;
    };
    document.addEventListener("pointermove", move);
    return () => document.removeEventListener("pointermove", move);
  }, []);
  return <div id="tip" ref={ref} role="tooltip">{text.split("\n").map((l, i) => <span key={i} className="line">{l}</span>)}</div>;
}

const ToastContext = createContext(() => {});
export const useToast = () => useContext(ToastContext);
export function ToastProvider({ children }) {
  const [msg, setMsg] = useState(""); const [show, setShow] = useState(false);
  const timer = useRef();
  const toast = useCallback(m => {
    setMsg(m); setShow(true); clearTimeout(timer.current);
    timer.current = setTimeout(() => setShow(false), 3200);
  }, []);
  return (
    <ToastContext.Provider value={toast}>
      {children}
      <div className={"toast" + (show ? " show" : "")} role="status">{msg}</div>
    </ToastContext.Provider>
  );
}

export function Select({ value, defaultValue, onChange, children, disabled, style, className = "", "aria-label": ariaLabel, id }) {
  const options = Children.toArray(children).filter(c => c && c.type === "option").map(c => {
    const label = Children.toArray(c.props.children).join("");
    return { value: String(c.props.value ?? label), label, disabled: !!c.props.disabled };
  });
  const [inner, setInner] = useState(defaultValue ?? "");
  const current = String(value !== undefined ? (value ?? "") : inner);
  const picked = options.find(o => o.value === current);
  const [open, setOpen] = useState(false);
  const [hi, setHi] = useState(0);
  const [box, setBox] = useState(null);
  const btn = useRef(null), list = useRef(null), typed = useRef({ s: "", t: 0 });

  const openList = () => {
    if (disabled) return;
    const r = btn.current.getBoundingClientRect();
    const below = innerHeight - r.bottom, want = Math.min(320, options.length * 40 + 12);
    const up = below < want + 16 && r.top > below;
    setBox({ left: r.left, minWidth: r.width, ...(up ? { bottom: innerHeight - r.top + 8, maxHeight: Math.min(320, r.top - 16) } : { top: r.bottom + 8, maxHeight: Math.min(320, below - 16) }) });
    setHi(Math.max(0, options.findIndex(o => o.value === current)));
    setOpen(true);
  };
  const pick = o => {
    if (!o || o.disabled) return;
    setOpen(false); btn.current?.focus();
    if (value === undefined) setInner(o.value);
    if (o.value !== current && onChange) onChange({ target: { value: o.value }, currentTarget: { value: o.value } });
  };
  useEffect(() => {
    if (!open) return;
    const away = e => { if (!list.current?.contains(e.target) && !btn.current?.contains(e.target)) setOpen(false); };
    const close = e => { if (!list.current?.contains(e.target)) setOpen(false); };
    document.addEventListener("pointerdown", away);
    addEventListener("resize", close); addEventListener("scroll", close, true);
    return () => { document.removeEventListener("pointerdown", away); removeEventListener("resize", close); removeEventListener("scroll", close, true); };
  }, [open]);
  useEffect(() => { if (open) list.current?.querySelector('[data-hi="true"]')?.scrollIntoView({ block: "nearest" }); }, [open, hi]);

  const key = e => {
    const last = options.length - 1;
    if (!open) { if (["Enter", " ", "ArrowDown", "ArrowUp"].includes(e.key)) { e.preventDefault(); openList(); } return; }
    if (e.key === "Escape") { e.preventDefault(); setOpen(false); }
    else if (e.key === "ArrowDown") { e.preventDefault(); setHi(h => Math.min(last, h + 1)); }
    else if (e.key === "ArrowUp") { e.preventDefault(); setHi(h => Math.max(0, h - 1)); }
    else if (e.key === "Home") { e.preventDefault(); setHi(0); }
    else if (e.key === "End") { e.preventDefault(); setHi(last); }
    else if (e.key === "Enter" || e.key === " ") { e.preventDefault(); pick(options[hi]); }
    else if (e.key === "Tab") setOpen(false);
    else if (e.key.length === 1) {
      const t = typed.current, now = Date.now();
      t.s = (now - t.t > 700 ? "" : t.s) + e.key.toLowerCase(); t.t = now;
      const at = options.findIndex(o => o.label.toLowerCase().startsWith(t.s));
      if (at >= 0) setHi(at);
    }
  };
  return (
    <>
      <button type="button" id={id} ref={btn} className={"sel-btn " + className} style={style} disabled={disabled}
        aria-haspopup="listbox" aria-expanded={open} aria-label={ariaLabel} onClick={() => open ? setOpen(false) : openList()} onKeyDown={key}>
        <span className="sel-text">{picked ? picked.label : (options[0]?.label ?? "")}</span>
        <svg className="sel-chev" width="12" height="8" viewBox="0 0 12 8" aria-hidden="true"><path d="M1 1.5l5 5 5-5" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" /></svg>
      </button>
      {open && createPortal(
        <div ref={list} className="sel-pop" role="listbox" style={box} onKeyDown={key}>
          {options.map((o, i) => (
            <div key={o.value + i} role="option" aria-selected={o.value === current} aria-disabled={o.disabled || undefined}
              data-hi={i === hi} className="sel-opt" onPointerEnter={() => setHi(i)} onClick={() => pick(o)}>
              <span>{o.label}</span>{o.value === current && <Icon name="check" size={14} />}
            </div>))}
        </div>, document.body)}
    </>
  );
}
