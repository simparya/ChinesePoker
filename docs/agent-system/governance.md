# Workflow and PR governance

The [governance workflow](../../.github/workflows/governance.yml) adds named,
deterministic checks inspired by the [NVIDIA NemoClaw repository](https://github.com/NVIDIA/NemoClaw).
It adapts its PR-title lint, change classification, documentation, growth and
fork-maintainer patterns to this Python project. No Codex API calls are made.
GitHub Actions minutes can still count toward your repository's normal usage.

| Check | What it verifies |
| --- | --- |
| `changes` | Classifies the PR's actual files from the merge base, including source, docs and binary files. Empty diffs fail. |
| `check-hash` | Requires immutable full SHA pins for external Actions/reusable workflows and digest pins for container actions. Checks YAML structure and rejects privileged PR targets and inline PR-title/body shell interpolation. |
| `commit-lint` | Requires a Conventional Commit style **PR title**, up to 120 characters, such as `feat(ui): explain invalid arrangements`. Historical commit subjects are not rewritten. |
| `doc-check` | Checks complete repository-local Markdown links in changed docs and references to deleted targets. Incomplete link-like text is ignored; balanced destination parentheses, optional titles and a single line ending before the closing tail within a paragraph are supported. ATX headings keep their inline links on one line. An ordered marker that starts neither a new list nor a sibling item stays in the paragraph. After a blank line, an ordered list can resume with indented item content or a sibling marker. Indented code in a list item cannot extend that list into a subsequent unindented paragraph. Governance changes require a Markdown explanation. External websites and heading fragments are not fetched/validated. |
| `codebase-growth-guardrails` | Bounds changed file count, changed lines, source additions and individual file sizes, including binaries. |
| `require-maintainer-edits` | Requires **Allow edits by maintainers** for fork PRs. Same-repository PRs pass without this setting. |
| `workflow-governance-tests` | Runs policy failure/recovery cases and the existing workflow permission tests with readable test names. |
| `checks` | Always runs and fails if any policy or regression job failed, was cancelled, or was skipped. |

NemoClaw's `check-hash` verifies its own installer downloads. This repository has
no equivalent installer, so our check verifies GitHub Action pins instead.
A correctly shaped SHA pin does not establish upstream provenance; review new
Actions and pin updates. Existing Action major versions are preserved and their
current upstream refs were resolved when the pins were added.

## Limits and exceptions

The reviewed [policy](../../.github/governance.json) defaults to 40 changed files,
3,000 added/deleted lines, 1,500 added source lines and 1,000,000 bytes per changed
file. Deletions cannot offset source additions. Binary files still have a byte
limit even though Git has no line counts for them. Tests count toward source
additions. Large model/data exports should be delivered separately from code.

There is no PR-label or comment override. Split an oversized PR into meaningful
increments. To change policy, submit a separately reviewed policy/docs PR that
fits the current limits. The **base revision's policy** governs an existing PR;
increasing limits in the candidate cannot approve that candidate's own growth.
The candidate policy must independently remain valid; deleting it or introducing
invalid JSON/schema is rejected even when the base policy is still valid.

## Trust and recovery

Governance jobs have read-only repository access, do not receive API keys or
publishing credentials, and disable saved checkout credentials. They run on
`pull_request`, `merge_group` and manual dispatch; no `pull_request_target`
workflow executes candidate code. No source scripts, hooks, Markdown commands or
commands from PR text are executed by the policy evaluator. Changed content is
read as inert Git objects. Paths with spaces, tabs or newlines are handled using
NUL-delimited Git output. Policy findings are emitted as JSON, not shell code.

The evaluator is extracted from the pinned PR **base commit**, so candidate
changes do not replace an established evaluator. On the first adoption only,
the candidate supplies the new evaluator and policy; inspect this initial PR
before merging. Governance regression tests execute candidate test code with
read-only permissions, as ordinary PR tests do. This is not a substitute for
maintainer review of workflow changes or branch/ruleset protection.

No job uses path filters, so documentation-only PRs still report every named
check. Metadata checks rerun when a PR is edited. Non-PR merge-queue/manual runs
pass PR-only metadata checks as not applicable. Manual dispatch compares the
selected commit with its first parent. Missing revisions, malformed inputs and
policy parsing errors fail rather than silently approving a change.

## Activation and local validation

1. Review and merge the governance PR. This does not change repository settings.
2. Open a PR with a title such as `test(governance): verify check reporting` and
   inspect all named results and their step summaries.
3. Optionally add `checks` and your existing application test checks to the
   required checks in **Settings → Rules → Rulesets** (or branch protection).
   Select actual checks after they have reported once. No protection rule or
   automatic merge is enabled by this implementation.
4. A failing check reports its reason in the job log and summary. Fix the PR and
   push again; title-only fixes can use **Edit PR**. For a fork, enable maintainer
   edits and push a new commit to trigger a fresh event. Reruns reuse the original
   event payload, including its old `maintainer_can_modify` value.
   Missing/cancelled policy jobs keep `checks` red.

```sh
python -m pytest tests/automation/test_governance.py tests/automation/test_workflow_permissions.py -vv
python -m automation.governance check-hash --base <full-base-sha> --head <full-head-sha>
python -m automation.governance codebase-growth-guardrails --base <full-base-sha> --head <full-head-sha>
```

Pass `--event path/to/pr-event.json` to test PR-title and fork metadata locally.
All arguments are data; never place secrets in event fixtures or reports.

## Reference inspected

Reference behavior was read from NVIDIA/NemoClaw revision
`b796c6174c9285c29cb2f00faa3126c31a55b298`, including `commit-lint.yaml`,
`codebase-growth-guardrails.yaml`, `require-maintainer-edits.yaml`,
`installer-hash-check.yaml`, `docs-links-pr.yaml` and the PR aggregate gate.
This implementation uses the ideas above; it does not copy NemoClaw's privileged
status writers, infrastructure builds or project-specific approval commands.
