from __future__ import annotations

from datetime import date, datetime, timedelta, timezone

from app.core.db import get_store
from app.workers.reminder_worker import evaluate_user_reminders


def _register_and_headers(client, email: str, name: str = "Student"):
    resp = client.post(
        "/api/v1/auth/register",
        json={"email": email, "password": "Password123!", "full_name": name},
    )
    assert resp.status_code == 201
    data = resp.json()
    return data["user"]["id"], {"Authorization": f"Bearer {data['access_token']}"}


def test_health_and_unauthenticated_access_blocked(client):
    h = client.get("/api/v1/health")
    assert h.status_code == 200
    assert h.json()["status"] == "ok"

    assert client.get("/api/v1/me").status_code == 401
    assert client.get("/api/v1/tasks").status_code == 401


def test_cross_user_isolation(client):
    _, hdr_a = _register_and_headers(client, "usera@example.com", "User A")
    _, hdr_b = _register_and_headers(client, "userb@example.com", "User B")

    today = date.today().isoformat()
    tomorrow = (date.today() + timedelta(days=1)).isoformat()

    created = client.post(
        "/api/v1/tasks",
        headers=hdr_a,
        json={
            "name": "User A Secret Task",
            "description": "Private",
            "category": "Academics",
            "daily_hours": 1.5,
            "start_date": today,
            "deadline": tomorrow,
            "priority": 4,
        },
    )
    assert created.status_code == 201
    task_id = created.json()["task"]["id"]
    prop_id = created.json()["proposal"]["proposal_id"]

    # User B cannot see or mutate User A's task or proposal
    assert client.get("/api/v1/tasks", headers=hdr_b).json()["count"] == 0
    assert client.get(f"/api/v1/tasks/{task_id}", headers=hdr_b).status_code == 404
    assert client.patch(f"/api/v1/tasks/{task_id}", headers=hdr_b, json={"name": "Hacked"}).status_code == 404
    assert client.delete(f"/api/v1/tasks/{task_id}", headers=hdr_b).status_code == 404
    assert client.post(f"/api/v1/schedule/proposals/{prop_id}/approve", headers=hdr_b, json={}).status_code == 404


def test_sch_03_and_task_validation(client):
    _, hdr = _register_and_headers(client, "val@example.com")
    today = date.today()
    yesterday = today - timedelta(days=1)

    # Deadline earlier than start date -> 422
    bad_dates = client.post(
        "/api/v1/tasks",
        headers=hdr,
        json={
            "name": "Bad Dates",
            "description": "",
            "category": "Academics",
            "daily_hours": 1.0,
            "start_date": today.isoformat(),
            "deadline": yesterday.isoformat(),
            "priority": 3,
        },
    )
    assert bad_dates.status_code == 422

    # Daily hours exceeding declared availability (default 15 hrs) -> 422
    bad_hours = client.post(
        "/api/v1/tasks",
        headers=hdr,
        json={
            "name": "Too Many Hours",
            "description": "",
            "category": "Academics",
            "daily_hours": 20.0,
            "start_date": today.isoformat(),
            "deadline": (today + timedelta(days=1)).isoformat(),
            "priority": 3,
        },
    )
    assert bad_hours.status_code == 422


def test_adaptive_schedule_approval_and_sch_08_stale_conflict(client):
    _, hdr = _register_and_headers(client, "sched@example.com")
    today = date.today().isoformat()
    future = (date.today() + timedelta(days=2)).isoformat()

    res1 = client.post(
        "/api/v1/tasks",
        headers=hdr,
        json={
            "name": "Prepare DSA assignment",
            "description": "Linked lists",
            "category": "Academics",
            "daily_hours": 1.5,
            "start_date": today,
            "deadline": future,
            "priority": 4,
        },
    )
    assert res1.status_code == 201
    prop1_id = res1.json()["proposal"]["proposal_id"]

    # Generate a second proposal (marks prop1 expired) and test explicit approval
    prop2 = client.post("/api/v1/schedule/proposals", headers=hdr, json={"trigger_reason": "Refresh"}).json()
    prop2_id = prop2["proposal_id"]

    # Stale/expired prop1 cannot be approved -> 409
    assert client.post(f"/api/v1/schedule/proposals/{prop1_id}/approve", headers=hdr, json={}).status_code == 409

    # Approve prop2
    appr = client.post(f"/api/v1/schedule/proposals/{prop2_id}/approve", headers=hdr, json={})
    assert appr.status_code == 200
    assert appr.json()["status"] == "approved"
    assert appr.json()["new_schedule_version"] == 2

    # Rejecting a new proposal keeps approved schedule intact
    prop3 = client.post("/api/v1/schedule/proposals", headers=hdr, json={"trigger_reason": "Test reject"}).json()
    rej = client.post(f"/api/v1/schedule/proposals/{prop3['proposal_id']}/reject", headers=hdr, json={})
    assert rej.status_code == 200
    assert rej.json()["status"] == "rejected"


def test_task_actions_and_reports_reconcile(client):
    _, hdr = _register_and_headers(client, "rep@example.com")
    today = date.today().isoformat()
    tomorrow = (date.today() + timedelta(days=1)).isoformat()

    t1 = client.post(
        "/api/v1/tasks",
        headers=hdr,
        json={
            "name": "Python Practice",
            "description": "Practice generators",
            "category": "Technical Skills",
            "daily_hours": 1.0,
            "start_date": today,
            "deadline": tomorrow,
            "priority": 4,
        },
    ).json()
    task_id = t1["task"]["id"]
    client.post(f"/api/v1/schedule/proposals/{t1['proposal']['proposal_id']}/approve", headers=hdr, json={})

    # Complete task
    comp = client.post(
        f"/api/v1/tasks/{task_id}/actions",
        headers=hdr,
        json={"action": "complete", "actual_minutes": 45},
    )
    assert comp.status_code == 200
    assert comp.json()["task"]["status"] == "completed"
    assert comp.json()["task"]["progress_percent"] == 100

    # Cannot complete again -> 422
    again = client.post(
        f"/api/v1/tasks/{task_id}/actions",
        headers=hdr,
        json={"action": "complete"},
    )
    assert again.status_code == 422

    # Weekly & category reports reconcile with underlying task
    weekly = client.get("/api/v1/reports/weekly", headers=hdr).json()
    assert weekly["kpis"]["tasks_completed"]["count"] == 1
    assert weekly["task_distribution"]["total"] == 1

    cat = client.get("/api/v1/reports/categories", headers=hdr).json()
    assert cat["total_tasks"] == 1
    assert cat["categories"][0]["category"] == "Technical Skills"
    assert cat["categories"][0]["completed_count"] == 1


def test_tars_english_intents_and_safe_confirmations(client):
    _, hdr = _register_and_headers(client, "chat@example.com")

    # 1. Greeting & Gratitude
    rg = client.post("/api/v1/chat/messages", headers=hdr, json={"message": "Hey TARS, good morning!"})
    assert rg.status_code == 200
    assert rg.json()["intent"] == "GREETING"
    assert rg.json()["assistant_name"] == "TARS"
    assert rg.json()["detected_language"] == "en"

    rt = client.post("/api/v1/chat/messages", headers=hdr, json={"message": "Thanks a lot, you rock!"})
    assert rt.status_code == 200
    assert rt.json()["intent"] == "GRATITUDE"

    # 2. Weekly progress quick action
    r1 = client.post("/api/v1/chat/messages", headers=hdr, json={"message": "Show my weekly progress"})
    assert r1.status_code == 200
    assert r1.json()["intent"] == "SHOW_WEEKLY_PROGRESS"
    assert r1.json()["detected_language"] == "en"

    # 3. English slang add task -> returns pending_confirmation, does NOT write immediately
    r2 = client.post(
        "/api/v1/chat/messages",
        headers=hdr,
        json={"message": "Lemme add Python revision 2 hours tomorrow"},
    )
    assert r2.status_code == 200
    assert r2.json()["intent"] == "ADD_TASK"
    assert r2.json()["pending_confirmation"] is not None
    assert client.get("/api/v1/tasks", headers=hdr).json()["count"] == 0

    # Confirm via hands-free voice/chat "yes"
    r3 = client.post("/api/v1/chat/messages", headers=hdr, json={"message": "yes"})
    assert r3.status_code == 200
    assert r3.json()["intent"] == "ADD_TASK"
    assert client.get("/api/v1/tasks", headers=hdr).json()["count"] == 1

    # 4. Timetable modification via TARS (sleep time)
    rm = client.post("/api/v1/chat/messages", headers=hdr, json={"message": "Change my sleep time to 11:30 PM"})
    assert rm.status_code == 200
    assert rm.json()["intent"] == "MODIFY_TIMETABLE"
    assert rm.json()["pending_confirmation"] is not None
    rc = client.post(
        "/api/v1/chat/messages",
        headers=hdr,
        json={"message": "Confirm", "confirm_action": rm.json()["pending_confirmation"]},
    )
    assert rc.status_code == 200
    assert client.get("/api/v1/me", headers=hdr).json()["sleep_time"] == "23:30"


def test_notifications_dedupe_quiet_hours_and_export_delete(client):
    user_id, hdr = _register_and_headers(client, "notif@example.com")
    yesterday = (date.today() - timedelta(days=1)).isoformat()
    today = date.today().isoformat()

    # Create overdue task
    client.post(
        "/api/v1/tasks",
        headers=hdr,
        json={
            "name": "Overdue Essay",
            "description": "",
            "category": "Academics",
            "daily_hours": 1.0,
            "start_date": yesterday,
            "deadline": yesterday,
            "priority": 5,
        },
    )
    store = get_store()
    now_utc = datetime.now(timezone.utc)
    first_pass = evaluate_user_reminders(store, user_id, now_utc=now_utc)
    second_pass = evaluate_user_reminders(store, user_id, now_utc=now_utc)
    assert len(first_pass) >= 1
    assert len(second_pass) == 0  # Deduplication prevents duplicates

    # Export data
    exp = client.get("/api/v1/export", headers=hdr)
    assert exp.status_code == 200
    assert len(exp.json()["tasks"]) == 1

    # Delete account requires DELETE confirmation AND valid password
    bad_del = client.request("DELETE", "/api/v1/account", headers=hdr, json={"confirmation": "nope"})
    assert bad_del.status_code == 422

    no_pw = client.request("DELETE", "/api/v1/account", headers=hdr, json={"confirmation": "DELETE"})
    assert no_pw.status_code == 401
    assert client.get("/api/v1/tasks", headers=hdr).json()["count"] == 1

    wrong_pw = client.request("DELETE", "/api/v1/account", headers=hdr, json={"confirmation": "DELETE", "password": "WrongPassword!"})
    assert wrong_pw.status_code == 401
    assert client.get("/api/v1/tasks", headers=hdr).json()["count"] == 1

    ok_del = client.request("DELETE", "/api/v1/account", headers=hdr, json={"confirmation": "DELETE", "password": "Password123!"})
    assert ok_del.status_code == 200
    assert client.get("/api/v1/tasks", headers=hdr).json()["count"] == 0


def test_invalid_or_alias_timezone_never_crashes_endpoints(client):
    user_id, hdr = _register_and_headers(client, "tz@example.com")
    store = get_store()
    # Simulate legacy DB row with non-IANA city alias "Asia/Bengaluru"
    store.update_profile(user_id, {"timezone": "Asia/Bengaluru"})

    assert client.get("/api/v1/me", headers=hdr).status_code == 200
    assert client.get("/api/v1/notifications", headers=hdr).status_code == 200
    assert client.get("/api/v1/schedule/daily", headers=hdr).status_code == 200
    assert client.get("/api/v1/reports/weekly", headers=hdr).status_code == 200

    # Updating profile normalizes "Asia/Bengaluru" -> "Asia/Kolkata"
    put_res = client.put("/api/v1/me", headers=hdr, json={"timezone": "Asia/Bengaluru"})
    assert put_res.status_code == 200
    assert put_res.json()["timezone"] == "Asia/Kolkata"


def test_new_app_themes_and_firebase_jwt_verification(client, monkeypatch):
    from datetime import datetime, timedelta, timezone
    import jwt
    from cryptography import x509
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import rsa
    from cryptography.x509.oid import NameOID
    from fastapi import HTTPException
    from app.core import auth as auth_mod
    from app.core.config import Settings

    _, hdr = _register_and_headers(client, "theme@example.com")
    for theme_id in ("light", "ocean-light", "sage-light", "rose-light", "dark", "forest-dark", "sunset-dark", "amoled"):
        r = client.put("/api/v1/me", headers=hdr, json={"theme": theme_id})
        assert r.status_code == 200
        assert r.json()["theme"] == theme_id

    # Verify Firebase RS256 token path with a generated self-signed x509 certificate
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    now = datetime.now(timezone.utc)
    subject = issuer = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "firebase-test")])
    cert = (
        x509.CertificateBuilder()
        .subject_name(subject)
        .issuer_name(issuer)
        .public_key(key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now - timedelta(minutes=1))
        .not_valid_after(now + timedelta(hours=1))
        .sign(key, hashes.SHA256())
    )
    pem = cert.public_bytes(serialization.Encoding.PEM).decode("utf-8")
    monkeypatch.setattr(auth_mod, "_get_firebase_certs", lambda force_refresh=False: {"test-kid": pem})

    token = jwt.encode(
        {
            "sub": "fb-uid-123",
            "email": "fb@example.com",
            "aud": "my-demo-proj",
            "iss": "https://securetoken.google.com/my-demo-proj",
            "iat": int(now.timestamp()),
            "exp": int((now + timedelta(hours=1)).timestamp()),
        },
        key,
        algorithm="RS256",
        headers={"kid": "test-kid"},
    )
    fb_settings = Settings(firebase_project_id="my-demo-proj")
    user = auth_mod.decode_token(token, fb_settings)
    assert user.user_id == "fb-uid-123"
    assert user.email == "fb@example.com"

    # Wrong project audience must be rejected with 401
    wrong_settings = Settings(firebase_project_id="other-proj")
    try:
        auth_mod.decode_token(token, wrong_settings)
        assert False, "Expected HTTPException for wrong audience"
    except HTTPException as exc:
        assert exc.status_code == 401

    # /auth/mode reports current configured mode
    mode_resp = client.get("/api/v1/auth/mode")
    assert mode_resp.status_code == 200
    assert "firebase_configured" in mode_resp.json()


def test_otp_forgot_password_login_and_cooldown(client, monkeypatch):
    from app.api.v1 import auth_profile as ap_mod

    captured: dict[str, str] = {}

    def fake_send(settings, to_email, otp):
        captured["email"] = to_email
        captured["otp"] = otp
        return True

    monkeypatch.setattr(ap_mod, "_send_otp_email", fake_send)

    # Register user
    _register_and_headers(client, "otpuser@gmail.com")

    # Unknown email -> 404
    assert client.post("/api/v1/auth/otp/request", json={"email": "missing@gmail.com"}).status_code == 404

    # Request OTP -> 200 with 120s cooldown
    r1 = client.post("/api/v1/auth/otp/request", json={"email": "otpuser@gmail.com"})
    assert r1.status_code == 200
    assert r1.json()["resend_after_seconds"] == 120
    assert r1.json()["email_configured"] is True
    assert len(captured["otp"]) == 6

    # Immediate resend blocked -> 429 (2-min cooldown)
    r2 = client.post("/api/v1/auth/otp/request", json={"email": "otpuser@gmail.com"})
    assert r2.status_code == 429

    # Wrong OTP -> 401
    wrong_otp = "000000" if captured["otp"] != "000000" else "999999"
    bad = client.post("/api/v1/auth/otp/verify", json={"email": "otpuser@gmail.com", "otp": wrong_otp})
    assert bad.status_code == 401

    # Correct OTP -> 200 and logs user in with access_token
    ok = client.post("/api/v1/auth/otp/verify", json={"email": "otpuser@gmail.com", "otp": captured["otp"]})
    assert ok.status_code == 200
    assert ok.json()["access_token"]
    assert ok.json()["user"]["email"] == "otpuser@gmail.com"


def test_tars_modify_delete_task_and_no_false_greeting(client):
    _, hdr = _register_and_headers(client, "tarsmod@example.com")
    today = date.today().isoformat()
    tomorrow = (date.today() + timedelta(days=1)).isoformat()

    created = client.post(
        "/api/v1/tasks",
        headers=hdr,
        json={
            "name": "mini project",
            "description": "build app",
            "category": "Projects",
            "daily_hours": 1.0,
            "start_date": today,
            "deadline": tomorrow,
            "priority": 3,
        },
    )
    assert created.status_code == 201

    # 1. Modify priority
    rp = client.post("/api/v1/chat/messages", headers=hdr, json={"message": "change my mini project priority to high"})
    assert rp.status_code == 200
    assert rp.json()["intent"] == "MODIFY_TASK"
    assert rp.json()["pending_confirmation"] is not None
    cp = client.post("/api/v1/chat/messages", headers=hdr, json={"message": "yes", "confirm_action": rp.json()["pending_confirmation"]})
    assert cp.status_code == 200
    assert client.get("/api/v1/tasks", headers=hdr).json()["items"][0]["priority"] == 4

    # 2. Update progress %
    rpr = client.post("/api/v1/chat/messages", headers=hdr, json={"message": "update mini project progress to 60%"})
    assert rpr.status_code == 200
    assert rpr.json()["intent"] == "MODIFY_TASK"
    client.post("/api/v1/chat/messages", headers=hdr, json={"message": "yes", "confirm_action": rpr.json()["pending_confirmation"]})
    assert client.get("/api/v1/tasks", headers=hdr).json()["items"][0]["progress_percent"] == 60

    # 3. Rename task
    rr = client.post("/api/v1/chat/messages", headers=hdr, json={"message": "rename mini project to final project"})
    assert rr.status_code == 200
    assert rr.json()["intent"] == "MODIFY_TASK"
    client.post("/api/v1/chat/messages", headers=hdr, json={"message": "yes", "confirm_action": rr.json()["pending_confirmation"]})
    assert client.get("/api/v1/tasks", headers=hdr).json()["items"][0]["name"] == "final project"

    # 4. Delete task
    rd = client.post("/api/v1/chat/messages", headers=hdr, json={"message": "delete final project"})
    assert rd.status_code == 200
    assert rd.json()["intent"] == "DELETE_TASK"
    client.post("/api/v1/chat/messages", headers=hdr, json={"message": "yes", "confirm_action": rd.json()["pending_confirmation"]})
    assert client.get("/api/v1/tasks", headers=hdr).json()["count"] == 0

    # 5. Unrelated / casual inputs MUST NOT falsely trigger GREETING or SHOW_DAILY_ROUTINE
    u1 = client.post("/api/v1/chat/messages", headers=hdr, json={"message": "tell me something random about penguins"})
    assert u1.status_code == 200
    assert u1.json()["intent"] != "GREETING"

    u2 = client.post("/api/v1/chat/messages", headers=hdr, json={"message": "i had pizza for dinner"})
    assert u2.status_code == 200
    assert u2.json()["intent"] not in ("GREETING", "SHOW_DAILY_ROUTINE")


def test_tars_add_task_structured_parser_and_multiday_schedule(client):
    _, hdr = _register_and_headers(client, "tarsparser@example.com")

    # 1. Exact user structured prompt with key:value syntax, low priority, DD-MM-YYYY dates, decimal hours
    r1 = client.post(
        "/api/v1/chat/messages",
        headers=hdr,
        json={"message": "add task name:sharna priority:low , start date:23-12-2026 end date:24-12-2026 , hours:1.5"},
    )
    assert r1.status_code == 200
    assert r1.json()["intent"] == "ADD_TASK"
    conf1 = r1.json()["pending_confirmation"]
    assert conf1 is not None
    c1 = client.post("/api/v1/chat/messages", headers=hdr, json={"message": "yes", "confirm_action": conf1})
    assert c1.status_code == 200

    # 2. Exact user dash-separated prompt with spaced DD - MM - YY dates and 2hr duration
    r2 = client.post(
        "/api/v1/chat/messages",
        headers=hdr,
        json={"message": "Add task - Study for CN LAB EXAM, Duration - 2hr, Priority - LOW, From 10 - 12 -26 to 1-1-2027"},
    )
    assert r2.status_code == 200
    assert r2.json()["intent"] == "ADD_TASK"
    conf2 = r2.json()["pending_confirmation"]
    assert conf2 is not None
    c2 = client.post("/api/v1/chat/messages", headers=hdr, json={"message": "yes", "confirm_action": conf2})
    assert c2.status_code == 200

    items = {t["name"]: t for t in client.get("/api/v1/tasks", headers=hdr).json()["items"]}
    assert "sharna" in items
    assert items["sharna"]["priority"] == 2
    assert items["sharna"]["daily_hours"] == 1.5
    assert items["sharna"]["start_date"] == "2026-12-23"
    assert items["sharna"]["deadline"] == "2026-12-24"

    assert "Study for CN LAB EXAM" in items
    assert items["Study for CN LAB EXAM"]["priority"] == 2
    assert items["Study for CN LAB EXAM"]["daily_hours"] == 2.0
    assert items["Study for CN LAB EXAM"]["start_date"] == "2026-12-10"
    assert items["Study for CN LAB EXAM"]["deadline"] == "2027-01-01"

    # 3. Multi-day free-hand schedule query (no 1-day limit)
    sched = client.post("/api/v1/chat/messages", headers=hdr, json={"message": "show my schedule for next 5 days"})
    assert sched.status_code == 200
    assert sched.json()["intent"] == "SHOW_TODAY_SCHEDULE"
    assert "5 days" in sched.json()["message"]["content"].lower() or "schedule" in sched.json()["message"]["content"].lower()


def test_automatic_task_timer_and_auto_completion(client):
    user_id, hdr = _register_and_headers(client, "autotimer@example.com")
    today = date.today().isoformat()

    created = client.post(
        "/api/v1/tasks",
        headers=hdr,
        json={
            "name": "Timer Task",
            "description": "Auto complete when timer finishes",
            "category": "Academics",
            "daily_hours": 0.5,  # 30 minutes
            "start_date": today,
            "deadline": today,
            "priority": 4,
        },
    )
    assert created.status_code == 201
    task_id = created.json()["task"]["id"]

    # Start timer
    started = client.post(f"/api/v1/tasks/{task_id}/actions", headers=hdr, json={"action": "start"})
    assert started.status_code == 200
    assert started.json()["task"]["timer_started_at"] is not None
    assert started.json()["task"]["status"] == "in_progress"

    # Pause timer and verify elapsed time is saved
    paused = client.post(f"/api/v1/tasks/{task_id}/actions", headers=hdr, json={"action": "pause"})
    assert paused.status_code == 200
    assert paused.json()["task"]["timer_started_at"] is None
    assert paused.json()["task"]["timer_elapsed_seconds"] >= 0

    # Restart timer, then backdate timer_started_at beyond estimated_minutes (30 min)
    client.post(f"/api/v1/tasks/{task_id}/actions", headers=hdr, json={"action": "start"})
    store = get_store()
    past_start = (datetime.now(timezone.utc) - timedelta(minutes=35)).isoformat()
    store.update_task(user_id, task_id, {"timer_started_at": past_start})

    # Reminder worker sweep should auto-complete the task even if UI is closed
    evaluate_user_reminders(store, user_id)
    detail = client.get(f"/api/v1/tasks/{task_id}", headers=hdr)
    assert detail.status_code == 200
    task_after = detail.json()["task"]
    assert task_after["status"] == "completed"
    assert task_after["progress_percent"] == 100
    assert task_after["remaining_minutes"] == 0
    assert task_after["timer_started_at"] is None


def test_weekly_report_prev_curr_next_and_insights(client):
    _, hdr = _register_and_headers(client, "weeklyaudit@example.com")
    today = date.today()
    monday = today - timedelta(days=today.weekday())
    prev_monday = monday - timedelta(days=7)
    next_monday = monday + timedelta(days=7)

    # Create one completed task in current week and one pending task in next week
    t1 = client.post(
        "/api/v1/tasks",
        headers=hdr,
        json={
            "name": "Completed Curr Week",
            "description": "Done",
            "category": "Academics",
            "daily_hours": 1.0,
            "start_date": monday.isoformat(),
            "deadline": (monday + timedelta(days=1)).isoformat(),
            "priority": 3,
        },
    )
    assert t1.status_code == 201
    client.post(f"/api/v1/tasks/{t1.json()['task']['id']}/actions", headers=hdr, json={"action": "complete"})

    t2 = client.post(
        "/api/v1/tasks",
        headers=hdr,
        json={
            "name": "Future Task",
            "description": "Next week",
            "category": "Projects",
            "daily_hours": 1.5,
            "start_date": next_monday.isoformat(),
            "deadline": (next_monday + timedelta(days=2)).isoformat(),
            "priority": 4,
        },
    )
    assert t2.status_code == 201

    r_prev = client.get(f"/api/v1/reports/weekly?week_start={prev_monday.isoformat()}", headers=hdr).json()
    r_curr = client.get(f"/api/v1/reports/weekly?week_start={monday.isoformat()}", headers=hdr).json()
    r_next = client.get(f"/api/v1/reports/weekly?week_start={next_monday.isoformat()}", headers=hdr).json()

    assert r_prev["week_start"] == prev_monday.isoformat()
    assert r_curr["week_start"] == monday.isoformat()
    assert r_next["week_start"] == next_monday.isoformat()

    assert r_prev["task_distribution"]["total"] == 0
    assert r_curr["kpis"]["tasks_completed"]["count"] == 1
    assert r_curr["kpis"]["goal_progress"]["percent"] == 100
    assert r_next["kpis"]["tasks_pending"]["count"] == 1
    assert len(r_curr["daily_completion"]) == 7
    assert len(r_curr["weekly_productivity_trend"]) == 4
    assert len(r_curr["top_productive_time_slots"]) == 3
    for insight in r_next["key_insights"]:
        assert "(0%)" not in insight


def test_web_push_vapid_subscription_dispatch_and_410_revoke(client, monkeypatch):
    from app.services import push_service

    user_id, hdr = _register_and_headers(client, "webpush@example.com")

    # 1. VAPID public key endpoint returns valid URL-safe base64 uncompressed P-256 key
    vk = client.get("/api/v1/notifications/vapid-public-key")
    assert vk.status_code == 200
    pub_key = vk.json()["public_key"]
    assert isinstance(pub_key, str) and len(pub_key) >= 80 and pub_key.startswith("B")

    # 2. Register push subscription and verify secrets are NOT leaked in list endpoint
    sub_res = client.post(
        "/api/v1/notifications/subscriptions",
        headers=hdr,
        json={
            "endpoint": "https://fcm.googleapis.com/fcm/send/test-device-1",
            "p256dh": "BNcRdreALRFXTkOOUHK1EtK2wtaz5Ry4YfYCA_0QTpQtUbVlUls0VJXg7A8u-Ts1XbjhazAkj7I99e8QcYP7DkM",
            "auth_secret": "tBHItJI5svbpez7KI4CCXg",
        },
    )
    assert sub_res.status_code == 201
    listed = client.get("/api/v1/notifications/subscriptions", headers=hdr)
    assert listed.status_code == 200
    assert listed.json()["count"] == 1
    assert "p256dh" not in listed.json()["items"][0]
    assert "auth_secret" not in listed.json()["items"][0]

    # 3. Mock pywebpush.webpush to verify real push payload delivery on POST /notifications/test
    sent_calls = []

    def fake_webpush(subscription_info, data, vapid_private_key, vapid_claims, **kwargs):
        sent_calls.append({"sub": subscription_info, "data": data, "claims": vapid_claims})

    monkeypatch.setattr(push_service, "webpush", fake_webpush)
    test_res = client.post("/api/v1/notifications/test", headers=hdr)
    assert test_res.status_code == 200
    assert test_res.json()["push_result"]["sent"] == 1
    assert len(sent_calls) == 1
    assert "AdaptiveLife Test Reminder" in sent_calls[0]["data"]

    # 4. Verify 410 Gone auto-revokes stale device subscription
    class FakeResp:
        status_code = 410

    def fake_gone(*args, **kwargs):
        raise push_service.WebPushException("Gone", response=FakeResp())

    monkeypatch.setattr(push_service, "webpush", fake_gone)
    gone_res = client.post("/api/v1/notifications/test", headers=hdr)
    assert gone_res.status_code == 200
    assert gone_res.json()["push_result"]["revoked"] == 1
    assert client.get("/api/v1/notifications/subscriptions", headers=hdr).json()["count"] == 0

    # 5. Verify notification type toggle blocks disabled reminder type & snooze flush delivers when due
    store = get_store()
    store.update_profile(
        user_id,
        {
            "notification_settings": {
                "enabled": True,
                "lead_minutes": 15,
                "snooze_minutes": 10,
                "sound": True,
                "vibration": True,
                "require_interaction": True,
                "quiet_start": "00:00",
                "quiet_end": "00:00",
                "urgent_during_quiet": True,
                "types": {"upcoming_task": False},
                "categories": {},
            }
        },
    )
    # Create a queued (snoozed) notification in the past -> evaluate_user_reminders promotes it to sent
    past_iso = (datetime.now(timezone.utc) - timedelta(minutes=2)).isoformat()
    q_notif = store.create_notification(
        user_id,
        {
            "type": "deadline_approaching",
            "title": "Snoozed Reminder Due",
            "body": "Time to check back in",
            "scheduled_for": past_iso,
            "dedupe_key": "snoozed-flush-test",
            "status": "queued",
        },
    )
    assert q_notif is not None
    evaluate_user_reminders(store, user_id)
    after = client.get("/api/v1/notifications?evaluate=false", headers=hdr).json()["items"]
    matched = [n for n in after if n["id"] == q_notif["id"]]
    assert matched and matched[0]["status"] == "sent"


def test_verified_otp_registration_and_recover_lockdown(client, monkeypatch):
    from app.api.v1 import auth_profile

    captured = {}

    def fake_send_email(settings, to_email, otp):
        captured["email"] = to_email
        captured["otp"] = otp
        return True

    monkeypatch.setattr(auth_profile, "_send_otp_email", fake_send_email)

    # 1. Invalid email format rejected
    bad_fmt = client.post(
        "/api/v1/auth/register/request-otp",
        json={"email": "not-an-email", "password": "Password123!", "full_name": "Bad"},
    )
    assert bad_fmt.status_code == 422

    # 2. Unverified /auth/recover is locked down (410 Gone)
    rec = client.post(
        "/api/v1/auth/recover",
        json={"email": "newverified@gmail.com", "new_password": "Password123!"},
    )
    assert rec.status_code == 410

    # 3. Valid email -> sends OTP, does NOT create account yet!
    req = client.post(
        "/api/v1/auth/register/request-otp",
        json={"email": "newverified@gmail.com", "password": "Password123!", "full_name": "Verified User"},
    )
    assert req.status_code == 200
    assert req.json()["email_configured"] is True
    assert captured["email"] == "newverified@gmail.com"

    # Login before verifying MUST fail!
    pre_login = client.post("/api/v1/auth/login", json={"email": "newverified@gmail.com", "password": "Password123!"})
    assert pre_login.status_code == 401

    # Wrong OTP MUST fail!
    wrong_otp = "000000" if captured["otp"] != "000000" else "999999"
    bad_v = client.post(
        "/api/v1/auth/register/verify-otp",
        json={"email": "newverified@gmail.com", "otp": wrong_otp, "password": "Password123!", "full_name": "Verified User"},
    )
    assert bad_v.status_code == 401

    # Correct OTP creates account & returns JWT!
    ok_v = client.post(
        "/api/v1/auth/register/verify-otp",
        json={"email": "newverified@gmail.com", "otp": captured["otp"], "password": "Password123!", "full_name": "Verified User"},
    )
    assert ok_v.status_code == 201
    assert ok_v.json()["access_token"]
    assert ok_v.json()["user"]["email"] == "newverified@gmail.com"


def test_brevo_otp_email_payload(monkeypatch):
    from app.api.v1 import auth_profile
    from app.core.config import Settings
    import httpx

    sent = {}

    class FakeResp:
        status_code = 201
        text = '{"messageId":"<demo>"}'

    def fake_post(url, headers=None, json=None, timeout=None):
        sent["url"] = url
        sent["headers"] = headers
        sent["json"] = json
        return FakeResp()

    monkeypatch.setattr(httpx, "post", fake_post)
    cfg = Settings(
        brevo_api_key="xkeysib-test-key",
        brevo_from_email="owner@gmail.com",
        brevo_from_name="AdaptiveLife",
    )
    assert auth_profile._is_email_delivery_configured(cfg) is True
    assert auth_profile._send_otp_email(cfg, "friend@gmail.com", "654321") is True
    assert sent["url"] == "https://api.brevo.com/v3/smtp/email"
    assert sent["headers"]["api-key"] == "xkeysib-test-key"
    assert sent["json"]["sender"] == {"name": "AdaptiveLife", "email": "owner@gmail.com"}
    assert sent["json"]["to"] == [{"email": "friend@gmail.com"}]
    assert "654321" in sent["json"]["htmlContent"]





