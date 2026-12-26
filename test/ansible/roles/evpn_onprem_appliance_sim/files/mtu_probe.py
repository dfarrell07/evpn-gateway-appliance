#!/usr/bin/env python3
"""Probe helper for the MTU, DF and MSS checks (mtu_enforcement.yml). Prints one JSON object on stdout.

  udp-listen  --bind IP --port P --seconds S      collect the IP length of every datagram that arrives
  udp-send    --dst IP --port P --df set|clear --ip-bytes N [N ...]
                                                  send one datagram per size, N counting the IP and UDP headers
  tcp-serve   --bind IP --port P --seconds S      accept one connection, read to EOF, report its MSS
  tcp-send    --dst IP --port P --bytes N         connect, send N bytes, report the connection's MSS

Run inside a network namespace with `ip netns exec` where a probe must start from a simulated host.
"""
import argparse
import errno
import json
import socket
import sys
import time

IP_UDP_HEADERS = 28
# Linux values, which Python's socket module does not export.
IP_MTU_DISCOVER = 10
IP_PMTUDISC_DONT = 0
IP_PMTUDISC_DO = 2


def df_option(df):
    return IP_PMTUDISC_DO if df == "set" else IP_PMTUDISC_DONT


def udp_listen(args):
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    sock.bind((args.bind, args.port))
    deadline = time.monotonic() + args.seconds
    sizes = []
    while True:
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            break
        sock.settimeout(remaining)
        try:
            data, _ = sock.recvfrom(65535)
        except socket.timeout:
            break
        sizes.append(len(data) + IP_UDP_HEADERS)
    return {"received_ip_bytes": sizes}


def udp_send(args):
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    sock.setsockopt(socket.IPPROTO_IP, IP_MTU_DISCOVER, df_option(args.df))
    results = []
    for size in args.ip_bytes:
        try:
            sock.sendto(b"\0" * (size - IP_UDP_HEADERS), (args.dst, args.port))
            results.append({"ip_bytes": size, "sent": True})
        except OSError as exc:
            # EMSGSIZE: this host's own path MTU refused it, so the probe never reached the appliance.
            results.append({"ip_bytes": size, "sent": False, "errno": errno.errorcode.get(exc.errno, str(exc.errno))})
        time.sleep(0.2)
    return {"sends": results}


def tcp_serve(args):
    srv = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    srv.bind((args.bind, args.port))
    srv.listen(1)
    srv.settimeout(args.seconds)
    try:
        conn, _ = srv.accept()
    except socket.timeout:
        return {"accepted": False}
    conn.settimeout(args.seconds)
    mss = conn.getsockopt(socket.IPPROTO_TCP, socket.TCP_MAXSEG)
    total = 0
    try:
        while True:
            chunk = conn.recv(65536)
            if not chunk:
                break
            total += len(chunk)
    except socket.timeout:
        pass
    return {"accepted": True, "mss": mss, "received_bytes": total}


def tcp_send(args):
    sock = socket.create_connection((args.dst, args.port), timeout=10)
    mss = sock.getsockopt(socket.IPPROTO_TCP, socket.TCP_MAXSEG)
    sock.settimeout(20)
    sent = 0
    chunk = b"\0" * 8192
    try:
        while sent < args.bytes:
            sent += sock.send(chunk[: args.bytes - sent])
    except OSError as exc:
        return {"connected": True, "mss": mss, "sent_bytes": sent, "error": errno.errorcode.get(exc.errno, str(exc))}
    sock.shutdown(socket.SHUT_WR)
    return {"connected": True, "mss": mss, "sent_bytes": sent}


def main():
    parser = argparse.ArgumentParser()
    sub = parser.add_subparsers(dest="command", required=True)
    for name in ("udp-listen", "tcp-serve"):
        p = sub.add_parser(name)
        p.add_argument("--bind", required=True)
        p.add_argument("--port", type=int, required=True)
        p.add_argument("--seconds", type=float, default=10)
    p = sub.add_parser("udp-send")
    p.add_argument("--dst", required=True)
    p.add_argument("--port", type=int, required=True)
    p.add_argument("--df", choices=["set", "clear"], required=True)
    p.add_argument("--ip-bytes", type=int, nargs="+", required=True)
    p = sub.add_parser("tcp-send")
    p.add_argument("--dst", required=True)
    p.add_argument("--port", type=int, required=True)
    p.add_argument("--bytes", type=int, default=200000)
    args = parser.parse_args()
    handlers = {"udp-listen": udp_listen, "udp-send": udp_send, "tcp-serve": tcp_serve, "tcp-send": tcp_send}
    json.dump(handlers[args.command](args), sys.stdout)
    print()


if __name__ == "__main__":
    main()
