# Dependency and static-check remediation

This review follows the private scanner results supplied by the repository owner.
No advisory payloads, credentials or private diagnostic logs are stored here.
The scanners remain enabled, with their normal severity checks and exit codes.

## Dependency update

The web requirements and project metadata now require `cryptography>=50,<51`.
The previous upper bound prevented installing the fixed major version. The new
range was exercised with cryptography 50.0.2, including encrypted-round tests.
The clean project/scanner environment audited 78 packages with no known
vulnerabilities at validation time. Advisory databases evolve; this is a measured
result, not a permanent security guarantee.

## Hardened boundaries

- JUnit input uses defusedxml; entity-expansion input is rejected and never
  counted as a passing test run. The small dependency is declared separately
  under automation and included by the project/security requirements.
- Git executables are resolved to full paths before controller invocation.
- REST transport accepts only HTTPS on the configured GitHub API host and
  rejects redirects, including redirects to another repository.
- Artifact downloads allow only approved HTTPS storage redirects. Authorization,
  cookie and proxy-authorization headers are removed before a redirect; signed
  download query parameters are preserved. TLS certificate verification remains
  enabled.

Regression tests reject disallowed schemes, credential-bearing URLs, unexpected
ports/hosts, cross-repository REST redirects, forwarded credentials and XML
entity expansion. Existing artifact recovery fixtures mock the new explicit
artifact-download boundary.

## Reviewed low-severity exceptions

The remaining 16 annotations are **specific rule IDs at specific reviewed lines**,
with a rationale immediately above each line. There are no global Bandit skips.

| Locations | Rule | Reason and constraints |
| --- | --- | --- |
| Controller subprocess imports | B404 | Standard library required by the fixed execution layer; no import-time command execution. |
| Budget Git inspection and orchestrator Git helper | B603 | Resolved Git binary, controller-defined argument vectors, no shell. |
| Budget pytest preflight | B603 | Fixed Python/pytest argv, isolated credentials, timeout and process-group cleanup. |
| Codex runner | B603 | Trusted caller-selected CLI, argument vector, sandbox, isolated credentials and timeout. |
| Daily reproduction | B603 | Existing relative pytest targets validated by safe_pytest; no shell or write token. |
| Security scanners | B603 | Fixed scanner module argv, isolated credentials and bounded child process group. |
| Legacy experiment RNGs | B311 | Seeded non-security simulation to preserve reproducibility. |
| Legacy bot policy sampling | B311 | Bot candidate sampling only; dealing and seat credentials continue using cryptographic randomness. |

A negative-control source fixture with an unsafe shell invocation remains
reported by Bandit. A B603 exception does not suppress B602 on an unsafe shell
change. New files/calls are not covered by these line-specific annotations.
Bandit 1.9.4 can emit redundant-annotation notices; the structured result and
exit status distinguish those notices from actual findings.

## Validation scope

- Real package-advisory audit of the clean installed environment: no known findings.
- Real Bandit project scan: no unreviewed findings.
- Unsafe-shell negative control: detected.
- Security boundary regression tests: executed without network or paid AI.
- Full isolated snapshot regression suite: **163 passed** with the clean dependency environment.

No repository settings, paid AI enablement or default-branch protections were
changed. Review and merge through the usual human-controlled process. Then pull
main locally, refresh requirements in the virtual environment and rerun both
scanners. Keep the AI call limit at zero while validating.
