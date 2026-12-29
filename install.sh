#!/bin/bash
# SpeedBox - Script d'installation automatique
# Compatible: Debian 12+, DietPi, Raspberry Pi OS
# Licence: AGPL-3.0-only
set -e

# Couleurs
RED='\033[0;31m'
GREEN='\033[0;32m'
CYAN='\033[0;36m'
NC='\033[0m'

INSTALL_DIR="/opt/speedbox"
SERVICE_NAME="speedbox"
VENV_DIR="$INSTALL_DIR/venv"

echo -e "${CYAN}"
echo "=============================================="
echo "  SpeedBox - Installation"
echo "=============================================="
echo -e "${NC}"

# Verification root
if [ "$EUID" -ne 0 ]; then
    echo -e "${RED}Erreur: ce script doit etre execute en root (sudo)${NC}"
    exit 1
fi

# Verification OS
if ! command -v apt &> /dev/null; then
    echo -e "${RED}Erreur: ce script necessite apt (Debian/Ubuntu)${NC}"
    exit 1
fi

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

echo -e "${CYAN}[1/7]${NC} Installation des paquets systeme..."
apt update -qq
apt install -y -qq iperf3 mtr traceroute ethtool dnsutils python3 python3-venv git > /dev/null 2>&1
echo -e "${GREEN}  OK${NC}"

echo -e "${CYAN}[2/7]${NC} Verification du repertoire SpeedBox..."
if [ -d "$INSTALL_DIR/.git" ]; then
    echo "  Mise a jour du depot existant..."
    cd "$INSTALL_DIR"
    update_repo
elif [ -f "$INSTALL_DIR/app.py" ]; then
    echo "  Installation existante detectee (sans git)"
    echo "  Initialisation git dans $INSTALL_DIR..."
    cd "$INSTALL_DIR"
else
    echo -e "${RED}Erreur: $INSTALL_DIR/app.py introuvable.${NC}"
    echo "  Clonez d'abord le depot :"
    echo "    git clone https://github.com/seblalanne/Speedbox.git $INSTALL_DIR"
    exit 1
fi
echo -e "${GREEN}  OK${NC}"

echo -e "${CYAN}[3/7]${NC} Creation de l'environnement Python..."
if [ ! -d "$VENV_DIR" ]; then
    python3 -m venv "$VENV_DIR"
fi
"$VENV_DIR/bin/pip" install --quiet --upgrade pip
"$VENV_DIR/bin/pip" install --quiet -r "$INSTALL_DIR/requirements.txt"
echo -e "${GREEN}  OK${NC}"

echo -e "${CYAN}[4/7]${NC} Configuration initiale..."
mkdir -p "$INSTALL_DIR/config" "$INSTALL_DIR/results"
echo -e "${GREEN}  OK${NC}"

echo -e "${CYAN}[5/7]${NC} Installation du service systemd..."
cp "$INSTALL_DIR/speedbox.service" "$INSTALL_DIR/speedbox-netfile.service" /etc/systemd/system/
systemctl daemon-reload
systemctl enable speedbox-netfile > /dev/null 2>&1
systemctl enable "$SERVICE_NAME" > /dev/null 2>&1
echo -e "${GREEN}  OK${NC}"

echo -e "${CYAN}[6/7]${NC} Reboot quotidien (stabilite Raspberry Pi)..."
# Sans crontab existante, "crontab -l" echoue : "set -e" ne doit pas s'arreter la.
crontab -l 2>/dev/null | grep -q "/sbin/reboot" ||
    { crontab -l 2>/dev/null || true; echo "0 4 * * * /sbin/reboot"; } | crontab -
echo -e "${GREEN}  OK${NC}"

echo -e "${CYAN}[7/7]${NC} Demarrage de SpeedBox..."
systemctl restart "$SERVICE_NAME"
sleep 2

if systemctl is-active --quiet "$SERVICE_NAME"; then
    IP=$(hostname -I | awk '{print $1}')
    echo ""
    echo -e "${GREEN}=============================================="
    echo "  SpeedBox est installe et demarre !"
    echo ""
    echo "  Acces : http://${IP}:5000"
    echo "=============================================="
    echo -e "${NC}"
else
    echo -e "${RED}Erreur: le service n'a pas demarre.${NC}"
    echo "  Consultez les logs : journalctl -u $SERVICE_NAME"
    exit 1
fi
