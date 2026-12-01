# iPXE v2.0.0 binary provenance

LX-Rescue uses the upstream x86_64 `undionly.kpxe` and `snponly.efi` from the
official [iPXE v2.0.0 release](https://github.com/ipxe/ipxe/releases/tag/v2.0.0).
The GitHub release API published the `ipxeboot.tar.gz` SHA-256
`01a526d4cc791fc30362259c609d6c506cc64a7bdff51b9a5eb788354e17eee1`. That
archive was downloaded and verified against the API digest. The deployed files
were byte-compared against its `ipxeboot/x86_64/` entries:

| File | SHA-256 |
|---|---|
| `undionly.kpxe` | `4186562d21ff54e970d905751c9f36d628e73a51a94afe4a6a42f925b0df448c` |
| `snponly.efi` | `f61c2ce34e05d7d857633df2e512d547df75b6aa18b2da152a7c9af222cfe28f` |

The matching source snapshot is upstream commit
`12798ec29aa8a64d8675c4378b99f5fe28447afb`, distributed in
`source-12798ec.tar.gz`; its SHA-256 and the deployed binary hashes are in
`SHA256SUMS`.

The upstream workflow in `.github/workflows/build.yml` requests
`bin-x86_64-pcbios/undionly.kpxe` for BIOS and
`bin-x86_64-efi/snponly.efi` for x86_64 UEFI. Its environment sets
`MAKEFLAGS="-j4 GITVERSION=${github.sha}"`; the workflow uses the
`ghcr.io/ipxe/ipxe-builder-x86_64` container tag. Those targets and the
release artifact match are known. The workflow does not pin the builder image
by immutable digest, so this record does not claim an independently reproduced
build or establish every build-time input.

The upstream v2.0.0 release notes state that iPXE automatically downloads and
boots `autoexec.ipxe` when present. This is upstream behavior: the distributed
iPXE binaries match the official release, and no LX-Rescue URL or custom
embedded boot script was found in the deployed images. LX-Rescue's own
`pxe/boot.ipxe` is served by the deployment host after the chainloader starts;
it is not compiled into these iPXE binaries.

No iPXE component was compiled locally for this release.
