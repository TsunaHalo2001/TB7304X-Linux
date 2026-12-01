# Linux for the Lenovo Tab 7 Essential (TB-7304X)

Builds a Debian 12 ROM with Linux 6.1 for the TB-7304X (MT8735D / MT6735M). This is a work in progress: read [what works](#what-works) before flashing.

> **Flashing erases everything in Android's user data partition.** It also unlocks the bootloader. You do this at your own risk. It has only been tested on one tablet, so yours may behave differently.

> **This targets one exact hardware variant:** the panel is `nt51021b_dsi_vdo_gx`. The stock software also supports other panels; those aren't handled here. Use this as a starting point if your tablet differs.

## What works

| Hardware | Status |
|---|---|
| eMMC storage, USB networking (SSH) | ✅ |
| Wi-Fi | ✅ needs Android's `system` and `nvdata` partitions intact. Power save is on: about 33 mA less, about 50 ms more ping time when idle |
| Charger, plug detection | ✅ plugging or unplugging wakes the tablet from suspend |
| Battery voltage and current | ✅ current is the charge counter's average over 20 s |
| Battery temperature | ✅ uses the vendor's sensor table, not calibrated |
| Battery percentage | ✅ counted with the power chip's charge counter; starts from the voltage on first boot, then carries over reboots. Uses the design capacity (3515 mAh), not the battery's measured capacity |
| Power key, volume keys, power-off | ✅ with USB connected, power-off restarts the tablet instead (not yet tested on the tablet) |
| Indicator LED | ✅ on with USB plugged in, off when unplugged; off at full is untested |
| Vibration | ✅ motor on the power chip's vibrator output; buzzes on on-screen keyboard taps, notifications, alarms and closing a window. Vibration only by default, no feedback sounds (change in Phosh quick settings) |
| Screen | ✅ native DRM driver, backlight; the panel's power is off while the screen is off |
| Desktop | ✅ Phosh, on-screen keyboard, Wi-Fi panel, Firefox. The screen never blanks by itself |
| Firefox | ✅ Firefox ESR from Mozilla's own APT repository, with the JavaScript JIT on. Debian 12's build crashes whenever the JIT is on, which made JavaScript about 17 times slower. Pages are drawn on the CPU: Firefox's GPU renderer needs OpenGL ES 3.0 and the Mali-T720 has 2.0. WebGL works. No hardware video decoding in Firefox |
| GPU | ✅ Mali-T720 through Panfrost and Mesa, OpenGL ES 2.0, 200-450 MHz with automatic scaling |
| Touchscreen | ✅ Goodix, 5 points |
| Accelerometer | ✅ BMA255, rotation through `iio-sensor-proxy` |
| Real-time clock | ✅ keeps time while powered off |
| CPU | ✅ all 4 cores, 364-1092 MHz with automatic scaling. Runs hotter than stock at the top speed: about 85 °C after 30 minutes of full load |
| Temperature | ✅ chip sensor with factory calibration. CPU and GPU slow down at 85 °C, shutdown at 105 °C (shutdown not exercised) |
| microSD, USB host | Untested. The card-detect line is set as in the stock firmware, so an empty slot reads as empty |
| Bluetooth | ✅ pairing and on/off from Settings, receiving files while the Bluetooth panel is open. Headphones, keyboards and sending files untested |
| Speaker | ✅ through PipeWire, 48 kHz, clean with music at full desktop volume. Output gain is fixed at -2 dB, the level stock Android was seen using, and the driver refuses anything louder. No output calibration yet, so clicks or hum are possible. Lollypop is the music player |
| Headphones | ✅ detected on the jack: plugging in cuts the speaker amplifier and gain first, unplugging brings the speaker back. Full desktop volume is a comfortable level chosen by ear, clean, and can be changed through the `phones_gain` and `phones_dl_gain` module settings. The volume bar is shared with the speaker, so unplugging at 100% plays the speaker at full volume. Headset microphones not handled |
| Microphone | ✅ built-in microphone, voice clear in Sound Recorder. Preamp at its maximum, 30 dB; `mic_gain` (module setting of `mt6735-audio`, 0-5 in 6 dB steps) lowers it. Recording at 44.1 kHz stereo gets full-scale spikes from PipeWire, so Sound Recorder is set to mono; other apps recording in that format are affected |
| Suspend | 🟡 suspend to idle (`systemctl suspend`) with MediaTek's power manager code: all four CPU cores and their cluster are powered off, memory self-refreshes, and the 26 MHz crystal and the power chip go to sleep. The power key, plugging or unplugging the charger, and a clock alarm wake it; Wi-Fi and USB networking come back. Measured on the charger: MediaTek's deep idle draws about 21 mA less than plain suspend to idle, cutting the panel's power about 8 mA more, powering the CPUs off about 29 mA more, and MediaTek's suspend code with the stock power-chip sleep settings about 20 mA more; the unused camera and video power domains are off. On battery, one 15.7 hour suspend with Wi-Fi connected drained 7.7 mA on average (3% of the battery), about 19 days of standby from full. Wi-Fi is switched off while suspended, which adds 5 seconds to going to sleep, and reconnects about 5 seconds after wake. Waking turns the screen on. On battery the tablet suspends after 3 minutes without touch (the screen goes off after 2), or when the power key is pressed; on the charger it stays awake. It doesn't suspend while an app asks it not to, such as music playing |
| Containers | ✅ Docker with bridge networking, port publishing, memory and process limits, pause. Uses the legacy iptables tools, since the kernel has no nftables. The Docker service takes about 100 MB of RAM and starts at boot; turn it off with `sudo systemctl disable --now docker docker.socket`. The user `tablet` is in the `docker` group, which amounts to root access. Use small arm64 images |
| Kubernetes | ✅ as a k3s agent (worker node) joined to a k3s server on another computer, tested with k3s v1.37.2: cluster network over Wi-Fi, Services and load balancing, CPU and memory limits, health checks, draining the node. k3s isn't included. Install the agent with `--flannel-iface mt6625_0`, after turning Docker off with `sudo systemctl disable --now docker docker.socket containerd`, since k3s brings its own container runtime. The agent uses about 320 MB of RAM, so don't run the k3s server on the tablet. [`examples/k3s-whoami.yaml`](examples/k3s-whoami.yaml) is a test deployment spread over the nodes |
| Video decoding | ✅ H.264 in hardware up to 1920×1088 (Baseline, Main and High profiles, progressive and interlaced) through V4L2, used by GStreamer's `v4l2slh264dec`. `play-video FILE` plays MP4, MKV, WebM, MPEG-TS or raw H.264 fullscreen with zero copy to the compositor: 1080p at 30 fps uses about half of one CPU core. Sound with `PLAY_AUDIO=1 play-video FILE`, tested in sync. 129 of the 135 ITU-T conformance streams decode identically to the reference; slice groups and SP slices (Baseline and Extended profile features) are refused. Apps built on GStreamer's `playbin` get the hardware decoder too, but GStreamer 1.22 then copies and converts every frame on the CPU, which is too slow for 1080p. No deinterlacing, so interlaced video shows combing. Other codecs run on the CPU |
| Cameras | ✅ rear GC2375 and front SP2509, both 2 MP, through libcamera 0.8 (built from source) and its software ISP. Apps get the sensors' full rate: 30.2 fps (rear) and 30.9 fps (front) at 1596×1200, using about two CPU cores for turning the raw image into colour. Sizes up to 800×600 are binned from the whole sensor instead of cropped, at a quarter of the work. The `Camera` app works in portrait and landscape (it follows Phosh's screen rotation: controls move to the side, the preview stays upright for both cameras and comes back about 0.2 s after a turn, and photos and videos are saved the way the tablet is held). It previews either camera (the front one mirrored), saves photos to `~/Pictures/Camera`, and records video: 600×800 (800×600 in landscape) H.264 at 30 fps with sound (AAC, 48 kHz mono, boosted 12 dB with a limiter) to `~/Videos/Camera`, about 2.5 of the 4 cores and 3 Mbit/s. Recording joins and leaves the running preview, so it starts at once and the preview never stops. Its viewer shows photos and videos, and plays videos inside the app with the hardware decoder (pause, back). GStreamer apps can use `libcamerasrc`, and `cam -l` lists the cameras. Fixed focus, no flash |
| GPS, FM, modem | ❌ not yet |

The tablet's normal position is with the USB port on top. It boots into Phosh as the user `tablet`, with the password you chose at build time; SSH works as well.

## Build

Needs Linux and about 12 GB free. The kernel is compiled inside a Debian 12 container (`kernel/Containerfile`), so it builds whatever the host's OpenSSL version; that needs podman or docker. `build.py` checks the tools and tells you what to install:

```sh
# Debian/Ubuntu
sudo apt install git podman gcc-aarch64-linux-gnu debootstrap qemu-user-static e2fsprogs
# Arch
sudo pacman -S git podman aarch64-linux-gnu-gcc debootstrap qemu-user-static e2fsprogs
```

```sh
python3 -m venv .venv && . .venv/bin/activate
pip install -r requirements.txt
./build.py
```

`./build.py --no-container` compiles the kernel with the host's own tools instead (add `make flex bison bc dtc` and OpenSSL 3 headers). That fails on hosts with OpenSSL 4: Linux 6.1's `certs/extract-cert` uses OpenSSL's ENGINE API, which OpenSSL 4 removed.

It asks for a root password and, optionally, a Wi-Fi network. The rootfs step asks for `sudo`. The result is in `out/`.

`out/userdata.img` holds your password and Wi-Fi details, so don't share it.

## Flash

For a full-Linux layout (merges Android's 4.3 GB `system` and 400 MB `cache` into `userdata` for a single ~14.4 GB `/` partition):

```sh
./flash.py --extract-firmware   # once on a stock tablet: saves the 4 Wi-Fi blobs into firmware/
./build.py                      # bakes firmware/ into the rootfs image
./flash.py                      # backs up stock partitions + GPT, repartitions, and flashes
```

If `firmware/` is not populated (or you pass `--keep-android-layout`), `./flash.py` leaves the stock Android partition table untouched and first boot reads the Wi-Fi blobs from Android's `system` partition.

It saves a backup in `backup-<date>/`, unlocks the bootloader, and writes the ROM. **Keep that backup:** `nvdata` and `nvram` hold your tablet's calibration, and `pgpt.bin` / `sgpt_*.bin` let you revert the partition table with `./flash.py --restore-gpt backup-<date>`.

To reach BROM mode: power off, hold Volume Up + Volume Down, and plug in USB.

## First boot

Give it about a minute. It generates SSH keys, grows the filesystem to the whole partition, and copies the Wi-Fi firmware and your tablet's MAC address from its own Android partitions. Wi-Fi starts about 35 seconds after boot.

On your computer, give the USB network interface the address `192.168.42.1/24`, then:

```sh
ssh root@192.168.42.2
```

**Set up Wi-Fi later** from the top panel (hold the Wi-Fi button), or with `nmtui` or `nmcli`. Wi-Fi starts about 35 seconds after boot, so the panel looks empty until then.

**Useful commands:** `screen on|off|0-1023` sets the backlight, `upower -d` shows the battery, `monitor-sensor` shows the rotation, `cat /sys/class/thermal/thermal_zone*/temp` shows the temperatures. One press of the power key locks, turns the screen off and, on battery, suspends; the next press wakes it. Shut down with `sudo poweroff`.

## Known problems

- **Memory:** 871 MB of RAM, plus compressed swap. Firefox with a few tabs fits; more than that gets slow. uBlock Origin is too big: building its filter lists at start-up takes Firefox's extension process to about 400 MB, the kernel kills it, and it starts again in a loop that can freeze the tablet.

## Troubleshooting

- **Bluetooth uses a placeholder address or weak radio settings:** the factory record wasn't copied. Check `/lib/firmware/nvram/BT_Addr` and `dmesg | grep -i "factory record"`.
- **Bluetooth doesn't start:** Bluetooth starts after Wi-Fi. If a start was cut short (a hang or a forced reset), the next boot retries once; after two in a row it waits for `mt6625-wifi bt-start force`. If Bluetooth is up but off, it was switched off in Phosh, which is remembered across reboots.
- **Wi-Fi doesn't start:** check `dmesg | grep -i firmware`. If firmware copying failed, it retries on the next boot. If a start hung, the next boot skips Wi-Fi: run `mt6625-wifi start force`.
- **Doesn't boot:** enter BROM mode and restore the original with `mtk w boot backup-<date>/boot.bin`.
- **Back to Android:** this ROM erased Android's user data, and doesn't restore it. Restoring the `boot` backup brings Android back, but it may need a factory reset to start.

## Development

| Path | What it holds |
|---|---|
| `kernel/base.txt` | Upstream kernel and pinned commit |
| `kernel/patches/` | Our changes, one patch per area |
| `kernel/areas.txt` | Which patch each kernel path belongs to |
| `rootfs/<feature>/` | `files/` to copy, `packages.txt` to install, `enable.txt` services to enable, `setup.sh` to run inside the new system |
| `initramfs/init` | Mounts the root filesystem |
| `examples/` | Files to use on a running tablet, not part of the build |

Each build step runs on its own: `./build.py kernel`, `rootfs` or `boot`.

**Kernel work:** edit in `work/linux`, build with `./build.py kernel boot`, then save with `tools/export_patches.py`. New paths need a line in `kernel/areas.txt`.

**Adding a feature:** create a `rootfs/<feature>/` folder. Nothing in the build code needs to change. For something to run once on first boot, add an executable to `usr/local/lib/tb7304x/firstboot.d/`.

## Licence

See [LICENSE](LICENSE). The Wi-Fi firmware isn't included: it stays on your tablet and belongs to MediaTek.
