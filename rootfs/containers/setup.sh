#!/bin/sh
# Runs inside the new rootfs. The kernel has the iptables modules but not nftables,
# so Docker must use the legacy iptables tools or it fails to start.
set -e
update-alternatives --set iptables /usr/sbin/iptables-legacy
update-alternatives --set ip6tables /usr/sbin/ip6tables-legacy
