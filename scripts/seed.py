"""
Creates a demo candidate + test with one MCQ and one coding question.
Run with:  python scripts/seed.py
"""
import sys
from datetime import datetime, timedelta
from pathlib import Path

# Make `app` importable when running this script directly
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from sqlmodel import Session, select  # noqa: E402

from app.database import engine, init_db  # noqa: E402
from app.models import Candidate, Question, QuestionType, Test  # noqa: E402


def main() -> None:
    init_db()

    with Session(engine) as db:
        # Clean demo rows if they exist
        for row in db.exec(select(Candidate).where(Candidate.email == "demo.candidate@example.com")).all():
            db.delete(row)
        for row in db.exec(select(Test).where(Test.title == "Demo Python Assessment")).all():
            db.delete(row)
        for row in db.exec(select(Question).where(Question.prompt.in_([
            "What does 2 + 2 equal?",
            "Write a function solve(input) that returns the input reversed.",
        ]))).all():
            db.delete(row)
        db.commit()
        

        candidate = Candidate(
            name="Demo Candidate",
            email="demo.candidate@example.com",
            phone="+10000000000",
        )
        db.add(candidate)

        mcq = Question(
            type=QuestionType.mcq,
            prompt="What does 2 + 2 equal?",
            max_score=5,
            options=[
                {"id": "a", "text": "3"},
                {"id": "b", "text": "4"},
                {"id": "c", "text": "5"},
            ],
            correct_option_ids=["b"],
        )
        db.add(mcq)

        coding = Question(
            type=QuestionType.coding,
            prompt="Write a function solve(input) that returns the input reversed.",
            max_score=10,
            language="python",
            starter_code="def solve(input):\n    # your code here\n    return \"\"\n",
            time_limit_ms=1500,
            test_cases=[
                {"input": "hello", "expected_output": "olleh", "hidden": False, "weight": 1},
                {"input": "abc",   "expected_output": "cba",   "hidden": True,  "weight": 1},
                {"input": "racecar","expected_output": "racecar","hidden": True, "weight": 2},
            ],
        )
        db.add(coding)

        db.commit()
        db.refresh(candidate)
        db.refresh(mcq)
        db.refresh(coding)

        test = Test(
            title="Demo Python Assessment",
            description="A tiny demo: one MCQ and one coding question.",
            duration_minutes=30,
            passing_score=10,
            question_ids=[mcq.id, coding.id],
        )
        db.add(test)
        db.commit()
        db.refresh(test)

        print()
        print("Seed complete.")
        print(f"  Candidate ID : {candidate.id}")
        print(f"  Test ID      : {test.id}")
        print()
        print("Now create an invite via:")
        print(f'  POST http://localhost:8000/api/invites')
        print(f'  Header:  x-admin-key: <ADMIN_API_KEY from .env>')
        print(f'  Body: {{"candidate_id":"{candidate.id}","test_id":"{test.id}","scheduled_at":"{datetime.utcnow().isoformat()}Z"}}')


if __name__ == "__main__":
    main()
