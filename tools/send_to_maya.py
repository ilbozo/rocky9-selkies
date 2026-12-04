#!/usr/bin/env python3
"""Send a Python file, or some of its lines, to Maya's commandPort.

    send_to_maya.py FILE              run the whole file
    send_to_maya.py FILE START END    run lines START..END (1-based, inclusive)

Meant for PyCharm External Tools (Settings > Tools > External Tools):
    Program:    python3
    Arguments:  /path/to/send_to_maya.py $FilePath$
                /path/to/send_to_maya.py $FilePath$ $SelectionStartLine$ $SelectionEndLine$

The code is compiled with the file's own path and line numbers, so tracebacks in Maya
point at the right file and line. Output from print() appears in Maya's Script Editor.
Host and port: MAYA_COMMANDPORT_HOST (127.0.0.1) and MAYA_COMMANDPORT (4434).
"""
import base64
import os
import socket
import sys
import textwrap

HOST = os.environ.get("MAYA_COMMANDPORT_HOST", "127.0.0.1")
PORT = int(os.environ.get("MAYA_COMMANDPORT", "4434"))


def build_payload(path, start=None, end=None):
    with open(path, encoding="utf-8") as f:
        lines = f.read().splitlines(keepends=True)
    if start is None:
        code = "".join(lines)
    else:
        # Pad with blank lines so line numbers in tracebacks match the file.
        code = "\n" * (start - 1) + textwrap.dedent("".join(lines[start - 1:end]))
    encoded = base64.b64encode(code.encode("utf-8")).decode("ascii")
    # One line for the commandPort: decode, compile with the real path, run in __main__.
    return ("import base64, __main__; "
            f"exec(compile(base64.b64decode('{encoded}').decode('utf-8'), {path!r}, 'exec'), "
            "__main__.__dict__)")


def send(payload):
    with socket.create_connection((HOST, PORT), timeout=5) as s:
        s.sendall(payload.encode("utf-8"))
        s.settimeout(2)
        try:
            reply = s.recv(65536).decode("utf-8", "replace").rstrip("\x00\n")
        except socket.timeout:
            reply = ""
    return reply


def main(argv):
    if len(argv) not in (2, 4):
        print(__doc__, file=sys.stderr)
        return 2
    path = os.path.abspath(argv[1])
    start = end = None
    if len(argv) == 4:
        start, end = int(argv[2]), int(argv[3])
    try:
        reply = send(build_payload(path, start, end))
    except OSError as e:
        print(f"Could not reach Maya on {HOST}:{PORT}: {e}", file=sys.stderr)
        return 1
    where = f"{path}:{start}-{end}" if start else path
    print(f"Sent {where} to Maya" + (f": {reply}" if reply else ""))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
