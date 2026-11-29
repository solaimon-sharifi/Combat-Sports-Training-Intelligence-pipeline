"""Martial arts tabs: the sport registry, the sport summary and its route.
Every report here is SYNTHETIC (built in test_analytics.py), not real training history."""
import pytest

from conftest import FakeResponse, TEST_TOKEN, valid_report_text
from test_analytics import conn, drill, finding, report, save  # noqa: F401 (conn is a fixture)
from test_report_deletion import make_review

HEADERS = {"X-Film-Room": "1"}


def by_key(rows):
    return {row["key"]: row for row in rows}


# ---- Registry ---------------------------------------------------------------------

def test_wrestling_is_a_sport_with_its_own_areas_and_categories():
    import disciplines

    spec = disciplines.DISCIPLINES["wrestling"]
    assert spec["label"] == "Wrestling"
    assert set(spec["areas"]) == {"stance_control", "level_changes", "sprawls", "takedowns", "positioning", "movement"}
    for area in spec["areas"]:
        assert disciplines.category_for("wrestling", area) in disciplines.CATEGORIES


def test_wrestling_coaching_text_is_marked_for_coach_review():
    source = (ROOT_APP / "disciplines.py").read_text(encoding="utf-8")
    block = source[source.index('"wrestling": {'):source.index('"label": "Wrestling"')]
    assert "NOT been reviewed by a coach" in block


def test_wrestling_avoid_text_does_not_judge_outcomes():
    import disciplines

    avoid = disciplines.DISCIPLINES["wrestling"]["avoid"].lower()
    assert "succeeded" in avoid and "match outcome" in avoid


def test_a_wrestling_prompt_names_wrestling_and_its_own_focus():
    import disciplines

    prompt = disciplines.build_prompt("wrestling", 4, "")
    assert "Wrestling" in prompt
    assert "level changes" in prompt.lower()
    assert "Jab" not in prompt  # not a copy of the boxing prompt


def test_wrestling_reports_validate_against_its_own_areas():
    import json

    import disciplines
    from reports import ReportError, validate_report

    data = json.loads(valid_report_text("bjj"))
    data["technical_findings"][0]["area"] = "level_changes"
    data["drills"] = []
    data["judged_areas"] = ["level_changes"]
    validated = validate_report(data, [1.0, 2.0, 3.0, 4.0], "wrestling")
    assert validated["technical_findings"][0]["area"] == "level_changes"
    data["technical_findings"][0]["area"] = "punching"
    with pytest.raises(ReportError):
        validate_report(data, [1.0, 2.0, 3.0, 4.0], "wrestling")


ROOT_APP = __import__("pathlib").Path(__file__).resolve().parent.parent / "app"


# ---- Sport summary --------------------------------------------------------------------

def test_every_sport_appears_even_with_no_reports(conn):
    import analytics

    rows = by_key(analytics.sport_summary(conn, 1))
    assert set(rows) == {"boxing", "kickboxing", "muay_thai", "mma", "bjj", "wrestling"}
    assert rows["wrestling"]["sessions"] == 0
    assert rows["wrestling"]["last_session"] is None
    assert rows["wrestling"]["recurring_categories"] == 0


def test_sport_counts_come_only_from_that_sports_reports(conn):
    import analytics

    for day in ("2026-10-01", "2026-10-02"):
        save(conn, "wrestling", day, report("wrestling", [finding("level_changes")], ["level_changes"]))
    save(conn, "bjj", "2026-10-03", report("bjj"))
    rows = by_key(analytics.sport_summary(conn, 1))
    assert rows["wrestling"]["sessions"] == 2
    assert rows["wrestling"]["last_session"] == "2026-10-02"
    assert rows["bjj"]["sessions"] == 1
    assert rows["mma"]["sessions"] == 0


def test_recurring_categories_count_only_multi_session_detections(conn):
    import analytics

    for day in ("2026-10-01", "2026-10-02", "2026-10-03"):
        save(conn, "wrestling", day, report("wrestling", [finding("sprawls")], ["sprawls"]))
    save(conn, "wrestling", "2026-10-04", report("wrestling", [finding("takedowns")], ["takedowns"]))
    rows = by_key(analytics.sport_summary(conn, 1))
    assert rows["wrestling"]["recurring_categories"] == 1


def test_deleting_the_only_wrestling_report_zeroes_its_tab(conn):
    import analytics

    review = save(conn, "wrestling", "2026-10-01", report("wrestling", [finding("sprawls")], ["sprawls"]))
    conn.execute("DELETE FROM film_reviews WHERE review_id = ?", (review,))
    analytics.delete_rows(conn, review)
    conn.commit()
    assert by_key(analytics.sport_summary(conn, 1))["wrestling"]["sessions"] == 0


# ---- Route ---------------------------------------------------------------------------

def test_sports_route_lists_six_sports_for_the_owner(server, frame, fake_claude):
    fake_claude([FakeResponse(valid_report_text("bjj"))])
    make_review(server.app.test_client(), frame)
    body = server.app.test_client().get("/api/sports").get_json()
    keys = [sport["key"] for sport in body["sports"]]
    assert keys == ["boxing", "kickboxing", "muay_thai", "mma", "bjj", "wrestling"]
    assert sum(sport["sessions"] for sport in body["sports"]) == 1


def test_sports_route_requires_login(server):
    assert server.raw_client().get("/api/sports").status_code == 401


def test_sports_route_ignores_a_stored_key_in_the_query(server):
    assert server.app.test_client().get("/api/sports?discipline=kendo").status_code == 200
