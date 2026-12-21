# Reflection: The Loop Only Learns When I Tell It What a Mistake Is

## 1. The partnership I want

The most useful moment in Homework 5 was not when the score jumped from 56 to 100.
It was the first time I read the optimizer's output and saw a rule I would never have
written myself: for *by how much* it said "signed to match the direction word in the
question". I knew what I meant, but the sentence was not precise enough to survive a
different reader. That is the division of labour I want. I bring the goal, the
evaluation and the responsibility for ambiguity; the model brings a wider search over
ways to phrase the rule and a lot of patience for testing them. A good partnership is
not "I ask, it answers". It is a loop: I define what counts as better, the model
proposes, the evidence pushes back, and one of us rewrites the instruction.

This is also why I do not think "human in the loop" should mean a human clicking
approve at the end. In this assignment the human contribution that mattered was
upstream: choosing the six question kinds, deciding to show two mistakes per kind
rather than ten of the same kind, setting a one-question margin so a lucky rewrite
could not be kept, and capping the call budget. Those are small design choices, but
they are the difference between a loop that learns a rule and one that memorises the
check set.

## 2. Reliance, judgement and the things I should still be able to do myself

I rely on the model for search and drafting, and I am happy to. What I do not want to
rely on it for is the judgement that tells me whether a rule is right. During my
internship at Kingdee I spent a lot of time checking why a budget form or a report
instance would not behave after a dimension change. Most of that work was not
glamorous, and no model could have answered it from the manual alone; somebody had
to know which object depended on which and be willing to open the file. If I let the
model do all of that thinking for me, I would eventually lose the ability to tell a
plausible explanation from a correct one. In the homework the same thing happens on
a smaller scale: the optimizer can write a confident formula, but I still have to
check it against a few rows by hand, and I still have to notice when the wording is
ambiguous.

So my rule for myself is simple. The model can be the first reader, the first
drafter and the first critic. It cannot be the only reader. I want to keep doing the
slow part often enough that my own judgement stays sharp: deriving the formula,
reading the table, checking the sign on a decrease. Using `calc()` for the arithmetic
is not cheating; it is exactly the kind of delegation that frees me to think about
the rule. But I want to be the one who decides what the rule should be.

## 3. AI should expand agency, not replace it

The homework made the difference between assistance and replacement quite concrete.
An agent that silently answers the test questions for me would finish the task, but I
would not be able to explain the answer, and I would not be able to detect a wrong
one. The loop we built does the opposite: it keeps a written record (`history.csv`,
`best_instructions.txt`, `results.csv`) and makes its reasoning inspectable. Even
when the optimizer produces the final instructions, I can read them, see which rule
came from which kind of mistake, and change the prompt if a rule is too specific or
too vague. That is agency: not doing every step with my own hands, but having the
information and the power to stop, reject or redirect.

The same principle applies to constraints. The 1,500-call limit and the 30-minute
limit look like restrictions, but they are also what make it safe to delegate. A
system with a budget and a clear stop rule is one I can trust to run without
watching every call. A system without limits is not more autonomous; it is just
more expensive. Designing the boundary is part of the human job.

## 4. What building the agent taught me about myself

Two things surprised me. The first was how much of my own thinking was vague until I
had to write a prompt for an optimizer. "Learn the house style" sounds clear until
you try to explain what evidence the learner sees, how many examples it gets, and
when to keep a new version. Writing those details down exposed gaps in my own
understanding. The second was how quickly I wanted to stop once the score was 100.
The model was happy to declare victory; the reflection forced me to go back and read
the final instructions line by line, where I found the sign sentence that was
technically working but not actually clean. That is a useful correction to my own
habit of trusting a good number.

I also noticed that I am more willing to accept a polished answer than a messy
correct one. The optimizer's JSON reply looks confident, and it is easy to paste it
without checking. The check set is what kept me honest: every rewrite had to prove
itself on 100 questions the optimizer had never seen. I want to carry that habit
into other work. If I cannot describe how I would know a model's answer is wrong, I
probably should not rely on it yet.

## 5. Practices I intend to keep

- Write down the metric before asking the model to improve anything. Here it was
  accuracy on `check.json`, with a one-point margin after round 1.
- Show a few diverse mistakes, not many similar ones. The optimizer learned faster
  from two examples per wrong kind than it would have from ten change questions.
- Keep a hold-out set that the optimizer never sees. The public test score is the
  only number that should count at the end.
- Ask for general rules, not facts about one company. The same loop has to work on
  another desk with a different house style.
- Use a calculator for arithmetic and keep the formula in the record. It makes a
  wrong answer much easier to debug later.
- Never let a model make an irreversible decision on its own. In this assignment
  that meant no automatic submission or spending beyond the call limit; in a work
  setting it means a human approves the step that cannot be undone.

## 6. A closing thought

I do not want an AI that makes me feel smart by agreeing with me, and I do not want
one that makes me lazy by doing everything. I want one that makes me more specific.
The best version of this partnership is a little uncomfortable: the model shows me
where my instructions were ambiguous, the evidence shows me where my loop was
overfitting, and I have to go back and fix the design. That is slower than asking
for an answer in one sentence, but it is the version where both sides get better at
the work.