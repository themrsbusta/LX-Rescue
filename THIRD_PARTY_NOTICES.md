# Third-party notices

LX-Rescue's original project code is copyright © 2026 Panthera Research and is licensed under the MIT License in [`LICENSE`](LICENSE). The MIT license applies only to original Panthera Research code. It does not replace, extend, or relicense the terms of components included in the bootable image.

## Kernel and Alpine userspace

| Component | Version in v0.1.0 | License | Source reference |
|---|---|---|---|
| Linux kernel and matching modules | `6.18.60-0-lts` (Alpine package `linux-lts 6.18.60-r0`) | GPL-2.0-only, with file-specific notices and the Linux syscall exception where applicable | [Linux 6.18.60 source](https://cdn.kernel.org/pub/linux/kernel/v6.x/linux-6.18.60.tar.xz); pinned Alpine `aports` tree in [`licenses/alpine-source-refs.tsv`](licenses/alpine-source-refs.tsv); configuration in [`configs/alpine-kernel.config`](configs/alpine-kernel.config) |
| Alpine Linux base | `3.24.4` x86_64 | Per-package terms; Alpine itself does not impose one license on every package | [Alpine release source](https://alpinelinux.org/downloads/); package records in [`licenses/alpine-packages.tsv`](licenses/alpine-packages.tsv) |
| BusyBox | `1.37.0-r31` | GPL-2.0-only | [BusyBox](https://busybox.net/); pinned Alpine source commit in [`licenses/alpine-source-refs.tsv`](licenses/alpine-source-refs.tsv) |
| musl libc | `1.2.6-r3` | MIT | [musl](https://musl.libc.org/); pinned Alpine source commit in [`licenses/alpine-source-refs.tsv`](licenses/alpine-source-refs.tsv) |
| Dropbear | `2026.91-r0` | MIT-style | [Dropbear](https://matt.ucc.asn.au/dropbear/dropbear.html); pinned Alpine source commit in [`licenses/alpine-source-refs.tsv`](licenses/alpine-source-refs.tsv) |
| OpenSSH SFTP server | `10.3_p1-r2` | `SSH-OpenSSH` (upstream OpenSSH license) | [OpenSSH portable](https://www.openssh.com/portable.html); exact license text is in [`licenses/texts/openssh-LICENCE.txt`](licenses/texts/openssh-LICENCE.txt) |
| curl and libcurl | `8.23.0-r0` | `curl` (upstream curl license) | [curl source](https://github.com/curl/curl/tree/curl-8_23_0); exact license text is in [`licenses/texts/curl-COPYING.txt`](licenses/texts/curl-COPYING.txt) |
| Linux firmware | `20260519-r0` | `custom`; file-specific redistribution notices | [Upstream source tag](https://gitlab.com/kernel-firmware/linux-firmware/-/tree/20260519); [`WHENCE`](licenses/firmware/linux-firmware-20260519-WHENCE) and applicable original license files under [`licenses/firmware/text/`](licenses/firmware/text/) |

The complete Alpine guest package inventory contains the exact package versions, Alpine-recorded license expressions, upstream project URLs, source artifact names, and SHA-256 values. `licenses/alpine-source-refs.tsv` pins the Alpine `aports` source commit for each package. For the packages installed from the Alpine mini-rootfs, the exact package commit and origin are taken from its installed package database. The package recipe at the pinned source tree identifies the source archive and any Alpine patches.

The package inventory includes Alpine base-layout components, BusyBox, musl, Dropbear, curl, OpenSSH SFTP, kmod, compression libraries, TLS libraries, and their runtime dependencies. Their license expressions are intentionally kept per package in the TSV instead of being collapsed into the Panthera MIT license. SPDX full texts used for standard licenses are included under [`licenses/texts/`](licenses/texts/). The non-SPDX Alpine identifiers `curl` and `SSH-OpenSSH` retain their upstream texts. The matching Linux `COPYING`, GPL-2.0 preferred license text, and syscall exception note are included in [`licenses/kernel/`](licenses/kernel/).

## Firmware notices

The initramfs redistributes 45 firmware files from Alpine's signed Linux firmware package. [`licenses/firmware-licenses.tsv`](licenses/firmware-licenses.tsv) maps every file path and SHA-256 to its exact statement in the matching upstream `WHENCE` file. The package's `WHENCE`, general `LICENSE`, and the five license files referenced by the selected firmware are included under `licenses/firmware/`. The original firmware notices and redistribution terms remain applicable; firmware is not relicensed by Panthera Research.

## iPXE

The PXE chainloader uses unmodified upstream iPXE `2.0.0` x86_64 binaries `undionly.kpxe` and `snponly.efi`. Their SHA-256 values, upstream release commit `12798ec29aa8a64d8675c4378b99f5fe28447afb`, and the complete matching source archive are in [`vendor/ipxe/2.0.0/`](vendor/ipxe/2.0.0/). Upstream `COPYING`, `COPYING.GPLv2`, and `COPYING.UBDL` are included. File-specific license declarations are preserved in the source archive. The source archive is distributed with both the source repository and the release package.

## Deployment host dependencies

The deployment script uses the host's `dnsmasq-base`, OpenSSL, Python 3, and systemd. Those host packages are installed from the host distribution's configured signed repositories when needed; they are not bundled in LX-Rescue's release package. The QEMU test tools are development dependencies and are not part of the rescue guest.

## Corresponding source availability

The exact Linux, Alpine package, firmware, and iPXE source references are included in this repository and in the release package. Alpine package references identify the exact `aports` commit and package origin; the pinned recipe provides the upstream source URL, expected source hash, and any patches. The complete iPXE source snapshot is included directly. No separate written offer is relied upon in place of those public source references.

## License texts

Included text files cover the standard SPDX license expressions present in the package inventory: GPL-2.0, LGPL-2.1, LGPL-3.0, MIT, BSD-2-Clause, BSD-3-Clause, ISC, Zlib, MPL-2.0, Apache-2.0, 0BSD, and NCSA. `GPL-2.0-only` and `GPL-2.0-or-later` use the same GPL version 2 text; the expression in each component's metadata determines whether later versions are permitted. `Public-Domain` entries retain the original source notice and are identified as such in the package inventory and firmware `WHENCE` data.
