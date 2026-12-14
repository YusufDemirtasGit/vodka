"""Read-only, overlapping VODKA activity report. Uses GitHub CLI, no AI calls."""
from datetime import datetime, timedelta, timezone
from pathlib import Path
import os

from vodka import OWNER, UP, URL, api, clean, number, open_prs, queue


def search(query):
    for page in range(1, 11):
        data = api(f"search/issues?q=repo:{UP}+{query}&sort=updated&order=desc&per_page=100&page={page}")
        if data["incomplete_results"] or data["total_count"] > 1000:
            raise RuntimeError("Search incomplete. Review GitHub manually.")
        yield from data["items"]
        if len(data["items"]) < 100:
            break


def feedback(n, since):
    for path, anchor in (("issues/{}/comments", "issuecomment-"),
                         ("pulls/{}/comments", "discussion_r"),
                         ("pulls/{}/reviews", "pullrequestreview-")):
        page = 1
        while True:
            batch = api(f"repos/{UP}/{path.format(n)}?per_page=100&page={page}")
            for item in batch:
                stamp = item.get("updated_at") or item.get("submitted_at") or ""
                author = (item.get("user") or {}).get("login", "unknown")
                if stamp >= since and author.casefold() != OWNER.casefold():
                    yield f'{stamp} {clean(author)} {item.get("state", "comment")} {URL}/pull/{n}#{anchor}{int(item["id"])}'
            if len(batch) < 100:
                break
            page += 1


def report():
    now = datetime.now(timezone.utc)
    since = (now - timedelta(hours=12)).strftime("%Y-%m-%dT%H:%M:%SZ")
    print("VODKA activity since", since, "(12h overlap window)")
    prs = list(open_prs())
    for p in search(f"is:pr+author:{OWNER}+updated:%3E%3D{since}"):
        n = number(p)
        print(f'{URL}/pull/{n} {p["state"]} {clean(p["title"])}')
        for line in sorted(feedback(n, since)):
            print("  ", line)
    issues = sorted(search(f"is:issue+is:open+created:%3E%3D{since}"), key=number, reverse=True)
    queue(issues, prs)
    if not issues:
        print("No new open issues.")


if __name__ == "__main__":
    from contextlib import redirect_stdout
    from io import StringIO

    buffer = StringIO()
    with redirect_stdout(buffer):
        report()
    result = buffer.getvalue()
    if "GITHUB_STEP_SUMMARY" in os.environ:
        # Keep issue titles as literal text, away from workflow commands and Markdown.
        with Path(os.environ["GITHUB_STEP_SUMMARY"]).open("a", encoding="utf-8") as f:
            f.write("### VODKA activity\n\n")
            for line in result.splitlines():
                f.write("    " + line + "\n")
    else:
        print(result, end="")
