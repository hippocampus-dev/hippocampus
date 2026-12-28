.DEFAULT_GOAL := all

TARGETS := $(wildcard ../pages/*.html)

.PHONY: all
all: $(TARGETS)
	@

../pages/%.html: %.md template.html table-header-scope.lua
	@pandoc \
		--standalone \
		--template=template.html \
		--lua-filter=table-header-scope.lua \
		--metadata title="Resume" \
		--metadata lang=$* \
		-o $@ \
		$<
