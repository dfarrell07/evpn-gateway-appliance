"""Send three numbered experimental Ethernet frames per destination on a lab interface."""

import socket
import struct
import sys

device, vlan, source, *destinations = sys.argv[1:]
with socket.socket(socket.AF_PACKET, socket.SOCK_RAW) as sender:
    sender.bind((device, 0))
    src = bytes.fromhex(source)
    tag = struct.pack("!HH", 0x8100, int(vlan)) if vlan != "untagged" else b""
    for destination in destinations:
        dst = bytes.fromhex(destination.replace(":", ""))
        for sequence in range(3):
            payload = b"EGA-L2" + bytes([sequence])
            frame = dst + src + tag + b"\x88\xb5" + payload.ljust(46, b"\0")
            if sender.send(frame) != len(frame):
                sys.exit(f"short write on {device}")
