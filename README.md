# SkillProof

**Free-text skill answers graded against a rubric — pass/fail decided by GenLayer validator consensus.**

[![GenLayer](https://img.shields.io/badge/GenLayer-Bradbury-ff4d6d)](https://genlayer.com) [![chainId](https://img.shields.io/badge/chainId-4221-4dd0e1)](https://docs.genlayer.com) [![contract](https://img.shields.io/badge/contract-Python%20GenVM-8a63d2)](https://docs.genlayer.com) [![tests](https://img.shields.io/badge/tests-5%2F5%20passing-3fb950)](tests) [![License](https://img.shields.io/badge/license-MIT-2dd4bf)](LICENSE)

An author posts a skill question together with a grading **rubric**. Any solver can submit a free-text
**answer**, and multiple attempts are supported — each submission is an independent, separately graded
entry. `grade` has every validator independently read the rubric and the answer and decide **PASS / FAIL**
with a 0–100 score. The verdict is accepted only when validators agree on the decisive boolean **`passed`**
(comparative equivalence on pass/fail), not on the exact score or the wording of the reasoning. The score
and reasoning are advisory; `passed` is the consensus output.

- **Contract (Bradbury, chain 4221):** `0x92bef0f40Ef3916F90196001714D9A763523d426`
- **Explorer:** https://explorer-bradbury.genlayer.com/contract/0x92bef0f40Ef3916F90196001714D9A763523d426

---

## Why GenLayer is essential

Deciding whether a free-text answer *satisfies a rubric* is qualitative natural-language judgement over
open-ended text — there is no formula a deterministic EVM could run to reach it, and no single oracle you
would want to trust with a pass/fail that gates a credential. GenLayer has every validator independently
read the same rubric and answer through an LLM and accept the grade only when they **agree on `passed`**,
turning subjective assessment into a reproducible, tamper-resistant on-chain outcome.

## Workflow

| Step | Method | What happens |
| --- | --- | --- |
| Post | `post_question(prompt_text, rubric)` | Author stores a question + the rubric to grade against; returns a question id. |
| Submit | `submit_answer(question_id, answer)` | A solver appends a free-text answer (`state: submitted`); returns its index. Multiple attempts allowed. |
| Grade | `grade(question_id, answer_idx)` | Author triggers consensus grading → `passed` (bool) + `score` (0–100) + reasoning; sets `state: graded`. |
| Read | `get_question(id)` / `get_answer(id, idx)` / `stats()` | Inspect a question, a single graded answer, or global counters. |

## Correctness check

`_grade` wraps the local `do_grade()` in **`gl.eq_principle.prompt_comparative`** with the principle
*"The boolean `passed` must be identical across validators; the numeric score and reasoning wording may
differ."* Validators therefore catch a **wrong pass/fail decision** — not a differently-shaped JSON blob:
two validators may disagree on whether the score is 71 or 78, but the grade is only accepted if they agree
the answer **passed** (or failed). The deterministic `normalize_grade` coerces `passed` to a strict bool,
clamps `score` into `[0, 100]`, and defaults the unclear/empty case to `{passed: False, score: 0,
reasoning: "no reasoning"}`; `validate_grade` enforces those invariants. On-chain guards enforce ownership
(only the question author may grade) and a `submitted → graded` state machine (no double-grading), raising
on misuse.

## Architecture

```
SkillProof/
├── contracts/skill_proof.py  ← GenLayer Intelligent Contract (questions + rubric grading via consensus)
└── tests/                    ← pytest: normalize/validate guards + full post → submit → grade flow
```

Contract-only — **no frontend**. The contract is the whole product: storage is a `TreeMap[str, str]` of
JSON question records (each embedding its list of answers) plus `u256` counters for questions, answers, and
passes.

## Tests

```bash
python3 -m venv .venv && .venv/bin/pip install pytest -q
.venv/bin/python -m pytest tests -q
```

Covers `normalize_grade` / `validate_grade` on good and adversarial inputs (score `999 → 100`, `-1 → 0`,
non-dict input, `passed` coercion) and a full **post → submit → grade** integration run that varies the
sender across author/solver/bystander and asserts the finalized answer is `graded` with a boolean `passed`
and a score inside `[0, 100]` (under the shim the consensus returns the normalized default).

## Deploy

```bash
genlayer deploy --contract contracts/skill_proof.py
```

After deployment, replace the `0x92bef0f40Ef3916F90196001714D9A763523d426` placeholder in `.env.example` and above with the deployed
contract address.
