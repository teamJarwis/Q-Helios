  # Q-Helios: a crash test for Delta's Algo Marketplace

**Team CodeREX · Delta Exchange × Techfest 2026–27 hackathon**
Live app: **https://web-production-b46f35ff.up.railway.app** · Start at the ▶ **3-minute tour** button on the first page.

## The problem
A Marketplace strategy card shows a 7-day return and drawdown. A trader subscribes based on that, but a quiet
week hides how bad a bad day can be. In Delta's own published trades, **12 of 15 strategies** had at least one
"fine-looking" week (0% or better) followed by a week that lost 5% or more: **199 times in 1,420 such days (14.0%)**.
The worst was BTC Intraday Option Scalper, −49.4% in the week after it looked fine. About **1,969 of today's
subscriptions ($689,246)** sit in those 12 strategies. *(Figures from the data refresh of 16 Dec 2026, 23:06 IST; they move with each refresh.)*

## What Q-Helios does
Before you subscribe, it crash-tests the strategy on real market days and puts the answer next to the card:

| Step on the **Check before you subscribe** page | What the system does (live) |
|---|---|
| 1. Pick a strategy, a stake and a stop-loss | Loads its last trades from Delta's published Marketplace data; **Size it to your limit** gives the most money that keeps a bad day inside your own $ limit (one click resizes) |
| 2. **How it would lose** | Re-runs those trades through ±5/10% moves, the year's worst real days and 1-in-20/1-in-100 days (Black–Scholes for options, futures payoff), giving a loss range, not one number |
| 3. **Near misses** | Counts how often the market already moved that far while the strategy happened to be out |
| 4. **Behaviour alarm** | Tests whether the strategy is trading unlike its own past (Mann–Whitney + CUSUM) |
| 5. **Falls together** | Warns if it loses on the same days as strategies you already hold |
| 6. **Your rule → stop or hedge on Delta** | If your own rule fires, it builds a reduce-only stop-loss order; or, only when your open futures could lose more than your limit, it prepares a **hedge** (buy puts/calls). Preview and reason first; sent only when you confirm |
| 7. **Daily brief** | Next morning: how the market moved, what your strategies did, which rules fired and what was sent to Delta, and why (page or Telegram) |
| Before you trade | **Order guard** crash-tests your whole Delta account with a drafted futures order and **blocks** it if the worst day passes your limit (showing the most lots that fit); **Stop health** checks each open stop (distance, lots covered, past liquidation); **Compare** 2–4 strategies side by side; a printable **Subscribe checklist** |

Example (XRP Directional): the card shows +5.91% for the week (drawdown 4.89%); Q-Helios' worst tested day is
−27.4% on a $1,000 stake, a 1-in-100 day −18.9%, with $281,951 subscribed.

**Autopilot (optional, demo account, off until you switch it on):** every minute it places or resizes reduce-only
stop-loss orders by your own rules (a rule that fired, a $ or % limit, or the chart's swing low), can hand the stop
to Delta's own trailing stop so it keeps moving with this computer off, and can add take-profit orders in four
styles. A new stop is placed before the old one is cancelled, only one cycle runs at a time, at most 20 changes an
hour, and three refused cycles in a row switch it off with the reason.

**Judges can change inputs** (strategy, stake, stop-loss %, scenario, pricing method, number of trades tested,
leverage, a portfolio mix) and every number is recalculated. Nothing on the page is hard-coded.

## Delta's real APIs
- **Market data:** hourly and 1-minute candles, tickers, option mark prices and implied volatility from
  `api.india.delta.exchange`; Marketplace strategies and trades from Delta's public strategy endpoints.
- **Orders (signed with our own API key, demo/testnet account):** reads positions and open orders, **places**
  reduce-only stop-loss orders, cancels and replaces an older stop, **hedges** by buying options at the ask (filled at once
  or cancelled), **resizes** a subscription to your loss limit, and **blocks** orders: a stop past the liquidation price or already
  passed by the price, and (order guard) any futures order that would take the account's worst tested day past your
  limit, before it reaches Delta. Tested end to end on the demo account: place → keep →
  replace → the stop fired on Delta.

## The AI, and how we checked it
- **Crash engine accuracy:** every finished Marketplace trade (878 unseen trades) was re-run with the coin's real move
  and compared with Delta's own result: **90.8% inside our range, direction right 98.2%, typical error 0.18 pts.**
- **XGBoost position model:** guesses a futures strategy's next side; used only where it beats simple rules on newer
  trades (6 of 10 futures strategies today, right 63–96% of the time on trades it never saw).
- **Plain-English explanations:** a local language model (llama3.2) rewords fixed facts. Each sentence is checked
  against its fact (no new numbers, no flipped direction, no advice words); if it fails, the fact is shown as written.
- **Honest results:** we tried five "sense it early" tests with settings fixed in advance. None passed, and the app
  says so on the **How the AI works** page. Q-Helios never recommends a strategy; it shows facts.

## Value for Delta
- **Retention:** subscribers who lose more than they expected leave. A clear "worst day" label sets that expectation
  before they subscribe, and a stop-loss placed through Delta's API keeps a bad day from wiping them out.
- **More orders:** every rule that fires becomes a stop order on Delta (place, replace, cancel).
- **Risk desk for Delta:** on the real day 20 Aug 2026 (BTC +11.7%), **2,328 subscriptions would lose,
  578 would be wiped out, about −$380,500** in total. The value calculator shows what a 20% stop on every
  subscription changes that day: **578 wiped out → 0, $233,191 kept by subscribers, 2,182 stop orders through Delta**
  (leavers % and fee per order only if you type your own assumption).
- **For providers:** a pre-listing check (upload a trade CSV) and an embeddable risk label (`/label`, `#/embed/<id>`).
- **Light to ship:** one Python service plus Postgres, using only Delta's public and order APIs.

## Run it yourself
You need Python 3.12+ and the two Neon database addresses (they are not in the code).
**On a Mac**, one script does the setup (it asks before downloading anything): `bash scripts/setup_mac.sh`.
By hand:
```bash
python3 -m venv .venv && source .venv/bin/activate     # Windows: .venv\Scripts\activate
pip install -r requirements.txt
cp .env.example .env.local     # paste DATABASE_URL, DATABASE_URL_UNPOOLED (+ optional DELTA_API_KEY/SECRET)
uvicorn app.main:app           # open http://127.0.0.1:8000/app/
pytest                         # all tests (they talk to Neon)
```
A `Dockerfile` is included for cloud hosting (one worker; set the same variables in the host's settings).

**Stack:** FastAPI · SQLAlchemy · Neon Postgres · numpy/scipy · XGBoost · React + Vite · Ollama (optional).
**Public site and Delta orders:** Delta API keys accept only whitelisted internet addresses, so the cloud site has no
Delta keys; the order features (My Delta, autopilot) run from a computer whose address is on the key.

**Limits we state openly:** losses are measured on a $1,000 stake and converted with each strategy's margin learned
from its trades; orders go to Delta's demo account; a real-money account stays locked behind extra keys and a typed
confirmation.
