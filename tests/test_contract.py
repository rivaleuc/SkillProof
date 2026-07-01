"""SkillProof tests: grade normalize/validate guards + full post→submit→grade flow with sender/ownership guards."""

A = "0xAAa0000000000000000000000000000000000001"  # author
B = "0xBBb0000000000000000000000000000000000002"  # solver
C = "0xCCc0000000000000000000000000000000000003"  # bystander


def test_normalize_grade(contract):
    n = contract.normalize_grade
    assert n({"passed": True, "score": 80, "reasoning": "meets every criterion"})["passed"] is True
    assert n({"passed": 1, "score": 50, "reasoning": "ok"})["passed"] is True        # int coercion
    assert n({"passed": "true", "score": 50, "reasoning": "ok"})["passed"] is True    # str coercion
    assert n({"passed": 0, "score": 50, "reasoning": "ok"})["passed"] is False        # falsy int
    assert n({"passed": "nope", "score": 50, "reasoning": "ok"})["passed"] is False   # unknown str
    assert n({"score": 999})["score"] == 100                                          # clamp high
    assert n({"score": -1})["score"] == 0                                             # clamp low
    assert n({"score": "77"})["score"] == 77                                          # numeric-str coercion
    assert n({}) == {"passed": False, "score": 0, "reasoning": "no reasoning"}        # empty default
    assert n("not a dict")["passed"] is False                                         # non-dict
    assert n(None)["score"] == 0
    assert n([1, 2, 3])["reasoning"] == "no reasoning"


def test_validate_grade(contract):
    v = contract.validate_grade
    assert v({"passed": True, "score": 100, "reasoning": "great"})
    assert v({"passed": False, "score": 0, "reasoning": "no reasoning"})
    assert not v({"passed": "yes", "score": 80, "reasoning": "x"})    # passed not a real bool
    assert not v({"passed": True, "score": 150, "reasoning": "x"})    # score out of range
    assert not v({"passed": True, "score": -5, "reasoning": "x"})     # score out of range
    assert not v({"passed": True, "score": "80", "reasoning": "x"})   # score not an int
    assert not v({"passed": True, "score": 50, "reasoning": "  "})    # empty reasoning
    assert not v("nope")                                             # non-dict
    # a normalized grade always validates
    assert v(contract.normalize_grade({}))
    assert v(contract.normalize_grade({"passed": 1, "score": 999, "reasoning": "y"}))


def _new(contract):
    return contract, contract.SkillProof()


def test_full_flow(contract):
    mod, c = _new(contract)
    # author posts a question + rubric
    mod.gl.message.sender_address = A
    qid = c.post_question("Explain the TCP three-way handshake.",
                          "Must mention SYN, SYN-ACK and ACK, and the role of sequence numbers.")
    assert qid == "0"

    # solver submits an answer at index 0
    mod.gl.message.sender_address = B
    r = c.submit_answer(qid, "Client sends SYN, server replies SYN-ACK, client sends ACK; seq numbers sync state.")
    assert r["index"] == 0 and r["state"] == "submitted"

    # a bystander cannot grade (ownership guard)
    mod.gl.message.sender_address = C
    try:
        c.grade(qid, 0); assert False, "only author may grade"
    except Exception:
        pass

    # author grades; under the shim the consensus returns the normalized default
    mod.gl.message.sender_address = A
    out = c.grade(qid, 0)
    assert isinstance(out["passed"], bool)
    assert 0 <= out["score"] <= 100

    a = c.get_answer(qid, 0)
    assert a["exists"] is True
    assert a["state"] == "graded"
    assert isinstance(a["passed"], bool)
    assert 0 <= a["score"] <= 100

    # cannot grade the same answer twice (state-machine guard)
    try:
        c.grade(qid, 0); assert False, "already graded"
    except Exception:
        pass

    st = c.stats()
    assert st["total_questions"] == 1
    assert st["total_answers"] == 1
    assert st["passed_count"] == 0     # shim default `passed` is False
    mod.gl.message.sender_address = A


def test_guards(contract):
    mod, c = _new(contract)
    mod.gl.message.sender_address = A
    # empty prompt / rubric rejected
    try:
        c.post_question("   ", "rubric"); assert False, "empty prompt"
    except Exception:
        pass
    try:
        c.post_question("q", "   "); assert False, "empty rubric"
    except Exception:
        pass
    qid = c.post_question("Q?", "R")
    # submit to unknown question
    try:
        c.submit_answer("999", "x"); assert False, "unknown question"
    except Exception:
        pass
    # empty answer rejected
    try:
        c.submit_answer(qid, "   "); assert False, "empty answer"
    except Exception:
        pass
    # grade unknown question / out-of-range idx
    try:
        c.grade("999", 0); assert False, "unknown question grade"
    except Exception:
        pass
    c.submit_answer(qid, "an answer")
    try:
        c.grade(qid, 5); assert False, "idx out of range"
    except Exception:
        pass
    # missing views return {"exists": False}
    assert c.get_question("999") == {"exists": False}
    assert c.get_answer("999", 0) == {"exists": False}
    assert c.get_answer(qid, 9) == {"exists": False}
    mod.gl.message.sender_address = A


def test_multiple_attempts(contract):
    mod, c = _new(contract)
    mod.gl.message.sender_address = A
    qid = c.post_question("Define idempotency.", "Must convey that applying f twice equals applying it once.")
    # two solvers, multiple attempts
    mod.gl.message.sender_address = B
    r0 = c.submit_answer(qid, "first attempt")
    mod.gl.message.sender_address = C
    r1 = c.submit_answer(qid, "second attempt from another solver")
    assert r0["index"] == 0 and r1["index"] == 1
    q = c.get_question(qid)
    assert q["answer_count"] == 2
    # author grades both entries
    mod.gl.message.sender_address = A
    c.grade(qid, 0)
    c.grade(qid, 1)
    assert c.get_answer(qid, 0)["state"] == "graded"
    assert c.get_answer(qid, 1)["state"] == "graded"
    st = c.stats()
    assert st["total_answers"] == 2
    assert st["total_questions"] == 1
    mod.gl.message.sender_address = A
