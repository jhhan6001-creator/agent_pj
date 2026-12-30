from io import BytesIO

from scripts import deploy_production, doctor


def test_dashboard_diagnostic_reads_past_long_head(monkeypatch):
    markup = (b"<head>" + b" " * 6300 + b'</head><body><div id="root"></div></body>')

    class Response(BytesIO):
        status = 200

    monkeypatch.setattr(doctor.urllib.request, "urlopen", lambda *args, **kwargs: Response(markup))
    url = "http://127.0.0.1:8000/"
    _, preview = doctor.Doctor._http_status(url)
    status, dashboard = doctor.Doctor._http_status(url, max_bytes=64 * 1024)
    assert 'id="root"' not in preview
    assert status == 200 and 'id="root"' in dashboard


def test_deploy_waits_for_the_target_commit_at_the_same_version(monkeypatch):
    target = "a" * 40
    health = {"status": "ok", "env": "prod", "version": "4.70.0"}
    replies = iter([{**health, "build": "b" * 40}, {**health, "build": target}])
    waits = []
    monkeypatch.setattr(deploy_production, "read_health", lambda _: next(replies))
    monkeypatch.setattr(deploy_production.time, "sleep", waits.append)

    deploy_production.await_version(8000, "4.70.0", target)

    assert waits == [3]
