"""Cross-account authorization tests. Account 1 is the migrated operator; account 2 is created here with its own
session. All reports, clips and practice days are SYNTHETIC. Every test checks that account 2 cannot see or change
account 1's records, and that account 1's data is unchanged afterwards."""
import io
import sqlite3

import pytest

from conftest import FakeResponse, valid_report_text
from test_analytics import conn  # noqa: F401 (conn is a fixture)
from test_report_deletion import make_review
from test_videos import make_clip

HEADERS = {"X-Film-Room": "1"}


def post_review(client, frame, context):
    """Same request as make_review, with the header the app requires on writes from a raw client."""
    body = {"mode": "upload", "discipline": "bjj", "frames": [frame], "frameTimes": [0.0], "context": context}
    response = client.post("/api/review", json=body, headers=HEADERS)
    assert response.status_code == 200, response.get_json()
    return response.get_json()


@pytest.fixture(autouse=True)
def synthetic_codecs_allowed(server, monkeypatch):
    monkeypatch.setattr(server.storage, "UNPLAYABLE_CODECS", set())


def second_account(server):
    """Creates account 2 with its own session. Returns a client that is logged in as account 2 only."""
    with sqlite3.connect(server.DB_PATH) as conn:
        conn.execute(
            "INSERT INTO users (id, email, password_hash, is_legacy, created_at) "
            "VALUES (2, 'second@example.invalid', NULL, 0, '2026-10-01T00:00:00')"
        )
        conn.execute("INSERT INTO athletes (user_id, display_name, created_at) VALUES (2, 'Athlete B', '2026-10-01')")
        conn.commit()
        token, _ = server.auth.create_session(conn, 2)
    client = server.raw_client()
    client.set_cookie("fr_session", token)
    return client


def store_video(client, tmp_path):
    clip = make_clip(tmp_path / "keep.mp4", "mp4v", seconds=4).read_bytes()
    response = client.post("/api/videos", data={"file": (io.BytesIO(clip), "keep.mp4")},
                           content_type="multipart/form-data")
    assert response.status_code == 201, response.get_json()
    return response.get_json()["id"]


@pytest.fixture
def owned_by_account_one(server, frame, fake_claude, tmp_path):
    """Account 1 has two reports, a stored clip, a practice day and findings. Returns their ids."""
    fake_claude([FakeResponse(valid_report_text("bjj"))] * 2)
    one = server.app.test_client()
    video_id = store_video(one, tmp_path)
    first = make_review(one, frame, context="account one, first", video_id=video_id)
    second = make_review(one, frame, context="account one, second")
    drill_key = one.get("/api/analytics/drills").get_json()["drills"][0]["drill_key"]
    practice = one.post("/api/drill-practice", json={"drill_key": drill_key, "practiced_on": "2026-10-02",
                                                     "note": "SYNTHETIC note"}, headers=HEADERS).get_json()["id"]
    return {"reports": [first["id"], second["id"]], "video": video_id, "practice": practice,
            "drill_key": drill_key, "client": one}


def review_rows(server, user_id=1):
    with sqlite3.connect(server.DB_PATH) as conn:
        return conn.execute("SELECT review_id FROM film_reviews WHERE user_id = ? ORDER BY review_id",
                            (user_id,)).fetchall()


# ---- Reads: account 2 sees none of account 1's data ----------------------------------

def test_account_two_session_identifies_account_two(server):
    assert second_account(server).get("/api/session").get_json()["userId"] == 2


def test_account_two_cannot_list_account_ones_reports(server, owned_by_account_one):
    other = second_account(server)
    assert other.get("/api/reviews").get_json()["reviews"] == []


def test_account_two_cannot_open_a_report_by_id(server, owned_by_account_one):
    other = second_account(server)
    for review_id in owned_by_account_one["reports"]:
        response = other.get(f"/api/reviews/{review_id}")
        assert response.status_code == 404
        assert "SYNTHETIC" not in response.get_data(as_text=True)


def test_account_two_history_and_dashboard_are_empty(server, owned_by_account_one):
    other = second_account(server)
    assert other.get("/api/history").get_json()["total"] == 0
    dashboard = other.get("/api/analytics/dashboard").get_json()
    assert dashboard["sessions"] == 0
    assert dashboard["recurring"] == []
    assert dashboard["drills"] == []


def test_account_two_sees_no_recurring_issues_or_drills(server, owned_by_account_one):
    other = second_account(server)
    assert other.get("/api/analytics/issues").get_json()["issues"] == []
    assert other.get("/api/analytics/drills").get_json()["drills"] == []


def test_account_two_sport_counts_are_its_own(server, owned_by_account_one):
    other = second_account(server)
    body = other.get("/api/sports").get_json()
    assert body["total_sessions"] == 0
    assert all(sport["sessions"] == 0 for sport in body["sports"])


def test_account_two_cannot_compare_account_ones_reports(server, owned_by_account_one):
    other = second_account(server)
    first, second = owned_by_account_one["reports"]
    assert other.get(f"/api/analytics/compare?first={first}&second={second}").status_code == 404


def test_account_two_practice_history_is_empty(server, owned_by_account_one):
    other = second_account(server)
    body = other.get("/api/drill-practice").get_json()
    assert body["total"] == 0
    assert body["entries"] == []


def test_account_two_cannot_list_or_stream_account_ones_clip(server, owned_by_account_one):
    other = second_account(server)
    assert other.get("/api/videos").get_json()["videos"] == []
    assert other.get(f"/api/videos/{owned_by_account_one['video']}/media").status_code == 404


# ---- Writes: account 2 cannot change account 1's records --------------------------------

def test_account_two_cannot_delete_account_ones_report(server, owned_by_account_one):
    other = second_account(server)
    review_id = owned_by_account_one["reports"][0]
    before = review_rows(server)
    assert other.delete(f"/api/reviews/{review_id}", headers=HEADERS).status_code == 404
    assert review_rows(server) == before


def test_a_refused_delete_leaves_account_ones_findings_in_place(server, owned_by_account_one):
    """Regression: the delete used to remove normalized rows before checking ownership."""
    other = second_account(server)
    review_id = owned_by_account_one["reports"][0]
    with sqlite3.connect(server.DB_PATH) as conn:
        findings_before = conn.execute("SELECT COUNT(*) FROM review_findings WHERE review_id = ?", (review_id,)).fetchone()[0]
    other.delete(f"/api/reviews/{review_id}", headers=HEADERS)
    with sqlite3.connect(server.DB_PATH) as conn:
        findings_after = conn.execute("SELECT COUNT(*) FROM review_findings WHERE review_id = ?", (review_id,)).fetchone()[0]
    assert findings_before > 0
    assert findings_after == findings_before


def test_delete_all_by_account_two_removes_nothing_of_account_ones(server, owned_by_account_one):
    other = second_account(server)
    before = review_rows(server)
    body = other.delete("/api/reviews", json={"confirm": "DELETE ALL REPORTS"}, headers=HEADERS).get_json()
    assert body["deleted"] == 0
    assert review_rows(server) == before


def test_account_two_cannot_delete_account_ones_clip(server, owned_by_account_one, tmp_path):
    other = second_account(server)
    video_id = owned_by_account_one["video"]
    assert other.delete(f"/api/videos/{video_id}", headers=HEADERS).status_code == 404
    with sqlite3.connect(server.DB_PATH) as conn:
        assert conn.execute("SELECT COUNT(*) FROM videos WHERE video_id = ?", (video_id,)).fetchone()[0] == 1


def test_account_two_cannot_log_practice_on_account_ones_drill(server, owned_by_account_one):
    other = second_account(server)
    response = other.post("/api/drill-practice", json={"drill_key": owned_by_account_one["drill_key"],
                                                       "practiced_on": "2026-10-03"}, headers=HEADERS)
    assert response.status_code == 404


def test_account_two_cannot_delete_account_ones_practice_day(server, owned_by_account_one):
    other = second_account(server)
    practice_id = owned_by_account_one["practice"]
    assert other.delete(f"/api/drill-practice/{practice_id}", headers=HEADERS).status_code == 404
    with sqlite3.connect(server.DB_PATH) as conn:
        assert conn.execute("SELECT COUNT(*) FROM drill_practice WHERE practice_id = ?", (practice_id,)).fetchone()[0] == 1


# ---- Caches and shared content never cross accounts ----------------------------------------

def test_an_identical_request_from_account_two_is_not_served_from_account_one(server, frame, fake_claude):
    stub = fake_claude([FakeResponse(valid_report_text("bjj"))] * 2)
    one = server.app.test_client()
    other = second_account(server)
    first = make_review(one, frame, context="shared request")
    again = post_review(other, frame, "shared request")
    assert first["cached"] is False
    assert again["cached"] is False, "account two must not receive account one's cached report"
    assert len(stub.messages.calls) == 2
    assert [row[0] for row in review_rows(server, 2)] == [again["id"]]


def test_account_one_still_sees_its_own_cached_report(server, frame, fake_claude):
    fake_claude([FakeResponse(valid_report_text("bjj"))] * 2)
    one = server.app.test_client()
    make_review(one, frame, context="repeat")
    assert make_review(one, frame, context="repeat")["cached"] is True


def test_account_two_cannot_compare_its_own_session_with_account_ones(server, owned_by_account_one, frame,
                                                                     fake_claude):
    fake_claude([FakeResponse(valid_report_text("bjj"))])
    other = second_account(server)
    mine = post_review(other, frame, "account two report")
    first = owned_by_account_one["reports"][0]
    assert other.get(f"/api/analytics/compare?first={mine['id']}&second={first}").status_code == 404


# ---- Sessions ---------------------------------------------------------------------------------

def test_logging_out_account_two_does_not_end_account_one(server, owned_by_account_one):
    other = second_account(server)
    other.post("/api/logout", headers=HEADERS)
    assert other.get("/api/reviews").status_code == 401
    assert owned_by_account_one["client"].get("/api/reviews").status_code == 200


def test_a_session_resolves_only_to_its_own_user(server):
    with sqlite3.connect(server.DB_PATH) as conn:
        conn.execute("INSERT INTO users (id, email, password_hash, is_legacy, created_at) "
                     "VALUES (2, 'second@example.invalid', NULL, 0, '2026-10-01T00:00:00')")
        token, _ = server.auth.create_session(conn, 2)
        conn.row_factory = sqlite3.Row
        assert server.auth.session_user_id(conn, token) == 2
        assert server.auth.session_user_id(conn, "not-a-real-token") is None


def test_the_shared_access_code_still_acts_as_the_operator(server, frame, fake_claude):
    fake_claude([FakeResponse(valid_report_text("bjj"))])
    make_review(server.app.test_client(), frame)
    assert review_rows(server, 1)


# ---- Analytics layer, directly ----------------------------------------------------------------

def test_analytics_for_account_two_ignores_account_ones_reports(conn):
    import analytics
    from test_analytics import finding, report, save

    for day in ("2026-10-01", "2026-10-02", "2026-10-03"):
        save(conn, "bjj", day, report("bjj", [finding("guard_retention")], ["guard_retention"]))
    assert analytics.recurring_issues(conn, 2) == []
    assert analytics.dashboard(conn, 2)["sessions"] == 0
    assert analytics.drill_library(conn, 2)["drills"] == []
    assert analytics.history(conn, 2, {})["total"] == 0
    assert analytics.sport_summary(conn, 2)[0]["sessions"] == 0
    assert analytics.recurring_issues(conn, 1) != []
