# SpeedBox Installation Guide

## 1. Prerequisites

### Hardware

- Raspberry Pi 5 (recommended) or Raspberry Pi 4
- MicroSD card (16 GB minimum)
- Ethernet connection (required for network testing)
- Power supply appropriate for your Pi model

### Software

- DietPi or Raspberry Pi OS (Debian 12 Bookworm or newer)
- Python 3.11 or newer (Python 3.13 recommended)
- Root access (required for network configuration commands)

## 2. Install System Packages

SpeedBox depends on several system-level network tools. Install them with apt:

```bash
sudo apt update
sudo apt install -y iperf3 mtr traceroute ethtool dnsutils
```

**Package purposes:**
- `iperf3` -- bandwidth/throughput testing
- `mtr` -- advanced traceroute with statistics (My TraceRoute)
- `traceroute` -- basic route tracing
- `ethtool` -- Ethernet link speed detection
- `dnsutils` -- provides `nslookup` for DNS lookups

Also required: `python3-venv` and `git`, plus `ping` (`iputils-ping`) if your system does not ship it.

Verify each tool is available:

```bash
iperf3 --version
mtr --version
traceroute --version
ethtool --version
nslookup -version
```

## 3. Clone the Repository

```bash
cd /opt
sudo git clone https://github.com/seblalanne/Speedbox.git speedbox
sudo chown -R root:root /opt/speedbox
cd /opt/speedbox
```

If you do not have git installed:

```bash
sudo apt install -y git
```

## 4. Set Up Python Virtual Environment

Create an isolated Python environment and install dependencies:

```bash
cd /opt/speedbox
python3 -m venv venv
source venv/bin/activate
pip install --upgrade pip
pip install -r requirements.txt
```

This installs:
- Flask 3.1.3
- Flask-SocketIO 5.6.1
- gevent 25.9.1
- paramiko 5.0.1
- requests 2.33.1

## 5. Initial Configuration

Create the required directories:

```bash
mkdir -p /opt/speedbox/config
mkdir -p /opt/speedbox/results
```

These directories will be populated automatically at runtime:
- `config/.secret_key` -- auto-generated Flask secret key
- `config/.fernet_key` -- key encrypting the saved FTP password
- `config/ftp_config.json` -- created when user saves FTP settings
- `config/servers.json` -- saved servers (see below)
- `config/public_servers.cache.json` -- public server list downloaded from iperf.fr, when the Internet is reachable and the current list is older than a day
- `results/*.json` -- created as tests are run

### config/servers.json

`config/servers.json` holds your iperf3 servers. It is created on first use from `defaults/servers.json` (or from the list of an earlier version). Edit it through the web interface or by hand; if it becomes unreadable, SpeedBox reports it and does not overwrite it.

```json
[
  {
    "name": "France",
    "host": "iperf3.moji.fr",
    "port": 5200,
    "port_end": 5240,
    "favorite": true
  }
]
```

`port_end` is optional: it marks the end of a port range.

## 6. Set Up the systemd Service

Copy the provided service file and enable it:

```bash
sudo cp /opt/speedbox/speedbox.service /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable speedbox
sudo systemctl start speedbox
```

The service file (`speedbox.service`) configures:
- Runs as root (required for ip, ethtool, reboot commands)
- Starts after network.target
- Automatically restarts on failure (3-second delay)
- Working directory: `/opt/speedbox`
- Executable: `/opt/speedbox/venv/bin/python app.py`

## 7. Verification

### Check service status

```bash
sudo systemctl status speedbox
```

Expected output should show `active (running)`.

### Check the application log

```bash
sudo journalctl -u speedbox -f
```

You should see:

```
==================================================
  SpeedBOX - http://0.0.0.0:5000
==================================================
```

### Test HTTP access

From the Raspberry Pi itself:

```bash
curl http://localhost:5000/api/status
```

This should return a JSON response with eth0/wlan0 status information.

### Browser access

Open a web browser and navigate to:

```
http://<raspberry-pi-ip>:5000
```

Replace `<raspberry-pi-ip>` with the actual IP address of your Pi. You should see the SpeedBox dashboard with system status cards.

## 8. Optional Configuration

### Reverse Proxy (nginx)

To run SpeedBox behind nginx (for example, to serve on port 80 or with SSL):

```bash
sudo apt install -y nginx
```

Create the nginx configuration:

```bash
sudo nano /etc/nginx/sites-available/speedbox
```

```nginx
server {
    listen 80;
    server_name speedbox.local;

    location / {
        proxy_pass http://127.0.0.1:5000;
        proxy_http_version 1.1;
        proxy_set_header Upgrade $http_upgrade;
        proxy_set_header Connection "upgrade";
        proxy_set_header Host $http_host;
        proxy_set_header X-Real-IP $remote_addr;
        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Proto $scheme;
        proxy_read_timeout 86400;
    }
}
```

The `proxy_set_header Upgrade` and `Connection "upgrade"` lines are essential for WebSocket support. The `proxy_read_timeout 86400` prevents nginx from closing long-running WebSocket connections.

**Origin check**: the application rejects (403 error, and failed Socket.IO connection) requests whose `Origin` header does not match the host. The proxy must therefore forward:

- `Host` exactly as received from the browser, port included (`$http_host`, not `$host`);
- `X-Forwarded-Proto $scheme`, required by Socket.IO behind TLS;
- `Upgrade` and `Connection` for WebSockets;
- if the proxy is reached by a public name (with a dot, other than `.local`, `.lan`, `.home`, `.home.arpa`), add that name to `config/allowed_hosts` (see [Security and limitations](#security-and-limitations));
- if the proxy rewrites `Host`, also add `proxy_set_header X-Forwarded-Host $http_host;`.

Enable and start:

```bash
sudo ln -s /etc/nginx/sites-available/speedbox /etc/nginx/sites-enabled/
sudo rm /etc/nginx/sites-enabled/default
sudo nginx -t
sudo systemctl restart nginx
```

### SSL with Let's Encrypt

If your Pi is publicly accessible:

```bash
sudo apt install -y certbot python3-certbot-nginx
sudo certbot --nginx -d speedbox.yourdomain.com
```

> **Warning**: HTTPS adds no authentication. Do not expose SpeedBox to the Internet without authentication at the proxy level (and without blocking direct access to port 5000). See [Security and limitations](#security-and-limitations).

### Firewall (ufw)

```bash
sudo apt install -y ufw
sudo ufw allow 22/tcp    # SSH
sudo ufw allow 80/tcp    # HTTP
sudo ufw allow 443/tcp   # HTTPS (if using SSL)
sudo ufw allow 5000/tcp  # SpeedBox direct (optional, skip if using reverse proxy)
sudo ufw enable
```

## 9. Update Procedure

To update SpeedBox to the latest version:

```bash
cd /opt/speedbox
sudo cp -p servers.json /root/servers.json.bak
sudo git checkout -- servers.json config/public_servers.json
sudo git remote set-url origin https://github.com/seblalanne/Speedbox.git
sudo git pull --ff-only origin main
sudo cp -p /root/servers.json.bak servers.json
sudo venv/bin/pip install -r requirements.txt
sudo systemctl restart speedbox
```

If Git reports `dubious ownership` (folder owned by another account), run `sudo git config --global --add safe.directory /opt/speedbox`, then resume from `git checkout`.

From a 1.x version, the `git remote set-url` line is required: the project account `dashand` is now `seblalanne`, the old name belongs to another account, and the redirect may stop.

The two `cp` lines save your list and put it back. It is taken over into `config/servers.json` on restart. If `git pull` fails, still run the second `cp` line, without rerunning the first.

The same commands apply from a 2.0 pre-release with an edited list: there `git pull` and the old `install.sh` stop, and nothing is automatic. The public list downloaded by a 1.x version is not carried over: the shipped one replaces it, then it is refreshed automatically.

For Docker, copy the list **before** recreating the container: see [README.docker.md](../../README.docker.md#mise-à-jour--updating).

After a kill or a power cut, Git may report `index.lock` or another `*.lock`. Make sure no `git` is running (`pgrep -a git`), then `cd /opt/speedbox && sudo find .git -name '*.lock' -print -delete` and run the update again. If an update from 1.x was cut during `git merge` (the service no longer starts), this is not enough: follow [the repair procedure](../../CHANGELOG.md#mise-à-jour-1x-coupée-pendant-le-git-merge--1x-update-cut-during-git-merge).

Check for any issues after update:

```bash
sudo systemctl status speedbox
sudo journalctl -u speedbox --since "5 minutes ago"
```

Note: your results, keys, FTP settings and `config/servers.json` are ignored by Git and are kept. Without Git (`rsync`, `scp` or files copied over), run `cd /opt/speedbox && sudo cp -n servers.json config/servers.json` on the SpeedBox **before** copying; with `rsync --delete`, exclude `config/` and `results/`.

## 10. Uninstall Procedure

To completely remove SpeedBox:

```bash
# Stop and disable the service
sudo systemctl stop speedbox
sudo systemctl disable speedbox
sudo rm /etc/systemd/system/speedbox.service
sudo systemctl daemon-reload

# Remove application files
sudo rm -rf /opt/speedbox

# Remove nginx config (if applicable)
sudo rm /etc/nginx/sites-enabled/speedbox
sudo rm /etc/nginx/sites-available/speedbox
sudo systemctl restart nginx
```

Optionally remove system packages that were installed only for SpeedBox:

```bash
sudo apt remove --purge iperf3 mtr traceroute ethtool dnsutils
```

## Security and limitations

### Public default passwords

The DietPi image and the automatic install script use WiFi `SpeedBox` / `speedbox` and SSH password `dietpi` (users `dietpi` and `root`). These values are public. For a permanent installation, change them: `sudo passwd root`, `sudo passwd dietpi`, and `wpa_passphrase` in `/etc/hostapd/hostapd.conf` followed by `sudo systemctl restart hostapd`.

The WiFi access point gives access to the SpeedBox interface only: no Internet, no SSH. The interface can however run tests towards the wired network. This applies to new installations.

### Measurement limits

- 1 Gbit/s at most per test, all streams together (Max included).
- A 1 Gbit/s link cannot be validated at 100% (about 948 Mbit/s of UDP payload at best). A warning is shown on a Raspberry Pi or on a port of 1 Gbit/s or less.
- A UDP run emitting less than 98% of the requested rate is marked inconclusive; in QuickTest and line qualification, so is one where a second exceeds that rate by more than 5% (and by more than 2 datagrams).
- An iperf3 server runs one test per port: with a port range (`5200-5209`), up to 10 ports are tried.
- One throughput test at a time.

### No authentication

SpeedBox has **no authentication** (by design):

- Anyone who can reach it (LAN or WiFi) can control it: network settings, reboot, history, tests against LAN hosts.
- DNS rebinding: changes, data reads and Socket.IO are only accepted when SpeedBox is called by an IP address, `localhost`, a name without a dot or a name ending in `.local`, `.lan`, `.home`, `.home.arpa`. Otherwise the interface shows the refused name (403 error). Open SpeedBox by its IP address, or add the name, one per line, to `/opt/speedbox/config/allowed_hosts` (`#` for comments, read without restart). Under a refused name, the pages and static files still load, with the banner, but hold no data: every data read (history, status, settings, saved servers, campaigns, archives and downloads, all of `/api/`) is refused too. A script or monitoring tool reading the API through a public name needs that name in the file. A page asked under a refused name and received by the Wi-Fi access point (address `192.168.10.1` of the box) is redirected to `http://192.168.10.1:5000/`.
- After a network or DNS change made from the interface, the saved FTP password is forgotten and must be typed again.
- On the network the box is plugged into, a malicious DNS server or gateway can hijack connections: impersonate the box's name over HTTP, or redirect the name of a saved FTP server and receive the password (FTP is cleartext; FTPS certificates and SFTP host keys are not verified).

**The host key of the SFTP server is not checked**: someone in the middle of the network can pose as the server and capture the password and the results. Export over a trusted network only, with an account kept for this use.

**Recommendation**: use it on a trusted network, for occasional use, and do not expose it to the Internet.

---

## Troubleshooting

### Service fails to start

Check the journal for errors:

```bash
sudo journalctl -u speedbox -n 50
```

Common causes:
- Python venv not created or dependencies not installed
- Port 5000 already in use by another application
- Missing system packages (iperf3, mtr, etc.)

### Cannot access from browser

- Verify the service is running: `sudo systemctl status speedbox`
- Check if the port is open: `ss -tlnp | grep 5000`
- Ensure no firewall is blocking port 5000
- Try accessing from the Pi itself: `curl http://localhost:5000`

### iperf3 tests fail

- Verify iperf3 is installed: `iperf3 --version`
- Test connectivity to the iperf3 server manually: `iperf3 -c <server> -p <port> -t 5`
- Check if the server is busy (iperf3 public servers only accept one connection at a time)

### Network configuration changes cause loss of access

If you change the IP address via the Network page and lose access:
- Connect to the Pi via console (HDMI + keyboard) or serial
- The previous configuration is backed up at `/etc/network/interfaces.bak`
- Restore it: `sudo cp /etc/network/interfaces.bak /etc/network/interfaces && sudo reboot`

### WebSocket connection fails

- If behind a reverse proxy, ensure the `Upgrade` and `Connection` headers are forwarded
- Check browser console (F12) for WebSocket errors
- On a 403 error or a refused Socket.IO connection, check that the proxy forwards `Host $http_host` (port included) and `X-Forwarded-Proto $scheme`; if it rewrites `Host`, add `X-Forwarded-Host $http_host` (see section 8)

---

## Long-term stability — Daily reboot

On Raspberry Pi, continuous operation can lead to gradual performance degradation (memory fragmentation, process accumulation). A daily automatic reboot helps maintain system stability.

### Setup

Edit the root crontab:

```bash
sudo crontab -e
```

Add the following line to reboot every day at 4:00 AM:

```
0 4 * * * /sbin/reboot
```

The SpeedBox service will automatically restart after the reboot thanks to the `Restart=always` parameter in `speedbox.service`.

> **Note**: Choose an off-peak time appropriate for your usage. The reboot takes approximately 30 seconds.
