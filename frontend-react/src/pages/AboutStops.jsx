import { InShort } from "../components/ui.jsx";
import { openDeltaKeyPopup } from "../components/DeltaKeyPopup.jsx";

const STEPS = [
  ["Open a demo account", <>Go to <b>demo.delta.exchange</b> and sign up. It uses play money, so nothing real is at risk.</>],
  ["Open a position", <>Buy or sell at least 1 lot of a futures contract, for example <b>BTCUSD</b>. Q-Helios protects open futures positions only.</>],
  ["Make an API key", <>On Delta open <b>Account → API Keys → Create</b>. Tick <b>Read Data</b> and <b>Trading</b>. Under allowed IP
    addresses, add the address the Q-Helios pop-up shows you.</>],
  ["Copy the key and secret together", <>Delta shows the <b>secret only once</b>. Copy both straight away with the copy buttons.</>],
  ["Connect it here", <>Click <b>Connect my demo key</b> and paste both. Q-Helios checks it reads your account.</>],
  ["Press Protect my positions", <>On the <b>My Delta</b> page pick a take-profit style and press the button. Q-Helios places a stop-loss
    and take-profit on every open position.</>],
  ["Check on Delta", <>Open <b>Stop Orders</b> on demo.delta.exchange: your new orders are there. Your key is now removed from this browser.</>],
];

const TERMS = [
  ["Stop-loss", "An order that closes your position if the price moves against you, so a loss can't grow past a level you chose."],
  ["Take-profit", "An order that closes your position when the price reaches your target, locking in the gain."],
  ["Trailing stop", "A stop that Delta moves up for you as the price rises (down for a short), so it follows a winning trade."],
  ["Reduce-only", "The order can only shrink or close a position, never open a new one. Every order Q-Helios places is reduce-only."],
  ["Swing low", "The lowest price of the last 24 hours. Q-Helios puts the stop just under it, where a normal dip shouldn't reach."],
];

export default function AboutStops() {
  return (
    <section>
      <h2>How to set your stop-loss</h2>
      <p className="lead">A step-by-step guide to protecting your Delta demo positions with Q-Helios in about two minutes.</p>
      <InShort>Q-Helios reads your positions with <b>your own demo key</b>, works out a stop-loss and take-profit from the price chart,
        and places them on Delta when you press the button. The key is <b>never saved</b>.</InShort>
      <div className="card stack">
        <b>Steps</b>
        <ol className="stack" style={{ margin: 0, paddingLeft: 20 }}>
          {STEPS.map(([t, d]) => <li key={t}><b>{t}.</b> {d}</li>)}
        </ol>
        <div className="row">
          <button className="btn primary" type="button" onClick={openDeltaKeyPopup}>Connect my demo key</button>
          <a className="btn" href="#/my-delta">Go to My Delta</a>
        </div>
      </div>
      <div className="card stack" style={{ marginTop: 16 }}>
        <b>Words you'll see</b>
        <table><tbody>{TERMS.map(([t, d]) => <tr key={t}><td><b>{t}</b></td><td>{d}</td></tr>)}</tbody></table>
      </div>
      <div className="card stack" style={{ marginTop: 16 }}>
        <b>Safety</b>
        <ul className="stack" style={{ margin: 0, paddingLeft: 20 }}>
          <li>Use a <b>demo</b> key only. Q-Helios never places orders on a real account from this page.</li>
          <li>Your key stays in this browser tab, is sent only with your own requests, and is removed once your orders are placed,
            after 30 minutes, or when you close the tab.</li>
          <li>Stops you already have are kept, never loosened or replaced.</li>
          <li>If something goes wrong, you can cancel any order on Delta yourself under <b>Stop Orders</b>.</li>
        </ul>
      </div>
      <p className="note">Q-Helios doesn't recommend trades. A stop-loss can fill below its price in a fast market (slippage).</p>
    </section>
  );
}
