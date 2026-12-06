# Run on devbox. Python steps go through uv; the dashboard is Go + Svelte.
CONTAINER_CLI ?= podman
PUSH_IMAGES ?= false

.PHONY: web dash test check serve devdb serve-dev images deploy

web:
	pnpm -C web install --frozen-lockfile
	pnpm -C web check
	pnpm -C web build

dash: web
	go build -o bin/efb-dash ./cmd/efb-dash

test:
	uv run pytest -q
	go vet ./...
	go test ./...

# What CI runs before publishing the image (the web check runs in its build).
check:
	uvx ruff check src tests
	@files="$$(gofmt -l cmd internal web)" && if [ -n "$$files" ]; then echo "gofmt needed:"; echo "$$files"; exit 1; fi
	$(MAKE) test

# Dashboard with the processing queue: recordings copied into data/inbox are processed.
serve: dash
	bin/efb-dash -inbox data/inbox

# 300 made-up matches in data/dev (no recordings needed), to work on the dashboard.
devdb:
	uv run efb-match devdb --db data/dev/efb.sqlite

# The dashboard over data/dev on 127.0.0.1:8766, processing off; make devdb first.
serve-dev: dash
	mkdir -p data/dev/media
	bin/efb-dash -addr 127.0.0.1:8766 -db data/dev/efb.sqlite -app data/dev/efb-app.sqlite -media data/dev/media -pipeline ""

# Builds the image tagged with VERSION and latest; pushes when PUSH_IMAGES=true.
images:
	CONTAINER_CLI=$(CONTAINER_CLI) PUSH_IMAGES=$(PUSH_IMAGES) ./scripts/build-images.sh

# Rolls VERSION out to the cluster now, instead of the Image Updater's hourly run.
# Waits for the workflow of the pushed HEAD when the tag is not published yet.
deploy:
	./scripts/deploy.sh
