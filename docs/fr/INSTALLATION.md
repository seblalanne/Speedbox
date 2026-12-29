# Guide d'installation de SpeedBox

## 1. Prerequis

### Materiel

- **Recommande** : Raspberry Pi 5 (4 Go ou 8 Go de RAM)
- **Compatible** : tout systeme ARM ou x86-64 capable d'executer Debian 12+
- Connexion reseau filaire (eth0) recommandee pour des resultats de test fiables
- Connexion Wi-Fi (wlan0) supportee mais les performances seront limitees par le debit radio

### Systeme d'exploitation

- **Recommande** : DietPi (base Debian 12 optimisee pour Raspberry Pi)
- **Compatible** : Raspberry Pi OS, Debian 12+, Ubuntu 22.04+
- Python 3.11 ou superieur (Python 3.13 recommande)

### Acces reseau

- Acces SSH ou console pour l'installation
- Acces root (ou sudo) requis
- Port 5000 accessible depuis le reseau local (ou 80/443 avec reverse proxy)

---

## 2. Installation des paquets systeme

Mettre a jour les depots et installer les dependances systeme :

```bash
sudo apt update
sudo apt install -y iperf3 mtr traceroute ethtool dnsutils python3 python3-venv git
```

### Detail des paquets

| Paquet | Usage dans SpeedBox |
|--------|-------------------|
| `iperf3` | Tests de debit TCP/UDP |
| `mtr` | Traceroute avance avec analyse par hop |
| `traceroute` | Traceroute classique |
| `ethtool` | Informations sur les interfaces reseau (vitesse, duplex) |
| `dnsutils` | Outil `nslookup` pour les resolutions DNS |
| `python3` | Interpreteur Python |
| `python3-venv` | Environnements virtuels Python |
| `git` | Clonage et mise a jour du depot |

---

## 3. Clonage du depot

Cloner le depot SpeedBox dans `/opt/speedbox` :

```bash
sudo git clone https://github.com/seblalanne/Speedbox.git /opt/speedbox
cd /opt/speedbox
```


Verifier que les fichiers sont bien presents :

```bash
ls -la /opt/speedbox/
```

Vous devez voir au minimum : `app.py`, `boot_network.py`, `requirements.txt`, `speedbox.service`, les repertoires `core/`, `measure/`, `storage/`, `netconfig/`, `export/`, `quicktest/`, `qualification/`, `web/`, `defaults/`, `templates/`, `static/`.

---

## 4. Environnement virtuel Python

Creer un environnement virtuel isole pour les dependances Python :

```bash
cd /opt/speedbox
python3 -m venv venv
```

Activer l'environnement et installer les dependances :

```bash
source venv/bin/activate
pip install -r requirements.txt
```

Verifier l'installation :

```bash
python -c "import flask; import flask_socketio; import gevent; print('OK')"
```

> **Note** : L'environnement virtuel est cree dans `/opt/speedbox/venv/`. Le service systemd utilise directement l'interpreteur Python de cet environnement (`/opt/speedbox/venv/bin/python`), il n'est donc pas necessaire de l'activer manuellement en fonctionnement normal.

---

## 5. Configuration initiale

Creer les repertoires necessaires :

```bash
mkdir -p /opt/speedbox/config /opt/speedbox/results
```

### Fichiers generes automatiquement

Les fichiers suivants sont crees automatiquement par SpeedBox au premier demarrage :

- **`config/.secret_key`** : cle secrete Flask generee avec `secrets.token_hex(32)`. Permissions automatiquement definies a `chmod 600`.
- **`config/.fernet_key`** : cle de chiffrement du mot de passe FTP enregistre (`chmod 600`).
- **`config/servers.json`** : serveurs enregistres (voir ci-dessous).
- **`config/public_servers.cache.json`** : liste des serveurs publics telechargee depuis iperf.fr, quand Internet est accessible et que la liste en cours a plus d'un jour.

### Fichier config/servers.json

`config/servers.json` contient la liste des serveurs iperf3 de l'utilisateur. Il est cree au premier usage a partir de `defaults/servers.json` (ou de la liste d'une version precedente). Il se modifie via l'interface web ou directement ; s'il devient illisible, SpeedBox le signale et ne l'ecrase pas.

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

`port_end` est facultatif : il indique la fin d'une plage de ports.

### Configuration FTP/SFTP (optionnel)

Si vous souhaitez utiliser la fonctionnalite d'envoi de resultats par FTP/SFTP, creez le fichier de configuration :

```bash
cp config/ftp_config.json.example config/ftp_config.json
nano config/ftp_config.json
```

Renseigner les champs : type (ftp/sftp), hote, port, identifiants, repertoire distant. La configuration peut aussi etre faite via l'interface web dans la page Reseau.

**La cle d'hote du serveur SFTP n'est pas verifiee** : un intermediaire sur le reseau peut se faire passer pour le serveur et capter le mot de passe et les resultats. N'exportez que sur un reseau de confiance, avec un compte reserve a cet usage.

---

## 6. Service systemd

Installer le service systemd pour que SpeedBox demarre automatiquement :

```bash
sudo cp /opt/speedbox/speedbox.service /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable speedbox
sudo systemctl start speedbox
```

### Contenu du fichier speedbox.service

```ini
[Unit]
Description=SpeedBox Network Testing
After=network-online.target
Wants=network-online.target

[Service]
Type=simple
User=root
WorkingDirectory=/opt/speedbox
ExecStart=/opt/speedbox/venv/bin/python app.py
Restart=always
RestartSec=5
StandardOutput=journal
StandardError=journal

[Install]
WantedBy=multi-user.target
```

### Commandes utiles

| Commande | Description |
|----------|-------------|
| `sudo systemctl status speedbox` | Voir l'etat du service |
| `sudo systemctl start speedbox` | Demarrer le service |
| `sudo systemctl stop speedbox` | Arreter le service |
| `sudo systemctl restart speedbox` | Redemarrer le service |
| `sudo journalctl -u speedbox -f` | Suivre les logs en temps reel |
| `sudo journalctl -u speedbox --since "1 hour ago"` | Logs de la derniere heure |

---

## 7. Verification

### Verifier le service

```bash
sudo systemctl status speedbox
```

Le service doit afficher `Active: active (running)`. En cas d'erreur, consulter les logs :

```bash
sudo journalctl -u speedbox -n 50
```

### Tester l'API

```bash
curl http://localhost:5000/api/status
```

La reponse doit etre un JSON contenant les informations systeme (IP, interfaces, uptime).

### Acceder a l'interface web

Ouvrir un navigateur et acceder a :

```
http://<adresse_IP_du_Pi>:5000
```

Pour connaitre l'adresse IP :

```bash
hostname -I
```

Vous devez voir le tableau de bord SpeedBox avec les cartes de statut et les liens vers les outils.

---

## 8. Configuration optionnelle

### Reverse proxy nginx

Pour acceder a SpeedBox sur le port 80 (HTTP) ou 443 (HTTPS), configurer nginx comme reverse proxy :

```bash
sudo apt install -y nginx
```

Creer le fichier de configuration :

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
        proxy_read_timeout 300s;
        proxy_send_timeout 300s;
    }
}
```

Activer le site :

```bash
sudo ln -s /etc/nginx/sites-available/speedbox /etc/nginx/sites-enabled/
sudo rm -f /etc/nginx/sites-enabled/default
sudo nginx -t
sudo systemctl reload nginx
```

> **Important** : Les directives `proxy_set_header Upgrade` et `Connection "upgrade"` sont indispensables pour le fonctionnement des WebSockets (Socket.IO). Le `proxy_read_timeout 300s` est necessaire pour les tests de longue duree.

**Controle d'origine** : l'application refuse (erreur 403, et echec de la connexion Socket.IO) les requetes dont l'en-tete `Origin` ne correspond pas a l'hote. Le proxy doit donc transmettre :

- `Host` tel que recu par le navigateur, port compris (`$http_host`, et non `$host`) ;
- `X-Forwarded-Proto $scheme`, indispensable a Socket.IO derriere TLS ;
- `Upgrade` et `Connection` pour les WebSockets ;
- si le proxy est joint par un nom public (avec un point, hors `.local`, `.lan`, `.home`, `.home.arpa`), ajouter ce nom dans `config/allowed_hosts` (voir [Securite et limites](#securite-et-limites)) ;
- si le proxy reecrit `Host`, ajouter `proxy_set_header X-Forwarded-Host $http_host;`.

### Certificat SSL avec Let's Encrypt

```bash
sudo apt install -y certbot python3-certbot-nginx
sudo certbot --nginx -d speedbox.votre-domaine.fr
```

Certbot modifie automatiquement la configuration nginx pour rediriger HTTP vers HTTPS.

> **Attention** : HTTPS n'ajoute aucune authentification. Ne pas exposer SpeedBox sur Internet sans authentification au niveau du proxy (et sans bloquer l'acces direct au port 5000). Voir [Securite et limites](#securite-et-limites).

### Firewall

Si un firewall est actif (ufw, iptables), ouvrir les ports necessaires :

```bash
# Sans reverse proxy
sudo ufw allow 5000/tcp

# Avec reverse proxy
sudo ufw allow 80/tcp
sudo ufw allow 443/tcp
```

---

## 9. Mise a jour

Pour mettre a jour SpeedBox vers la derniere version :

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

Si Git signale `dubious ownership` (dossier d'un autre compte), lancez `sudo git config --global --add safe.directory /opt/speedbox`, puis reprenez a la commande `git checkout`.

Depuis une version 1.x, la ligne `git remote set-url` est obligatoire : le compte du projet `dashand` s'appelle desormais `seblalanne`, l'ancien nom appartient a un autre compte, et la redirection peut cesser.

Les deux lignes `cp` sauvegardent puis remettent votre liste. Elle est reprise dans `config/servers.json` au redemarrage. Si `git pull` echoue, executez quand meme la seconde ligne `cp`, sans relancer la premiere.

Ces commandes servent aussi depuis une preversion 2.0 dont la liste a ete modifiee : dans ce cas `git pull` et l'ancien `install.sh` s'arretent, rien n'est automatique. La liste publique telechargee par une version 1.x n'est pas reprise : la liste livree la remplace, puis elle est rafraichie automatiquement.

Pour Docker, faites la copie **avant** de recreer le conteneur : voir [README.docker.md](../../README.docker.md#mise-à-jour--updating).

Apres une interruption brutale (`kill`, coupure de courant), Git peut signaler `index.lock` ou un autre `*.lock`. Verifiez qu'aucun `git` ne tourne (`pgrep -a git`), puis `cd /opt/speedbox && sudo find .git -name '*.lock' -print -delete` et relancez la mise a jour. Si la mise a jour depuis une version 1.x a ete coupee pendant le `git merge` (le service ne demarre plus), cela ne suffit pas : suivez [la procedure de reparation](../../CHANGELOG.md#mise-à-jour-1x-coupée-pendant-le-git-merge--1x-update-cut-during-git-merge).

### Verification apres mise a jour

```bash
sudo systemctl status speedbox
curl http://localhost:5000/api/status
```

> **Note** : les resultats, les cles, la configuration FTP et `config/servers.json` sont ignores par Git et conserves. Sans Git (`rsync`, `scp` ou copie par-dessus), executez sur la SpeedBox, **avant** la copie, `cd /opt/speedbox && sudo cp -n servers.json config/servers.json` ; avec `rsync --delete`, excluez `config/` et `results/`.

---

## 10. Desinstallation

Pour supprimer completement SpeedBox du systeme :

```bash
# Arreter et desactiver le service
sudo systemctl stop speedbox
sudo systemctl disable speedbox

# Supprimer le fichier service
sudo rm /etc/systemd/system/speedbox.service
sudo systemctl daemon-reload

# Supprimer les fichiers de l'application
sudo rm -rf /opt/speedbox

# Optionnel : supprimer la configuration nginx
sudo rm -f /etc/nginx/sites-enabled/speedbox
sudo rm -f /etc/nginx/sites-available/speedbox
sudo systemctl reload nginx
```

> **Note** : Cette operation supprime definitivement tous les resultats de tests et la configuration. Effectuer une sauvegarde des repertoires `config/` et `results/` avant la desinstallation si necessaire.

---

## Securite et limites

### Mots de passe par defaut publics

L'image DietPi et le script d'installation automatique utilisent le Wi-Fi `SpeedBox` / `speedbox` et le mot de passe SSH `dietpi` (comptes `dietpi` et `root`). Ces valeurs sont publiques. Pour une installation permanente, les changer : `sudo passwd root`, `sudo passwd dietpi`, et `wpa_passphrase` dans `/etc/hostapd/hostapd.conf` puis `sudo systemctl restart hostapd`.

Le point d'acces Wi-Fi donne acces a l'interface SpeedBox uniquement : ni Internet, ni SSH. L'interface permet en revanche de lancer des tests vers le reseau filaire. Cela vaut pour les nouvelles installations.

### Limites de mesure

- 1 Gbit/s au maximum par test, tous flux confondus (Max compris).
- Un lien 1 Gbit/s ne peut pas etre valide a 100 % (environ 948 Mbit/s utiles au mieux en UDP). Une alerte s'affiche sur Raspberry Pi ou sur un port a 1 Gbit/s ou moins.
- Un test UDP qui emet moins de 98 % du debit demande est marque non concluant ; en QuickTest et en qualification, aussi quand une seconde depasse ce debit de plus de 5 % (et de plus de 2 datagrammes).
- Un serveur iperf3 n'execute qu'un test par port : avec une plage (`5200-5209`), jusqu'a 10 ports sont essayes.
- Un seul test de debit a la fois.

### Pas d'authentification

SpeedBox n'a **pas d'authentification** (choix assume) :

- Toute personne qui l'atteint (LAN ou WiFi) peut la piloter : configuration reseau, redemarrage, historique, tests vers des hotes du LAN.
- DNS rebinding : les modifications, la lecture des donnees et Socket.IO ne sont acceptes que si la SpeedBox est appelee par une adresse IP, `localhost`, un nom sans point ou un nom en `.local`, `.lan`, `.home`, `.home.arpa`. Sinon l'interface affiche le nom refuse (erreur 403). Ouvrir alors la SpeedBox par son adresse IP, ou ajouter le nom, un par ligne, dans `/opt/speedbox/config/allowed_hosts` (`#` pour les commentaires, pris en compte sans redemarrage). Sous un nom refuse, les pages et les fichiers statiques s'affichent toujours, avec le bandeau, mais sans donnees : toute lecture de donnees (historique, etat, reglages, serveurs enregistres, campagnes, archives et telechargements, tout `/api/`) est refusee aussi. Un script ou une supervision qui lit l'API par un nom public doit avoir ce nom dans le fichier. Une page demandee sous un nom refuse et recue par le point d'acces Wi-Fi (adresse `192.168.10.1` de la box) est redirigee vers `http://192.168.10.1:5000/`.
- Apres un changement de configuration reseau ou DNS depuis l'interface, le mot de passe FTP enregistre est oublie et doit etre ressaisi.
- Sur le reseau ou la box est branchee, un DNS ou une passerelle malveillants peuvent detourner les connexions : se faire passer pour le nom de la box en HTTP, ou rediriger le nom d'un serveur FTP enregistre et recevoir le mot de passe (FTP en clair ; certificats FTPS et cles d'hote SFTP non verifies).

**Recommandation** : brancher la box sur un reseau de confiance, pour un usage ponctuel, et ne pas l'exposer sur Internet.

---

## Depannage

### Le service ne demarre pas

```bash
sudo journalctl -u speedbox -n 100
```

Causes frequentes :
- Python ou un paquet manquant : verifier `pip install -r requirements.txt`
- Port 5000 deja utilise : `sudo lsof -i :5000`
- Erreur de permission : le service doit tourner en root

### L'interface web est inaccessible

- Verifier que le service tourne : `sudo systemctl status speedbox`
- Verifier le firewall : `sudo ufw status`
- Tester localement : `curl http://localhost:5000`
- Verifier l'adresse IP : `hostname -I`

### Les tests iperf3 echouent

- Verifier qu'iperf3 est installe : `iperf3 --version`
- Tester la connectivite au serveur : `ping serveur.iperf.fr`
- Tester iperf3 manuellement : `iperf3 -c serveur.iperf.fr -p 5201`
- Le serveur distant peut etre occupe : reessayer apres quelques minutes

### Erreur 403 ou connexion Socket.IO refusee derriere un reverse proxy

- Verifier que le proxy transmet `Host $http_host` (port compris) et `X-Forwarded-Proto $scheme` (voir section 8)
- Si le proxy reecrit `Host`, ajouter `X-Forwarded-Host $http_host`

### Les WebSockets ne fonctionnent pas derriere un reverse proxy

- Verifier les headers Upgrade dans la configuration nginx (voir section 8)
- Verifier que `proxy_read_timeout` est suffisant
- Verifier les logs nginx : `sudo tail -f /var/log/nginx/error.log`

---

## Stabilite long terme — Reboot quotidien

Sur Raspberry Pi, une utilisation continue peut entrainer une degradation progressive des performances (fragmentation memoire, accumulation de processus). Un reboot quotidien automatique permet de maintenir la stabilite du systeme.

### Mise en place

Editer le crontab root :

```bash
sudo crontab -e
```

Ajouter la ligne suivante pour un reboot tous les jours a 4h00 :

```
0 4 * * * /sbin/reboot
```

Le service SpeedBox redemarrera automatiquement apres le reboot grace au parametre `Restart=always` du fichier `speedbox.service`.

> **Note** : Choisir une heure creuse adaptee a votre usage. Le reboot dure environ 30 secondes.
