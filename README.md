# rocky9-selkies

A Rocky Linux 9 GNOME desktop with native NVIDIA OpenGL, running in a rootless
Podman container and streamed to a browser with [Selkies](https://github.com/selkies-project/selkies).

It gives you a real X11 session on Rocky 9 from a newer host distro, without a
virtual machine and without GPU passthrough. Applications inside the container
render on the host's NVIDIA GPU, and the desktop is encoded with NVENC.

The original motivation was running VFX software that targets RHEL 9 and X11
on a Fedora workstation.

## Status

Working, but young. It was built and tested on one machine:

| Component | Version tested |
|---|---|
| Host | Fedora 45, rootless Podman |
| NVIDIA driver (host) | 620.73.04 (RPM Fusion) |
| NVIDIA Container Toolkit | 1.20.2 (CDI) |
| GPU | GeForce RTX 3060 Ti |
| Container | Rocky Linux 9 |
| Selkies | 2.2.1 (from PyPI) |
| X server | NVIDIA Xorg on el9 Xorg 1.20.11, or XLibre Xvfb 25.2.2 (built from source) |

Other hosts, drivers and GPUs may need changes. Reports are welcome.

## What you get

- Rocky 9 with systemd as init and a GNOME X11 session registered with logind
- OpenGL from the NVIDIA driver (`glxinfo` reports `NVIDIA Corporation`), no `vglrun` wrapper
- H.264 encoding on NVENC with zero-copy capture from the X server
- A desktop that resizes to the browser window
- A persistent home directory in a host folder
- Two X servers: NVIDIA's own Xorg when the host allows it (fastest, needed for
  Maya 2025+), XLibre Xvfb otherwise. The choice is automatic.

## How it works

Three problems had to be solved to get a GPU desktop on Rocky 9 this way.

**1. Rocky 9's Xvfb cannot use the GPU.**
The stock `xorg-x11-server-Xvfb` is from the 1.20 series and has no glamor
support. The official Selkies desktop images solve this by shipping an Xvfb
built from [XLibre](https://github.com/X11Libre/xserver), which accepts
`-glamor -dri /dev/dri/renderDxxx`. This repo builds the same Xvfb on Rocky 9
in a build stage and installs it under `/opt/xlibre`. It builds against stock
el9 `-devel` packages.

**2. The host's NVIDIA helper libraries do not load on el9.**
CDI mounts the host's NVIDIA userspace into the container. NVIDIA's own
binaries run fine on old systems, but the small open-source helpers
(`libnvidia-egl-gbm`, `libnvidia-egl-wayland`, and friends) are compiled by the
host distro against its own glibc. On a Fedora host they need a newer glibc
than Rocky 9 has, so EGL on GBM fails with `Failed to create EGL display`.
The fix is to unpack EPEL 9's `egl-gbm` under `/opt/nvidia-el9` and point
NVIDIA's EGL at it with `__EGL_EXTERNAL_PLATFORM_CONFIG_FILENAMES`.

**3. Rootless Podman maps the container user to a sub-uid.**
That uid cannot open the GPU device nodes. Running with
`--userns=keep-id:uid=1000,gid=1000` makes uid 1000 in the container your real
host user.

Two smaller details:

- GLX clients pick Mesa by default on this X server, so the session exports
  `__GLX_VENDOR_LIBRARY_NAME=nvidia`.
- Xvfb treats its startup screen size as the maximum, so it is started with
  `-screen 0 7680x4320x24` and Selkies sizes the real screen to the browser.

## Layout

```
.
├── Containerfile        stage 1: Rocky 9 + systemd + XLibre Xvfb + Selkies + openbox
├── gpu.env              environment shared by the services
├── tmpfiles.conf
├── selkies-apply-user   fills in the desktop user (@USER@, @UID@, @GID@) in unit files
├── selkies-home-init    copies /etc/skel into an empty home on first start
├── start-display        picks the X server: NVIDIA Xorg if possible, else Xvfb
├── start-xorg           writes an xorg.conf for the container's GPU and starts Xorg
├── start-xvfb           starts Xvfb on the first render node it finds
├── wait-x               waits until the X display answers
├── start-session        stage 1 session (openbox + xterm)
├── xserver.service
├── selkies.service
├── session.service
├── home-init.service
├── selkies.env.example  web login for Selkies
├── gnome/               stage 2: GNOME session on top of the stage 1 image
├── maya/                stage 3: Maya 2026 from your own installer
│   ├── nvidia-profile-maya  NVIDIA application profile: no vsync for Maya
│   └── examples/        userSetup.py (commandPort) and pycharm_debug.py
├── quadlet/             run the desktop as a systemd user service
└── tools/               send_to_maya.py, for PyCharm External Tools
```

Each stage is a separate image built `FROM` the previous one, so the base stays
small and can be tested alone.

## Requirements

- An NVIDIA GPU with the proprietary driver on the host
- Podman (rootless)
- NVIDIA Container Toolkit with a CDI specification:

```bash
sudo nvidia-ctk cdi generate --output=/etc/cdi/nvidia.yaml
nvidia-ctk cdi list
```

- The desktop user in the image should be your host user (same name, uid and
  gid), so files in shared folders have the same owner on both sides. This is a
  build argument, see below. Without it the user is `rocky` with uid 1000.

## Build

```bash
git clone https://github.com/ilbozo/rocky9-selkies.git rocky9-selkies && cd rocky9-selkies

podman build \
  --build-arg USER_NAME=$(id -un) --build-arg USER_UID=$(id -u) --build-arg USER_GID=$(id -g) \
  -t rocky9-selkies:stage1 .
podman build -t rocky9-selkies:stage2 -f gnome/Containerfile gnome/
```

The first build compiles Xvfb and takes a few minutes. The user is chosen once,
in stage 1; later stages read it from `/etc/selkies/user.env`.

Optionally, Maya 2026 from your own installer (see the comments at the top of
`maya/Containerfile`):

```bash
podman build --security-opt label=disable -v ~/selkies-data:/installers:ro \
  -t rocky9-selkies:maya -f maya/Containerfile maya/
```

## Run

### As a systemd user service (Quadlet)

```bash
mkdir -p ~/.config/containers/systemd ~/.config/rocky9-selkies
cp quadlet/rocky9-selkies.container ~/.config/containers/systemd/
cp selkies.env.example ~/.config/rocky9-selkies/selkies.env    # then set your own password
systemctl --user daemon-reload
systemctl --user start rocky9-selkies
```

From then on it starts with your login. Stop it with
`systemctl --user stop rocky9-selkies`. The unit uses the `maya` image; change
`Image=` to `localhost/rocky9-selkies:stage2` if you did not build stage 3.
Edit the file in `~/.config/containers/systemd/` and run `daemon-reload` after
any change.

### By hand

```bash
mkdir -p ~/rocky9-home
podman run -d --name rocky9 \
  --systemd=always \
  --userns=keep-id:uid=$(id -u),gid=$(id -g) --user 0:0 \
  --device nvidia.com/gpu=0 \
  --security-opt label=disable \
  --shm-size=2g \
  -v ~/rocky9-home:/home/$(id -un) \
  -v ~/.config/rocky9-selkies/selkies.env:/etc/selkies/selkies.env:ro \
  -p 127.0.0.1:8080:8080 \
  rocky9-selkies:stage2
```

Open <http://localhost:8080> and log in with the user and password from
`selkies.env`.

To run the minimal stage 1 desktop instead, use the `rocky9-selkies:stage1`
image with the same command.

### Home and shared folders

The home directory is a plain host folder, `~/rocky9-home`, mounted as your home
in the container. Rocky's dotfiles (GNOME settings, keyring, Maya prefs, Chromium
profile) stay apart from the host's, and you can still browse and back it up from
the host. On first start it is filled from `/etc/skel`.

To share other folders, mount them **at the same path** as on the host, for example
`Volume=%h/Projects:%h/Projects` in the Quadlet file. Scenes with absolute paths
then work on both sides, and PyCharm needs no path mappings. Do not add `:z` or
`:Z`: relabelling would change the SELinux labels of your host folders, and
`SecurityLabelDisable` already makes them readable.

### Options

| What | Where |
|---|---|
| Web login | `selkies.env` (`SELKIES_BASIC_AUTH_USER`, `SELKIES_BASIC_AUTH_PASSWORD`) |
| Which GPU | `--device nvidia.com/gpu=0`; list names with `nvidia-ctk cdi list`, or use `all` |
| Desktop user | stage 1 build args `USER_NAME`, `USER_UID`, `USER_GID` (default `rocky`, 1000, 1000) |
| Home directory | `~/rocky9-home` mounted as your home; a named volume also works |
| Port | `-p 127.0.0.1:8080:8080` |
| Passwordless sudo for the desktop user | build stage 2 with `--build-arg ENABLE_SUDO=1` (off by default) |
| Other Selkies settings | add `SELKIES_*` variables to `selkies.env`; see `selkies --help` |

`--security-opt label=disable` is there because SELinux otherwise blocks access
to the GPU devices from the container.

`ENABLE_SUDO=1` installs `sudo`, adds the desktop user to `wheel` and allows it without a
password, so you can run `sudo dnf install ...` from the desktop terminal. Packages
installed this way live in the container's writable layer and are lost when the
container is removed; put anything permanent in a Containerfile. It gives the
desktop user full admin rights inside the container, which is why it is off by
default:

```bash
podman build --build-arg ENABLE_SUDO=1 -t rocky9-selkies:stage2 -f gnome/Containerfile gnome/
```

## Sending code from PyCharm to Maya

The Quadlet publishes Maya's commandPort on `127.0.0.1:7001`, reachable from
this PC only.

1. Copy `maya/examples/userSetup.py` to `~/rocky9-home/maya/2026/scripts/`
   (or add its lines to your own `userSetup.py`). Maya opens the port at startup.
2. In PyCharm, add two External Tools (Settings > Tools > External Tools), both
   with program `python3`:
   - Send file: `/path/to/rocky9-selkies/tools/send_to_maya.py $FilePath$`
   - Send selection: `/path/to/rocky9-selkies/tools/send_to_maya.py $FilePath$ $SelectionStartLine$ $SelectionEndLine$`

   Give them keyboard shortcuts in Settings > Keymap.

Tracebacks in Maya's Script Editor show the real file and line numbers.

Anything that can connect to the commandPort can run code as you. Keep it
published on `127.0.0.1`.

### Debugging

With PyCharm Professional, Maya connects to PyCharm's Python Debug Server on the
host through `host.containers.internal`. Setup steps are at the top of
`maya/examples/pycharm_debug.py`: start a Python Debug Server on port 5678,
install the matching `pydevd-pycharm` with `mayapy -m pip install --user`, then
run `import pycharm_debug; pycharm_debug.attach()` in Maya. Because paths are
the same on both sides, no path mappings are needed.

## Native Xorg mode (NVIDIA)

By default the desktop runs on XLibre Xvfb with glamor. That works everywhere,
but every frame of every OpenGL application passes through a single-threaded
virtual X server, and Maya 2025 and later (Qt 6) misbehave with NVIDIA's GLX on
an X server that is not NVIDIA's: the viewport HUD, ViewCube and gradient are
missing and playblasts come out empty.

In Xorg mode the container runs NVIDIA's own X server on its GPU, with one output
reported as connected so Selkies can size the screen to the browser. Applications
get native GLX, nothing is copied through a virtual X server, and Selkies still
captures zero-copy into NVENC. In one test scene, Maya went from about 20 to
about 130 fps.

`start-display` chooses at every start. With `XSERVER=auto` (the default) it uses
Xorg when the pieces below are in place, and falls back to Xvfb when they are
not or when Xorg exits during startup; `journalctl -u xserver` says which and
why. Set `XSERVER=xorg` or `XSERVER=xvfb` in `selkies.env` to force one.

### What the host needs

1. **A GPU that no host compositor drives.** An X server can only use a GPU it
   becomes DRM master of. KDE's KWin opens every GPU, including one with no
   monitor, so restrict it to the GPU that drives your screens. Card numbers can
   change between boots and the stable `/dev/dri/by-path` names contain colons,
   which `KWIN_DRM_DEVICES` uses as a separator, so give that GPU a fixed name
   first (use its PCI address from `nvidia-smi` or `/dev/dri/by-path`):

   ```bash
   echo 'SUBSYSTEM=="drm", KERNEL=="card[0-9]*", ENV{ID_PATH}=="pci-0000:0b:00.0", SYMLINK+="dri/kwin-primary"' \
     | sudo tee /etc/udev/rules.d/61-kwin-primary.rules
   sudo udevadm control --reload && sudo udevadm trigger --subsystem-match=drm --action=change
   ls -l /dev/dri/kwin-primary        # must point to the desktop GPU
   echo 'KWIN_DRM_DEVICES=/dev/dri/kwin-primary' | sudo tee -a /etc/environment
   ```

   Log out and back in. `sudo fuser -v /dev/dri/card*` should then show
   `kwin_wayland` only on the desktop GPU. If the desktop does not come back,
   remove the line from `/etc/environment` from a text console (Ctrl+Alt+F3).
   The container's GPU needs no monitor or dummy plug.

2. **The NVIDIA X driver, matching the host driver.** The NVIDIA Container
   Toolkit injects `nvidia_drv.so` when the host has it, but not the GLX module,
   so mount that one from the host (the commented `Volume=` line in the Quadlet).
   On Fedora with RPM Fusion both come from one package; it pulls in the Xorg
   server, which stays unused on a Wayland desktop:

   ```bash
   sudo dnf install --setopt=install_weak_deps=False xorg-x11-drv-nvidia-xorg-libs
   sudo nvidia-ctk cdi generate --output=/etc/cdi/nvidia.yaml
   ```

   Because the files come from the host, they are updated together with the
   driver and never need a rebuild.

3. **A CDI specification that follows card renumbering.** The spec records
   `/dev/dri/cardN` paths, and those can change between boots. The toolkit's
   `nvidia-cdi-refresh.path` regenerates it; check that it is enabled.

4. **Access to the card node.** The X server runs as your user. On a desktop
   host, logind gives the logged-in seat user access to all GPU nodes, so this
   works while you are logged in locally.

### Inside the image

- Xorg wants a virtual terminal and a rootless container has none.
  `xserver.service` links `/dev/tty7` to `/dev/null` and Xorg is started with
  `vt7 -sharevts -novtswitch`, so it never touches a real console.
- The xorg.conf is written at every start to `/run/selkies-rt/xorg.conf`, with
  the BusID of the card the container was given. The connected output defaults
  to `DFP-0`; set `XORG_CONNECTED_MONITOR` in `selkies.env` to use another.
- The Maya stage switches vsync off for `maya.bin` with an NVIDIA application
  profile. Otherwise each frame waits for the virtual output's 60 Hz refresh,
  and a viewport that misses it drops straight to 30 fps.

## Checking that it works

```bash
podman exec rocky9 systemctl --no-pager --failed
podman exec rocky9 systemctl --no-pager status xserver selkies session | grep -E "●|Active:"
podman exec rocky9 journalctl --no-pager -u xserver -n 20
podman exec rocky9 journalctl --no-pager -u selkies -n 40
```

Good signs:

- X server journal: `start-display: trying Xorg` and `start-xorg: /dev/dri/card...`
  in Xorg mode (then `/run/selkies-rt/Xorg.20.log` shows `NVIDIA(GPU-0): DFP-0:
  connected`), or `DRI3 X acceleration enabled on NVIDIA ...` on Xvfb
- Selkies log: `Encoder: NVENC H264 ...` and `Zero-copy capture (DRI3)`
- In a terminal inside the desktop:

```bash
glxinfo -B | grep -E "vendor string|renderer string"
```

should print `NVIDIA Corporation` and your GPU.

## Troubleshooting

**"Waiting for stream…" in the browser.**
Look at the Selkies journal. If it cannot create a display mode, check that
`cvt`, `gtf` and `xrandr` exist in the image (on el9, `cvt` and `gtf` come from
`xorg-x11-server-Xorg`).

**The desktop stays small in the middle of the window.**
Xvfb's maximum screen size is too small. Check the `-screen` option in
`start-xvfb`.

**`glxinfo` shows `llvmpipe`.**
`__GLX_VENDOR_LIBRARY_NAME=nvidia` is not set for that process, or Xvfb did not
start with `-glamor`. Check the Xvfb journal.

**`Failed to create EGL display` from `selkies gpu-probe`.**
The el9 `egl-gbm` override is not in effect. Check that
`__EGL_EXTERNAL_PLATFORM_CONFIG_FILENAMES` points to
`/opt/nvidia-el9/15_nvidia_gbm.json`.

**GNOME asks for a password to "create a color managed device".**
The polkit rule in `gnome/polkit-colord.rules` allows this for the session
user. Check that it was copied into the image.

**The container stops seeing the GPU after a host driver update.**
Regenerate the CDI specification on the host, then recreate the container.

## Known limitations

- Applications that use EGL directly on X11 (instead of GLX) render in
  software, because the `egl-xcb` and `egl-xlib` helpers have no el9 package.
- Audio is switched off (`SELKIES_AUDIO_ENABLED=false`). PipeWire is installed
  in the GNOME image but not wired up yet.
- The web client is served over plain HTTP and published on `127.0.0.1` only.
  Put TLS in front of it before exposing it to a network.
- The session user has no password. Screen locking, idle blanking and suspend
  are disabled through dconf defaults.
- GNOME logs warnings about hardware it cannot find in a container (rfkill,
  EDID, USB guard). They are harmless.
- The Xvfb build and the `egl-gbm` override are loosely tied to the host
  driver. A large driver jump may need a retest.
- Xorg mode takes over the display side of its GPU. CUDA and other GPU work on
  the host can still share the card, but the host desktop must not use it.
- No software from third-party vendors is included. Application stages (for
  example a DCC installed from your own licensed installer) are meant to live
  in their own folders, built `FROM` the stage 2 image.

## Credits

- [Selkies](https://github.com/selkies-project/selkies) for the streaming
  server and for the container design this follows
- [XLibre](https://github.com/X11Libre/xserver) for an Xvfb with glamor and DRI3
- [NVIDIA egl-gbm](https://github.com/NVIDIA/egl-gbm), packaged for el9 by EPEL
