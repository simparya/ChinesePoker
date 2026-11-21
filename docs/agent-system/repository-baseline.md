# Repository baseline

Inspected 2026-11-21 for `simparya/ChinesePoker`, local base commit
`4231f45d4adc7438b2052db1bbefda81073fb14d` (`work` branch). Existing uncommitted
poker-model, submission, application and documentation changes were present and
were preserved. This baseline describes the current checkout, not proof that
those changes have been merged into GitHub's default branch.

## Architecture and supported workflows

| Component | Responsibility and boundaries |
| --- | --- |
| `game/` | Two-deck physical cards, hand strengths, legal 3/5/5 layouts, deals and scoring. `game/layout.py` enumerates 72,072 partitions. |
| `agents/*.py` | Poker strategy, Monte Carlo optimization, opponent modelling, distilled recipes and a learned duel strength distribution. These are application algorithms, distinct from engineering role Markdown prompts. |
| `training/`, `evaluation/`, `main.py` | Seeded experiments, JSON model generation, held-out evaluation, reports and rescoring audits. Training needs scikit-learn; JSON inference does not. |
| `public_web/server.py`, `public_web/index.html` | Flask head-to-head game, encrypted round state, JSON deal/submit endpoints and browser UI. |
| `app.py` | Streamlit four-player practice interface and strategy comparisons. Its nine-leg objective differs from the public head-to-head interface. |
| `chinese_poker/`, `data/`, `artifacts/` | Retained legacy single-deck experiments, a standard-library HTTP server and placement model. They must not silently determine current tournament rules. |
| `submission/` | Official student API adapter and C++/OpenMP accelerator; submission masks use the kit's suit-major card IDs and tournament pushes worth half a point. |
| `outputs/` | Saved model JSON, generated datasets, historical reports and more recent duel evaluations. Historical results are not interchangeable with new rules/models. |
| `vercel.json`, `pyproject.toml` | Flask deployment entry point; Vercel function runtime setting. No production deployment was performed in this task. |
| `automation/`, `agents/*.md` | New engineering automation subsystem and role contracts, added alongside application code. |

The primary languages are Python, browser HTML/CSS/JavaScript, YAML and a small
C++ submission accelerator. Flask and Streamlit are separate application surfaces.
NumPy/SciPy provide numerical inference; pandas and matplotlib support research;
PyYAML loads rules; cryptography provides Fernet round tokens.

## Dependency and build management

- `requirements.txt` combines runtime requirements, training tools and pytest.
- `requirements-play.txt` is the documented JSON-model gameplay installation.
- `public_web/requirements.txt` is the web runtime subset.
- `requirements-tested.txt` records tested versions but is not a full transitive
  lockfile. Most declared packages allow version ranges.
- `pyproject.toml` currently pins Python `>=3.12,<3.13`; the existing README and CI
  also mention Python 3.11. This is a documented compatibility inconsistency, not
  a reproduced application failure.
- The submission accelerator compiles with `g++`, C++17 and OpenMP; it is not
  required to run the Flask/Streamlit game or engineering automation unit tests.
- Existing scripts overwrite selected experiment outputs unless a separate output
  directory is supplied. Automation must not retrain models as routine inspection.

## Existing tests and CI

The pre-automation suite had 52 passing tests in this workspace during the earlier
model/submission work. That is prior current-instance evidence, not a claim that
GitHub CI or a fresh checkout passed this task. New automation test results are
recorded separately by the orchestrator's validation report.

Application tests cover physical card composition, ranking conventions, layout
legality, scoring, optimization, reproducibility, JSON inference without
scikit-learn, Flask rounds, legacy HTTP rooms, Streamlit flows and report exports.
`submission/validate_adapter.py` separately cross-checks native and official
scores and policy decisions. The central command is `python -m pytest -q`.

Existing `.github/workflows/tests.yml` runs on pushes and pull requests, installs
`requirements.txt`, and runs pytest on Python 3.11 and 3.12. Before this subsystem,
there were no scheduled engineering workflows. No configured coverage threshold,
coverage trend store, dependency audit job or static-analysis gate was found.
Coverage percentages are therefore unknown; passing tests are not a coverage
measurement. Existing exports also have tests tied to particular historical
experiments, so regenerated results must be explicitly versioned and audited.

## GitHub observations and access limits

The checkout origin identifies `github.com/simparya/ChinesePoker`. Git authentication
has previously supported scoped Git reads/pushes in this environment. However,
read-only GitHub REST requests for repository metadata, all-state issues and
`branches/main/protection` returned **403 Forbidden** during this task, including
outside the command sandbox. The following remain unknown:

- Current open/closed issues and PRs, issue labels, and failed workflow runs.
- Current default-branch metadata and repository Actions settings.
- REST write permissions, required status checks and branch protection rules.

An unset or unavailable API credential is not inferred from those responses.
The configured `GH_TOKEN` name was present; its value was not inspected. The
`OPENAI_API_KEY` name was absent. No live autonomous Codex invocation, issue
publication, PR publication, workflow dispatch, protection change or rollout is
claimed. A git upload from an earlier task does not prove REST authorization.

## Security-sensitive components

- Fernet key initialization, encrypted token lifetime and client input validation
  in `public_web/server.py`; seat tokens and room access in the legacy server.
- Card IDs, layout masks, `.npz` loading and native-library boundaries in submission
  tooling; official ID encoding differs from the app's representation.
- Hidden-card isolation between an agent and real opponents.
- JSON model/rules consistency and historical training/evaluation separation.
- New automation's credential boundary, artifact ingestion, output validation,
  issue deduplication, patch path restrictions and independent QA.

These are audit targets, not assertions that exploitable defects were found.
No credential values or private security finding details belong in this document.

## Maintenance priorities

1. Preserve and test the card/rule/scoring contracts across app, legacy and official
   tournament surfaces. Do not reuse dealer-favored results as tournament evidence.
2. Reconcile documented Python support with package metadata and actual tested CI.
3. Keep model provenance and independent evaluation visible when artifacts change.
4. Add measured coverage/security scanning incrementally without declaring absent
   scanner output to be a clean audit.
5. Separate reliable orchestration and deterministic publishing from generated
   code, and exercise dry-run recovery before granting write permissions.
6. Resolve repository REST access and configure the Codex API secret before
   claiming hosted schedules or live multi-agent engineering are active.

Potential improvements must still be supported by evidence and bounded acceptance
criteria. No application redesign or speculative issue filing was needed to add
the automation subsystem.
