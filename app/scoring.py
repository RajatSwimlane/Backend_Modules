"""
Scoring engine (T10) — grades answers and writes an aggregate Result.
Called on explicit submission AND from the expiry sweeper job.
"""
from datetime import datetime
from typing import Dict, List, Optional

from sqlmodel import Session, select

from .code_runner import run_all_test_cases
from .models import (
    Answer,
    Question,
    QuestionType,
    Result,
    ResultTrigger,
    Test,
    TestSession,
)


def _score_mcq(question: Question, answer: Optional[Answer]) -> Dict:
    selected = set(answer.selected_option_ids or []) if answer else set()
    correct = set(question.correct_option_ids or [])
    is_correct = bool(selected) and selected == correct
    return {
        "score": question.max_score if is_correct else 0.0,
        "max_score": question.max_score,
        "correct": is_correct,
        "breakdown": {"selected": sorted(selected), "correct": sorted(correct)},
    }


def _score_coding(question: Question, answer: Optional[Answer]) -> Dict:
    if answer is None or not (answer.code or "").strip():
        return {
            "score": 0.0,
            "max_score": question.max_score,
            "correct": False,
            "breakdown": {
                "passed_count": 0,
                "total_count": len(question.test_cases or []),
                "note": "no code submitted",
            },
        }

    run = run_all_test_cases(
        code=answer.code,
        test_cases=question.test_cases or [],
        time_limit_ms=question.time_limit_ms,
        max_score=question.max_score,
    )
    return {
        "score": run["score"],
        "max_score": question.max_score,
        "correct": run["total_count"] > 0 and run["passed_count"] == run["total_count"],
        "breakdown": {
            "passed_count": run["passed_count"],
            "total_count": run["total_count"],
            "results": run["results"],
        },
    }


def _score_one(question: Question, answer: Optional[Answer]) -> Dict:
    if question.type == QuestionType.mcq:
        return _score_mcq(question, answer)
    if question.type == QuestionType.coding:
        return _score_coding(question, answer)
    return {
        "score": 0.0,
        "max_score": question.max_score,
        "correct": False,
        "breakdown": {"error": "unknown question type"},
    }


def finalize_session(
    db: Session,
    session_id: str,
    trigger: ResultTrigger = ResultTrigger.submission,
) -> Result:
    """
    Idempotent finalizer: score every answer, upsert one Result row.
    Call as many times as you want — safe to re-run after data fixes.
    """
    ts = db.get(TestSession, session_id)
    if ts is None:
        raise ValueError(f"Session {session_id} not found")

    test = db.get(Test, ts.test_id)
    if test is None:
        raise ValueError(f"Test {ts.test_id} not found")

    questions: List[Question] = []
    for qid in test.question_ids:
        q = db.get(Question, qid)
        if q is not None:
            questions.append(q)

    answers = db.exec(select(Answer).where(Answer.session_id == session_id)).all()
    answer_by_q = {a.question_id: a for a in answers}

    per_question = []
    total_score = 0.0
    max_score = 0.0

    for q in questions:
        ans = answer_by_q.get(q.id)
        scored = _score_one(q, ans)

        if ans is not None:
            ans.score = scored["score"]
            ans.max_score = scored["max_score"]
            ans.score_breakdown = scored["breakdown"]
            ans.scored_at = datetime.utcnow()
            db.add(ans)

        total_score += scored["score"]
        max_score += scored["max_score"]
        per_question.append(
            {
                "question_id": q.id,
                "type": q.type.value,
                "score": scored["score"],
                "max_score": scored["max_score"],
                "correct": scored["correct"],
                "breakdown": scored["breakdown"],
            }
        )

    percentage = round((total_score / max_score) * 100, 2) if max_score > 0 else 0.0
    passed = total_score >= (test.passing_score or 0)

    existing = db.exec(select(Result).where(Result.session_id == session_id)).first()
    if existing is None:
        result = Result(
            candidate_id=ts.candidate_id,
            test_id=ts.test_id,
            session_id=session_id,
            total_score=total_score,
            max_score=max_score,
            percentage=percentage,
            passed=passed,
            per_question=per_question,
            trigger=trigger,
            finalized_at=datetime.utcnow(),
        )
    else:
        result = existing
        result.total_score = total_score
        result.max_score = max_score
        result.percentage = percentage
        result.passed = passed
        result.per_question = per_question
        result.trigger = trigger
        result.finalized_at = datetime.utcnow()

    db.add(result)
    db.commit()
    db.refresh(result)
    return result
