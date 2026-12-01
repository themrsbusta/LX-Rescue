# Architecture

## PXE boot sequence

1. BIOS or UEFI firmware obtains an ordinary DHCP lease from the LAN's existing DHCP server. The dnsmasq instance installed by LX-Rescue is a proxy only and does not assign addresses.
2. The proxy identifies first-stage PXE clients and returns the upstream iPXE BIOS binary (`undionly.kpxe`) or UEFI binary (`snponly.efi`) over TFTP. UEFI HTTP Boot can fetch `snponly.efi` from the same HTTP service.
3. dnsmasq identifies the second-stage iPXE client by its `iPXE` DHCP user class or option 175 and directs it to the rendered `boot.ipxe` URL. This rule is global for the selected interface; there is no MAC allowlist or preregistration.
4. iPXE fetches the Alpine-derived x86_64 kernel and initramfs over HTTP and supplies the server address and discovery port on the kernel command line.
5. The kernel starts `/init` from the initramfs. The image does not mount a local root disk.

## Kernel and initramfs

The image uses Alpine Linux 3.24.4 x86_64 prebuilt components. The kernel is `6.18.60-0-lts`; its selected modules come from the matching signed Alpine netboot modloop. `configs/alpine-kernel.config` records the kernel configuration and `configs/alpine-modules.txt` defines the module closure copied into the initramfs. The module selector verifies each module's `vermagic` against the kernel release before packaging it.

The userspace contains BusyBox, musl, Dropbear, OpenSSH's SFTP server, curl, kmod, and the libraries needed by those services. Alpine's package manager and its cache are removed from the final runtime image. The root account in the public release image is locked. Deployment creates a per-server password and TLS identity, then inserts only a password hash and the public CA certificate into the image copy served to PXE clients.

The initramfs mounts `/dev`, `/proc`, `/sys`, `/dev/pts`, `/run`, and `/tmp`. `/run` and `/tmp` are tmpfs. Local block devices may appear under `/dev`, but no filesystem is mounted automatically. Operator-authorized mounts can be performed explicitly, including read-only mounts.

## Network initialization

The init script loads the curated network module list and starts DHCP on the first usable Ethernet interface. `udhcpc` configures the assigned IPv4 address, routes, and resolver. The client hostname is derived from its network interface MAC address. No client Internet access is required for boot or SSH.

The selected modules include common Intel, Realtek, Broadcom, VMware, virtio, and AMD PCnet drivers. The PCnet driver supports PCI ID `1022:2000`. Filesystem modules include ext2/3/4, vfat, exFAT, and NTFS3. See `configs/alpine-modules.txt` for the exact list.

## SSH and SFTP lifecycle

After DHCP succeeds, the initramfs generates an ephemeral Ed25519 Dropbear host key under `/run` and starts Dropbear on TCP port 22. The deployed root password is set before boot; SSH does not wait for discovery, enrollment, a server-issued host key, or a fingerprint approval. Root/password SSH provides administrative shell commands. OpenSSH's SFTP server is provided as the Dropbear SFTP subsystem.

Host-key verification is not mandatory in this release. The host key is regenerated after reboot, so its fingerprint changes. The deployment-specific root password is stored on the PXE server with restrictive permissions and is never part of the public source or base release image.

## Discovery callback

Once SSH is ready, the client posts its IPv4 address, MAC, hostname, SSH public key, and fingerprint to the deployment's HTTPS discovery endpoint. The initramfs has the deployment CA certificate, and the server verifies that the callback's peer address and observed MAC agree with the report. Accepted records are for operator visibility only. The endpoint does not enroll an SSH identity or authorize access. Callback failure is retried and does not stop SSH.

## RAM execution and external tools

The initramfs is the root filesystem and remains in memory. Tools and libraries uploaded through SFTP can be executed directly from a RAM-backed directory. Static x86_64 tools need no guest libraries. Dynamic tools need an ABI supported by the included musl/gcompat runtime or their compatible libraries transferred with them. Nothing is installed persistently, and reboot removes runtime files.

## Reboot behavior

The guest reboots through the kernel's configured reboot path. Firmware must be set to try PXE again for the next boot to return to LX-Rescue automatically. On a successful PXE restart, DHCP and SSH start again without a reservation, `/tmp` and `/run` are recreated, and discovery is reported again. Temporary client files and the ephemeral SSH host key are lost; the server-side password and TLS identity remain available for the next boot.

## Agent interaction

The environment exposes a normal Linux shell and SFTP rather than an agent-specific protocol. An external agent is responsible for downloading or compiling any additional tools, transferring them over SSH, running diagnostics, and making only authorized changes. LX-Rescue itself contains no AI model and makes no automatic changes to local disks.
