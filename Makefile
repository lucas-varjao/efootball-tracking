# Run on devbox. Python steps go through uv; the dashboard is Go + Svelte.
.PHONY: web dash test serve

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

serve: dash
	bin/efb-dash -db data/efb.sqlite
