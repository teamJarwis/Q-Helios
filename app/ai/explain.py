from __future__ import annotations

import hashlib
import json
import os
import re
import urllib.error
import urllib.request
from pathlib import Path
from typing import Callable
from app.core.paths import STATE_DIR

LLM_URL = os.getenv("QH_LLM_URL", "http://127.0.0.1:11434")
LLM_MODEL = os.getenv("QH_LLM_MODEL", "llama3.2")
TIMEOUT_S = 180
KEEP_ALIVE = os.getenv("QH_LLM_KEEP_ALIVE", "2h")
MAX_WORDS_PER_SENTENCE = 45
CACHE_FILE = STATE_DIR / "explanations.json"

SYSTEM = (
    "You reword facts about a crypto trading strategy's risk into plain English for a beginner.\n"
    "Rules:\n"
    "- One sentence per fact, same order. Keep EVERY number of the fact (you may round) and add no number.\n"
    "- Keep who does what: a coin's PRICE rises or falls; the STRATEGY gains or loses money.\n"
    "- Never give advice or an opinion: do not use the words should, recommend, advise, safe, risky, "
    "cautious, careful, good, bad, worth, avoid, consider. Do not say whether to subscribe.\n"
    "- Short, simple words. No lists, no headings, no greeting."
)

ADVICE = re.compile(
    r"\b(should|shouldn't|recommend\w*|advis\w*|advice|suggest\w*|safe\w*|risky|cautio\w*|careful\w*|"
    r"good|bad|great|worth|avoid\w*|consider\w*|must|ought|buy|invest\w*|wise\w*|smart)\b", re.I)
NUMBER = re.compile(r"\d[\d,]*(?:\.\d+)?")


def _pct(x: float | None) -> str:
    return f"{abs(x):.1f}%" if x is not None else "no number"


MOVE = re.compile(r"^(\w+) ([+−-])(\d+(?:\.\d+)?)% in a day$")
REAL_DAY = re.compile(r"^Real day (.+?): (\w+) [−-](\d+(?:\.\d+)?)%$")


def move_parts(scenario_name: str) -> tuple[str, str, str] | None:
    m = MOVE.match(scenario_name)
    return (m.group(1), "rises" if m.group(2) == "+" else "falls", m.group(3)) if m else None


def move_words(scenario_name: str) -> str:
    parts = move_parts(scenario_name)
    if parts is None:
        return f"the market has the day '{scenario_name.replace(chr(0x2212), '-')}'"
    coin, way, size = parts
    return f"the price of {coin} {way} {size}% in one day"


FIXED = ("Strategy:", "Behaviour alarm says:", "Q-Helios has no", "Trade:", "In short:", "Behaviour alarm when it opened:")


def facts_for(card, drift) -> list[str]:
    lines: list[str] = []
    name = card.strategy_name if card is not None else (drift.strategy_name if drift is not None else "this strategy")
    coin = drift.coin if drift is not None else ""
    lines.append(f"Strategy: {name}" + (f", which trades {coin}." if coin else "."))
    if card is None or not card.has_enough_data:
        lines.append("Q-Helios has no risk numbers for it yet (not enough data).")
    else:
        for c in card.crash:
            if not c.has_enough_data or c.loss_pct is None or c.loss_pct >= 0:
                continue
            if coin and not c.scenario_name.startswith(coin + " "):
                continue
            lines.append(f"If {move_words(c.scenario_name)}, the strategy would lose about {abs(c.loss_pct):.1f}% "
                         f"of the money put in.")
            lines.append(f"That loss could be anywhere from {abs(c.loss_high_pct):.1f}% to {abs(c.loss_low_pct):.1f}%.")
            parts = move_parts(c.scenario_name)
            if c.near_miss_count and parts:
                way = "rose" if parts[1] == "rises" else "fell"
                lines.append(f"In the past the price of {parts[0]} {way} {parts[2]}% or more in a day "
                             f"{c.near_miss_count} time(s) while the strategy had no trade open (near misses).")
        worst = next((c for c in card.crash if c.scenario_id == card.worst_scenario_id), None)
        if worst is not None and card.worst_scenario_loss_pct is not None and card.worst_scenario_loss_pct < 0:
            m = REAL_DAY.match(worst.scenario_name)
            loss = abs(card.worst_scenario_loss_pct)
            lines.append(f"On the real day {m.group(1)} the price of {m.group(2)} fell {m.group(3)}%; the strategy "
                         f"would have lost about {loss:.1f}% of the money put in, its worst tested day." if m
                         else f"Its worst tested day is when {move_words(worst.scenario_name)}: the strategy would "
                              f"lose about {loss:.1f}% of the money put in.")
        if card.var_99_pct is not None:
            lines.append(f"Replaying a year of real price moves, on the worst 1 day in 100 the strategy would lose "
                         f"at least {_pct(card.var_99_pct)}.")
        if card.es_99_pct is not None:
            lines.append(f"On those worst days it would lose {_pct(card.es_99_pct)} on average.")
        if card.total_subscribed_usd:
            lines.append(f"Its {card.subscribers or 0} subscribers have ${card.total_subscribed_usd:,.0f} in it.")
        if card.total_subscribed_usd and card.money_at_risk_99_usd is not None:
            lines.append(f"About ${abs(card.money_at_risk_99_usd):,.0f} of that could be lost on such a "
                         f"1-in-100 day.")
        if card.model_side:
            lines.append(f"Q-Helios' position model guesses its next trade will be {card.model_side}, so it was "
                         f"tested that way.")
            lines.append(f"That model guessed {card.model_side_accuracy_pct:.0f}% of past trades it had not seen "
                         f"correctly.")
    if drift is not None:
        lines.append(f"Behaviour alarm says: {drift.headline}")
        r = drift.results
        if r.has_enough_data and r.recent_avg_pct is not None and r.baseline_avg_pct is not None:
            lines.append(f"Its last {r.recent_trades} trades made {r.recent_avg_pct:+.2f}% each on average.")
            lines.append(f"Its {r.baseline_trades} trades before those made {r.baseline_avg_pct:+.2f}% each on average.")
            if r.recent_win_pct is not None and r.baseline_win_pct is not None:
                lines.append(f"It won {r.recent_win_pct:.0f}% of its last {r.recent_trades} trades, against "
                             f"{r.baseline_win_pct:.0f}% before.")
    return lines


def template_text(facts: list[str]) -> str:
    return " ".join(facts)


def _decimals(token: str) -> int:
    return len(token.split(".")[1]) if "." in token else 0


def _numbers(text: str) -> list[str]:
    return [t.replace(",", "") for t in NUMBER.findall(text)]


def _matches(fact_value: float, token: str) -> bool:
    value = float(token)
    return abs(fact_value - value) < 1e-9 or abs(round(fact_value, _decimals(token)) - value) < 1e-9


def number_problems(sentence: str, fact: str) -> list[str]:
    known = [float(t) for t in _numbers(fact)]
    written = _numbers(sentence)
    added = [t for t in written if not any(_matches(k, t) for k in known)]
    left_out = [t for t in _numbers(fact) if not any(_matches(float(t), w) for w in written)]
    problems = []
    if added:
        problems.append("numbers not in the fact: " + ", ".join(dict.fromkeys(added)))
    if left_out:
        problems.append("numbers of the fact left out: " + ", ".join(dict.fromkeys(left_out)))
    return problems


NEGATION = re.compile(r"\b(no|not|never|none|nothing|without)\b|n't", re.I)
OPPOSITES = [
    (re.compile(r"\b(fall|falls|fell|fallen|drops?|dropped|down)\b", re.I),
     re.compile(r"\b(rise|rises|rose|risen|climbs?|climbed|up)\b", re.I)),
    (re.compile(r"\b(lose|loses|lost|losing|loss|losses)\b", re.I),
     re.compile(r"\b(gain|gains|gained|profit\w*|earn\w*)\b", re.I)),
]


def meaning_problems(sentence: str, fact: str) -> list[str]:
    problems = []
    if bool(NEGATION.search(fact)) != bool(NEGATION.search(sentence)):
        problems.append("a 'not/no' was added or dropped")
    for one, other in OPPOSITES:
        for a_side, b_side in ((one, other), (other, one)):
            if a_side.search(fact) and not b_side.search(fact):
                if not a_side.search(sentence) or b_side.search(sentence):
                    problems.append(f"direction changed (the fact says '{a_side.search(fact).group(0)}')")
    return problems


def check(sentence: str, fact: str) -> list[str]:
    if not sentence.strip():
        return ["it is empty"]
    problems = number_problems(sentence, fact)
    words = len(sentence.split())
    if words > MAX_WORDS_PER_SENTENCE:
        problems.append(f"too long ({words} words, at most {MAX_WORDS_PER_SENTENCE})")
    problems += meaning_problems(sentence, fact)
    advice = sorted({m.lower() for m in ADVICE.findall(sentence)} - {m.lower() for m in ADVICE.findall(fact)})
    if advice:
        problems.append("advice or opinion words: " + ", ".join(advice))
    return problems


SCHEMA = {"type": "object", "properties": {"sentences": {"type": "array", "items": {"type": "string"}}},
          "required": ["sentences"]}


def ask_ollama(messages: list[dict]) -> list[str]:
    body = json.dumps({"model": LLM_MODEL, "messages": messages, "stream": False, "format": SCHEMA,
                       "keep_alive": KEEP_ALIVE,
                       "options": {"temperature": 0.2, "num_predict": 900}}).encode()
    request = urllib.request.Request(f"{LLM_URL}/api/chat", data=body, headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(request, timeout=TIMEOUT_S) as reply:
            content = json.loads(reply.read())["message"]["content"]
    except (urllib.error.URLError, TimeoutError, OSError, KeyError, ValueError) as err:
        raise RuntimeError(f"the local model didn't answer ({err})") from err
    try:
        sentences = json.loads(content)["sentences"]
    except (ValueError, KeyError, TypeError):
        return []
    return [str(x).strip() for x in sentences] if isinstance(sentences, list) else []


def model_status() -> dict:
    try:
        with urllib.request.urlopen(f"{LLM_URL}/api/tags", timeout=3) as reply:
            names = [m.get("name", "") for m in json.loads(reply.read()).get("models", [])]
    except (urllib.error.URLError, TimeoutError, OSError, ValueError):
        return {"running": False, "has_model": False, "model": LLM_MODEL}
    has = any(n == LLM_MODEL or n.split(":")[0] == LLM_MODEL for n in names)
    return {"running": True, "has_model": has, "model": LLM_MODEL}


_memory: dict[str, dict] = {}


def _load_file() -> dict:
    try:
        return json.loads(CACHE_FILE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def _save(key: str, answer: dict) -> None:
    _memory[key] = answer
    try:
        saved = _load_file()
        saved[key] = answer
        from app.core.safe_write import write_text_atomic
        write_text_atomic(CACHE_FILE, json.dumps(saved, ensure_ascii=False, indent=1))
    except OSError:
        pass


def _request(facts: list[str]) -> list[dict]:
    numbered = "\n".join(f"{i + 1}. {f}" for i, f in enumerate(facts))
    return [{"role": "system", "content": SYSTEM},
            {"role": "user", "content": f"Rewrite each of these {len(facts)} facts as one plain sentence, in the "
                                        f"same order. Answer as JSON {{\"sentences\": [...]}}.\n\n{numbered}"}]


def explain(facts: list[str], ask: Callable[[list[dict]], list[str]] = ask_ollama, use_cache: bool = True) -> dict:
    key = hashlib.sha256((LLM_MODEL + "\n" + "\n".join(facts)).encode()).hexdigest()
    if use_cache:
        if key in _memory:
            return _memory[key]
        saved = _load_file().get(key)
        if saved:
            _memory[key] = saved
            return saved
    final: list[str | None] = [f if f.startswith(FIXED) else None for f in facts]
    problems: dict[int, list[str]] = {}
    todo = [i for i in range(len(facts)) if final[i] is None]
    messages = _request([facts[i] for i in todo])
    attempts = 0
    for _ in range(2 if todo else 0):
        attempts += 1
        try:
            written = ask(messages)
        except RuntimeError as err:
            return {"text": template_text(facts),
                    "sentences": [{"text": f, "source": "rules", "fixed": f.startswith(FIXED)} for f in facts],
                    "source": "rules", "model": None, "problems": [str(err)], "attempts": attempts}
        for j, i in enumerate(todo):
            sentence = written[j] if j < len(written) else ""
            found = check(sentence, facts[i])
            if found:
                problems[i] = found
            else:
                final[i] = sentence
                problems.pop(i, None)
        todo = [i for i in range(len(facts)) if final[i] is None]
        if not todo:
            break
        retry = "\n".join(f"{n + 1}. {facts[i]}  (problem last time: {'; '.join(problems[i])})"
                           for n, i in enumerate(todo))
        messages = _request([facts[i] for i in todo])
        messages[-1]["content"] += "\n\nLast time these went wrong; keep every number of the fact and add none:\n" + retry
    sentences = [{"text": facts[i], "source": "rules", "fixed": True} if facts[i].startswith(FIXED)
                 else {"text": facts[i], "source": "rules", "fixed": False} if final[i] is None
                 else {"text": final[i], "source": "local AI", "fixed": False} for i in range(len(facts))]
    by_ai = sum(1 for x in sentences if x["source"] == "local AI")
    rewordable = sum(1 for f in facts if not f.startswith(FIXED))
    source = "local AI" if by_ai == rewordable else ("rules" if by_ai == 0 else "local AI + rules")
    answer = {"text": " ".join(x["text"] for x in sentences), "sentences": sentences, "source": source,
              "model": LLM_MODEL, "attempts": attempts,
              "problems": [f"fact {i + 1}: {'; '.join(p)} (shown as written by rules)" for i, p in problems.items()]}
    if use_cache:
        _save(key, answer)
    return answer
