import json

import httpx
import pytest
from typer.testing import CliRunner

from canvas_study import cli
from canvas_study.client import CanvasClient
from canvas_study.resources import fetch_questions, questions_from_html
from canvas_study.review import generate_review

BASE = "https://canvas.test"
URL = BASE + "/courses/1/quizzes/2"
PAGE = """
<div class="assessment_results show_correct_answers">
  <div id="question_7" class="question multiple_choice_question incorrect">
    <div class="question_text">Pick one</div>
    <div id="answer_20" class="answer correct_answer"><div class="answer_text">Yes</div></div>
    <div id="answer_10" class="answer selected_answer wrong_answer"><div class="answer_text">No</div></div>
  </div>
</div>
"""


def session(page=PAGE, status=200):
    def handler(req):
        assert req.method == "GET"
        path = req.url.path
        if str(req.url) == URL:
            return httpx.Response(status, text=page)
        if path.endswith("/submissions"):
            return httpx.Response(
                200, json={"quiz_submissions": [{"id": 1, "attempt": 1, "finished_at": "x"}]}
            )
        if path.endswith("/questions"):
            return httpx.Response(
                200,
                json=[
                    {
                        "id": 7,
                        "question_type": "multiple_choice_question",
                        "question_text": "Pick one",
                        "answers": [{"id": 10, "text": "No"}, {"id": 20, "text": "Yes"}],
                    }
                ],
            )
        quiz = {"id": 2, "html_url": URL, "question_count": 1}
        assignment = {"id": 3, "quiz_id": 2, "name": "Example", "html_url": BASE + "/courses/1/assignments/3"}
        return httpx.Response(
            200,
            json={
                "/api/v1/courses/1": {"name": "Demo"},
                "/api/v1/courses/1/quizzes": [quiz],
                "/api/v1/courses/1/quizzes/2": quiz,
                "/api/v1/courses/1/assignments": [assignment],
                "/api/v1/courses/1/assignments/3": assignment,
                "/api/v1/courses/1/modules": [],
                "/api/v1/courses/1/files": [],
            }[path],
        )

    return CanvasClient(
        BASE, {"cookies": [{"name": "session", "value": "fake"}]}, transport=httpx.MockTransport(handler)
    )


def test_result_uses_answer_ids_across_cli_and_snapshot(monkeypatch, tmp_path):
    monkeypatch.setattr(cli, "client", session)
    runner = CliRunner()
    for args in (["quizzes", "questions", "1", "2"], ["assignments", "fetch", "1", "3", "--questions"]):
        res = runner.invoke(cli.app, ["--json", *args])
        assert res.exit_code == 0, res.output
        data = json.loads(res.stdout)["data"]
        questions = data.get("questions", data)
        assert questions["answer_key_count"] == 1
        assert questions["items"][0]["result"] == {
            "source": "result_html",
            "correct_indices": [1],
            "selected_indices": [0],
            "is_correct": False,
        }
    res = runner.invoke(cli.app, ["--json", "sync", "1", "--questions", "--output", str(tmp_path)])
    assert res.exit_code == 0, res.output
    catalog = json.loads((tmp_path / ".canvas/catalog.json").read_text("utf-8"))
    doc = catalog["assignments"][0]
    assert doc["answer_key_count"] == 1
    assert doc["questions"][0]["answers"] == ["No", "Yes"]
    generate_review(catalog, tmp_path)
    md = (tmp_path / "复习/作业题目汇总.md").read_text("utf-8")
    assert "Canvas 标答 **B** · 我的选择 **A** · 判定 **错误**" in md


@pytest.mark.parametrize(
    "page",
    [
        PAGE.replace("question_7", "question_9"),
        PAGE.replace("answer_20", "answer_10"),
        PAGE.replace("answer_10", "answer_33"),
        PAGE + PAGE,
        PAGE.replace("assessment_results", "quiz-taking"),
    ],
)
def test_no_guess_on_mismatch_or_non_result_page(page):
    with session(page) as c:
        data = fetch_questions(c, "1", "2", html_url=URL)
    assert "result" not in data["items"][0]
    assert data["answer_key_count"] == 0


def test_hidden_key_is_not_reconstructed_from_grade():
    page = PAGE.replace("show_correct_answers", "").replace("incorrect", "correct")
    with session(page) as c:
        data = fetch_questions(c, "1", "2", html_url=URL)
    feedback = data["items"][0]["result"]
    assert feedback["selected_indices"] == [0] and feedback["is_correct"] is True
    assert feedback["correct_indices"] is None


def test_optional_feedback_error_preserves_questions():
    with session(status=403) as c:
        data = fetch_questions(c, "1", "2", html_url=URL)
    assert not data["partial"] and data["warnings"]
    assert data["items"][0]["question_text"] == "Pick one"


def test_offline_html_preserves_page_order_and_missing_selection():
    feedback = questions_from_html(PAGE)[0]["result"]
    assert feedback["correct_indices"] == [0] and feedback["selected_indices"] == [1]
    blank = questions_from_html(PAGE.replace("selected_answer", ""))[0]["result"]
    assert blank["selected_indices"] is None
    multi = PAGE.replace("multiple_choice_question", "multiple_answers_question")
    multi = multi.replace("wrong_answer", "correct_answer").replace("incorrect", "partial")
    feedback = questions_from_html(multi)[0]["result"]
    assert feedback["correct_indices"] == [0, 1] and feedback["is_correct"] is None
