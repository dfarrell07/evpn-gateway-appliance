#!/usr/bin/env bash
# Filter stdin to stdout, replacing every line that carries test pre-shared or private key
# material (a PEM block counts line by line, so an unterminated block is replaced too) with
# EGA_SECRET_REDACTED. The e2e lane pipes everything it publishes through this, then fails the
# scenario when the replacement marker shows up (CORENET-7500 AC2).
set -eu
exec sed -E -u \
	-e '/BEGIN [A-Z ]*PRIVATE KEY.*END [A-Z ]*PRIVATE KEY/{s/.*/EGA_SECRET_REDACTED/;b}' \
	-e '/BEGIN [A-Z ]*PRIVATE KEY/,/END [A-Z ]*PRIVATE KEY/{s/.*/EGA_SECRET_REDACTED/;b}' \
	-e 's/.*(TEST_ONLY_EGA_IPSEC|(PrivateKey|PresharedKey) *=).*/EGA_SECRET_REDACTED/'
