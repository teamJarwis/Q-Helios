<<<<<<< HEAD

function errorText(body, status) {
  const d = body && body.detail;
  if (typeof d === "string") return d;
  if (Array.isArray(d)) return d.map(e => {
    const field = (e.loc || []).filter(x => x !== "body").join(" → ");
    return (field ? field + ": " : "") + String(e.msg || "").replace(/^Value error, /, "");
  }).join(" · ");
  if (status === 401 || status === 403) return "This needs an access key: use the key button at the top.";
  return status === 503 ? "The database can't be reached right now." : `Something went wrong (${status}).`;
}

export const getKey = () => sessionStorage.getItem("qh_key") || "";
export const setKey = k => k ? sessionStorage.setItem("qh_key", k) : sessionStorage.removeItem("qh_key");
export const authHeaders = () => getKey() ? { authorization: "Bearer " + getKey() } : {};

export async function api(path, { method = "GET", body } = {}) {
  const init = { method, headers: authHeaders() };
  if (body !== undefined) { init.body = JSON.stringify(body); init.headers["content-type"] = "application/json"; }
  let res;
  try { res = await fetch(path, init); }
  catch { throw new Error("Can't reach the Q-Helios API. Is the server running?"); }
  if (res.status === 204) return null;
  const data = await res.json().catch(() => null);
  if (!res.ok) { const e = new Error(errorText(data, res.status)); e.status = res.status; throw e; }
  return data;
}

export const MINUS = "−";
export const pct = (v, d = 1) => v == null ? "no number" : (v < 0 ? MINUS : v > 0 ? "+" : "") + Math.abs(v).toFixed(d) + "%";
export const inrRate = () => { const r = parseFloat(localStorage.getItem("qh_inr") || ""); return r > 0 ? r : null; };
export const setInrRate = r => r ? localStorage.setItem("qh_inr", String(r)) : localStorage.removeItem("qh_inr");
const inr = v => {
  const r = inrRate();
  return r == null ? "" : ` (₹${Math.abs(Math.round(v * r)).toLocaleString("en-IN")})`;
};
export const usd = (v, signed = true) => {
  if (v == null) return "no number";
  const r = Math.round(v);
  return (signed && r < 0 ? MINUS : signed && r > 0 ? "+" : "") + "$" + Math.abs(r).toLocaleString("en-US") + inr(v);
};
export const money = v => v == null ? "–" : "$" + Number(v).toLocaleString("en-US", { maximumFractionDigits: 2 });
const IST = { timeZone: "Asia/Kolkata" };
export const day = s => s ? new Date(s).toLocaleDateString("en-GB", { ...IST, day: "2-digit", month: "short", year: "numeric" }) : "";
export const when = s => s ? new Date(s).toLocaleString("en-GB", { ...IST, day: "2-digit", month: "short", hour: "2-digit", minute: "2-digit" }) + " IST" : "";
export const whenFull = s => s ? new Date(s).toLocaleString("en-GB", IST) + " IST" : "";
export const shortName = n => n.replace(/^Real day /, "Real ").replace(/^Sampled: /, "").replace(/ in a day$/, " / day");
export const clip = (t, n) => t.length > n ? t.slice(0, n - 1) + "…" : t;
export const COINS = ["BTC", "ETH", "XRP", "SOL", "XAUT"];
export const isStandardScenario = name => /^(BTC|ETH|XRP|SOL|XAUT) [+−-]\d+% in a day$/.test(name);
=======

function errorText(body, status) {
  const d = body && body.detail;
  if (typeof d === "string") return d;
  if (Array.isArray(d)) return d.map(e => {
    const field = (e.loc || []).filter(x => x !== "body").join(" → ");
    return (field ? field + ": " : "") + String(e.msg || "").replace(/^Value error, /, "");
  }).join(" · ");
  if (status === 401 || status === 403) return "This needs an access key: use the key button at the top.";
  return status === 503 ? "The database can't be reached right now." : `Something went wrong (${status}).`;
}

export const getKey = () => sessionStorage.getItem("qh_key") || "";
export const setKey = k => k ? sessionStorage.setItem("qh_key", k) : sessionStorage.removeItem("qh_key");
export const authHeaders = () => getKey() ? { authorization: "Bearer " + getKey() } : {};

export async function api(path, { method = "GET", body } = {}) {
  const init = { method, headers: authHeaders() };
  if (body !== undefined) { init.body = JSON.stringify(body); init.headers["content-type"] = "application/json"; }
  let res;
  try { res = await fetch(path, init); }
  catch { throw new Error("Can't reach the Q-Helios API. Is the server running?"); }
  if (res.status === 204) return null;
  const data = await res.json().catch(() => null);
  if (!res.ok) { const e = new Error(errorText(data, res.status)); e.status = res.status; throw e; }
  return data;
}

export const MINUS = "−";
export const pct = (v, d = 1) => v == null ? "no number" : (v < 0 ? MINUS : v > 0 ? "+" : "") + Math.abs(v).toFixed(d) + "%";
export const inrRate = () => { const r = parseFloat(localStorage.getItem("qh_inr") || ""); return r > 0 ? r : null; };
export const setInrRate = r => r ? localStorage.setItem("qh_inr", String(r)) : localStorage.removeItem("qh_inr");
const inr = v => {
  const r = inrRate();
  return r == null ? "" : ` (₹${Math.abs(Math.round(v * r)).toLocaleString("en-IN")})`;
};
export const usd = (v, signed = true) => {
  if (v == null) return "no number";
  const r = Math.round(v);
  return (signed && r < 0 ? MINUS : signed && r > 0 ? "+" : "") + "$" + Math.abs(r).toLocaleString("en-US") + inr(v);
};
export const money = v => v == null ? "–" : "$" + Number(v).toLocaleString("en-US", { maximumFractionDigits: 2 });
const IST = { timeZone: "Asia/Kolkata" };
export const day = s => s ? new Date(s).toLocaleDateString("en-GB", { ...IST, day: "2-digit", month: "short", year: "numeric" }) : "";
export const when = s => s ? new Date(s).toLocaleString("en-GB", { ...IST, day: "2-digit", month: "short", hour: "2-digit", minute: "2-digit" }) + " IST" : "";
export const whenFull = s => s ? new Date(s).toLocaleString("en-GB", IST) + " IST" : "";
export const shortName = n => n.replace(/^Real day /, "Real ").replace(/^Sampled: /, "").replace(/ in a day$/, " / day");
export const clip = (t, n) => t.length > n ? t.slice(0, n - 1) + "…" : t;
export const COINS = ["BTC", "ETH", "XRP", "SOL", "XAUT"];
export const isStandardScenario = name => /^(BTC|ETH|XRP|SOL|XAUT) [+−-]\d+% in a day$/.test(name);
>>>>>>> 6488a95ea83919792cde70b174690809fc3504c8
