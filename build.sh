#!/bin/sh
# Builds the images in order: stage 1 (base), stage 2 (GNOME), stage 3 (Maya).
#
#   ./build.sh            all three stages
#   ./build.sh 2 3        only the stages listed, in that order
#
# Settings, as environment variables:
#   ENABLE_SUDO=1             passwordless sudo for the desktop user in stage 2 (default 0)
#   EXTRA_PACKAGES="<pkgs>"   extra dnf packages for stage 2, e.g. "htop git-lfs"
#   INSTALLERS=<dir>          folder with the Maya installer .tgz (default ~/selkies-data)
#   MAYA_TGZ=<pattern>        installer file name, when the folder holds more than one
#   INSTALL_USD=1 INSTALL_BIFROST=1 INSTALL_LOOKDEVX=1 INSTALL_SUBSTANCE=1
#   INSTALL_FLOW=1 INSTALL_FLOW_RETOPOLOGY=1 INSTALL_ARNOLD=1
#                             optional Maya plug-ins (each default 0)
#   INSTALL_VIRTUALGL=1       VirtualGL + "Maya 2026 (VirtualGL)" launcher, for Xvfb mode
#   MAYA_EXTRAS="<prefixes>"  any other RPM from the installer's Packages folder
#
# Example: ENABLE_SUDO=1 INSTALL_USD=1 INSTALL_BIFROST=1 INSTALL_ARNOLD=1 ./build.sh
#
# Stage 1 is built for the user running this script (name, uid and gid), so that files
# in shared folders have the same owner inside and outside the container.
set -eu
cd "$(dirname "$0")"

stages=${*:-1 2 3}
ENABLE_SUDO=${ENABLE_SUDO:-0}
INSTALLERS=${INSTALLERS:-$HOME/selkies-data}

for stage in $stages; do
    echo "==> stage $stage"
    case $stage in
        1)
            podman build \
                --build-arg USER_NAME="$(id -un)" \
                --build-arg USER_UID="$(id -u)" \
                --build-arg USER_GID="$(id -g)" \
                -t rocky9-selkies:stage1 .
            ;;
        2)
            podman build \
                --build-arg ENABLE_SUDO="$ENABLE_SUDO" \
                --build-arg EXTRA_PACKAGES="${EXTRA_PACKAGES:-}" \
                -t rocky9-selkies:stage2 -f gnome/Containerfile gnome/
            ;;
        3)
            if [ ! -d "$INSTALLERS" ]; then
                echo "No installer folder at $INSTALLERS (set INSTALLERS=<dir>)" >&2
                exit 1
            fi
            # label=disable: on SELinux hosts the build cannot read the mounted folder otherwise.
            set -- --security-opt label=disable -v "$INSTALLERS:/installers:ro"
            if [ -n "${MAYA_TGZ:-}" ]; then
                set -- "$@" --build-arg MAYA_TGZ="$MAYA_TGZ"
            fi
            if [ -n "${MAYA_EXTRAS:-}" ]; then
                set -- "$@" --build-arg MAYA_EXTRAS="$MAYA_EXTRAS"
            fi
            for opt in INSTALL_USD INSTALL_BIFROST INSTALL_LOOKDEVX INSTALL_SUBSTANCE \
                       INSTALL_FLOW INSTALL_FLOW_RETOPOLOGY INSTALL_ARNOLD INSTALL_VIRTUALGL; do
                eval "val=\${$opt:-0}"
                set -- "$@" --build-arg "$opt=$val"
            done
            podman build "$@" -t rocky9-selkies:maya -f maya/Containerfile maya/
            ;;
        *)
            echo "Unknown stage '$stage' (use 1, 2 or 3)" >&2
            exit 2
            ;;
    esac
done

echo "==> done: $stages"
