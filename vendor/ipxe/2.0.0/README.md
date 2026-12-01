# iPXE 2.0.0 upstream binaries

The PXE chain uses upstream prebuilt x86_64 `snponly.efi` and `undionly.kpxe` from the official iPXE v2.0.0 release. The v2.0.0 release adds UEFI Linux initrd handling needed by the Alpine EFI-stub kernel. No iPXE binary was compiled locally.

- Release: <https://github.com/ipxe/ipxe/releases/tag/v2.0.0>
- Release commit: `12798ec29aa8a64d8675c4378b99f5fe28447afb`
- Binary archive: GitHub release API SHA-256 `01a526d4cc791fc30362259c609d6c506cc64a7bdff51b9a5eb788354e17eee1`; the verified archive is kept in the local source cache at `vendor/downloads/ipxe-2.0.0/ipxeboot.tar.gz` and excluded from the distribution because it contains binaries for architectures outside LX-Rescue's x86_64 scope.
- Source archive: `source-12798ec.tar.gz`, from the same upstream commit.
- `COPYING`, `COPYING.GPLv2`, and `COPYING.UBDL` preserve the upstream license texts. File-specific license notices and exceptions remain in the matching source archive.
- LX-Rescue distributes the unmodified upstream binaries with their full matching source snapshot and license files; no iPXE code was modified or relicensed.
- `SHA256SUMS` covers the source archive and the two deployed x86_64 boot files. The original binary archive was separately verified against the GitHub release API digest before extracting those files.

`ipxeboot.tar.gz` contains binaries for other upstream architectures as part of the release archive. LX-Rescue deploys only the x86_64 files listed above.
