#!/bin/sh
set -e
echo "[tiny-ftpd] Installing..."
cp tiny_ftpd.py /usr/local/bin/tiny_ftpd.py
chmod +x /usr/local/bin/tiny_ftpd.py
mkdir -p /etc/systemd/system
cp ftpd.service /etc/systemd/system/ftpd.service
systemctl daemon-reload
systemctl enable ftpd
systemctl start ftpd
echo "[tiny-ftpd] Done. Listening on port 2121"
