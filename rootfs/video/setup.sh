#!/bin/sh
# Runs inside the new rootfs. Builds the dmabuftag GStreamer element from
# /usr/local/src/gst-dmabuftag: GStreamer 1.22's waylandsink only takes NV12 from the
# hardware decoder when the caps carry memory:DMABuf, which v4l2slh264dec doesn't set.
# The compiler and headers are removed again afterwards.
set -e
DEPS="gcc libc6-dev pkg-config libgstreamer1.0-dev libgstreamer-plugins-base1.0-dev"
# debootstrap leaves no package lists behind
apt-get update
apt-get install -y --no-install-recommends $DEPS
PLUGINS=$(pkg-config --variable=pluginsdir gstreamer-1.0)
gcc -O2 -fPIC -shared -o "$PLUGINS/libgstdmabuftag.so" /usr/local/src/gst-dmabuftag/gstdmabuftag.c \
	$(pkg-config --cflags --libs gstreamer-base-1.0 gstreamer-allocators-1.0)
apt-get purge -y --autoremove $DEPS
