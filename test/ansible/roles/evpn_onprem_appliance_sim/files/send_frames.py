"""Send three frames per destination MAC or named control protocol on a lab interface."""

import socket
import struct
import sys


def probe(destination, src, vlan, sequence):
    if destination == "lldp":
        # Chassis ID (MAC), port ID (MAC), TTL (120 seconds), end.
        payload = b"\x02\x07\x04" + src + b"\x04\x07\x03" + src + bytes.fromhex("06 02 00 78 00 00")
        return "01:80:c2:00:00:0e", 0x88CC, payload
    if destination == "stp":
        # 802.2 LLC followed by an 802.1D topology change notification.
        payload = bytes.fromhex("42 42 03 00 00 00 80")
        return "01:80:c2:00:00:00", len(payload), payload
    if destination == "pvst":
        vid = int(vlan)
        bridge_id = struct.pack("!H", 0x8000 | vid) + src
        # Cisco LLC/SNAP, configuration BPDU (root is the sender), pad and originating VLAN TLV.
        snap = bytes.fromhex("aa aa 03 00 00 0c 01 0b")
        bpdu = bytes(5) + bridge_id + bytes(4) + bridge_id + bytes.fromhex("80 01 00 00 14 00 02 00 0f 00")
        payload = snap + bpdu + struct.pack("!BHHH", 0, 0, 2, vid)
        return "01:00:0c:cc:cc:cd", len(payload), payload
    return destination, 0x88B5, b"EGA-L2" + bytes([sequence])


device, vlan, source, *destinations = sys.argv[1:]
with socket.socket(socket.AF_PACKET, socket.SOCK_RAW) as sender:
    sender.bind((device, 0))
    src = bytes.fromhex(source)
    tag = struct.pack("!HH", 0x8100, int(vlan)) if vlan != "untagged" else b""
    for destination in destinations:
        for sequence in range(3):
            mac, type_or_length, payload = probe(destination, src, vlan, sequence)
            dst = bytes.fromhex(mac.replace(":", ""))
            frame = dst + src + tag + struct.pack("!H", type_or_length) + payload.ljust(46, b"\0")
            if sender.send(frame) != len(frame):
                sys.exit(f"short write on {device}")
