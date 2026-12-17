# Q-Helios: a crash test for Delta's Algo Marketplace

**Team CodeREX · Delta Exchange × IIT Bombay Techfest 2026–27**
**Live app:** https://q-helios.vercel.app/app/ · backup: https://q-helios.onrender.com/app/
Start with the ▶ **3-minute tour** button on the first page.

## The problem
A Marketplace strategy card shows a 7-day return and drawdown. A trader subscribes on that, but a quiet week hides
how bad a bad day can be. In Delta's own published trades, **12 of 15 strategies** had a "fine-looking" week (0% or
better) followed by a week that lost 5% or more: **199 times in 1,420 such days (14.0%)**. About **1,969
subscriptions ($689,246)** sit in those 12 strategies. *(Data refresh of 16 Dec 2026; figures move with each refresh.)*

## What Q-Helios does
Before you subscribe, it crash-tests the strategy on real market days and shows the answer next to the card. It
never recommends a strategy: it shows facts, and acts on Delta only by **your** rules and after **your** confirmation.

### 1. Check before you subscribe (the main page)
| Step | What happens (all live, nothing hard-coded) |
|---|---|
| **Pick** a strategy, stake and stop-loss | Loads its latest trades from Delta's public Marketplace data |
| **Size it to your limit** | The most money that keeps a bad day inside your own $ limit; one click resizes |
| **How it would lose** | Re-runs the trades through ±5/10% moves, the year's worst real days and 1-in-20 / 1-in-100 days (Black–Scholes for options, futures payoff): a loss **range**, not one number |
| **Near misses** | How often the market already moved that far while the strategy happened to be out |
| **Behaviour alarm** | Is it trading unlike its own past? (Mann–Whitney + CUSUM tests) |
| **Falls together** | Warns if it loses on the same days as strategies you already hold |
| **Your rule → stop or hedge** | Builds a reduce-only stop-loss, or a hedge (buy puts/calls) only when your futures could lose more than your limit. Preview first, sent only on confirm |

Every input can be changed (strategy, stake, stop-loss %, scenario, pricing method, trades tested, leverage) and
every number recalculates.

### 2. Act on Delta (signed orders on the demo account)
- **Every trader uses their own key:** a popup asks for your own Delta demo API key and secret. They stay in your
  browser tab only, are used for your requests only and are never saved or logged. The site owner's key is used only
  on the owner's own computer.
- **My Delta account:** your demo positions and open orders, and what a bad day would cost the whole account.
- **Analyze my own account:** paste any demo or real Delta key (read-only is enough) for a one-off check: bad-day
  cost, stop health, and stop-loss / take-profit prices to copy into Delta yourself.
- **Stop-loss & take-profit panel:** suggested prices for each open position, placed on Delta only after a preview
  and your press of Place.
- **How to set your stop-loss:** a plain guide to choosing a stop.
- **Stop-loss:** places, keeps, replaces or cancels reduce-only stops; blocks a stop past the liquidation price or
  already passed by the price.
- **Hedge:** buys protective options at the ask (filled at once or cancelled) when your limit would be broken.
- **Order guard:** crash-tests the whole account *with* a drafted futures order and **blocks** it if the worst day
  passes your limit, showing the most lots that fit.
- **Stop health:** checks each open stop: distance, lots covered, past liquidation.
- **Autopilot** (off until you switch it on): every minute places or resizes stops by your rules (a rule that fired, a
  $ or % limit, or the chart's swing low); can hand the stop to Delta's own trailing stop; adds take-profit orders in
  four styles. Safety: new stop before old one is cancelled, one cycle at a time, max 20 changes an hour, three
  refused cycles in a row switch it off with the reason. Dry run and "run now" buttons included.
- **Your rules & stops:** "When THIS happens, do THAT" rules on a strategy's bad-day loss or near misses: alert you
  or set a stop.
- **Daily brief:** next morning: the market, your strategies' trades, which rules fired and every order sent, with
  the reason. On the page or by **Telegram**.
- **Subscribe checklist:** all the Check answers on one sheet to print or save as PDF, plus the questions only you
  can answer.
- A **real-money account** exists in code but stays locked behind separate keys and a typed confirmation.

### 3. Compare and proof
- **Compare strategies:** 2–4 side by side on the same bad days.
- **Is it acting differently?** Every strategy tested only against its own past.
- **How accurate is it?** Every finished trade re-run and compared with Delta's real result (numbers below).
- **How the AI works:** each model, its one job, its test on unseen trades, and the tests that failed.
- **Plain-English explanations** of any strategy or trade (see AI section).

### 4. Portfolio tools
- **My portfolio:** what your strategies would lose together on a bad day, and which ones fall on the same days.
- **Build a portfolio:** enter a budget; for each risk level, the mix that earned most in the past (efficient frontier).
- **Leverage:** on each strategy's page, what ×2, ×3, ×5, ×10 does to its worst day.
- **What-if:** change amounts in a portfolio and see the bad-day loss move.
- **Subscribers:** each subscriber gets a report: their combined loss, their rules, and options that would have lost less.

### 5. For Delta
- **Risk label for every card**, embeddable on any page (`/label`, `#/embed/<id>`).
- **Risk across the Marketplace:** risk of every strategy weighted by the money subscribers have put in.
- **Risk desk:** on a real past day, how many subscriptions lose or are wiped out. Example, 20 Aug 2026 (BTC +11.7%):
  **2,328 lose, 578 wiped out, about −$380,500**. The **value calculator** shows a 20% stop on every subscription that
  day: **578 wiped out → 0, $233,191 kept, 2,182 stop orders through Delta**.
- **Provider pre-listing check:** a strategy provider uploads a trade CSV (sample provided) and gets the same crash
  test before listing.
- **Wording for legal review:** every fixed sentence customers see, read from the same code the pages use.
- **Trader survey:** a 1-minute anonymous survey to check the problem is real, with live results.

### 6. Data behind it
- **Prices:** Delta's hourly and 1-minute candles, tickers, option mark prices and implied volatility (BTC, ETH)
  from `api.india.delta.exchange`.
- **The bad days we test:** fixed 5% and 10% moves, the year's biggest real days, and 1-in-20 / 1-in-100 days.
- **Strategies and trades** from Delta's public Marketplace endpoints, refreshed by a loader script.

## The AI, and how we checked it
| Model | Job | Result on data it never saw |
|---|---|---|
| Crash engine | Loss range for a trade on a given move | 878 finished trades: **90.8% inside our range, direction right 98.2%, typical error 0.18 pts** |
| XGBoost position model | Guess a futures strategy's next side | Used only where it beats simple rules: 6 of 10 futures strategies, right 63–96% |
| Local language model (llama3.2, optional) | Reword fixed facts into plain English | Each sentence checked: no new numbers, no flipped direction, no advice words; else the fact is shown as written |
| Early-warning tests | Sense trouble before it happens | 5 tests with settings fixed in advance: **none passed**, and the app says so |

## Settings and extras
Light/dark mode · show amounts in **rupees** at your own rate · access key for protected features · a live ticker of
each strategy's 1-in-100 day · status light showing the database connection · API docs at `/docs`.

## Tech
**Backend:** FastAPI, SQLAlchemy, Neon Postgres, numpy/scipy, XGBoost · **Frontend:** React + Vite ·
**Hosting:** Vercel (Mumbai region) and Render, both from this repo; `Dockerfile` for any server.

**Run it yourself** (Python 3.12+ and the two Neon addresses, which are not in the code):
```bash
python -m venv .venv && .venv\Scripts\activate          # Mac/Linux: source .venv/bin/activate
pip install -r requirements.txt
copy .env.example .env.local                             # Mac/Linux: cp; fill DATABASE_URL, DATABASE_URL_UNPOOLED
uvicorn app.main:app                                     # open http://127.0.0.1:8000/app/
```

## Limits we state openly
- Losses are measured on a $1,000 stake and converted with each strategy's margin learned from its trades.
- Orders go to Delta's **demo** account. Delta keys with Trading permission accept only whitelisted (Indian) IP
  addresses, so each trader adds the server's address, shown in the key popup, to their key. A host whose address
  keeps changing (like Vercel) can't be whitelisted for good; a fixed-IP server or a laptop works.
- On Vercel the autopilot loop and background cache warm-up are off (it only runs while answering a request).
- Q-Helios shows facts; it is not investment advice.
