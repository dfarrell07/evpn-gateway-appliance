#!/usr/bin/env python3
"""Answer HTTP and UDP on a stretched address for the kind l2-pod check.

l2_responder.py ADDRESS NAME
    TCP 8080: every GET is answered with NAME.
    UDP 8081: a datagram DATA is answered with "NAME got DATA".
Runs until it is stopped. Plain socketserver, not http.server's HTTPServer: that resolves its own address
before it listens, and the simulated VM's namespace has no DNS.
"""

import http.server
import socketserver
import sys
import threading

ADDRESS, NAME = sys.argv[1], sys.argv[2].encode()


class Http(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        self.send_response(200)
        self.send_header("Content-Type", "text/plain")
        self.send_header("Content-Length", str(len(NAME)))
        self.end_headers()
        self.wfile.write(NAME)

    def log_message(self, *args):
        pass


class Udp(socketserver.BaseRequestHandler):
    def handle(self):
        data, sock = self.request
        sock.sendto(NAME + b" got " + data, self.client_address)


socketserver.TCPServer.allow_reuse_address = True
udp = socketserver.UDPServer((ADDRESS, 8081), Udp)
threading.Thread(target=udp.serve_forever, daemon=True).start()
socketserver.TCPServer((ADDRESS, 8080), Http).serve_forever()
