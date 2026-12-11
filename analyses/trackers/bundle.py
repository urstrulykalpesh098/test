"""Make single-file copies of credit.py, policy.py, auctions.py, canada.py, vixterm.py (common.py inlined)
and flows.py for the Desk Ledger's method/*_script docs.

Since 10 Dec 2026 every copy also carries the nightly-mirror fallback (mirror_fallback.py): when
the script's primary host is blocked from the close run (proxy 403), it writes the GitHub nightly
job's reading of the same sources (analyses/output/hub/mirror/<name>_desk.json) instead of nothing.

  python bundle.py OUTDIR   -> OUTDIR/credit.py, policy.py, auctions.py, canada.py, vixterm.py, flows.py
"""
import re, sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
IMPORT = re.compile(r"try:\n    from common import [^\n]+\nexcept ImportError:[^\n]*\n    from \.common import [^\n]+\n")


PROBES = {"credit.py": "https://fred.stlouisfed.org/", "policy.py": "https://capitol.texas.gov/",
          "auctions.py": "https://www.treasurydirect.gov/", "canada.py": "https://www.bankofcanada.ca/",
          "vixterm.py": "https://cdn.cboe.com/", "flows.py": "https://publicreporting.cftc.gov/"}
MAIN = re.compile(r'\nif __name__ == "__main__":\n    main\(\)\s*$')


def with_fallback(name, src):
    fb = (HERE / "mirror_fallback.py").read_text().split('"""', 2)[2].strip() + "\n"
    key = name[:-3]
    tail = (f'\n# --- nightly-mirror fallback (mirror_fallback.py, 10 Dec 2026) ---\n{fb}# --- end fallback ---\n\n'
            f'if __name__ == "__main__":\n    if not mirror_fallback("{key}", "{PROBES[name]}"):\n        main()\n')
    out, n = MAIN.subn(tail, src)
    assert n == 1, f"__main__ block not found in {name}"
    return out


def bundle(name):
    if name == "flows.py":
        return with_fallback(name, (HERE.parent / "flows" / "flows.py").read_text())
    common = (HERE / "common.py").read_text().split('"""', 2)[2].strip() + "\n"
    src = (HERE / name).read_text()
    out, n = IMPORT.subn("# --- inlined from common.py ---\n" + common + "# --- end common.py ---\n", src)
    assert n == 1, f"import block not found in {name}"
    return with_fallback(name, out)


if __name__ == "__main__":
    d = Path(sys.argv[1]); d.mkdir(parents=True, exist_ok=True)
    for f in ("credit.py", "policy.py", "auctions.py", "canada.py", "vixterm.py", "flows.py"): (d / f).write_text(bundle(f))
