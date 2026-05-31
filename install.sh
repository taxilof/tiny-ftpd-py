#!/bin/sh
set -e
echo "[tiny-ftpd] Installing..."
if [ ! -f tiny_ftpd.py ]; then
    echo "[tiny-ftpd] Error: tiny_ftpd.py not found in current directory" >&2
    exit 1
fi
if [ ! -f ftpd.service ]; then
    echo "[tiny-ftpd] Error: ftpd.service not found in current directory" >&2
    exit 1
fi
cp tiny_ftpd.py /usr/local/bin/tiny_ftpd.py
chmod +x /usr/local/bin/tiny_ftpd.py
mkdir -p /etc/systemd/system
cp ftpd.service /etc/systemd/system/ftpd.service
systemctl daemon-reload
systemctl enable ftpd
systemctl start ftpd
echo "[tiny-ftpd] Done. Service installed and running on port 2121"
echo "[tiny-ftpd] Check status: systemctl status ftpd"
