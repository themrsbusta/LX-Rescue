# Changelog

## 0.2.1 — Read-only SSHFS support

- Added the FUSE module from the exact Alpine 6.18.60-0-lts module tree and validate its kernel ABI during image assembly.
- Load FUSE automatically at boot and provide /dev/fuse as root-only character device 10:229.
- Document on-demand apk add fuse3 sshfs provisioning for temporary, read-only SFTP mounts; no FUSE userspace packages are added to the base image.
- Keep all changes in RAM; reboot clears provisioned packages and mounts. Preserve the 0.2.0 release assets and tag.
- Activate 0.2.1 as the PXE default after explicit operator authorization; confirm automatic FUSE loading and read-only SSHFS on the physical i5 client.

## 0.2.0 — On-demand Alpine packages

- Retained prebuilt Alpine apk-tools, the installed package database, official signing keys, and v3.24 main/community repositories in the RAM initramfs.
- Added on-demand `apk update` and `apk add lscpu`; installed tools and index caches disappear after reboot.
- Preserved the complete network-driver coverage and reused the matching prebuilt Alpine kernel, modules, firmware, BusyBox, musl, and Dropbear.
- Fixed HTTPS discovery for clients behind private routed subnets; callback source and reported client addresses are recorded separately, and reported SSH keys remain explicitly unverified.
- Deployment continues to update old versioned PXE boot-script paths to the active image without changing the existing DHCP service.

## Unreleased

- Install the rendered `boot.ipxe` as TFTP `autoexec.ipxe` too, providing a global fallback for iPXE clients whose DHCP chain-class rule is missed.

## 0.1.2 — Generic network-driver fallback

- Added a full network-module fallback for no-interface boots. Later HTTP logs showed the photographed physical boot had actually downloaded v0.1.0, so v0.1.2 hardware acceptance remains pending.
- Kept device-alias matching as the first startup path, then added a fallback that attempts every Ethernet, network-bus, and virtual-NIC module included from the matching Alpine kernel tree when no interface appears.
- Added boot diagnostics for PCI Ethernet-class devices and enumerated USB devices if the full driver pass still finds no interface.
- Retained all 242 Ethernet modules, 28 USB/PC Card bus-support modules, two virtual-network transports, their dependencies, and the 101 referenced firmware files.
- Reused verified prebuilt components; no kernel or component compilation and no machine-specific driver list.
- Physical hardware confirmation is still pending; this version does not claim the reported PC has passed.

## 0.1.1 — Network access gateway

- Expanded the initramfs to include all 242 Ethernet modules shipped in the exact matching Alpine `6.18.60-0-lts` module tree, plus 28 USB/PC Card bus modules, two virtual-network transports, their dependency closure, and 101 required firmware files.
- Added automatic bus-modalias matching, aliasless compatibility fallbacks, and repeated device scans so USB Ethernet adapters can enumerate before driver matching.
- Added explicit `af_packet` loading, required by BusyBox `udhcpc` to exchange Ethernet DHCP frames.
- Gzip-compressed the prebuilt modules with the kernel's enabled module decompressor; the smaller RAM footprint allows BIOS and UEFI boots with 256 MiB.
- Configured DHCP independently on every detected Ethernet interface and made callback failures non-blocking for root/password SSH.
- Kept the image focused on remote access: no storage or filesystem drivers, automatic disk mounting, or disk writes are included.
- Reused the signature-verified Alpine prebuilt kernel and packages; no kernel or component recompilation was performed.
- Added 256 MiB QEMU network-adapter coverage and refreshed PXE deployment templates and component/license inventories.
- Preserved the v0.1.0 release assets and tag.

## 0.1.0 — Initial public release

- Added an x86_64 PXE-bootable, RAM-only Alpine Linux rescue environment.
- Added BIOS PXE and UEFI PXE/HTTP Boot using prebuilt iPXE binaries.
- Added automatic Ethernet module loading, DHCP, and HTTPS client discovery.
- Added boot-time root/password SSH, remote commands, and SFTP.
- Added external tool execution from RAM without a guest package manager.
- Added selected storage and filesystem modules with no automatic disk mounting.
- Added a locked public base image and per-deployment password/CA personalization.
- Added source, deployment templates, tests, validation notes, checksums, and third-party license references.
- Added a verified corresponding-source asset for GPL/LGPL components and iPXE, with pinned Alpine recipes, upstream source archives, patches, configurations, notices, and checksums. The originally published binary asset and `v0.1.0` tag are unchanged.
