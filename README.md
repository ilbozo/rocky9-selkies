# rocky9-selkies

A Rocky Linux 9 GNOME desktop with native NVIDIA OpenGL, running in a rootless
Podman container and streamed to a browser with [Selkies](https://github.com/selkies-project/selkies).

It gives you a real X11 session on Rocky 9 from a newer host distro, without a
virtual machine and without GPU passthrough. Applications inside the container
render on the host's NVIDIA GPU, and the desktop is encoded with NVENC.

The original motivation was running VFX software that targets RHEL 9 and X11
on a Fedora workstation. An optional stage installs Maya 2026 from your own
installer.

## Status

Working, but young. It was built and tested on one machine:

| Component | Version tested |
|---|---|
| Host | Fedora 45 KDE (Wayland), rootless Podman |
| NVIDIA driver (host) | 620.73.04 (RPM Fusion) |
| NVIDIA Container Toolkit | 1.20.2 (CDI) |
| GPUs | GeForce RTX 3060 Ti for the container, RTX 3080 Ti for the host desktop |
| Container | Rocky Linux 9 |
| Selkies | 2.2.1 (from PyPI) |
| X server | NVIDIA Xorg on el9 Xorg 1.20.11, or XLibre Xvfb 25.2.2 (built from source) |
| Maya | 2026.3 |

Other hosts, drivers and GPUs may need changes. Reports are welcome.

## What you get

- Rocky 9 with systemd as init and a GNOME X11 session registered with logind
- OpenGL from the NVIDIA driver (`glxinfo` reports `NVIDIA Corporation`), no `vglrun` wrapper
- H.264 encoding on NVENC with zero-copy capture from the X server
- A desktop that resizes to the browser window
- Your own user inside the container (same name, uid and gid as on the host), a
  home directory in a host folder, and shared folders at the same paths
- Two X servers: NVIDIA's own Xorg when the host allows it (fastest, and needed
  for Maya 2025 and later), XLibre Xvfb otherwise. The choice is automatic.
- Optionally Maya 2026 with its plug-ins, named-user sign-in, and a commandPort
  for sending code from PyCharm

## Quick start

On a host that meets the [requirements](#requirements):

```bash
git clone https://github.com/ilbozo/rocky9-selkies.git && cd rocky9-selkies
./build.sh 1 2                      # base + GNOME; add 3 for Maya (see "Maya stage")

mkdir -p ~/.config/containers/systemd ~/.config/rocky9-selkies
cp quadlet/rocky9-selkies.container ~/.config/containers/systemd/
cp selkies.env.example ~/.config/rocky9-selkies/selkies.env    # set your own password
# without the Maya stage: change Image= in the copied unit to localhost/rocky9-selkies:stage2
systemctl --user daemon-reload
systemctl --user start rocky9-selkies
```

Open <http://localhost:8080> and log in with the user and password from
`selkies.env`. This runs on Xvfb; for the faster Xorg mode see
[Native Xorg mode](#native-xorg-mode-nvidia).

## Requirements

- An NVIDIA GPU with the proprietary driver on the host
- Podman (rootless)
- NVIDIA Container Toolkit with CDI. The toolkit's `nvidia-cdi-refresh` units
  write the specification to `/var/run/cdi/nvidia.yaml` and regenerate it at boot
  and after driver changes. Check that they are enabled and that the GPU is listed:

```bash
systemctl is-enabled nvidia-cdi-refresh.path nvidia-cdi-refresh.service
nvidia-ctk cdi list
```

  To regenerate it by hand, run `sudo systemctl start nvidia-cdi-refresh.service`.
  Avoid also generating one into `/etc/cdi/`: both define the same devices, the
  one in `/var/run/cdi` wins, and a stale copy in `/etc/cdi` only causes confusion.

- Your host user should be the desktop user in the image (same name, uid and gid),
  so files in shared folders have the same owner on both sides. `build.sh` does
  this. Without it the user is `rocky` with uid 1000.

Xorg mode has a few more host requirements, listed in its own section. The main
one is **a GPU that the host desktop does not use**:

| Host | Xvfb mode | Xorg mode |
|---|---|---|
| One NVIDIA card that drives the host desktop | yes | no: the host compositor owns the card's display side |
| Host desktop on an integrated GPU, plus an NVIDIA card | yes | yes |
| Headless host (no desktop on the card) | yes | yes |
| Two cards, one for the host desktop | yes | yes |

On a single-card desktop the image falls back to Xvfb by itself. For Maya there,
build the Maya stage with `INSTALL_VIRTUALGL=1` and start Maya with the
"Maya 2026 (VirtualGL)" launcher (see [Maya stage](#maya-stage)).

## How it works

Both X server modes share these pieces.

**Rootless Podman maps the container user to a sub-uid.**
That uid cannot open the GPU device nodes. Running with
`--userns=keep-id:uid=<your uid>,gid=<your gid>` makes that uid in the container
your real host user, and the image is built with the same user.

**The host's NVIDIA helper libraries do not load on el9.**
CDI mounts the host's NVIDIA userspace into the container. NVIDIA's own
binaries run fine on old systems, but the small open-source helpers
(`libnvidia-egl-gbm`, `libnvidia-egl-wayland`, and friends) are compiled by the
host distro against its own glibc. On a Fedora host they need a newer glibc
than Rocky 9 has, so EGL on GBM fails with `Failed to create EGL display`.
The fix is to unpack EPEL 9's `egl-gbm` under `/opt/nvidia-el9` and point
NVIDIA's EGL at it with `__EGL_EXTERNAL_PLATFORM_CONFIG_FILENAMES`.

**`start-display` picks the X server** at every start (see
[Native Xorg mode](#native-xorg-mode-nvidia)).

### Xvfb mode

Rocky 9's own `xorg-x11-server-Xvfb` is from the 1.20 series and has no glamor
support, so it cannot use the GPU. The official Selkies desktop images solve this
by shipping an Xvfb built from [XLibre](https://github.com/X11Libre/xserver),
which accepts `-glamor -dri /dev/dri/renderDxxx`. This repo builds the same Xvfb
on Rocky 9 in a build stage and installs it under `/opt/xlibre`. It builds
against stock el9 `-devel` packages.

Two smaller details:

- GLX clients pick Mesa by default on this X server, so the session exports
  `__GLX_VENDOR_LIBRARY_NAME=nvidia`.
- Xvfb treats its startup screen size as the maximum, so it is started with
  `-screen 0 7680x4320x24` and Selkies sizes the real screen to the browser.

Xvfb works on any host, but it is a single-threaded virtual X server that every
frame passes through, and Maya 2025 and later do not render correctly on it
(see [Known limitations](#known-limitations)).

## Native Xorg mode (NVIDIA)

In Xorg mode the container runs NVIDIA's own X server on its GPU, with one output
reported as connected so Selkies can size the screen to the browser. Applications
get native GLX, nothing passes through a virtual X server, and Selkies still
captures zero-copy into NVENC. In a test scene, Maya went from about 20 fps on
Xvfb to about 130 fps.

`start-display` chooses at every start. With `XSERVER=auto` (the default) it uses
Xorg when the pieces below are in place, and falls back to Xvfb when they are
not or when Xorg exits during startup; `journalctl -u xserver` says which and
why. Set `XSERVER=xorg` or `XSERVER=xvfb` in `selkies.env` to force one.

### What the host needs

1. **A GPU that no host compositor drives.** An X server can only use a GPU it
   becomes DRM master of. KDE's KWin opens every GPU, including one with no
   monitor, so restrict it to the GPU that drives your screens. Card numbers can
   change between boots and the stable `/dev/dri/by-path` names contain colons,
   which `KWIN_DRM_DEVICES` uses as a separator, so give the desktop GPU a fixed
   name first (use its PCI address from `nvidia-smi` or `/dev/dri/by-path`):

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

2. **The NVIDIA X driver, matching the host driver.** On Fedora with RPM Fusion
   it is a separate package. It pulls in the Xorg server, which stays unused on a
   Wayland desktop:

   ```bash
   sudo dnf install --setopt=install_weak_deps=False xorg-x11-drv-nvidia-xorg-libs
   sudo systemctl start nvidia-cdi-refresh.service
   grep -c nvidia_drv /var/run/cdi/nvidia.yaml      # 1 or more
   ```

   The toolkit then injects `nvidia_drv.so` into the container, but not the GLX
   module, so uncomment the `libglxserver_nvidia.so` `Volume=` line in your copy
   of the Quadlet. Both come from the host and are updated together with the
   driver, so a driver update needs no rebuild.

3. **Access to the card node.** The X server runs as your user. On a desktop
   host, logind gives the logged-in seat user access to the GPU nodes, so this
   works while you are logged in locally.

### Inside the image

- Xorg wants a virtual terminal and a rootless container has none.
  `xserver.service` links `/dev/tty7` to `/dev/null` and Xorg is started with
  `vt7 -sharevts -novtswitch`, so it never touches a real console.
- The xorg.conf is written at every start to `/run/selkies-rt/xorg.conf`, with
  the BusID of the card the container was given. The connected output defaults
  to `DFP-0`; set `XORG_CONNECTED_MONITOR` in `selkies.env` to use another. The
  Xorg log is `/run/selkies-rt/Xorg.20.log`.
- The Maya stage switches vsync off for `maya.bin` with an NVIDIA application
  profile. Otherwise each frame waits for the virtual output's 60 Hz refresh,
  and a viewport that misses it drops straight to 30 fps.

## Layout

```
.
├── build.sh             builds the stages in order, for the current user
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
├── xserver.service, selkies.service, session.service, home-init.service
├── selkies.env.example  web login and X server settings
├── gnome/               stage 2: GNOME session on top of the stage 1 image
├── maya/                stage 3: Maya 2026 from your own installer
│   ├── adsk-register-maya(.service)  registers Maya with the licensing service at boot
│   ├── com.autodesk.AdskIdentityManager.desktop, mimeapps.list  sign-in hand-off
│   ├── nvidia-profile-maya           NVIDIA application profile: no vsync for Maya
│   ├── maya-vgl(.desktop)            optional VirtualGL launcher, for Xvfb mode
│   └── examples/        userSetup.py (commandPort) and pycharm_debug.py
├── quadlet/             runs the desktop as a systemd user service
└── tools/               send_to_maya.py, for PyCharm External Tools
```

Each stage is a separate image built `FROM` the previous one, so the base stays
small and can be tested alone.

## Build

```bash
./build.sh            # all three stages
./build.sh 1 2        # only the stages listed, in that order
```

`build.sh` builds stage 1 for the user running it (`USER_NAME`, `USER_UID` and
`USER_GID` build args), stage 2 on top, and stage 3 from your Maya installer.
The first build compiles Xvfb and takes a few minutes. Later stages read the user
from `/etc/selkies/user.env`, so it is only chosen once.

Settings are environment variables:

| Variable | Effect |
|---|---|
| `ENABLE_SUDO=1` | passwordless sudo for the desktop user (stage 2, off by default) |
| `EXTRA_PACKAGES="<pkgs>"` | extra packages installed with dnf in stage 2 (EPEL and CRB enabled), e.g. `"htop git-lfs"` |
| `INSTALLERS=<dir>` | folder with the Maya installer `.tgz` (default `~/selkies-data`) |
| `MAYA_TGZ=<pattern>` | installer file name, when the folder holds more than one |
| `INSTALL_USD=1`, `INSTALL_BIFROST=1`, `INSTALL_LOOKDEVX=1`, `INSTALL_SUBSTANCE=1`, `INSTALL_FLOW=1`, `INSTALL_FLOW_RETOPOLOGY=1`, `INSTALL_ARNOLD=1` | optional Maya plug-ins (stage 3, each off by default) |
| `INSTALL_VIRTUALGL=1` | VirtualGL and a "Maya 2026 (VirtualGL)" launcher, for Maya in Xvfb mode (stage 3) |
| `MAYA_EXTRAS="<prefixes>"` | any other RPM from the installer's `Packages` folder |

Example: `ENABLE_SUDO=1 INSTALL_USD=1 INSTALL_BIFROST=1 INSTALL_ARNOLD=1 ./build.sh`

`ENABLE_SUDO=1` lets you run `sudo dnf install ...` from the desktop terminal.
Packages installed that way live in the container's writable layer, and the
Quadlet runs the container with `--rm`, so they are gone at the next restart.
That is on purpose: a restart always gives the system the image describes. Try a
package with `sudo dnf`, then add it to `EXTRA_PACKAGES` and rebuild to keep it:
`EXTRA_PACKAGES="htop git-lfs" ./build.sh 2 3` (stage 3 is built on stage 2, so
rebuild it too). Tools that need no root can also live in your home folder, such
as tarballs in `~/Apps` or `pip install --user`. `ENABLE_SUDO` gives the desktop
user full admin rights inside the container, which is why it is off by default.

The same builds by hand, if you prefer:

```bash
podman build --build-arg USER_NAME=$(id -un) --build-arg USER_UID=$(id -u) --build-arg USER_GID=$(id -g) \
  -t rocky9-selkies:stage1 .
podman build -t rocky9-selkies:stage2 -f gnome/Containerfile gnome/
podman build --security-opt label=disable -v ~/selkies-data:/installers:ro \
  -t rocky9-selkies:maya -f maya/Containerfile maya/
```

## Maya stage

The Maya stage is optional and contains no Autodesk software: it installs Maya
2026 from your own installer `.tgz`, mounted read-only at build time so the
installer never ends up in an image layer. `label=disable` is needed on SELinux
hosts, or the build cannot read the mounted folder.

What it sets up:

- **Packages:** Autodesk's dependency list for Rocky 8/9, the licensing service,
  the Identity Manager and Maya itself. The network licence server is left out;
  named-user licensing does not need it.
- **Plug-ins:** the `INSTALL_*` switches above. Most are RPMs from the
  installer's `Packages` folder. Arnold is installed with the installer's own
  `unix_installer.sh` in silent mode; it always exits with success, so the build
  checks for the MtoA plug-in and module file afterwards. LookdevX probably needs
  MayaUSD; without it the build stops with a dependency error.
- **Licence registration at boot:** Maya's RPM registers the product with the
  licensing service in a post-install script, which fails during a build because
  the service is not running. `adsk-register-maya.service` does it at boot.
- **Named-user sign-in:** Maya opens the Autodesk sign-in page in Chromium
  (Firefox fails on it), and the page hands the result back through an
  `adskidmgr://` link to the Identity Manager. The image registers that handler
  and makes Chromium the default browser. `xdg-desktop-portal` is masked: when it
  is present, Chromium sends the link to the portal, whose app chooser finds no
  handler ("No Apps available"); without it, Chromium uses `xdg-open`. The sign-in
  is stored in your home folder, so it survives restarts.
- **Keyring:** with no password login, GNOME's default keyring is locked after
  every start, and the Identity Manager gives up on a locked keyring. A small
  autostart script unlocks or creates it.
- **No vsync for `maya.bin`** (in Xorg mode), as described above.
- **VirtualGL (optional, `INSTALL_VIRTUALGL=1`)** for Xvfb mode, where Maya 2025+
  misrenders with NVIDIA's GLX. The `maya-vgl` command and the "Maya 2026
  (VirtualGL)" menu entry run Maya through `vglrun -d egl`: VirtualGL renders on
  the GPU through EGL and copies the frames to Xvfb. That fixes the HUD, ViewCube,
  gradient and playblasts, but it is much slower than Xorg mode (about 20 fps
  against 130 in the test scene). It comes from VirtualGL's own repository,
  because EPEL's 3.1.2 build crashes with the EGL back end. In Xorg mode, start
  Maya normally.

## Run

### As a systemd user service (Quadlet)

```bash
mkdir -p ~/.config/containers/systemd ~/.config/rocky9-selkies
cp quadlet/rocky9-selkies.container ~/.config/containers/systemd/
cp selkies.env.example ~/.config/rocky9-selkies/selkies.env    # then set your own password
systemctl --user daemon-reload
systemctl --user start rocky9-selkies
```

It does not start by itself: run the `start` command when you need it. To
start it with your login, uncomment the `[Install]` section at the end of the
copy in `~/.config/containers/systemd/`. Stop it with
`systemctl --user stop rocky9-selkies`. The unit uses the `maya` image; change
`Image=` to `localhost/rocky9-selkies:stage2` if you did not build stage 3. Edit
the copy in `~/.config/containers/systemd/` (shared folders, the Xorg mode line,
ports) and run `daemon-reload` after any change.

The unit has `Restart=always`: Restart or Power Off inside the desktop ends the
container, and it comes back like a rebooted machine; to really stop it, use
`systemctl --user stop rocky9-selkies` on the host. Log Out starts a fresh GNOME
session after a few seconds. Without lingering (`loginctl enable-linger`),
logging out of the host also stops the container.

### By hand

```bash
mkdir -p ~/rocky9-home
podman run -d --name rocky9 \
  --systemd=always \
  --userns=keep-id:uid=$(id -u),gid=$(id -g) --user 0:0 \
  --device nvidia.com/gpu=0 \
  --security-opt label=disable \
  --shm-size=2g --pids-limit=-1 \
  -v ~/rocky9-home:/home/$(id -un) \
  -v ~/.config/rocky9-selkies/selkies.env:/etc/selkies/selkies.env:ro \
  -p 127.0.0.1:8080:8080 -p 127.0.0.1:4434:4434 \
  rocky9-selkies:maya
```

For Xorg mode add
`-v /usr/lib64/xorg/modules/extensions/libglxserver_nvidia.so:/usr/lib64/xorg/modules/extensions/libglxserver_nvidia.so:ro`.
Use the `stage2` or `stage1` image for a desktop without Maya.

### Home and shared folders

The home directory is a plain host folder, `~/rocky9-home`, mounted as your home
in the container. Rocky's dotfiles (GNOME settings, keyring, Autodesk sign-in,
Maya prefs, Chromium profile) stay apart from the host's, and you can still
browse and back it up from the host. On first start it is filled from `/etc/skel`.

To share other folders, mount them **at the same path** as on the host, for example
`Volume=%h/Projects:%h/Projects` in the Quadlet file. Scenes with absolute paths
then work on both sides, and PyCharm needs no path mappings. Do not add `:z` or
`:Z`: relabelling would change the SELinux labels of your host folders, and
`SecurityLabelDisable` already makes them readable.

### Options

| What | Where |
|---|---|
| Web login | `selkies.env` (`SELKIES_BASIC_AUTH_USER`, `SELKIES_BASIC_AUTH_PASSWORD`) |
| X server | `selkies.env`: `XSERVER=auto` (default), `xorg` or `xvfb` |
| Connected output in Xorg mode | `selkies.env`: `XORG_CONNECTED_MONITOR` (default `DFP-0`) |
| Which GPU | `AddDevice=nvidia.com/gpu=0`; list names with `nvidia-ctk cdi list` |
| Desktop user | stage 1 build args `USER_NAME`, `USER_UID`, `USER_GID` (`build.sh` sets them) |
| Home directory | `~/rocky9-home` mounted as your home |
| Ports | web client `127.0.0.1:8080`, Maya commandPort `127.0.0.1:4434` |
| Other Selkies settings | add `SELKIES_*` variables to `selkies.env`; see `selkies --help` |

`SecurityLabelDisable` (`--security-opt label=disable`) is there because SELinux
otherwise blocks access to the GPU devices from the container.

**Display scaling.** Selkies sets the X DPI from the browser's scale factor
(for example 168 DPI at 175%), for X11 applications that read `Xft.dpi`. GNOME
on X11 only scales its interface in whole steps; for a fractional size, scale the
text, which is stored in your home folder:

```bash
gsettings set org.gnome.desktop.interface text-scaling-factor 1.75
```

## Sending code from PyCharm to Maya

The Quadlet publishes Maya's commandPort on `127.0.0.1:4434`, reachable from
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

## Checking that it works

```bash
podman exec rocky9 systemctl --no-pager --failed
podman exec rocky9 systemctl --no-pager status xserver selkies session | grep -E "●|Active:"
podman exec rocky9 journalctl --no-pager -u xserver -b | grep -E 'start-display: |start-xorg: '
podman exec rocky9 journalctl --no-pager -u selkies -n 40
```

Good signs:

- X server journal: `start-display: trying Xorg` and `start-xorg: /dev/dri/card...`
  in Xorg mode (then `/run/selkies-rt/Xorg.20.log` shows `NVIDIA(GPU-0): DFP-0:
  connected`), or `start-display: using Xvfb` and the reason
- Selkies log: `Encoder: NVENC H264 ...` and `Zero-copy capture (DRI3)`
- In a terminal inside the desktop:

```bash
glxinfo -B | grep -E "server glx vendor|vendor string|renderer string"
```

should print `NVIDIA Corporation` and your GPU; in Xorg mode the server GLX
vendor is NVIDIA too.

## Troubleshooting

**`start-display: using Xvfb` although you set up Xorg mode.**
The line before it names the missing piece:
- `no NVIDIA X driver (nvidia_drv.so)`: the CDI specification does not include
  it. Install the X driver package, run
  `sudo systemctl start nvidia-cdi-refresh.service`, and check for a stale second
  specification in `/etc/cdi/`.
- `no NVIDIA GLX module`: the `libglxserver_nvidia.so` `Volume=` line in your
  Quadlet copy is still commented out.
- `no writable GPU card node`: the card node's ACL does not include your user;
  log in on the host's seat.

**`Xorg exited during startup ... falling back to Xvfb`.**
Look at `/run/selkies-rt/Xorg.20.log`. `failed to set DRM interface version` and
`no screens found` mean another process is DRM master of the GPU, usually the
host's compositor: restrict KWin as described in Xorg mode.

**"Waiting for stream…" in the browser.**
Look at the Selkies journal. If it cannot create a display mode, check that
`cvt`, `gtf` and `xrandr` exist in the image (on el9, `cvt` and `gtf` come from
`xorg-x11-server-Xorg`).

**The desktop stays small in the middle of the window (Xvfb).**
Xvfb's maximum screen size is too small. Check the `-screen` option in
`start-xvfb`.

**`glxinfo` shows `llvmpipe` (Xvfb).**
`__GLX_VENDOR_LIBRARY_NAME=nvidia` is not set for that process, or Xvfb did not
start with `-glamor`. Check the X server journal.

**`Failed to create EGL display` from `selkies gpu-probe`.**
The el9 `egl-gbm` override is not in effect. Check that
`__EGL_EXTERNAL_PLATFORM_CONFIG_FILENAMES` points to
`/opt/nvidia-el9/15_nvidia_gbm.json`.

**Maya's viewport has no HUD, ViewCube or gradient, or playblasts are empty.**
Maya is running on Xvfb. Use Xorg mode, or, where that is not possible, the
VirtualGL launcher (`INSTALL_VIRTUALGL=1`).

**Maya's sign-in page ends in an "Open With… No Apps available" dialog.**
`xdg-desktop-portal` is running. The Maya stage masks it; on an older image, run
`systemctl --user mask --runtime --now xdg-desktop-portal` in the desktop and
click Retry on the page.

**GNOME asks for a password to "create a color managed device", or to restart or power off.**
The polkit rules in `gnome/polkit-colord.rules` and `gnome/polkit-power.rules`
allow these for members of the `selkies` group. Check that they are in the image
and readable (`/etc/polkit-1/rules.d/45-selkies-*.rules`, mode 644), and that
`journalctl -u polkit` shows no errors for them.

**Log Out leaves a black screen.**
`session.service` must have `Restart=always` (an older image has `on-failure`,
which treats a clean logout as finished).

**Applications crash with `pthread_create: Resource temporarily unavailable`.**
The container has reached its task limit (processes and threads together).
Podman's default of 2048 is too low for a desktop running Maya, an IDE and
Chromium. The Quadlet sets `PidsLimit=-1`; check with
`podman inspect rocky9 --format '{{.HostConfig.PidsLimit}}'` and
`podman exec rocky9 cat /sys/fs/cgroup/pids.current /sys/fs/cgroup/pids.max`.

**The container gets the wrong card, or none, after a reboot.**
Card numbers can change between boots. Check that `nvidia-cdi-refresh` is
enabled, and that there is no stale specification in `/etc/cdi/` that defines
the same devices.

## Known limitations

- Maya 2025 and later do not render correctly on Xvfb: the HUD, ViewCube and
  gradient are missing, playblasts come out empty, and the viewport is slow. Use
  Xorg mode for Maya. On single-GPU desktops, where Xorg mode is not possible, the
  VirtualGL launcher renders correctly but slowly.
- Maya shows Autodesk's privacy settings dialog at every start.
- Arnold's installer also runs its licensing setup, which may not complete during
  an image build. If Arnold reports a licence problem, that step will need to run
  at boot like Maya's registration.
- Applications that use EGL directly on X11 (instead of GLX) render in software
  on Xvfb, because the `egl-xcb` and `egl-xlib` helpers have no el9 package.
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
