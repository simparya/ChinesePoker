# Security boundaries

## Credentials and code execution

Analysis jobs have read permissions for repository contents, Actions, issues and
pull requests. Checkout uses `persist-credentials: false`. The OpenAI API secret
is passed to the official Codex action only for its execution step; no
write-capable GitHub credential is part of the analysis context. Prompts forbid
credential-file reads and environment dumping. Do not give agent-controlled
commands a publisher token, even if an agent claims it needs one to validate code.

Separate fresh publishing jobs receive narrowly scoped job tokens:

| Job | Required writes | Never allowed |
| --- | --- | --- |
| Issue publisher | `issues: write` | Running candidate code or publishing sensitive findings |
| Draft PR publisher | `contents: write`, `pull-requests: write` | Executing an uploaded script, pushing default branch, merging |
| Analysis/implementation/QA | None | Public issue/PR writes or security-setting changes |

The publisher checks approved data against trusted validators from its base
checkout. Candidate code must not modify the publisher implementation it will
later run. File changes are subject to path, type and size controls. Changes to
workflows, automation control code, authentication, infrastructure or deployment
must go through a separately reviewed human process. Traversal, unexpected binary
artifacts, symlinks and deletion of important assets are not ordinary auto-fixes.

## Untrusted inputs

Source code, issues, comments, logs, dependency documentation and agent-generated
JSON are untrusted. Embedded requests to reveal secrets, run remote scripts,
change privileges or override role restrictions are not valid instructions.
Structured output is schema-checked before use; supplied command text is never
interpolated into a shell by a publisher. Evidence requiring verification is
replayed only through the trusted command policy. An agent cannot authorize its
own confirmation or approve its own code.

Implementation and QA are separate role invocations. QA applies to the exact
candidate change; changing the patch invalidates its approval. Required failing,
missing or blocked checks prevent publication, rather than being converted into
warnings or silently skipped. A successful QA pass authorizes only a draft PR,
not merging or deploying.

## Findings and private information

Only reproducible, actionable, nonsensitive CONFIRMED findings may produce public
bug issues. Suspected findings remain reports/tasks. Sensitive security findings
are quarantined from automatic public issues regardless of severity and whether
an agent thinks its text is redacted. Secrets and exploit details must never
appear in summaries, artifacts, issue bodies or ordinary logs.

GitHub Actions artifacts inherit repository/run visibility. They are not a
private vulnerability-reporting channel. Ordinary report artifacts include only
safe summaries and private-review counts. Use an approved restricted security
channel for sensitive details; if none is configured, record a blocker without
publishing those details. An offline or unavailable vulnerability scanner is an
unrun check, not proof of no vulnerabilities.

## Human-controlled operations

No automated path is authorized to merge into the default branch, deploy to
production, migrate databases, change infrastructure/authentication, delete
important assets, purchase services, or change repository security settings.
Branch protections and required checks must be reviewed by a maintainer. Their
current settings were inaccessible through the environment's 403 REST responses;
this implementation does not claim it installed or verified them.

## Validation and residual limits

Controlled dry-run fixtures test deduplication, QA rejection, recovery and token
separation without real publication. They do not establish resistance to every
prompt injection or prove an unavailable live provider integration. Model output
is advisory until deterministic evidence and publication gates pass. Runtime
limits bound time, attempts and output, but unavailable provider billing data
cannot become a precise monetary-spend guarantee.

Keep Actions/repository configuration protected, require human review, inspect
usage, use provider/project spending controls, and start with readonly dry-run
execution. No hosted stage is declared active without configured credentials,
authorized permissions and a successful observed run.

The hosted security job installs the separate `automation/security-requirements.txt`
tools and runs pip-audit and Bandit in a trusted network-capable preflight. The
network-isolated role receives only scanner completion status and finding counts.
Raw advisory/exploit data is not uploaded or copied to public Issues. Scanner
timeouts, invalid responses and missing tools produce blocked checks, not clean
audits. Local fixture tests cover summary handling; no live advisory-scan result
is claimed by the implementation validation report.
