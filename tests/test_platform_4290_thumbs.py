"""Platform 4.29.0: 과제 썸네일 — 직접 올린 그림이 모두에게 같은 모양으로 보이고, 누가 바꿨는지 남는다 (ADR 049). 그림은 모두 합성이다."""
from __future__ import annotations

import io

from PIL import Image

from core.project_thumbs import LARGE, SMALL

from .test_platform_4290_changes import K, KIM, L, LEAD, P, PARK, client, last, new_room, ok, rows  # noqa: F401 (client 는 fixture)


def picture(size=(1200, 900), color=(20, 120, 130), fmt="PNG", mode="RGB", **save) -> bytes:
    buf = io.BytesIO()
    Image.new(mode, size, color).save(buf, fmt, **save)
    return buf.getvalue()


def upload(client, pid, h=K, raw: bytes | None = None, name="결과물.png"):
    return client.post(f"/api/projects/{pid}/thumb", headers=h, files={"file": (name, picture() if raw is None else raw)})


def listed(client, pid, h=L) -> dict:
    return next(p for p in ok(client.get("/api/projects", headers=h)) if p["project_id"] == pid)


def image(client, pid, sha, h=L, size="l") -> Image.Image:
    res = client.get(f"/api/projects/{pid}/thumb/{sha}", headers=h, params={"size": size})
    assert res.status_code == 200, res.text
    return Image.open(io.BytesIO(res.content))


# ================================================================ 1. 한 번 올리면 모두에게 같은 그림
def test_one_upload_is_the_same_picture_for_everyone(client):
    pid = new_room(client)
    assert listed(client, pid)["thumb"] is None
    thumb = ok(upload(client, pid))["thumb"]
    assert thumb["by"] == "김연구" and thumb["at"]
    for h in (L, K, P):  # 팀장 · 올린 사람 · 다른 팀원
        assert listed(client, pid, h)["thumb"] == thumb
    res = client.get(f"/api/projects/{pid}/thumb/{thumb['sha']}", headers=P)
    assert res.headers["content-type"] == "image/webp" and "immutable" in res.headers["cache-control"]
    assert image(client, pid, thumb["sha"]).size == (LARGE, LARGE)
    assert image(client, pid, thumb["sha"], size="s").size == (SMALL, SMALL)


def test_picture_is_redrawn_square_white_and_without_photo_details(client):
    pid = new_room(client)
    exif = Image.Exif()
    exif[0x010F], exif[0x0112] = "SECRET-CAMERA", 6  # 제조사 · 세로로 찍은 사진
    photo = Image.new("RGB", (1000, 600), "white")
    photo.paste("red", (0, 0, 1000, 100))  # 저장된 위쪽 = 화면에서는 오른쪽
    buf = io.BytesIO()
    photo.save(buf, "JPEG", exif=exif, quality=95)
    sha = ok(upload(client, pid, raw=buf.getvalue(), name="사진.jpg"))["thumb"]["sha"]
    out = image(client, pid, sha)
    assert out.size == (600, 600) and not out.getexif() and "exif" not in out.info  # 원본보다 키우지 않는다
    r, g, b = out.convert("RGB").getpixel((580, 300))
    assert r > 200 and g < 80 and b < 80
    assert not any(b"SECRET-CAMERA" in f.read_bytes() for f in client.engine.settings.workspace_dir.rglob("*.webp"))
    clear = ok(upload(client, pid, raw=picture((300, 300), (0, 0, 0, 0), mode="RGBA")))["thumb"]["sha"]
    assert min(image(client, pid, clear).convert("RGB").getpixel((150, 150))) > 250  # 투명한 곳은 흰색


# ================================================================ 2. 누가 · 언제 · 어떤 그림에서 어떤 그림으로
def test_every_change_keeps_who_and_both_pictures(client):
    pid = new_room(client)
    first = ok(upload(client, pid))["thumb"]["sha"]
    again = ok(upload(client, pid, h=P))["thumb"]  # 같은 그림을 또 올리면 바뀐 것이 없다
    assert again["sha"] == first and again["by"] == "김연구"
    second = ok(upload(client, pid, h=P, raw=picture(color=(200, 90, 30))))["thumb"]["sha"]
    assert ok(client.post(f"/api/projects/{pid}/thumb/use", headers=L, json={"sha": first}))["thumb"]["by"] == "한지호"
    assert ok(client.post(f"/api/projects/{pid}/thumb/use", headers=K, json={"sha": ""}))["thumb"] is None
    assert listed(client, pid)["thumb"] is None

    seen = [(r["actor"]["email"], r["verb"], r["changes"][0]["kind"], r["changes"][0]["before"], r["changes"][0]["after"])
            for r in rows(client, project_id=pid) if r["entity"] == "thumb"]
    assert seen == [(KIM, "기본 그림으로 되돌림", "image", first, ""), (LEAD, "이전 그림으로 바꿈", "image", second, first),
                    (PARK, "올림", "image", first, second), (KIM, "올림", "image", "", first)]
    info = ok(client.get(f"/api/projects/{pid}/thumb", headers=K))
    assert info["thumb"] is None and info["can_edit"]
    assert [(p["sha"], p["by"]) for p in info["past"]] == [(first, "한지호"), (second, "박설계")]
    assert image(client, pid, second).size == (LARGE, LARGE)  # 이력의 예전 그림도 계속 보인다


# ================================================================ 3. 권한 · 잘못된 파일
def test_who_may_change_and_who_may_see(client):
    pid = new_room(client)
    sha = ok(upload(client, pid))["thumb"]["sha"]
    ok(client.put("/api/admin/permissions", headers=L, json={"member": {"edit_project_plans": False}}))
    assert not ok(client.get(f"/api/projects/{pid}/thumb", headers=P))["can_edit"]
    res = upload(client, pid, h=P, raw=picture(color=(1, 2, 3)))
    assert res.status_code == 403 and "담당자" in res.json()["detail"]
    assert client.post(f"/api/projects/{pid}/thumb/use", headers=P, json={"sha": ""}).status_code == 403
    ok(upload(client, pid, raw=picture(color=(4, 5, 6))))  # 만든 사람은 자기 과제의 그림을 바꿀 수 있다
    ok(client.put(f"/api/projects/{pid}/pm", headers=L, json={"pm_email": PARK}))
    ok(upload(client, pid, h=P, raw=picture(color=(7, 8, 9))))  # 담당자도

    client.engine.ops.set_project_private(pid, True)
    assert client.get(f"/api/projects/{pid}/thumb/{sha}", headers=P).status_code == 403
    assert image(client, pid, sha).size == (LARGE, LARGE)
    assert last(client, "thumb")["actor"]["email"] == PARK


def test_wrong_files_are_refused_with_a_plain_reason(client):
    pid = new_room(client)
    for raw, words in ((b"", "읽을 수 없습니다"), (b"<svg xmlns='http://www.w3.org/2000/svg'/>", "읽을 수 없습니다"),
                       (picture()[:200], "읽을 수 없습니다"), (picture(fmt="GIF"), "읽을 수 없습니다"),
                       (picture((40, 400)), "너무 작습니다"), (picture((9000, 6000), 0, mode="1"), "너무 큽니다")):
        res = upload(client, pid, raw=raw)
        assert res.status_code == 400 and words in res.json()["detail"], res.text
    assert upload(client, pid, raw=b"\0" * (8 * 1024 * 1024 + 1)).status_code == 413
    assert upload(client, "no-such-project").status_code == 404
    for sha in ("0" * 32, "..%2F..%2Fsecret", "x" * 32):
        assert client.get(f"/api/projects/{pid}/thumb/{sha}", headers=K).status_code == 404
    assert client.post(f"/api/projects/{pid}/thumb/use", headers=K, json={"sha": "../../blackboard"}).status_code == 404
    assert listed(client, pid)["thumb"] is None and not [r for r in rows(client) if r["entity"] == "thumb"]
    assert not list(client.engine.settings.workspace_dir.rglob("*.part"))
