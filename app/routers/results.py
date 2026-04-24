"""
T11 — Results & reporting API (admin-only).
Endpoints:
  GET /api/results                list results (filterable)
  GET /api/results/{id}           full per-question breakdown
  GET /api/results/export.csv     CSV export with same filters
"""
import csv
import io
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import StreamingResponse
from sqlmodel import Session, select

from ..database import get_session
from ..deps import require_admin
from ..models import Candidate, Result, Test
from ..schemas import ResultListOut, ResultSummary

router = APIRouter(prefix="/api/results", tags=["results"], dependencies=[Depends(require_admin)])


def _query(db: Session, *, test_id: Optional[str], candidate_id: Optional[str], passed: Optional[bool]):
    q = select(Result)
    if test_id:
        q = q.where(Result.test_id == test_id)
    if candidate_id:
        q = q.where(Result.candidate_id == candidate_id)
    if passed is not None:
        q = q.where(Result.passed == passed)
    return db.exec(q.order_by(Result.finalized_at.desc()).limit(500)).all()


@router.get("", response_model=ResultListOut)
def list_results(
    test_id: Optional[str] = Query(None),
    candidate_id: Optional[str] = Query(None),
    passed: Optional[bool] = Query(None),
    db: Session = Depends(get_session),
) -> ResultListOut:
    rows = _query(db, test_id=test_id, candidate_id=candidate_id, passed=passed)

    # Eager-load display bits without introducing a join dependency
    cand_cache: dict[str, Candidate] = {}
    test_cache: dict[str, Test] = {}

    summaries = []
    for r in rows:
        c = cand_cache.setdefault(r.candidate_id, db.get(Candidate, r.candidate_id))
        t = test_cache.setdefault(r.test_id, db.get(Test, r.test_id))
        summaries.append(
            ResultSummary(
                id=r.id,
                candidate_id=r.candidate_id,
                candidate_name=c.name if c else None,
                candidate_email=c.email if c else None,
                test_id=r.test_id,
                test_title=t.title if t else None,
                total_score=r.total_score,
                max_score=r.max_score,
                percentage=r.percentage,
                passed=r.passed,
                trigger=r.trigger.value,
                finalized_at=r.finalized_at,
            )
        )
    return ResultListOut(count=len(summaries), results=summaries)


@router.get("/export.csv")
def export_results_csv(
    test_id: Optional[str] = Query(None),
    candidate_id: Optional[str] = Query(None),
    passed: Optional[bool] = Query(None),
    db: Session = Depends(get_session),
):
    rows = _query(db, test_id=test_id, candidate_id=candidate_id, passed=passed)

    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow([
        "candidate_name", "candidate_email", "test_title",
        "total_score", "max_score", "percentage",
        "passed", "trigger", "finalized_at",
    ])
    for r in rows:
        c = db.get(Candidate, r.candidate_id)
        t = db.get(Test, r.test_id)
        writer.writerow([
            c.name if c else "",
            c.email if c else "",
            t.title if t else "",
            r.total_score,
            r.max_score,
            r.percentage,
            "yes" if r.passed else "no",
            r.trigger.value,
            r.finalized_at.isoformat(),
        ])

    buf.seek(0)
    filename = f"results-{int(__import__('time').time())}.csv"
    return StreamingResponse(
        iter([buf.getvalue()]),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@router.get("/{result_id}")
def get_result(result_id: str, db: Session = Depends(get_session)):
    r = db.get(Result, result_id)
    if r is None:
        raise HTTPException(status_code=404, detail="Result not found")
    candidate = db.get(Candidate, r.candidate_id)
    test = db.get(Test, r.test_id)
    return {
        "id": r.id,
        "candidate": {"id": candidate.id, "name": candidate.name, "email": candidate.email} if candidate else None,
        "test": {"id": test.id, "title": test.title, "passing_score": test.passing_score} if test else None,
        "total_score": r.total_score,
        "max_score": r.max_score,
        "percentage": r.percentage,
        "passed": r.passed,
        "trigger": r.trigger.value,
        "finalized_at": r.finalized_at,
        "per_question": r.per_question,
    }
