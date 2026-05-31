#!/usr/bin/env python3
"""Tiny FTP server — pure stdlib, no dependencies.
   Python 3.5+ compatible. Read + write. Passive mode.
   Usage: python3 tiny_ftpd.py [port] [root]"""

import os
import socket
import sys
import threading
import time

CONTROL_PORT = 2121
BACKLOG = 5
BUF = 65536
ROOT = "/"


class FTPChannel(threading.Thread):
    """Handle one FTP control connection."""

    def __init__(self, conn, addr):
        super().__init__(daemon=True)
        self.conn = conn
        self.addr = addr
        self.buf = b""
        self.user = None
        self.pwd = ROOT
        self.passive_listener = None
        self.passive_port = None
        self.data_sock = None
        self.data_addr = None
        self.rnfr = None
        self.transfer_type = "I"

    # ---- thread entry ----

    def run(self):
        try:
            self.handle()
        except Exception as e:
            sys.stderr.write("FTPChannel error: %s\n" % e)
            import traceback
            traceback.print_exc(file=sys.stderr)
            sys.stderr.flush()
        finally:
            self.cleanup()

    # ---- helpers ----

    def send(self, msg):
        try:
            self.conn.sendall((msg + "\r\n").encode("utf-8"))
        except OSError:
            pass

    def resolve(self, path):
        """Safely resolve a path within ROOT. Returns None if path escapes root."""
        if not path or path == "/":
            return ROOT
        if path.startswith("/"):
            full = os.path.normpath(path)
        else:
            full = os.path.normpath(os.path.join(self.pwd, path))
        # ensure still under ROOT
        try:
            common = os.path.commonpath([os.path.join(ROOT, ""), os.path.join(full, "")])
        except ValueError:
            # Paths on different drives (Windows)
            return None
        if common != ROOT:
            return None
        return full.rstrip("/") or "/"

    def unix_listing(self, path):
        """Generate UNIX-style ls -l listing."""
        try:
            entries = sorted(os.listdir(path))
        except OSError:
            return ""
        lines = []
        months = "Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split()
        now = time.time()
        for e in entries:
            full = os.path.join(path, e)
            try:
                st = os.stat(full)
            except OSError:
                continue
            d = "d" if os.path.isdir(full) else "-"
            r = "rwxrwxrwx"
            lt = time.localtime(st.st_mtime)
            mon = months[lt.tm_mon - 1]
            day = lt.tm_mday
            # Show HH:MM if modified within last year, else show year
            if now - st.st_mtime < 31536000:
                ts = "%02d:%02d" % (lt.tm_hour, lt.tm_min)
            else:
                ts = str(lt.tm_year)
            lines.append("%s%s 1 root root %10d %s %2d %7s %s" % (
                d, r, st.st_size, mon, day, ts, e))
        return "\r\n".join(lines) + "\r\n" if lines else ""

    def open_data(self):
        """Wait for a client to connect to our PASV listener."""
        try:
            self.passive_listener.settimeout(30)
            self.data_sock, self.data_addr = self.passive_listener.accept()
        except (socket.timeout, OSError):
            self.send("425 Can't open data connection.")
            return False
        self.passive_listener.settimeout(None)
        return True

    def close_data(self):
        """Close data connection."""
        if self.data_sock:
            try:
                self.data_sock.close()
            except OSError:
                pass
            self.data_sock = None
            self.data_addr = None

    def close_passive(self):
        """Close passive listener socket."""
        if self.passive_listener:
            try:
                self.passive_listener.close()
            except OSError:
                pass
            self.passive_listener = None
            self.passive_port = None

    def cleanup(self):
        """Clean up all resources."""
        self.close_data()
        self.close_passive()
        try:
            self.conn.close()
        except OSError:
            pass

    def handle(self):
        """Main command dispatch loop."""
        self.send("220 TinyFTP ready")
        try:
            for raw in self._readline():
                if not raw:
                    return
                line = raw.strip()
                if not line:
                    continue
                sys.stderr.write("  [CMD] %s\n" % line)
                sys.stderr.flush()
                parts = line.split(None, 1)
                cmd = parts[0].upper()
                arg = parts[1] if len(parts) > 1 else ""
                fn = getattr(self, "cmd_" + cmd, None)
                if fn:
                    fn(arg)
                else:
                    self.send("502 Command not implemented")
        except (ConnectionResetError, BrokenPipeError, OSError):
            pass

    def _readline(self):
        """Buffered line reader over TCP."""
        while True:
            idx = self.buf.find(b"\n")
            if idx >= 0:
                line = self.buf[:idx + 1]
                self.buf = self.buf[idx + 1:]
                yield line.decode("utf-8", errors="replace").strip()
                continue
            try:
                chunk = self.conn.recv(BUF)
            except OSError:
                break
            if not chunk:
                break
            self.buf += chunk

    # ---- command handlers ----

    def cmd_USER(self, arg):
        """Set username."""
        self.user = arg
        self.send("331 OK, send password")

    def cmd_PASS(self, arg):
        """Set password (any value accepted)."""
        if self.user:
            self.send("230 Login OK")
        else:
            self.send("503 Send USER first")

    def cmd_SYST(self, arg):
        """Return system type."""
        self.send("215 UNIX Type: L8")

    def cmd_PWD(self, arg):
        """Print working directory."""
        self.send('257 "%s"' % self.pwd)

    def cmd_TYPE(self, arg):
        """Set transfer type (A=ASCII, I=binary)."""
        t = arg.strip().upper()
        if t in ("A", "I"):
            self.transfer_type = t
            self.send("200 Type set to " + t)
        else:
            self.send("504 Not supported")

    def cmd_PASV(self, arg):
        """Enter passive mode."""
        if self.passive_listener:
            self.close_passive()
        sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        sock.bind(("0.0.0.0", 0))
        sock.listen(1)
        sock.settimeout(30)
        self.passive_listener = sock
        ip, self.passive_port = sock.getsockname()
        if ip == "0.0.0.0":
            try:
                tmp = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
                tmp.connect(("8.8.8.8", 80))
                ip = tmp.getsockname()[0]
                tmp.close()
            except OSError:
                ip = "127.0.0.1"
        p1, p2 = divmod(self.passive_port, 256)
        h = ip.split(".")
        self.send("227 Entering Passive Mode (%s,%d,%d)." % (",".join(h), p1, p2))

    def cmd_LIST(self, arg):
        """Directory listing (UNIX ls -l format)."""
        # strip flags like -a, -l, -la etc — take last token as path
        if arg.strip().startswith("-"):
            tokens = arg.split()
            path = tokens[-1] if len(tokens) > 1 else ""
        else:
            path = arg
        self._do_xfer(self._do_list, path)

    def cmd_NLST(self, arg):
        """Name-only listing."""
        if arg.strip().startswith("-"):
            tokens = arg.split()
            path = tokens[-1] if len(tokens) > 1 else ""
        else:
            path = arg
        self._do_xfer(self._do_nlst, path)

    def cmd_RETR(self, arg):
        """Retrieve (download) a file."""
        self._do_xfer(self._do_retr, arg)

    def cmd_STOR(self, arg):
        """Store (upload) a file."""
        self._do_xfer(self._do_stor, arg)

    def cmd_APPE(self, arg):
        """Append to a file."""
        self._do_xfer(self._do_appe, arg)

    def _do_xfer(self, fn, arg):
        """Generic data transfer wrapper."""
        if not self.passive_listener:
            self.send("425 Use PASV first")
            return
        if not self.open_data():
            self.close_passive()
            return
        self.send("150 Opening data connection")
        try:
            fn(arg)
        finally:
            self.close_data()
            self.close_passive()

    def _do_list(self, arg):
        """Send directory listing."""
        target = self.resolve(arg) if arg else self.pwd
        if target is None or not os.path.isdir(target):
            self.send("550 Not a directory")
            return
        listing = self.unix_listing(target)
        if listing:
            self.data_sock.sendall(listing.encode("utf-8", errors="replace"))
        self.send("226 Transfer complete")

    def _do_nlst(self, arg):
        """Send name-only listing."""
        target = self.resolve(arg) if arg else self.pwd
        if target is None or not os.path.isdir(target):
            self.send("550 Not a directory")
            return
        try:
            names = "\r\n".join(sorted(os.listdir(target))) + "\r\n"
            self.data_sock.sendall(names.encode("utf-8", errors="replace"))
            self.send("226 Transfer complete")
        except OSError as e:
            self.send("550 %s" % e)

    def _do_retr(self, arg):
        """Send file contents (download)."""
        target = self.resolve(arg)
        if target is None or not os.path.isfile(target):
            self.send("550 File not found")
            return
        try:
            with open(target, "rb") as f:
                while True:
                    chunk = f.read(BUF)
                    if not chunk:
                        break
                    self.data_sock.sendall(chunk)
            self.send("226 Transfer complete")
        except OSError as e:
            self.send("550 %s" % e)

    def _do_stor(self, arg):
        """Receive file contents (upload, overwrite)."""
        target = self.resolve(arg)
        if target is None:
            self.send("550 Invalid path")
            return
        d = os.path.dirname(target)
        if d and not os.path.isdir(d):
            try:
                os.makedirs(d)
            except OSError:
                pass
        try:
            with open(target, "wb") as f:
                self.data_sock.settimeout(30)
                try:
                    while True:
                        chunk = self.data_sock.recv(BUF)
                        if not chunk:
                            break
                        f.write(chunk)
                except socket.timeout:
                    pass
            self.send("226 Transfer complete")
        except OSError as e:
            self.send("550 %s" % e)

    def _do_appe(self, arg):
        """Receive file contents (append)."""
        target = self.resolve(arg)
        if target is None:
            self.send("550 Invalid path")
            return
        try:
            with open(target, "ab") as f:
                self.data_sock.settimeout(30)
                try:
                    while True:
                        chunk = self.data_sock.recv(BUF)
                        if not chunk:
                            break
                        f.write(chunk)
                except socket.timeout:
                    pass
            self.send("226 Transfer complete")
        except OSError as e:
            self.send("550 %s" % e)

    def cmd_CWD(self, arg):
        """Change working directory."""
        if not arg or arg in (".", "/"):
            self.pwd = ROOT
            self.send("250 CWD OK")
            return
        target = self.resolve(arg)
        if target is None:
            self.send("550 Access denied")
            return
        if os.path.isdir(target):
            self.pwd = target
            self.send("250 CWD OK")
        else:
            self.send("550 No such directory")

    def cmd_CDUP(self, arg):
        """Go to parent directory."""
        self.cmd_CWD("..")

    def cmd_RMD(self, arg):
        """Remove empty directory."""
        target = self.resolve(arg)
        if target is None or target == ROOT:
            self.send("550 Access denied")
            return
        try:
            os.rmdir(target)
            self.send("250 RMD OK")
        except OSError as e:
            self.send("550 %s" % e)

    def cmd_DELE(self, arg):
        """Delete a file."""
        target = self.resolve(arg)
        if target is None:
            self.send("550 Access denied")
            return
        try:
            os.remove(target)
            self.send("250 DELE OK")
        except OSError as e:
            self.send("550 %s" % e)

    def cmd_MKD(self, arg):
        """Create directory."""
        target = self.resolve(arg)
        if target is None:
            self.send("550 Access denied")
            return
        try:
            os.makedirs(target, exist_ok=True)
            self.send('257 "%s" directory created' % target)
        except OSError as e:
            self.send("550 %s" % e)

    def cmd_RNFR(self, arg):
        """Rename: specify source."""
        target = self.resolve(arg)
        if target is None or not os.path.exists(target):
            self.send("550 File not found")
            return
        self.rnfr = target
        self.send("350 Ready for destination")

    def cmd_RNTO(self, arg):
        """Rename: specify destination."""
        if not self.rnfr:
            self.send("503 Send RNFR first")
            return
        dest = self.resolve(arg)
        if dest is None:
            self.send("550 Access denied")
            self.rnfr = None
            return
        try:
            os.rename(self.rnfr, dest)
            self.send("250 Rename OK")
        except OSError as e:
            self.send("550 %s" % e)
        self.rnfr = None

    def cmd_SIZE(self, arg):
        """Return file size in bytes."""
        target = self.resolve(arg)
        if target and os.path.isfile(target):
            self.send("213 %d" % os.path.getsize(target))
        else:
            self.send("550 File not found")

    def cmd_QUIT(self, arg):
        """Close connection."""
        self.send("221 Bye")


def main():
    """TCP listener loop."""
    global ROOT
    port = int(sys.argv[1]) if len(sys.argv) > 1 else CONTROL_PORT
    ROOT = sys.argv[2] if len(sys.argv) > 2 else ROOT
    srv = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    srv.bind(("0.0.0.0", port))
    srv.listen(BACKLOG)
    sys.stdout.write("TinyFTP listening on port %d  (root=%s)\n" % (port, ROOT))
    sys.stdout.flush()
    while True:
        try:
            conn, addr = srv.accept()
        except OSError:
            break
        sys.stdout.write("  connect %s:%d\n" % (addr[0], addr[1]))
        sys.stdout.flush()
        FTPChannel(conn, addr).start()


if __name__ == "__main__":
    main()
