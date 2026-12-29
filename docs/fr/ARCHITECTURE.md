# Architecture de SpeedBox

## 1. Vue d'ensemble

```
Navigateur (JavaScript sans framework, Chart.js, client Socket.IO, i18n.js)
        |  HTTP (REST)  +  WebSocket (Socket.IO)
app.py  (Flask + Flask-SocketIO, gevent : assemblage et démarrage)
        |-- web/                                    pages, API REST, événements Socket.IO
        |-- quicktest/, qualification/              QuickTest et campagnes de qualification
        |-- storage/                                résultats, listes de serveurs
        |-- measure/                                iperf3, MTR, ping, limites de la machine
        |-- netconfig/, export/                     interface filaire, VLAN ; envoi FTP/SFTP
        |-- core/                                   validation, processus, fichiers secrets, chemins
boot_network.py  (avant le réseau, sans Flask ni gevent) -> netconfig/, core/
Système : iperf3, mtr, ping, traceroute, nslookup, ip, ethtool, ifup/ifdown
Fichiers : results/*.json, results/campaigns/, config/ (dont servers.json)
```

Il n'y a ni base de données ni étape de build. Les bibliothèques JavaScript sont incluses dans le dépôt : l'interface fonctionne hors ligne.

## 2. Principes

- `app.py` assemble l'application et la démarre ; le transport (routes, événements) est dans `web/`, la logique testable dans les autres paquets, pour la plupart sans effet de bord.
- Les dépendances vont dans un seul sens : `core` → `measure` → `storage` → `quicktest` et `qualification` → `web` → `app.py` ; `netconfig` et `export` ne dépendent que de `core`.
- `monkey.patch_all()` de gevent est la première instruction : un test de 60 secondes ne bloque pas les autres connexions.
- L'interface est traduite côté navigateur (`static/js/i18n.js`) ; le serveur envoie des clés (`message_key`).
- Le JavaScript de chaque page est dans son template ; les fonctions communes sont dans `base.html`.

## 3. Déroulement d'un test de débit

1. Le navigateur émet `start_iperf3`.
2. Les valeurs sont validées (hôte, port ou plage, durée, flux, débit) ; un total supérieur à 1 Gbit/s est refusé.
3. Le verrou de débit est pris : un seul test (manuel ou QuickTest) à la fois.
4. iperf3 est lancé avec une liste d'arguments ; si le port est occupé, le suivant de la plage est essayé.
5. Le rapport JSON est analysé, enregistré, puis les intervalles sont rejoués vers le navigateur.
6. `iperf3_complete` est émis. Le processus est terminé et le verrou libéré dans tous les cas.

**Qualification.** Le paquet `qualification/` expose ses routes en Blueprint et exécute une campagne à la fois en tâche de fond, sous le même verrou de débit ; la progression est diffusée par `qualification_state`. `campaign.json` est remplacé de façon atomique ; au démarrage du service, une campagne restée « en cours » passe à « interrompue », sans être relancée.

## 4. Processus

`core.jobs.JobRegistry` associe chaque test à la session navigateur (`request.sid`). L'arrêt demandé termine le processus (`terminate`, puis `kill` après 3 secondes) ; la déconnexion aussi, sauf pour le QuickTest. Celui-ci continue sans navigateur : `quicktest/broadcast.py` diffuse sa progression à toutes les pages et la rejoue à une page qui se connecte (`quicktest_sync`), d'où on peut aussi l'arrêter. Seul le bouton Arrêter annule le résultat d'un test manuel. Un test relancé pendant que le précédent, arrêté, se termine attend sa fin (10 s au plus) au lieu d'être refusé. Huit diagnostics au plus (ping, MTR, traceroute, DNS) tournent en même temps, toutes pages confondues.

## 5. Données

Un fichier JSON par résultat, daté en UTC. L'historique renvoie les 200 plus récents, triés par date ; le rapport iperf3 brut n'est servi que pour un résultat donné. Les anciens résultats sont relus avec la règle MTR actuelle sans être modifiés. Un fichier inchangé n'est lu qu'une fois ; le nom du test est raccourci à 80 caractères dans le nom du fichier, pas dans le résultat.

## 6. Sécurité

- **Aucune authentification** : c'est un choix. Voir [Sécurité et limites](INSTALLATION.md#securite-et-limites).
- Les requêtes d'écriture et les connexions Socket.IO d'une autre origine sont refusées. Contre le DNS rebinding, un nom qui pourrait être enregistré sur Internet ne peut ni écrire ni lire de données (`web/host_guard.py` ; seules les pages et les fichiers statiques sont servis).
- Toute valeur qui atteint une commande ou un fichier système passe par `core/validation.py` ; aucun appel n'utilise `shell=True` ; les données affichées sont échappées.
- Le mot de passe FTP est chiffré au repos (Fernet, clé locale) et n'est jamais renvoyé au navigateur. La clé est sur la même machine : cela ne protège pas d'un accès root.
- FTP transmet en clair ; les certificats FTPS et les clés d'hôte SFTP ne sont pas vérifiés.
- Une requête HTTP de plus de 256 Kio est refusée (413), un message Socket.IO de plus de 64 Kio aussi.
- Le service tourne en root (configuration réseau, redémarrage).
