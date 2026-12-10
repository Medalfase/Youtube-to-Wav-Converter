import json
import time

import pytest
from fastapi.testclient import TestClient

from cueready.config import Settings
from cueready.server import create_app
from conftest import wait_for
from verify_audio import inspect


def make_client(tmp_path, local=True, **kw) -> TestClient:
    """local=True: the Mac's own browser (loopback, Host localhost) -> no token needed."""
    s = Settings(data_dir=tmp_path / "data", **kw)
    if local:
        return TestClient(create_app(s), base_url="http://localhost:8765", client=("127.0.0.1", 50000))
    return TestClient(create_app(s), base_url="http://my-mac.tail1234.ts.net", client=("127.0.0.1", 50000))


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
    # Tailscale Serve / reverse proxy: arrives from 127.0.0.1 but under another name -> token required.
    with make_client(tmp_path, local=False, token="s3cret-token-0123456789abcd") as c:
        assert c.get("/api/presets").status_code == 401
        assert c.get("/api/presets", headers={"Authorization": "Bearer wrong"}).status_code == 401
        assert c.get("/api/presets", headers={"Authorization": "Bearer s3cret-token-0123456789abcd"}).status_code == 200
        r = c.get("/?token=s3cret-token-0123456789abcd", follow_redirects=False)
        assert r.status_code == 303 and "cueready_token" in r.headers["set-cookie"]
        assert "HttpOnly" in r.headers["set-cookie"] and "SameSite=strict" in r.headers["set-cookie"]
        c.cookies.set("cueready_token", "s3cret-token-0123456789abcd")
        assert c.get("/api/presets").status_code == 200
        assert c.get("/api/ping").status_code == 200


def test_proxied_localhost_still_needs_token(tmp_path):
    """Even if a proxy rewrites Host to localhost, forwarding headers give it away."""
    with make_client(tmp_path) as c:
        assert c.get("/api/presets").status_code == 200                        # the Mac's own browser
        for h in ({"X-Forwarded-For": "100.101.102.103"}, {"Tailscale-User-Login": "x@y"}, {"Forwarded": "for=1.2.3.4"}):
            assert c.get("/api/presets", headers=h).status_code == 401, h


def test_lan_client_needs_token(tmp_path):
    with TestClient(create_app(Settings(data_dir=tmp_path / "d")), base_url="http://localhost:8765",
                    client=("192.168.1.20", 5000)) as c:
        assert c.get("/api/presets").status_code == 401


def test_token_is_generated_and_persisted(tmp_path):
    from cueready.server import load_or_create_token
    t1 = load_or_create_token(tmp_path)
    assert len(t1) >= 24 and load_or_create_token(tmp_path) == t1
    assert oct((tmp_path / "access-token").stat().st_mode & 0o777) == "0o600"


def test_host_and_origin_checks(client):
    assert client.get("/api/presets", headers={"Host": "evil.example"}).status_code == 421
    assert client.get("/api/presets", headers={"Host": "testserver"}).status_code == 421
    assert client.get("/api/presets", headers={"Host": "localhost:8765"}).status_code == 200
    body = {"url": "https://x.y/a.wav", "authorized": True}
    for origin in ("https://evil.example", "https://evil-funnel.tail1234.ts.net", "http://localhost:9999"):
        r = client.post("/api/jobs/url", headers={"Origin": origin, "Content-Type": "text/plain"}, json=body)
        assert r.status_code == 403, origin


def test_tailnet_and_shared_ranges_blocked():
    import ipaddress
    from cueready.retrieval import _is_public
    for ip in ("100.64.0.1", "100.101.102.103", "10.1.2.3", "192.168.0.5", "127.0.0.1", "169.254.169.254",
               "::1", "fd00::1", "::ffff:127.0.0.1", "0.0.0.0"):
        assert not _is_public(ipaddress.ip_address(ip)), ip
    assert _is_public(ipaddress.ip_address("93.184.216.34"))


def test_connected_peer_is_checked(tmp_path, media_server, monkeypatch):
    """DNS rebinding: check_url passes, but the actual connection lands on 127.0.0.1."""
    from cueready import retrieval
    monkeypatch.setattr(retrieval, "check_url", lambda url, allow_private=False: url)
    with pytest.raises(retrieval.RetrievalError, match="private network"):
        retrieval.fetch_direct(f"{media_server}/float.wav", tmp_path, 10**8, lambda *a: None, lambda: False,
                               allow_private=False)


def test_preview_is_atomic(client, media):
    job = wait_for(client, upload(client, media["wav16"], preset="standard_wav",
                                  options={"format": "aiff", "sample_rate": 44100, "bit_depth": "16"})["id"])
    r = client.get(f"/api/jobs/{job['id']}/preview")
    assert r.status_code == 200 and r.headers["content-type"] == "audio/mp4"
    files = {p.name for p in client.app.state.manager.get(job["id"]).dir.iterdir()}
    assert "preview.m4a" in files and "preview.partial.m4a" not in files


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
