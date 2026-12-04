# PXE deployment (v0.2.1)

The deployer starts three LX-Rescue services on one explicitly selected client-LAN interface:

- `lx-rescue-pxe-proxy.service`: dnsmasq proxy DHCP and read-only TFTP.
- `lx-rescue-http.service`: read-only HTTP delivery of the kernel, initramfs, iPXE EFI binary, and boot script.
- `lx-rescue-hostkey.service`: HTTPS discovery-only endpoint.

The LAN's current DHCP server remains authoritative and assigns all client leases. LX-Rescue does not edit its configuration, issue leases, or require client MAC preregistration or DHCP reservations. The deployment binds proxy PXE traffic to the selected interface and does not restart unrelated services.

The HTTPS discovery callback accepts private IPv4 clients routed through a LAN gateway, including clients whose reported DHCP address and callback source address differ because of routing or NAT. The report stores both addresses and whether the server could confirm the client MAC on the local link. Callback fields are self-reported; the SSH host key remains marked unverified, and discovery never grants or gates SSH access.

## Configure and activate

Extract the release package on the PXE server. Set `LX_RESCUE_INTERFACE` to the Ethernet interface attached to the client LAN, then run:

```sh
sudo LX_RESCUE_INTERFACE=enp1s0 ./scripts/deploy-pxe.sh
```

The script obtains the current IPv4 address and subnet from that interface, renders the PXE and dnsmasq configuration, and validates the dnsmasq and systemd configuration before activating the LX-Rescue units. The default image port is TCP `8088`; the default discovery port is TCP `8445`. Override them with `LX_RESCUE_HTTP_PORT` and `LX_RESCUE_HOSTKEY_PORT` if needed.

To activate another release, set `LX_RESCUE_VERSION` to its version before running the deployment script. Versioned kernel and initramfs files are retained on the server. The deployer refreshes `boot.ipxe` in every existing version directory to point to the active release; this keeps clients working when the LAN DHCP server still advertises a hard-coded URL from an earlier deployment. It does not modify the DHCP service.

The installer creates a private TLS CA/server identity and the shared root password `123` if those files do not already exist. The private files are stored under the deployment tree's ignored `private/` directory. `private/ssh-root-password` is mode `0600`. The password `123` is public and shared across deployments; replace it in the private file before deploying if you need a unique password. The CA certificate is copied into the server's protected config and into the personalized initramfs; the CA and password hash are not in the public base image.

## Boot file chain

- Legacy BIOS: `undionly.kpxe` over TFTP.
- UEFI PXE: `snponly.efi` over TFTP.
- UEFI HTTP Boot: `snponly.efi` over the existing read-only HTTP service.
- iPXE startup fallback: `autoexec.ipxe` is available from the TFTP root and runs the same rendered script as `boot.ipxe`.
- Second-stage iPXE: the global iPXE DHCP user-class/option rule returns an explicit HTTP boot-script URL.
- Kernel and initramfs: fetched over HTTP using the rendered server IPv4 address and selected port.

The URLs are rendered at deployment time; they are never left empty or based on an unset `next-server` value. The proxy recognizes iPXE through its DHCP user class and option 175 so a second-stage client receives `boot.ipxe` instead of being sent back to the first-stage loader. The TFTP `autoexec.ipxe` fallback handles iPXE clients that do not use or receive that DHCP chain rule.

## Client access

After DHCP, the client starts root/password SSH on port 22 without waiting for the discovery server. Connect to the address assigned by the existing DHCP server:

```sh
ssh -o StrictHostKeyChecking=no -o UserKnownHostsFile=/dev/null root@CLIENT_IP
sftp -o StrictHostKeyChecking=no -o UserKnownHostsFile=/dev/null root@CLIENT_IP
```

The default deployment password is the shared public value `123`. The SSH host key is created in RAM and changes after each reboot, so host fingerprint verification is not mandatory. The project is intended for trusted local networks. The HTTPS callback only reports the booted client's address, MAC, hostname, and SSH fingerprint; it never authorizes SSH and cannot block it.

For a model-side workflow to identify the booted PC and assign it a stable hardware label, see [Model client identification](model-client-identification.md).

## DHCP and service preservation

dnsmasq runs with `port=0` and `dhcp-range=<selected-subnet>,proxy`. It listens only on the chosen client-LAN interface for PXE proxy traffic and does not run a DNS resolver or allocate addresses. Check that no other PXE proxy already occupies that interface. If the dnsmasq syntax check or service start fails, the existing DHCP server remains the lease authority; inspect only the named LX-Rescue units and resolve the port/interface conflict before retrying.

The deployer does not edit the DHCP server's config or restart the server's unrelated services. It does not modify camera services. Local-disk automount and automatic disk writes are not enabled.

## Network driver coverage

The v0.2.1 initramfs carries every Ethernet driver module in the matching signed Alpine kernel module tree, along with the USB and PC Card bus modules needed to enumerate network adapters, virtual-network transports, the FUSE module, module dependencies, and referenced firmware. It checks the module ABI against the prebuilt kernel before packaging, then gzip-compresses modules using the matching kernel's configured decompressor to reduce RAM use. Storage and filesystem modules are not included. Startup first resolves device aliases. If that yields no network interface, it tries every included network driver from the pinned kernel tree and checks aliases again. If the complete pass still yields no interface, the console lists PCI Ethernet-class IDs and USB devices to make a remaining kernel or firmware gap diagnosable. No host-specific module allowlist is generated.

## Physical acceptance

The owner's no-interface photo was later matched to HTTP logs showing that the physical client downloaded the v0.1.0 boot script, kernel, and initramfs from a stale DHCP boot URL. Deployment updates old versioned boot-script paths to chain to the active image and leaves the DHCP service unchanged. Physical acceptance for v0.2.1 passed on the Intel Core i5-2400 target: PXE, DHCP, automatic FUSE loading, root SSH, APK provisioning, and a read-only SSHFS mount/unmount all succeeded. The 256 MiB boot target remains unvalidated. If no interface appears, capture the console lines beginning `LX-Rescue PCI network device` and `LX-Rescue USB device`; those include the hardware IDs and driver binding needed to identify a remaining kernel or firmware gap.

The public release image has a locked root account. The server deployment script personalizes the initramfs with its password hash and private CA material; neither the hash nor private CA material is included in Git or release assets. The source does contain the public default password `123`.

## On-demand Alpine packages

The v0.2.1 initramfs includes prebuilt apk-tools, the installed-package database, official Alpine signing keys, and repositories for v3.24 `main` and `community`. Once DHCP and DNS are ready, `apk update` refreshes repository indexes and `apk add lscpu` installs the requested tool into RAM. For read-only SFTP mounts, install `fuse3` and `sshfs` on demand; see [SSHFS setup](sshfs-readonly.md). Internet access is needed for repository operations; PXE boot and SSH do not depend on it. Index caches and added packages are volatile and are removed on reboot.
