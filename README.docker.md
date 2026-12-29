# SpeedBox

Application web de test réseau et diagnostic pour Raspberry Pi et autres SBC (Single Board Computers).

**Network testing and diagnostics web application for Raspberry Pi and other SBCs.**

---

> **Aucune authentification / No authentication** : toute personne qui atteint le port 5000 peut piloter la machine (conteneur privilégié, réseau du host). Réseau de confiance uniquement. *Anyone reaching port 5000 controls the host network through this privileged container. Trusted networks only.*

Images : `seblalanne/speedbox` (Docker Hub), `ghcr.io/seblalanne/speedbox` (GitHub Container Registry).

## Démarrage rapide / Quick start

```bash
docker run -d \
  --name speedbox \
  --network host \
  --privileged \
  --restart unless-stopped \
  -v speedbox-config:/opt/speedbox/config \
  -v speedbox-results:/opt/speedbox/results \
  seblalanne/speedbox
```

Gardez les deux `-v` : sans eux, l'historique et les serveurs enregistrés sont perdus quand le conteneur est recréé. *Keep both `-v` options, otherwise history and saved servers are lost when the container is recreated.*

Puis ouvrir / Then open: **http://\<IP\>:5000**

---

## Avec Docker Compose / With Docker Compose

```yaml
services:
  speedbox:
    image: seblalanne/speedbox
    container_name: speedbox
    restart: unless-stopped
    network_mode: host
    privileged: true
    volumes:
      - speedbox-config:/opt/speedbox/config
      - speedbox-results:/opt/speedbox/results

volumes:
  speedbox-config:
  speedbox-results:
```

```bash
docker compose up -d
```

---

## Fonctionnalités / Features

- **SpeedTest** — Tests iperf3 TCP/UDP (montant, descendant, bidirectionnel, multi-flux), 1 Gbit/s au maximum / *1 Gbit/s maximum*
- **QuickTest** — Séquence automatisée MTR + UDP + TCP vers serveurs favoris, dans les deux sens, avec MTR en charge et débits affichés à la fin
- **Diagnostic** — Ping, MTR, DNS lookup avec analyse par hop (AS et propriétaire quand le DNS répond)
- **Réseau** — État des interfaces, VLAN, export FTP/SFTP/SCP / *Interface status, VLANs, FTP/SFTP/SCP export*
- **Historique** — Graphiques Chart.js, filtrage, export
- **Interface bilingue** — Français / English

**Limites du conteneur** : l'adresse IP du port filaire (statique ou DHCP) se règle sur la machine hôte, l'interface refuse la demande sans rien modifier ; ses boutons de redémarrage n'agissent pas (`docker restart speedbox`) ; le fichier de récupération de la partition boot ne concerne pas Docker.
*Container limits: set the wired IP address (static or DHCP) on the host, the interface refuses the request and changes nothing; its restart buttons do nothing (`docker restart speedbox`); the recovery file on the boot partition does not apply to Docker.*

---

## Architectures supportées / Supported platforms

| Plateforme | Exemples |
|------------|---------|
| `linux/arm64` | Raspberry Pi 5, Orange Pi 5, Rock Pi 4 |
| `linux/amd64` | PC, VM, NAS, VPS |

---

## Variables d'environnement / Environment variables

| Variable | Défaut | Description |
|----------|--------|-------------|
| `ETH_INTERFACE` | auto-détecté | Nom de l'interface Ethernet principale (`eth0`, `ens18`…) |

---

## Prérequis / Requirements

- `--network host` : accès aux interfaces réseau du host
- `--privileged` : nécessaire pour ping, mtr, traceroute, ethtool

> **Note WiFi AP** : le point d'accès WiFi (hostapd/dnsmasq) n'est pas inclus dans l'image Docker. Pour une installation complète avec AP WiFi sur Raspberry Pi, utiliser l'image DietPi disponible dans les [releases GitHub](https://github.com/seblalanne/Speedbox/releases).

---

## Volumes

| Volume | Contenu |
|--------|---------|
| `/opt/speedbox/config` | Serveurs enregistrés (`servers.json`), FTP, clés de chiffrement |
| `/opt/speedbox/results` | Résultats des tests (JSON) |

---

## Mise à jour / Updating

Les versions précédentes gardaient les serveurs enregistrés dans `/opt/speedbox/servers.json`, hors des volumes. La nouvelle image ne peut pas les récupérer une fois l'ancien conteneur supprimé : faites la copie **avant**, y compris avant tout `docker compose up -d` qui recréerait le conteneur. *Earlier versions kept saved servers outside the volumes. The new image cannot recover them once the old container is removed: copy them **first**, before any command that recreates it.*

Pour savoir quel cas est le vôtre (un volume anonyme a pour nom une longue suite hexadécimale) / *To find your case (an anonymous volume is named with a long hexadecimal string)* :

```bash
docker inspect -f '{{range .Mounts}}{{.Name}} {{.Source}} -> {{.Destination}}{{println}}{{end}}' speedbox
```

### Conteneur avec les deux volumes (dont Docker Compose) / Container with both volumes

Une seule fois, depuis une version précédente, conteneur démarré. *Once only, when coming from an earlier version, with the container running.*

```bash
docker exec speedbox cp -n servers.json config/
docker compose pull && docker compose up -d
```

Si votre `docker-compose.yml` indique `ghcr.io/dashand/speedbox`, remplacez par `ghcr.io/seblalanne/speedbox` avant `docker compose pull` : le compte du projet a changé de nom, et l'ancienne image n'est plus mise à jour. *If your compose file names `ghcr.io/dashand/speedbox`, change it to `ghcr.io/seblalanne/speedbox` before pulling: the project account was renamed, and the old image is no longer updated.*

Avec `docker run` : après la première commande, `docker pull seblalanne/speedbox`, `docker rm -f speedbox`, puis relancez avec **les mêmes** `-v` qu'auparavant. *With `docker run`: after the first command, pull, remove, and run again with **the same** `-v` options as before.*

### Conteneur lancé sans `-v` / Container started without `-v`

Docker lui a donné des volumes anonymes, que le nouveau conteneur ne reprend pas. *It uses anonymous volumes that a new container does not reuse.*

```bash
mkdir -p ~/speedbox-backup/config ~/speedbox-backup/results
chmod 700 ~/speedbox-backup
docker cp speedbox:/opt/speedbox/servers.json ~/speedbox-backup/config/
docker cp speedbox:/opt/speedbox/config/. ~/speedbox-backup/config/
docker cp speedbox:/opt/speedbox/results/. ~/speedbox-backup/results/
docker pull seblalanne/speedbox
docker rm -f speedbox          # sans / without -v
# Relancer avec la commande du démarrage rapide / run the quick start command, then:
docker cp ~/speedbox-backup/config/. speedbox:/opt/speedbox/config/
docker cp ~/speedbox-backup/results/. speedbox:/opt/speedbox/results/
docker restart speedbox
```

`~/speedbox-backup/` contient les clés et le mot de passe FTP chiffré : supprimez-le après vérification. *The backup holds keys and the encrypted FTP password: delete it once checked.*

---

## Liens / Links

- [Code source / Source code](https://github.com/seblalanne/Speedbox)
- [Releases & image SD DietPi](https://github.com/seblalanne/Speedbox/releases)
- [Licence AGPL-3.0](https://github.com/seblalanne/Speedbox/blob/main/LICENSE)
