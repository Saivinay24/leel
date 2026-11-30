"""The window pages declare an inline icon, so browsers never request /favicon.ico
(which 404s and shows as a console error on every load)."""
from pathlib import Path

UI = Path(__file__).resolve().parents[1] / "leel" / "voice" / "ui"


def test_pages_declare_inline_icon():
    for page in ("index.html", "phone.html"):
        head = (UI / page).read_text().split("</head>")[0]
        assert 'rel="icon"' in head and "data:image/svg+xml" in head, page
