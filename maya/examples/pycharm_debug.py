"""Attach Maya to PyCharm's Python Debug Server running on the host.

Copy to ~/maya/2026/scripts/ in the container's home.

1. PyCharm (Professional): Run > Edit Configurations > + > Python Debug Server.
   Port 5678. Start it.
2. Install the matching helper in Maya's Python, once, from a terminal in the desktop.
   The version must match your PyCharm build; the Debug Server dialog shows the
   exact pip line to use:
       mayapy -m pip install --user "pydevd-pycharm~=<build>"
3. In Maya's Script Editor:
       import pycharm_debug; pycharm_debug.attach()

host.containers.internal is how the container reaches the host. Paths are the same
on both sides, so no path mappings are needed in PyCharm.
"""
import os

HOST = os.environ.get("PYCHARM_DEBUG_HOST", "host.containers.internal")
PORT = int(os.environ.get("PYCHARM_DEBUG_PORT", "5678"))


def attach(host=HOST, port=PORT, suspend=False):
    import pydevd_pycharm
    pydevd_pycharm.settrace(host, port=port, suspend=suspend,
                            stdoutToServer=True, stderrToServer=True)


def detach():
    import pydevd_pycharm
    pydevd_pycharm.stoptrace()
