# Validation report for v0.1.2

## Hardware report and correction

The owner's photo showed `no supported Ethernet interface found`. A later HTTP access-log audit tied that boot to client `192.168.0.12` and confirmed it downloaded `/lx-rescue/0.1.0/boot.ipxe`, `/lx-rescue/0.1.0/bzImage`, and `/lx-rescue/0.1.0/initramfs.cpio.gz`. Therefore that photo was a v0.1.0 boot; it did not test v0.1.1 or v0.1.2. The root cause was a stale, versioned boot URL still advertised by the LAN DHCP configuration.

The PXE server already held v0.1.2, but the physical client did not fetch it. The deployment script now updates `boot.ipxe` in every served version directory to chain to the active release, so stale DHCP URLs remain compatible without editing the DHCP service. The earlier versioned kernels and initramfs files are preserved.

Version 0.1.2 preserves exact modalias matching as the first path. If it produces no network interface, startup now attempts every Ethernet, network-bus, and virtual-NIC module included from the same signed Alpine kernel tree, then scans device aliases again. If no interface appears, it prints PCI Ethernet-class device IDs, driver binding and modalias data, plus enumerated USB device IDs. This gives the next physical boot a complete driver attempt and useful hardware evidence if the selected kernel cannot bind the NIC.

No driver list is specific to the host that builds or deploys the image. The build selects all 242 Ethernet modules available in the pinned Alpine `6.18.60-0-lts` module tree, 28 USB/PC Card bus-support modules, two virtual-network transports, their module dependency closure, and 101 firmware files referenced by those modules. Each selected module's ABI matches the prebuilt kernel. Driver sources are not recompiled.

## Validation status

| Item | Result |
|---|---|
| Existing kernel, module, firmware integrity and ABI records | PASS; inputs are unchanged from v0.1.1 |
| Static shell/Python syntax and generated inventory validation | PASS; runtime fallback list matches all 272 inventoried network/bus modules; assembled 305-module closure and license inventory regenerated |
| Full driver-attempt fallback in initramfs | Included; physical confirmation pending |
| Physical target boots v0.1.2, obtains DHCP, and accepts SSH | PENDING operator retest after stale-URL compatibility fix |
| QEMU/VMware validation for this correction | Not used as acceptance evidence |

The photo does not establish that v0.1.2 has passed on the target; that requires another physical boot. The image reports the PCI IDs and USB devices when it still cannot find an interface, so any remaining kernel-coverage or firmware gap can be identified without narrowing the shipped driver inventory to one machine.

## Image design and release integrity

- x86_64, Alpine Linux 3.24.4 prebuilt userspace and signature-verified `6.18.60-0-lts` kernel.
- RAM-only initramfs; no automatic disk mounts or writes.
- DHCP and root/password SSH start when an Ethernet interface is detected; SSH does not depend on the optional discovery callback.
- All bundled firmware notices are retained. The existing DHCP service remains authoritative when the PXE proxy is deployed.
- The v0.1.0 and v0.1.1 release assets remain unchanged; v0.1.2 uses separate versioned artifacts and checksums.
