# Validation report for v0.1.1

The image reuses the signature-verified Alpine Linux 3.24.4 x86_64 kernel and prebuilt userspace. No kernel or third-party component was compiled. The kernel is `6.18.60-0-lts`; its SHA-256 is `4b7fd8c62d98e10fec5cad572a2e5e4446ab8c83db06015521824556514581fc`. The final locked initramfs is 32,007,257 bytes (30.5 MiB), below the 64 MiB target.

All 242 Ethernet modules in the matching Alpine module tree, 28 USB/PC Card bus modules, two virtual-network transports, their dependency closure, and 101 referenced firmware files are included. All 305 selected modules match the kernel ABI and are gzip-compressed using the decompressor already enabled in the signed kernel configuration. This reduced the unpacked initramfs from about 87 MB to about 41 MB and resolved the 256 MiB UEFI memory failure found during validation.

## Functional tests

| Test | Environment | Result |
|---|---|---|
| Automatic module selection, DHCP, root/password SSH command, and no disk mount | QEMU, 256 MiB, PCnet | PASS (`pcnet32`) |
| Same network and SSH checks | QEMU, 256 MiB, e1000 | PASS |
| Same network and SSH checks | QEMU, 256 MiB, e1000e | PASS |
| Same network and SSH checks | QEMU, 256 MiB, igb | PASS |
| Same network and SSH checks | QEMU, 256 MiB, RTL8139 | PASS (`8139cp`) |
| Same network and SSH checks | QEMU, 256 MiB, NE2000 PCI | PASS |
| Same network and SSH checks | QEMU, 256 MiB, virtio-net PCI | PASS (`virtio_net` via `virtio_pci`) |
| Same network and SSH checks | QEMU, 256 MiB, VMware vmxnet3 | PASS |
| USB enumeration, automatic driver selection, DHCP, root/password SSH | QEMU, 256 MiB, USB CDC Ethernet | PASS (`cdc_ether`) |
| Unknown-client BIOS PXE, dynamic DHCP with no registration/reservation, boot script and kernel URLs | Isolated QEMU network, 256 MiB, e1000 | PASS |
| Root/password SSH and discovery callback that does not gate SSH | Isolated QEMU network, 256 MiB | PASS |
| Root administrative command, SFTP upload/download, static tool, dynamic musl and glibc tools, transferred script | Isolated QEMU network, 256 MiB | PASS |
| Reboot to PXE, restored DHCP/SSH, second discovery, temporary-file loss | Isolated QEMU network, 256 MiB | PASS |
| UEFI HTTP Boot through iPXE 2.0.0 and root/password SSH | QEMU OVMF, 256 MiB | PASS |
| Storage/filesystem module scope and automatic mounting | QEMU, no local disk | PASS; storage and filesystem modules are absent |
| External VMware BIOS PXE with the new v0.1.1 deployment | Operator test | PENDING |

The nine-adapter network matrix completed against the compressed-module initramfs. A separate full PXE integration run completed BIOS, UEFI, DHCP, SSH, file transfer, external-tool execution, and reboot validation.

One QEMU-only PCnet PXE-ROM run did not complete the large kernel HTTP transfer: its packet capture showed a persistent TCP retransmission on the distribution's emulated PCnet iPXE ROM. The full PXE chain passed with the e1000 ROM, and the PCnet Linux driver passed DHCP and SSH in the 256 MiB network matrix. The VMware client's PCnet PXE flow remains for the operator to validate against the deployed service.

## Integrity and packaging checks

- Verified the Alpine netboot and mini-rootfs signatures against the pinned Alpine release-key fingerprint and checked all package hashes.
- Checked every selected module's `vermagic` against `6.18.60-0-lts`; the assembly also verified PCnet, vmxnet3, and virtio PCI aliases.
- Mapped all 101 firmware files to their exact entries in the matching `WHENCE` inventory and retained their applicable license texts.
- Confirmed the public root password is locked, the deployment CA slot is empty, and the base initramfs contains no private keys.
- Preserved the v0.1.0 binary and corresponding-source assets; v0.1.1 uses separate versioned artifacts and checksum manifests.

No client hardware, local storage, or filesystem modification was used during the isolated tests. Physical/VMware validation is still outstanding.
