"""Password recovery, capture mailbox, concurrency, session invalidation, and rate limit tests."""

from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from urllib.parse import parse_qs, urlparse

from app.api.routes import auth as auth_routes
from app.models.db import PasswordResetToken


def _clear_rate_limits():
    with auth_routes._RESET_RATE_LOCK:
        auth_routes._RESET_RATE_BUCKETS.clear()
        auth_routes._RESET_COOLDOWN_UNTIL.clear()


def _register(client, email: str, password: str = "InitialPassword123!"):
    res = client.post(
        "/api/v1/auth/register",
        json={"email": email, "full_name": "Test User", "password": password},
    )
    assert res.status_code == 201
    return res.json()["access_token"]


def test_password_recovery_full_journey_and_session_invalidation(client_for, workspace):
    _clear_rate_limits()
    db_url = f"sqlite:///{workspace / 'recovery.db'}"
    client = client_for(
        database_url=db_url,
        mail_mode="capture",
        frontend_origin="http://127.0.0.1:3000",
        password_reset_cooldown_seconds=0,
    )

    alice_token = _register(client, "alice@example.com", "AliceOldPass123!")
    bob_token = _register(client, "bob@example.com", "BobPass123!")

    # Unknown and known emails return the exact same public response
    r_unknown = client.post(
        "/api/v1/auth/forgot-password", json={"email": "unknown@example.com"}
    )
    r_known = client.post(
        "/api/v1/auth/forgot-password", json={"email": "alice@example.com"}
    )
    assert r_unknown.status_code == 200
    assert r_known.status_code == 200
    assert r_unknown.json() == r_known.json()
    assert "token" not in r_known.text.lower() or "reset link" in r_known.text.lower()

    # Only Alice received an email in the capture mailbox
    captured = client.app.state.mail.captured
    assert len(captured) == 1
    assert captured[0].to_email == "alice@example.com"
    assert captured[0].reset_url.startswith("http://127.0.0.1:3000/reset-password?token=")

    raw_token = parse_qs(urlparse(captured[0].reset_url).query)["token"][0]

    # Requesting reset does NOT invalidate current password or existing session
    assert (
        client.get(
            "/api/v1/auth/me", headers={"Authorization": f"Bearer {alice_token}"}
        ).status_code
        == 200
    )

    # Second reset request creates another token (both invalidated once reset completes)
    client.post("/api/v1/auth/forgot-password", json={"email": "alice@example.com"})
    second_raw = parse_qs(urlparse(captured[1].reset_url).query)["token"][0]

    # Reset password with first token
    reset_res = client.post(
        "/api/v1/auth/reset-password",
        json={"token": raw_token, "new_password": "AliceNewPass456!"},
    )
    assert reset_res.status_code == 200
    assert (
        reset_res.json()["message"]
        == "Password updated. Sign in with your new password."
    )

    # Reusing first token or using outstanding second token fails
    assert (
        client.post(
            "/api/v1/auth/reset-password",
            json={"token": raw_token, "new_password": "AnotherPass789!"},
        ).status_code
        == 400
    )
    assert (
        client.post(
            "/api/v1/auth/reset-password",
            json={"token": second_raw, "new_password": "AnotherPass789!"},
        ).status_code
        == 400
    )

    # Old password fails, new password works
    assert (
        client.post(
            "/api/v1/auth/login",
            json={"email": "alice@example.com", "password": "AliceOldPass123!"},
        ).status_code
        == 401
    )
    new_login = client.post(
        "/api/v1/auth/login",
        json={"email": "alice@example.com", "password": "AliceNewPass456!"},
    )
    assert new_login.status_code == 200

    # Alice's old JWT session is rejected, Bob's session and password remain intact
    assert (
        client.get(
            "/api/v1/auth/me", headers={"Authorization": f"Bearer {alice_token}"}
        ).status_code
        == 401
    )
    assert (
        client.get(
            "/api/v1/auth/me", headers={"Authorization": f"Bearer {bob_token}"}
        ).status_code
        == 200
    )


def test_expired_invalid_concurrent_rate_limit_and_disabled_mail(
    client_for, workspace, caplog
):
    _clear_rate_limits()
    db_url = f"sqlite:///{workspace / 'recovery_edge.db'}"
    client = client_for(
        database_url=db_url,
        mail_mode="capture",
        password_reset_rate_limit_max=2,
        password_reset_cooldown_seconds=0,
    )
    _register(client, "edge@example.com", "EdgePass123!")

    # Invalid token rejected
    assert (
        client.post(
            "/api/v1/auth/reset-password",
            json={"token": "nonexistent-token-1234567890", "new_password": "NewEdgePass123!"},
        ).status_code
        == 400
    )

    # Issue token and test concurrent reset: at most one succeeds
    client.post("/api/v1/auth/forgot-password", json={"email": "edge@example.com"})
    raw_token = parse_qs(
        urlparse(client.app.state.mail.captured[-1].reset_url).query
    )["token"][0]

    def submit(_):
        return client.post(
            "/api/v1/auth/reset-password",
            json={"token": raw_token, "new_password": "ConcurrentPass123!"},
        ).status_code

    with ThreadPoolExecutor(max_workers=2) as pool:
        codes = list(pool.map(submit, range(2)))
    assert sorted(codes) == [200, 400]

    # Issue another token, expire it in DB, and verify 400
    client.post("/api/v1/auth/forgot-password", json={"email": "edge@example.com"})
    exp_token = parse_qs(
        urlparse(client.app.state.mail.captured[-1].reset_url).query
    )["token"][0]
    with client.app.state.db_session_factory() as db:
        row = db.query(PasswordResetToken).filter(PasswordResetToken.used_at.is_(None)).first()
        row.expires_at = datetime.now(UTC) - timedelta(minutes=5)
        db.commit()
    assert (
        client.post(
            "/api/v1/auth/reset-password",
            json={"token": exp_token, "new_password": "ExpiredPass123!"},
        ).status_code
        == 400
    )

    # Rate limit triggers on 3rd request for same email
    limited = client.post(
        "/api/v1/auth/forgot-password", json={"email": "edge@example.com"}
    )
    assert limited.status_code == 429

    # Disabled mail returns 503 outage and logs admin error without revealing account existence
    _clear_rate_limits()
    disabled_client = client_for(database_url=db_url, mail_mode="disabled")
    with caplog.at_level("ERROR", logger="bugdna.mail"):
        res_reg = disabled_client.post(
            "/api/v1/auth/forgot-password", json={"email": "edge@example.com"}
        )
        res_unreg = disabled_client.post(
            "/api/v1/auth/forgot-password", json={"email": "nobody@example.com"}
        )
    assert res_reg.status_code == 503
    assert res_unreg.status_code == 503
    assert res_reg.json() == res_unreg.json()
    assert "unconfigured" in caplog.text.lower()


def test_forgot_password_enforces_server_cooldown(client_for, workspace):
    _clear_rate_limits()
    db_url = f"sqlite:///{workspace / 'cooldown.db'}"
    client = client_for(
        database_url=db_url,
        mail_mode="capture",
        password_reset_cooldown_seconds=60,
    )
    _register(client, "cool@example.com", "CoolPass123!")
    first = client.post("/api/v1/auth/forgot-password", json={"email": "cool@example.com"})
    assert first.status_code == 200
    assert first.json()["cooldown_seconds"] == 60

    second = client.post("/api/v1/auth/forgot-password", json={"email": "cool@example.com"})
    assert second.status_code == 429
    assert int(second.headers["retry-after"]) >= 1


def test_smtp_transport_delivers_working_reset_link_via_local_smtp_server(
    client_for, workspace
):
    import email as email_pkg
    import re
    import socketserver
    import threading

    _clear_rate_limits()
    received_messages: list[bytes] = []

    class _SMTPHandler(socketserver.StreamRequestHandler):
        def handle(self):
            self.wfile.write(b"220 localhost ESMTP\r\n")
            in_data = False
            buf = bytearray()
            while True:
                line = self.rfile.readline()
                if not line:
                    break
                if in_data:
                    if line in (b".\r\n", b".\n"):
                        in_data = False
                        received_messages.append(bytes(buf))
                        buf.clear()
                        self.wfile.write(b"250 2.0.0 Ok\r\n")
                    else:
                        buf.extend(line)
                    continue
                upper = line.decode("utf-8", errors="replace").strip().upper()
                if upper.startswith(("EHLO", "HELO")):
                    self.wfile.write(b"250 localhost\r\n")
                elif upper.startswith(("MAIL FROM", "RCPT TO")):
                    self.wfile.write(b"250 Ok\r\n")
                elif upper == "DATA":
                    in_data = True
                    self.wfile.write(b"354 End data with <CR><LF>.<CR><LF>\r\n")
                elif upper == "QUIT":
                    self.wfile.write(b"221 Bye\r\n")
                    break
                else:
                    self.wfile.write(b"250 Ok\r\n")

    class _Server(socketserver.ThreadingTCPServer):
        allow_reuse_address = True

    server = _Server(("127.0.0.1", 0), _SMTPHandler)
    port = server.server_address[1]
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()

    try:
        db_url = f"sqlite:///{workspace / 'smtp_test.db'}"
        client = client_for(
            database_url=db_url,
            mail_mode="smtp",
            smtp_host="127.0.0.1",
            smtp_port=port,
            smtp_use_tls=False,
            smtp_from_email="noreply@bugdna.local",
            frontend_origin="http://127.0.0.1:3000",
        )
        _register(client, "smtpuser@example.com", "OldSmtpPass123!")

        res = client.post(
            "/api/v1/auth/forgot-password", json={"email": "smtpuser@example.com"}
        )
        assert res.status_code == 200
        assert len(received_messages) == 1

        parsed_msg = email_pkg.message_from_bytes(received_messages[0])
        assert parsed_msg["To"] == "smtpuser@example.com"
        assert parsed_msg["From"] == "noreply@bugdna.local"
        raw_payload = parsed_msg.get_payload(decode=True)
        assert isinstance(raw_payload, bytes)
        body = raw_payload.decode("utf-8")
        match = re.search(r"http://127\.0\.0\.1:3000/reset-password\?token=\S+", body)
        assert match is not None
        reset_url = match.group(0)
        token = parse_qs(urlparse(reset_url).query)["token"][0]

        # Complete password reset with the token from SMTP email
        upd = client.post(
            "/api/v1/auth/reset-password",
            json={"token": token, "new_password": "NewSmtpPass456!"},
        )
        assert upd.status_code == 200

        # New password works; token cannot be reused
        assert (
            client.post(
                "/api/v1/auth/login",
                json={"email": "smtpuser@example.com", "password": "NewSmtpPass456!"},
            ).status_code
            == 200
        )
        assert (
            client.post(
                "/api/v1/auth/reset-password",
                json={"token": token, "new_password": "ReusedPass789!"},
            ).status_code
            == 400
        )
    finally:
        server.shutdown()
        server.server_close()
