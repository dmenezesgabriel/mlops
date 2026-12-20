# mlops — Architecture

An [arc42](https://arc42.org/documentation/) entry point for the `mlops` workspace. System-specific architecture documents live under [`architecture/`](architecture/) (`boundaries.md` and `athena-local.md`), and component references live under [`components/`](components/).

## 1. Introduction and goals

This monorepo combines reusable MLOps libraries (`libs/`), local AWS/analytics emulators (`libs/athena-local`, `libs/sagemaker-local`, `docker/moto`), a generic static site generator (`libs/ssg*`), educational video/diagram pipelines (`libs/videos`, `libs/diagrams`), and concrete ML projects (`projects/`).

### Quality goals

| Goal | What it means here |
| --- | --- |
| **Strict layer isolation** | Enforced import-linter contracts between `libs/`, `projects/`, and `libs/ssg*` ([`architecture/boundaries.md`](architecture/boundaries.md)) |
| **Local-first reproducibility** | End-to-end AWS-compatible pipelines run locally via `docker-compose.yml` (`moto`, `athena-local`, `sagemaker-local`, Trino) |
| **Uniform quality gates** | Every workspace package passes `pytest` (+ coverage), strict `pyright`, `ruff`, `bandit`, `vulture`, `radon`/`xenon`, `semgrep`, `import-linter`, and `deptry` |

## 2. Constraints

| Constraint | Source |
| --- | --- |
| Package & layer import boundaries | [`architecture/boundaries.md`](architecture/boundaries.md) & `[tool.importlinter]` in `pyproject.toml` |
| Durable docs never cite ephemeral working docs (`prd.md`, `backlog.md`, `gaps.md`, `audits/`) or `research_repos/` | [`docs/README.md`](README.md) & `ekit drift` |
| Heavy commands (`make test`, `make coverage`, `make test-e2e`, Docker tests) run bounded through `devjob` and stop idle compose stacks afterward | `AGENTS.md` |
| CI runners pin explicit LTS (`ubuntu-24.04`), actions pin 40-char SHAs, and dependencies install from lockfiles (`--frozen`/`--locked`) so external rollouts never break unchanged commits | `.github/workflows/ci.yml` & `reusable-actions` |

## 3. Context and scope

- **Workspace packages:** `libs/*`, `docker/moto`, and `projects/*`, managed by `uv` workspace (`pyproject.toml`, `uv.lock`).
- **Local services:** S3/Glue/STS via `moto`, SQL query execution via `athena-local` + Trino (`architecture/athena-local.md`), SageMaker emulation via `sagemaker-local`, and static site publishing under `site/`.

## 4. Solution strategy

- Hexagonal / ports-and-adapters separation inside libraries (e.g. `libs/ssg` domain/application free of infrastructure/presentation; `libs/athena-local` independent of moto internals per [ADR-0002](adr/0002-own-service-own-port.md) and [ADR-0008](adr/0008-json11-dispatch-and-error-parity.md)).
- One shared quality-gate makefile pattern per package (`make -C <pkg> quality`).

## 5. Building block view

- **Boundaries & dependency rules:** [`architecture/boundaries.md`](architecture/boundaries.md)
- **Athena local emulator:** [`architecture/athena-local.md`](architecture/athena-local.md)
- **Component docs:** [`components/`](components/)

## 6. Runtime view

- Local pipelines run against `docker-compose.yml` services; static site generation renders notebooks, i18n translations, diagrams, and social cards into `site/build/`. See [`architecture/athena-local.md`](architecture/athena-local.md) for the query-execution state machine and artifact flow.

## 7. Deployment view

- Containerized local services (`Dockerfile`, `docker/`, `docker-compose.yml`), Termux deployment recipes (`termux/`), and static site output (`site/build/`).

## 8. Cross-cutting concepts

- TDD red-green-refactor workflow, strict typing (`pyright`), security scanning (`bandit` + `semgrep --config p/default --metrics off --error`), complexity budgets (`radon`/`xenon`), and import boundaries (`lint-imports`).

## 9. Architecture decisions

Recorded as MADR documents under [`adr/`](adr/) (and process methodology ADRs under [`methodology/`](methodology/)).

## 10. Quality requirements

| Gate | Command | Pass criteria |
| --- | --- | --- |
| Package quality gate | `devjob make -C <package> quality` | Tests + coverage, lint, pyright, complexity, deps, security, maintainability exit 0 |
| Import boundaries | `uv run lint-imports` | All `[tool.importlinter]` contracts kept (exit 0) |
| End-to-end site tests | `devjob make test-e2e` | All Playwright e2e tests pass |
| Doc invariants | `ekit drift . --min-severity error` | Exit 0 |

## 11. Risks and technical debt

- Idle `docker-compose.yml` services (especially Trino) consume >2 GB RAM; always run `docker compose stop` when done.
- Notebook cells with `%%bash` trigger parser skip warnings in `deptry`.

## 12. Glossary

| Term | Meaning |
| --- | --- |
| Slice | One vertical capability closed by verifiable tests/demos |
| Drift | A violation of MADR, arc42, backlog, or durable-vs-ephemeral doc invariants |
