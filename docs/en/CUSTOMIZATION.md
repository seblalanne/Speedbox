# SpeedBox Customization Guide

This guide explains how to modify and extend SpeedBox for your specific needs.

---

## 1. Adding a Language

SpeedBox ships with French (fr) and English (en). Adding a third language requires changes to one file only: `static/js/i18n.js`.

### Step 1: Add the translation dictionary

In `static/js/i18n.js`, the `TRANSLATIONS` object contains `fr` and `en` sub-objects. Add a new sub-object for your language. For example, to add German:

```javascript
var TRANSLATIONS = {
  fr: {
    'nav.home': 'Accueil',
    // ... existing French translations
  },
  en: {
    'nav.home': 'Home',
    // ... existing English translations
  },
  de: {
    'nav.home': 'Startseite',
    'nav.speedtest': 'Geschwindigkeitstest',
    'nav.network': 'Netzwerk',
    'nav.diagnostic': 'Diagnose',
    'nav.history': 'Verlauf',
    // ... translate all ~250 keys
  }
};
```

You must provide all keys. Any missing key will fall back to French (the fallback language in the `t()` function).

### Step 2: Update the language toggle

The current `toggleLang()` function only toggles between two languages:

```javascript
function toggleLang() {
  setLang(getLang() === 'fr' ? 'en' : 'fr');
}
```

Replace it with a cycle through all available languages:

```javascript
function toggleLang() {
  var langs = ['fr', 'en', 'de'];
  var current = getLang();
  var idx = langs.indexOf(current);
  var next = langs[(idx + 1) % langs.length];
  setLang(next);
}
```

### Step 3: Update the toggle button label

In `applyTranslations()`, the button label currently shows the "other" language. For a multi-language toggle, show the current language code or the next language:

```javascript
// In applyTranslations(), replace the label logic:
var lang = getLang();
var label = lang.toUpperCase();  // Shows current language: "FR", "EN", "DE"
```

### Step 4: Update getLocale()

Add the locale mapping for date/number formatting:

```javascript
function getLocale() {
  var locales = { fr: 'fr-FR', en: 'en-GB', de: 'de-DE' };
  return locales[getLang()] || 'en-GB';
}
```

### Step 5: Update base.html default language

In `templates/base.html`, the `<html lang="fr">` attribute sets the initial language. This is overridden by `applyTranslations()` on page load, so it only affects the brief moment before JavaScript executes. You can leave it as `fr` or change it to your preferred default.

---

## 2. Changing the Theme

SpeedBox uses a dark theme defined in `static/css/style.css`. Here are the key colors and how to change them.

### Key Color Variables

| Color | Usage | CSS locations |
|---|---|---|
| `#0a0e17` | Page background (body) | `body { background: #0a0e17; }` |
| `#131a2b` | Card/navbar background | `.navbar`, `.card`, `.section-collapse`, multiple components |
| `#00d4ff` | Primary accent (cyan) | Brand text, borders, buttons, links, active states |
| `#e0e0e0` | Primary text color | `body { color: #e0e0e0; }` |
| `#8899aa` | Secondary text / inactive links | `.nav-link { color: #8899aa; }` |
| `#1a2540` | Hover/active background | `.nav-link:hover`, `.nav-link.active` |
| `#1e3a5f` | Border color for buttons | `.lang-btn { border: 1px solid #1e3a5f; }` |

### Creating a Light Theme

To convert to a light theme, replace the core colors:

```css
/* Light theme overrides */
body {
    background: #f5f7fa;
    color: #1a1a2e;
}

.navbar, .bottom-bar {
    background: #ffffff;
    border-color: #0077b6;
}

.nav-brand {
    color: #0077b6;
}

.card, .section-collapse {
    background: #ffffff;
    border: 1px solid #e0e0e0;
}

.nav-link {
    color: #666;
}

.nav-link:hover, .nav-link.active {
    color: #1a1a2e;
    background: #f0f0f5;
}
```

You will also need to adjust Chart.js colors in the template JavaScript (axis labels, grid lines, etc.) and the brand logo filter in `.brand-logo`.

### Accent Color Change

To change the accent from cyan (`#00d4ff`) to another color, perform a global find-and-replace in `style.css`. Also update:

- `templates/base.html`: the footer link color (`style="color:#00d4ff"`)
- Any `rgba(0,212,255,...)` references (these are the same cyan color with opacity)

---

## 3. Adding a Diagnostic Tool

Example with `whois`.

### Backend (`web/diagnostics.py`)

```python
@on_diagnostic('whois')                        # event `run_whois`
def handle_whois(data):
    host = parse_host(data.get('host', ''))   # core/validation.py: never raw input
    if not host:
        diag_error('whois', message_key='srv.invalid_target')
        return
    try:
        result = subprocess.run(['whois', host], capture_output=True, text=True, timeout=30)
        emit('whois_result', {'output': result.stdout})
    except Exception as e:
        diag_error('whois', message=str(e))
```

`on_diagnostic` checks that the data is an object and takes one of the diagnostic places. For a long, stoppable tool follow `handle_ping` and `stream_ping`: `jobs.add`, `job.attach(process)`, then `stop_process` and `jobs.remove` in `finally`, and add its name to `DIAGNOSTIC_TOOLS` (`web/runtime.py`).

In another `web/` module, declare an event with `on_object_event(event, refuse)` (`web/runtime.py`) and a route with the module's `blueprint`. A new blueprint is added to the registration loop of `app.py`, and a new module to its imports. A page that must stay readable under a public name is added to `OPEN_ENDPOINTS` (`web/security.py`).

### Frontend and translations

Add a section to `templates/diagnostic.html` following the DNS one. Escape any data inserted as HTML with `escapeHtml`. Add the keys to both languages in `static/js/i18n.js`. Add tests in `tests/` (see [CONTRIBUTING](../../CONTRIBUTING.md)).

---

## 4. Changing the Default Network Interface

The status display follows the `ETH_INTERFACE` environment variable, else `eth0` if present, else the default route interface.

```ini
# sudo systemctl edit speedbox
[Service]
Environment=ETH_INTERFACE=end0
```

Network **configuration** (Network page) remains tied to `eth0`: `parse_eth0_config()` and `write_eth0_config()` in `netconfig/wired.py`, `api_network_apply()` in `web/network.py`. `wlan0` is also fixed.

---

## 5. Disabling Features

Remove the routes or handlers in `web/`, then the template sections:

| Feature | Routes and handlers | Templates |
|---|---|---|
| FTP/SFTP | `web/ftp.py`: `/api/ftp/*` routes | `network.html` |
| Network configuration | `web/network.py`: `/api/network/apply`, `/api/network/vlan*` | `network.html` |
| QuickTest | `web/quicktest.py`: `start_quicktest`, `stop_quicktest` | `_quicktest.html` and the pages including it |
| Reboot | `web/system.py`: `/api/reboot` | `index.html` |

Disabling network configuration and reboot is advised when untrusted people can reach SpeedBox.

---

## 6. Running Without Root

By default, SpeedBox runs as root because several operations require elevated privileges. Here is how to run as a non-root user with selective sudo.

### Operations That Require Root

| Operation | Command | Why |
|---|---|---|
| Set IP address | `ip addr add/flush` | Modifying network interfaces requires CAP_NET_ADMIN |
| Set routes | `ip route add/del` | Modifying routing table requires CAP_NET_ADMIN |
| Create VLANs | `ip link add` | Creating network interfaces requires CAP_NET_ADMIN |
| Read link speed | `ethtool` | Accessing NIC registers requires root |
| Reboot system | `sudo reboot` | System control requires root |
| Restart service | `sudo systemctl restart` | Service management requires root |
| Write /etc/network/interfaces | Direct file write | File is owned by root |
| Write /etc/resolv.conf | Direct file write | File is owned by root |

### Step 1: Create a dedicated user

```bash
sudo useradd -r -s /bin/false -d /opt/speedbox speedbox
sudo chown -R speedbox:speedbox /opt/speedbox
sudo chown -R speedbox:speedbox /opt/speedbox/config
sudo chown -R speedbox:speedbox /opt/speedbox/results
```

### Step 2: Configure sudoers

Create a sudoers file that allows the speedbox user to run specific commands without a password:

```bash
sudo visudo -f /etc/sudoers.d/speedbox
```

```
speedbox ALL=(root) NOPASSWD: /usr/sbin/ip
speedbox ALL=(root) NOPASSWD: /usr/sbin/ethtool
speedbox ALL=(root) NOPASSWD: /sbin/reboot
speedbox ALL=(root) NOPASSWD: /usr/bin/systemctl restart speedbox
speedbox ALL=(root) NOPASSWD: /usr/sbin/ifup
speedbox ALL=(root) NOPASSWD: /usr/sbin/ifdown
```

### Step 3: Modify the subprocess calls

Commands are run by `netconfig/ip_command.py` (`run_ip`, every `ip` command that changes something), `netconfig/wired.py` (`ifup`, `ifdown`) and `netconfig/readings.py` (`ethtool`); `web/system.py` already calls `sudo`. Prefix all privileged commands with `sudo`. For example:

```python
# Before:
subprocess.run(['ip', *arguments], ...)  # run_ip

# After:
subprocess.run(['sudo', 'ip', *arguments], ...)
```

Commands that need the `sudo` prefix:
- All `ip` commands (addr, link, route)
- `ethtool`
- `ifup` / `ifdown`

For writing `/etc/network/interfaces` and `/etc/resolv.conf`, you would need to either:
- Use `sudo tee` via subprocess instead of direct `open()`
- Or grant write permission on those specific files to the speedbox group

### Step 4: Update the service file

```ini
[Service]
Type=simple
User=speedbox
Group=speedbox
WorkingDirectory=/opt/speedbox
ExecStart=/opt/speedbox/venv/bin/python app.py
```

### Step 5: Handle non-root tools

The following tools work without root and need no changes:
- `iperf3`
- `mtr` (uses raw sockets via setuid bit, typically already set)
- `ping` (uses setuid or CAP_NET_RAW, typically already set)
- `traceroute` (may need `sudo` depending on your system)
- `nslookup`

Check if mtr and ping have the correct capabilities:

```bash
ls -la /usr/bin/mtr-packet
# Should show setuid bit: -rwsr-xr-x
getcap /usr/bin/ping
# Should show: cap_net_raw=ep
```

### Trade-offs

Running without root improves security isolation but adds complexity. For a dedicated test appliance on an isolated network (the typical SpeedBox deployment), running as root is an acceptable trade-off. The non-root approach is recommended if SpeedBox is exposed to untrusted users or accessible from the internet.
