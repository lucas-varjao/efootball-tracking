// Package web holds the dashboard build (web/dist, from `pnpm -C web build`).
package web

import "embed"

//go:embed all:dist
var Dist embed.FS
