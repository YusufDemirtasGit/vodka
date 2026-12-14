import io
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

import vodka as v


class Pipeline(unittest.TestCase):
    def setUp(self):
        self.issue = dict(number=12, title="Example", state="open", body=None)
        self.pr = dict(issue_number=50, title="Fix", body="Fixes #12", user=dict(login=v.OWNER))

    def test_links(self):
        for link in ("#12", v.URL + "/issues/12"):
            self.assertEqual(v.references(self.issue, [dict(self.pr, body=link)]), [50])
        self.assertEqual(v.references(self.issue, [dict(self.pr, body="#123")]), [])

    def test_queue(self):
        issues = [dict(self.issue, number=n, body="error: Entry 'shader' not uptodate") for n in (12, 13)]
        with redirect_stdout(io.StringIO()) as out:
            v.queue(issues, [self.pr])
        self.assertIn("Possible duplicates: #12, #13", out.getvalue())
        self.assertIn("check PR #50", out.getvalue())
        self.assertIn("/pull/50", out.getvalue())

    def test_guardrails(self):
        with patch.object(v.subprocess, "run") as run:
            for changes, prs in [({"state": "closed"}, []), ({"assignees": ["dev"]}, []),
                                 ({"pull_request": {}}, []), ({}, [self.pr])]:
                with self.assertRaises(SystemExit):
                    v.start(12, Path("new"), dict(self.issue, **changes), prs)
            run.assert_not_called()

    def test_pagination(self):
        with patch.object(v, "api", side_effect=[[self.pr] * 100, [self.pr]]):
            self.assertEqual(len(list(v.open_prs())), 101)

    def test_routing(self):
        with patch.object(v.sys, "platform", "linux"):
            jobs = dict((label, args) for label, args, _ in v.plan({"crates/larp-core/src/logging.rs"}))
            self.assertIn("larp-core", jobs["Linux Rust libraries"])
            self.assertEqual(jobs["Windows Runtime"], [])
            self.assertNotIn("Windows Launcher", jobs)

    def test_worktree_and_check(self):
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp).resolve() / "repo"
            dest = repo.parent / "issue"
            def git(*args):
                return v.output("git", *args, cwd=repo)
            repo.mkdir()
            git("init", "-q", "-b", "main")
            git("-c", "user.name=Test", "-c", "user.email=test@example.com",
                "commit", "-q", "--allow-empty", "-m", "base")
            git("switch", "-q", "-c", "tools")
            git("-c", "user.name=Test", "-c", "user.email=test@example.com",
                "commit", "-q", "--allow-empty", "-m", "tools")
            with patch.object(v, "ROOT", repo), patch.object(v, "URL", str(repo.parent / "upstream")):
                git("clone", "-q", "--bare", ".", "../upstream.git")
                v.start(12, dest, self.issue, [])
                self.assertEqual(v.output("git", "rev-parse", "HEAD", cwd=dest), git("rev-parse", "main"))
                (dest / "README.md").write_text("Example\n")
                with self.assertRaises(SystemExit):
                    v.check(dest, "main")
                v.output("git", "add", "README.md", cwd=dest)
                self.assertEqual(v.check(dest, "main"), 2)
                for code, result in [(0, 0), (1, 1)]:
                    with patch.object(v, "plan", return_value=[("fixture", [v.sys.executable, "-c",
                                                                          f"exit({code})"], ".")]):
                        self.assertEqual(v.check(dest, "main"), result)


class Scan(unittest.TestCase):
    def test_activity(self):
        import scan
        comments = [dict(id=11, user=dict(login="reviewer"), updated_at="2026-01-02T00:00:00Z"),
                    dict(id=12, user=dict(login=v.OWNER), updated_at="2026-01-02T00:00:01Z"),
                    dict(id=13, user=None, updated_at="2025-01-01T00:00:00Z")]
        review = dict(id=14, user=dict(login="maintainer"), submitted_at="2026-01-03T00:00:00Z",
                      state="CHANGES_REQUESTED")
        with patch.object(scan, "api", side_effect=[comments, [], [review]]):
            lines = list(scan.feedback(42, "2026-01-01T00:00:00Z"))
        self.assertEqual(len(lines), 2)
        self.assertIn("issuecomment-11", lines[0])
        self.assertIn("CHANGES_REQUESTED", lines[1])

    def test_partial_search(self):
        import scan
        with patch.object(scan, "api", return_value={"incomplete_results": True}):
            with self.assertRaises(RuntimeError):
                list(scan.search("is:issue"))
