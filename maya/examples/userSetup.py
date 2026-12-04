"""Open a Python commandPort when Maya starts, for sending code from an IDE.

Copy to ~/maya/2026/scripts/userSetup.py in the container's home
(~/rocky9-home/maya/2026/scripts/ on the host). If you already have a userSetup.py,
add the lines below to it.

":7001" listens on all interfaces inside the container, which is what the published
port reaches. The Quadlet publishes it on 127.0.0.1 only, so it is not open to the LAN.
Anything connecting to it can run code as you, so keep it that way.
"""
import maya.cmds as mc
import maya.utils

COMMAND_PORT = ":7001"


def _open_command_port():
    if mc.about(batch=True):
        return
    if not mc.commandPort(COMMAND_PORT, query=True):
        mc.commandPort(name=COMMAND_PORT, sourceType="python")


maya.utils.executeDeferred(_open_command_port)
