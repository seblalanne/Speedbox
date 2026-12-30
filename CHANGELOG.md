# Changelog

Toutes les modifications notables de SpeedBox sont documentees ici.

*All notable changes to SpeedBox are documented here.*

---

## v2.0.3 — QuickTest : état pendant une coupure et changement de réseau (2026-12-30)

- **Perte de connexion pendant un QuickTest** : la bannière et la fenêtre du test disent que son état est inconnu, au lieu de continuer à le montrer en cours. La fenêtre garde le dernier état reçu, marque « état inconnu » les étapes qui étaient en cours et masque le décompte. *While the connection is lost, the banner and the test window say the QuickTest status is unknown instead of still showing it as running. The window keeps the last status received, marks the steps that were running "status unknown" and hides the countdown.*
- **Retour de la connexion** : si le QuickTest ne tourne plus, sa fenêtre, si elle est ouverte, revient au formulaire, avec les favoris et l'état du lien rechargés, curseur dans le champ du nom. Après fermeture, la navigation au clavier reprend sur un bouton de la page. *When the connection is back and the QuickTest is no longer running, an open test window switches to the form, with favorites and link status reloaded and the cursor in the name field. After closing it, keyboard focus returns to a button of the page.*
- **Changement réseau et QuickTest** : un QuickTest lancé pendant qu'un changement du réseau filaire est en cours est refusé, avec un message ; relancez-le une fois le changement terminé. *A QuickTest started while a wired network change is in progress is refused, with a message; start it again once the change is done.*

---

## v2.0.2 — QuickTest : essais, réseau et perte de connexion (2026-12-30)

- **QuickTest, étapes rejouées** : une étape réussie après un échec porte « 2e essai » ou « 3e essai » sur son résultat et dans l'historique ; dans la fenêtre du test, un échec définitif indique aussi le dernier essai. Une réussite du premier coup ne change pas. *A step that succeeds after a failure is marked "attempt 2" or "attempt 3" on its result and in the history; in the test window, a final failure names its last attempt too. A first-time success reads as before.*
- **Changement réseau pendant un QuickTest** : un changement de configuration du port filaire, comme l'ajout ou la suppression d'un VLAN, demande désormais confirmation ; confirmer arrête le QuickTest. *Changing the wired port settings, or adding or removing a VLAN, now asks for confirmation while a QuickTest runs; confirming stops the QuickTest.*
- **Perte de connexion pendant un QuickTest** : le message n'affirme plus que le test continue, il annonce que son état s'affichera à la reconnexion, et disparaît au retour de la connexion. S'il ne tourne plus, la page renvoie à l'historique sans le dire terminé. *The "connection lost" message no longer claims the QuickTest goes on: it says the status will show once reconnected, and goes away when the connection is back. If the test is no longer running, the page points to the history without calling it completed.*

---

## v2.0.1 — Fin de test immédiate, arrêt du conteneur (2026-12-29)

- **Docker** : le conteneur s'arrête tout de suite à `docker stop` (auparavant, Docker attendait 10 s puis le tuait). *The container now stops at once on `docker stop` (Docker used to wait 10 s, then kill it).*
- **SpeedTest** : le résultat s'affiche dès la fin du test iperf3 (auparavant 50 ms d'attente par seconde de test : 3 s pour 60 s). *The result shows as soon as the iperf3 test ends (it used to wait 50 ms per second of test).*
- Image Docker essayée sur Raspberry Pi 5. *Docker image tried on a Raspberry Pi 5.*
- Limites du conteneur documentées ([README.docker.md](README.docker.md#fonctionnalités--features)). *Container limits documented.*

---

## v2.0.0 — QuickTest dans les deux sens, qualification de ligne (2026-12-29)

Version majeure : plusieurs comportements changent. *Major version: several behaviours change.*

> **Docker, depuis une version 1.x : copiez votre liste de serveurs AVANT de recréer le conteneur.** Elle est gardée hors des volumes et disparaît avec l'ancien conteneur, sans récupération possible. Voir [README.docker.md](README.docker.md#mise-à-jour--updating). *Docker, coming from 1.x: copy your server list **before** recreating the container, or it is lost for good.*

> **Nouvelle adresse du dépôt** : le compte GitHub du projet, `dashand`, s'appelle désormais `seblalanne`. C'est le même dépôt que la V1 : [seblalanne/Speedbox](https://github.com/seblalanne/Speedbox). L'ancienne adresse redirige encore, mais **mieux vaut changer le dépôt distant d'une installation 1.x avant de mettre à jour** ([mise à niveau](#mise-à-niveau--upgrading)). Les images GitHub Container Registry passent de `ghcr.io/dashand/speedbox` à `ghcr.io/seblalanne/speedbox` ; Docker Hub reste `seblalanne/speedbox`. *Same repository as V1, new address: the project account `dashand` is now `seblalanne`. The old address still redirects, but **change the remote of a 1.x install before updating**. The GHCR image becomes `ghcr.io/seblalanne/speedbox`; Docker Hub is unchanged.*
>
> La V2 a été essayée sur Raspberry Pi 5 : mise à niveau depuis 1.x, installation neuve avec l'image, Wi-Fi, QuickTest, qualification, IP fixe, VLAN créé et conservé après redémarrage, récupération par fichier sur la carte. Le trafic sur un VLAN n'a pas été essayé. *V2 has been tried on a Raspberry Pi 5: upgrade from 1.x, fresh install from the image, WiFi, QuickTest, qualification, static IP, VLAN created and kept after a reboot, recovery by a file on the card. Traffic over a VLAN has not been tried.*

### Changements de comportement / Breaking changes

- **Conteneur Docker 1.x recréé sans copie** : la liste des serveurs enregistrés est perdue (y compris par `docker compose up -d` ou `docker compose pull` suivi de `up`). *A 1.x container recreated without a copy loses the saved servers.*
- **Wi-Fi sans Internet** : les clients du point d'accès `SpeedBox` atteignent l'interface web, mais plus Internet ni le réseau branché sur l'Ethernet (`ip_forward=0`, `FORWARD DROP`). *WiFi clients reach the web interface only: no more Internet or wired LAN access through the SpeedBox.* Ne s'applique qu'aux nouvelles installations (les règles sont écrites au premier démarrage). *New installs only.*
- **SSH fermé côté Wi-Fi** : sur `wlan0`, seuls DHCP, DNS, le ping et l'interface web répondent. Pour administrer en SSH, passez par l'Ethernet. Nouvelles installations seulement. *SSH no longer answers over WiFi: use Ethernet. New installs only.*
- **VLAN sur le port filaire uniquement** : la création sur une autre interface est refusée. *VLANs can only be created on the wired port.*
- **Export SFTP/SCP par mot de passe uniquement** : les clés SSH de la SpeedBox ne sont plus essayées. *SFTP/SCP export uses the password only: the box's SSH keys are no longer tried.*
- **Plafond 1 Gbit/s** par test, tous flux confondus, y compris en « TCP Max » et en QuickTest ; au-delà, la demande est refusée. *1 Gbit/s cap per test, all streams together, including "TCP Max" and QuickTest; higher requests are refused.*
- **Sens montant par défaut** dans le SpeedTest (auparavant descendant). *The default SpeedTest direction is now upload.*
- **Serveurs enregistrés** : les entrées existantes ne gardent qu'un port. Pour les serveurs de la liste publique, la plage est retrouvée automatiquement au moment du test ; supprimez puis recréez les autres avec leur plage (par exemple `5200-5209`). *Listed public servers get their port range automatically; recreate your other servers with a range.*
- **Reverse proxy** : les requêtes dont l'en-tête `Origin` ne correspond pas à l'hôte sont refusées. Transmettez `Host $http_host` et `X-Forwarded-Proto $scheme` (voir le guide d'installation). *Cross-origin requests are refused; the proxy must forward the browser's `Host` header, port included.*
- **Un seul test de débit à la fois** sur la SpeedBox. *Only one throughput test at a time.*
- **API** : `/api/ftp/config` ne renvoie plus le mot de passe (`has_password`) ; les valeurs invalides sont refusées (400) au lieu d'être transmises aux commandes. *The stored FTP password is never returned; invalid input is refused.*

### Nouveau / New

- **Récupération par la carte** : un fichier `speedbox-network.txt` sur la partition boot remet `eth0` en DHCP ou en adresse fixe au démarrage, pour une SpeedBox devenue injoignable ([mode d'emploi](README.md#réseau-inaccessible--recovering-the-network)). *A file on the card's boot partition sets eth0 back to DHCP or a fixed address at start.*
- **VLAN conservés** : un VLAN créé dans l'interface est enregistré dans `config/vlans.json` et recréé à chaque démarrage (auparavant perdu au redémarrage). *VLANs made in the interface are saved and made again at each start.*
- QuickTest : sept étapes par serveur, MTR au repos puis UDP, TCP x1 et TCP x4, chacune en montant (↑) puis aussitôt en descendant (↓) ; le débit cible plafonne chaque étape, TCP compris. *QuickTest runs seven steps per server: MTR at rest, then UDP, TCP x1 and TCP x4, each upload (↑) then download (↓); the target rate caps every step, TCP included.*
- QuickTest : **MTR en charge** pendant chaque test UDP, sans allonger le test, et comparaison saut par saut des pertes et de la latence au repos, en charge ↑ et en charge ↓, dans le bilan, l'historique et les résultats enregistrés. *An MTR runs during each UDP test without lengthening it; loss and latency are compared hop by hop at rest, under upload and under download load, in the report, the history and the saved results.*
- QuickTest : **MTR en direct**, au repos et en charge (tableau saut par saut, courbe de latence avec les pertes, moyenne au repos en repère) ; chaque étape UDP annonce son MTR, et chaque résultat UDP montre le sien avec l'écart au repos. Un test à sens unique n'affiche plus l'autre sens. *Live MTR, at rest and under load; every UDP step and result says and shows its MTR; a one-way result no longer shows an empty other direction.*
- MTR (hors page Qualification) : chaque saut montre son numéro d'AS et, si le DNS répond (accès Internet), son propriétaire. Les adresses publiques du chemin sont demandées en DNS au service de Team Cymru. *Except on the qualification page, each hop shows its AS number and, when the DNS answers, who owns it; public hop addresses are looked up through Team Cymru's DNS service.*
- QuickTest sur ordinateur : la fenêtre de fin s'élargit, débits à gauche et chemins MTR à droite. *On a computer the end window is wider: throughput on the left, MTR paths on the right.*
- QuickTest : l'écran de fin affiche les débits de chaque test UDP et TCP, un sens par colonne, avec pertes et gigue en UDP et retransmissions en TCP. *The end screen shows the throughput of every UDP and TCP test.*
- QuickTest sur grand écran (au moins 1200 × 600) : pendant le test, la fenêtre s'élargit et montre le débit, le MTR et les résultats en trois colonnes. Mobile et écrans plus petits inchangés. *On large screens (1200×600 and up) the window widens while a test runs: rate, MTR and results in three columns; smaller screens are unchanged.*
- QuickTest : le sens (↑ ou ↓, avec un libellé pour les lecteurs d'écran) accompagne les mesures ; les fichiers de résultats se terminent par `_up` ou `_down`. Les anciens résultats restent lisibles. *Every rate carries its direction, named for screen readers; result files end in `_up` or `_down`; older results are still readable.*
- Plages de ports iperf3 : le port suivant est essayé si le serveur est occupé (10 ports au maximum). *iperf3 port ranges with fallback to the next port (10 at most).*
- Alerte lorsque la machine ne permet pas de qualifier un lien 1 Gbit/s (Raspberry Pi, port à 1 Gbit/s ou moins). *Warning when the machine cannot qualify a 1 Gbit/s link.*
- Mention « non concluant » quand un test UDP émet moins de 98 % du débit demandé. *UDP runs emitting less than 98% of the requested rate are marked inconclusive.*
- UDP (QuickTest et qualification) : « non concluant » aussi quand une seconde dépasse le débit demandé de plus de 5 % et de plus de 2 datagrammes (rattrapage en rafale d'iperf3). Les deux bouts sont jugés : l'émission à 5 %, la réception à 25 %. *Both ends are judged: sending with a 5% margin, reception with 25% (and 2 datagrams).*
- Résultats : débits montant et descendant, gigue et perte par sens en bidirectionnel, paquets hors séquence en UDP, port utilisé, rapport iperf3 conservé dans le fichier de résultat. *Per-direction figures, out-of-order datagrams, port used, iperf3 report kept in the result file.*
- Guide des tests (iperf3, ping, MTR, DNS) et de la lecture des résultats : `docs/fr/TESTS_GUIDE.md`. *Guide to the tests and how to read their results: `docs/en/TESTS_GUIDE.md`.*
- **Qualification de ligne** (`/qualification`) : campagne guidée en FR/EN (questionnaire, contrôles, paliers UDP à 10, 50, 90 et 100 %, MTR au repos et en charge, TCP complémentaire sous condition), arrêt et reprise, archive ZIP. *Guided line qualification: UDP ramp, idle and loaded MTR, conditional TCP test, stop and resume, ZIP archive.*
- Qualification : les lignes sont nommées par leur serveur ; quand l'une échoue, on peut lui en donner un autre et la relancer. Troisième serveur par défaut : `speedtest.ip-projects.de` (`serverius` et son secours ne répondaient plus). *Lines are named by their server; a failed one can be given another server. New default third server.*
- La qualification se fait depuis l'emplacement où la SpeedBox est branchée (trois lignes puis TCP) ; la mesure depuis le réseau local devient une option. *Qualification runs from where the box is plugged in; measuring from the LAN is now optional.*
- Qualification en cours : étape mesurée, débit seconde par seconde, MTR en direct et résultats palier par palier, comme au QuickTest. *While a campaign runs: current step, rate per second, live MTR and results step by step.*
  - Montant puis descendant (`-R`), au même débit cible, 1 Gbit/s au maximum (au-delà : dossier « préliminaire »), aucun diagnostic automatique, aucune authentification. *Upload then download at the same target rate, 1 Gbit/s at most ("preliminary" beyond), no automatic diagnosis, no authentication.*
  - Données dans `results/campaigns/`. Serveurs publics non revalidés dans leur ensemble ; essayé sur un Raspberry Pi 5. *Data in `results/campaigns/`; public servers not all re-verified; tried on a Raspberry Pi 5.*
  - Pendant une campagne : tests de débit, ping, MTR et traceroute refusés ; redémarrage et changement réseau sur confirmation, qui l'interrompt. *While a campaign runs, throughput tests, ping, MTR and traceroute are refused; reboot and network changes need a confirmation and interrupt it.*

### Corrections / Fixes

- Mesures UDP : datagrammes de 1200 octets et lecture du rapport du serveur (`--get-server-output`). *UDP measurements use 1200-byte datagrams and the server report.*
- **Perte UDP en fin de mesure** : une coupure qui durait jusqu'à la fin affichait 0 % de perte. Les datagrammes jamais reçus sont désormais comptés ; ceux que le serveur émet après la fin d'un test descendant ne le sont pas. Une valeur inconnue s'affiche « - », jamais 0. *A line cut until the end showed 0% loss: datagrams never received are now counted, those sent by the server after the end of a download are not; unknown values are never shown as 0.*
- Test descendant coupé jusqu'à la fin : le dernier intervalle du serveur, de quelques millisecondes, pouvait être retiré à tort des pertes. Il ne l'est plus qu'à hauteur du temps pendant lequel le serveur a émis après l'arrêt de la SpeedBox. *A download cut until the end no longer drops the last few datagrams from the loss.*
- Compte rendu iperf3 incomplet ou abîmé : les débits, volumes et retransmissions absents s'affichent « - » (auparavant 0), une durée manquante en descendant ne produit plus de perte, et un champ du mauvais type est ignoré au lieu d'interrompre la lecture. Dans le JSON des résultats et de l'historique, ces champs valent `null`. *A partial or damaged report gives unknown (`null`) figures instead of 0 or a crash.*
- Pertes lues aussi avec un serveur iperf3 plus ancien que le client (3.12). *Losses are also read against a server older than the client.* Limite connue : en descendant, au-delà de la capacité d'un lien à longue file, les datagrammes encore en file sont comptés perdus. *Known limit: in download, above the capacity of a deeply queued link, datagrams still queued count as lost.*
- Réordonnancement et bidirectionnel avec délai : plus de perte inventée. Un compte rendu incomplet ou contradictoire donne une perte « - ». *No more made-up loss with reordering or two-way tests on a delayed link; an incomplete or contradictory report shows an unknown loss.*
- **Qualification sur ligne à pertes** : un test perdu à l'ouverture (`unable to read from stream socket`) faisait échouer toute la ligne. Il est relancé, trois essais au plus, et seulement s'il n'a rien émis ; sinon le palier est « non mesuré » et les suivants sont tentés tant que la cible répond. Le nombre d'essais figure dans le résultat et l'archive. *A test lost while opening no longer fails the whole line: up to three runs, only when nothing was sent; otherwise the step is "not measured" and the next ones still run.*
- MTR : une perte ou une hausse de latence n'est signalée que si elle persiste jusqu'à la destination ; l'historique existant est relu avec cette règle, sans modifier les fichiers. *MTR flags only what persists up to the destination.*
- MTR : une latence multipliée par plus de trois n'est plus signalée si l'écart est inférieur à 10 ms (un premier saut chez le fournisseur à 3,7 ms n'est pas un problème). *A tripled latency is no longer flagged when the rise is under 10 ms.*
- Arrêt des tests : les processus sont terminés, un test arrêté n'est pas enregistré comme une mesure. Fermer la page arrête aussi le test manuel, ping et MTR. *Stop terminates the processes; closing the page also stops the manual test, ping and MTR.*
- **QuickTest et fermeture de la page** : comme en 1.x, il continue sur la SpeedBox. Nouveau : la page SpeedTest, après reconnexion ou depuis un autre onglet, affiche sa progression et permet de l'arrêter ; un second lancement est refusé ; les résultats vont dans l'historique. *As in 1.x, a QuickTest goes on when the page is closed; any tab can now follow and stop it.*
- Historique daté en UTC et trié par date. *History is dated in UTC and sorted by date.*
- Point d'accès des scripts d'image : le SSID est diffusé correctement (`ignore_broadcast_ssid=0`). *SSID broadcast setting fixed.*
- Image Docker : `ping` (`iputils-ping`) est désormais inclus. *`ping` is now included in the Docker image.*
- **Arrêter puis relancer aussitôt** figeait l'écran du QuickTest : le nouveau test était refusé pendant que l'ancien se terminait. Il attend désormais sa fin. *Stopping then relaunching at once froze the QuickTest window: the new test now waits for the stopped one to end instead of being refused.*
- Un nom de test très long empêchait l'enregistrement du résultat ; il est raccourci dans le nom du fichier. *A very long test name no longer prevents a result from being saved.*
- Historique volumineux : les fichiers inchangés ne sont plus relus, et la SpeedBox répond pendant la lecture. *A large history is no longer re-read each time and no longer stalls other requests.*
- Historique : l'onglet iPerf3 vide le dit ; une perte réelle inférieure à 0,05 % s'affiche « <0.1% » et non « 0.0% » ; accents rétablis dans les textes français ; sur ordinateur, Diagnostic et Historique profitent de la largeur de l'écran. *History: the empty iPerf3 tab says so, a tiny loss is no longer shown as 0.0%, French accents restored, wider Diagnostic and History pages on computers.*
- Test FTP/SFTP : un répertoire distant inexistant ou interdit d’accès est signalé au lieu d’un succès. *FTP/SFTP test: a missing or forbidden remote folder is now reported.*
- Accessibilité clavier et lecteur d'écran, messages d'erreur, confirmations avant les changements réseau. *Keyboard and screen reader access, error messages, confirmations before network changes.*
- **Redémarrage quotidien** (4 h) : il n'était pas installé sur une machine sans crontab (`install.sh` et scripts d'image). Relancer `install.sh` l'ajoute. *The daily 4 a.m. reboot was not installed on a machine with no crontab; running `install.sh` again adds it.*
- Mise à jour par `install.sh` et les scripts d'image : elle s'arrêtait en root sur un dossier d'un autre compte, ou sur une branche ne suivant rien. *The update step no longer stops on a folder owned by another account, or on a branch that tracks nothing.*
- **IP fixe / DHCP** : selon la forme de `/etc/network/interfaces`, le réglage n'était pas enregistré alors que le succès était annoncé. Il est désormais enregistré, ou refusé sans rien modifier quand l'écriture n'est pas sûre (`eth0` absente avec NetworkManager ou sans `ifup`, `bridge_ports all`, ligne continuée par `\`…). Une passerelle hors du sous-réseau est refusée. L'original est gardé dans `/etc/network/interfaces.speedbox-orig`. Si l'application échoue (DHCP sans serveur, par exemple), le fichier précédent est restauré et l'interface relancée (`ifdown`/`ifup`) ; `resolv.conf` n'est pas restauré directement. *Depending on the layout of `/etc/network/interfaces`, the setting was not saved although success was reported. It is now saved, or refused with nothing changed when writing is not safe (`eth0` absent with NetworkManager or without `ifup`, `bridge_ports all`, a line continued with `\`…). A gateway outside the subnet is refused. The original is kept in `/etc/network/interfaces.speedbox-orig`. If applying fails (DHCP with no server, for instance), the previous file is restored and the interface brought up again (`ifdown`/`ifup`); `resolv.conf` is not restored directly.*
- **IP fixe / DHCP sur DietPi** : `eth0` défini dans `/etc/network/interfaces.d/` était refusé ; le fichier inclus qui seul la définit est désormais modifié. *On DietPi, `eth0` defined in an included file can now be changed.*
- **DHCP sans serveur** : le succès était annoncé et `eth0` restait sans adresse. Une IPv4 utilisable est désormais exigée, sinon l'adresse précédente est restaurée. *DHCP with no server is now reported as a failure and the previous address is restored.*
- **Passage de DHCP à IP fixe** : le client DHCP restait actif et pouvait réécrire le DNS ou retirer l'adresse ; il est arrêté avant l'écriture. *The DHCP client is stopped before switching to a static address.*
- **Retour arrière réseau** : `eth0` est relevée même si la configuration précédente n'a pas pu être lue. *On rollback, `eth0` is brought up even when the network could not be read.*

### Sécurité / Security

- Validation de toute valeur transmise à une commande ou à un fichier système, échappement des données affichées. *Input validation and output escaping.*
- Contrôle d'origine sur les requêtes et sur Socket.IO (remplace `cors_allowed_origins='*'`). *Same-origin check.*
- SpeedBox n'a toujours **aucune authentification**. *There is still no authentication.*
- **Noms acceptés** (DNS rebinding) : modifications, lecture des données et Socket.IO seulement par adresse IP, `localhost`, nom sans point ou nom en `.local`, `.lan`, `.home`, `.home.arpa`. Un autre nom (proxy inverse, DNS d'entreprise) s'ajoute dans `config/allowed_hosts`. Sous un autre nom, les pages s'affichent avec un bandeau, mais toute lecture de données (`/api/*`, archives, téléchargements) est refusée (403). Sur le point d'accès Wi-Fi, un tel nom est redirigé vers `http://192.168.10.1:5000/`. *Changes and data reads are only accepted by address or local name (pages still load, with a banner); list other names in `config/allowed_hosts`. On the access point, other names are redirected to the box.*
- Pages non affichables dans un cadre (`X-Frame-Options`, `frame-ancestors`). Clés et configuration FTP écrites d'un bloc en 0600 ; une clé vide ou abîmée est recréée et la perte du mot de passe FTP signalée. *No framing; keys and FTP settings written atomically.*
- Mot de passe FTP à ressaisir après un changement réseau ou DNS. TKIP retiré du point d'accès (nouvelles installations). *FTP password typed again after a network change; no TKIP.*
- Tailles limitées : requêtes HTTP à 256 Kio (413 au-delà), messages Socket.IO à 64 Kio. *Request sizes are bounded: 256 KiB over HTTP, 64 KiB over Socket.IO.*
- Huit diagnostics (ping, MTR, traceroute, DNS) au plus en même temps (429 au-delà par l'API). *At most eight diagnostics at once (429 beyond through the API).*
- Des données Socket.IO qui ne sont pas un objet reçoivent un refus au lieu de provoquer une erreur interne. *Socket.IO data that is not an object is refused cleanly.*
- paramiko 5.0.1 (CVE-2026-44405, SHA-1 accepté). **Un serveur SFTP très ancien qui ne propose que SHA-1 n'est plus joignable.** Sur une installation existante, relancez `pip install -r requirements.txt`. *paramiko 5.0.1 (CVE-2026-44405): SFTP servers offering only SHA-1 are no longer reachable.*
- Préparation d'une image : le nettoyage supprime aussi les copies de sauvegarde (réseau, réparation, serveurs) et remplit de zéros l'espace libre avant le clonage. *Image preparation now removes every backup copy and overwrites free space before cloning.*
- Publication de l'image Docker : actions GitHub épinglées par commit, mot de passe Docker Hub hors du script. *Docker publishing: actions pinned by commit, Docker Hub password kept out of the script.*

### Mainteneurs / Maintainers

- `app.py` réduit à l'assemblage, modules rangés en paquets ; suite de tests hors ligne (`requirements-dev.txt`, `pytest`, Node.js). *`app.py` only assembles, modules grouped in packages; offline test suite.*
- `THIRD_PARTY_NOTICES.md` ajouté. Le dépôt est à l'adresse `seblalanne/Speedbox`, et les images GitHub Container Registry sous `ghcr.io/seblalanne/speedbox` (compte renommé). *Repository and GHCR image now under `seblalanne` (renamed account).*
- Les images Docker ne sont publiées qu'après le passage des tests. *Docker images are only published once the tests pass.*

### Mise à niveau / Upgrading

Les serveurs enregistrés sont désormais dans `config/servers.json`. Au premier démarrage, la liste modifiée par une version précédente y est reprise ; `servers.json` reste en place et n'est plus modifié. *Saved servers now live in `config/servers.json`; a list edited by an earlier version is taken over on first start.*

Depuis une version 1.x, un `git pull` (y compris par l'ancien `install.sh`) conserve les listes modifiées. Depuis une préversion 2.0 dont une liste a été modifiée, `git pull` (et l'ancien `install.sh`) s'arrête sans rien changer : ce cas n'est pas traité automatiquement. La suite ci-dessous convient dans les deux cas. Depuis une version 1.x, la ligne `git remote set-url` remplace l'ancienne adresse (`dashand`), qui n'est plus qu'une redirection. *From 1.x, `git pull` keeps edited lists. From a 2.0 pre-release with an edited list, `git pull` and the old `install.sh` stop without changing anything: this is not handled automatically. The commands below work in both cases. From 1.x, the `git remote set-url` line replaces the old address (`dashand`), now only a redirect.*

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

Si Git signale `dubious ownership` (dossier appartenant à un autre compte), lancez `sudo git config --global --add safe.directory /opt/speedbox`, puis reprenez à la commande `git checkout`. *If Git reports `dubious ownership`, run that command and resume from `git checkout`.*

Si `git pull` échoue, exécutez quand même le `cp` qui suit : il remet votre liste. Ne relancez pas la première copie avant, elle écraserait la sauvegarde. *If `git pull` fails, still run the following `cp` to put your list back, and do not rerun the first copy before that: it would overwrite the backup.*

Les nouveaux `install.sh` et scripts d'image ne retirent une liste que si elle est modifiée à la fois ici et en amont. Elle est alors mise dans `config/backup-pending/`, remise en place même après une interruption (au plus tard à l'exécution suivante), puis archivée dans `config/backup-*`. *The new scripts set a list aside only when both sides changed it, and put it back even after an interruption.*

Après une interruption brutale (`kill`, coupure de courant), Git peut refuser de continuer (`index.lock`, `*.lock`). Vérifiez qu'aucun `git` ne tourne (`pgrep -a git`), supprimez les verrous puis relancez le script, qui remet la liste en place. *After a kill or power cut, Git may refuse to go on because of lock files: make sure no `git` is running, remove them and run the script again.*

```bash
cd /opt/speedbox && sudo find .git -name '*.lock' -print -delete
```

#### Mise à jour 1.x coupée pendant le `git merge` / 1.x update cut during `git merge`

Signes : le service ne démarre plus (`ImportError: cannot import name 'server_text' from 'qualification'`), et relancer `install.sh` échoue (`index.lock`, puis `untracked working tree files would be overwritten`). Supprimer les verrous ne suffit pas. *Signs: the service no longer starts and `install.sh` fails again; removing the lock files is not enough.*

**`git reset --hard` efface vos modifications locales des fichiers suivis par Git.** La commande copie d'abord tout `/opt/speedbox` dans un nouveau dossier `/root/speedbox-reparation-…` (un par exécution, aucun n'est réutilisé ni écrasé ; le plus ancien de cette réparation contient vos fichiers d'origine). Vos serveurs, résultats et réglages sont conservés. Il faut un accès Internet. ***`git reset --hard` discards your local changes to tracked files.** The command first copies the whole of `/opt/speedbox` into a new `/root/speedbox-reparation-…` folder (one per run, never reused or overwritten; the oldest one of this repair holds your original files). Servers, results and settings are kept. Internet access is needed.*

`pgrep` ne doit rien afficher avant de continuer. Lancez ensuite la seconde commande en entier : elle s'arrête à la première erreur. *`pgrep` must print nothing. Then run the second command as a whole: it stops at the first error.*

Si Git signale `dubious ownership`, lancez d'abord `sudo git config --global --add safe.directory /opt/speedbox`. *If Git reports `dubious ownership`, run that command first.*

```bash
sudo systemctl stop speedbox
pgrep -a git
```

```bash
cd /opt/speedbox &&
backup=$(sudo mktemp -d /root/speedbox-reparation-XXXXXX) &&
sudo cp -a . "$backup" &&
sudo find .git -name '*.lock' -delete &&
{ sudo test -e config/servers.json || ! sudo test -s servers.json ||
    sudo git diff --quiet HEAD -- servers.json ||
    { sudo cp -p servers.json config/servers.json.tmp &&
      sudo mv config/servers.json.tmp config/servers.json; }; } &&
sudo git reset --hard '@{u}' &&
sudo git remote set-url origin https://github.com/seblalanne/Speedbox.git &&
sudo bash install.sh
```

Avant le `reset`, une liste de serveurs modifiée est recopiée dans `config/servers.json`, que Git ne touche pas ; une liste déjà présente à cet endroit est gardée. Si la commande échoue, corrigez la cause et relancez-la en entier. *Before the reset, an edited server list is copied to `config/servers.json`, which Git leaves alone; a list already there is kept. If the command fails, fix the cause and run it again as a whole.*

La liste publique revient à celle livrée : actualisez-la depuis la page SpeedTest (bouton « Maj » / "Update") si besoin. *The public list is back to the shipped one: update it from the SpeedTest page if needed.*

**Liste publique** : celle qu'une version 1.x avait téléchargée n'est pas reprise (et `git checkout` l'efface). La liste livrée la remplace, puis elle est rafraîchie quand elle a plus d'un jour, si Internet est accessible. *The public list downloaded by 1.x is not carried over: the shipped one replaces it and is refreshed when older than a day, if the Internet is reachable.*

Docker : copiez la liste **avant** de recréer le conteneur, voir [README.docker.md](README.docker.md#mise-à-jour--updating). *Docker: copy the list **before** recreating the container.*

Installation sans Git (`rsync`, `scp` ou copie par-dessus) : **avant** la copie, exécutez sur la SpeedBox la commande ci-dessous, sinon votre liste est écrasée. Avec `rsync --delete`, excluez `config/` et `results/`. *Without Git (`rsync`, `scp` or files copied over), run this on the SpeedBox **before** copying, or your list is overwritten. With `rsync --delete`, exclude `config/` and `results/`.*

```bash
cd /opt/speedbox && sudo cp -n servers.json config/servers.json
```

---

## v1.2.0 — Test iperf3 bidirectionnel (2026-05-06)

### Nouveau / New

**Test iperf3 bidirectionnel / Bidirectional iperf3 test**
- Nouveau mode "Bidir" dans le selecteur de direction du SpeedTest (utilise `iperf3 --bidir`)
- Test simultane upload + download en une seule execution
- Affichage des resultats adapte : debit montant + descendant + volumes emis/recus
- Logs d'intervalles avec fleches directionnelles (↑/↓) en mode bidir
- Icone de direction ⇅ sur les cartes mobiles dans l'historique
- Support optionnel du parametre `direction` dans les etapes iperf3 du QuickTest (retrocompatible, defaut "upload")

### Ameliorations / Improvements

- Parsing UDP ameliore : utilise `sum_sent` / `sum_received` quand disponibles (necessaire pour le mode bidir)
- Grille de resultats enrichie : affiche toujours les 4 metriques (debit montant, descendant, volume emis, recu)
- i18n : 5 nouvelles cles en FR et EN (`avg_upload`, `avg_download`, `sent_volume`, `recv_volume`, `bidir_done`)

---

## v1.1.0 — DietPi Image + Docker (2026-04-16)

### Nouveau / New

**Image DietPi pré-construite / Pre-built DietPi image**
- Image `.img.gz` prête à flasher, publiée sur GitHub Releases
- Installation 100% automatique au premier boot via `Automation_Custom_Script.sh`
- Durée du premier boot : ~5 minutes

**Point d'accès WiFi / WiFi Access Point**
- SSID : `SpeedBox`, mot de passe : `speedbox`, canal 3, région FR
- IP du Pi sur le réseau WiFi : `192.168.10.1`
- Portail captif : ouverture automatique du navigateur sur iOS, Android et Windows
- Partage de connexion : NAT eth0 → wlan0 (les clients WiFi ont Internet via l'Ethernet du Pi)

**Support Docker / Docker support**
- `Dockerfile` : image Python 3.13 slim avec tous les outils réseau
- `docker-compose.yml` : déploiement one-command
- Build multi-architecture : `linux/amd64` et `linux/arm64`
- Images publiées sur Docker Hub (`seblalanne/speedbox`) et GitHub Container Registry (`ghcr.io/dashand/speedbox`)
- CI/CD GitHub Actions : build et push automatiques sur push `main` et tags `v*.*.*`

### Améliorations / Improvements

- Détection automatique de l'interface réseau principale (`eth0` sur Pi, `ens*` sur VM, configurable via `ETH_INTERFACE`)
- Interface WiFi absente → affiche "Non détecté" / "Not detected" (i18n) au lieu d'une erreur
- README mis à jour avec les 3 options d'installation (image DietPi, Docker, manuel)
- Documentation Docker bilingue (`README.docker.md`)

---

## v1.0.0 -- Initial Open Source Release (2026-04-06)

### Fonctionnalites / Features

**Tests de debit / Speed Tests**
- Tests iperf3 TCP et UDP (upload/download)
- Support multi-stream (jusqu'a N threads paralleles)
- Presets de bande passante (50M, 100M, 500M, 1G, etc.)
- Gestion de serveurs iperf3 personnalises (ajout/suppression/favoris)
- Import automatique des serveurs publics depuis iperf.fr
- Progression en temps reel via WebSocket avec graphique Chart.js

**QuickTest**
- Sequence automatisee par serveur favori (max 3 serveurs)
- 4 etapes par serveur : MTR 60 cycles, UDP au debit cible, TCP mono-stream, TCP 4-streams
- Retry automatique (3 tentatives pour iperf3, 1 pour MTR)
- Countdown en temps reel, arret propre a tout moment
- Sauvegarde individuelle de chaque etape

**Diagnostics reseau / Network Diagnostics**
- Ping avec sortie en temps reel (streaming ligne par ligne)
- MTR avec analyse par hop (classification perte, detection de spikes latence, ASN, MPLS)
- DNS lookup (nslookup avec serveur DNS optionnel)
- Arret propre des diagnostics en cours

**Configuration reseau / Network Configuration**
- Affichage status interfaces (eth0, wlan0) : IP, masque, MAC, vitesse
- Configuration IP statique/DHCP avec persistence (/etc/network/interfaces)
- Gestion VLAN (creation/suppression avec IP optionnelle)
- Backup automatique avant modification de la config reseau

**Export FTP/SFTP**
- Support FTP, FTP+TLS, SFTP, SCP
- Sauvegarde des identifiants (base64, chmod 600)
- Test de connexion avant envoi
- Envoi du dernier resultat ou de tous les resultats

**Historique / History**
- Onglets par type de test (iperf3, MTR, Ping, QuickTest)
- Graphique de tendance (Chart.js)
- Vue tableau desktop + cartes mobile
- Suppression de l'historique

**Interface utilisateur / User Interface**
- Theme dark responsive (desktop + mobile)
- Barre de navigation desktop + barre d'onglets mobile
- Notifications toast
- Sections repliables
- Interface bilingue francais/anglais avec toggle instantane
- Detection de portail captif

**Securite / Security**
- Cle secrete Flask auto-generee (secrets.token_hex, chmod 600)
- Validation des entrees (regex hostname, IP, CIDR, VLAN ID)
- Pas de shell=True dans les appels subprocess
- Mots de passe FTP encodes en base64, fichier chmod 600

**Infrastructure**
- Service systemd avec auto-restart
- gevent pour la concurrence (monkey.patch_all)
- Pas de build step (clone et run)
