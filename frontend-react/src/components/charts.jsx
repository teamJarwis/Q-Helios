import { clip, day, pct, shortName, usd, whenFull } from "../api.js";
import { Empty, Note } from "./ui.jsx";

const Legend = ({ children }) => <div className="legend">{children}</div>;

export function CrashChart({ lines, coin, shocksById = {} }) {
  const numbered = lines.filter(l => l.has_enough_data && l.loss_pct != null);
  const missing = lines.length - numbered.length;
  const others = coin ? numbered.filter(l => shocksById[l.scenario_id] && !(coin in shocksById[l.scenario_id])) : [];
  const same = others.length > 1 && others.every(l => l.loss_pct === others[0].loss_pct && l.loss_low_pct === others[0].loss_low_pct);
  let rows = numbered;
  if (same) rows = [...numbered.filter(l => !others.includes(l)),
    { ...others[0], scenario_name: `Only other coins move (×${others.length})`, near_miss_count: null }];
  if (!rows.length) return <Empty>No number for any scenario yet: not enough data.</Empty>;
  const W = 680, labelW = 220, rowH = 26, top = 18, H = top + rows.length * rowH + 4;
  const lo = Math.min(-10, ...rows.map(r => r.loss_low_pct ?? r.loss_pct));
  const hi = Math.max(10, ...rows.map(r => r.loss_high_pct ?? r.loss_pct));
  const x = v => labelW + (v - lo) / (hi - lo) * (W - labelW - 56);
  const ticks = [-100, -75, -50, -25, 0, 25, 50, 75, 100].filter(t => t >= lo && t <= hi);
  return (
    <>
      <Legend><span><i style={{ background: "var(--loss)" }} />Loss (typical trade)</span><span><i style={{ background: "var(--gain)" }} />Gain</span><span><i className="whisker" />Range across trades &amp; estimates</span></Legend>
      <svg className="chart" viewBox={`0 0 ${W} ${H}`} role="img" aria-label="Crash test results by scenario">
        {ticks.map(t => <g key={t}><line className={t ? "grid-line" : "zero"} x1={x(t)} x2={x(t)} y1={top - 4} y2={H} />
          <text x={x(t)} y="11" textAnchor="middle">{t ? pct(t, 0) : "0"}</text></g>)}
        {rows.map((r, i) => {
          const y = top + i * rowH, mid = y + rowH / 2, v = r.loss_pct;
          const tip = `${r.scenario_name}\nTypical trade: ${pct(v)}\nRange: ${pct(r.loss_low_pct)} to ${pct(r.loss_high_pct)}` +
            (r.near_miss_count != null ? `\nNear misses: ${r.near_miss_count}` : "");
          return (
            <g key={i} data-tip={tip}>
              <rect className="hit" x="0" y={y} width={W} height={rowH} />
              <text className="lbl" x={labelW - 8} y={mid + 4} textAnchor="end">{clip(shortName(r.scenario_name), 32)}</text>
              {r.loss_low_pct != null && <line x1={x(r.loss_low_pct)} x2={x(r.loss_high_pct)} y1={mid} y2={mid} stroke="var(--text-2)" strokeWidth="2" />}
              <rect className="mark" x={x(Math.min(0, v))} y={mid - 6} width={Math.max(2, Math.abs(x(v) - x(0)))} height="12" rx="3"
                fill={v < 0 ? "var(--loss)" : "var(--gain)"} stroke="var(--surface)" strokeWidth="2" />
              <text className="val" x={Math.max(x(v), x(0), x(r.loss_high_pct ?? v)) + 6} y={mid + 4}>{pct(v)}</text>
            </g>
          );
        })}
      </svg>
      {same && <Note>“Only other coins move” stands for {others.length} scenarios that leave {coin} unchanged: the result there is just a day passing.</Note>}
      {missing > 0 && <Note>{missing} scenario{missing > 1 ? "s" : ""} had no number (not enough data), so {missing > 1 ? "they're" : "it's"} left out.</Note>}
    </>
  );
}

export function BarChart({ items, label, value, fmt, tip, highlight }) {
  if (!items.length) return <Empty>Nothing to show.</Empty>;
  const W = 680, labelW = 230, rowH = 26, H = items.length * rowH + 4;
  const max = Math.max(...items.map(i => Math.abs(value(i)))) || 1;
  const x = v => labelW + Math.abs(v) / max * (W - labelW - 80);
  return (
    <svg className="chart" viewBox={`0 0 ${W} ${H}`} role="img">
      <line className="zero" x1={labelW} x2={labelW} y1="0" y2={H} />
      {items.map((it, i) => {
        const y = i * rowH, mid = y + rowH / 2, v = value(it), name = label(it), hl = highlight?.(it);
        return (
          <g key={i} data-tip={tip ? tip(it) : `${name}\n${fmt(v)}`}>
            <rect className="hit" x="0" y={y} width={W} height={rowH} />
            <text className="lbl" x={labelW - 8} y={mid + 4} textAnchor="end" fontWeight={hl ? 700 : undefined}>{clip(shortName(name), 36)}</text>
            <rect className="mark" x={labelW} y={mid - 7} width={Math.max(2, x(v) - labelW)} height="14" rx="3"
              fill={hl ? "var(--text-3)" : "var(--accent)"} stroke="var(--surface)" strokeWidth="2" />
            <text className="val" x={x(v) + 6} y={mid + 4}>{fmt(v)}</text>
          </g>
        );
      })}
    </svg>
  );
}

export function AccuracyBars({ list, target }) {
  const W = 680, labelW = 230, rowH = 26, top = 18, H = top + list.length * rowH + 4;
  const x = v => labelW + v / 100 * (W - labelW - 110);
  return (
    <svg className="chart" viewBox={`0 0 ${W} ${H}`} role="img" aria-label="Share of trades inside our range, by strategy">
      {[0, 25, 50, 75, 100].map(t => <g key={t}><line className="grid-line" x1={x(t)} x2={x(t)} y1={top - 4} y2={H} /><text x={x(t)} y="11" textAnchor="middle">{t}%</text></g>)}
      <line x1={x(target)} x2={x(target)} y1={top - 4} y2={H} stroke="var(--text)" strokeDasharray="4 3" />
      {list.map((a, i) => {
        const y = top + i * rowH, mid = y + rowH / 2, v = a.in_range_pct ?? 0;
        const below = a.in_range_pct != null && a.in_range_pct < target;
        const tip = `${a.strategy}\n${a.trades} unseen trades (of ${a.trades_checked} checked)\nInside our range: ${a.in_range_pct}%\n` +
          `Calibrated range: ${a.in_calibrated_pct ?? "no number"}${a.in_calibrated_pct != null ? "%" : ""}\nWithin 1 point: ${a.within_1pt_pct}%\n` +
          `Direction right: ${a.direction_right_pct}%\nTypical error: ${a.median_error_pts} pts`;
        return (
          <g key={a.strategy} data-tip={tip}>
            <rect className="hit" x="0" y={y} width={W} height={rowH} />
            <text className="lbl" x={labelW - 8} y={mid + 4} textAnchor="end">{clip(a.strategy, 36)}</text>
            <rect className="mark" x={labelW} y={mid - 7} width={Math.max(2, x(v) - labelW)} height="14" rx="3" fill="var(--accent)" stroke="var(--surface)" strokeWidth="2" />
            <text className="val" x={x(v) + 6} y={mid + 4} paintOrder="stroke" stroke="var(--surface)" strokeWidth="4">
              {a.in_range_pct == null ? "no number" : v.toFixed(0) + "%"}{below ? " · below target" : ""}</text>
          </g>
        );
      })}
    </svg>
  );
}

export function TradeChart({ trades }) {
  if (!trades.length) return <Empty>No scored trades.</Empty>;
  const W = 680, labelW = 120, rowH = 22, top = 18, H = top + trades.length * rowH + 4;
  const vals = trades.flatMap(t => [t.low_roi_pct, t.high_roi_pct, t.actual_roi_pct, t.calibrated_low_pct, t.calibrated_high_pct].filter(v => v != null));
  const lo = Math.min(-1, ...vals), hi = Math.max(1, ...vals), pad = (hi - lo) * 0.04;
  const x = v => labelW + (v - lo + pad) / (hi - lo + 2 * pad) * (W - labelW - 60);
  const step = (hi - lo) > 40 ? 10 : (hi - lo) > 16 ? 5 : (hi - lo) > 6 ? 2 : 1;
  const ticks = []; for (let t = Math.ceil(lo / step) * step; t <= hi; t += step) ticks.push(t);
  return (
    <svg className="chart" viewBox={`0 0 ${W} ${H}`} role="img" aria-label="Our range against Delta's real result, trade by trade">
      {ticks.map(t => <g key={t}><line className={t ? "grid-line" : "zero"} x1={x(t)} x2={x(t)} y1={top - 4} y2={H} /><text x={x(t)} y="11" textAnchor="middle">{t ? pct(t, 0) : "0"}</text></g>)}
      {trades.map((t, i) => {
        const y = top + i * rowH, mid = y + rowH / 2, a = x(t.actual_roi_pct);
        const tip = `${day(t.opened_at)}\nHeld ${t.hours.toFixed(1)} h · coin moved ${pct(t.move_pct, 2)}\nOur range: ${pct(t.low_roi_pct, 2)} to ${pct(t.high_roi_pct, 2)}` +
          (t.calibrated_low_pct != null ? `\nCalibrated: ${pct(t.calibrated_low_pct, 2)} to ${pct(t.calibrated_high_pct, 2)}` : "") +
          `\nDelta's real result: ${pct(t.actual_roi_pct, 2)} (${t.inside_range ? "inside" : "outside"})\n` +
          `${t.method === "expiry" ? "Held to expiry/close" : "Options closed early (repriced)"} · ${t.prices === "1m" ? "1-minute" : "hourly"} prices`;
        return (
          <g key={i} data-tip={tip}>
            <rect className="hit" x="0" y={y} width={W} height={rowH} />
            <text className="lbl" x={labelW - 8} y={mid + 4} textAnchor="end">{day(t.opened_at)}</text>
            {t.calibrated_low_pct != null && <rect x={x(t.calibrated_low_pct)} y={mid - 6} width={Math.max(1, x(t.calibrated_high_pct) - x(t.calibrated_low_pct))}
              height="12" rx="2" fill="var(--accent-soft)" stroke="var(--accent)" strokeWidth="0.5" />}
            <line x1={x(t.low_roi_pct)} x2={Math.max(x(t.high_roi_pct), x(t.low_roi_pct) + 2)} y1={mid} y2={mid} stroke="var(--text-2)" strokeWidth="2" />
            {t.inside_range
              ? <circle cx={a} cy={mid} r="4.5" fill="var(--good)" stroke="var(--surface)" strokeWidth="1.5" />
              : <path d={`M${a - 4} ${mid - 4}L${a + 4} ${mid + 4}M${a + 4} ${mid - 4}L${a - 4} ${mid + 4}`} stroke="var(--critical)" strokeWidth="2.5" />}
          </g>
        );
      })}
    </svg>
  );
}

export function LineChart({ points, fmt, label }) {
  const pts = points.filter(p => p.v != null);
  if (pts.length < 2) return <Empty>Not enough data to draw {label}.</Empty>;
  const W = 680, H = 220, L = 64, R = 12, T = 12, B = 26;
  const t0 = +new Date(pts[0].t), t1 = +new Date(pts[pts.length - 1].t);
  let lo = Math.min(...pts.map(p => p.v)), hi = Math.max(...pts.map(p => p.v));
  if (lo === hi) { lo -= 1; hi += 1; }
  const pad = (hi - lo) * 0.06; lo -= pad; hi += pad;
  const x = t => L + (+new Date(t) - t0) / (t1 - t0 || 1) * (W - L - R);
  const y = v => T + (hi - v) / (hi - lo) * (H - T - B);
  const d = pts.map((p, i) => (i ? "L" : "M") + x(p.t).toFixed(1) + " " + y(p.v).toFixed(1)).join("");
  const yTicks = [0, 1, 2, 3, 4].map(i => lo + (hi - lo) * i / 4);
  const xTicks = [0, 1, 2, 3, 4].map(i => new Date(t0 + (t1 - t0) * i / 4));
  const strips = 60, stripW = (W - L - R) / strips;
  return (
    <svg className="chart" viewBox={`0 0 ${W} ${H}`} role="img" aria-label={label}>
      {yTicks.map((v, i) => <g key={i}><line className="grid-line" x1={L} x2={W - R} y1={y(v)} y2={y(v)} />
        <text x={L - 6} y={y(v) + 4} textAnchor="end">{fmt(v)}</text></g>)}
      {xTicks.map((t, i) => <text key={i} x={x(t)} y={H - 8} textAnchor={i === 0 ? "start" : i === 4 ? "end" : "middle"}>{day(t)}</text>)}
      <path d={d} fill="none" stroke="var(--accent)" strokeWidth="1.6" />
      {Array.from({ length: strips }, (_, i) => {
        const tm = t0 + (t1 - t0) * (i + 0.5) / strips;
        let best = pts[0]; for (const p of pts) if (Math.abs(+new Date(p.t) - tm) < Math.abs(+new Date(best.t) - tm)) best = p;
        return <rect key={i} className="hit" x={L + i * stripW} y={T} width={stripW} height={H - T - B}
          data-tip={`${whenFull(best.t)}\n${label}: ${fmt(best.v)}`} />;
      })}
    </svg>
  );
}


export function FrontierChart({ points, selected, onSelect, limit, best }) {
  const all = best ? [...points, best] : points;
  if (!all.length) return null;
  const W = 680, H = 300, L = 70, R = 20, T = 16, B = 40;
  const xs = all.map(p => -p.es_99_usd).concat(limit ? [limit] : []), ys = all.map(p => p.past_return_30d_usd);
  let x0 = Math.min(0, ...xs), x1 = Math.max(...xs) * 1.08 || 1, y0 = Math.min(0, ...ys), y1 = Math.max(...ys);
  const py = (y1 - y0) * 0.12 || 1; y0 -= y0 < 0 ? py : 0; y1 += py;
  const x = v => L + (v - x0) / (x1 - x0) * (W - L - R), y = v => T + (y1 - v) / (y1 - y0) * (H - T - B);
  const ticks = (a, b) => {
    const raw = (b - a) / 5, mag = 10 ** Math.floor(Math.log10(raw || 1));
    const step = [1, 2, 2.5, 5, 10].map(m => m * mag).find(st => st >= raw);
    const out = []; for (let v = Math.ceil(a / step) * step; v <= b + 1e-9; v += step) out.push(Math.round(v * 1e6) / 1e6);
    return out;
  };
  const money = v => (v < 0 ? "−$" : "$") + Math.abs(Math.round(v)).toLocaleString("en-US");
  const path = points.map((p, i) => (i ? "L" : "M") + x(-p.es_99_usd) + " " + y(p.past_return_30d_usd)).join("");
  const dot = (p, key, isBest) => {
    const on = selected === key;
    return (
      <g key={key} style={{ cursor: "pointer" }} onClick={() => onSelect(key)}
        data-tip={`${p.label}\nLoss on a 1-in-100 day: ${money(-p.es_99_usd)}\nPast return: ${money(p.past_return_30d_usd)} per 30 days\n${p.holdings.length} strateg${p.holdings.length === 1 ? "y" : "ies"} · click for details`}>
        <circle cx={x(-p.es_99_usd)} cy={y(p.past_return_30d_usd)} r="14" fill="transparent" />
        {isBest
          ? <rect x={x(-p.es_99_usd) - 7} y={y(p.past_return_30d_usd) - 7} width="14" height="14" transform={`rotate(45 ${x(-p.es_99_usd)} ${y(p.past_return_30d_usd)})`}
              fill="var(--good)" stroke={on ? "var(--text)" : "var(--surface)"} strokeWidth="2" />
          : <circle cx={x(-p.es_99_usd)} cy={y(p.past_return_30d_usd)} r={on ? 8 : 6} fill="var(--accent)" stroke={on ? "var(--text)" : "var(--surface)"} strokeWidth="2" />}
      </g>
    );
  };
  return (
    <>
      <div className="legend"><span><i style={{ background: "var(--accent)", borderRadius: "50%" }} />A mix on the frontier</span>
        {best && <span><i style={{ background: "var(--good)", transform: "rotate(45deg)" }} />Highest past return within your limit</span>}
        {limit && <span><i className="whisker" style={{ background: "none", borderTop: "2px dashed var(--critical)" }} />Your limit</span>}</div>
      <svg className="chart" viewBox={`0 0 ${W} ${H}`} role="img" aria-label="Risk against past return for each mix">
        {ticks(y0, y1).map((v, i) => <g key={"y" + i}><line className={Math.abs(v) < 1e-9 ? "zero" : "grid-line"} x1={L} x2={W - R} y1={y(v)} y2={y(v)} />
          <text x={L - 6} y={y(v) + 4} textAnchor="end">{money(v)}</text></g>)}
        {ticks(x0, x1).map((v, i) => <text key={"x" + i} x={x(v)} y={H - B + 16} textAnchor="middle">{money(v)}</text>)}
        <text x={(L + W - R) / 2} y={H - 4} textAnchor="middle">Loss on the worst 1 day in 100 (ES 99%) →</text>
        <text x={14} y={(T + H - B) / 2} textAnchor="middle" transform={`rotate(-90 14 ${(T + H - B) / 2})`}>Past return per 30 days →</text>
        {limit && <line x1={x(limit)} x2={x(limit)} y1={T} y2={H - B} stroke="var(--critical)" strokeDasharray="5 4" />}
        <path d={path} fill="none" stroke="var(--accent)" strokeWidth="1.5" opacity=".6" />
        {points.map((p, i) => dot(p, i, false))}
        {best && dot(best, "best", true)}
      </svg>
    </>
  );
}

export function LeverageChart({ levels, amount }) {
  if (!levels.length) return null;
  const W = 680, labelW = 60, mid = 370, rowH = 30, top = 22, H = top + levels.length * rowH + 4;
  const maxLoss = Math.max(amount, ...levels.map(l => -l.es_99_usd)), maxGain = Math.max(1, ...levels.map(l => Math.abs(l.past_return_30d_usd ?? 0)));
  const xl = v => mid - v / maxLoss * (mid - labelW - 70), xg = v => mid + v / maxGain * (W - mid - 70);
  const money = v => (v < 0 ? "−$" : "$") + Math.abs(Math.round(v)).toLocaleString("en-US");
  return (
    <>
      <div className="legend"><span><i style={{ background: "var(--loss)" }} />Average loss on the worst 1 day in 100</span>
        <span><i style={{ background: "var(--gain)" }} />Past return per 30 days (×leverage, not a forecast)</span>
        <span><i className="whisker" style={{ background: "none", borderTop: "2px dashed var(--text)" }} />The whole amount</span></div>
      <svg className="chart" viewBox={`0 0 ${W} ${H}`} role="img" aria-label="Loss and past return at each leverage">
        <text x={(labelW + mid) / 2} y="12" textAnchor="middle">← loss on a 1-in-100 day</text>
        <text x={(mid + W) / 2} y="12" textAnchor="middle">past return per 30 days →</text>
        <line className="zero" x1={mid} x2={mid} y1={top - 4} y2={H} />
        <line x1={xl(amount)} x2={xl(amount)} y1={top - 4} y2={H} stroke="var(--text)" strokeDasharray="4 3" />
        {levels.map((l, i) => {
          const y = top + i * rowH, c = y + rowH / 2, loss = Math.max(0, -l.es_99_usd), gain = l.past_return_30d_usd;
          const tip = `×${l.leverage}\nLoss on a 1-in-100 day: ${money(l.es_99_usd)}\nWorst real day: ${money(l.worst_day_usd)}\n` +
            `Wiped out on ${l.wipeout_days} of the real stretches (${l.wipeout_share_pct}%)` +
            (gain != null ? `\nPast return: ${money(gain)} per 30 days` : "");
          return (
            <g key={l.leverage} data-tip={tip}>
              <rect className="hit" x="0" y={y} width={W} height={rowH} />
              <text className="lbl" x={labelW - 8} y={c + 4} textAnchor="end" fontWeight="700">×{l.leverage}</text>
              <rect className="mark" x={xl(loss)} y={c - 8} width={Math.max(1, mid - xl(loss))} height="16" rx="3" fill="var(--loss)" stroke="var(--surface)" strokeWidth="2" />
              <text className="val" x={xl(loss) - 6} y={c + 4} textAnchor="end" paintOrder="stroke" stroke="var(--surface)" strokeWidth="4">
                {money(l.es_99_usd)}{l.wipeout_days > 0 ? " !" : ""}</text>
              {gain != null && <>
                <rect className="mark" x={gain >= 0 ? mid : xg(gain)} y={c - 8} width={Math.max(1, Math.abs(xg(gain) - mid))} height="16" rx="3"
                  fill={gain >= 0 ? "var(--gain)" : "var(--loss)"} opacity={gain >= 0 ? 1 : 0.5} stroke="var(--surface)" strokeWidth="2" />
                <text className="val" x={Math.max(xg(gain), mid) + 6} y={c + 4}>{money(gain)}</text></>}
            </g>
          );
        })}
      </svg>
    </>
  );
}

export function ResultsChart({ trades, recent, beforeAvg, recentAvg, show = 60 }) {
  const list = trades.slice(-show);
  if (!list.length) return <Empty>No finished trades yet.</Empty>;
  const W = 680, H = 190, left = 44, right = 8, top = 14, bottom = 22;
  const big = Math.max(1, ...list.map(t => Math.abs(t.roi_pct)));
  const y = v => top + (1 - (v + big) / (2 * big)) * (H - top - bottom);
  const step = (W - left - right) / list.length, bw = Math.max(1.5, step * 0.7);
  const cut = left + (list.length - Math.min(recent, list.length)) * step;
  const ticks = [-big, -big / 2, 0, big / 2, big];
  return (
    <>
      <div className="legend"><span><i style={{ background: "var(--loss)" }} />Trade lost</span><span><i style={{ background: "var(--gain)" }} />Trade gained</span>
        <span><i className="band" />Last {recent} trades</span>
        <span><i className="whisker" style={{ background: "none", borderTop: "2px dashed var(--text)" }} />Average (before / recent)</span></div>
      <svg className="chart" viewBox={`0 0 ${W} ${H}`} role="img" aria-label="Result of each trade, recent trades shaded">
        <rect x={cut} y={top - 6} width={W - right - cut} height={H - top - bottom + 8} fill="var(--accent-soft)" />
        {ticks.map((t, i) => <g key={i}><line className={t ? "grid-line" : "zero"} x1={left} x2={W - right} y1={y(t)} y2={y(t)} />
          <text x={left - 6} y={y(t) + 4} textAnchor="end">{t ? pct(t, Math.abs(t) < 5 ? 1 : 0) : "0"}</text></g>)}
        {list.map((t, i) => {
          const x0 = left + i * step + (step - bw) / 2, v = t.roi_pct;
          return <g key={i} data-tip={`${day(t.opened_at)}\nResult: ${pct(v, 2)} of the stake`}>
            <rect className="hit" x={left + i * step} y={top} width={step} height={H - top - bottom} />
            <rect className="mark" x={x0} y={Math.min(y(v), y(0))} width={bw} height={Math.max(1, Math.abs(y(v) - y(0)))}
              fill={v < 0 ? "var(--loss)" : "var(--gain)"} /></g>;
        })}
        {beforeAvg != null && <line x1={left} x2={cut} y1={y(beforeAvg)} y2={y(beforeAvg)} stroke="var(--text)" strokeDasharray="5 3" strokeWidth="1.5" />}
        {recentAvg != null && <line x1={cut} x2={W - right} y1={y(recentAvg)} y2={y(recentAvg)} stroke="var(--text)" strokeDasharray="5 3" strokeWidth="1.5" />}
        <text x={left} y={H - 6}>{day(list[0].opened_at)}</text>
        <text x={W - right} y={H - 6} textAnchor="end">{day(list[list.length - 1].opened_at)}</text>
      </svg>
      {trades.length > show && <Note>Showing its last {show} of {trades.length} trades; the averages use all of them.</Note>}
    </>
  );
}
