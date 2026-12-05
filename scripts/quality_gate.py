#!/usr/bin/env python3
"""Quality gate: unit tests, broken-link crawl and Lighthouse floors.

  python3 scripts/quality_gate.py                 # tests + links on a local copy
  python3 scripts/quality_gate.py --lighthouse    # also Lighthouse on the local copy
  python3 scripts/quality_gate.py --lighthouse --base https://projetkc.com

Needs Node and npx (linkinator and lighthouse are fetched on first use) and,
for --lighthouse, an installed Chrome.
"""
import argparse, functools, http.server, json, pathlib, subprocess, sys, tempfile, threading

ROOT = pathlib.Path(__file__).resolve().parent.parent
PAGES = ["/", "/hydro-jetting/", "/camera-inspection/", "/drain-cleaning/"]
FLOORS = {"performance": 0.70, "accessibility": 0.95, "best-practices": 0.90, "seo": 0.95}
# Speed measured on a busy laptop swings widely, so it warns instead of failing.
# Confirm real speed at https://pagespeed.web.dev/ .
ADVISORY = {"performance"}
# Facebook answers crawlers with HTTP 400; fonts hosts are preconnect hints.
SKIP = ["fonts\\.googleapis", "fonts\\.gstatic", "facebook\\.com", "^mailto:", "^tel:", "^sms:"]


class Quiet(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *args):
        pass


class Server(http.server.ThreadingHTTPServer):
    daemon_threads = True
    request_queue_size = 128

    def handle_error(self, request, client_address):
        pass


def run(cmd, **kw):
    return subprocess.run(cmd, cwd=ROOT, **kw)


def tests():
    ok = run("node --test tests/*.test.cjs", shell=True).returncode == 0
    for folder in ("scripts", "tests"):
        ok &= run([sys.executable, "-m", "unittest", "discover", "-s", folder, "-p", "test_*.py"]).returncode == 0
    return ok


def links(base):
    cmd = ["npx", "--yes", "linkinator@6", base + "/", "--recurse", "--concurrency", "8",
           "--timeout", "30000", "--format", "json"]
    for pattern in SKIP:
        cmd += ["--skip", pattern]
    out = run(cmd, capture_output=True, text=True, timeout=600).stdout
    data = json.loads(out[out.index("{"):])
    broken, unsure = [], []
    for link in data["links"]:
        if link["state"] != "BROKEN":
            continue
        ours = link["url"].startswith((base, "https://projetkc.com"))
        # Another site timing out or refusing a crawler is not a broken page here.
        (broken if ours or link.get("status") in (404, 410) else unsure).append(link)
    print(f"links checked: {len(data['links'])}, broken: {len(broken)}, could not verify: {len(unsure)}")
    for label, group in (("BROKEN", broken), ("check by hand", unsure)):
        for link in group:
            print(" ", label, link.get("status"), link["url"], "<-", link.get("parent"))
    return not broken


def lighthouse(base):
    ok = True
    with tempfile.TemporaryDirectory() as tmp:
        for i, page in enumerate(PAGES):
            report = pathlib.Path(tmp, f"{i}.json")
            run(["npx", "--yes", "lighthouse@12", base + page, "--quiet", "--output=json",
                 f"--output-path={report}", "--chrome-flags=--headless=new"], capture_output=True, timeout=300)
            if not report.exists():
                print(f"{page:22} Lighthouse did not produce a report; run it again")
                ok = False
                continue
            data = json.loads(report.read_text())
            scores = {k: data["categories"][k]["score"] for k in FLOORS}
            low = [k for k, floor in FLOORS.items() if (scores[k] or 0) < floor]
            print(f"{page:22} " + "  ".join(f"{k}={round((v or 0) * 100)}" for k, v in scores.items())
                  + (f"  BELOW FLOOR: {', '.join(low)}" if low else ""))
            ok &= not set(low) - ADVISORY
    return ok


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--base", help="check a deployed origin instead of a local copy")
    ap.add_argument("--lighthouse", action="store_true")
    ap.add_argument("--skip-tests", action="store_true")
    ap.add_argument("--skip-links", action="store_true")
    args = ap.parse_args()
    results = {}
    if not args.skip_tests:
        results["tests"] = tests()
    server = None
    base = (args.base or "").rstrip("/")
    if not base:
        server = Server(("127.0.0.1", 0), functools.partial(Quiet, directory=str(ROOT)))
        threading.Thread(target=server.serve_forever, daemon=True).start()
        base = f"http://127.0.0.1:{server.server_address[1]}"
    if not args.skip_links:
        results["links"] = links(base)
    if args.lighthouse:
        results["lighthouse"] = lighthouse(base)
    if server:
        server.shutdown()
    print("  ".join(f"{k}: {'PASS' if v else 'FAIL'}" for k, v in results.items()))
    return 0 if all(results.values()) else 1


if __name__ == "__main__":
    sys.exit(main())
