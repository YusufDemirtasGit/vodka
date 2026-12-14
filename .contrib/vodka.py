"""Fork-only VODKA contributor commands. No remote writes."""
import argparse
from collections import defaultdict
import json
import re
import shutil
import subprocess
import sys
from pathlib import Path

UP = "skuza-oss/vodka"
OWNER = "YusufDemirtasGit"
URL = f"https://github.com/{UP}"
ROOT = Path(__file__).resolve().parents[1]


def output(*args, cwd=None):
    return subprocess.check_output(args, cwd=cwd or ROOT, text=True, encoding="utf-8").strip()


def api(path):
    return json.loads(output("gh", "api", "--hostname", "github.com", path))


def open_prs():
    page = 1
    while True:
        batch = api(f"repos/{UP}/pulls?state=open&per_page=100&page={page}")
        yield from batch
        if len(batch) < 100:
            break
        page += 1


def number(item):
    return int(item.get("number") or item["issue_number"])


def clean(text):
    return " ".join("".join(c if c.isprintable() else " " for c in text).split())


def references(issue, prs):
    n = number(issue)
    pattern = re.compile(rf"(?:#|{re.escape(URL)}/issues/){n}\b")
    return [number(p) for p in prs if pattern.search(p["title"] + " " + (p.get("body") or ""))]


def classify(issue, prs):
    if issue.get("state") != "open" or "pull_request" in issue:
        return "closed or PR"
    refs = references(issue, prs)
    if refs:
        return "check PR " + ", ".join(f"#{n}" for n in refs)
    if issue.get("assignees"):
        return "assigned"
    body = issue.get("body") or ""
    repro = re.search(r"^### How to make it happen again\s*(.*?)(?=^### |\Z)", body, re.M | re.S)
    if not repro or repro[1].strip().lower() in ("", "n/a", "none", "_no response_"):
        return "needs triage"
    if re.search(r"crash|hang|freez|lighting|fps|texture|flicker|artifact|shadow|dlss|framegen", issue["title"], re.I):
        return "hardware review"
    return "review repro"


def queue(issues, prs):
    print("Your open PRs")
    for p in prs:
        if p["user"]["login"].lower() == OWNER.lower():
            print(f'{URL}/pull/{number(p)}  {clean(p["title"])}')
    groups = defaultdict(list)
    for i in issues:
        if i.get("state") == "open" and "pull_request" not in i:
            # One repeated Git error or exact non-generic title is a review hint.
            text = i["title"] + "\n" + (i.get("body") or "")
            error = re.search(r"error: Entry '[^'\n]+' not uptodate", text, re.I)
            key = clean(error[0] if error else i["title"]).casefold()
            if len(key) >= 20:
                groups[key].append(number(i))
    for ids in groups.values():
        if len(ids) > 1:
            print("Possible duplicates:", ", ".join(f"#{n}" for n in ids))
    print("Recent issues (PR links are hints, not a duplicate check)")
    for i in issues:
        if i.get("state") == "open" and "pull_request" not in i:
            print(f'{URL}/issues/{number(i)}  [{classify(i, prs)}] {clean(i["title"])}')


def start(n, path, issue, prs):
    if number(issue) != n or issue.get("state") != "open" or "pull_request" in issue:
        raise SystemExit("Expected the requested open issue.")
    if references(issue, prs) or issue.get("assignees"):
        raise SystemExit("Review ownership before starting: " + classify(issue, prs))
    if path.exists():
        raise SystemExit("Destination already exists.")
    # Use the fetched commit directly. Never branch off the tools or fork main branch.
    subprocess.run(["git", "fetch", "--no-tags", URL + ".git", "refs/heads/main"], cwd=ROOT, check=True)
    base = output("git", "rev-parse", "FETCH_HEAD")
    subprocess.run(["git", "worktree", "add", "-b", f"fix/issue-{n}", str(path), base],
                   cwd=ROOT, check=True)
    print(f"{path} based on {base}")


def plan(files, path=ROOT):
    jobs = []
    windows = sys.platform == "win32"
    linux = sys.platform.startswith("linux")
    def add(label, args, folder="."):
        jobs.append((label, args, folder))

    if any(f.startswith("linux/") for f in files):
        add("Linux wrapper", ["bash", "linux/tests/launcher.sh"] if linux else [])
        cmd = [sys.executable, "-B", "-m", "unittest", "discover", "-s", "linux/tests"]
        if shutil.which("xvfb-run"):
            cmd = ["xvfb-run", "-a"] + cmd
        add("Linux desktop", cmd if linux else [])
        if any(f.endswith(".sh") for f in files):
            scripts = sorted(p.relative_to(path).as_posix()
                             for pattern in ("linux/*.sh", "linux/tests/*.sh") for p in path.glob(pattern))
            for script in scripts:
                add("Syntax " + script, ["bash", "-n", script])
            add("ShellCheck", ["shellcheck", "-x", *scripts])
    runtime = any(f.startswith(("crates/", "apps/", ".cargo/", "third-party/", "shaders/"))
                  or f in ("Cargo.lock", "Cargo.toml", "rust-toolchain.toml") for f in files)
    if runtime and linux:
        packages = ["larp-core", "larp-formats", "larp-pipeline", "larp-deflate", "larp-opus"]
        args = [arg for p in packages for arg in ("-p", p)]
        add("Linux Rust libraries", ["cargo", "test", "--locked", "--lib", *args])
    for scope, needed in (("Runtime", runtime), ("Launcher", any(f.startswith("launcher/") for f in files))):
        if needed:
            add("Windows " + scope, ["powershell", "-NoProfile", "-File", "scripts/check.ps1",
                                     "-Scope", scope] if windows else [])
    if any(f.startswith(("scripts/", ".github/")) for f in files):
        add("Script tests", [sys.executable, "-B", "-m", "unittest", "discover", "-s", "scripts/tests"])
        add("Issue logs", ["node", "--test", "scripts/tests/issue-logs.test.mjs"])
    return jobs


def check(path, base):
    def git(*args):
        return output("git", *args, cwd=path)
    if Path(git("rev-parse", "--show-toplevel")).resolve() != path:
        raise SystemExit("Pass a worktree root.")
    if git("ls-files", "--others", "--exclude-standard"):
        raise SystemExit("Stage intended new files first. Untracked files would escape review.")
    base_sha = git("rev-parse", "--verify", "--end-of-options", base + "^{commit}")
    commit = git("merge-base", base_sha, "HEAD")
    files = set(git("diff", "--name-only", commit, "--").splitlines())
    if not files or any(f.startswith(".contrib/") or f == ".github/workflows/vodka-activity.yml" for f in files):
        raise SystemExit("Empty diff or fork tooling in the contribution.")
    git("diff", "--check", commit, "--")
    print("Diff against", commit, *sorted(files), sep="\n", flush=True)
    jobs = plan(files, path)
    failed, skipped = [], []
    for label, args, folder in jobs:
        if not args or not shutil.which(args[0]):
            skipped.append(label)
            continue
        print("Running", label, flush=True)
        if subprocess.run(args, cwd=path / folder).returncode:
            failed.append(label)
    print("Failed:", failed, "Unavailable:", skipped)
    if not jobs:
        print("No matching automated suite. Review manually.")
    return 1 if failed else 2 if skipped or not jobs else 0


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    scan = commands.add_parser("queue")
    scan.add_argument("--snapshot", type=Path, help="Local JSON containing issues and prs arrays")
    begin = commands.add_parser("start")
    begin.add_argument("issue", type=int)
    begin.add_argument("path", type=Path)
    test = commands.add_parser("check")
    test.add_argument("path", type=Path)
    test.add_argument("--base", required=True)
    commands.add_parser("reviews")
    args = parser.parse_args()
    if args.command == "queue":
        if args.snapshot:
            data = json.loads(args.snapshot.read_text(encoding="utf-8"))
            queue(data["issues"], data["prs"])
        else:
            data = api(f"search/issues?q=repo:{UP}+is:issue+is:open&sort=created&order=desc&per_page=30")
            if data["incomplete_results"]:
                raise SystemExit("Incomplete GitHub search, retry later.")
            queue(data["items"], list(open_prs()))
    elif args.command == "reviews":
        print(output("gh", "pr", "list", "--repo", UP, "--author", OWNER, "--state", "open",
                     "--json", "number,title,url,reviewDecision,mergeable,statusCheckRollup,updatedAt"))
    elif args.command == "start":
        start(args.issue, args.path.resolve(), api(f"repos/{UP}/issues/{args.issue}"), list(open_prs()))
    else:
        return check(args.path.resolve(), args.base)


if __name__ == "__main__":
    sys.exit(main())
