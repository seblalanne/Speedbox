#!/bin/bash
# =============================================================================
# SpeedBox - Script de configuration de la partition boot DietPi
# =============================================================================
# Usage : bash apply-config.sh /chemin/vers/partition/boot
#         bash apply-config.sh /media/user/bootfs
#
# Ce script est autonome : il n'a besoin d'aucun autre fichier.
# Toute la configuration (locale, timezone, hostname) est gérée au premier boot.
# =============================================================================

set -e

BOOT_DIR="${1:-}"

if [ -z "$BOOT_DIR" ]; then
    echo "Usage: bash apply-config.sh /chemin/vers/partition/boot"
    echo "Exemple: bash apply-config.sh /media/user/bootfs"
    exit 1
fi

if [ ! -f "$BOOT_DIR/dietpi.txt" ]; then
    echo "Erreur: $BOOT_DIR/dietpi.txt introuvable."
    echo "Vérifiez que la partition boot est bien montée."
    exit 1
fi

echo "============================================"
echo "  SpeedBox - Configuration DietPi"
echo "============================================"

echo "[1/2] Application des paramètres dans dietpi.txt..."

sed -i 's/^AUTO_SETUP_AUTOMATED=.*/AUTO_SETUP_AUTOMATED=1/' "$BOOT_DIR/dietpi.txt"

echo "  OK"

echo "[2/2] Écriture du script d'installation automatique..."

cat > "$BOOT_DIR/Automation_Custom_Script.sh" << 'INSTALL_SCRIPT'
#!/bin/bash
# =============================================================================
# SpeedBox - Script d'installation automatique pour DietPi
# Ce script est execute automatiquement au premier boot par DietPi
# =============================================================================
set -e

REPO_URL="https://github.com/seblalanne/Speedbox.git"
INSTALL_DIR="/opt/speedbox"

echo "=========================================="
echo "  SpeedBox - Installation automatique"
echo "=========================================="

# 0. Configuration systeme
echo "[0/6] Configuration systeme..."
# Les fichiers sont ecrits directement : au premier demarrage, timedatectl et localectl echouent
ln -sf /usr/share/zoneinfo/Europe/Paris /etc/localtime
echo 'Europe/Paris' > /etc/timezone
sed -i 's/^XKBLAYOUT=.*/XKBLAYOUT="fr"/' /etc/default/keyboard 2>/dev/null || true
echo 'SpeedBox' > /etc/hostname
sed -i 's/127\.0\.1\.1.*/127.0.1.1\tSpeedBox/' /etc/hosts 2>/dev/null || true
echo "  OK"

# 1. Installer les paquets systeme
echo "[1/6] Installation des paquets systeme..."

# Attendre que dpkg soit libre (DietPi peut laisser des locks apres son setup initial)
echo "  Attente liberation dpkg..."
WAIT=0
while fuser /var/lib/dpkg/lock /var/lib/dpkg/lock-frontend /var/lib/apt/lists/lock >/dev/null 2>&1; do
    sleep 3
    WAIT=$((WAIT + 3))
    if [ $WAIT -ge 120 ]; then
        echo "  Timeout attente dpkg, nettoyage force..."
        break
    fi
done
dpkg --configure -a 2>/dev/null || true

# Installation avec retry automatique
APT_OK=0
for attempt in 1 2 3; do
    if DEBIAN_FRONTEND=noninteractive apt-get install -y iperf3 mtr traceroute ethtool dnsutils python3-venv git hostapd dnsmasq iptables > /tmp/apt-install.log 2>&1; then
        APT_OK=1
        break
    fi
    echo "  Tentative $attempt/3 echouee, nettoyage et retry..."
    rm -f /var/lib/dpkg/lock /var/lib/dpkg/lock-frontend /var/cache/apt/archives/lock /var/lib/apt/lists/lock
    dpkg --configure -a 2>/dev/null || true
    sleep 10
done

if [ $APT_OK -eq 0 ]; then
    echo "ERREUR: Installation des paquets impossible apres 3 tentatives."
    echo "Log apt: $(cat /tmp/apt-install.log)"
    exit 1
fi
echo "  OK"

# --- mise a jour : debut ---
# Les versions precedentes modifiaient des listes suivies par Git. Une liste n'est retiree que si
# elle est modifiee ici ET en amont ; elle est alors copiee dans config/backup-pending, remise en
# place meme en cas d'interruption, et au plus tard a l'execution suivante.
restore_lists() {
    local pending=config/backup-pending file saved
    # Redeclare ici : lance par le trap apres une erreur, il ne voit plus les variables
    # locales de update_repo.
    local -x GIT_CONFIG_COUNT=1 GIT_CONFIG_KEY_0=safe.directory GIT_CONFIG_VALUE_0
    GIT_CONFIG_VALUE_0=$(pwd -P)
    [ -d "$pending" ] || return 0
    for file in servers.json config/public_servers.json; do
        saved="$pending/${file##*/}"
        # Remis si le fichier est vide ou tel que livre (ancienne version, ou version amont apres
        # une fusion interrompue). Modifie depuis, il est laisse tel quel et la copie archivee.
        if [ -s "$saved" ] && { [ ! -s "$file" ] || git diff --quiet HEAD -- "$file" \
                || git diff --quiet '@{u}' -- "$file" 2>/dev/null; }; then
            { cp -p "$saved" "$file.tmp" && mv -f "$file.tmp" "$file"; } || return 1
        fi
    done
    mv -T "$pending" "$(mktemp -d config/backup-XXXXXX)"
}

# Une installation faite sans "git clone" ne suit aucune branche : elle suit alors celle
# de meme nom sur origin.
follow_origin() {
    local branch
    git rev-parse -q --verify '@{u}' >/dev/null 2>&1 && return 0
    if branch=$(git symbolic-ref -q --short HEAD) \
            && git rev-parse -q --verify "refs/remotes/origin/$branch" >/dev/null; then
        git branch -q --set-upstream-to="origin/$branch"
    else
        echo "Erreur : aucune branche de origin a suivre. Revenez sur main puis relancez." >&2
        return 1
    fi
}

update_repo() {
    local file staging status=0
    local changed=()
    # Lance en root sur un dossier d'un autre compte, Git refuserait le depot. Le script en
    # execute deja le code en root : ce dossier, et lui seul, est declare sur pour la mise a jour.
    local -x GIT_CONFIG_COUNT=1 GIT_CONFIG_KEY_0=safe.directory GIT_CONFIG_VALUE_0
    GIT_CONFIG_VALUE_0=$(pwd -P)
    restore_lists
    git fetch -q
    follow_origin
    for file in servers.json config/public_servers.json; do
        if [ -f "$file" ] && ! git diff --quiet HEAD -- "$file" \
                && ! git diff --quiet HEAD '@{u}' -- "$file"; then
            changed+=("$file")
        fi
    done
    if [ "${#changed[@]}" -gt 0 ]; then
        mkdir -p config
        staging=$(mktemp -d config/backup-XXXXXX)
        for file in "${changed[@]}"; do
            cp -p "$file" "$staging/"
        done
        trap restore_lists EXIT
        trap 'exit 1' INT TERM HUP
        sync
        mv -T "$staging" config/backup-pending  # apparait complet ou pas du tout
        for file in "${changed[@]}"; do
            git checkout -q HEAD -- "$file"
        done
        echo "  Listes modifiees mises de cote le temps de la mise a jour (config/backup-*)"
    fi
    git merge --ff-only '@{u}' || status=$?
    restore_lists
    trap - EXIT INT TERM HUP
    return "$status"
}
# --- mise a jour : fin ---

# 2. Cloner le depot
echo "[2/6] Telechargement de SpeedBox..."
if [ -d "$INSTALL_DIR/.git" ]; then
    cd "$INSTALL_DIR"
    update_repo
else
    git clone "$REPO_URL" "$INSTALL_DIR"
fi
echo "  OK"

# 3. Environnement Python
echo "[3/6] Installation de l'environnement Python..."
cd "$INSTALL_DIR"
python3 -m venv venv
venv/bin/pip install --quiet --upgrade pip
venv/bin/pip install --quiet -r requirements.txt
echo "  OK"

# 4. Configuration
echo "[4/6] Configuration..."
mkdir -p config results
echo "  OK"

# 5. Service systemd
echo "[5/6] Configuration du service..."
cp speedbox.service speedbox-netfile.service /etc/systemd/system/
systemctl daemon-reload
systemctl enable speedbox-netfile
systemctl enable speedbox
systemctl start speedbox
echo "  OK"

# 6. Point d'acces WiFi
echo "[6/7] Configuration du point d'acces WiFi..."

# Remplacer la config wlan0 de DietPi (station) par la config AP
# Supprimer tout bloc iface wlan0 existant et les lignes associees
sed -i '/^# WiFi/,/^$/{ /allow-hotplug wlan0/d; /iface wlan0/d; /address 192\.168\.0\./d; /netmask/d; /gateway/d; /dns-nameservers/d; /wireless-power/d; /wpa-conf/d; /pre-up.*wlan0/d; /post-down.*wlan0/d; /up iptables/d; /up ip6tables/d }' /etc/network/interfaces
sed -i '/^#allow-hotplug wlan0/d; /^allow-hotplug wlan0/d' /etc/network/interfaces

# Ajouter la config AP
cat >> /etc/network/interfaces << 'EOF'

# WiFi AP
allow-hotplug wlan0
iface wlan0 inet static
address 192.168.10.1
netmask 255.255.255.0
pre-up iw dev wlan0 set power_save off
post-down iw dev wlan0 set power_save on
up iptables-restore < /etc/iptables.ipv4.nat
up ip6tables-restore < /etc/iptables.ipv6.nat
EOF

# DietPi coupe le Wi-Fi integre au demarrage quand il ne le configure pas lui-meme :
# sans ceci, le point d'acces disparait au premier redemarrage.
if [ -f /boot/firmware/config.txt ]; then
    sed -i --follow-symlinks '/^[[:blank:]]*dtoverlay=disable-wifi/d' /boot/firmware/config.txt
fi
rm -f /etc/modprobe.d/dietpi-disable_wifi.conf

# hostapd
cat > /etc/hostapd/hostapd.conf << 'EOF'
interface=wlan0
driver=nl80211
ssid=SpeedBox
country_code=FR
hw_mode=g
channel=3
ieee80211n=0
ieee80211ac=0
ieee80211ax=0
wmm_enabled=0
macaddr_acl=0
auth_algs=1
ignore_broadcast_ssid=0
wpa=2
wpa_passphrase=speedbox
wpa_key_mgmt=WPA-PSK
rsn_pairwise=CCMP
EOF
echo 'DAEMON_CONF="/etc/hostapd/hostapd.conf"' > /etc/default/hostapd

# dnsmasq captive portal
mkdir -p /etc/dnsmasq.d
cat > /etc/dnsmasq.d/hotspot.conf << 'EOF'
interface=wlan0
bind-interfaces
dhcp-range=192.168.10.10,192.168.10.50,255.255.255.0,1h
dhcp-option=3,192.168.10.1
dhcp-option=6,192.168.10.1
no-resolv
address=/#/192.168.10.1
EOF

# Pas de routage : les clients WiFi accedent a l'interface SpeedBox, jamais au reseau filaire
echo 'net.ipv4.ip_forward=0' > /etc/sysctl.d/99-speedbox-forward.conf
sysctl -w net.ipv4.ip_forward=0

# iptables : rien n'est transfere, le port 80 est redirige vers l'interface web.
# Depuis le Wi-Fi (mot de passe public), seuls DHCP, DNS et l'interface web repondent :
# pas de SSH, qui ouvrirait le reseau filaire.
cat > /etc/iptables.ipv4.nat << 'EOF'
*filter
:INPUT ACCEPT [0:0]
:FORWARD DROP [0:0]
:OUTPUT ACCEPT [0:0]
-A INPUT -i wlan0+ -m conntrack --ctstate ESTABLISHED,RELATED -j ACCEPT
-A INPUT -i wlan0+ -p udp --dport 67 -j ACCEPT
-A INPUT -i wlan0+ -p udp --dport 53 -j ACCEPT
-A INPUT -i wlan0+ -p tcp --dport 53 -j ACCEPT
-A INPUT -i wlan0+ -p tcp --dport 80 -j ACCEPT
-A INPUT -i wlan0+ -p tcp --dport 5000 -j ACCEPT
-A INPUT -i wlan0+ -p icmp -j ACCEPT
-A INPUT -i wlan0+ -p tcp -j REJECT --reject-with tcp-reset
-A INPUT -i wlan0+ -j REJECT
COMMIT
*nat
:PREROUTING ACCEPT [0:0]
:INPUT ACCEPT [0:0]
:OUTPUT ACCEPT [0:0]
:POSTROUTING ACCEPT [0:0]
-A PREROUTING -i wlan0+ -p tcp --dport 80 -j REDIRECT --to-port 5000
COMMIT
EOF
cat > /etc/iptables.ipv6.nat << 'EOF'
*filter
:INPUT ACCEPT [0:0]
:FORWARD DROP [0:0]
:OUTPUT ACCEPT [0:0]
-A INPUT -i wlan0+ -p ipv6-icmp -j ACCEPT
-A INPUT -i wlan0+ -p tcp -j REJECT --reject-with tcp-reset
-A INPUT -i wlan0+ -j REJECT
COMMIT
EOF
iptables-restore < /etc/iptables.ipv4.nat
ip6tables-restore < /etc/iptables.ipv6.nat

# Les regles sont chargees avant le reseau ; sans elles le point d'acces ne demarre pas
cat > /etc/systemd/system/speedbox-firewall.service << 'EOF'
[Unit]
Description=SpeedBox WiFi firewall
DefaultDependencies=no
After=local-fs.target
Before=network-pre.target
Wants=network-pre.target

[Service]
Type=oneshot
RemainAfterExit=yes
ExecStart=/usr/sbin/iptables-restore /etc/iptables.ipv4.nat
ExecStart=/usr/sbin/ip6tables-restore /etc/iptables.ipv6.nat

[Install]
WantedBy=sysinit.target
EOF
mkdir -p /etc/systemd/system/hostapd.service.d
cat > /etc/systemd/system/hostapd.service.d/speedbox-firewall.conf << 'EOF'
[Unit]
Requires=speedbox-firewall.service
After=speedbox-firewall.service
EOF
systemctl daemon-reload
systemctl enable speedbox-firewall

systemctl unmask hostapd 2>/dev/null || true
systemctl enable hostapd
systemctl enable dnsmasq 2>/dev/null || true
ifup wlan0 2>/dev/null || true
systemctl restart hostapd || true
systemctl restart dnsmasq || true
echo "  OK"

# 7. Reboot quotidien pour stabilite long terme
echo "[7/7] Configuration du reboot quotidien..."
CRON_LINE="0 4 * * * /sbin/reboot"
if ! crontab -l 2>/dev/null | grep -qF "$CRON_LINE"; then
    { crontab -l 2>/dev/null || true; echo "$CRON_LINE"; } | crontab -
fi
echo "  OK"

# Verification
sleep 3
if systemctl is-active --quiet speedbox; then
    IP=$(hostname -I | awk '{print $1}')
    echo ""
    echo "=========================================="
    echo "  SpeedBox installe avec succes !"
    echo "  Acces (Ethernet) : http://${IP}:5000"
    echo "  Acces (WiFi)     : http://192.168.10.1:5000"
    echo "  WiFi SSID        : SpeedBox"
    echo "  WiFi Mot de passe: speedbox"
    echo "  Mot de passe SSH : dietpi (a changer !)"
    echo "=========================================="
else
    echo "ERREUR: SpeedBox n'a pas demarre."
    echo "Logs: journalctl -u speedbox"
    exit 1
fi
INSTALL_SCRIPT

chmod +x "$BOOT_DIR/Automation_Custom_Script.sh"
echo "  OK"

echo ""
echo "============================================"
echo "  Configuration terminée !"
echo ""
echo "  Éjectez la carte SD, insérez-la dans le"
echo "  Raspberry Pi et démarrez."
echo "  SpeedBox sera accessible sur http://<IP>:5000"
echo "  (~5-10 min au premier boot)"
echo "  Mot de passe SSH par défaut : dietpi"
echo "============================================"
