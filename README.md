# SpeedBox

> Application web de test réseau et diagnostic pour Raspberry Pi et SBC
> *Network speed testing & diagnostics web app for Raspberry Pi and SBCs*

[![License: AGPL-3.0](https://img.shields.io/badge/License-AGPL%20v3-blue.svg)](LICENSE)
[![Python 3.13](https://img.shields.io/badge/Python-3.13-green.svg)](https://python.org)
[![Docker](https://img.shields.io/badge/Docker-amd64%20%7C%20arm64-2496ED?logo=docker&logoColor=white)](https://hub.docker.com/r/seblalanne/speedbox)
[![Raspberry Pi](https://img.shields.io/badge/Raspberry%20Pi-5-red.svg)](https://www.raspberrypi.com/)
[![FR/EN](https://img.shields.io/badge/Lang-FR%20%7C%20EN-cyan.svg)](#)

![SpeedBox - Accueil](docs/screenshots/home.png)

---

## Nouveautés de SpeedBox V2 / What's new in SpeedBox V2

> Essayée sur Raspberry Pi 5 : mise à niveau depuis 1.x, installation neuve avec l'image, Wi-Fi, QuickTest, qualification, IP fixe, VLAN créé et conservé après redémarrage, récupération par fichier sur la carte. Le trafic sur un VLAN n'a pas été essayé. *Tried on a Raspberry Pi 5: upgrade from 1.x, fresh install from the image, WiFi, QuickTest, qualification, static IP, VLAN created and kept after a reboot, recovery by a file on the card. Traffic over a VLAN has not been tried.*

- **QuickTest dans les deux sens** : MTR au repos, puis UDP, TCP x1 et TCP x4, en montant (↑) puis en descendant (↓). *QuickTest now measures both directions.*
- **MTR en charge et en direct** : le chemin est mesuré pendant les tests UDP et comparé saut par saut au repos. *MTR runs live, at rest and under load, compared hop by hop.*
- **Débits à la fin du QuickTest** : chaque test UDP et TCP, un sens par colonne. *The end screen shows every UDP and TCP rate, one column per direction.*
- **Grand écran** : à partir de 1200 × 600, débit, MTR et résultats en trois colonnes pendant le test ; sur ordinateur, fenêtre de fin élargie. *Three columns during the test from 1200×600, and a wider end window on a computer.*
- **AS et propriétaire sur chaque saut MTR** (hors page Qualification), quand le DNS répond (accès Internet). Les adresses publiques du chemin sont alors demandées en DNS au service de Team Cymru. *Each MTR hop shows its AS number and owner (except on the qualification page) when DNS answers; public hop addresses are looked up through Team Cymru's DNS service.*
- **Qualification de ligne** : campagne guidée avec archive ZIP à transmettre au fournisseur. *Guided line qualification with a ZIP report for your provider.*
- **Mesures plus prudentes** : perte UDP en fin de test désormais comptée, valeur inconnue affichée « - » et jamais 0, tests « non concluants » signalés. *More honest figures: tail loss is counted, unknown is never shown as 0, inconclusive runs are flagged.*
- **Plages de ports iperf3** : le port suivant est essayé si le serveur est occupé. *Port ranges with fallback.*
- **Durcissement** : validation des saisies, contrôle d'origine et des noms d'hôte, mot de passe FTP jamais renvoyé. Il n'y a **toujours pas d'authentification**. *Hardening; there is still no authentication.*

### À lire avant de mettre à jour depuis 1.x / Read before upgrading from 1.x

- **Installation 1.x : changez l'adresse du dépôt AVANT de mettre à jour** (`git remote set-url origin https://github.com/seblalanne/Speedbox.git`). Le compte du projet `dashand` s'appelle désormais `seblalanne` ; l'ancien nom appartient à un autre compte, et la redirection peut cesser. *1.x installs: change the remote **before** updating. The project account `dashand` is now `seblalanne`; the old name belongs to another account, and the redirect may stop.*
- **Docker : copiez votre liste de serveurs AVANT de recréer le conteneur**, sinon elle est perdue sans recours ([marche à suivre](README.docker.md#mise-à-jour--updating)). *Docker: copy your server list **before** recreating the container, or it is lost for good.*
- Débit **plafonné à 1 Gbit/s** par test. *1 Gbit/s cap per test.*
- Sens **montant par défaut** dans le SpeedTest. *Upload is now the default.*
- Le **Wi-Fi ne donne plus accès à Internet ni à SSH** (nouvelles installations). *WiFi no longer gives Internet or SSH access (new installs).*
- **Reverse proxy ou nom DNS personnalisé** : une configuration peut être nécessaire. *A reverse proxy or custom DNS name may need configuration.*
- **Export SFTP/SCP** par mot de passe uniquement. *SFTP/SCP export uses the password only.*
- Serveurs enregistrés hors liste publique : **à recréer avec leur plage de ports**. *Recreate your own saved servers with a port range.*

Détail et procédure de mise à niveau : [CHANGELOG](CHANGELOG.md#mise-à-niveau--upgrading). *Full list and upgrade steps: see the changelog.*

---

## Fonctionnalités / Features

- **Tests de débit / Speed Tests** — iperf3 TCP/UDP, montant/descendant/bidirectionnel, multi-flux, plages de ports, plafond 1 Gbit/s
- **QuickTest** — Séquence automatisée par serveur favori : MTR au repos, puis UDP, TCP mono et TCP multi dans les deux sens (↑ puis ↓), avec comparaison du chemin au repos et en charge (3 favoris au maximum) ; débits affichés à la fin du test / *rates shown at the end*
- **Qualification de ligne / Line qualification** — Campagne guidée : paliers UDP en montant puis en descendant, relevés MTR, archive ZIP ([détails](#qualification-de-ligne--line-qualification))
- **Diagnostics réseau / Network Diagnostics** — MTR (analyse par saut, AS et propriétaire, pertes et hausses de latence persistantes), Ping temps réel, DNS lookup
- **Configuration réseau / Network Config** — IP statique/DHCP, gestion VLAN (conservés après redémarrage), affichage statut interfaces
- **Export FTP/SFTP** — Envoi des résultats vers un serveur distant
- **Historique / History** — Graphiques Chart.js, tableaux, filtrage par type de test
- **Interface bilingue / Bilingual UI** — Français et Anglais, toggle instantané
- **Thème dark responsive** — Desktop + mobile avec barre de navigation adaptative
- **Point d'accès WiFi / WiFi AP** — SSID `SpeedBox`, portail captif (ouverture auto navigateur iOS/Android/Windows) ; image DietPi et script d'installation automatique uniquement / *DietPi image and automatic script only*

---

## Réseau inaccessible / Recovering the network

Si une mauvaise configuration filaire rend la SpeedBox injoignable : éteignez-la, mettez la carte mémoire dans un ordinateur, et créez à la racine de la partition visible (`bootfs`) un fichier `speedbox-network.txt` :

```
mode=dhcp
```

ou, pour une adresse fixe :

```
mode=static
ip=192.168.1.50
mask=24
gateway=192.168.1.1
dns=192.168.1.1
```

Au démarrage suivant, la SpeedBox applique le fichier avant de monter le réseau, puis le renomme `speedbox-network.applied.txt`. Un fichier refusé ne change rien : il devient `speedbox-network.rejected.txt`, avec la raison en dernière ligne. Un modèle, `speedbox-network.example.txt`, est déposé à côté. Seule `eth0` est concernée. Vaut pour l'image DietPi et pour `install.sh` sur un système géré par `ifupdown` (DietPi, Debian) : pas Docker, et pas Raspberry Pi OS quand NetworkManager gère `eth0` (le fichier est alors refusé). Une installation existante doit relancer `install.sh`.

*If a wrong wired setting makes the box unreachable, write `speedbox-network.txt` as above on the card's boot partition from any computer: it is applied before the network starts, then renamed `.applied.txt` or `.rejected.txt`. DietPi image, and `install.sh` on ifupdown systems (DietPi, Debian): not Docker, not Raspberry Pi OS where NetworkManager runs eth0. Existing installs must run `install.sh` again.*

---

## Qualification de ligne / Line qualification

Onglet SpeedTest, carte **Qualification de ligne**, ou `http://<IP>:5000/qualification`. Vous décrivez le circuit, laissez la SpeedBox là où elle est branchée et lancez les mesures ; vous téléchargez ensuite une archive ZIP à transmettre à votre fournisseur. SpeedBox mesure, **sans diagnostic automatique**. Mode d'emploi : [guide des tests](docs/fr/TESTS_GUIDE.md#qualification-de-ligne).

*SpeedTest tab, **Line qualification** card, or `/qualification`. Describe the circuit, leave SpeedBox where it is plugged in and run the measurements, then download a ZIP to send to your provider. SpeedBox measures; there is **no automatic diagnosis**. See the [tests guide](docs/en/TESTS_GUIDE.md#line-qualification).*

- **Montant puis descendant, 1 Gbit/s au maximum.** Le dossier est marqué « préliminaire » si le débit souscrit dépasse 1000 Mbit/s ou si le port réseau ne peut pas le porter (dont 1 Gbit/s sur un port 1 Gbit/s). *Upload then download, 1 Gbit/s at most; the dossier is marked "preliminary" above 1000 Mbit/s or when the network port cannot carry the rate.*
- **Aucune authentification** : toute personne qui atteint la SpeedBox peut lire, télécharger, arrêter ou supprimer les campagnes. *No authentication.*
- **Données conservées** dans `results/campaigns/` jusqu'à leur suppression depuis la page Qualification ; « effacer l'historique » ne les touche pas. *Data stays in `results/campaigns/` until deleted from the qualification page; clearing the history keeps it.*
- **Serveurs publics de la liste non revalidés.** *The listed public servers have not been re-verified.*
- **Peu essayé sur Raspberry Pi** : un run sur un Pi 5, ligne en direct ; second site et réseau local non essayés. *Little tried on a Raspberry Pi: one run on a Pi 5; second site and LAN options untested.*

---

## Sécurité : à lire avant de brancher / Security: read before plugging in

> **Les mots de passe par défaut sont publics** (ils sont écrits dans ce dépôt) et **l'interface web n'a aucune authentification**.
> *Default passwords are public (they are written in this repository) and the web interface has no authentication.*

| Accès / Access | Identifiant / Login | Mot de passe par défaut / Default password | Concerne / Applies to |
|---|---|---|---|
| Wi-Fi | SSID `SpeedBox` | `speedbox` | Image DietPi et script d'installation automatique / DietPi image and automatic script |
| SSH | `dietpi` (et `root`) | `dietpi` | Idem / Same |

Pour toute installation permanente, **changez ces mots de passe** / *For any permanent installation, change them*:

```bash
# SSH
sudo passwd root
sudo passwd dietpi
# Wi-Fi : modifier wpa_passphrase (8 à 63 caractères) / edit wpa_passphrase (8 to 63 characters)
sudo nano /etc/hostapd/hostapd.conf
sudo systemctl restart hostapd
```

Toute personne qui atteint la SpeedBox (réseau local ou Wi-Fi) peut changer sa configuration réseau, la redémarrer, lire et effacer l'historique et lancer des tests. Utilisez-la sur un réseau de confiance et ne l'exposez pas sur Internet. Détails : [Sécurité et limites](docs/fr/INSTALLATION.md#securite-et-limites).

*Anyone who can reach SpeedBox (LAN or WiFi) can change its network settings, reboot it, read and erase the history and run tests. Use it on a trusted network and never expose it to the Internet. Details: [Security and limitations](docs/en/INSTALLATION.md#security-and-limitations).*

**Export SFTP/SCP** : la clé d'hôte du serveur n'est **pas vérifiée**. Un intermédiaire placé sur le réseau peut se faire passer pour le serveur et capter le mot de passe et les résultats. N'exportez que sur un réseau de confiance, avec un compte réservé à cet usage. *SFTP/SCP export: the server's host key is **not checked**. Someone in the middle of the network can pose as the server and capture the password and the results. Export over a trusted network only, with an account kept for this use.*

Le Wi-Fi donne accès à l'interface SpeedBox uniquement, **pas à Internet**, et SSH n'y répond pas. L'interface permet en revanche de lancer des tests vers le réseau filaire. *The WiFi gives access to the SpeedBox interface only, **no Internet**, and SSH does not answer there. The interface can however run tests towards the wired network.* Ces règles sont écrites à l'installation : une SpeedBox installée avant continue de router le Wi-Fi (1.x) et d'y laisser SSH joignable tant qu'elle n'est pas réinstallée ([détails](image/README-IMAGE.md)). *These rules are written at install time: a SpeedBox installed earlier keeps routing WiFi (1.x) and answering SSH there until it is reinstalled.*

---

## Limites / Limitations

- **1 Gbit/s au maximum** par test, tous flux confondus. *1 Gbit/s maximum per test, all streams together.*
- **Un lien 1 Gbit/s ne peut pas être validé à 100 %** : en UDP (datagrammes de 1200 octets), environ 948 Mbit/s utiles au mieux. Sur Raspberry Pi ou sur un port à 1 Gbit/s ou moins, SpeedBox affiche une alerte. *A 1 Gbit/s link cannot be validated at 100% (about 948 Mbit/s of UDP payload at best); a warning is shown on a Raspberry Pi or a port of 1 Gbit/s or less.*
- **Ports iperf3 occupés** : un serveur iperf3 n'accepte qu'un test par port. Indiquez une plage (`5200-5209`) pour que SpeedBox essaie le port suivant (10 ports au maximum). Les serveurs enregistrés avec une version antérieure sont à recréer, sauf ceux de la liste publique. *An iperf3 server runs one test per port: give a range so the next port is tried (10 at most). Recreate servers saved with an earlier version, except those on the public list.*
- **Un seul test de débit à la fois.** *Only one throughput test at a time.*
- SpeedBox écoute sur le **port 5000** (sur le Wi-Fi, le port 80 y est redirigé). *SpeedBox listens on port 5000 (port 80 is redirected to it on WiFi).*

---

## Démarrage rapide / Quick Start

### Option 1 — Image DietPi pré-construite (Raspberry Pi 5) / Pre-built DietPi image

Télécharger `speedbox-2.0.0-rpi5.img.xz` et son `.sha256` depuis les [Releases GitHub](https://github.com/seblalanne/Speedbox/releases), puis flasher l'image avec [Raspberry Pi Imager](https://www.raspberrypi.com/software/) ou [balenaEtcher](https://etcher.balena.io/).

*Download `speedbox-2.0.0-rpi5.img.xz` and its `.sha256` from [GitHub Releases](https://github.com/seblalanne/Speedbox/releases), then flash the image with [Raspberry Pi Imager](https://www.raspberrypi.com/software/) or [balenaEtcher](https://etcher.balena.io/).*

En ligne de commande, vérifiez d'abord la taille du support avec `lsblk` : **`dd` efface tout** ce qui est sur `/dev/sdX`. *On the command line, check the size of the device with `lsblk` first: **`dd` erases everything** on `/dev/sdX`.*

```bash
xz -dc speedbox-2.0.0-rpi5.img.xz | sudo dd of=/dev/sdX bs=4M status=progress
```

Carte SD ≥ 16 Go requise. Au premier démarrage (~5 min), la partition s'étend à la taille de la carte, puis SpeedBox est accessible sur :

*SD card ≥ 16 GB required. On first boot (~5 min) the partition grows to fill the card, then SpeedBox is available at:*

- **Port Ethernet** : `http://<IP-du-Pi>:5000`
- **WiFi AP** : connectez-vous au réseau `SpeedBox` (mdp : `speedbox`) — le navigateur s'ouvre automatiquement

---

### Option 2 — Docker (Linux, amd64 / arm64)

```bash
# Démarrage rapide / Quick start
docker run -d --name speedbox \
  --network host --privileged \
  -v speedbox-config:/opt/speedbox/config \
  -v speedbox-results:/opt/speedbox/results \
  seblalanne/speedbox

# Ou avec docker compose / Or with docker compose
docker compose up -d
```

SpeedBox est accessible sur `http://localhost:5000`

> **Mise à jour d'un conteneur 1.x** : copiez vos serveurs enregistrés **avant** de le recréer ([marche à suivre](README.docker.md#mise-à-jour--updating)). *Updating a 1.x container: copy your saved servers **before** recreating it.*

Images disponibles sur :
- Docker Hub : `seblalanne/speedbox`
- GitHub Container Registry : `ghcr.io/seblalanne/speedbox`

Voir [README.docker.md](README.docker.md) pour la documentation complète Docker.

*See [README.docker.md](README.docker.md) for full Docker documentation.*

---

### Option 3 — Installation manuelle (Debian 12+ / DietPi)

```bash
# 1. Prérequis système / System prerequisites
sudo apt install iperf3 mtr traceroute ethtool dnsutils python3 python3-venv git

# 2. Cloner le dépôt / Clone the repository
sudo git clone https://github.com/seblalanne/Speedbox.git /opt/speedbox
cd /opt/speedbox

# 3. Environnement Python / Python environment
python3 -m venv venv
source venv/bin/activate
pip install -r requirements.txt

# 4. Créer les dossiers de config et résultats / Create config and results dirs
mkdir -p config results

# 5. Service systemd / Systemd service
sudo cp speedbox.service /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable speedbox
sudo systemctl start speedbox
```

SpeedBox est accessible sur `http://<IP>:5000`

*SpeedBox is available at `http://<IP>:5000`*

---

## Installation automatique DietPi / DietPi Automatic Install

Le dossier [`image/`](image/) contient un script d'installation 100% automatique pour DietPi.
Il installe SpeedBox, configure le point d'accès WiFi (`SpeedBox` / `speedbox`) et active le portail captif au premier boot.

*The [`image/`](image/) folder contains a fully automatic install script for DietPi.
It installs SpeedBox, configures the WiFi AP (`SpeedBox` / `speedbox`) and enables captive portal on first boot.*

---

## Architecture

```
Browser (HTML/JS/CSS)
    |
    |-- HTTP (REST API)
    |-- WebSocket (Socket.IO)
    |
Flask + Flask-SocketIO (gevent)
    |
    |-- subprocess --> iperf3, mtr, ping, traceroute, nslookup
    |-- modules    --> validation, iperf3, mtr, QuickTest, historique / history
    |-- filesystem --> results/*.json, config/
    |-- network    --> ip, ethtool, ifup/ifdown
```

**Stack technique / Tech Stack :**
- **Backend** : Flask 3.1, Flask-SocketIO 5.6, gevent (async), Python 3.13
- **Frontend** : Vanilla JS, Chart.js, Socket.IO client, i18n maison
- **Pas de build step** : pas de npm, webpack ou bundler — clone et run

---

## Documentation

### Français
- [Comprendre les tests](docs/fr/TESTS_GUIDE.md) — iperf3, ping, MTR, DNS : fonctionnement et lecture des résultats
- [Architecture](docs/fr/ARCHITECTURE.md) — Vue d'ensemble, flux de données, sécurité
- [Référence des fichiers](docs/fr/FILE_REFERENCE.md) — Rôle de chaque fichier, routes, handlers
- [Algorithmes](docs/fr/ALGORITHMS.md) — MTR, QuickTest, iperf3, config réseau, i18n
- [Guide d'installation](docs/fr/INSTALLATION.md) — Prérequis, étapes, vérification
- [Guide de personnalisation](docs/fr/CUSTOMIZATION.md) — Ajouter une langue, changer le thème, étendre

### English
- [Understanding the tests](docs/en/TESTS_GUIDE.md) — iperf3, ping, MTR, DNS: how they work and how to read results
- [Architecture](docs/en/ARCHITECTURE.md) — Overview, data flow, security
- [File Reference](docs/en/FILE_REFERENCE.md) — Each file's role, routes, handlers
- [Algorithms](docs/en/ALGORITHMS.md) — MTR, QuickTest, iperf3, network config, i18n
- [Installation Guide](docs/en/INSTALLATION.md) — Prerequisites, steps, verification
- [Customization Guide](docs/en/CUSTOMIZATION.md) — Add language, change theme, extend

---

## Captures d'écran / Screenshots

*Interface de la V2, avec des données fictives. / V2 interface, with made-up data.*

### Accueil / Home
![Accueil](docs/screenshots/home.png)

### QuickTest en cours / Running
![QuickTest en cours](docs/screenshots/quicktest.png)

### Fin du QuickTest / QuickTest report
![Fin du QuickTest](docs/screenshots/quicktest-summary.png)

### Qualification de ligne en cours / Line qualification, running
![Qualification en cours](docs/screenshots/qualification-live.png)

### Résultats d'une qualification / Qualification results
![Résultats de qualification](docs/screenshots/qualification-results.png)

### Test de débit / Speed Test
![SpeedTest](docs/screenshots/speedtest.png)

### Diagnostic
![Diagnostic](docs/screenshots/diagnostic.png)

### Configuration réseau / Network
![Network](docs/screenshots/network.png)

### Historique / History
![History](docs/screenshots/history.png)

---

## Contribuer / Contributing

Voir [CONTRIBUTING.md](CONTRIBUTING.md) pour les guidelines et les tests.

*See [CONTRIBUTING.md](CONTRIBUTING.md) for guidelines.*

---

## Licence / License

Ce projet est sous licence **GNU Affero General Public License v3.0** (AGPL-3.0-only).

*This project is licensed under the **GNU Affero General Public License v3.0** (AGPL-3.0-only).*

Cela signifie :
- Vous pouvez utiliser, modifier et redistribuer SpeedBox librement
- Si vous distribuez ou rendez accessible une version modifiée (y compris via un réseau), vous **devez** partager le code source sous la même licence
- Aucune garantie n'est fournie

*This means:*
- *You can freely use, modify and redistribute SpeedBox*
- *If you distribute or make a modified version available (including over a network), you **must** share the source code under the same license*
- *No warranty is provided*

Voir le fichier [LICENSE](LICENSE) pour le texte complet. Composants tiers : [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md). *Third-party components: see the notices file.*

---

## Auteur / Author

**slalanne** — [LinkedIn](https://www.linkedin.com/in/slalanne/)

SpeedBox est conçu pour Raspberry Pi 5 avec DietPi, mais fonctionne sur tout système Linux (Debian 12+, Ubuntu, SBC arm64) — y compris via Docker.

*SpeedBox is designed for Raspberry Pi 5 with DietPi, but runs on any Linux system (Debian 12+, Ubuntu, arm64 SBCs) — including via Docker.*
