PROJECT ?= nyc_taxi_demand_forecasting
CONCEPT_ID ?= bias_variance_tradeoff
QUALITY ?= preview
MANIM_IMAGE ?= manimcommunity/manim:v0.20.1
MANIM_CUSTOM_IMAGE ?= mlops-manim-prod
VIDEO_OUTPUT_DIR ?= videos/output
GIT_REVISION ?= $(shell git rev-parse HEAD 2>/dev/null || echo unknown)
HOST_UID ?= $(shell id -u)
HOST_GID ?= $(shell id -g)

.SILENT:
# Each `$(MAKE) -C <package>` would print "Entering/Leaving directory" twice per package: a third
# of the gate output measured on 2026-10-10. Sub-makes inherit MAKEFLAGS, and each package loop names
# the package when it fails, so the failing directory stays visible.
MAKEFLAGS += --no-print-directory
.PHONY: install scaffold format lint type-check test test-fast print-test-groups test-bdd test-e2e test-videos-docker coverage complexity dependencies architecture security maintainability quality build-site preview-site evaluate-translation render-video check-videos diagrams-build diagrams-render lock-jupyterlab-requirements jupyterlab-build jupyterlab up-% ps down collect preprocess features train tune evaluate deploy monitor mlflow
SITE_CONFIG ?= site/site.yaml
SITE_OUTPUT ?= site/build

install:
	uv sync --all-packages --dev --extra notebooks --extra transformers
	uv run pre-commit install

scaffold:
	uv run python -m data_science_scaffold.scaffold $(PROJECT)
	uv run python -m data_science_scaffold.register $(PROJECT)
	uv sync --all-packages --dev --extra notebooks --extra transformers
	$(MAKE) -C projects/$(PROJECT) format
	cd projects/$(PROJECT) && uv run ruff check --fix .

PACKAGES = libs/mlops-shared libs/data-science-scaffold libs/ssg libs/ssg-i18n libs/ssg-i18n-machine-translation libs/ssg-notebook-render libs/ssg-syntax-highlighting libs/ssg-latex libs/ssg-mermaid libs/ssg-social libs/videos libs/diagrams libs/videos-linter libs/sagemaker-local libs/athena-local docker/moto projects/$(PROJECT) projects/ml_specialization projects/telco_customer_churn projects/california_house_pricing projects/electricity_price_streaming projects/wine_quality_classification projects/athena_emulator

# Slow suites run as separate CI matrix legs; FAST_TEST_PACKAGES is derived
# here so a package cannot fall out of both test groups.
SLOW_TEST_PACKAGES = libs/sagemaker-local libs/athena-local projects/athena_emulator
FAST_TEST_PACKAGES = $(filter-out $(SLOW_TEST_PACKAGES),$(PACKAGES))

format:
	for package in $(PACKAGES); do \
		$(MAKE) -C $$package format || { echo "$@: failed in $$package" >&2; exit 1; }; \
	done

lint:
	for package in $(PACKAGES); do \
		$(MAKE) -C $$package lint || { echo "$@: failed in $$package" >&2; exit 1; }; \
	done

type-check:
	for package in $(PACKAGES); do \
		$(MAKE) -C $$package type-check || { echo "$@: failed in $$package" >&2; exit 1; }; \
	done

test:
	for package in $(PACKAGES); do \
		$(MAKE) -C $$package test || { echo "$@: failed in $$package" >&2; exit 1; }; \
	done

test-fast:
	for package in $(FAST_TEST_PACKAGES); do \
		$(MAKE) -C $$package test || { echo "$@: failed in $$package" >&2; exit 1; }; \
	done

print-test-groups:
	@printf 'packages=%s\nfast=%s\nslow=%s\n' "$(PACKAGES)" "$(FAST_TEST_PACKAGES)" "$(SLOW_TEST_PACKAGES)"

test-videos-docker: libs/videos/Dockerfile
	docker build --build-arg GIT_REVISION=$(GIT_REVISION) -f libs/videos/Dockerfile -t mlops-manim-test .
	docker run --rm \
	  -v "$(CURDIR)/libs/videos/tests:/app/libs/videos/tests:ro" \
	  -w /tmp \
	  mlops-manim-test sh -lc \
	  '. /opt/venv/bin/activate && python -m pytest /app/libs/videos/tests/integration/ -m docker -q -rfEs --tb=short'

test-bdd:
	uv run pytest projects/$(PROJECT)/tests/bdd

test-e2e:
	$(MAKE) -C libs/ssg test-e2e

coverage:
	for package in $(PACKAGES); do \
		$(MAKE) -C $$package coverage || { echo "$@: failed in $$package" >&2; exit 1; }; \
	done

complexity:
	for package in $(PACKAGES); do \
		$(MAKE) -C $$package complexity || { echo "$@: failed in $$package" >&2; exit 1; }; \
	done

dependencies:
	for package in $(PACKAGES); do \
		$(MAKE) -C $$package dependencies || { echo "$@: failed in $$package" >&2; exit 1; }; \
	done

architecture:
	tmp=$$(mktemp); \
	uv run lint-imports > $$tmp 2>&1 || { cat $$tmp; rm -f $$tmp; exit 1; }; \
	rm -f $$tmp

security:
	for package in $(PACKAGES); do \
		$(MAKE) -C $$package security || { echo "$@: failed in $$package" >&2; exit 1; }; \
	done

maintainability:
	for package in $(PACKAGES); do \
		$(MAKE) -C $$package maintainability || { echo "$@: failed in $$package" >&2; exit 1; }; \
	done

quality: lint type-check coverage complexity dependencies architecture security maintainability

mlflow:
	uv run mlflow server --backend-store-uri sqlite:///projects/$(PROJECT)/mlflow.db --default-artifact-root ./projects/$(PROJECT)/mlruns --host 127.0.0.1 --port 5000

build-site:
	uv run python -m ssg.infrastructure.cli build --config $(SITE_CONFIG) --output $(SITE_OUTPUT)

evaluate-translation:
	uv run ssg-i18n-evaluate \
	  --source-dir projects/nyc_taxi_demand_forecasting/docs \
	  --translated-dir site/.ssg/generated-i18n/pt-BR/nyc_taxi_demand_forecasting/docs \
	  --catalog-path site/i18n/pt-BR.yaml \
	  --locale pt-BR


preview-site:
	uv run python -m ssg.infrastructure.cli preview --config $(SITE_CONFIG) --output $(SITE_OUTPUT)

render-video: libs/videos/Dockerfile
	docker build --build-arg GIT_REVISION=$(GIT_REVISION) -f libs/videos/Dockerfile -t $(MANIM_CUSTOM_IMAGE) .
	mkdir -p $(VIDEO_OUTPUT_DIR)
	docker run --rm \
	  --user "$(HOST_UID):$(HOST_GID)" \
	  -v "$(CURDIR)/videos/definition:/app/definition:ro" \
	  -v "$(abspath $(VIDEO_OUTPUT_DIR)):/app/output:delegated" \
	  $(MANIM_CUSTOM_IMAGE) sh -lc \
	  '. /opt/venv/bin/activate && videos $(CONCEPT_ID) --definitions-dir /app/definition --output-dir /app/output --quality $(QUALITY)'

# --- Video quality gate ---

check-videos:
	@echo "=== Rendering all videos ==="
	for yaml in videos/definition/*.yaml; do \
	  concept=$$(basename $$yaml .yaml); \
	  $(MAKE) render-video CONCEPT_ID=$$concept || exit 1; \
	done
	@echo "=== Linting video source ==="
	uv run ruff format --check --quiet libs/videos/src/videos/
	uv run ruff check --quiet libs/videos/src/videos/
	@echo "=== Type-checking video source ==="
	uv run pyright libs/videos/src/videos/
	@echo "=== Running video unit tests ==="
	uv run pytest libs/videos/tests/ -m "not docker" -q -rfEs --tb=short
	@echo "=== Running Docker visual regression tests ==="
	$(MAKE) test-videos-docker
	@echo "=== All video checks passed ==="

diagrams-build: libs/diagrams/Dockerfile
	docker build $(DOCKER_BUILD_FLAGS) --build-arg GIT_REVISION=$(GIT_REVISION) -f libs/diagrams/Dockerfile -t mlops-diagrams-prod libs/diagrams

diagrams-render:
	mkdir -p diagrams/output
	docker run --rm \
	  --user "$(HOST_UID):$(HOST_GID)" \
	  -v "$(CURDIR)/diagrams/definition:/app/definition:ro" \
	  -v "$(CURDIR)/diagrams/output:/app/output:delegated" \
	  mlops-diagrams-prod diagrams-cli mlops_lifecycle --definitions-dir /app/definition --output-dir /app/output

render-diagram: diagrams-build
	$(MAKE) diagrams-render

# The read-only tests mount carries host __pycache__ trees whose embedded
# co_filename sends pytest-bdd to a path that does not exist in the container;
# keep bytecode out of the mount and disable the unwritable pytest cache.
test-diagrams-docker: libs/diagrams/Dockerfile
	docker build $(DOCKER_BUILD_FLAGS) --build-arg GIT_REVISION=$(GIT_REVISION) -f libs/diagrams/Dockerfile -t mlops-diagrams-test libs/diagrams
	docker run --rm \
	  -e PYTHONPYCACHEPREFIX=/tmp/pycache \
	  -e PYTHONDONTWRITEBYTECODE=1 \
	  -v "$(CURDIR)/libs/diagrams/tests:/app/tests:ro" \
	  mlops-diagrams-test pytest /app/tests/ -q -rfEs --tb=short -p no:cacheprovider

collect preprocess features train tune evaluate deploy monitor:
	uv run python -m $(PROJECT).interfaces.cli $@ --config projects/$(PROJECT)/configs/project.yaml

# --no-deps keeps each service independently on demand: `make up-jupyterlab`
# starts only jupyterlab; add `make up-moto up-trino up-athena` as needed.
up-%:
	docker compose up -d --no-deps --wait $*

ps:
	docker compose ps

down:
	docker compose down

# Regenerate the JupyterLab image's hashed lock. Target: CPython 3.12, universal
# so one lock installs on both linux/amd64 and linux/arm64. --no-config keeps
# the workspace pyproject overrides out of this image's runtime contract.
lock-jupyterlab-requirements:
	uv --no-config pip compile --universal --generate-hashes \
		--python-version 3.12 docker/jupyterlab-requirements.in \
		--output-file docker/jupyterlab-requirements.txt

jupyterlab-build:
	GIT_REVISION=$(GIT_REVISION) docker compose build jupyterlab

jupyterlab:
	docker network inspect mlops_net >/dev/null 2>&1 || docker network create mlops_net
	docker compose up jupyterlab

