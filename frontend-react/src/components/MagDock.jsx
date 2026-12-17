import { createContext, useContext, useRef, useState } from "react";
import { AnimatePresence, motion, useMotionValue, useSpring, useTransform } from "motion/react";

const DockCtx = createContext(null);
const calm = () => typeof matchMedia === "function" && matchMedia("(prefers-reduced-motion: reduce)").matches;

export function useMagDock() {
  const mouseX = useMotionValue(Infinity);
  const [tip, setTip] = useState(null);
  const hovered = useRef(null);
  const props = {
    onPointerMove: e => {
      if (e.pointerType !== "mouse" || calm() || innerWidth <= 760) return;
      mouseX.set(e.clientX);
      const a = hovered.current;
      if (a) { const r = a.getBoundingClientRect(), n = a.closest("nav").getBoundingClientRect(); setTip(t => t && { ...t, x: r.left - n.left + r.width / 2 }); }
    },
    onPointerLeave: () => { mouseX.set(Infinity); hovered.current = null; setTip(null); },
  };
  const showTip = (e, label) => {
    const a = e.currentTarget, nav = a.closest("nav");
    hovered.current = a;
    const labelEl = a.querySelector(".lbl");
    const hidden = !labelEl || getComputedStyle(labelEl).display === "none";
    if (!hidden || a.getAttribute("aria-current") === "page") return setTip(null);
    const r = a.getBoundingClientRect(), n = nav.getBoundingClientRect();
    setTip({ label, x: r.left - n.left + r.width / 2 });
  };
  return { mouseX, props, showTip, hideTip: () => { hovered.current = null; setTip(null); }, tip };
}

export function DockProvider({ value, children }) { return <DockCtx.Provider value={value}>{children}</DockCtx.Provider>; }

export function DockGlyph({ children, base = 20, max = 2.05, radius = 78 }) {
  const mouseX = useContext(DockCtx);
  const ref = useRef(null);
  const fallback = useMotionValue(Infinity);
  const x = mouseX || fallback;
  const dist = useTransform(x, v => {
    const r = ref.current?.getBoundingClientRect();
    return r ? Math.abs(v - (r.left + r.width / 2)) : 1e4;
  });
  const raw = useTransform(dist, d => base * (1 + (max - 1) * Math.exp(-(d * d) / (2 * radius * radius))));
  const size = useSpring(raw, { stiffness: 400, damping: 25, mass: 0.4 });
  return <motion.span ref={ref} className="dock-glyph" style={{ width: size, height: size }}>{children}</motion.span>;
}

export function DockTip({ tip }) {
  return (
    <AnimatePresence>
      {tip && (
        <motion.span key="tip" className="dock-tip" style={{ left: tip.x, x: "-50%" }}
          initial={{ opacity: 0, y: -6, scale: 0.94 }} animate={{ opacity: 1, y: 0, scale: 1 }} exit={{ opacity: 0, y: -6, scale: 0.94 }}
          transition={{ duration: 0.13, ease: "easeOut" }}>{tip.label}</motion.span>
      )}
    </AnimatePresence>
  );
}
