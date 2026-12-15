"""Record the adapter's own subscription, byte for byte: record.py SOCKET OUT."""

import socket
import sys

from panopticon.compositor.orrery.protocol import _SUBSCRIBE_REQUEST

with socket.socket(socket.AF_UNIX) as sock, open(sys.argv[2], "wb", buffering=0) as out:
    sock.connect(sys.argv[1])
    sock.sendall(_SUBSCRIBE_REQUEST)
    while chunk := sock.recv(65536):
        out.write(chunk)
