# Architecture

## PXE boot sequence

1. BIOS or UEFI firmware obtains an ordinary DHCP lease from the LAN's existing DHCP server. The dnsmasq instance installed by LX-Rescue is a proxy only and does not assign addresses.
2. The proxy identifies first-stage PXE clients and returns the upstream iPXE BIOS binary (`undionly.kpxe`) or UEFI binary (`snponly.efi`) over TFTP. UEFI HTTP Boot can fetch `snponly.efi` from the same HTTP service.
3. dnsmasq identifies the second-stage iPXE client by its `iPXE` DHCP user class or option 175 and directs it to the rendered `boot.ipxe` URL. This rule is global for the selected interface; there is no MAC allowlist or preregistration.
4. iPXE fetches the Alpine-derived x86_64 kernel and initramfs over HTTP and supplies the server address and discovery port on the kernel command line.
5. The kernel starts `/init` from the initramfs. The image does not mount a local root disk.

## Kernel and initramfs

The image uses Alpine Linux 3.24.4 x86_64 prebuilt components. The kernel is `6.18.60-0-lts`; its modules and firmware come from the matching signature-verified Alpine netboot modloop. The initramfs includes all 242 Ethernet modules in that tree, 28 USB/PC Card network-bus support modules, two virtual-network transports, the FUSE module, their dependency closure, and every firmware file declared by those selected modules. `configs/alpine-kernel.config` records the exact prebuilt kernel configuration; `configs/alpine-modules.txt` requests `af_packet` and `fuse`. The selector checks each module's `vermagic` against the kernel release before packaging it.

The userspace contains BusyBox, musl, Dropbear, OpenSSH's SFTP server, curl, kmod, and the libraries needed by those services. Version 0.2.1 loads the matching FUSE module at boot and creates root-only `/dev/fuse`. Alpine `fuse3` and `sshfs` can be installed on demand from the configured v3.24 repositories; they are not bundled in the base initramfs. The image retains prebuilt Alpine apk-tools, its installed-package database and official signing keys. The APK index cache starts empty. Package installations and APK indexes are stored only in RAM and disappear at PXE reboot. The root account in the public release image is locked. Deployment defaults to the shared root password `123` and creates a per-server TLS identity, then inserts only a password hash and the public CA certificate into the image copy served to PXE clients.

The initramfs mounts `/dev`, `/proc`, `/sys`, `/dev/pts`, `/run`, and `/tmp`. `/run` and `/tmp` are tmpfs. Local block devices may appear under `/dev`, but no filesystem is mounted automatically. Operator-authorized mounts can be performed explicitly, including read-only mounts.

## Network initialization

At boot, the init script loads `af_packet`, then scans all PCI, USB, and PC Card device modaliases against the included network aliases. It repeats the scan to let newly started USB host controllers enumerate USB Ethernet adapters. Aliasless legacy network modules are loaded as compatibility fallbacks. DHCP starts independently on every detected Ethernet interface; a lease on one adapter does not block the others. `udhcpc` configures each interface's IPv4 address and route, and updates the resolver. The client hostname is derived from its MAC address. Boot and SSH need no client Internet access.

The selected driver tree covers the Ethernet drivers shipped with the pinned Alpine kernel, including Intel, Realtek, Broadcom, VMware, virtio, AMD PCnet, USB Ethernet, and PC Card Ethernet. The PCnet driver supports PCI ID `1022:2000`. The exact path, module name, alias count, auto-load method, and ABI vermagic for each driver are listed in `licenses/alpine-network-driver-inventory.tsv`. Storage and filesystem modules are intentionally absent; tools uploaded over SSH can add later hardware support on demand.

## SSH and SFTP lifecycle

After DHCP succeeds, the initramfs generates an ephemeral Ed25519 Dropbear host key under `/run` and starts Dropbear on TCP port 22. The deployed root password is set before boot; SSH does not wait for discovery, enrollment, a server-issued host key, or a fingerprint approval. Root/password SSH provides administrative shell commands. OpenSSH's SFTP server is provided as the Dropbear SFTP subsystem.

Host-key verification is not mandatory in this release. The host key is regenerated after reboot, so its fingerprint changes. The public source sets the default root password to `123`; the base release image still keeps root locked, and deployment inserts only its hash into the personalized image. Operators can replace the default in the private deployment file.

## Discovery callback

Once SSH is ready, the client posts its IPv4 address, MAC, hostname, SSH public key, and fingerprint to the deployment's HTTPS discovery endpoint. The initramfs has the deployment CA certificate, and the server verifies that the callback's peer address and observed MAC agree with the report. Accepted records are for operator visibility only. The endpoint does not enroll an SSH identity or authorize access. Callback failure is retried and does not stop SSH.

## RAM execution and external tools

The initramfs is the root filesystem and remains in memory. Tools and libraries uploaded through SFTP can be executed directly from a RAM-backed directory. Static x86_64 tools need no guest libraries. Dynamic tools need an ABI supported by the included musl/gcompat runtime or their compatible libraries transferred with them. Nothing is installed persistently, and reboot removes runtime files.

## Reboot behavior

The guest reboots through the kernel's configured reboot path. Firmware must be set to try PXE again for the next boot to return to LX-Rescue automatically. On a successful PXE restart, DHCP and SSH start again without a reservation, `/tmp` and `/run` are recreated, and discovery is reported again. Temporary client files and the ephemeral SSH host key are lost; the server-side password and TLS identity remain available for the next boot.

## Agent interaction

The environment exposes a normal Linux shell and SFTP rather than an agent-specific protocol. An external agent is responsible for downloading or compiling any additional tools, transferring them over SSH, running diagnostics, and making only authorized changes. LX-Rescue itself contains no AI model and makes no automatic changes to local disks.
