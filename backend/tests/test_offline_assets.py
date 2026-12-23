"""Check the renderer source and local fonts for offline operation."""
from __future__ import annotations

import re
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

import backend.server as server

ROOT = Path(__file__).resolve().parents[2]
FRONTEND = ROOT / "renderer"

# Directories under renderer/ that are never served to the browser.
_UNSERVED_DIRS = {"tests", "__pycache__", "fixture", "node_modules", "dist"}

# Vendored third-party bundles may embed homepage URLs in comments/banners;
# they are audited via THIRD_PARTY_NOTICES.md instead of this scan.
_VENDOR_DIRS = {"vendor"}

# Anchor links allowed to leave the app (opened in the system browser by
# desktop/main.cjs isAllowedExternalUrl).
_ALLOWED_ANCHOR_PREFIX = "https://github.com/TheAquaEssence/AquaEssence"

_URL_RE = re.compile(r"https?://[^\s\"'<>()]+")
_TAG_URL_RE = re.compile(
    r"<(?P<tag>[a-zA-Z][a-zA-Z0-9-]*)[^>]*?(?:src|href)\s*=\s*[\"'](?P<url>https?://[^\"']+)[\"']"
)


@pytest.fixture
def client():
    return TestClient(server.app)


def _served_files(suffixes: tuple[str, ...]) -> list[Path]:
    files = []
    for path in [FRONTEND / "index.html", *(FRONTEND / "src").rglob("*")]:
        if ".test." in path.name or not path.is_file() or path.suffix.lower() not in suffixes:
            continue
        parts = set(path.relative_to(FRONTEND).parts)
        if parts & _UNSERVED_DIRS:
            continue
        files.append(path)
    return files


def _is_vendored(path: Path) -> bool:
    return bool(set(path.relative_to(FRONTEND).parts) & _VENDOR_DIRS)


def test_html_loads_no_remote_resources():
    for path in _served_files((".html", ".htm")):
        text = path.read_text(encoding="utf-8")
        for match in _TAG_URL_RE.finditer(text):
            tag, url = match.group("tag").lower(), match.group("url")
            assert tag == "a" and url.startswith(_ALLOWED_ANCHOR_PREFIX), (
                f"{path.relative_to(ROOT)} loads a remote resource at runtime: "
                f"<{tag} ... {url}>"
            )


def test_first_party_css_and_js_have_no_remote_urls():
    for path in _served_files((".css", ".ts", ".tsx")):
        if _is_vendored(path):
            continue
        text = path.read_text(encoding="utf-8")
        urls = [
            url for url in _URL_RE.findall(text)
            if url != "http://127.0.0.1" and not url.startswith(_ALLOWED_ANCHOR_PREFIX)
        ]
        assert not urls, (
            f"{path.relative_to(ROOT)} references remote URLs: {urls}"
        )


def test_vendored_offline_assets_exist():
    required = [
        FRONTEND / "public" / "vendor" / "fonts" / "inter" / "LICENSE",
        FRONTEND / "public" / "vendor" / "fonts" / "jetbrains-mono" / "LICENSE",
        FRONTEND / "public" / "vendor" / "fonts" / "inter" / "inter-latin-wght-normal.woff2",
        FRONTEND / "public" / "vendor" / "fonts" / "jetbrains-mono" / "jetbrains-mono-latin-400-normal.woff2",
    ]
    missing = [str(path.relative_to(ROOT)) for path in required if not path.is_file()]
    assert not missing, f"Missing vendored offline assets: {missing}"


def test_offline_font_declarations_match_shipped_files(client):
    fonts = FRONTEND / "public" / "vendor" / "fonts"
    css = "\n".join(path.read_text(encoding="utf-8") for path in (FRONTEND / "src").rglob("*.css"))
    declared = {FRONTEND / "public" / name.lstrip("/") for name in re.findall(r"""url\(['"]?([^'")]+\.woff2)""", css)}
    assert len(declared) == 2 and declared <= set(fonts.rglob("*.woff2"))
    for path in declared:
        response = client.get("/" + path.relative_to(FRONTEND / "public").as_posix())
        assert response.status_code == 200
        assert response.headers["content-type"].startswith("font/woff2")
        assert response.content == path.read_bytes()
