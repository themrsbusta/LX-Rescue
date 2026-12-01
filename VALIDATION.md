# Validation report for v0.1.0

The release reuses the prebuilt Alpine kernel/initramfs already tested during development. No kernel, userspace component, or third-party binary was compiled for publication. The public base initramfs was changed only to lock the root password and clear the deployment CA slot; deployment inserts a server-specific password hash and CA before serving the image.

## Functional tests

| Test | Environment | Result |
|---|---|---|
| Legacy BIOS PXE boot and second-stage iPXE handoff | QEMU, 256 MiB, no local disk | PASS |
| UEFI HTTP Boot through iPXE | QEMU, 256 MiB | PASS |
| AMD PCnet PCI `1022:2000` driver binding and DHCP | QEMU and external VMware client | PASS |
| PCnet smoke boot using the sanitized public base image | QEMU user network, 256 MiB | PASS during publication |
| Root/password SSH independent of callback, callback reporting, SFTP both directions, and RAM tool execution | libvirt PCnet integration, 256 MiB | PASS during publication using the release personalization script |
| Unknown-client DHCP boot with no MAC preregistration or reservation | Isolated QEMU PXE network | PASS |
| Automatic HTTPS discovery callback | QEMU and external VMware client | PASS; the callback reports the booted client and does not gate SSH |
| Root/password SSH, remote root command, and administrative shell | External VMware client | PASS |
| Bidirectional SFTP transfer | External VMware client | PASS |
| External static executable and transferred script | External VMware client | PASS |
| Dynamic executables with compatible/transferred libraries | QEMU | PASS |
| Reboot through PXE and restoration of DHCP/SSH | QEMU | PASS |
| SATA/AHCI, NVMe, and USB mass-storage enumeration | QEMU | PASS; devices were not mounted automatically |
| Explicit read-only storage access | QEMU | PASS |
| Filesystem module availability for ext2/3/4, FAT, exFAT, and NTFS3 | QEMU | PASS |
| Physical hardware boot | Physical computer | PENDING |

The external VMware test was a virtual client, not a physical-hardware test. The source tree's test scripts cover PCnet DHCP, SSH independent of discovery, SFTP, transferred tools, PXE boot, and storage behavior.

## Publication checks

- Confirmed the staged kernel is an x86_64 `bzImage` and verified the initramfs gzip stream.
- Parsed the newc initramfs and confirmed the public root account is locked, the CA slot is empty, and no private-key material is present.
- Verified the Alpine netboot and mini-rootfs GPG signatures with the pinned release key and verified the iPXE source/binary SHA-256 manifest.
- Retained the exact package/file checksums and added a release checksum manifest.
- Ran a publication-tree scan for deployment credentials, private keys, temporary build trees, known host/client addresses, and interface-specific values.
- Physical hardware validation remains outstanding.

The operational PXE service configuration was not changed as part of publication. Client screenshots, MAC addresses, private credentials, and host-specific reports were not included in the public tree.
