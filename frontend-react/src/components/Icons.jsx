const P = {
  sun: <><circle cx="12" cy="12" r="4.2" /><path d="M12 2.5v2.6M12 18.9v2.6M2.5 12h2.6M18.9 12h2.6M5.3 5.3l1.9 1.9M16.8 16.8l1.9 1.9M5.3 18.7l1.9-1.9M16.8 7.2l1.9-1.9" /></>,
  shield: <><path d="M12 3 4.5 6v5.6c0 4.4 3.1 7.9 7.5 9.4 4.4-1.5 7.5-5 7.5-9.4V6L12 3Z" /><path d="m8.8 12.1 2.4 2.4 4.2-4.6" /></>,
  layers: <><path d="m12 3 9 4.8-9 4.8-9-4.8L12 3Z" /><path d="m3 12.2 9 4.8 9-4.8" /><path d="m3 16.6 9 4.8 9-4.8" /></>,
  delta: <><path d="M12 3.5 21 19.5H3L12 3.5Z" /><path d="M12 9.5v4.2" /><circle cx="12" cy="16.4" r=".6" fill="currentColor" /></>,
  spark: <><path d="M12 3c.6 4.6 2.4 6.4 7 7-4.6.6-6.4 2.4-7 7-.6-4.6-2.4-6.4-7-7 4.6-.6 6.4-2.4 7-7Z" /><path d="M19 16.5c.2 1.6.9 2.3 2.5 2.5-1.6.2-2.3.9-2.5 2.5-.2-1.6-.9-2.3-2.5-2.5 1.6-.2 2.3-.9 2.5-2.5Z" /></>,
  grid: <><rect x="4" y="4" width="6.5" height="6.5" rx="1.8" /><rect x="13.5" y="4" width="6.5" height="6.5" rx="1.8" /><rect x="4" y="13.5" width="6.5" height="6.5" rx="1.8" /><rect x="13.5" y="13.5" width="6.5" height="6.5" rx="1.8" /></>,
  sliders: <><path d="M4 7h9M17 7h3M4 17h3M11 17h9" /><circle cx="15" cy="7" r="2.2" /><circle cx="9" cy="17" r="2.2" /></>,
  close: <path d="m6 6 12 12M18 6 6 18" />,
  info: <><circle cx="12" cy="12" r="9" /><path d="M12 11v5.2" /><circle cx="12" cy="7.9" r=".7" fill="currentColor" /></>,
  arrow: <path d="M5 12h14m-5.5-5.5L19 12l-5.5 5.5" />,
  back: <path d="M19 12H5m5.5-5.5L5 12l5.5 5.5" />,
  play: <path d="M8 5.5v13l11-6.5-11-6.5Z" fill="currentColor" />,
  check: <path d="m5 12.5 4.5 4.5L19 7.5" />,
  plus: <path d="M12 5v14M5 12h14" />,
  alarm: <><circle cx="12" cy="13" r="7.2" /><path d="M12 9.5V13l2.4 1.6M4.5 5.5 7.2 3M19.5 5.5 16.8 3" /></>,
  wallet: <><path d="M4 7.5A2.5 2.5 0 0 1 6.5 5H18v3" /><rect x="4" y="8" width="16.5" height="11.5" rx="2.5" /><circle cx="16.2" cy="13.8" r="1.1" fill="currentColor" /></>,
  compass: <><circle cx="12" cy="12" r="9" /><path d="m15.6 8.4-2 5.2-5.2 2 2-5.2 5.2-2Z" /></>,
  gauge: <><path d="M4.5 16.5a8 8 0 1 1 15 0" /><path d="m12 13 3.6-4.2" /><circle cx="12" cy="13.4" r="1.2" /></>,
  users: <><circle cx="9" cy="8.5" r="3.2" /><path d="M3.5 19c.5-3.2 2.8-5 5.5-5s5 1.8 5.5 5" /><path d="M15.5 5.6a3 3 0 0 1 0 5.8M17.5 14.4c1.9.5 3.1 2 3.5 4.6" /></>,
  flag: <><path d="M5.5 21V4" /><path d="M5.5 5h11l-2 3.7 2 3.8h-11" /></>,
  bolt: <path d="M13 2.8 5.5 13h5l-1 8.2L18.5 10h-5.2L13 2.8Z" />,
  chart: <><path d="M4 4v16h16" /><path d="m7.5 14.5 3.5-4 3 2.6 4.5-6" /></>,
  target: <><circle cx="12" cy="12" r="8.5" /><circle cx="12" cy="12" r="4.5" /><circle cx="12" cy="12" r="1" fill="currentColor" /></>,
  key: <><circle cx="8" cy="12" r="3.6" /><path d="M11.6 12H21m-3 0v3.2M15 12v2.2" /></>,
  moon: <path d="M20 14.5A8.5 8.5 0 0 1 9.5 4a8.5 8.5 0 1 0 10.5 10.5Z" />,
  rupee: <><path d="M7 5h10M7 9h10M7 5c5.2 0 7 1.6 7 4s-2 4-7 4l7 6.5" /></>,
  warn: <><path d="M12 3.5 21 19.5H3L12 3.5Z" /><path d="M12 9.5v4.2" /><circle cx="12" cy="16.4" r=".7" fill="currentColor" /></>,
  lock: <><rect x="5" y="10.5" width="14" height="10" rx="2.5" /><path d="M8 10.5V8a4 4 0 0 1 8 0v2.5" /></>,
  unlock: <><rect x="5" y="10.5" width="14" height="10" rx="2.5" /><path d="M8 10.5V8a4 4 0 0 1 7.6-1.7" /></>,
  bell: <><path d="M6 16.5V11a6 6 0 0 1 12 0v5.5l1.5 1.5h-15L6 16.5Z" /><path d="M10 20.5a2 2 0 0 0 4 0" /></>,
  "bell-off": <><path d="M6 16.5V11c0-1 .2-1.9.6-2.7M9 5.4A6 6 0 0 1 18 11v5.5l1.5 1.5H8" /><path d="M10 20.5a2 2 0 0 0 4 0M4 4l16 16" /></>,
  external: <path d="M14 4h6v6M20 4l-9 9M18 14v5a1 1 0 0 1-1 1H5a1 1 0 0 1-1-1V7a1 1 0 0 1 1-1h5" />,
};

export default function Icon({ name, size = 20, className, title }) {
  return (
    <svg className={className} width={size} height={size} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.75"
      strokeLinecap="round" strokeLinejoin="round" aria-hidden={title ? undefined : "true"} role={title ? "img" : undefined} focusable="false">
      {title && <title>{title}</title>}{P[name] || P.info}
    </svg>
  );
}

export function Mark({ size = 30 }) {
  const rays = Array.from({ length: 16 }, (_, i) => { const a = (i * Math.PI) / 8, r1 = i % 2 ? 11.2 : 10.2, r2 = i % 2 ? 13.6 : 14.8; return [16 + Math.cos(a) * r1, 16 + Math.sin(a) * r1, 16 + Math.cos(a) * r2, 16 + Math.sin(a) * r2]; });
  return (
    <svg width={size} height={size} viewBox="0 0 32 32" aria-hidden="true" focusable="false">
      <defs><linearGradient id="qh-sun" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stopColor="#fff1cf" /><stop offset=".5" stopColor="#e3c07f" /><stop offset="1" stopColor="#9a6b22" /></linearGradient></defs>
      <circle cx="16" cy="16" r="6.4" fill="url(#qh-sun)" />
      {rays.map(([x1, y1, x2, y2], i) => <line key={i} x1={x1} y1={y1} x2={x2} y2={y2} stroke="#e3c07f" strokeWidth={i % 2 ? 1 : 1.4} strokeLinecap="round" />)}
    </svg>
  );
}
