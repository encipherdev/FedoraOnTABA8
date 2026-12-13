# FedoraOnTABA8

Automated **Fedora Linux ARM64 (UEFI)** pipeline for **Samsung Galaxy Tab A8 (`SM-X200` / `SM-X205`, Unisoc T618 `ums512`)**.

Boots pure **Fedora 43 (`aarch64`)** via **[Silicium-GTA8](https://github.com/encipherdev/Silicium-GTA8)** UEFI + **GRUB2 (`BOOTAA64.EFI`)** + **[Linux 7.3.8 (`linux-7.3-ums512`)](https://github.com/encipherdev/linux-7.3-ums512)**.

## Hardware Status
| Component | Status | Notes |
| --- | --- | --- |
| CPU (8-core SMP + DVFS) | Working | `2x Cortex-A75 + 6x Cortex-A55` |
| GPU (Mali-G52 `panfrost`) | Working | Wayland + KDE Plasma Desktop / Mobile |
| Display & Touchscreen | Working | `nt36523b` / `hx83102e` |
| Wi-Fi & Bluetooth (`UWE5622`) | Working | `uwe5622_bsp_sdio`, `sprdwl_ng`, `sprdbt_tty` + `sprd-bt-attach` |
| Audio (`aw882xx` + `SC2730`) | Working | Quad speakers (`0 dB` UCM2) + 3.5mm headphones + PipeWire no-suspend |
| Storage (eMMC HS400 + MicroSD) | Working | Btrfs rootfs + FAT32 ESP |
| USB OTG Host & 15W USB-PD | Working | `musb-sprd` + `SGM41542` + `SC2730` |

## Safety
- **Odin & OrangeFox Safe**: Never modifies partitions `< 49` (`sboot`, `splloader`, `uboot`, `recovery`, `efs`, `persist`).
- Uses `mmcblk0p56` (FAT32 ESP) for `GRUB2` + `Image` + `ums512-samsung-gta8.dtb` and `mmcblk0p57` (Btrfs) for Fedora rootfs.

## Prerequisites
1. **Build the UEFI-enabled Linux 7.3.8 kernel**:
   ```bash
   git clone https://github.com/encipherdev/linux-7.3-ums512.git linux-gta8-7.3
   cd linux-gta8-7.3
   make ARCH=arm64 CROSS_COMPILE=aarch64-linux-gnu- gta8_defconfig
   make -j$(nproc) ARCH=arm64 CROSS_COMPILE=aarch64-linux-gnu- Image dtbs modules
   ```
   > Tip: Embed touchscreen/audio firmware in `CONFIG_EXTRA_FIRMWARE` (with `CONFIG_FW_LOADER_USER_HELPER_FALLBACK=n`) to avoid a 60s userspace firmware fallback delay during early boot.
2. **Download & decompress a Fedora 43 `aarch64` disk image** (e.g. `Fedora-KDE-Mobile-Disk-43-1.6.aarch64.raw.xz` or Fedora Workstation/KDE Desktop raw image).
3. **Extract stock firmware blobs** from your tablet's `/vendor/firmware` and `/vendor/etc/wcn` (`wcnmodem.bin`, `wifi_board_config.ini`, `nt36523b*`, `aw882xx*`, `hx83102e*`) into a local directory (e.g. `./firmware`).
4. **Boot the tablet into OrangeFox Recovery** with `mmcblk0p56` (FAT32 ESP) and `mmcblk0p57` (Btrfs target) prepared.

## Deploy
```bash
sudo python3 fedora_on_taba8.py \
  --fedora-raw /path/to/Fedora-43.aarch64.raw \
  --kernel-dir /path/to/linux-gta8-7.3 \
  --firmware-dir /path/to/firmware \
  --uefi-img /path/to/boot_silicium.img \
  --user fedora --password changeme \
  --wifi-ssid "MyWiFi" --wifi-psk "MyPassword"
```

## Notes
- `dnf update` on Fedora is safe: `fedora_on_taba8.py` adds `exclude=kernel*` to `/etc/dnf/dnf.conf`, and `GRUB2` boots `/Image` + `/ums512-samsung-gta8.dtb` directly from the ESP (`mmcblk0p56`).
- Connect via SSH over Wi-Fi (`ssh <user>@<tablet-ip>`) once booted.
