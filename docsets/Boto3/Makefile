.PHONY: all build fetch extract import archive update version upload clean

all: fetch build version
build: extract import archive update

# Git repo containing a pre-built Sphinx HTML docs.tar.gz (stored via git LFS).
# Set BOTO3_DOCS_REPO in your environment; only needed for the initial clone.
DOCS_SRC ?= $(HOME)/src/boto3-docs
WORK ?= /tmp/boto3-docs
HTML = $(WORK)/boto3/latest
DOCSET ?= $(shell pwd)

# Read lazily from the extracted HTML so it's only evaluated after `extract`
VERSION = $(shell sed -nE "s/.*VERSION: '([^']+)'.*/\1/p" $(HTML)/_static/documentation_options.js)

fetch:
	if [ -d "$(DOCS_SRC)/.git" ]; then \
		git -C "$(DOCS_SRC)" pull --ff-only; \
	else \
		test -n "$(BOTO3_DOCS_REPO)" || { echo "Set BOTO3_DOCS_REPO"; exit 1; }; \
		git clone --depth 1 "$(BOTO3_DOCS_REPO)" "$(DOCS_SRC)"; \
	fi
	git -C "$(DOCS_SRC)" lfs pull

extract:
	rm -rf "$(WORK)"
	mkdir -p "$(WORK)"
	tar -xzf "$(DOCS_SRC)/docs.tar.gz" -C "$(WORK)"
	test -f "$(HTML)/objects.inv"
	@echo "Extracted boto3 docs version $(VERSION)"

import:
	rm -rf "$(HOME)/Library/Application Support/doc2dash/DocSets/boto3.docset"
	doc2dash -A "$(HTML)" --name boto3

archive:
	rm -f /tmp/boto3.tgz
	cd "$(HOME)/Library/Application Support/doc2dash/DocSets" && \
		tar --exclude='.DS_Store' -czf /tmp/boto3.tgz boto3.docset

update:
	yes | cp /tmp/boto3.tgz .
	if [[ -e boto3.tgz.txt ]]; then git rm boto3.tgz.txt; fi

version:
	test -n "$(VERSION)"
	jq '.version = "$(VERSION)"' < docset.json > docset.json.tmp && \
		mv docset.json.tmp docset.json
	sed -E -i .bak "s/Boto3 Version: .+/Boto3 Version: $(VERSION)/" README.md && \
		rm -f README.md.bak

upload:
	test -n "$(VERSION)"
	aws s3 cp boto3.tgz s3://$(BOTO3_BUCKET)/$(VERSION)/boto3.tgz && \
		curl --fail --silent --head https://$(BOTO3_CF)/$(VERSION)/boto3.tgz && \
		echo https://$(BOTO3_CF)/$(VERSION)/boto3.tgz

clean:
	rm -rf "$(WORK)" /tmp/boto3.tgz
