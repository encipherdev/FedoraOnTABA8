#!/usr/bin/env python3
"""Automated Fedora ARM64 UEFI installer for Samsung Galaxy Tab A8 (SM-X200 / SM-X205)."""

from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import tempfile
from pathlib import Path


DEFAULT_ESP_PARTUUID = "5dd282df-eb46-49a0-96a1-28373774d756"
DEFAULT_ROOT_PARTUUID = "a2770201-e36b-4b50-a203-857b44d8fcb8"


def run(cmd: list[str], **kwargs) -> None:
    print("+", " ".join(cmd))
    subprocess.run(cmd, check=True, **kwargs)


def adb(serial: str | None, *args: str) -> None:
    cmd = ["adb"]
    if serial:
        cmd.extend(["-s", serial])
    cmd.extend(args)
    run(cmd)


def adb_output(serial: str | None, *args: str) -> str:
    cmd = ["adb"]
    if serial:
        cmd.extend(["-s", serial])
    cmd.extend(args)
    return subprocess.check_output(cmd, text=True).strip()


def install_firmware(firmware_dir: Path, root_dir: Path) -> None:
    """Copy Tab A8 firmware blobs into /usr/lib/firmware and driver subdirs."""
    fw_dst = root_dir / "usr" / "lib" / "firmware"
    uwe_dst = fw_dst / "uwe5622"
    nvt_dst = fw_dst / "novatek"
    uwe_dst.mkdir(parents=True, exist_ok=True)
    nvt_dst.mkdir(parents=True, exist_ok=True)

    for src in firmware_dir.rglob("*"):
        if not src.is_file():
            continue
        shutil.copy2(src, fw_dst / src.name)
        if "uwe5622" in str(src) or src.name.startswith(("wcn", "wifi_", "bt_")):
            shutil.copy2(src, uwe_dst / src.name)
        if src.name.startswith("nt36523"):
            shutil.copy2(src, nvt_dst / src.name)


def configure_user(root_dir: Path, home_dir: Path, username: str, password: str) -> None:
    """Create a local sudo user (wheel) directly in the offline rootfs."""
    pw_hash = subprocess.check_output(
        ["openssl", "passwd", "-6", "-salt", "gta8salt", password], text=True
    ).strip()

    passwd_file = root_dir / "etc" / "passwd"
    if f"{username}:" not in passwd_file.read_text():
        with passwd_file.open("a") as f:
            f.write(f"{username}:x:1000:1000:{username}:/home/{username}:/bin/bash\n")

    shadow_file = root_dir / "etc" / "shadow"
    if f"{username}:" not in shadow_file.read_text():
        with shadow_file.open("a") as f:
            f.write(f"{username}:{pw_hash}:19900:0:99999:7:::\n")

    group_file = root_dir / "etc" / "group"
    group_txt = group_file.read_text()
    if f"{username}:" not in group_txt:
        group_txt += f"{username}:x:1000:\n"
    lines = []
    for line in group_txt.splitlines():
        if line.startswith("wheel:") and username not in line.split(":")[-1].split(","):
            line = f"{line}{username}" if line.endswith(":") else f"{line},{username}"
        lines.append(line)
    group_file.write_text("\n".join(lines) + "\n")

    user_home = home_dir / username
    user_home.mkdir(parents=True, exist_ok=True)
    os.chown(user_home, 1000, 1000)


def configure_wifi(root_dir: Path, ssid: str, psk: str) -> None:
    """Preconfigure a NetworkManager WPA-PSK Wi-Fi connection."""
    nm_dir = root_dir / "etc" / "NetworkManager" / "system-connections"
    nm_dir.mkdir(parents=True, exist_ok=True)
    nm_file = nm_dir / f"{ssid}.nmconnection"
    nm_file.write_text(
        f"[connection]\nid={ssid}\ntype=wifi\nautoconnect=true\n\n"
        f"[wifi]\nmode=infrastructure\nssid={ssid}\n\n"
        f"[wifi-security]\nkey-mgmt=wpa-psk\npsk={psk}\n\n"
        "[ipv4]\nmethod=auto\n\n[ipv6]\nmethod=auto\n"
    )
    os.chmod(nm_file, 0o600)


def configure_system(root_dir: Path, root_uuid: str, esp_partuuid: str) -> None:
    """Configure modules, fstab, sshd, and dnf kernel protection."""
    (root_dir / "etc" / "modules-load.d" / "gta8.conf").write_text(
        "uwe5622_bsp_sdio\nsprdwl_ng\n"
    )

    (root_dir / "etc" / "fstab").write_text(
        f"UUID={root_uuid} / btrfs subvol=root,compress=zstd:1,x-systemd.device-timeout=0 0 0\n"
        f"UUID={root_uuid} /home btrfs subvol=home,compress=zstd:1,x-systemd.device-timeout=0 0 0\n"
        f"UUID={root_uuid} /var btrfs subvol=var,compress=zstd:1,x-systemd.device-timeout=0 0 0\n"
        f"PARTUUID={esp_partuuid} /boot/efi vfat umask=0077,shortname=winnt 0 2\n"
    )

    wants_dir = root_dir / "etc" / "systemd" / "system" / "multi-user.target.wants"
    wants_dir.mkdir(parents=True, exist_ok=True)
    sshd_link = wants_dir / "sshd.service"
    if not sshd_link.exists() and not sshd_link.is_symlink():
        sshd_link.symlink_to("/usr/lib/systemd/system/sshd.service")

    dnf_conf = root_dir / "etc" / "dnf" / "dnf.conf"
    if dnf_conf.is_file():
        txt = dnf_conf.read_text()
        if "exclude=kernel*" not in txt:
            dnf_conf.write_text(txt.rstrip() + "\nexclude=kernel*\n")

    ucm_src = Path(__file__).resolve().parent / "ucm2"
    if ucm_src.is_dir():
        ucm_dst = root_dir / "usr" / "share" / "alsa" / "ucm2" / "conf.d" / "samsung-gta8"
        ucm_dst.mkdir(parents=True, exist_ok=True)
        for f in ucm_src.iterdir():
            if f.is_file():
                shutil.copy2(f, ucm_dst / f.name)

    wp_src = Path(__file__).resolve().parent / "wireplumber" / "50-alsa-no-suspend.conf"
    if wp_src.is_file():
        wp_dst = root_dir / "etc" / "wireplumber" / "wireplumber.conf.d"
        wp_dst.mkdir(parents=True, exist_ok=True)
        shutil.copy2(wp_src, wp_dst / wp_src.name)

    bt_dir = Path(__file__).resolve().parent / "bt"
    bt_src = bt_dir / "sprd-bt-attach.c"
    bt_svc = bt_dir / "sprd-bt.service"
    if bt_src.is_file() and bt_svc.is_file() and shutil.which("aarch64-linux-gnu-gcc"):
        bt_bin = root_dir / "usr" / "bin" / "sprd-bt-attach"
        run(["aarch64-linux-gnu-gcc", "-O2", str(bt_src), "-o", str(bt_bin)])
        shutil.copy2(bt_svc, root_dir / "etc" / "systemd" / "system" / "sprd-bt.service")
        bt_link = wants_dir / "sprd-bt.service"
        if not bt_link.exists() and not bt_link.is_symlink():
            bt_link.symlink_to("/etc/systemd/system/sprd-bt.service")


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Deploy Fedora ARM64 UEFI onto Samsung Galaxy Tab A8."
    )
    parser.add_argument("--fedora-raw", required=True, type=Path, help="Decompressed Fedora aarch64 .raw disk.")
    parser.add_argument("--kernel-dir", required=True, type=Path, help="Compiled linux-gta8-7.3 directory.")
    parser.add_argument("--firmware-dir", required=True, type=Path, help="Extracted Tab A8 firmware directory.")
    parser.add_argument("--uefi-img", default=None, type=Path, help="Optional Silicium-GTA8 boot.img to flash to boot.")
    parser.add_argument("--user", default="fedora", help="Default sudo user to create (default: fedora).")
    parser.add_argument("--password", default="fedora", help="Password for default user (default: fedora).")
    parser.add_argument("--wifi-ssid", default=None, help="Optional Wi-Fi SSID to preconfigure.")
    parser.add_argument("--wifi-psk", default=None, help="Optional Wi-Fi WPA-PSK passphrase.")
    parser.add_argument("--esp-part", type=int, default=56, help="ESP partition index (default: 56).")
    parser.add_argument("--root-part", type=int, default=57, help="Rootfs partition index (default: 57).")
    parser.add_argument("--esp-partuuid", default=None, help="ESP PARTUUID (auto-detected via blkid if omitted).")
    parser.add_argument("--root-partuuid", default=None, help="Root PARTUUID (auto-detected via blkid if omitted).")
    parser.add_argument("--serial", default=None, help="ADB device serial.")
    args = parser.parse_args()

    if args.esp_part < 49 or args.root_part < 49:
        raise ValueError("Refusing to touch partitions < 49 (Odin/recovery safety).")

    image_path = args.kernel_dir / "arch" / "arm64" / "boot" / "Image"
    dtb_path = args.kernel_dir / "arch" / "arm64" / "boot" / "dts" / "sprd" / "ums512-samsung-gta8.dtb"
    if not image_path.is_file() or not dtb_path.is_file():
        raise FileNotFoundError("Compiled Image or ums512-samsung-gta8.dtb not found in --kernel-dir")

    esp_partuuid = args.esp_partuuid or adb_output(
        args.serial, "shell", f"blkid -s PARTUUID -o value /dev/block/mmcblk0p{args.esp_part}"
    ) or DEFAULT_ESP_PARTUUID
    root_partuuid = args.root_partuuid or adb_output(
        args.serial, "shell", f"blkid -s PARTUUID -o value /dev/block/mmcblk0p{args.root_part}"
    ) or DEFAULT_ROOT_PARTUUID

    loop = subprocess.check_output(["losetup", "-fP", "--show", str(args.fedora_raw)], text=True).strip()
    try:
        root_uuid = subprocess.check_output(
            ["blkid", "-s", "UUID", "-o", "value", f"{loop}p3"], text=True
        ).strip()

        with tempfile.TemporaryDirectory(prefix="fedora_gta8_") as tmp:
            tmp_dir = Path(tmp)
            p1_mnt = tmp_dir / "p1"
            p3_mnt = tmp_dir / "p3"
            p1_mnt.mkdir()
            p3_mnt.mkdir()

            run(["mount", "-o", "ro", f"{loop}p1", str(p1_mnt)])
            grub_efi = tmp_dir / "grubaa64.efi"
            shutil.copy2(p1_mnt / "EFI" / "fedora" / "grubaa64.efi", grub_efi)
            run(["umount", str(p1_mnt)])

            run(["mount", f"{loop}p3", str(p3_mnt)])
            try:
                root_dir = p3_mnt / "root"
                home_dir = p3_mnt / "home"
                run([
                    "make", "-C", str(args.kernel_dir), "ARCH=arm64",
                    "CROSS_COMPILE=aarch64-linux-gnu-",
                    f"INSTALL_MOD_PATH={root_dir}/usr", "modules_install",
                ])
                install_firmware(args.firmware_dir, root_dir)
                configure_user(root_dir, home_dir, args.user, args.password)
                configure_system(root_dir, root_uuid, esp_partuuid)
                if args.wifi_ssid and args.wifi_psk:
                    configure_wifi(root_dir, args.wifi_ssid, args.wifi_psk)
                run(["sync"])
            finally:
                run(["umount", str(p3_mnt)])

            gz_path = tmp_dir / "fedora_p3.img.gz"
            with gz_path.open("wb") as out:
                run(["gzip", "-1", "-c", f"{loop}p3"], stdout=out)

            grub_cfg = tmp_dir / "grub.cfg"
            grub_cfg.write_text(
                'set timeout=1\nset default=0\n\n'
                'menuentry "Fedora 43 (Linux 7.3.8 GTA8)" {\n'
                '    devicetree /ums512-samsung-gta8.dtb\n'
                f'    linux /Image root=PARTUUID={root_partuuid} '
                'rootflags=subvol=root rootwait rw cma=256M selinux=0 console=tty1 efi=noruntime\n'
                '}\n'
            )

            adb(args.serial, "shell", f"mkdir -p /tmp/p56 && mount -t vfat /dev/block/mmcblk0p{args.esp_part} /tmp/p56")
            adb(args.serial, "push", str(gz_path), "/tmp/p56/fedora_p3.img.gz")
            adb(args.serial, "shell", f"gzip -dc /tmp/p56/fedora_p3.img.gz | dd of=/dev/block/mmcblk0p{args.root_part} bs=4194304 && sync && rm -f /tmp/p56/fedora_p3.img.gz")
            adb(args.serial, "shell", "mkdir -p /tmp/p56/EFI/BOOT /tmp/p56/EFI/fedora")
            adb(args.serial, "push", str(grub_efi), "/tmp/p56/EFI/BOOT/BOOTAA64.EFI")
            adb(args.serial, "push", str(grub_efi), "/tmp/p56/EFI/fedora/grubaa64.efi")
            adb(args.serial, "push", str(grub_cfg), "/tmp/p56/EFI/BOOT/grub.cfg")
            adb(args.serial, "push", str(grub_cfg), "/tmp/p56/EFI/fedora/grub.cfg")
            adb(args.serial, "push", str(image_path), "/tmp/p56/Image")
            adb(args.serial, "push", str(dtb_path), "/tmp/p56/ums512-samsung-gta8.dtb")
            adb(args.serial, "shell", "sync && umount /tmp/p56")
            if args.uefi_img:
                adb(args.serial, "push", str(args.uefi_img), "/tmp/boot_uefi.img")
                adb(args.serial, "shell", "dd if=/tmp/boot_uefi.img of=/dev/block/by-name/boot bs=4096 && sync && rm -f /tmp/boot_uefi.img")
            adb(args.serial, "shell", "reboot")
    finally:
        run(["losetup", "-d", loop])


if __name__ == "__main__":
    main()
