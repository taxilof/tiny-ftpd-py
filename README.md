# tiny-ftpd-py

A minimal, dependency-free FTP server written in pure Python.
Requires only the standard library — no pip installs, no external packages.
Works on **Python 3.5+**, runs on Linux, macOS, and any system with a working
Python socket stack.

## Why?

Sometimes you just need to throw files over the network quickly — embedded
systems, recovery environments, quick debugging — and pulling in a full FTP
library is overkill. This single-file server is ~400 lines, easy to read, easy
to patch, and easy to deploy.

## Features

- **Pure stdlib** — `socket`, `os`, `sys`, `threading`, `time`. Nothing else.
- **Python 3.5+ compatible** — runs on musl-based Linux (Alpine, OpenWrt), old distros, etc.
- **Passive mode** — works behind NAT and with modern FTP clients.
- **Read + write** — full upload, download, append, directory listing, rename, create, delete.
- **Multi-threaded** — each connection handled in a daemon thread.
- **Root-jailed** — all paths are resolved under the configured root directory; path traversal is blocked.
- **Portable** — single file, single script, zero config files.

## Usage

```bash
# Default: port 2121, root = /
python3 tiny_ftpd.py

# Custom port and root directory
python3 tiny_ftpd.py 2121 /home/user/ftp-share

# Run in background
nohup python3 tiny_ftpd.py 2121 /tmp/share &
```

### Arguments

| Arg  | Default | Description                |
|------|---------|----------------------------|
| port | `2121`  | Control listener port      |
| root | `/`     | Root directory for all FTP access |

## Supported FTP Commands

| Command   | Description                          |
|-----------|--------------------------------------|
| `USER`    | Set username (any value accepted)    |
| `PASS`    | Set password (any value accepted)    |
| `SYST`    | Returns `UNIX Type: L8`              |
| `PWD`     | Print working directory              |
| `CWD`     | Change working directory             |
| `CDUP`    | Go to parent directory               |
| `TYPE`    | Set transfer type (`A` or `I`)       |
| `PASV`    | Enter passive mode                   |
| `LIST`    | Directory listing (UNIX `ls -l` format) |
| `NLST`    | Name-only listing                    |
| `RETR`    | Download a file                      |
| `STOR`    | Upload a file (overwrite)            |
| `APPE`    | Append to a file                     |
| `DELE`    | Delete a file                        |
| `MKD`     | Create a directory                   |
| `RMD`     | Remove an empty directory            |
| `RNFR`    | Rename: specify source               |
| `RNTO`    | Rename: specify destination          |
| `SIZE`    | Return file size in bytes            |
| `QUIT`    | Close connection                     |

Any unrecognized command returns `502 Command not implemented`.

## Architecture

```
tiny_ftpd.py
├── main()              # TCP listener loop, accepts connections
└── FTPChannel(thread)  # Per-connection handler
    ├── _readline()     # Buffered line reader over TCP
    ├── handle()        # Command dispatch loop
    ├── resolve()       # Safe path resolution (root-jailed)
    ├── PASV/TYPE/...   # Individual command handlers
    ├── _do_retr/stor/appe/list/nlst   # Data transfer functions
    └── cleanup()       # Socket teardown
```

The server listens on the configured control port. Each incoming connection spawns
a new `FTPChannel` thread. Data connections are opened on-demand via passive
mode (`PASV`) — the server binds a random local port and tells the client where
to connect.

### Path Safety

All paths are resolved through `resolve()`, which:
1. Joins relative paths against the current working directory (`pwd`).
2. Normalizes the result (`os.path.normpath`).
3. Verifies the result is still under the configured `ROOT`.
4. Returns `None` (access denied) if the path escapes the root.
5. Handles cross-drive path errors gracefully (Windows).

### Logging

- **stdout**: connection events, "listening" banner.
- **stderr**: individual FTP commands (`[CMD] STOR file.txt`).

## Security Notes

This is a **simple tool**, not a hardened production server:

- Authentication accepts any username/password (no real auth).
- No TLS/SSL support (plain FTP only).
- Passive mode port is OS-assigned (dynamic), not from a fixed range.
- Intended for trusted local networks, development, and embedded/recovery use.

If you need TLS, real auth, and hardening — use
[pyftpdlib](https://github.com/giampaolo/pyftpdlib) or a proper FTP daemon.

## Mounting with curlftpfs

On a Linux host you can mount the FTP server as a local filesystem using
`curlftpfs` (FUSE). This makes the remote device appear as a regular directory.

```bash
# Install curlftpfs
sudo apt install curlftpfs   # Debian/Ubuntu

# Create mount point and mount (read-write)
mkdir -p /mnt/neato-ftp
curlftpfs -o allow_other ftp://<device-ip>:2121 /mnt/neato-ftp

# Read-only mount
fusermount -u /mnt/neato-ftp
curlftpfs -o allow_other,ro ftp://<device-ip>:2121 /mnt/neato-ftp

# Unmount
fusermount -u /mnt/neato-ftp
```

Once mounted, the full remote filesystem is accessible as a regular directory:
navigate, read, write, copy files — all through standard shell commands.

> **Note:** Uses plain FTP with no authentication. Suitable only on trusted
> local networks.

## Testing on Embedded Systems

This was originally written for use on resource-constrained devices (e.g.
the Neato D8 vacuum robot running a musl-based Linux with Python 3.5).

### Quick Deploy (HTTP)

```bash
# From host, serve the file via HTTP
python3 -m http.server 8766

# On the device (busybox wget)
wget -O tiny_ftpd.py http://<host-ip>:8766/tiny_ftpd.py
python3 tiny_ftpd.py 2121 /tmp
```

### Systemd Service (Neato D8)

The repository includes two convenience files for running tiny-ftpd as a
persistent service on the Neato D8:

- **`install.sh`** — copies `tiny_ftpd.py` to `/usr/local/bin/` and
  `ftpd.service` to `/etc/systemd/system/`, then enables and starts the
  service. Includes error checking for missing files.
- **`ftpd.service`** — systemd unit that runs the server on port 2121 with
  root `/`, auto-restarts on failure.

```bash
# On the Neato (after copying the files)
sh install.sh

# Check status
systemctl status ftpd

# View logs
journalctl -u ftpd -n 50
```

The service is configured with `Restart=on-failure` and `RestartSec=5`,
so it comes back automatically after crashes or unexpected exits.

## License

MIT License — see [LICENSE](LICENSE) for details.
