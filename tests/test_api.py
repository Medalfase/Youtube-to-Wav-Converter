import json
import time

import pytest
from fastapi.testclient import TestClient

from cueready.config import Settings
from cueready.server import create_app
from conftest import wait_for
from verify_audio import inspect


def make_client(tmp_path, **kw) -> TestClient:
    s = Settings(data_dir=tmp_path / "data", **kw)
    return TestClient(create_app(s))


@pytest.fixture
def client(tmp_path):
    with make_client(tmp_path, allow_private_urls=True) as c:
        yield c


def upload(client, path, preset="qlab", options=None):
    params = {"filename": path.name, "preset": preset}
    if options:
        params["options"] = json.dumps(options)
    r = client.post("/api/jobs/upload", params=params, content=path.read_bytes())
    assert r.status_code == 200, r.text
    return r.json()["jobs"][0]


def test_upload_qlab_end_to_end(client, media, tmp_path):
    job = upload(client, media["mp3cover"])
    done = wait_for(client, job["id"])
    assert done["status"] == "done", done
    assert done["filename"] == "Band - Song.wav"
    assert done["output"]["sample_rate"] == 48000 and done["output"]["bit_depth"] == "24"
    assert done["output"]["channels"] == 2
    assert done["artwork_url"]
    assert client.get(done["artwork_url"]).headers["content-type"] == "image/jpeg"
    r = client.get(done["download_url"])
    assert r.status_code == 200
    assert "Band%20-%20Song.wav" in r.headers["content-disposition"]
    out = tmp_path / "dl.wav"
    out.write_bytes(r.content)
    i = inspect(out)
    assert (i["sample_rate"], i["bits"], i["channels"], i["encoding"]) == (48000, 24, 2, "pcm")
    # Preview supports range requests (needed by Safari).
    pr = client.get(f"/api/jobs/{job['id']}/audio", headers={"Range": "bytes=0-99"})
    assert pr.status_code == 206 and len(pr.content) == 100


def test_url_direct_file(client, media_server, tmp_path):
    r = client.post("/api/jobs/url", json={"url": f"{media_server}/float.wav", "preset": "protools", "authorized": True})
    assert r.status_code == 200, r.text
    done = wait_for(client, r.json()["jobs"][0]["id"])
    assert done["status"] == "done", done
    assert done["output"]["sample_rate"] == 48000 and done["output"]["bit_depth"] == "24"


def test_url_batch(client, media_server):
    urls = [f"{media_server}/clip.mp4", f"{media_server}/a440_96k.flac"]
    r = client.post("/api/jobs/url", json={"urls": urls, "preset": "mp3_320", "authorized": True})
    jobs = r.json()["jobs"]
    assert len(jobs) == 2
    for j in jobs:
        d = wait_for(client, j["id"])
        assert d["status"] == "done" and d["output"]["codec"] == "mp3"


def test_url_web_page_is_rejected_and_generic_extractor_is_off(client, media_server):
    r = client.post("/api/jobs/url", json={"url": f"{media_server}/page.html", "preset": "qlab", "authorized": True})
    done = wait_for(client, r.json()["jobs"][0]["id"])
    assert done["status"] == "error"
    assert "web page, not a media file" in done["error"]


def test_authorization_is_required(client, media_server):
    r = client.post("/api/jobs/url", json={"url": f"{media_server}/float.wav", "preset": "qlab"})
    assert r.status_code == 422 and "permission" in r.json()["error"]


@pytest.mark.parametrize("url, service", [
    ("https://open.spotify.com/track/4cOdK2wGLETKBW3PvgPWqT", "Spotify"),
    ("https://music.apple.com/us/album/x/123", "Apple Music"),
    ("https://listen.tidal.com/track/1", "TIDAL"),
])
def test_drm_services_refused(client, url, service, monkeypatch):
    from cueready import retrieval
    monkeypatch.setattr(retrieval, "spotify_metadata", lambda u: {"title": "X"})
    r = client.post("/api/jobs/url", json={"url": url, "preset": "qlab", "authorized": True})
    assert r.status_code == 422
    body = r.json()
    assert "DRM" in body["error"] and body["service"] == service


def test_private_addresses_blocked_by_default(tmp_path, media_server):
    with make_client(tmp_path) as c:
        for url in (f"{media_server}/float.wav", "http://169.254.169.254/latest/meta-data/", "http://10.0.0.1/x.wav",
                    "file:///etc/passwd", "ftp://example.com/a.wav", "http://user:pw@example.com/a.wav"):
            r = c.post("/api/jobs/url", json={"url": url, "preset": "qlab", "authorized": True})
            assert r.status_code == 422, url


def test_bad_options_rejected(client, media):
    r = client.post("/api/jobs/upload", params={"filename": "a.wav", "options": json.dumps({"format": "flac", "bit_depth": "32f"})},
                    content=media["wav16"].read_bytes())
    assert r.status_code == 422 and "cannot store" in r.json()["error"]
    r = client.post("/api/jobs/upload", params={"filename": "a.wav", "options": "not json"}, content=b"x")
    assert r.status_code == 422


def test_upload_size_limit(tmp_path, media):
    with make_client(tmp_path, max_upload_bytes=1000) as c:
        r = c.post("/api/jobs/upload", params={"filename": "a.wav", "preset": "qlab"}, content=media["wav16"].read_bytes())
        assert r.status_code == 413
        assert not list((tmp_path / "data" / "jobs").iterdir())   # partial upload removed


def test_bad_upload_reports_error(client, media):
    for key in ("text", "hls"):
        job = upload(client, media[key])
        done = wait_for(client, job["id"])
        assert done["status"] == "error", done


def test_reconvert_without_reupload(client, media):
    first = wait_for(client, upload(client, media["wav16"])["id"])
    r = client.post(f"/api/jobs/{first['id']}/reconvert", json={"preset": "standard_wav"})
    second = wait_for(client, r.json()["jobs"][0]["id"])
    assert second["status"] == "done"
    assert second["output"]["sample_rate"] == 44100 and second["output"]["bit_depth"] == "16"
    assert second["filename"] == "CueReady Lab - Test Tone.wav"


def test_delete_and_unknown_ids(client, media):
    job = wait_for(client, upload(client, media["wav16"])["id"])
    assert client.delete(f"/api/jobs/{job['id']}").status_code == 200
    assert client.get(f"/api/jobs/{job['id']}").status_code == 404
    assert client.get("/api/jobs/../../etc/passwd").status_code == 404
    assert client.get("/api/jobs/" + "z" * 32).status_code == 404


def test_cleanup_ttl(tmp_path, media):
    with make_client(tmp_path, ttl_seconds=1) as c:
        job = wait_for(c, upload(c, media["wav16"])["id"])
        mgr = c.app.state.manager
        assert mgr.cleanup(now=time.time() + 5) == 1
        assert c.get(f"/api/jobs/{job['id']}").status_code == 404
        assert not list((tmp_path / "data" / "jobs").iterdir())


def test_token_auth(tmp_path):
    with make_client(tmp_path, token="s3cret-token") as c:
        assert c.get("/api/presets").status_code == 401
        assert c.get("/api/presets", headers={"Authorization": "Bearer wrong"}).status_code == 401
        assert c.get("/api/presets", headers={"Authorization": "Bearer s3cret-token"}).status_code == 200
        r = c.get("/?token=s3cret-token", follow_redirects=False)
        assert r.status_code == 303 and "cueready_token" in r.headers["set-cookie"]
        assert "HttpOnly" in r.headers["set-cookie"] and "SameSite=strict" in r.headers["set-cookie"]
        c.cookies.set("cueready_token", "s3cret-token")
        assert c.get("/api/presets").status_code == 200
        assert c.get("/api/ping").status_code == 200


def test_host_and_origin_checks(client):
    assert client.get("/api/presets", headers={"Host": "evil.example"}).status_code == 421
    assert client.get("/api/presets", headers={"Host": "localhost:8765"}).status_code == 200
    assert client.get("/api/presets", headers={"Host": "my-mac.tail1234.ts.net"}).status_code == 200
    r = client.post("/api/jobs/url", headers={"Origin": "https://evil.example"},
                    json={"url": "https://x.y/a.wav", "authorized": True})
    assert r.status_code == 403


def test_security_headers_and_static(client):
    r = client.get("/")
    assert r.status_code == 200
    assert "default-src 'self'" in r.headers["content-security-policy"]
    assert r.headers["x-content-type-options"] == "nosniff"
    assert client.get("/sw.js").status_code == 200
    assert client.get("/manifest.webmanifest").status_code == 200


def test_health(client):
    h = client.get("/api/health").json()
    assert h["ffmpeg"]["available"] and h["yt_dlp"]
