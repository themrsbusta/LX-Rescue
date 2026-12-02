# Read-only SSHFS in LX-Rescue 0.2.1

LX-Rescue 0.2.1 includes the FUSE kernel module extracted from the same
signature-verified Alpine 3.24.4 modloop as its Linux 6.18.60-0-lts kernel.
At boot, the init script loads the module and exposes /dev/fuse as a
root-owned character device with mode 0600. No SSHFS package is added to the
base image.

After the rescue client has DHCP and Internet access, install the userspace
tools into RAM:

```sh
apk update
apk add fuse3 sshfs
```

Create a mount point in /run and mount an SFTP directory read-only:

```sh
mkdir -p /run/aod
sshfs -o ro,StrictHostKeyChecking=yes user@server:/remote/path /run/aod
```

Use the SSH host key and account already trusted for the target server. Do not
disable host-key checks for a real remote host. The mounted tree is available
under /run/aod; read operations are allowed and writes through the mount are
rejected. No GGUF files need to be copied to the rescue client.

Unmount when finished:

```sh
fusermount3 -u /run/aod
rmdir /run/aod
```

APK packages, repository indexes, the FUSE mount, and other files under /run
exist only in RAM. A reboot clears them and starts again from the clean PXE
image. LX-Rescue does not mount local disks automatically.

## Operator checks

```sh
grep -w fuse /proc/filesystems
test -c /dev/fuse
stat -c '%a %U:%G %t:%T' /dev/fuse
sshfs --version
```

Expected device metadata is mode 600, owner root:root, major/minor 10:229
(shown by stat as hexadecimal a:e5). The base image has no non-root
accounts; the node remains inaccessible to other users.
