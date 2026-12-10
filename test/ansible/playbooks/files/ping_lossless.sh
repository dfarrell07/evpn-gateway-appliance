#!/usr/bin/env bash
# Wait for one reply (neighbor discovery, MAC learning, a converging path), then measure one complete batch.
set -euo pipefail
export LC_ALL=C
probe=(ping)
if [[ $1 == --netns ]]; then
	probe=(ip netns exec "$2" ping)
	shift 2
fi

for attempt in {1..20}; do
	"${probe[@]}" -c 1 "$@" >/dev/null 2>&1 && break
	((attempt < 20)) || { echo "no reply to 20 single probes" >&2; exit 1; }
	sleep 1
done
"${probe[@]}" -c 5 "$@" | awk '
	{ print }
	/^5 packets transmitted, 5 received, (\+[0-9]+ duplicates, )?0(\.0+)?% packet loss([, ]|$)/ { ok = 1 }
	END { if (!ok) print "expected 5 transmitted packets and 5 replies" > "/dev/stderr"; exit !ok }'
