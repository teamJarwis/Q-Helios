import { useState } from "react";
import { day, money, pct } from "../api.js";
import { LineChart } from "../components/charts.jsx";
import { Loaded, Note, Seg, Tile, useApi } from "../components/ui.jsx";

const DAYS = [[7, "7 days"], [30, "30 days"], [90, "90 days"], [180, "180 days"]];

export default function Prices() {
  const symbols = useApi("/market-data/symbols");
  const [symbol, setSymbol] = useState("BTCUSD"), [days, setDays] = useState(30);
  const candles = useApi(`/market-data?symbol=${symbol}&interval=1h&days=${days}&limit=5000`);
  const hourly = (symbols.data || []).filter(s => s.interval === "1h");
  return (
    <section>
      <h2>Prices and volatility</h2>
      <p className="lead">The hourly prices from Delta that every test runs on, plus option volatility (IV) for BTC and ETH.</p>
      <div className="controls">
        <Seg label="Coin" value={symbol} onChange={setSymbol} options={(hourly.length ? hourly : [{ symbol: "BTCUSD" }]).map(s => [s.symbol, s.symbol.replace("USD", "")])} />
        <Seg label="Period" value={days} onChange={setDays} options={DAYS} />
      </div>
      <Loaded result={candles}>{rows => {
        const last = rows[rows.length - 1], first = rows[0];
        const change = last && first ? (last.close / first.close - 1) * 100 : null;
        const iv = rows.filter(r => r.implied_volatility != null);
        return <>
          <div className="tiles">
            <Tile big={money(last?.close)} what={`Latest ${symbol} close · ${last ? new Date(last.observed_at).toLocaleString("en-GB") : ""}`} />
            <Tile big={pct(change, 2)} what={`Change over ${days} days`} />
            <Tile big={rows.length ? money(Math.max(...rows.map(r => r.high ?? r.close))) : "–"} what="Highest in the period" />
            <Tile big={rows.length ? money(Math.min(...rows.map(r => r.low ?? r.close))) : "–"} what="Lowest in the period" />
            {iv.length > 0 && <Tile big={iv[iv.length - 1].implied_volatility.toFixed(1) + "%"} what="Latest implied volatility" />}
          </div>
          <div className="card"><h3>{symbol} hourly close</h3>
            <LineChart points={rows.map(r => ({ t: r.observed_at, v: r.close }))} fmt={v => money(v)} label={`${symbol} price`} /></div>
          {iv.length > 1 && <div className="card" style={{ marginTop: 14 }}><h3>{symbol.replace("USD", "")} implied volatility (at the money)</h3>
            <LineChart points={iv.map(r => ({ t: r.observed_at, v: r.implied_volatility }))} fmt={v => v.toFixed(0) + "%"} label="Implied volatility" />
            <Note>{iv.length} of {rows.length} hours have IV. Hours without it are skipped, never filled in.</Note></div>}
        </>;
      }}</Loaded>
      <div className="card" style={{ marginTop: 14 }}><h3>What's stored</h3>
        <Loaded result={symbols}>{list => (
          <table><tbody><tr><th>Contract</th><th>Interval</th><th className="r">Candles</th><th>From</th><th>To</th></tr>
            {list.map(s => <tr key={s.symbol + s.interval}><td className="mono">{s.symbol}</td><td>{s.interval === "1m" ? "1 minute (at trade opens/closes)" : s.interval}</td>
              <td className="r num">{s.candles.toLocaleString()}</td><td>{day(s.first)}</td><td>{day(s.last)}</td></tr>)}</tbody></table>)}</Loaded>
      </div>
    </section>
  );
}
