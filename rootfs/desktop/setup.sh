#!/bin/sh
# Runs inside the new rootfs. Installs Firefox ESR from Mozilla's APT repository (key, source and
# pin are in files/etc/apt; key fingerprint 35BAA0B33E9EB396F59CA838C0BA5CE6DC6315A3).
set -e
apt-get update
apt-get install -y --no-install-recommends firefox-esr
