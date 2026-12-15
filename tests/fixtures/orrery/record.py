"""Record the adapter's own subscription, byte for byte: record.py SOCKET OUT."""

import socket, sys
from panopticon.compositor.orrery.protocol import _SUBSCRIBE_REQUEST
s = socket.socket(socket.AF_UNIX); s.connect(sys.argv[1]); s.sendall(_SUBSCRIBE_REQUEST)
with open(sys.argv[2], "wb", buffering=0) as out:
    while chunk := s.recv(65536): out.write(chunk)
