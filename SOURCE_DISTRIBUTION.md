# Corresponding source distribution

Version `v0.2.1` adds the FUSE kernel module for the matching prebuilt Alpine
kernel and documents on-demand `fuse3`/`sshfs` installation for read-only SFTP
mounts. The packages are not bundled; installations remain in RAM. The
versioned binary and corresponding-source assets have separate checksums
pinned in `licenses/corresponding/SOURCE_INPUTS.json`.

The current validation summary links to the 0.2.1 report. The previous
0.2.0 validation report is preserved as VALIDATION-0.2.0.md.

Version `v0.2.0` remains available with its original binary and
`LX-Rescue-0.2.0-GPL-sources.tar.gz` corresponding-source asset. Its release
tag and assets are unchanged. The PXE default moves to v0.2.1 only after the
operator explicitly authorizes the deployment.

The original `v0.1.0`, `v0.1.1`, `v0.1.2`, and `v0.2.0` binary and corresponding-source
assets remain unchanged and available under their original release tags.

The source asset contains upstream source archives, every pinned Alpine
`APKBUILD` and recipe-side file for the copyleft packages, Alpine patches,
kernel and BusyBox configurations, project build/install scripts, license
texts, notices, and the matching iPXE source snapshot. Source files are not
claimed to reproduce the original binaries byte-for-byte. No component was
recompiled for the compliance update.

## APK package manager

The v0.2.0 initramfs retains Alpine `apk-tools 3.0.9-r0`, the installed-package
database, the official `alpine-keys 2.6-r0` key set, and v3.24 `main` and
`community` repository URLs. The corresponding-source asset contains the
matching GPL apk-tools source archive, recipe, and patches. APK repository
indexes begin empty, and indexes and packages installed by an operator remain
volatile in RAM and are cleared by a PXE reboot.
Version 0.2.1 also ships the matching Linux FUSE module; operators can install
Alpine fuse3 and sshfs on demand. Read-only SSHFS usage and physical validation
are documented in docs/sshfs-readonly.md and VALIDATION-0.2.1.md.

## Kernel source

The released kernel is Alpine `linux-lts 6.18.60-r0`, release
`6.18.60-0-lts`. Its source inputs are the upstream `linux-6.18.tar.xz` base
archive and the stable `patch-6.18.60.patch.xz`, followed by the pinned Alpine
patches and recipe. The Alpine APKBUILD, its local patches, all architecture
configs, and the effective configuration are included. The effective config
was byte-compared with `boot/config-6.18.60-0-lts` in the signed Alpine 3.24.4
x86_64 netboot archive; the released kernel hash matches that archive's
`boot/vmlinuz-lts` hash. Linux source is not an upstream
`linux-6.18.60.tar.xz` archive.

The original v0.1.0 archive contains 92 modules. Version 0.2.0 retains all 305
selected modules from this same kernel source and package revision, compressed
with gzip because the signed kernel configuration supports module
decompression. Each included module's path and hash and its `MODULE_LICENSE`
tag are recorded in `THIRD_PARTY_COMPONENTS.yaml`. The separate
`licenses/alpine-network-driver-inventory.tsv` records every supported
Ethernet driver path, bus alias coverage, ABI vermagic, and automatic-load
method. The initramfs also generates a complete network-module list and tries
every listed driver if hardware alias matching produces no interface. A module tag is a kernel-loader compatibility label; consult the
per-file SPDX identifiers in the Linux source for the precise source license.
Version 0.2.1 adds kernel/fs/fuse/fuse.ko from this same signed module tree;
the existing ABI selector and modprobe --show-depends check verify the kernel
release and selected module path.

## Userspace source

The archive includes the matching upstream sources and pinned Alpine build
recipes, patches, helper files, and configurations for `alpine-baselayout`,
`apk-tools`/`libapk`, BusyBox (including `ssl_client` and the `busybox-binsh`
applet link), `kmod`, `libidn2`, `libunistring`, `musl`, `musl-obstack`,
`pax-utils`/`scanelf`, `xz`, and `zstd`. Dropbear source and recipe are also
included to document the SSH binary's dependencies. The Dropbear package's
MIT license applies to its main project code; bundled/imported components keep
their own notices: LibTomCrypt (Public Domain or WTFPL-2.0), LibTomMath
(public-domain dedication), PuTTY-derived `keyimport.c` (MIT),
TweetNaCl-derived `curve25519.c` (public-domain provenance, alongside the
Dropbear MIT notice), and historical OpenSSH `sshpty.c` terms. The source
asset includes the full matching Dropbear archive and copies its license files
and these notice-bearing C files under `LICENSES/Dropbear/`. No SPDX
expression is asserted for the historical `sshpty.c` notice.
`SOURCE_MANIFEST.yaml`
records each pinned Alpine commit, source file, upstream URL, and source hash.
The `APORTS-SOURCE.json` files record the upstream Git blob and SHA-256 values
used to verify recipe files.

The v0.2.0 public guest includes `/sbin/apk` and its `libapk` runtime so an
operator can install tools on demand. The `busybox-static` APK in the
repository's Alpine package cache is only a test fixture; it is not in the
guest image or release archive. The source-reference inventory labels it
explicitly as not distributed.

## Other licenses and linked libraries

The exact package license expressions are preserved in
`THIRD_PARTY_COMPONENTS.yaml` and `licenses/alpine-packages.tsv`. This includes
the alternatives for `libidn2`, `libunistring`, `xz-libs`, and `zstd-libs`;
they are not collapsed into a single project license. The corresponding
source archive contains the sources for those components, regardless of which
available license alternative is selected.

The LGPL-covered libraries in the initramfs are shared objects. ELF dependency
inspection shows the relevant `libidn2`, `libunistring`, and `liblzma` objects
are dynamically loaded, and the musl dynamic linker can load compatible
replacement shared objects. The matching sources and original license texts
are included. No GPL-3-only or GPL-3-or-later Alpine package was identified.
The GPLv3-family installation-information condition depends on a qualifying
User Product transaction. This release is a software-only download; no
consumer hardware transaction by Panthera Softwares was identified. Reassess
if the image is later conveyed preinstalled with consumer hardware.

The original v0.1.0 archive contains 45 firmware blobs. Version 0.2.0 contains
101 selected blobs; their path, SHA-256, exact upstream `WHENCE` notices, and
applicable license texts are included under `licenses/firmware/`. The blobs
remain in the matching binary/initramfs asset. No copyright holder is replaced
by Panthera Softwares.

The BIOS and UEFI iPXE binaries are unmodified upstream v2.0.0 files. Their
hashes were byte-compared against the x86_64 entries in the official upstream
release archive. The corresponding source snapshot, upstream commit,
`COPYING`, `COPYING.GPLv2`, `COPYING.UBDL`, file-specific license notices, and
build provenance are included. The upstream release notes document its
`autoexec.ipxe` download behavior; LX-Rescue's `pxe/boot.ipxe` is served by the
PXE host and is not embedded in the iPXE binary. The project's top-level MIT
license applies only to independently authored Panthera Softwares project code;
third-party components retain their original licenses.

## Verify and unpack

Download the source archive and its adjacent checksum file from the same
GitHub release as the binary archive. From the directory containing both
files, run:

```sh
sha256sum -c LX-Rescue-0.2.1-GPL-sources.SHA256SUMS
mkdir LX-Rescue-0.2.1-GPL-sources
tar -xzf LX-Rescue-0.2.1-GPL-sources.tar.gz -C LX-Rescue-0.2.1-GPL-sources
cd LX-Rescue-0.2.1-GPL-sources/LX-Rescue-0.2.1-GPL-sources
sha256sum -c SHA256SUMS
```

`SOURCE_MANIFEST.yaml` is JSON formatted, which is valid YAML 1.2, and lists
the payload file hashes. The internal checksum list covers the manifest and
payload files. The adjacent checksum file covers the complete source archive.

## Future releases

Before publishing a new binary release:

1. Update `licenses/corresponding/SOURCE_INPUTS.json` with its tag, version,
   binary and source asset names, expected binary hash, exact package list,
   and HTTPS source URLs.
2. Add the recipes from the matching immutable Alpine `aports` commits and
   verify each recipe file's Git blob/SHA-256. Never substitute a current
   branch for the historical package commit.
3. Regenerate `THIRD_PARTY_COMPONENTS.yaml` from the extracted image and
   produce the corresponding-source asset with
   `python3 scripts/package-corresponding-sources.py`.
4. Run `python3 scripts/audit-publication.py --require-corresponding-sources`.
   Publication must stop if a source input, recipe checksum, source-asset
   checksum, or binary-to-source manifest relationship fails.
5. Upload the source archive and its checksum to the matching GitHub release
   as new assets, without replacing existing binary assets or moving its tag;
   update release notes to link the source asset beside the binary download.

The source packager verifies hashes and assembles already-available source
materials. It does not build the kernel, userspace, or iPXE.
