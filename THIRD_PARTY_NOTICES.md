# Third-party notices

LX-Rescue's original project code is copyright © 2026 Panthera Research and is licensed under the MIT License in [`LICENSE`](LICENSE). The MIT license applies only to original Panthera Research code. It does not replace, extend, or relicense the terms of components included in the bootable image.

## Kernel and Alpine userspace

| Component | Version in v0.1.0 | License | Source reference |
|---|---|---|---|
| Linux kernel and matching modules | `6.18.60-0-lts` (Alpine package `linux-lts 6.18.60-r0`) | GPL-2.0-only for the kernel as a whole, with file-specific SPDX notices and the Linux syscall exception where applicable | `linux-6.18.tar.xz` plus the matching `patch-6.18.60.patch.xz`, the pinned Alpine recipe, patches and configs are in the corresponding-source asset; pinned `aports` commit in [`licenses/alpine-source-refs.tsv`](licenses/alpine-source-refs.tsv); effective config in [`configs/alpine-kernel.config`](configs/alpine-kernel.config) |
| Alpine Linux base | `3.24.4` x86_64 | Per-package terms; Alpine itself does not impose one license on every package | [Alpine release source](https://alpinelinux.org/downloads/); package records in [`licenses/alpine-packages.tsv`](licenses/alpine-packages.tsv) |
| BusyBox | `1.37.0-r31` | GPL-2.0-only | [BusyBox](https://busybox.net/); pinned Alpine source commit in [`licenses/alpine-source-refs.tsv`](licenses/alpine-source-refs.tsv) |
| musl libc | `1.2.6-r3` | MIT | [musl](https://musl.libc.org/); pinned Alpine source commit in [`licenses/alpine-source-refs.tsv`](licenses/alpine-source-refs.tsv) |
| Dropbear | `2026.91-r0` | MIT for the main project code; bundled and imported files retain their own notices | [Dropbear](https://matt.ucc.asn.au/dropbear/dropbear.html); the pinned Alpine recipe, patches, matching source archive and license-bearing files are in the corresponding-source asset |
| OpenSSH SFTP server | `10.3_p1-r2` | `SSH-OpenSSH` (upstream OpenSSH license) | [OpenSSH portable](https://www.openssh.com/portable.html); exact license text is in [`licenses/texts/openssh-LICENCE.txt`](licenses/texts/openssh-LICENCE.txt) |
| curl and libcurl | `8.23.0-r0` | `curl` (upstream curl license) | [curl source](https://github.com/curl/curl/tree/curl-8_23_0); exact license text is in [`licenses/texts/curl-COPYING.txt`](licenses/texts/curl-COPYING.txt) |
| Linux firmware | `20260519-r0` | `custom`; file-specific redistribution notices | [Upstream source tag](https://gitlab.com/kernel-firmware/linux-firmware/-/tree/20260519); [`WHENCE`](licenses/firmware/linux-firmware-20260519-WHENCE) and applicable original license files under [`licenses/firmware/text/`](licenses/firmware/text/) |

The complete Alpine guest package inventory contains the exact package versions, Alpine-recorded license expressions, upstream project URLs, source artifact names, and SHA-256 values. `licenses/alpine-source-refs.tsv` pins the Alpine `aports` source commit for each package. For the packages installed from the Alpine mini-rootfs, the exact package commit and origin are taken from its installed package database. The package recipe at the pinned source tree identifies the source archive and any Alpine patches.

The package inventory includes Alpine base-layout components, BusyBox, musl, Dropbear, curl, OpenSSH SFTP, kmod, compression libraries, TLS libraries, and their runtime dependencies. Their license expressions are intentionally kept per package in the TSV instead of being collapsed into the Panthera MIT license. SPDX full texts used for standard licenses are included under [`licenses/texts/`](licenses/texts/). The non-SPDX Alpine identifiers `curl` and `SSH-OpenSSH` retain their upstream texts. The matching Linux `COPYING`, GPL-2.0 preferred license text, and syscall exception note are included in [`licenses/kernel/`](licenses/kernel/).

Dropbear's package-level MIT label does not replace notices for its bundled code. The exact source archive identifies LibTomCrypt (Public Domain or WTFPL-2.0), LibTomMath (public-domain dedication), PuTTY-derived `keyimport.c` (MIT), TweetNaCl-derived `curve25519.c` (public-domain provenance, alongside Dropbear's MIT notice), and historical OpenSSH `sshpty.c` terms. The corresponding-source asset preserves the full source archive and copies these license-bearing files to `LICENSES/Dropbear/`; no SPDX expression is asserted for the historical `sshpty.c` notice.

The file-level audit in [`THIRD_PARTY_COMPONENTS.yaml`](THIRD_PARTY_COMPONENTS.yaml) identifies executable and shared-library paths, hashes, dynamic dependencies, static PIE files, all 92 kernel modules and their `MODULE_LICENSE` tags, all 45 selected firmware blobs, and both PXE boot binaries. It also records symlink aliases separately so BusyBox applets and shared-library names are not mistaken for additional compiled copies. The kernel module tag is recorded as loader metadata only; exact source licensing remains governed by the source-file SPDX notices.

The copyleft packages actually present include `alpine-baselayout` and its data package, BusyBox (including `busybox-binsh` and `ssl_client`), `libapk` from `apk-tools`, `kmod`, `libidn2`, `libunistring`, `musl-obstack`, `musl-utils`, `scanelf`, `xz-libs`, `zstd-libs`, and the Linux kernel/modules. Exact Alpine expressions are preserved in the package inventory, including alternatives such as `GPL-2.0-or-later OR LGPL-3.0-or-later`. No GPL-3-only or GPL-3-or-later Alpine package was found. The matching sources, local patches, configurations, APKBUILD recipes and required source inputs are provided in [`LX-Rescue-0.1.0-GPL-sources.tar.gz`](https://github.com/themrsbusta/LX-Rescue/releases/download/v0.1.0/LX-Rescue-0.1.0-GPL-sources.tar.gz).

## Firmware notices

The initramfs redistributes 45 firmware files from Alpine's signed Linux firmware package. [`licenses/firmware-licenses.tsv`](licenses/firmware-licenses.tsv) maps every file path and SHA-256 to its exact statement in the matching upstream `WHENCE` file. The package's `WHENCE`, general `LICENSE`, and the five license files referenced by the selected firmware are included under `licenses/firmware/`. The original firmware notices and redistribution terms remain applicable; firmware is not relicensed by Panthera Research.

## iPXE

The PXE chainloader uses unmodified upstream iPXE `2.0.0` x86_64 binaries `undionly.kpxe` and `snponly.efi`. Their hashes were byte-compared against the x86_64 files in the official upstream release archive; the matching source commit is `12798ec29aa8a64d8675c4378b99f5fe28447afb`. Source, build workflow targets, hash evidence and limits on independent rebuild claims are documented in [`vendor/ipxe/2.0.0/`](vendor/ipxe/2.0.0/). Upstream `COPYING`, `COPYING.GPLv2`, `COPYING.UBDL` and file-specific notices are included.

## Deployment host dependencies

The deployment script uses the host's `dnsmasq-base`, OpenSSL, Python 3, and systemd. Those host packages are installed from the host distribution's configured signed repositories when needed; they are not bundled in LX-Rescue's release package. The QEMU test tools are development dependencies and are not part of the rescue guest.

## Corresponding source availability

The `v0.1.0` GitHub release provides a separate corresponding-source asset next to the original binary asset. It includes the Linux base source archive and stable patch, every Alpine `APKBUILD` and local source file for copyleft packages, the exact BusyBox configuration, kernel configs, build/install scripts, license texts, copyright-bearing notices and the matching iPXE source snapshot. The Dropbear source and its imported component notices are included as well. The source-input SHA-512 values are taken from the pinned `APKBUILD` files and checked before packaging. The kernel source is Linux `6.18` plus the `6.18.60` stable patch; Alpine does not use an upstream `linux-6.18.60.tar.xz` source archive. The effective kernel config was byte-compared with `boot/config-6.18.60-0-lts` in Alpine's signed 3.24.4 x86_64 netboot archive, and the released `bzImage` hash matches that archive's `boot/vmlinuz-lts`.

Alpine's exact recipe commits and their files are pinned in `licenses/corresponding/alpine-aports/main/*/APORTS-SOURCE.json`. The packaged recipe files are checked against the recorded upstream Git blob/SHA-256 values. The corresponding-source asset's `SOURCE_MANIFEST.yaml` lists every packaged source input and SHA-256; its internal `SHA256SUMS` verifies the extracted contents. The adjacent release checksum file verifies the complete source archive. No written offer is substituted for the directly downloadable source asset.

The LGPL-licensed alternatives are preserved as upstream expressions. `libidn2`, `libunistring`, and `liblzma` are distributed as shared objects and appear as dynamic dependencies, not statically copied library code. Their matching source is included; the standard musl dynamic linker can load ABI-compatible replacement shared objects. The audit found no GPL-3.0-only/GPL-3.0-or-later package. The installation-information condition for GPLv3-family licenses depends on distribution in a qualifying User Product transaction; this release is a software-only download and no such hardware transaction was identified. Reassess if the image is later shipped preinstalled with consumer hardware.

## License texts

Included text files cover the standard SPDX license expressions present in the package inventory: GPL-2.0, LGPL-2.1, LGPL-3.0, MIT, BSD-2-Clause, BSD-3-Clause, ISC, Zlib, MPL-2.0, Apache-2.0, 0BSD, and NCSA. `GPL-2.0-only` and `GPL-2.0-or-later` use the same GPL version 2 text; the expression in each component's metadata determines whether later versions are permitted. `Public-Domain` entries retain the original source notice and are identified as such in the package inventory and firmware `WHENCE` data.
