#!/bin/sh
# Runs inside the new rootfs. Builds libcamera 0.8.0 into /usr/local: Debian 12 ships 0.0.3,
# which has no software ISP. The patch adds the MT6735 capture driver to the simple pipeline,
# gain/black-level helpers for the two sensors, and a half-size output that bins 2x2 instead
# of cropping (whole field of view at a quarter of the work, used for video). The image is debayered on the CPU; the
# GPU path (-Dsoftisp-gpu) works on this Mali-T720 but is about 6 times slower.
# Build tools that were not installed before are removed again afterwards.
set -e
TAG=v0.8.0
COMMIT=df8e348d64b4932a0676256ed24f0da3ee9438bc
DEPS="git g++ meson ninja-build pkg-config openssl python3-yaml python3-ply python3-jinja2
	libyaml-dev libudev-dev libgnutls28-dev libevent-dev libdrm-dev libdw-dev libunwind-dev
	libgstreamer1.0-dev libgstreamer-plugins-base1.0-dev"
NEW=""
for p in $DEPS; do dpkg -s "$p" >/dev/null 2>&1 || NEW="$NEW $p"; done
# debootstrap leaves no package lists behind
apt-get update
apt-get install -y --no-install-recommends $DEPS

SRC=/tmp/libcamera
rm -rf $SRC
git clone --quiet --depth 1 --branch $TAG https://git.libcamera.org/libcamera/libcamera.git $SRC
[ "$(git -C $SRC rev-parse HEAD)" = $COMMIT ] || { echo "libcamera $TAG is not $COMMIT"; exit 1; }
git -C $SRC apply /usr/local/src/libcamera/tb7304x.patch
meson setup $SRC/build $SRC --prefix=/usr/local --buildtype=release \
	-Dpipelines=simple -Dipas=softisp -Dsoftisp-gpu=disabled -Dgstreamer=enabled \
	-Dcam=enabled -Dqcam=disabled -Dv4l2=enabled -Dpycamera=disabled -Ddocumentation=disabled \
	-Dtest=false -Dlc-compliance=disabled -Dtracing=disabled
ninja -C $SRC/build
meson install -C $SRC/build --no-rebuild
ldconfig
rm -rf $SRC

[ -n "$NEW" ] && apt-get purge -y --autoremove $NEW
