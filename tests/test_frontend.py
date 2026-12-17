import re

from fastapi.testclient import TestClient

from app.main import FRONTEND_DIR, app

web = TestClient(app)
SOURCE_DIR = FRONTEND_DIR.parent / "frontend-react" / "src"


def source_text() -> str:
    return "\n".join(p.read_text(encoding="utf-8") for p in sorted(SOURCE_DIR.rglob("*.js*")))


def test_frontend_is_served_at_app():
    r = web.get("/app/")
    assert r.status_code == 200 and r.headers["content-type"].startswith("text/html")
    assert "<title>Q-Helios" in r.text


def test_app_without_slash_redirects():
    r = web.get("/app", follow_redirects=False)
    assert r.status_code == 307 and r.headers["location"] == "/app/"


def test_root_points_to_frontend_and_docs():
    assert web.get("/").json() | {} == {"message": "Welcome to the Q-Helios API", "frontend": "/app/", "docs": "/docs"}


def test_a_browser_at_root_goes_to_the_app():
    r = web.get("/", headers={"accept": "text/html,application/xhtml+xml"}, follow_redirects=False)
    assert r.status_code == 307 and r.headers["location"] == "/app/"


def test_frontend_only_calls_real_endpoints():
    called = set(re.findall(r'(?:api|useApi)\(\s*[`"](/[a-z\-/]+)', source_text()))
    fixed = lambda p: "/".join(part for part in p.split("/") if part and not part.startswith("{"))
    routes = {fixed(p) for p in app.openapi()["paths"]}
    missing = {p for p in called if fixed(p) not in routes and not any(r.startswith(fixed(p)) for r in routes)}
    assert called and not missing, missing


def test_build_is_there_and_complete():
    html = (FRONTEND_DIR / "index.html").read_text(encoding="utf-8")
    assets = re.findall(r'(?:src|href)="/app/(assets/[^"]+)"', html)
    assert any(a.endswith(".js") for a in assets) and any(a.endswith(".css") for a in assets)
    for a in assets:
        assert (FRONTEND_DIR / a).is_file(), a
        assert web.get("/app/" + a).status_code == 200


def test_no_outside_scripts_or_fonts():
    html = (FRONTEND_DIR / "index.html").read_text(encoding="utf-8")
    assert not re.search(r'<(script|link)[^>]+(src|href)="https?://', html)
    assert not re.search(r'fetch\(\s*[`"]https?://', source_text())


def test_dev_proxy_passes_every_called_path_to_the_api():
    config = (FRONTEND_DIR.parent / "frontend-react" / "vite.config.js").read_text(encoding="utf-8")
    listed = set(re.findall(r'"(/[a-z\-.]+)"', config[config.index("const apiPaths"):config.index("export default")]))
    called = {"/" + p.strip("/").split("/")[0] for p in re.findall(r'(?:api|useApi)\(\s*[`"](/[a-z\-/]+)', source_text())}
    assert called and not called - listed, called - listed
