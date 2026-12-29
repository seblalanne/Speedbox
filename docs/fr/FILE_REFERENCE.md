# Référence des fichiers SpeedBox

Rôle de chaque fichier, routes et événements. Voir aussi [Architecture](ARCHITECTURE.md) et [Algorithmes](ALGORITHMS.md).

## Racine

| Fichier | Rôle |
|---|---|
| `app.py` | Assemblage de l'application Flask et Socket.IO, et démarrage |
| `boot_network.py` | Réglage de `eth0` lu sur la partition boot avant le démarrage du réseau (`speedbox-netfile.service`), sans Flask ni gevent |

## Paquet `core/`

| Fichier | Rôle |
|---|---|
| `validation.py` | Validation de toute valeur qui atteint une commande ou un fichier système (hôte, ports et plages, débit, interface, VLAN, adresses) |
| `private_files.py` | Fichiers secrets : remplacés d'un bloc, lisibles par leur seul propriétaire |
| `jobs.py` | Tests en cours (session navigateur), arrêt des processus |
| `settings.py` | Emplacement des fichiers de la machine |

## Paquet `measure/`

| Fichier | Rôle |
|---|---|
| `iperf_tools.py` | Commandes iperf3, plafond 1 Gbit/s, analyse du rapport JSON, test UDP non concluant |
| `iperf_ports.py` | Essai du port suivant quand un port est occupé ou refuse la connexion |
| `iperf_stream.py`, `iperf_shape.py` | Sortie `--json-stream` d'iperf3 ; rapport réduit aux valeurs du type attendu |
| `server_text.py` | Lecture du compte rendu texte du serveur iperf3, seulement s'il est complet |
| `server_report.py` | Intervalles UDP côté serveur |
| `mtr_tools.py` | Commande MTR, analyse du rapport, classement des pertes et hausses de latence |
| `mtr_live.py` | Lecture de `mtr --raw` sonde par sonde |
| `mtr_follow.py` | MTR lu ligne par ligne pendant qu'il tourne |
| `loaded_mtr.py` | MTR mené en parallèle d'une charge, jamais actif après elle (QuickTest, qualification) |
| `hop_lookup.py` | Nom et numéro d'AS des adresses d'un chemin |
| `ping_tools.py` | Analyse du résumé de `ping` |
| `link_info.py` | Détection des machines qui ne permettent pas de qualifier un lien 1 Gbit/s |

## Paquet `storage/`

| Fichier | Rôle |
|---|---|
| `results_store.py` | Écriture et lecture des fichiers de résultats |
| `server_store.py` | Serveurs enregistrés : lecture, reprise de l'ancienne liste, écriture |
| `public_servers.py` | Liste des serveurs publics : téléchargement, plages de ports |

## Paquet `netconfig/`

| Fichier | Rôle |
|---|---|
| `interfaces_file.py` | Lecture et réécriture du bloc `eth0` de `/etc/network/interfaces` et des fichiers inclus ; refus si la modification n'est pas sûre |
| `wired.py` | Adresse de l'interface filaire : lecture, application, retour arrière en cas d'échec |
| `vlan.py`, `vlan_store.py` | VLAN de l'interface filaire, conservés pour être recréés au démarrage |
| `readings.py`, `ip_command.py` | État des interfaces ; commande `ip` |

## Paquet `export/`

| Fichier | Rôle |
|---|---|
| `ftp_credentials.py` | Mot de passe FTP enregistré : jamais renvoyé au navigateur |
| `transfer.py` | Connexions FTP et SFTP, dossier de destination |

## Paquet `quicktest/`

| Fichier | Rôle |
|---|---|
| `sequence.py` | Séquence QuickTest |
| `mtr.py` | MTR du QuickTest, suivis en direct |
| `broadcast.py` | QuickTest en cours : diffusion à toutes les pages et rejeu à la reconnexion |
| `path_comparison.py` | Chemin au repos et en charge, saut par saut |

## Paquet `qualification/`

| Fichier | Rôle |
|---|---|
| `routes.py`, `guards.py` | Page et API ; actions refusées ou à confirmer pendant une campagne |
| `runner.py`, `session.py`, `line_run.py` | Cycle de vie d'une campagne, d'une position, d'une ligne |
| `preflight.py`, `measures.py` | Contrôles, commandes de mesure |
| `opening.py` | Test perdu à l'ouverture : ce qui peut être relancé, et combien de fois |
| `retarget.py` | Serveur visé par chaque ligne, et remplaçant d'un serveur qui ne répond pas |
| `plan.py`, `model.py`, `context.py` | Matrice et paliers, état d'une campagne, questionnaire |
| `targets.py`, `targets_default.json` | Liste des serveurs de test, remplaçable par `config/qualification_targets.json` |
| `store.py`, `sheet.py`, `archive.py`, `progress.py` | Fichiers, fiche de contexte, ZIP, progression |

## Paquet `web/`

| Fichier | Rôle |
|---|---|
| `runtime.py` | État partagé des tests en cours : Socket.IO, registre, verrou de débit |
| `security.py`, `host_guard.py` | Refus des autres origines, des noms publics et de l'affichage dans un cadre |
| `http.py` | Corps JSON reçu et refus communs aux routes |
| `pages.py`, `system.py` | Pages, portail captif, état et redémarrage |
| `network.py`, `diagnostics.py` | Configuration réseau ; ping, traceroute, MTR, DNS |
| `iperf3.py`, `quicktest.py` | Test iperf3 manuel, QuickTest |
| `servers.py`, `history.py`, `ftp.py` | Serveurs enregistrés et publics, historique, envoi FTP/SFTP |

## Routes HTTP

| Route | Méthode | Rôle |
|---|---|---|
| `/`, `/speedtest`, `/network`, `/diagnostic`, `/history` | GET | Pages |
| `/api/status` | GET | État des interfaces, passerelle, DNS, nom d'hôte, durée de fonctionnement |
| `/api/link-alert` | GET | Alerte 1 Gbit/s de la machine, ou `null` |
| `/api/public-servers` | GET | Liste des serveurs publics en cache |
| `/api/public-servers/update` | POST | Rafraîchir la liste depuis iperf.fr |
| `/api/reboot` | POST | Redémarrer le service ou le système |
| `/api/network/config` | GET | Configuration actuelle de `eth0` |
| `/api/network/apply` | POST | Appliquer DHCP ou adresse statique |
| `/api/network/vlan`, `/api/network/vlan/delete` | POST | Créer, supprimer un VLAN |
| `/api/ping`, `/api/traceroute`, `/api/dns` | POST | Outils en mode requête/réponse |
| `/api/history` | GET | Les 200 résultats les plus récents, sans le rapport iperf3 brut |
| `/api/history/<fichier>` | GET | Un résultat complet |
| `/api/history/clear` | POST | Effacer tous les résultats |
| `/api/servers` | GET, POST | Serveurs iperf3 enregistrés |
| `/api/servers/<index>` | DELETE | Supprimer un serveur |
| `/api/servers/<index>/favorite` | POST | Basculer le favori |
| `/api/ftp/config` | GET, POST | Configuration FTP/SFTP (sans mot de passe en lecture) |
| `/api/ftp/test`, `/api/ftp/send` | POST | Tester la connexion, envoyer des résultats |
| `/qualification` | GET | Page de qualification de ligne |
| `/api/qualification` | GET, POST | Lister, créer des campagnes |
| `/api/qualification/targets` | GET | Serveurs proposés et alertes de la machine |
| `/api/qualification/<id>` | GET, DELETE | Lire, supprimer une campagne |
| `/api/qualification/<id>/start`, `/stop` | POST | Lancer une position, arrêter |
| `/api/qualification/<id>/archive` | GET | Archive ZIP |
| `/generate_204`, `/hotspot-detect.html`, etc. | GET | Portail captif |

## Événements Socket.IO

| Du navigateur | Réponses du serveur |
|---|---|
| `start_iperf3`, `stop_iperf3` | `iperf3_started`, `iperf3_port_retry`, `iperf3_interval`, `iperf3_complete`, `iperf3_stopped`, `iperf3_error` |
| `run_ping` | `ping_output`, `ping_complete`, `diag_error` |
| `run_mtr` | `mtr_started`, `mtr_progress`, `mtr_result`, `diag_error` |
| `run_dns` | `dns_result`, `diag_error` |
| `stop_diagnostic` | `diag_stopped` |
| `start_quicktest`, `stop_quicktest` | `quicktest_started`, `quicktest_step`, `quicktest_countdown`, `quicktest_port_retry`, `quicktest_interval`, `quicktest_mtr`, `quicktest_complete`, `quicktest_stopped`, `quicktest_error` |
| (diffusé par le serveur) | `qualification_state` |

## Interface

| Fichier | Rôle |
|---|---|
| `templates/base.html` | Mise en page commune, navigation, fonctions JavaScript partagées (échappement, notifications, dialogues) |
| `templates/index.html` | Accueil, état, redémarrage |
| `templates/speedtest.html` | Test de débit et serveurs |
| `templates/_quicktest.html` | Fenêtre QuickTest, incluse par les pages |
| `templates/_path_comparison.html` | Tableau de cette comparaison (bilan et historique) |
| `templates/network.html` | Configuration réseau, VLAN, FTP/SFTP |
| `templates/diagnostic.html` | Ping, MTR, DNS |
| `templates/history.html`, `templates/_history_quicktest.html` | Historique |
| `templates/_mtr_legend.html` | Légende MTR |
| `templates/qualification.html`, `templates/_qualif_*.html` | Page de qualification |
| `static/js/i18n_qualification.js` | Traductions FR/EN de la qualification |
| `static/js/i18n.js` | Traductions FR/EN |
| `static/js/chart.umd.min.js`, `static/js/socket.io.min.js` | Bibliothèques incluses ([notices](../../THIRD_PARTY_NOTICES.md)) |
| `static/css/style.css` | Thème sombre ; QuickTest en trois colonnes sur grand écran |

## Données et configuration

| Chemin | Rôle | Suivi par Git |
|---|---|---|
| `config/servers.json` | Serveurs enregistrés : `name`, `host`, `port`, `port_end` (facultatif), `favorite` | Non (modifié par l'interface) |
| `defaults/servers.json`, `defaults/public_servers.json` | Listes livrées | Oui |
| `servers.json`, `config/public_servers.json` | Fichiers des versions précédentes, lus seulement. Ne jamais les modifier : `git pull` échouerait sur les installations existantes | Oui (figés) |
| `config/public_servers.cache.json` | Liste des serveurs publics téléchargée | Non |
| `config/.secret_key`, `config/.fernet_key` | Clés générées au premier démarrage, `chmod 600` | Non |
| `config/ftp_config.json` | Configuration FTP, mot de passe chiffré (`password_enc`) | Non |
| `results/*.json` | Un fichier par test : `{nom_}{type}_{AAAAMMJJ_HHMMSSZ}.json` (UTC) | Non |
| `results/campaigns/<id>/` | Une campagne : `campaign.json` et sorties brutes dans `raw/` | Non |

## Déploiement et outillage

| Fichier | Rôle |
|---|---|
| `install.sh`, `speedbox.service` | Installation sur Debian/DietPi, service systemd |
| `image/` | Scripts d'installation automatique DietPi avec point d'accès Wi-Fi ([détails](../../image/README-IMAGE.md)) |
| `Dockerfile`, `docker-compose.yml`, `README.docker.md` | Image Docker |
| `.github/workflows/docker-publish.yml` | Construction `amd64` et `arm64`, publication sur `ghcr.io/seblalanne/speedbox` et `seblalanne/speedbox` (Docker Hub), sur `main` et les tags `v*.*.*` |
| `requirements.txt`, `requirements-dev.txt`, `pyproject.toml` | Dépendances, outils de test, réglages pytest et couverture |
| `tests/` | Tests hors ligne ; `tests/fixtures/` contient des sorties iperf3 et mtr, `tests/js/` le DOM simulé pour les scripts des pages |
