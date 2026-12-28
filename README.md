# LX-Rescue

LX-Rescue is a temporary, RAM-only Linux environment for remote computer maintenance. It boots over PXE, configures Ethernet through DHCP, and gives an authorized operator a root shell and SFTP access over SSH without relying on the operating system installed on the target computer.

The project is maintained by **Panthera Softwares**. LX-Rescue is an operating environment, not a conventional Linux distribution, a permanent application server, or an embedded AI system. It does not depend on Argos, Jaspe, or any particular AI provider or agent. Its purpose is comparable to a remote maintenance interface: it provides shell and hardware access instead of a graphical KVM.

## Capabilities

- x86_64 Linux kernel with an Alpine Linux 3.24.4 prebuilt userspace.
- BIOS PXE and UEFI PXE/HTTP Boot through iPXE.
- Proxy DHCP and read-only TFTP through dnsmasq; the existing DHCP server continues to assign client addresses.
- Automatic loading of every Ethernet driver and required firmware available in the pinned Alpine kernel module tree, including compatible USB and PC Card network adapters; DHCP starts independently on every detected Ethernet interface.
- Boot-time Dropbear SSH with root/password authentication and SFTP.
- Transfer and execution of external tools and their libraries in RAM, or on-demand installation through Alpine apk; guest-side compilation is not required.
- Kernel FUSE support for operator-installed fuse3 and sshfs, including read-only SFTP mounts from RAM.
- RAM-backed `/run` and `/tmp`; no automatic local-disk mounting or modification.
- No graphical interface, embedded AI, client preregistration, MAC whitelist, or DHCP reservation requirement.

## Requirements

### Rescue client

- 64-bit x86 PC with at least 256 MiB RAM.
- BIOS or UEFI network boot. Secure Boot is not supported by this release.
- A PXE-capable Ethernet adapter supported by the included Linux kernel. The initramfs carries the complete Ethernet driver set from the matching Alpine kernel modules and their available firmware; it does not require per-computer image rebuilds.
- Connectivity to a LAN with an existing DHCP service. The client does not need Internet access.

### PXE server

- Linux host with systemd, Python 3, OpenSSL, dnsmasq, and a network interface on the client LAN.
- Root access to install the three LX-Rescue systemd units and files under `/srv` and `/etc`.
- The existing DHCP service remains authoritative. LX-Rescue runs dnsmasq in proxy-DHCP mode and does not issue leases.

## Deploy the release

Download the `LX-Rescue-0.2.1-x86_64.tar.gz` asset and `LX-Rescue-0.2.1.SHA256SUMS` from the [v0.2.1 release](https://github.com/themrsbusta/LX-Rescue/releases/tag/v0.2.1), then verify the archive before extracting it:

```sh
sha256sum -c LX-Rescue-0.2.1.SHA256SUMS
mkdir LX-Rescue-0.2.1
tar -xzf LX-Rescue-0.2.1-x86_64.tar.gz -C LX-Rescue-0.2.1
cd LX-Rescue-0.2.1
```

Select the interface connected to the client LAN. The deployment script detects its IPv4 address and subnet, renders all PXE URLs, and activates only the LX-Rescue services:

```sh
sudo LX_RESCUE_INTERFACE=enp1s0 ./scripts/deploy-pxe.sh
```

Optional server ports are configurable with `LX_RESCUE_HTTP_PORT` (default `8088`) and `LX_RESCUE_HOSTKEY_PORT` (default `8445`). The PXE proxy is restricted to the selected interface. It supports unknown LAN PXE clients without MAC registration or reservations.

On first deployment, the server sets the root password to the public default `123` and creates a private TLS identity. The password is stored on the PXE server in `private/ssh-root-password` with mode `0600`; the public release contains a locked root account and no deployment certificate. The default password is shared across deployments; change the server-side file before deployment if you need a unique password.

After a client boots, connect to its DHCP address:

```sh
ssh -o StrictHostKeyChecking=no -o UserKnownHostsFile=/dev/null root@CLIENT_IP
sftp -o StrictHostKeyChecking=no -o UserKnownHostsFile=/dev/null root@CLIENT_IP
```

Password authentication is enabled when the deployed image boots. SSH administrative access is intentional and is available to clients that know the deployment-specific password. Discovery is informational: a failed callback does not block SSH. SSH host keys are generated in RAM and change after reboot; fingerprint verification is not mandatory in this release. Use LX-Rescue on trusted local networks.

See [PXE deployment](docs/pxe-deployment.md) for service behavior, client boot details, and troubleshooting.

## External agent tools

Any external operator or agent can use ordinary SSH commands and SFTP. Tools can be copied to the client's `/tmp` or another RAM-backed path, marked executable, and run directly. Static x86_64 executables are the simplest option. Dynamic tools work when their ABI is supported by the Alpine/musl runtime or when the required compatible libraries are transferred with them. Reboot clears transferred files.

The discovery callback reports the booted client's IP, MAC, hostname, and SSH public-key fingerprint to the configured server over HTTPS after SSH is ready. It neither enrolls a client identity nor authorizes an SSH session.

Models operating LX-Rescue should follow the [client identification and labeling procedure](docs/model-client-identification.md): discover the newly booted PXE client, record its current DHCP address, connect over SSH, read its CPU model and PXE NIC MAC, and derive the hardware label.

## Source and reproduction

The source tree is browsable in this repository. It includes the initramfs scripts, matching kernel configuration, Ethernet driver inventory, PXE and dnsmasq templates, service units, assembly/deployment scripts, tests, and license inventory. The corresponding GPL and LGPL source inputs, Alpine recipes, patches, configurations, and iPXE source are in the [`LX-Rescue-0.2.1-GPL-sources.tar.gz`](https://github.com/themrsbusta/LX-Rescue/releases/download/v0.2.1/LX-Rescue-0.2.1-GPL-sources.tar.gz) asset next to the binary. Verify it with `LX-Rescue-0.2.1-GPL-sources.SHA256SUMS`; the archive also contains an internal `SHA256SUMS` for its source files. The kernel and Alpine packages are pinned to verified prebuilt inputs; assembling the rescue image does not compile the kernel or userspace components.

To fetch and verify those inputs and assemble the base image:

```sh
python3 scripts/fetch-alpine-inputs.py
sudo ./scripts/assemble-alpine.sh
```

To validate and create the corresponding-source asset for the v0.2.1 binary, run `python3 scripts/package-corresponding-sources.py`. The script checks the release archive digest, every pinned Alpine recipe file, every locally recorded source checksum, all required upstream source archives, and the iPXE source/binary checksums before packaging; it does not compile components. See [`SOURCE_DISTRIBUTION.md`](SOURCE_DISTRIBUTION.md) for source coverage and packaging details.

The resulting root account is locked. Deployment personalizes a copy of the base initramfs with that server's private password hash and CA certificate. See [architecture](ARCHITECTURE.md), [license notices](THIRD_PARTY_NOTICES.md), and [0.2.1 validation results](VALIDATION-0.2.1.md).

## On-demand Alpine packages

The base initramfs retains Alpine `apk-tools`, the `/lib/apk/db/installed` database, official Alpine APK signing keys, and repositories for Alpine v3.24 `main` and `community`. After DHCP and DNS are available, run `apk update` and `apk add lscpu`. Repository access needs client Internet connectivity. APK index caches and installed tools use RAM only; a PXE reboot returns to the clean base image.

Version 0.2.1 also loads the ABI-matched kernel FUSE module and creates /dev/fuse with permissions 0600 for root. To provision SSHFS in RAM, use `apk update && apk add fuse3 sshfs`; see [read-only SSHFS](docs/sshfs-readonly.md) for mounting and cleanup. Neither package is included in the base image.

## Validation and limitations

Release 0.2.1 reuses the signature-verified Alpine kernel, modules, firmware, and prebuilt userspace. It keeps the complete Ethernet driver set, Alpine apk-tools, the installed package database, official signing keys, and the v3.24 main/community repositories for on-demand RAM-only packages. It adds the ABI-matched FUSE module so operators can install fuse3 and sshfs on demand for read-only SFTP mounts. No components are compiled locally.

This release targets x86_64 only. Secure Boot, local persistent storage, automatic disk mounting, graphical access, embedded AI, and full recovery tools remain out of scope. The base image includes apk-tools for on-demand packages; installed files and APK index caches live in RAM and disappear on reboot.

## Licensing

Original Panthera Softwares code is licensed under the MIT License in [`LICENSE`](LICENSE). The bootable image also contains third-party components under their own licenses; they are not relicensed under MIT. Exact package versions, source references, firmware notices, and included license texts are in [`THIRD_PARTY_NOTICES.md`](THIRD_PARTY_NOTICES.md) and `licenses/`.
