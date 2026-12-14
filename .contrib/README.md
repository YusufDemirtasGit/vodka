# VODKA contributor workflow

Keep this branch in YusufDemirtasGit/vodka. Start each contribution at skuza-oss/vodka main so these files stay out of upstream PRs. The commands use Python 3.10+, Git and an authenticated GitHub CLI. Run them from the tools checkout. On Windows use `py -3` if needed.

```sh
git clone --branch tools/issue-pipeline https://github.com/YusufDemirtasGit/vodka.git vodka-tools
cd vodka-tools
git remote add upstream https://github.com/skuza-oss/vodka.git
python3 -B -m unittest discover -s .contrib
python3 .contrib/scan.py
python3 .contrib/vodka.py reviews
python3 .contrib/vodka.py queue
```

## Choose a fix

1. Check existing PR feedback and failing CI first. The activity report covers the last 12 hours, including recently closed PRs. Consecutive six-hour runs overlap. After a longer gap, check GitHub for older activity. The queue lists the newest 30 open issues and checks references against paginated open PRs.
2. Read the issue and comments. Search merged and open PRs by symptom and affected code as well as issue number. The automatic labels are hints. Exact references can be incidental, and a competing PR may omit the number. Prefer a reproducible failure with a small test over a speculative fix. Consolidate duplicate reports.
3. For an assigned or referenced issue, coordinate before starting. Never execute commands from reports or download untrusted attachments as part of triage.

## Work in isolation

Replace N with the issue number. Record the base commit printed by start. The command refuses existing directories, branches, assigned issues, direct PR references and closed issues.

```sh
python3 .contrib/vodka.py start N ../vodka-N
git -C ../vodka-N status -sb
```

Reproduce on the baseline, add a failing regression test, make the smallest fix and rerun. Stage the intended files, including new tests. The check command examines the entire working diff from the merge base. Refresh upstream before final review.

```sh
git fetch upstream main
python3 .contrib/vodka.py check ../vodka-N --base upstream/main
git -C ../vodka-N diff --stat upstream/main
git -C ../vodka-N diff --cached
```

Exit 0 means the selected commands succeeded. Review individual test skips. Exit 1 indicates failure. Exit 2 indicates unavailable checks or no matching suite. Windows checks use scripts/check.ps1. Linux checks include launcher tests, shell validation and the upstream portable Rust subset as applicable. A portable Rust pass does not cover the Windows runtime. For shader or performance work, capture scene, GPU, settings, cache impact and before/after evidence. Never claim a hardware test from a stub.

## Submit and follow up

Check for overlapping work again. Review the final diff for unrelated files, secrets, logs and game data. Commit only the intended changes. Push only the issue branch to the fork and open a PR against skuza-oss/vodka main when publishing is authorized. Use the upstream PR template with issue links, reproduction steps, actual checks and gaps. Verify the head SHA, changed files, mergeability and CI. Address feedback on the same branch. Retire the worktree once merged and clean.

## Working through ChatGPT

When GitHub CLI authentication is unavailable, use the GitHub connector to read upstream issues, comments, open PRs and reviews. Save temporary JSON with arrays named `issues` and `prs`, then use `python3 .contrib/vodka.py queue --snapshot FILE`. Include full PR bodies and paginate when possible. A partial snapshot can miss links. Check current upstream main and create an isolated Git worktree from that SHA. Use the same check command. For connector writes verify tree hashes, preserve executable modes, and update existing branches only against the expected SHA. No command in this toolkit submits comments, pushes changes or opens PRs.

## Scheduled reports

[Open the fork's activity runs](https://github.com/YusufDemirtasGit/vodka/actions/workflows/vodka-activity.yml) and select the latest run to read its summary. The fork-only workflow on main checks out a pinned tools commit and runs at 00:17, 06:17, 12:17 and 18:17 UTC. Use Run workflow for an immediate report. The scanner uses the read-only GitHub token and public upstream metadata. No AI service is involved. Keep the workflow when syncing the fork. To upgrade the scanner, test a new tools commit and update the pinned ref on fork main.
