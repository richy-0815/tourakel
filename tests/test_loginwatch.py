"""Anmeldungen -> Telegram (0.31.1): Login-Seite immer, Apps/Cookie nur einmal je 6 h, abschaltbar."""
import pytest

import loginwatch


@pytest.fixture
def sent(monkeypatch):
    out = []
    monkeypatch.setattr(loginwatch, "_send", lambda subj, body: out.append((subj, body)))
    monkeypatch.setattr(loginwatch, "_seen", {})
    monkeypatch.setenv("LOGIN_NOTIFY", "1")
    return out


def test_login_and_failed(sent):
    loginwatch.login("richy", "tourakel", "1.2.3.4")
    loginwatch.login("mallory", "tourakel", "6.6.6.6", ok=False)
    assert sent[0][0] == "🔑 Anmeldung bei Tourakel" and sent[1][0].startswith("⚠️ Fehlgeschlagene Anmeldung")
    for word in ("richy", "mallory", "1.2.3.4", "6.6.6.6"):      # Telegram: weder Name noch IP
        assert word not in str(sent)


def test_app_once_per_6h_and_after_login_no_double(sent, monkeypatch):
    loginwatch.app_seen("olaf", "tourakel", "1.1.1.1", "okhttp/5.5")
    loginwatch.app_seen("olaf", "tourakel", "1.1.1.1", "okhttp/5.5")
    loginwatch.app_seen("olaf", "tourakel", "1.1.1.1", "Tourakel Navi/4 CFNetwork/3826 Darwin/25")
    assert [s for s, _ in sent] == ["📱 Tourakel Navi Android genutzt – Tourakel", "📱 Tourakel Navi iPad/iPhone genutzt – Tourakel"]
    sent.clear()
    loginwatch.login("richy", "tourakel", "1.2.3.4")
    loginwatch.app_seen("richy", "tourakel", "1.2.3.4", "browser")     # gleiche Sitzung direkt danach: still
    assert len(sent) == 1
    monkeypatch.setattr(loginwatch.time, "time", lambda: 10 ** 10)
    loginwatch.app_seen("richy", "tourakel", "1.2.3.4", "browser")     # Tage spaeter wieder da
    assert sent[-1][0].startswith("👀 Wieder da") and "richy" not in str(sent)


def test_off(sent, monkeypatch):
    monkeypatch.setenv("LOGIN_NOTIFY", "0")
    loginwatch.login("richy", "tourakel", "1.2.3.4")
    loginwatch.app_seen("richy", "tourakel", "1.2.3.4", "okhttp")
    assert sent == []


def test_mail_mit_namen_ins_eigene_postfach(sent, monkeypatch):
    mails = []
    monkeypatch.setattr(loginwatch, "_mail", lambda subj, body: mails.append((subj, body)))
    loginwatch.login("olaf", "tourakel", "1.2.3.4")
    assert mails == [] and len(sent) == 1                          # ohne LOGIN_MAIL_TO keine Mail
    monkeypatch.setenv("LOGIN_MAIL_TO", "admin@app.internal")
    loginwatch.login("olaf", "tourakel", "1.2.3.4")
    loginwatch.login("mal\r\nBcc: x", "tourakel", "6.6.6.6", ok=False)
    loginwatch.app_seen("gina", "ride", "1.1.1.1", "okhttp/5")
    assert mails[0][0] == "🔑 Anmeldung bei Tourakel: olaf" and "Browser" in mails[0][1]
    assert mails[1][0].endswith(": mal Bcc: x") and mails[2][0].endswith("RideAnalyzer: gina")
    assert "1.2.3.4" not in str(mails)
    for word in ("olaf", "gina", "Bcc"):                           # Telegram bleibt namenlos
        assert word not in str(sent)
    monkeypatch.setenv("LOGIN_NOTIFY", "0")                        # Mail laeuft auch ohne Telegram
    sent.clear()
    loginwatch.login("olaf", "tourakel", "1.2.3.4")
    assert sent == [] and len(mails) == 4


def test_mail_traegt_kopfzeile_fuer_den_filter(monkeypatch):
    import threading
    fertig, mails = threading.Event(), []
    monkeypatch.setenv("LOGIN_MAIL_TO", "admin@app.internal")
    monkeypatch.setattr(loginwatch.mailer, "send", lambda *a, **kw: (mails.append((a, kw)), fertig.set()))
    loginwatch._mail("Betreff", "Text")
    assert fertig.wait(5)
    assert mails == [(("admin@app.internal", "Betreff", "Text"), {"headers": {"X-Analyzer-Log": "login"}})]
