import { useState } from "react";
import { motion } from "motion/react";
import Icon from "./Icons.jsx";

export function HoverExpand({ items, collapsedHeight = 66, expandedHeight = 168 }) {
  const [hover, setHover] = useState(null);
  const calm = typeof matchMedia === "function" && matchMedia("(prefers-reduced-motion: reduce)").matches;
  return (
    <div className="hx" onMouseLeave={() => setHover(null)}>
      {items.map((item, i) => {
        const on = hover === i, dim = hover !== null && !on;
        const Row = item.href ? "a" : "div";
        return (
          <motion.div key={item.label} className="hx-row"
            animate={{ height: on ? expandedHeight : collapsedHeight, opacity: dim ? 0.62 : 1 }}
            transition={calm ? { duration: 0 } : { height: { type: "spring", stiffness: 280, damping: 32, mass: 0.9 }, opacity: { duration: 0.22, ease: "easeOut" } }}
            onHoverStart={() => setHover(i)} onHoverEnd={() => setHover(h => (h === i ? null : h))}>
            <Row className="hx-link" href={item.href} onFocus={() => setHover(i)} onBlur={() => setHover(null)}>
              <motion.div className="hx-bg" aria-hidden="true" initial={false}
                animate={{ opacity: on ? 1 : 0, scale: on ? 1 : 1.06 }}
                transition={{ opacity: { duration: 0.45, ease: [0.23, 1, 0.32, 1] }, scale: { duration: 0.55, ease: [0.23, 1, 0.32, 1] } }}>
                <Icon name={item.icon} size={92} />
              </motion.div>
              <div className="hx-line">
                <span className="hx-no">{String(i + 1).padStart(2, "0")}</span>
                <span className="hx-label">{item.label}</span>
                <span className="hx-sub">{item.sublabel}<Icon name="arrow" size={14} /></span>
              </div>
            </Row>
          </motion.div>
        );
      })}
    </div>
  );
}

export default HoverExpand;
