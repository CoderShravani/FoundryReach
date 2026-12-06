import json

import pytest

from app import main


@pytest.fixture
def isolated_db(tmp_path, monkeypatch):
    monkeypatch.setattr(main, "DB_PATH", tmp_path / "test.db")
    main.initialise()
    return tmp_path / "test.db"


def test_health_and_catalog(isolated_db):
    assert main.health()["status"] == "ok"
    assert len(main.load_startups()) == 55


def test_matching_is_explainable_and_bounded(isolated_db):
    profile = main.get_profile()
    startup = next(item for item in main.load_startups() if item["id"] == "postman")
    result = main.rank_startup(startup, profile)
    assert 0 <= result["score"] <= 100
    assert isinstance(result["reasons"], list)
    assert result["matched_skills"] or result["matched_interests"]


def test_profile_persists(isolated_db):
    payload = main.ProfileInput(name="Test User", skills=["Python"], interests=["AI"])
    saved = main.save_profile(payload)
    assert saved["name"] == "Test User"
    assert main.get_profile()["skills"] == ["Python"]


def test_draft_is_personalised_and_saved(isolated_db):
    draft = main.generate_draft("postman")
    assert "Postman" in draft["subject"]
    assert "Shravani" in draft["body"]
    row = main.outreach_rows()["postman"]
    assert row["draft_body"] == draft["body"]


def test_outreach_state_validation(isolated_db):
    result = main.update_outreach("postman", main.OutreachInput(status="Draft ready", note="Reviewed"))
    assert result["status"] == "Draft ready"
    with pytest.raises(Exception):
        main.update_outreach("postman", main.OutreachInput(status="Sent to everyone"))


def test_end_to_end_profile_match_draft_tracker(isolated_db):
    from fastapi.testclient import TestClient

    with TestClient(main.app) as client:
        profile = client.get("/api/profile")
        assert profile.status_code == 200
        matches = client.get("/api/matches")
        assert matches.status_code == 200
        assert matches.json()["total"] == 55
        draft = client.post("/api/startups/postman/draft")
        assert draft.status_code == 200
        saved = client.put("/api/startups/postman/draft", json=draft.json())
        assert saved.status_code == 200
        tracked = client.put("/api/startups/postman/outreach", json={"status": "Draft ready", "note": "Reviewed"})
        assert tracked.status_code == 200
        dashboard = client.get("/api/dashboard").json()
        assert dashboard["status_counts"]["Draft ready"] == 1


def test_test_send_is_locked_without_configured_self_recipient(isolated_db, monkeypatch):
    monkeypatch.delenv("TEST_RECIPIENT", raising=False)
    with pytest.raises(Exception):
        main.test_send(main.TestSendInput(recipient="founder@example.com", subject="Hello", body="Test"))


def test_research_catalog_has_at_least_50_named_founders():
    startups = main.load_startups()
    founder_names = {name for startup in startups for name in startup["founders"]}
    assert len(startups) >= 50
    assert len(founder_names) >= 50


def test_founder_level_discovery_and_draft(isolated_db):
    from fastapi.testclient import TestClient

    with TestClient(main.app) as client:
        result = client.get('/api/founders')
        assert result.status_code == 200
        payload = result.json()
        assert payload['total'] >= 50
        founder = next(item for item in payload['items'] if item['name'] == 'Harshil Mathur')
        detail = client.get(f"/api/founders/{founder['id']}")
        assert detail.status_code == 200
        assert detail.json()['company'] == 'Razorpay'
        draft = client.post(f"/api/founders/{founder['id']}/draft")
        assert draft.status_code == 200
        assert 'Harshil' in draft.json()['body']
        saved = client.put(f"/api/founders/{founder['id']}/draft", json=draft.json())
        assert saved.status_code == 200
        status = client.put(f"/api/founders/{founder['id']}/outreach", json={'status':'Draft ready','note':'Reviewed'})
        assert status.status_code == 200


def test_resume_signal_extraction():
    signals = main.extract_profile_signals('Computer Engineering graduate. Built projects using Python, React, Node.js, SQL, TensorFlow and OpenCV. Interested in backend engineering and AI.')
    assert {'Python', 'React', 'Node.js', 'SQL', 'TensorFlow', 'OpenCV'} <= set(signals['skills'])
    assert 'AI' in signals['interests']
    assert 'Backend Engineer' in signals['target_roles']


def test_cv_upload_returns_profile_signals_and_founder_preview(isolated_db):
    from fastapi.testclient import TestClient

    with TestClient(main.app) as client:
        response = client.post('/api/profile/resume', files={'file': ('profile.txt', b'Computer Engineering graduate. Python, React, Node.js, SQL, TensorFlow, OpenCV. Interested in AI and backend engineering.', 'text/plain')})
        assert response.status_code == 200
        body = response.json()
        assert 'Python' in body['suggestions']['skills']
        assert body['recommended_founders']
        assert {'name', 'company', 'sector', 'score'} <= set(body['recommended_founders'][0])


def test_eligibility_filters_exclude_nonmatching_sectors(isolated_db):
    startup = next(item for item in main.load_startups() if item["id"] == "postman")
    profile = main.ProfileInput(preferred_sectors=["Healthcare"]).model_dump()
    result = main.rank_startup(startup, profile)
    assert result["eligible"] is False
    assert "Outside preferred sectors" in result["eligibility_reasons"]


def test_weighted_ranking_exposes_all_score_dimensions(isolated_db):
    startup = next(item for item in main.load_startups() if item["id"] == "postman")
    profile = main.ProfileInput(
        skills=["JavaScript", "Node.js", "API"],
        interests=["Developer Tools", "SaaS"],
        target_roles=["Backend Engineer"],
        experience="Built backend APIs and developer tooling using Node.js.",
    ).model_dump()
    result = main.rank_startup(startup, profile)
    assert result["eligible"] is True
    assert set(result["score_breakdown"]) == {"skills", "experience", "interests", "roles", "professional_alignment"}
    assert sum(result["score_breakdown"].values()) == result["score"]
    assert 0 <= result["score"] <= 100


def test_resume_extracts_structured_sections_and_profile_context(isolated_db):
    cv = '''EDUCATION
B.E. Computer Engineering, Pune University, 2026

WORK EXPERIENCE
Software Engineering Intern at Acme Systems, 2025
Built backend APIs using Python and FastAPI.

PROJECTS
Smart Recovery - Built a computer vision rehabilitation platform using OpenCV and TensorFlow.

ACHIEVEMENTS
IEEE conference publication; First place in Major Project Exhibition.

SKILLS
Python, React, Node.js, SQL, TensorFlow, OpenCV
'''
    signals = main.extract_profile_signals(cv)
    assert any('Computer Engineering' in item for item in signals['education_entries'])
    assert any('Software Engineering Intern' in item for item in signals['experience_entries'])
    assert any('Smart Recovery' in item for item in signals['project_entries'])
    assert any('IEEE' in item for item in signals['achievement_entries'])
    assert 'Acme Systems' in signals['past_companies']


def test_sent_status_is_supported_for_manual_confirmation(isolated_db):
    result = main.update_founder_outreach(
        main.founder_records()[0]['id'],
        main.OutreachInput(status='Sent', note='Manually confirmed sent from Gmail')
    )
    assert result['status'] == 'Sent'


def test_profile_accepts_structured_cv_fields(isolated_db):
    payload = main.ProfileInput(
        name='Candidate', education='B.E. Computer Engineering',
        past_companies=['Acme Systems'], projects=['Smart Recovery'],
        achievements=['IEEE publication'], skills=['Python']
    )
    main.save_profile(payload)
    saved = main.get_profile()
    assert saved['past_companies'] == ['Acme Systems']
    assert saved['projects'] == ['Smart Recovery']
    assert saved['achievements'] == ['IEEE publication']
