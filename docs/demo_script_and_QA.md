# Q-Helios: 3-minute demo script and hard questions (Team CodeREX, Round 2)

Numbers below are from the refresh of 16 Dec 2026, 23:06 IST. **They move every hour** (new trades, new prices). On the morning of the
demo, open each page and copy the current numbers into the brackets, so what you say matches the screen.

---

## Before you go on stage (checklist)

- [ ] Server running: `.venv/bin/python -m uvicorn app.main:app` (Windows: `.venv\Scripts\python`) → http://127.0.0.1:8000/app/
- [ ] The venue's internet address added to the Delta demo key, then open My Delta to check it reads
- [ ] Backup ready: offline demo recorded the night before (`QH_OFFLINE=1`), in case Wi-Fi or Neon fails
- [ ] Browser zoom 125% so the back row can read it; close other tabs
- [ ] Page open on **Overview**, tour NOT started yet
- [ ] Survey link ready on a phone / QR code: `http://<laptop-ip>:8000/app/?event=1#/survey`
- [ ] One person talks, one person clicks. Decide who answers which kind of question (see the end)

---

## The 3-minute script

Press **▶ 3-minute tour** at the start. The bar at the top shows where you are. **Next →** moves on.

### 0:00 to 0:20: The hook (before pressing the tour)
> "Delta's Algo Marketplace shows each strategy's last 7 days. We asked one question with Delta's own data:
> how often did that card look fine right before a bad week?"

### 0:20 to 0:55: Step 1, The problem (Overview)
Point at the four numbers in "Why this matters".
> "**[12] of [15]** strategies looked fine on their 7-day card, 0% or better, and then lost 5% or more the next
> week. It happened on **[199]** days. The worst: **[−49.4%]** in one week, right after a fine-looking card.
> Today **[1,969]** subscribers, **[$689,246]**, are in those strategies. This isn't a survey or a guess; it's
> Delta's own published trades."

### 0:55 to 1:40: Step 2, Check before you subscribe (XRP Directional)
Press **Next →**, which opens **XRP Directional**.
Scroll slowly through the page.
> "Here's XRP Directional. Its card today says **[+5.91%]** and a drawdown of **[4.89%]**: it looks fine.
> Q-Helios replays a year of real market days on its actual trades. Its worst tested day is **[−27.4%]** of a
> $1,000 stake, and on 1 day in 100 it would lose **[−18.9%]**, with **[$281,951]** subscribed.
> It also shows which of your strategies would lose on the same day, and lets you set your own limit.
> We never say 'buy' or 'don't buy'. We show the numbers the card hides."

(If there's time: point at the "In plain English" box: "a local AI model rewrites these facts in plain words, and
every sentence is checked against its fact; it can't add a number.")

### 1:40 to 2:10: Step 3, For Delta
Press **Next →**.
> "For Delta it's three products on the same engine: a **risk label** that sits on every Marketplace card,
> a **risk desk** for Delta's own team, which shows, for a real day like 20 August, **[2,328]** subscriptions
> losing at once and **[578]** wiped out, and a **check before a strategy is listed**, so a provider can't
> list one that loses everything on a normal bad day."

### 2:10 to 2:40: Step 4, Is it right? (How the AI works)
Press **Next →**.
> "We re-ran **[878]** real trades the model had never seen. Delta's real result landed inside our range
> **[91%]** of the time, and the direction was right **[98%]** of the time. We also tried five ways to predict
> losses *in advance*. None beat chance, and we show that here instead of hiding it. So we don't claim we
> predict the future. We claim we show how big a bad day can be."

### 2:40 to 3:00: Step 5, Act on it, and close
Press **Next →**.
> "A trader turns their limit into a rule, and a rule into a real stop-loss order on Delta (we placed and
> triggered one on Delta's demo account), only when they confirm.
> **Q-Helios is ready for a pilot: with Delta's margin data and a staging server, the label can be on every card.**
> Thank you."

---

## If you only get 30 seconds
> "Delta's strategy cards show the last 7 days. With Delta's own data, 12 of 15 strategies looked fine right
> before losing 5% or more the next week. Q-Helios shows what a bad day would really cost, before you subscribe.
> It matches Delta's real trade results 91% of the time, and it's ready to sit on every card as a risk label."

---

## Hard questions and answers

Answer short, with the number, then stop. Never get defensive: "we tested that and it failed" is a strong answer.

**1. "91% accurate at what, exactly?"**
> "At reproducing what a market move cost. We took 878 finished trades the model never saw, gave it the coin's
> real move, and Delta's published result landed inside our range 91% of the time. It is NOT 91% at predicting
> when a loss will happen. We tested that separately and it didn't work."

**2. "So where's the AI? Isn't this just finance maths?"**
> "The core is finance maths on purpose: it's explainable, and a risk tool must be. The AI parts are: an XGBoost
> model that guesses a strategy's next side (better than simple rules for 6 of 10 futures strategies, 63–96%
> right), a statistical behaviour alarm, and a local language model that explains the numbers, with every
> sentence checked so it can't invent a number. And we tested five learned early-warning models honestly;
> none passed, and we show that."

**3. "Would Q-Helios have warned people before those bad weeks?"**
> "No, and we checked. On every fine-looking day we computed what Q-Helios would have said with only the data
> known then. Its warning didn't pick out the bad weeks. What it does show is how big a bad day can be, which
> the card hides completely."

**4. "Why should we trust your loss numbers? You don't have Delta's margin data."**
> "We learn each strategy's margin from its own published trades: Delta's ROI against our result for the same
> trade. That's how the 91% was reached. With Delta's real margin data, the numbers become exact per subscriber;
> that's the first thing a pilot would add."

**5. "Did any trader ask for this?"**
> "Delta's own data shows the problem: 1,969 subscribers are in strategies that hid a bad week. And we're
> collecting answers here at the event: [N] so far, [X]% want to see what a 10% fall would cost before
> subscribing." *(Fill in from #/survey/results on the day. If it's 0, say: "we're collecting them here today,
> the link is on screen".)*

**6. "Isn't this investment advice? SEBI rules?"**
> "Q-Helios never recommends anything. It only shows measured numbers, and every sentence customers see is listed
> on one page for Delta's legal team to approve. Our language model is blocked from advice words like 'should'
> or 'safe'."

**7. "Why would Delta pay for this? Couldn't they build it?"**
> "They could, but it's built and tested on their own data today: label, risk desk and pre-listing check. It
> protects their subscribers and their reputation when a strategy blows up. And it helps them decide which
> strategies to list."

**8. "Your early-warning models failed. Isn't that a weak project?"**
> "It's the opposite. We fixed each test's rules before running it, and published the result whatever it was.
> Many projects would show a model that only works on the data it was tuned on. Ours tells Delta exactly what
> works and what doesn't."

**9. "What happens with a crash bigger than anything in your data?"**
> "We test fixed shocks too: 5% and 10% moves for every coin, and the real worst days of the last year. A loss
> stops at −100% because positions get liquidated. A bigger-than-ever crash would be worse than our worst real
> day, which is why we show a range and never a guarantee."

**10. "How fast is it? Can it run for thousands of users?"**
> "Pages answer in a few milliseconds from a cache that refreshes every hour; a fresh crash test takes about
> half a second. For thousands of users it would need more than one server process and a shared cache; the
> code already has Docker files for that, not yet tested at scale."

**11. "Is it secure? Can someone place orders?"**
> "Reading is open; on the public site every change needs an access key, stored only as a hash. Orders go only to
> Delta's demo account: after the trader confirms a preview, or by their own rules if they switch the autopilot on; a real account needs a script the
> trader runs themselves. Requests are rate-limited."

**12. "Where does the data come from?"**
> "Delta's public APIs, the same ones its own Marketplace pages use: strategies, every published trade, hourly
> and one-minute prices, and implied volatility rebuilt from Delta's option prices. Refreshed every hour."

**13. "What's the weakest part?"**
> "Two things: margins are learned, not exact, until Delta shares its data; and one strategy, ETH Night
> Premium Pro, only matches 60% because its stop-loss exits within minutes, which hourly data can't see."

**14. "What's the ask?"**
> "A pilot: read access to margin and subscription data and a staging server. Then the label goes on the cards,
> after Delta's legal team approves the wording."

---

## Numbers cheat sheet (check on the morning)

| Number | 16 Dec, 23:06 IST | Where to check |
|---|---|---|
| Strategies that hid a bad week | 12 of 15 | Overview → Why this matters |
| Fine-looking days followed by a −5% week | 199 of 1,420 (14.0%) | Overview |
| Worst week after a fine card | −49.4% (BTC Intraday Option Scalper) | Overview |
| Subscribers in those strategies | 1,969 ($689,246) | Overview |
| XRP Directional: card / worst tested day / 1-in-100 day | +5.91%, 4.89% drawdown / −27.4% / −18.9% | Overview, Check |
| Accuracy on unseen trades | 90.8% in range, 98.2% direction, 878 trades | How the AI works / Accuracy |
| Risk desk, 20 Aug 2026 (BTC +11.7%) | 2,328 subscriptions lose, 956 half+, 578 wiped, −$380,519 | For Delta → Risk desk |
| Early-warning tests | 5 tried, 0 passed (best: behaviour alarm, p 0.16) | How the AI works |
| Position model | better than simple rules for 6 of 10 futures strategies, 63–96% | How the AI works |
| Tests in the code | 427 | `pytest` |
| Survey answers | 0 (collect at the event) | More → Trader survey → `#/survey/results` |
