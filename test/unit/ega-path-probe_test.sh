#!/bin/sh
# Unit test for ansible/roles/evpn_monitoring/files/ega-path-probe.sh with a fake ping.
# Run from the repository root; PROMTOOL (default promtool) validates the textfile.
set -eu

script=ansible/roles/evpn_monitoring/files/ega-path-probe.sh
promtool=${PROMTOOL:-promtool}
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
mkdir "$work/bin"
cat > "$work/bin/ping" <<'PING'
#!/bin/sh
printf '%s\n' "$*" > "$FAKE_PING_ARGS"
if [ "$FAKE_PING_RC" = 0 ]; then
	printf '%s\n' '3 packets transmitted, 3 received, 0% packet loss, time 2003ms'
	[ -n "${FAKE_PING_NO_RTT:-}" ] || printf '%s\n' 'rtt min/avg/max/mdev = 0.100/1.250/2.000/0.300 ms'
elif [ -n "${FAKE_PING_PARTIAL:-}" ]; then
	# iputils prints the rtt line whenever any reply arrived, even when the run fails.
	printf '%s\n' '5 packets transmitted, 1 received, 80% packet loss, time 4005ms'
	printf '%s\n' 'rtt min/avg/max/mdev = 0.900/0.900/0.900/0.000 ms'
fi
exit "$FAKE_PING_RC"
PING
chmod +x "$work/bin/ping"
cat > "$work/bin/sleep" <<'SLEEP'
#!/bin/sh
printf '%s\n' "$*" > "$FAKE_SLEEP_ARGS"
/bin/sleep 0.2
touch "$FAKE_SLEEP_ARGS.done"
SLEEP
chmod +x "$work/bin/sleep"

fail() {
	printf 'FAIL: %s\n' "$1" >&2
	exit 1
}

probe() {
	rm -f "$work/sleep.done"
	TMPDIR="$work/no-such-dir" PATH="$work/bin:$PATH" FAKE_PING_RC=$1 FAKE_PING_ARGS="$work/args" FAKE_SLEEP_ARGS="$work/sleep" FAKE_PING_NO_RTT="${FAKE_PING_NO_RTT:-}" FAKE_PING_PARTIAL="${FAKE_PING_PARTIAL:-}" \
		sh "$script" "$2" "$work/out.prom"
}

probe 0 192.0.2.1
grep -qx 'ega_path_probe_success{target="192.0.2.1"} 1' "$work/out.prom" || fail 'success line'
grep -qx 'ega_path_probe_rtt_seconds{target="192.0.2.1"} 0.001250000' "$work/out.prom" || fail 'RTT line'
grep -qx -- '-n -q -c 3 -w 5 192.0.2.1' "$work/args" || fail 'ping arguments'
grep -qx 5 "$work/sleep" || fail 'result not paced to 5s'
[ -e "$work/sleep.done" ] || fail 'result written before the pace ended'
[ -n "$(find "$work/out.prom" -perm 0644)" ] || fail 'textfile not world-readable'
"$promtool" check metrics < "$work/out.prom" || fail 'promtool check metrics on success'

probe 1 192.0.2.1
grep -qx 'ega_path_probe_success{target="192.0.2.1"} 0' "$work/out.prom" || fail 'failure line'
! grep -q '^ega_path_probe_rtt_seconds' "$work/out.prom" || fail 'RTT written on failure'
"$promtool" check metrics < "$work/out.prom" || fail 'promtool check metrics on failure'

FAKE_PING_PARTIAL=1
probe 1 192.0.2.1
FAKE_PING_PARTIAL=
grep -qx 'ega_path_probe_success{target="192.0.2.1"} 0' "$work/out.prom" || fail 'partial loss line'
! grep -q '^ega_path_probe_rtt_seconds' "$work/out.prom" || fail 'RTT written on partial loss'

if probe 0 '' 2> /dev/null; then fail 'empty target accepted'; fi

# The stale-file alert reads the textfile's mtime, so a local error must not touch it either.
touch -d '2000-01-01 00:00:00' "$work/out.prom"
cp -p "$work/out.prom" "$work/before.prom"
if probe 2 192.0.2.1; then fail 'local ping error reported as a result'; fi
[ "$(cat "$work/out.prom")" = "$(cat "$work/before.prom")" ] || fail 'textfile rewritten after a local ping error'
[ ! "$work/out.prom" -nt "$work/before.prom" ] || fail 'textfile touched after a local ping error'

FAKE_PING_NO_RTT=1
probe 0 192.0.2.1
FAKE_PING_NO_RTT=
grep -qx 'ega_path_probe_success{target="192.0.2.1"} 1' "$work/out.prom" || fail 'success without RTT'
! grep -q '^ega_path_probe_rtt_seconds' "$work/out.prom" || fail 'empty RTT written'
"$promtool" check metrics < "$work/out.prom" || fail 'promtool check metrics without RTT'
[ -z "$(find "$work" -maxdepth 1 -name 'out.prom.*')" ] || fail 'temporary file left behind'
grep -qx '# TYPE ega_path_probe_success gauge' "$work/out.prom" || fail 'success TYPE line'

# A local write error exits nonzero, keeps the old textfile and leaves no temporary file.
printf '#!/bin/sh\nexit 1\n' > "$work/bin/chmod"
chmod +x "$work/bin/chmod"
cp -p "$work/out.prom" "$work/before.prom"
if probe 0 192.0.2.1; then fail 'write error reported as success'; fi
cmp -s "$work/out.prom" "$work/before.prom" || fail 'textfile replaced after a write error'
[ -z "$(find "$work" -maxdepth 1 -name 'out.prom.*')" ] || fail 'temporary file left after a write error'
rm -f "$work/bin/chmod"

printf '%s\n' 'ega-path-probe: OK'
