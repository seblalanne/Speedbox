# SpeedBox - Déploiement sur image DietPi

Ce dossier contient les outils pour déployer SpeedBox sur un Raspberry Pi via une image DietPi.

Image prête à flasher : `speedbox-2.0.0-rpi5.img.xz` et son `.sha256`, sur la page [Releases](https://github.com/seblalanne/Speedbox/releases) ([flashage](../README.md#démarrage-rapide--quick-start)). Elle est réduite et sa partition s'étend au premier démarrage, sans PiShrink. Les méthodes ci-dessous servent à construire la vôtre.

## Méthode 1 : Automation DietPi (recommandée)

Cette méthode configure une image DietPi vierge pour installer SpeedBox automatiquement au premier démarrage.

### Prérequis

- Image DietPi officielle pour Raspberry Pi 5 : https://dietpi.com/#download
- Une carte SD (16 Go minimum)
- Logiciel de flash : [balenaEtcher](https://etcher.balena.io/) ou `dd`

### Étapes

**1. Flasher l'image DietPi** sur la carte SD avec balenaEtcher ou `dd`

**2. Ouvrir la partition boot** de la carte SD (appelée `bootfs`) — accessible depuis Windows, Mac ou Linux

**3. Copier `Automation_Custom_Script.sh`** à la racine de la partition boot

**4. Modifier `dietpi.txt`** avec un éditeur de texte (Notepad sur Windows) — une seule ligne à changer :
   ```
   AUTO_SETUP_AUTOMATED=1
   ```

**5. Éjecter la carte SD**, l'insérer dans le Raspberry Pi et **connecter l'Ethernet**

**6. Démarrer le Pi** et attendre ~5-10 minutes

SpeedBox est accessible sur `http://<IP-du-Pi>:5000`

> **Sur Linux/Mac**, vous pouvez utiliser `apply-config.sh` pour automatiser les étapes 3 et 4 :
> ```bash
> bash apply-config.sh /media/user/bootfs
> ```

> **Mots de passe par défaut, publics** : SSH `dietpi` (comptes `dietpi` et `root`), Wi-Fi `speedbox`. L'interface web n'a **aucune authentification**. Changez-les pour toute installation permanente : `sudo passwd root`, `sudo passwd dietpi`, et `wpa_passphrase` dans `/etc/hostapd/hostapd.conf`.

---

## Méthode 2 : Créer une image .img pré-construite

Cette méthode clone une installation existante et fonctionnelle pour créer une image prête à flasher.

### Prérequis

- Un Raspberry Pi 5 avec SpeedBox installé et fonctionnel
- Un lecteur de carte SD USB
- PC Windows (méthode A) ou PC Linux natif (méthode B — **recommandée** si disponible)

### Étape 1 : Préparer le Pi source

> **Attention, le Pi source perd ses accès** : ce nettoyage supprime ses `authorized_keys` (la connexion SSH par clé ne fonctionnera plus) et ses clés d'hôte, qui sont recréées : il change d'identité SSH, et votre client le signalera. Gardez un accès par mot de passe ou par la console, et sauvegardez ce que vous voulez retrouver.

Nettoyer l'installation avant de cloner, via SSH. **Ouvrez d'abord un shell root**, seul :

```bash
history -c; unset HISTFILE
sudo -i
```

Sans lui, les suppressions échouent une à une et le Pi s'éteint sans avoir été nettoyé. Puis, dans ce shell :

```bash
# Supprimer les résultats de test
rm -f /opt/speedbox/results/*.json

# Supprimer les secrets de SpeedBox (seront régénérés au prochain démarrage)
rm -f /opt/speedbox/config/.secret_key
rm -f /opt/speedbox/config/.fernet_key
rm -f /opt/speedbox/config/ftp_config.json

# Supprimer vos serveurs, leurs sauvegardes et les campagnes de qualification
rm -f /opt/speedbox/config/servers.json /opt/speedbox/config/qualification_targets.json
rm -rf /opt/speedbox/config/backup-* /opt/speedbox/results/campaigns
rm -f /opt/speedbox/config/allowed_hosts /opt/speedbox/config/public_servers.cache.json
# Fichiers temporaires laissés par une écriture interrompue (ils peuvent contenir un secret)
rm -f /opt/speedbox/config/private-*.tmp /opt/speedbox/config/servers-*.tmp
rm -f /opt/speedbox/config/*.tmp /opt/speedbox/servers.json.tmp

# VLAN enregistrés et fichiers réseau posés sur la partition boot (le modèle est recréé)
rm -f /opt/speedbox/config/vlans.json /boot/firmware/speedbox-network*.txt

# Adresses du réseau d'origine : journal d'installation de DietPi et baux DHCP
rm -f /var/lib/dietpi/logs/*.log /var/lib/dhcp/*.leases

# Identité de la machine (recréée au premier démarrage), serveur DNS du réseau d'origine,
# moitiés publiques des clés d'hôte
: > /etc/machine-id
: > /etc/resolv.conf
rm -f /etc/dropbear/dropbear_*_host_key.pub

# Copies faites par les mises à jour et la réparation du CHANGELOG
rm -f /root/servers.json.bak
rm -rf /root/speedbox-reparation-*

# Copies de la configuration réseau faites par la page Réseau (adresses du réseau d'origine)
rm -f /etc/network/interfaces*.bak /etc/network/interfaces*.speedbox-orig
rm -f /etc/network/interfaces.d/*.bak /etc/network/interfaces.d/*.speedbox-orig
rm -f /etc/network/.interfaces-*.tmp /etc/network/interfaces.d/.interfaces-*.tmp
git -C /opt/speedbox checkout -- servers.json config/public_servers.json

# Clés SSH autorisées, clés privées et machines connues de ce Pi
rm -f /root/.ssh/authorized_keys /home/dietpi/.ssh/authorized_keys
rm -f /root/.ssh/id_* /root/.ssh/known_hosts* /home/dietpi/.ssh/id_* /home/dietpi/.ssh/known_hosts*

# Identifiants des réseaux Wi-Fi que le Pi a rejoints en tant que client
rm -f /etc/wpa_supplicant/wpa_supplicant*.conf
rm -f /var/lib/dietpi/dietpi-wifi.db /boot/dietpi-wifi.txt /boot/firmware/dietpi-wifi.txt

# Clés d'hôte SSH : sans cela, toutes les copies de l'image ont la même identité.
# Ce service les recrée au premier démarrage de chaque copie.
cat > /usr/local/sbin/speedbox-hostkeys << 'HOSTKEYS'
#!/bin/sh
# Cree les cles d'hote SSH absentes (OpenSSH et Dropbear)
# Un echec doit se voir : le service passe alors en erreur
status=0
if command -v ssh-keygen > /dev/null && [ -d /etc/ssh ]; then
    ssh-keygen -A || status=1
fi
if command -v dropbearkey > /dev/null && [ -d /etc/dropbear ]; then
    for type in rsa ecdsa ed25519; do
        key="/etc/dropbear/dropbear_${type}_host_key"
        if [ ! -s "$key" ]; then
            # Un fichier vide (coupure de courant) empecherait dropbearkey d'ecrire
            rm -f "$key"
            dropbearkey -t "$type" -f "$key" || status=1
        fi
    done
fi
# Sur la carte avant toute coupure de courant
sync
exit "$status"
HOSTKEYS
chmod 755 /usr/local/sbin/speedbox-hostkeys
cat > /etc/systemd/system/speedbox-hostkeys.service << 'UNIT'
[Unit]
Description=Cles d'hote SSH propres a cette SpeedBox
Before=ssh.service dropbear.service

[Service]
Type=oneshot
ExecStart=/usr/local/sbin/speedbox-hostkeys

[Install]
WantedBy=multi-user.target
UNIT
systemctl daemon-reload
# Les clés ne sont supprimées que si le service qui les recrée est bien activé.
# La session SSH en cours reste ouverte ; ne plus en ouvrir de nouvelle sur ce Pi
systemctl enable speedbox-hostkeys.service && rm -f /etc/ssh/ssh_host_* /etc/dropbear/dropbear_*_host_key

# Vider les logs
journalctl --rotate && journalctl --vacuum-time=1s
rm -f /var/tmp/dietpi/logs/*.log

# Vider l'historique bash
> /root/.bash_history
> /home/dietpi/.bash_history
# Sans cela, le shell réécrirait à l'extinction l'historique qu'il garde en mémoire
history -c; unset HISTFILE

# `rm` n'efface pas le contenu : il reste sur la carte, et `dd` le recopierait dans l'image.
# On arrête ce qui écrit, puis on remplit de zéros l'espace libre de chaque partition.
systemctl stop speedbox
# Le fichier d'échange garde des morceaux de mémoire : il est vidé, puis recréé
swap_wiped=oui
if [ -f /var/swap ]; then
    if grep -q '^/var/swap[[:space:]]' /proc/swaps && ! swapoff /var/swap; then
        swap_wiped=non
    else
        dd if=/dev/zero of=/var/swap bs=1M count=$(( $(stat -c %s /var/swap) / 1048576 )) conv=notrunc
        mkswap /var/swap
    fi
fi
# `dd` finit sur « No space left on device » : c'est attendu. Plusieurs minutes.
for mount in / /boot/firmware /boot; do
    mountpoint -q "$mount" || continue
    dd if=/dev/zero of="$mount/speedbox-zero.fill" bs=4M status=progress
    sync
    rm -f "$mount/speedbox-zero.fill"
    sync
done

# Arrêter proprement, aussitôt après, et seulement si le fichier d'échange a été vidé
if [ "$swap_wiped" = oui ]; then
    shutdown -h now
else
    echo "ATTENTION : /var/swap n'a pas pu être désactivé ni vidé. Ne clonez pas ce Pi : redémarrez-le et reprenez."
fi
```

> Le remplissage ne couvre que l'espace libre des partitions montées : la zone de la carte hors partition n'est pas touchée. N'utilisez pas `fstrim` à la place : sa prise en charge dépend de la carte et il ne garantit pas que les blocs soient relus vides. Pour une image publique, préférez une carte neuve ou entièrement effacée avant l'installation du Pi source.

### Étape 2 (Méthode A — Windows) : Cloner et compresser

Les partitions Linux ne sont pas accessibles par Windows directement. Il faut passer par la lecture brute du disque physique.

**2a. Libérer le disque avec diskpart** (PowerShell admin) :

```
diskpart
list disk
select disk N        ← numéro du lecteur SD
offline disk
exit
```

**2b. Lire le disque brut avec PowerShell** (admin) — remplacer `N` par le numéro de disque et `SIZE` par la taille en octets :

```powershell
$src  = [System.IO.File]::OpenRead('\\.\PhysicalDriveN')
$dst  = [System.IO.File]::OpenWrite('C:\speedbox-vX.Y.Z.img')
$buf  = New-Object byte[] (4MB)
$read = 0
while (($n = $src.Read($buf, 0, $buf.Length)) -gt 0) {
    $dst.Write($buf, 0, $n)
    $read += $n
    Write-Progress -Activity "dd" -Status "$([math]::Round($read/1GB,2)) Go"
}
$src.Close(); $dst.Close()
```

**2c. Compresser dans WSL2** :

```bash
gzip -9 --keep speedbox-vX.Y.Z.img
```

> **Note** : PiShrink n'est pas utilisable dans WSL2 (loop devices non supportés). L'image résultante a la taille complète de la carte SD (compressée ~640 Mo pour 16 Go). Une carte SD ≥ 16 Go est requise pour flasher.

### Étape 2 (Méthode B — Linux natif) : Cloner, réduire et compresser

```bash
# Identifier le device (ex: /dev/sdb)
lsblk

# Cloner la carte SD
sudo dd if=/dev/sdb of=speedbox-vX.Y.Z.img bs=4M status=progress

# La graine aléatoire est réécrite à l'extinction du Pi : la supprimer dans l'image
# (sinon toutes les copies partent de la même)
loop=$(sudo losetup -fP --show speedbox-vX.Y.Z.img)
sudo mount "${loop}p2" /mnt
sudo rm -f /mnt/var/lib/systemd/random-seed
sudo umount /mnt && sudo losetup -d "$loop"

# Réduire avec PiShrink (supprime l'espace vide, active l'expansion au boot)
wget https://raw.githubusercontent.com/Drewsif/PiShrink/master/pishrink.sh
chmod +x pishrink.sh && sudo mv pishrink.sh /usr/local/bin/
sudo pishrink.sh -z speedbox-vX.Y.Z.img
```

Résultat : `speedbox-vX.Y.Z.img.gz` (~300-500 Mo, flashable sur carte ≥ 8 Go)

### Étape 3 : Flasher l'image

```bash
# Avec dd (Linux/Mac)
gunzip -c speedbox-vX.Y.Z.img.gz | sudo dd of=/dev/sdX bs=4M status=progress

# Ou avec balenaEtcher (interface graphique, Windows/Mac/Linux)
```

### Étape 4 : Premier démarrage

Au premier boot :
- Les clés d'hôte SSH sont recréées (votre client SSH signale une nouvelle identité : c'est attendu)
- Aucune clé SSH autorisée ni aucun réseau Wi-Fi client n'est repris : reconfigurez les vôtres
- Si créée avec PiShrink : la partition s'étend automatiquement
- Les clés secrètes Flask et Fernet sont régénérées automatiquement
- SpeedBox est immédiatement accessible sur `http://<IP>:5000`

---

## Notes importantes

### Sécurité
- Les mots de passe SSH (`dietpi`) et Wi-Fi (`speedbox`) sont **publics** et l'interface web n'a **aucune authentification**
- **Changez-les** pour toute installation permanente : `sudo passwd root`, `sudo passwd dietpi`, `wpa_passphrase` dans `/etc/hostapd/hostapd.conf`
- Les clés secrètes Flask et Fernet sont générées automatiquement, uniques par installation
- Les identifiants FTP ne sont jamais inclus dans l'image

- L'interface n'accepte les modifications que si elle est appelée par une adresse IP, `localhost`, un nom sans point ou un nom en `.local`, `.lan`, `.home`, `.home.arpa` (protection contre le « DNS rebinding »). Un autre nom (proxy inverse, DNS d'entreprise) s'ajoute, un par ligne, dans `/opt/speedbox/config/allowed_hosts`, sans redémarrage
- Après un changement de configuration réseau ou DNS depuis l'interface, le mot de passe FTP enregistré est oublié et doit être ressaisi

### Réseau
- **Ethernet** : DHCP par défaut (réglage DietPi) ; une IP fixe se configure dans `dietpi.txt` avant le premier boot, ou dans la page Réseau de SpeedBox
- **WiFi** : point d'accès activé automatiquement
  - SSID : `SpeedBox`
  - Mot de passe : `speedbox`
  - IP du Pi sur le réseau WiFi : `192.168.10.1`
  - SpeedBox accessible sur `http://192.168.10.1:5000` depuis le WiFi
  - Le portail captif redirige tout le trafic DNS vers le Pi
  - Le Pi ne route pas (`ip_forward=0`, `FORWARD DROP`) : les clients WiFi accèdent à l'interface SpeedBox, mais pas à Internet. L'interface permet de tester le réseau branché sur l'Ethernet et de reconfigurer `eth0`
  - Depuis le WiFi, seuls DHCP, DNS, le ping et l'interface web répondent : pas de SSH, passez par l'Ethernet
- Le hostname par défaut est `SpeedBox`

Si la SpeedBox devient injoignable après un changement d'adresse, un fichier sur la carte mémoire suffit : voir [Réseau inaccessible](../README.md#réseau-inaccessible--recovering-the-network).

### Mises à jour
Pour mettre à jour SpeedBox sur une installation déployée :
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

Si Git signale `dubious ownership` (dossier d'un autre compte), lancez `sudo git config --global --add safe.directory /opt/speedbox`, puis reprenez à la commande `git checkout`.

Depuis une version 1.x, la ligne `git remote set-url` est obligatoire : le compte du projet `dashand` s'appelle désormais `seblalanne`, l'ancien nom appartient à un autre compte, et la redirection peut cesser.

Vos serveurs enregistrés sont repris dans `config/servers.json` au redémarrage. Si `git pull` échoue, exécutez quand même le `cp` qui suit, sans relancer la première copie. Ces commandes conviennent aussi depuis une préversion 2.0 dont la liste a été modifiée (cas non traité automatiquement). La liste publique téléchargée par une version 1.x n'est pas reprise (voir le [CHANGELOG](../CHANGELOG.md)).

Si Git signale `index.lock` après une interruption brutale, voir le [CHANGELOG](../CHANGELOG.md). Une mise à jour sans Git doit d'abord préserver `servers.json` : `sudo cp -n servers.json config/servers.json`.

`git pull` ne met à jour que l'application. Les règles réseau et la configuration WiFi sont écrites au premier démarrage : une SpeedBox installée avant ce changement continue de router le WiFi vers l'Ethernet, et de laisser SSH joignable en WiFi, tant qu'elle n'est pas réinstallée (ou corrigée à la main dans `/etc/iptables.ipv4.nat`, `/etc/iptables.ipv6.nat`, `/etc/sysctl.d/99-speedbox-forward.conf` et `/etc/hostapd/hostapd.conf`, puis redémarrée). Pour que les règles soient chargées dès le démarrage, reprenez aussi le service `speedbox-firewall` et le complément `hostapd` écrits par `apply-config.sh`.
