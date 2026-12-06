"""Build the static frontend for Vercel (or any static host).

    python -m tools.build_web https://your-backend.onrender.com

Writes web/index.html: the live page with the sample call embedded and every API call
pointed at the given backend. The backend must allow this site's origin (ALLOWED_ORIGINS).
"""

import sys
from pathlib import Path

from src.serve import SAMPLE, render_page

ROOT = Path(__file__).resolve().parents[1]


def main(argv=None) -> int:
    args = sys.argv[1:] if argv is None else argv
    if len(args) != 1 or not args[0].startswith(("http://", "https://")):
        print("usage: python -m tools.build_web https://backend.example.com", file=sys.stderr)
        return 2
    sample = [line for line in SAMPLE.read_text(encoding="utf-8").splitlines() if line.strip()]
    out = ROOT / "web" / "index.html"
    out.parent.mkdir(exist_ok=True)
    out.write_text(render_page(sample, args[0]), encoding="utf-8")
    print(f"wrote {out.relative_to(ROOT)} -> API {args[0].rstrip('/')}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
