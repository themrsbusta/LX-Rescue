# License inventory format

- `alpine-packages.tsv` records the exact Alpine package versions installed in the guest image, package metadata license expressions, upstream project URLs, source artifact names, and SHA-256 digests.
- `alpine-source-refs.tsv` records the Alpine `origin` and exact `aports` commit for installed packages, plus kernel, firmware, and test fixture sources.
- `firmware-sha256.tsv` lists each firmware file copied into the image and its size and digest.
- `firmware-licenses.tsv` maps those files to their exact license notice in the matching Linux firmware `WHENCE` revision.
- `texts/` contains standard license texts and the exact curl/OpenSSH license files used by the package inventory.
- `firmware/` contains the matching upstream `WHENCE`, the firmware package's general license note, and the per-file license files referenced by `WHENCE`.

The source manifests are generated from the Alpine package metadata in the pinned mini-rootfs/APK inputs. Re-run `scripts/generate-license-inventory.py` after changing the package set or selected firmware. That command updates the package and firmware manifests; it does not rewrite the curated top-level `THIRD_PARTY_NOTICES.md`.
