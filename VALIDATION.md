# Validation report for v0.1.2

## Hardware report and correction

The owner reported that v0.1.1 reached initramfs but printed `no supported Ethernet interface found` on the physical target. This exposed a startup gap: v0.1.1 included the full Ethernet driver set, but only loaded drivers resolved from the machine's exposed modaliases plus modules without aliases. The failed boot had not proven that all included drivers were attempted.

Version 0.1.2 preserves exact modalias matching as the first path. If it produces no network interface, startup now attempts every Ethernet, network-bus, and virtual-NIC module included from the same signed Alpine kernel tree, then scans device aliases again. If no interface appears, it prints PCI Ethernet-class device IDs, driver binding and modalias data, plus enumerated USB device IDs. This gives the next physical boot a complete driver attempt and useful hardware evidence if the selected kernel cannot bind the NIC.

No driver list is specific to the host that builds or deploys the image. The build selects all 242 Ethernet modules available in the pinned Alpine `6.18.60-0-lts` module tree, 28 USB/PC Card bus-support modules, two virtual-network transports, their module dependency closure, and 101 firmware files referenced by those modules. Each selected module's ABI matches the prebuilt kernel. Driver sources are not recompiled.

## Validation status

| Item | Result |
|---|---|
| Existing kernel, module, firmware integrity and ABI records | PASS; inputs are unchanged from v0.1.1 |
| Static shell/Python syntax and generated inventory validation | PASS; runtime fallback list matches all 272 inventoried network/bus modules; assembled 305-module closure and license inventory regenerated |
| Full driver-attempt fallback in initramfs | Included; physical confirmation pending |
| Physical target boots, obtains DHCP, and accepts SSH | PENDING operator retest |
| QEMU/VMware validation for this correction | Not used as acceptance evidence |

The photo from the owner establishes the v0.1.1 failure. It does not establish that v0.1.2 has passed on the target; that requires another physical boot. The image reports the PCI IDs and USB devices when it still cannot find an interface, so any remaining kernel-coverage or firmware gap can be identified without narrowing the shipped driver inventory to one machine.

## Image design and release integrity

- x86_64, Alpine Linux 3.24.4 prebuilt userspace and signature-verified `6.18.60-0-lts` kernel.
- RAM-only initramfs; no automatic disk mounts or writes.
- DHCP and root/password SSH start when an Ethernet interface is detected; SSH does not depend on the optional discovery callback.
- All bundled firmware notices are retained. The existing DHCP service remains authoritative when the PXE proxy is deployed.
- The v0.1.0 and v0.1.1 release assets remain unchanged; v0.1.2 uses separate versioned artifacts and checksums.
