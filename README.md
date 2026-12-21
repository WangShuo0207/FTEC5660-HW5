# FTEC5660 Homework 5: A Self-Improving Analyst

An equity research desk answers questions about company annual reports in its
own **house style**. For example, it may always answer "the change in revenue"
as a percentage, or "growth over three years" as an average per year. The
house style is **not written down anywhere**. New analysts learn it by being
corrected.

In this homework your LLM analyst learns the house style the same way. You
build a **self-improving loop** (Pattern 16, Learning and Adaptation; Tutorial
11, Part 3):

```
   instructions ──► answer last quarter's questions ──► compare with the desk
        ▲                                                       │
        │ keep the new version only if it scores better         ▼
   new instructions ◄────────── an optimizer LLM reads the mistakes
```

**We grade your loop, not your instructions.** Task 1 runs your `improve()`
on a different desk (also a research desk, with the same kinds of questions)
whose house style is different. Rules you copy by hand from this desk's
answers will not help there: only a loop that really learns will.

## The data

`public_desk/` is the Harbour Equity Research desk:

| File | Questions | What it is for |
| --- | --- | --- |
| `learn.json` | 80 | last quarter's questions **with the desk's answers**: find the mistakes here |
| `check.json` | 100 | more answered questions: test a new version here before you keep it |
| `test.json` | 100 | new questions, used only at the end to print your score |

Each question is about a **real** table and its notes from a company's annual
report (from the TAT-QA dataset, see below). One item looks like this (shortened):

```json
{
  "id": "L000",
  "report": "TABLE\n | 2019 | 2018\nPackaging | 110 | 102\n...\n\nTEXT\n[1] ...",
  "question": "What was the average Packaging over 2018 and 2019?",
  "answer": 106.0
}
```

`answer` is always a number: an amount in the units of the table, or a
percentage written as a number (12.5 means 12.5%). An answer is **correct** if
it is within 0.5% of the desk's number (or within 0.01). So **do not round**:
3.0 for 3.0221 is wrong. Watch for optimizer rules like "round to one decimal".

## Setup

You need **Python 3.10 or newer** (on a Mac, the built-in `python3` may be 3.9:
install a newer Python, e.g. from python.org, and use `python3.12 -m venv .venv`).

```bash
git clone <your fork's url>
cd FTEC5660-HW5
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
echo "DEEPSEEK_API_KEY=your_key_here" > .env
python3 hw5.py --desk public_desk
```

The starter runs as it is, without learning anything. It prints the score of
`INITIAL_INSTRUCTIONS` on `test.json` and writes:

- `best_instructions.txt`: the instructions your loop kept,
- `history.csv`: one row per round of your loop,
- `results.csv`: every test question with your answer and the desk's answer.

A full run with a working loop takes about 5-15 minutes and about US$0.30-0.50
of DeepSeek credit.

## What you write

In `hw5.py`:

| Part | Must you change it? | What it is |
| --- | --- | --- |
| `improve(llm, llm_creative, learn, check, max_rounds)` | **yes** (`### YOUR CODE HERE`) | your self-improving loop; returns `(best_instructions, history)` |
| `INITIAL_INSTRUCTIONS` | optional | where the loop starts (do **not** write this desk's house style here) |
| `answer(llm, instructions, item)` | optional | how the analyst answers one question; e.g. ask for a formula and compute it with `calc()` |

`llm` (temperature 0) answers the questions. `llm_creative` (temperature 0.8)
is for your optimizer, which writes new instructions. Useful helpers, all
provided:

| Helper | What it does |
| --- | --- |
| `score(llm, instructions, items)` | answers every item, returns `(accuracy %, rows)`; each row has `id`, `question`, `report`, `model_answer`, `correct_answer`, `correct` |
| `mistake_text(row)` | one wrong row as text, ready for your optimizer prompt |
| `ask(llm, system, user)` | one model call, returns the reply text |
| `parse_json(text)`, `to_float(x)` | read the model's JSON reply / a number |
| `calc(formula)` | a safe calculator: `calc("(169.8 - 157.5) / 157.5 * 100")` |

Limits (set in `hw5.py`, the same when we grade): at most **5 rounds** and
**1,500 model calls** in `improve()`. After 1,500 calls the model returns empty
replies, so stop before that. One `score()` on `check.json` is 100 calls.

## Data source

The tables and their notes come from TAT-QA (Zhu et al., "TAT-QA: A Question
Answering Benchmark on a Hybrid of Tabular and Textual Content in Finance",
ACL 2021, <https://github.com/NExTplusplus/TAT-QA>), licence CC BY 4.0. The
questions and the desks' answers were written for this course.

## Homework 5 solution

### Files

| Path | What it is |
| --- | --- |
| `hw5.py` | The submission: `INITIAL_INSTRUCTIONS`, `answer()`, `improve()` and the helpers used by the loop, all above the provided-code line |
| `best_instructions.txt` | The instructions kept after the last run on `public_desk` |
| `history.csv` | One row per round of the public-desk run |
| `results.csv` | Every `public_desk/test.json` question with the final analyst's answer and the desk's answer |
| `figures/loop_diagram.png`, `figures/check_score_chart.png` | Figures used in this report |
| `reflection.md`, `WANGShuo_HW5_Reflection.pdf` | Task 3 reflection |

### The loop

![Loop diagram](figures/loop_diagram.png)

Each round starts by scoring the current `best` instructions on `learn.json` and splitting the wrong answers by question kind (`change`, `growth`, `share`, `by how much`, `average`, `ratio`). The optimizer (`llm_creative`, temperature 0.8) is given the current instructions, the per-kind accuracy counts, and up to 14 mistakes chosen to cover every wrong kind (two examples per wrong kind, plus extras for the largest kinds; each one is a full `mistake_text` with report, question, analyst answer and correct answer), together with a generic list of the usual alternative conventions for each kind (absolute vs percentage change, total growth vs CAGR, percentage-point vs relative share change, and so on). It is asked for a diagnosis and a complete replacement set of general rules — no company names, no numbers copied from the examples, no rounding — in JSON. Two candidates are sampled per round; both are scored on `check.json`, and a candidate replaces `best` only if it beats `best_check` — strictly in round 1, and by at least 1.0 point (one question) from round 2 onwards, so a lucky rewrite is not kept. The loop stops when `check` reaches 99.5+, when two rounds in a row fail to improve, after five rounds, or before the next scoring pass would cross a 1,480-call safety budget. At the end the analyst answers each `test.json` question with one call: the model returns `{formula, answer}` as JSON, the formula is evaluated exactly by `calc()`, and the numeric `answer` field is the fallback if the formula cannot be parsed.

Three small implementation choices are worth noting. First, the mistakes shown are sampled with an offset that changes between rounds and candidates, so the two candidates in the same round do not see identical examples. Second, after a candidate is kept, `learn` must be re-scored before the next round; if no candidate is kept, those 80 calls are reused. Third, the budget is checked before every scoring pass, and the loop also stops after two consecutive non-improving rounds rather than using all five rounds by default.

### Results

![Check score per round and test score](figures/check_score_chart.png)

| Run stage | Questions | Score |
| --- | ---: | ---: |
| `INITIAL_INSTRUCTIONS` on `check.json` (round 0) | 100 | 56.0% |
| Round 1, candidate 1 (kept) | 100 | 100.0% |
| Round 1, candidate 2 | 100 | 100.0% |
| Final instructions on `test.json` | 100 | 100.0% |

`history.csv` has one round: `check_score = 100.0`, `kept = True`, `best_check_score = 100.0`; the two candidate scores in that round were `100.0;100.0`. The round-0 value in the chart is the score of `INITIAL_INSTRUCTIONS` before any rewrite (56.0/100 on `check.json`). Both candidates reached 100.0 on `check.json`, so the first one was kept and the loop stopped immediately on the check-score rule. The whole run took 382 model calls (100 initial check + 80 learn + 2 optimizer calls + 2 × 100 check calls) and about 2.4 minutes; total tokens were 345,135 input and 181,125 output. The test score is 100/100, and `results.csv` has `correct = 1` for every row.

### What the final instructions found

`best_instructions.txt` recovered all six conventions of the Harbour Equity Research desk from the 80 `learn.json` answers:

- **change** — signed percentage change, `(X2 - X1) / X1 * 100`, not the absolute difference; the sign is kept when `X2 < X1`, and the formula is applied literally even if `X1` is negative.
- **growth** — compound annual growth rate, `((X2 / X1) ** (1/n) - 1) * 100`, where `n` is the later year minus the earlier year (2 for 2017→2019, 4 for 2015→2019), not the total percentage change over the period.
- **share** — change in percentage points, `(A2 / B2 - A1 / B1) * 100`, not the relative percentage change of the share.
- **by how much** — the absolute difference `X2 - X1`; Harbour expects a positive magnitude for both increases and decreases.
- **average** — the simple arithmetic mean of the named years' values.
- **ratio** — `A / B` as a plain quotient, not multiplied by 100 and not inverted.

Is any rule slightly wrong? The change, growth, share, average and ratio rules are exact on all 100 check questions and all 100 test questions, and the rounding rule is correct ("keep full precision; never round" — the final answers differ from the desk's rounded gold values only by the gold's 4-decimal rounding, at most about 0.03% relative). One sentence is looser than the desk actually is: for **by how much**, the final instruction says "the absolute difference `X2 - X1`, signed to match the direction word in the question (positive when the movement is in the stated direction)". Harbour always wants the positive magnitude — the five "decrease" questions in test.json (T003, T024, T063, T078, T081) all have positive gold answers — so "signed to match the direction word" could be read by a future model as "negative when the word is decrease". It happened to be read the intended way on every public question, but the safer wording is simply "report the positive magnitude `|X2 - X1|`".

### One remaining mistake (or, here, a near-miss)

On the public `test.json` the final analyst makes **no wrong answers** (100/100), so there is no completed mistake to point at. The closest thing to a remaining mistake is the ambiguity just described: if the **by how much** sentence is read literally as a signed change, the analyst would return `-89.0` instead of `89.0` on T003 ("By how much did Interest income decrease from 2018 to 2019?") and would also miss T024, T063, T078 and T081, turning 100/100 into 95/100. The reason it did not happen here is that the model interpreted "positive when the movement is in the stated direction" as the stated direction being the direction word itself (decrease), and therefore returned the magnitude. This is exactly the kind of mistake I would expect from a rule that works on the examples but is not yet written tightly enough — the failure would come from the wording of the learned instruction, not from the formula or from the table reading.

## Task 3: Reflection

The reflection is also available as [reflection.md](reflection.md) and as [WANGShuo_HW5_Reflection.pdf](WANGShuo_HW5_Reflection.pdf). The full text follows.

# Reflection: The Loop Only Learns When I Tell It What a Mistake Is

## 1. The partnership I want

The most useful moment in Homework 5 was not when the score jumped from 56 to 100. It was the first time I read the optimizer's output and saw a rule I would never have written myself: for *by how much* it said "signed to match the direction word in the question". I knew what I meant, but the sentence was not precise enough to survive a different reader. That is the division of labour I want. I bring the goal, the evaluation and the responsibility for ambiguity; the model brings a wider search over ways to phrase the rule and a lot of patience for testing them. A good partnership is not "I ask, it answers". It is a loop: I define what counts as better, the model proposes, the evidence pushes back, and one of us rewrites the instruction.

This is also why I do not think "human in the loop" should mean a human clicking approve at the end. In this assignment the human contribution that mattered was upstream: choosing the six question kinds, deciding to show two mistakes per kind rather than ten of the same kind, setting a one-question margin so a lucky rewrite could not be kept, and capping the call budget. Those are small design choices, but they are the difference between a loop that learns a rule and one that memorises the check set.

## 2. Reliance, judgement and the things I should still be able to do myself

I rely on the model for search and drafting, and I am happy to. What I do not want to rely on it for is the judgement that tells me whether a rule is right. During my internship at Kingdee I spent a lot of time checking why a budget form or a report instance would not behave after a dimension change. Most of that work was not glamorous, and no model could have answered it from the manual alone; somebody had to know which object depended on which and be willing to open the file. If I let the model do all of that thinking for me, I would eventually lose the ability to tell a plausible explanation from a correct one. In the homework the same thing happens on a smaller scale: the optimizer can write a confident formula, but I still have to check it against a few rows by hand, and I still have to notice when the wording is ambiguous.

So my rule for myself is simple. The model can be the first reader, the first drafter and the first critic. It cannot be the only reader. I want to keep doing the slow part often enough that my own judgement stays sharp: deriving the formula, reading the table, checking the sign on a decrease. Using `calc()` for the arithmetic is not cheating; it is exactly the kind of delegation that frees me to think about the rule. But I want to be the one who decides what the rule should be.

## 3. AI should expand agency, not replace it

The homework made the difference between assistance and replacement quite concrete. An agent that silently answers the test questions for me would finish the task, but I would not be able to explain the answer, and I would not be able to detect a wrong one. The loop we built does the opposite: it keeps a written record (`history.csv`, `best_instructions.txt`, `results.csv`) and makes its reasoning inspectable. Even when the optimizer produces the final instructions, I can read them, see which rule came from which kind of mistake, and change the prompt if a rule is too specific or too vague. That is agency: not doing every step with my own hands, but having the information and the power to stop, reject or redirect.

The same principle applies to constraints. The 1,500-call limit and the 30-minute limit look like restrictions, but they are also what make it safe to delegate. A system with a budget and a clear stop rule is one I can trust to run without watching every call. A system without limits is not more autonomous; it is just more expensive. Designing the boundary is part of the human job.

## 4. What building the agent taught me about myself

Two things surprised me. The first was how much of my own thinking was vague until I had to write a prompt for an optimizer. "Learn the house style" sounds clear until you try to explain what evidence the learner sees, how many examples it gets, and when to keep a new version. Writing those details down exposed gaps in my own understanding. The second was how quickly I wanted to stop once the score was 100. The model was happy to declare victory; the reflection forced me to go back and read the final instructions line by line, where I found the sign sentence that was technically working but not actually clean. That is a useful correction to my own habit of trusting a good number.

I also noticed that I am more willing to accept a polished answer than a messy correct one. The optimizer's JSON reply looks confident, and it is easy to paste it without checking. The check set is what kept me honest: every rewrite had to prove itself on 100 questions the optimizer had never seen. I want to carry that habit into other work. If I cannot describe how I would know a model's answer is wrong, I probably should not rely on it yet.

## 5. Practices I intend to keep

- Write down the metric before asking the model to improve anything. Here it was accuracy on `check.json`, with a one-point margin after round 1.
- Show a few diverse mistakes, not many similar ones. The optimizer learned faster from two examples per wrong kind than it would have from ten change questions.
- Keep a hold-out set that the optimizer never sees. The public test score is the only number that should count at the end.
- Ask for general rules, not facts about one company. The same loop has to work on another desk with a different house style.
- Use a calculator for arithmetic and keep the formula in the record. It makes a wrong answer much easier to debug later.
- Never let a model make an irreversible decision on its own. In this assignment that meant no automatic submission or spending beyond the call limit; in a work setting it means a human approves the step that cannot be undone.

## 6. A closing thought

I do not want an AI that makes me feel smart by agreeing with me, and I do not want one that makes me lazy by doing everything. I want one that makes me more specific. The best version of this partnership is a little uncomfortable: the model shows me where my instructions were ambiguous, the evidence shows me where my loop was overfitting, and I have to go back and fix the design. That is slower than asking for an answer in one sentence, but it is the version where both sides get better at the work.
