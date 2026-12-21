#!/usr/bin/env python3
"""FTEC5660 HW5 starter: a self-improving analyst for an equity research desk.

How this file works
-------------------
Step 1. You run:  python3 hw5.py --desk public_desk
Step 2. The provided code loads the desk's three files:
          learn.json  last quarter's questions WITH the desk's answers
          check.json  more answered questions, to test a new version
          test.json   new questions (used only at the end, to score you)
Step 3. improve() (YOUR CODE) starts from INITIAL_INSTRUCTIONS, finds the
        analyst's mistakes on learn.json, asks an LLM to rewrite the
        instructions, keeps a new version only if it is better, and repeats.
Step 4. The provided code answers test.json with your best instructions,
        writes best_instructions.txt, history.csv and results.csv, and
        prints your score.

You write the part marked ### YOUR CODE HERE. You may also change
INITIAL_INSTRUCTIONS and answer(). Everything below the line
"Everything below is provided" is ready to use: read it to see what the
helpers do.

Grading: we run YOUR improve() on a DIFFERENT desk whose house style is not
the same as this desk's. Rules you copy from this desk's answers will not
help there: only a loop that really learns will.
"""

from __future__ import annotations

import argparse
import ast
import csv
import json
import operator
import os
import random
import re
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

MODEL_NAME = "deepseek-v4-flash"
MAX_ROUNDS = 5      # improve() may rewrite the instructions at most this often
MAX_CALLS = 1500    # model calls improve() may make (about US$0.40)
WORKERS = 16        # questions answered at the same time

# The analyst's first instructions. You may change them, but remember: we
# grade on another desk, so do not write this desk's house style here.
INITIAL_INSTRUCTIONS = (
    "You are an analyst at an equity research desk. You answer short questions "
    "about a company's annual report using the table and the notes. Find the "
    "exact line item and the years the question asks about, read the figures "
    "with their signs, and apply the desk's convention for that kind of question. "
    "Give the final number without rounding."
)

# The reply format is added after the instructions on every call.  Asking for
# the arithmetic formula as well as the number lets the provided calculator
# evaluate the expression exactly, which protects the analyst from slips in
# long divisions.  The answer field is kept as a fallback.
ANSWER_FORMAT = """
Reply with JSON only, in exactly this shape:
{"formula": "<one arithmetic expression using the exact numbers from the report>", "answer": <the number>}
Rules for "formula": use only numbers, decimal points and + - * / ** ( ). No words, no $ signs, no % signs, no thousand separators. For a square root write **(0.5); for an n-th root write **(1/n). The formula must be the single expression that produces your answer under the instructions above.
"answer" is the value of that formula. Give amounts in the units of the table (no $ or commas) and percentages as a number (12.5 means 12.5%). Do not round to fewer than 4 decimals."""


def _formula_to_number(raw: Any) -> float | None:
    """Turn the analyst's formula into a number with the provided calc()."""
    text = str(raw).strip()
    for old, new in (("\u2212", "-"), ("\u2013", "-"), ("\u2014", "-"),
                     ("\u00d7", "*"), ("\u00f7", "/"), ("^", "**")):
        text = text.replace(old, new)
    text = text.replace("$", "").replace("%", "").replace(",", "")
    if "=" in text:
        text = text.split("=")[-1]
    text = text.strip().strip("`").strip()
    if not text or len(text) > 500:
        return None
    value = calc(text)
    if value is None or value != value or value in (float("inf"), float("-inf")):
        return None
    return value


def answer(llm: Any, instructions: str, item: dict) -> float | None:
    """Answer ONE question with the given instructions; return a number.

    The model returns a formula and a number.  The formula is evaluated with
    calc() (the provided exact calculator); the number is a fallback when the
    formula cannot be parsed.
    """
    reply = ask(llm, (instructions or "").strip() + "\n\n" + ANSWER_FORMAT,
                item["report"] + "\n\nQUESTION: " + item["question"])
    data = parse_json(reply)
    value = None
    formula = data.get("formula")
    if isinstance(formula, str) and formula.strip():
        value = _formula_to_number(formula)
    if value is None:
        value = to_float(data.get("answer"))
    return value


_KINDS = ("change", "growth", "share", "by how much", "average", "ratio")

_OPTIMIZER_SYSTEM = (
    "You are an expert in writing instructions for a language-model financial "
    "analyst. You read the analyst's mistakes on a desk's answered questions, "
    "work out the desk's unwritten house style from them, and rewrite the "
    "analyst's instructions. You always reply with valid JSON only."
)


def _kind(question: str) -> str:
    """Classify a question into one of the six fixed kinds (or other)."""
    q = re.sub(r"\s+", " ", (question or "").strip().lower())
    if q.startswith("what was the change in"):
        return "change"
    if q.startswith("what was the growth in"):
        return "growth"
    if "as a share of" in q:
        return "share"
    if q.startswith("by how much"):
        return "by how much"
    if q.startswith("what was the average"):
        return "average"
    if q.startswith("what was the ratio of"):
        return "ratio"
    return "other"


def _group_rows(rows: list[dict]) -> dict[str, dict]:
    """Count right/wrong answers per question kind and keep the wrong rows."""
    out = {k: {"n": 0, "correct": 0, "wrong": []} for k in list(_KINDS) + ["other"]}
    for r in rows:
        k = _kind(r.get("question", ""))
        out[k]["n"] += 1
        if r.get("correct"):
            out[k]["correct"] += 1
        else:
            out[k]["wrong"].append(r)
    return out


def _spread(seq: list, k: int, offset: int = 0) -> list:
    """k items spread over seq, starting at offset (rotating), no duplicates."""
    n = len(seq)
    if n <= k:
        return list(seq)
    start = offset % n
    rot = list(seq[start:]) + list(seq[:start])
    return [rot[int(i * n / k)] for i in range(k)]


def _select_mistakes(rows: list[dict], base: int = 2, cap: int = 14,
                     offset: int = 0) -> list[dict]:
    """Pick a few mistakes of each kind, not many of one kind."""
    groups = _group_rows(rows)
    order = sorted([k for k in _KINDS if groups[k]["wrong"]],
                   key=lambda k: -len(groups[k]["wrong"]))
    chosen: list[dict] = []
    seen: set[str] = set()
    for k in order:                                   # 2 per wrong kind first
        for r in _spread(groups[k]["wrong"], base, offset):
            if len(chosen) < cap and r["id"] not in seen:
                chosen.append(r)
                seen.add(r["id"])
    for k in order:                                   # then one extra for the biggest kinds
        if len(chosen) >= cap:
            break
        wrong = groups[k]["wrong"]
        if len(wrong) > base:
            for r in _spread(wrong, base + 1, offset + 1):
                if r["id"] not in seen:
                    chosen.append(r)
                    seen.add(r["id"])
                    break
    return chosen


def _build_optimizer_prompt(current: str, learn_rows: list[dict], round_no: int,
                            history: list[dict], offset: int) -> str:
    """The optimizer prompt: stats, diverse mistakes, how to diagnose, format."""
    groups = _group_rows(learn_rows)
    lines = [
        f"ROUND {round_no}. Improve the analyst instructions below. The analyst "
        "receives only these instructions and one report extract per question, "
        "and answers thousands of questions for this desk.",
        "",
        "CURRENT ANALYST INSTRUCTIONS",
        "<<<",
        current.strip(),
        ">>>",
        "",
        "PERFORMANCE ON LEARN.JSON (last quarter's answered questions; the desk's "
        "answer is the ground truth):",
    ]
    for k in list(_KINDS) + ["other"]:
        g = groups[k]
        if g["n"] == 0:
            continue
        if g["wrong"]:
            lines.append(f"- {k}: {g['n']} questions, {g['correct']} correct, "
                         f"{len(g['wrong'])} WRONG")
        else:
            lines.append(f"- {k}: {g['n']} questions, {g['correct']} correct "
                         "(all correct; do not change this rule)")
    lines += [
        "",
        "A desk's house style is unwritten but consistent: every question of the "
        "same kind follows the same convention on this desk. The kinds marked "
        "all correct already match the desk; leave them alone. For each wrong "
        "kind, work out the convention from several examples.",
        "",
    ]
    chosen = _select_mistakes(learn_rows, base=2, cap=14, offset=offset)
    lines.append(f"EXAMPLES OF MISTAKES ({len(chosen)} shown, different kinds):")
    for r in chosen:
        lines.append("")
        lines.append(mistake_text(r))
    lines += [
        "",
        "HOW TO DIAGNOSE",
        "The six question kinds are fixed, but the convention for each kind "
        "varies from desk to desk. Common alternatives to test against the "
        "numbers above:",
        "- change (\"What was the change in X from Y1 to Y2?\"): the absolute "
        "change X2-X1, or the percentage change (X2-X1)/X1*100; the sign may "
        "be signed or a magnitude.",
        "- growth (\"What was the growth in X from Y1 to Y2?\"): the total "
        "percentage change over the whole period, or the compound annual "
        "growth rate ((X2/X1)**(1/n)-1)*100 where n is the number of years "
        "between Y1 and Y2 (e.g. n=2 for 2017 to 2019, n=4 for 2015 to 2019).",
        "- share (\"How did A as a share of B change from Y1 to Y2?\"): the "
        "change in percentage points (A2/B2-A1/B1)*100, or the relative "
        "percentage change of the share ((A2/B2)/(A1/B1)-1)*100.",
        "- by how much (\"By how much did X increase/decrease from Y1 to "
        "Y2?\"): the absolute amount or a percentage; the sign may follow the "
        "direction word or be a positive magnitude.",
        "- average: usually the simple mean of the named years' values; check "
        "the examples for whether something else is done.",
        "- ratio (\"What was the ratio of A to B in Y?\"): A/B, B/A, or "
        "(A/B)*100.",
        "Check your hypothesis by computing it on at least two of the shown "
        "mistakes. If the analyst's number has the right size but the wrong "
        "scale or sign, look for a missing *100 or a sign convention. Be "
        "careful with negative starting values and with words like increase / "
        "decrease.",
        "",
        "WHAT TO WRITE",
        "Write complete replacement instructions for the analyst. Requirements:",
        "1. Include a clear rule for every one of the six kinds: the exact "
        "formula, what each symbol means, and the sign convention.",
        "2. Rules must be general for a kind of question. Never mention a "
        "company, a specific line item, or a number from the examples.",
        "3. Never tell the analyst to round. Say to keep full precision.",
        "4. Do not describe the JSON output format; the harness adds it.",
        "5. Keep it concise and unambiguous, about 150-350 words. Plain text "
        "with short lines or bullets, no markdown headers.",
        "",
        "Reply with JSON only, no markdown fences:",
        '{"diagnosis": "one short sentence per wrong kind naming the rule you inferred", '
        '"instructions": "the complete new analyst instructions"}',
    ]
    if history:
        lines.insert(2, "Previous rounds: " + "; ".join(
            f"round {h.get('round')}: candidate check {h.get('check_score')}, "
            f"kept={h.get('kept')}" for h in history[-3:]))
    return "\n".join(lines)


def _extract_instructions(reply: str) -> str:
    """Pull the new instructions out of the optimizer's JSON reply."""
    if not isinstance(reply, str) or not reply.strip():
        return ""
    text = ""
    obj = parse_json(reply)
    if isinstance(obj, dict) and isinstance(obj.get("instructions"), str):
        text = obj["instructions"]
    if len(text.strip()) < 30:
        raw = reply.strip()
        m = re.search(r"```(?:json|text|markdown)?\s*(.*?)```", raw, re.S)
        if m:
            raw = m.group(1).strip()
        try:
            obj2 = json.loads(raw)
            if isinstance(obj2, dict) and isinstance(obj2.get("instructions"), str):
                text = obj2["instructions"]
        except Exception:
            pass
    if len(text.strip()) < 30:
        raw = reply.strip()
        if not raw.startswith("{") and len(raw) < 6000:
            text = raw
    text = (text or "").strip().strip('"').strip()
    if len(text) < 30 or len(text) > 8000:
        return ""
    return text


def improve(llm: Any, llm_creative: Any, learn: list[dict], check: list[dict],
            max_rounds: int = MAX_ROUNDS) -> tuple[str, list[dict]]:
    """Self-improving loop: hill-climb with sampled rewrites and a check gate.

    Each round: show the current best instructions plus a diverse sample of
    its mistakes on learn.json to the optimizer (llm_creative); score each
    candidate on check.json; keep the best candidate only if it beats the
    current best (by a margin after round 1). Stop at max_rounds, once the
    check score reaches 99.5+, when two rounds in a row fail to improve, or
    before the 1,500-call budget is exhausted.
    """
    start_calls = llm.calls()
    budget = 1480                                 # leave a safety margin under 1,500
    history: list[dict] = []

    def spent() -> int:
        return llm.calls() - start_calls

    best = INITIAL_INSTRUCTIONS
    best_check, _ = score(llm, best, check)
    print(f"[improve] round 0: initial check score {best_check:.1f} "
          f"({spent()} calls)")
    learn_rows: list[dict] | None = None
    stale = True                                  # learn_rows useless after best changes
    no_improve = 0

    for round_no in range(1, max_rounds + 1):
        if stale or learn_rows is None:
            if spent() + len(learn) > budget:
                print("[improve] stop: not enough calls to score learn")
                break
            _, learn_rows = score(llm, best, learn)
            stale = False
        wrong = sum(1 for r in learn_rows if not r.get("correct"))
        print(f"[improve] round {round_no}: learn accuracy "
              f"{100 * (len(learn_rows) - wrong) / max(len(learn_rows), 1):.1f}%, "
              f"{wrong} wrong, best check {best_check:.1f}")
        if wrong == 0 and best_check >= 99.5:
            print("[improve] stop: learn and check are both perfect")
            break

        remaining = budget - spent()
        n_candidates = 2 if remaining >= 300 else 1
        if remaining < 110:
            print("[improve] stop: budget exhausted")
            break

        candidates: list[tuple[str, int]] = []
        for ci in range(n_candidates):
            prompt = _build_optimizer_prompt(best, learn_rows, round_no, history,
                                             offset=(round_no * 7 + ci * 3))
            reply = ask(llm_creative, _OPTIMIZER_SYSTEM, prompt)
            cand = _extract_instructions(reply)
            if not cand:
                print(f"  candidate {ci + 1}: no usable reply from optimizer")
                continue
            if any(cand == old for old, _ in candidates):
                continue
            candidates.append((cand, ci))
        if not candidates:
            history.append({"round": round_no, "check_score": round(best_check, 2),
                            "kept": False, "best_check_score": round(best_check, 2),
                            "instructions": best, "candidate_scores": "",
                            "learn_wrong": wrong})
            no_improve += 1
            if no_improve >= 2:
                break
            continue

        scored: list[tuple[float, str, int]] = []
        for cand, ci in candidates:
            if spent() + len(check) > budget:
                print("  stop scoring candidates: budget")
                break
            cs, _ = score(llm, cand, check)
            scored.append((cs, cand, ci))
            print(f"  candidate {ci + 1}: check score {cs:.1f}")
        if not scored:
            no_improve += 1
            if no_improve >= 2:
                break
            continue

        cs, cand, ci = max(scored, key=lambda x: x[0])
        margin = 0.0 if round_no == 1 else 1.0     # one question of 100 may be luck
        kept = (cs > best_check) if margin == 0.0 else (cs >= best_check + margin)
        if kept:
            best, best_check = cand, cs
            stale = True
            no_improve = 0
        else:
            no_improve += 1
        history.append({
            "round": round_no,
            "check_score": round(float(cs), 2),
            "kept": bool(kept),
            "best_check_score": round(float(best_check), 2),
            "instructions": cand,
            "candidate_scores": ";".join(f"{x[0]:.1f}" for x in scored),
            "learn_wrong": wrong,
        })
        if best_check >= 99.5:
            print("[improve] stop: check score reached 99.5+")
            break
        if no_improve >= 2:
            print("[improve] stop: two rounds without improvement")
            break

    print(f"[improve] done: best check {best_check:.1f}, {spent()} calls, "
          f"{len(history)} rounds")
    return best, history


# Everything below is provided. No edits are needed.


def load_env_file(path: Path = Path(".env")) -> None:
    """Load the simple KEY=VALUE entries used by this homework."""
    if not path.is_file():
        return
    for raw_line in path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        os.environ.setdefault(key.strip(), value.strip().strip("\"'"))


class LimitedLLM:
    """A DeepSeek model that counts its calls and tokens.

    After ``limit`` calls it stops calling DeepSeek and returns an empty
    reply, so a loop that runs too long cannot cost a lot of money.
    Use it like the usual model: llm.invoke(messages) or
    llm.with_structured_output(MyClass).invoke(messages).
    """

    def __init__(self, model: Any, limit: int, counter: dict | None = None,
                 structured: bool = False):
        from langchain_core.callbacks import UsageMetadataCallbackHandler

        self._model = model
        self._structured = structured
        self.limit = limit
        self.counter = counter if counter is not None else {
            "calls": 0, "lock": threading.Lock(),
            "usage": UsageMetadataCallbackHandler()}

    def invoke(self, messages: Any, config: dict | None = None, **kwargs: Any):
        from langchain_core.messages import AIMessage

        with self.counter["lock"]:
            self.counter["calls"] += 1
            over = self.counter["calls"] > self.limit
        if over:
            return None if self._structured else AIMessage(content="")
        config = dict(config or {})
        config["callbacks"] = list(config.get("callbacks") or []) + [
            self.counter["usage"]]
        return self._model.invoke(messages, config=config, **kwargs)

    def with_structured_output(self, schema: Any, **kwargs: Any) -> "LimitedLLM":
        inner = self._model.with_structured_output(schema, **kwargs)
        return LimitedLLM(inner, self.limit, self.counter, structured=True)

    def calls(self) -> int:
        return min(self.counter["calls"], self.limit)

    def tokens(self) -> tuple[int, int]:
        meta = self.counter["usage"].usage_metadata.values()
        return (sum(m.get("input_tokens", 0) for m in meta),
                sum(m.get("output_tokens", 0) for m in meta))


def make_llms(limit: int) -> tuple[LimitedLLM, LimitedLLM]:
    """llm (temperature 0) does the work; llm_creative (0.8) rewrites.

    Both share one call counter and one limit.
    """
    from langchain_deepseek import ChatDeepSeek

    kw: dict[str, Any] = dict(model=os.environ.get("HW5_MODEL", MODEL_NAME),
                              timeout=60, max_retries=2)
    if os.environ.get("DEEPSEEK_API_BASE"):
        kw["api_base"] = os.environ["DEEPSEEK_API_BASE"]
    llm = LimitedLLM(ChatDeepSeek(temperature=0, **kw), limit)
    creative = LimitedLLM(ChatDeepSeek(temperature=0.8, **kw), limit, llm.counter)
    return llm, creative


def ask(llm: Any, system: str, user: str) -> str:
    """One call: a system message and a user message; returns the reply text."""
    try:
        reply = llm.invoke([("system", system), ("user", user)])
    except Exception as exc:  # a failed call counts as an empty reply
        print(f"  (model call failed: {str(exc)[:80]})")
        return ""
    return str(getattr(reply, "content", reply) or "")


def parse_json(text: str) -> dict:
    """The first {...} in the text as a dictionary ({} if there is none)."""
    match = re.search(r"\{.*\}", str(text), re.S)
    if not match:
        return {}
    try:
        value = json.loads(match.group(0))
    except json.JSONDecodeError:
        return {}
    return value if isinstance(value, dict) else {}


def to_float(value: Any) -> float | None:
    """12.5, '12.5', '12.5%', '$1,452.4', '(135)' -> a float; else None."""
    if isinstance(value, bool) or value is None:
        return None
    if isinstance(value, (int, float)):
        return float(value)
    text = str(value).strip().replace(",", "").replace("$", "").replace("%", "")
    negative = text.startswith("(") and text.endswith(")")
    try:
        number = float(text.strip("()"))
    except ValueError:
        return None
    return -number if negative else number


_OPS = {ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul,
        ast.Div: operator.truediv, ast.Pow: operator.pow,
        ast.USub: operator.neg, ast.UAdd: operator.pos}


def calc(formula: str) -> float | None:
    """A safe calculator: + - * / ** ( ), round() and abs() on numbers.

    calc("(1496.5 - 1202.9) / 1202.9 * 100") -> 24.408...
    Returns None if the formula is not valid.
    """

    def ev(node: ast.AST) -> float:
        if isinstance(node, ast.Expression):
            return ev(node.body)
        if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)):
            return node.value
        if isinstance(node, ast.BinOp) and type(node.op) in _OPS:
            right = ev(node.right)
            if isinstance(node.op, ast.Pow) and abs(right) > 100:
                raise ValueError("power too large")
            return _OPS[type(node.op)](ev(node.left), right)
        if isinstance(node, ast.UnaryOp) and type(node.op) in _OPS:
            return _OPS[type(node.op)](ev(node.operand))
        if (isinstance(node, ast.Call) and isinstance(node.func, ast.Name)
                and node.func.id in ("round", "abs") and not node.keywords):
            return {"round": round, "abs": abs}[node.func.id](*map(ev, node.args))
        raise ValueError("not allowed")

    try:
        text = re.sub(r"(?<=\d),(?=\d{3})", "", str(formula))  # 1,452.4 -> 1452.4
        return float(ev(ast.parse(text, mode="eval")))
    except Exception:
        return None


def is_correct(model_answer: float | None, correct_answer: float) -> int:
    """1 if within 0.5% of the correct number (or within 0.01), else 0."""
    if model_answer is None:
        return 0
    tolerance = max(0.005 * abs(correct_answer), 0.01)
    return int(abs(model_answer - correct_answer) <= tolerance)


def question_only(item: dict) -> dict:
    """The item without its answer: what answer() is allowed to see."""
    return {"id": item["id"], "report": item["report"], "question": item["question"]}


def score(llm: Any, instructions: str, items: list[dict],
          answer_fn: Any = None) -> tuple[float, list[dict]]:
    """Answer every item (WORKERS at a time); return (accuracy %, rows)."""
    answer_fn = answer_fn or answer

    def one(item: dict) -> float | None:
        try:
            return answer_fn(llm, instructions, question_only(item))
        except Exception as exc:
            print(f"  (answer() failed on {item['id']}: {str(exc)[:80]})")
            return None

    with ThreadPoolExecutor(WORKERS) as pool:
        answers = list(pool.map(one, items))
    rows = []
    for item, model_answer in zip(items, answers):
        rows.append({"id": item["id"], "question": item["question"],
                     "report": item["report"], "model_answer": model_answer,
                     "correct_answer": item["answer"],
                     "correct": is_correct(model_answer, item["answer"])})
    accuracy = 100 * sum(r["correct"] for r in rows) / max(len(rows), 1)
    return accuracy, rows


def mistake_text(row: dict) -> str:
    """One wrong answer as text, ready to paste into an optimizer prompt."""
    return (f"--- {row['id']}\n{row['report']}\n\nQUESTION: {row['question']}\n"
            f"ANALYST ANSWERED: {row['model_answer']}\n"
            f"CORRECT ANSWER: {row['correct_answer']}")


def load_desk(folder: Path) -> dict[str, Any]:
    """The desk's name and its learn, check and test questions."""
    desk = json.loads((folder / "desk.json").read_text(encoding="utf-8"))
    for name in ("learn", "check", "test"):
        desk[name] = json.loads((folder / f"{name}.json").read_text(encoding="utf-8"))
    return desk


def write_history(history: Any, path: Path) -> None:
    rows = [h for h in (history or []) if isinstance(h, dict)]
    keys = sorted({k for h in rows for k in h}, key=lambda k: (k == "instructions", k))
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=keys or ["round"])
        writer.writeheader()
        writer.writerows(rows)


def write_results(rows: list[dict], path: Path) -> None:
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(["id", "question", "model_answer", "correct_answer", "correct"])
        for r in rows:
            writer.writerow([r["id"], r["question"], r["model_answer"],
                             r["correct_answer"], r["correct"]])


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Run FTEC5660 HW5 on one desk")
    parser.add_argument("--desk", required=True, type=Path,
                        help="folder with desk.json, learn.json, check.json, test.json")
    parser.add_argument("--rounds", type=int, default=MAX_ROUNDS,
                        help=f"rounds for improve() (at most {MAX_ROUNDS})")
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    load_env_file()                                        # read the API key
    desk = load_desk(args.desk)                            # Step 2
    print(f"Desk: {desk['desk']}  learn {len(desk['learn'])}, "
          f"check {len(desk['check'])}, test {len(desk['test'])}")
    start = time.time()

    llm, creative = make_llms(MAX_CALLS)                   # Step 3: your loop
    instructions, history = improve(llm, creative, desk["learn"], desk["check"],
                                    min(args.rounds, MAX_ROUNDS))
    if not isinstance(instructions, str) or not instructions.strip():
        raise SystemExit("improve() must return the instructions as text")
    t_in, t_out = llm.tokens()
    print(f"improve(): {llm.calls()} model calls, {t_in:,} / {t_out:,} tokens"
          + ("  (call limit reached!)" if llm.calls() >= MAX_CALLS else ""))
    Path("best_instructions.txt").write_text(instructions, encoding="utf-8")
    write_history(history, Path("history.csv"))

    test_llm, _ = make_llms(5 * len(desk["test"]))         # Step 4: the test
    accuracy, rows = score(test_llm, instructions, desk["test"])
    write_results(rows, Path("results.csv"))
    minutes = (time.time() - start) / 60
    print(f"Wrote best_instructions.txt, history.csv, results.csv ({minutes:.1f} min).")
    print(f"Test score: {sum(r['correct'] for r in rows)}/{len(rows)} "
          f"({accuracy:.1f}%)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
