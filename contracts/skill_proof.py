# { "Depends": "py-genlayer:1jb45aa8ynh2a9c9xn3b7qqh8sm5q93hwfp7jqmwsfhh8jpz09h6" }
"""
SkillProof — free-text skill answers graded against a rubric by GenLayer validator consensus.

An author posts a skill question together with a grading rubric. Any solver may submit
a free-text answer, and multiple attempts are supported — each submission is an
independent, separately graded entry. `grade` has every validator independently read the
rubric and the answer and decide PASS / FAIL with a 0–100 score. The result is accepted
only when validators agree on the decisive boolean `passed` (comparative equivalence on
pass/fail), not on the exact score or the wording of the reasoning. The score and the
reasoning are advisory; `passed` is the consensus output.

Judging whether a free-text answer satisfies a rubric is qualitative natural-language
reasoning — it cannot be reproduced by a deterministic EVM. SkillProof turns that
subjective judgement into a reproducible on-chain outcome via validator consensus.
"""
import json
from genlayer import *

MAX_ANSWERS = 64
_TRUE_WORDS = ("true", "1", "yes", "pass", "passed", "y", "ok")


def _coerce_bool(v) -> bool:
    """Coerce an LLM-provided value into a strict Python bool (never raises)."""
    if isinstance(v, bool):
        return v
    if isinstance(v, str):
        return v.strip().lower() in _TRUE_WORDS
    if isinstance(v, (int, float)):
        return v != 0
    return False


def _clamp_score(v) -> int:
    """Clamp any provided score into the integer range [0, 100] (never raises)."""
    if isinstance(v, bool):
        return 0
    if isinstance(v, int):
        return max(0, min(100, v))
    if isinstance(v, float):
        return max(0, min(100, int(v)))
    if isinstance(v, str):
        try:
            return max(0, min(100, int(float(v.strip()))))
        except Exception:
            return 0
    return 0


def normalize_grade(raw) -> dict:
    """
    Deterministic normaliser for a validator grade.

    `normalize_grade({})` (what the shim's `exec_prompt` yields) MUST return a valid
    conservative default and never raise: passed=False, score=0, reasoning='no reasoning'.
    """
    if not isinstance(raw, dict):
        raw = {}
    passed = _coerce_bool(raw.get("passed", False))
    score = _clamp_score(raw.get("score", 0))
    reasoning = raw.get("reasoning")
    if not isinstance(reasoning, str) or not reasoning.strip():
        reasoning = "no reasoning"
    return {"passed": passed, "score": score, "reasoning": reasoning.strip()[:600]}


def validate_grade(data) -> bool:
    """Enforce invariants: strict bool `passed`, int score in [0,100], non-empty reasoning."""
    if not isinstance(data, dict):
        return False
    if not isinstance(data.get("passed"), bool):
        return False
    s = data.get("score")
    if not isinstance(s, int) or isinstance(s, bool) or s < 0 or s > 100:
        return False
    r = data.get("reasoning")
    return isinstance(r, str) and bool(r.strip())


class SkillProof(gl.Contract):
    questions: TreeMap[str, str]
    question_count: u256
    answer_count: u256
    passed_count: u256

    def __init__(self):
        self.question_count = u256(0)
        self.answer_count = u256(0)
        self.passed_count = u256(0)

    # -------------------------------------------------------------- post
    @gl.public.write
    def post_question(self, prompt_text: str, rubric: str) -> str:
        """Author posts a skill question plus the rubric answers will be graded against."""
        prompt_text = str(prompt_text).strip()
        rubric = str(rubric).strip()
        if not prompt_text:
            raise Exception("prompt_text required")
        if not rubric:
            raise Exception("rubric required")
        key = str(int(self.question_count))
        rec = {
            "author": str(gl.message.sender_address),
            "prompt_text": prompt_text[:2000],
            "rubric": rubric[:2000],
            "answers": [],
        }
        self.questions[key] = json.dumps(rec)
        self.question_count += u256(1)
        return key

    # -------------------------------------------------------------- submit
    @gl.public.write
    def submit_answer(self, question_id: str, answer: str) -> dict:
        """Solver submits a free-text answer (multiple attempts allowed); returns its index."""
        question_id = str(question_id)
        if question_id not in self.questions:
            raise Exception("unknown question")
        answer = str(answer).strip()
        if not answer:
            raise Exception("answer text required")
        q = json.loads(self.questions[question_id])
        if len(q["answers"]) >= MAX_ANSWERS:
            raise Exception("answer limit reached")
        entry = {
            "solver": str(gl.message.sender_address),
            "answer": answer[:4000],
            "state": "submitted",     # submitted -> graded
            "passed": False,
            "score": 0,
            "reasoning": "",
        }
        q["answers"].append(entry)
        idx = len(q["answers"]) - 1
        self.questions[question_id] = json.dumps(q)
        self.answer_count += u256(1)
        return {"question_id": question_id, "index": idx, "state": "submitted"}

    # -------------------------------------------------------------- grade
    @gl.public.write
    def grade(self, question_id: str, answer_idx: int) -> dict:
        """Consensus grades one answer against the rubric; decisive field is the bool `passed`."""
        question_id = str(question_id)
        if question_id not in self.questions:
            raise Exception("unknown question")
        q = json.loads(self.questions[question_id])
        if str(gl.message.sender_address) != q["author"]:
            raise Exception("only the question author may grade")
        idx = int(answer_idx)
        if idx < 0 or idx >= len(q["answers"]):
            raise Exception("answer index out of range")
        entry = q["answers"][idx]
        if entry["state"] == "graded":
            raise Exception("answer already graded")

        result = self._grade(q["prompt_text"], q["rubric"], entry["answer"])
        entry["passed"] = result["passed"]
        entry["score"] = result["score"]
        entry["reasoning"] = result["reasoning"]
        entry["state"] = "graded"
        q["answers"][idx] = entry
        self.questions[question_id] = json.dumps(q)
        if result["passed"]:
            self.passed_count += u256(1)
        return {
            "question_id": question_id,
            "index": idx,
            "passed": result["passed"],
            "score": result["score"],
        }

    def _grade(self, prompt_text: str, rubric: str, answer: str) -> dict:
        def do_grade() -> str:
            prompt = f"""You are a strict but fair grader. Decide whether the ANSWER satisfies the RUBRIC for the QUESTION.

QUESTION:
{prompt_text}

RUBRIC (the answer must meet these criteria to pass):
{rubric}

ANSWER (free text, submitted by a solver):
{answer}

Grade ONLY against the rubric — not on style or your own opinion. `passed` is true only if the
rubric is genuinely satisfied. Reply ONLY JSON:
{{"passed": <true|false>, "score": <int 0-100>, "reasoning": "<short justification>"}}"""
            raw = gl.nondet.exec_prompt(prompt, response_format="json")
            if not isinstance(raw, dict):
                try:
                    raw = json.loads(str(raw))
                except Exception:
                    raw = {}
            return json.dumps(normalize_grade(raw))

        result = gl.eq_principle.prompt_comparative(
            do_grade,
            principle="The boolean 'passed' must be identical across validators; the numeric score and reasoning wording may differ.",
        )
        data = json.loads(result) if isinstance(result, str) else result
        if not validate_grade(data):
            data = normalize_grade(data if isinstance(data, dict) else {})
        return data

    # -------------------------------------------------------------- views
    @gl.public.view
    def get_question(self, question_id: str) -> dict:
        question_id = str(question_id)
        if question_id not in self.questions:
            return {"exists": False}
        q = json.loads(self.questions[question_id])
        q["exists"] = True
        q["answer_count"] = len(q["answers"])
        return q

    @gl.public.view
    def get_answer(self, question_id: str, answer_idx: int) -> dict:
        question_id = str(question_id)
        if question_id not in self.questions:
            return {"exists": False}
        q = json.loads(self.questions[question_id])
        idx = int(answer_idx)
        if idx < 0 or idx >= len(q["answers"]):
            return {"exists": False}
        a = dict(q["answers"][idx])
        a["exists"] = True
        a["question_id"] = question_id
        a["index"] = idx
        return a

    @gl.public.view
    def stats(self) -> dict:
        return {
            "total_questions": int(self.question_count),
            "total_answers": int(self.answer_count),
            "passed_count": int(self.passed_count),
        }
