# LX-Rescue 0.2.1 validation

Data: 2026-12-02 (America/Sao_Paulo)
Status: physical PXE validation passed on the activated 0.2.1 image; binary
and corresponding-source release archives passed publication preflight.

## Build and contents

- Kernel reused from the signed Alpine Linux 3.24.4 x86_64 netboot image:
  6.18.60-0-lts, 14,607,360 bytes, SHA-256
  4b7fd8c62d98e10fec5cad572a2e5e4446ab8c83db06015521824556514581fc.
- Initramfs assembled from Alpine's matching prebuilt userspace and modules:
  32,260,620 bytes, SHA-256
  d759ca37be0b0ccc2905880404264d3314126f38a2e4f15cdeb528771baa752d.
- Combined kernel and initramfs size: 46,867,980 bytes (about 44.7 MiB).
- Alpine netboot and mini-rootfs signatures verified with official key
  fingerprint 0482D84022F52DF1C4E7CD43293ACD0907D9495A.
- Kernel config has CONFIG_FUSE_FS=m. The initramfs contains fuse.ko.gz from
  release 6.18.60-0-lts, alongside 306 selected kernel modules and 101
  referenced firmware files. Module vermagic and modprobe dependency metadata
  were checked against the signed Alpine module tree.
- The initramfs startup list loads fuse; startup rescans devtmpfs and creates
  /dev/fuse as root:root, mode 0600, character device 10:229 if needed.
- APK database, official Alpine keys, and v3.24 repositories remain in the
  base image. fuse3 and sshfs are installed on demand and are not bundled.
- No kernel, module, firmware, userspace package, or toolchain was compiled.

## Compatibility test on the previous image

The physical test client ran the existing 0.2.0 image with
kernel 6.18.60-0-lts and Alpine 3.24.4. For compatibility testing, the exact
fuse.ko extracted from the signed matching modloop was loaded temporarily;
apk update and apk add fuse3 sshfs succeeded.

- /proc/filesystems listed fuse; /dev/fuse was character device 10:229, mode
  0600, owner root:root.
- sshfs 3.7.6 and fusermount3 3.18.3 were available.
- A local SFTP tree mounted successfully with sshfs -o ro; reading
  /etc/hostname succeeded and a write through the mount was rejected.
- The mount was unmounted. The temporary SSH key and test files were removed,
  loopback was restored to its prior state, and no test mount remained.
- No GGUF file was copied and no physical disk was mounted or written.

This first check confirmed the signed module ABI and Alpine userspace package
compatibility on the target hardware. The new image was then deployed and
tested separately below.

## PXE deployment and physical 0.2.1 boot

- After explicit operator authorization, the TFTP default and compatibility
  boot scripts were activated for 0.2.1. The iPXE kernel/initramfs URLs use
  /lx-rescue/0.2.1; both returned HTTP 200. The served kernel SHA-256 matched
  the signed Alpine kernel. The personalized initramfs passed gzip integrity
  validation.
- The three LX-Rescue units remained active. The existing DHCP remained the
  lease authority, the existing dnsmasq processes remained active, and the
  Yoosee/Wine processes remained running.
- The physical target was identified as Intel Core i5-2400 by CPU and NIC MAC,
  then rebooted over SSH after deployment. It returned through PXE and DHCP,
  started root SSH, and reported the expected Alpine 3.24.4 and kernel
  6.18.60-0-lts.
- Automatic FUSE boot passed: /proc/filesystems listed fuse, /proc/modules
  showed the FUSE module loaded, and /dev/fuse was character device 10:229,
  owner root:root, mode 0600.
- On the fresh 0.2.1 boot, apk update listed 28,682 packages and apk add
  fuse3 sshfs installed fuse3 3.18.3-r0 and sshfs 3.7.6-r0 in RAM.
- A localhost SFTP tree mounted with sshfs -o ro; reading /etc/hostname
  succeeded, a write was denied, and fusermount3 unmounted it. The client
  callback returned HTTP 200 with discovery-only purpose after reboot.
- Temporary SSH keys and mount files were removed, loopback was restored,
  and no test mount or local block-device filesystem remained. No GGUF was
  copied and no physical disk was mounted or written.
- The test used a local SFTP tree. No AOD server address or credentials were
  supplied, so a mount against the actual remote AOD endpoint was not tested.
- The physical client has 16,266,804 KiB RAM. The earlier 256 MiB physical boot
  did not complete, so the 256 MiB target remains unvalidated.
