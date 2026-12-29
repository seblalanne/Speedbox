# Algorithmes de SpeedBox

## 1. Analyse MTR (`measure/mtr_tools.py`)

Commande : `mtr -j -z -e -b -c <cycles> -m <sauts> <hôte>`. Délai maximal : 2 × cycles + 60 secondes.

Une perte ou une latence élevée sur un saut intermédiaire qui disparaît ensuite vient en général du traitement ICMP du routeur, pas du chemin. Pour chaque saut, SpeedBox retient donc **la plus petite valeur entre ce saut et la destination**.

```
perte_retenue(i)   = min(perte(j)   pour j >= i)
latence_retenue(i) = min(latence(j) pour j >= i, latences connues)
```

| Perte retenue | Classe |
|---|---|
| 0 % | `good` |
| jusqu'à 5 % | `warn` |
| au-delà de 5 jusqu'à 20 % | `degraded` |
| au-delà de 20 % | `critical` |

Une hausse de latence est signalée (à partir du deuxième saut) si la latence retenue dépasse la précédente de plus de 20 ms, ou de plus de trois fois avec au moins 10 ms d’écart.

## 2. Test iperf3 (`measure/iperf_tools.py`)

Les sens sont vus de la SpeedBox : **montant** = SpeedBox vers serveur.

| Option | Quand |
|---|---|
| `-J --forceflush -t <durée>` | toujours (`--forceflush` pour le test manuel) |
| `-R` / `--bidir` | descendant / bidirectionnel |
| `-u -l 1200 --get-server-output` | UDP |
| `-b` | débit par flux ; « Max » = 1 Gbit/s réparti entre les flux (test manuel) |
| `-P <n>` | plusieurs flux |

- **Plafond** : débit demandé × nombre de flux ≤ 1 Gbit/s par sens, sinon refus.
- **Débits** : `upload_mbps` et `download_mbps` sont les débits reçus.
- **UDP non concluant** : débit émis inférieur à 98 % du débit demandé dans un des sens.
- **Perte UDP** : datagrammes émis moins le dernier numéro vu par le récepteur (`sum_received.packets`, recoupé avec ses intervalles), plus les trous comptés par lui. Jamais `sum.packets`, qui est le compte de l'émetteur. En descendant, les intervalles que le serveur liste après la fin de la réception sont retirés (à défaut, prorata des durées). Un reste de 2 datagrammes ou 1 ms d'émission au plus n'est pas compté. Sans compte rendu du récepteur : inconnue.
- **Serveur iperf3 plus ancien** (client 3.18, serveur 3.12) : les totaux annoncent 0 perte en montant et 0 datagramme émis en descendant. Les trous viennent alors du compte rendu texte du serveur, et l'émission de la somme de ses intervalles.
- **Limite, goulot à file profonde** (descendant) : si le débit demandé dépasse ce que le lien porte et que sa file est longue, les datagrammes encore en file à la fin sont comptés perdus (8,9 % mesurés à 110 % d'un lien de 10 Mbit/s, aucun détruit). Ils ne se distinguent pas d'une coupure en fin de mesure.
- **Aucun chiffre fabriqué** : le compte rendu texte du serveur n'est utilisé que s'il est complet (chaque flux à chaque intervalle, sans trou, totaux concordants). Sinon les compteurs d'iperf3 sont gardés ; s'ils contredisent les octets reçus (perte sous-estimée de plus de 0,1 % des datagrammes, ou surestimée de plus de 1 %), la perte et la gigue sont « inconnues ».
- **Dépassement UDP** (QuickTest, qualification) : un intervalle d'au moins 0,5 s à plus de 105 % du débit demandé, et de plus de 2 datagrammes, rend la mesure non concluante. Les deux bouts sont jugés : l'émetteur à 105 % (la SpeedBox en montant, le serveur en descendant), le récepteur à 125 % (l'autre bout) ; le côté serveur vient du compte rendu `--get-server-output`. Secondes normales mesurées jusqu'à +1,5 % ; après un gel de 3 s de l'émetteur, 197 Mbit/s pour 50 demandés.
- **Hors séquence** : compté par le récepteur (serveur en montant, SpeedBox en descendant).

## 3. Plages de ports (`measure/iperf_ports.py`)

Les ports de la plage sont essayés dans l'ordre, 10 au maximum. On passe au suivant si le serveur est occupé, ou si la connexion est refusée et qu'une plage est déclarée. Toute autre erreur est rendue telle quelle. Sans port disponible, le message indique les ports essayés.

## 4. QuickTest (`quicktest/sequence.py`)

Sur les serveurs favoris (3 au maximum), sept étapes par serveur, dans cet ordre :

| Étape | Réglages |
|---|---|
| MTR au repos (référence) | 60 cycles, 20 sauts |
| UDP ↑ puis UDP ↓ | débit cible (1 à 1000 Mbit/s), 60 s, 1 flux, MTR en parallèle |
| TCP x1 ↑ puis ↓ | débit cible, 60 s |
| TCP x4 ↑ puis ↓ | débit cible / 4 par flux, 60 s |

↑ : la SpeedBox envoie ; ↓ : le serveur envoie (`-R`). En TCP, chaque flux est bridé par `-b` et `--fq-rate`, avec des blocs d'au plus 1/400 de seconde.

**MTR en charge** (`measure/loaded_mtr.py`, commun avec la qualification) : lancé avec chaque exécution d'iperf3 UDP (`-c 59 -G 1`, environ 60 s), il n'allonge pas la mesure. Il est arrêté avec toute exécution qui ne donne pas de résultat (port occupé, ouverture perdue, serveur injoignable, arrêt), et seul celui de l'exécution retenue est gardé. S'il dure encore 10 s après la mesure, il est arrêté. Son échec n'invalide pas le débit : le résultat porte `loaded_mtr.error`.

**Suivi en direct** (`measure/mtr_live.py`, `quicktest/mtr.py`) : les MTR du QuickTest sont lus avec `mtr --raw`, une ligne par sonde ; le tableau, la courbe (un message par tour de sondes) et le rapport final viennent de la même lecture, au format des rapports `mtr -j`. Ce mode ne donne pas les numéros d'AS, ni le nom d'un saut qui ne répond qu'une fois : `measure/hop_lookup.py` les demande au DNS (`dig`, origine `asn.cymru.com`, comme mtr) dès qu'une adresse apparaît, sans sonde supplémentaire. Si plusieurs hôtes répondent pour un même saut, la dernière adresse est gardée, comme mtr. Les étiquettes MPLS ne sont pas enregistrées. Une sonde encore en vol n'est pas comptée perdue pendant le test. La qualification lit ses MTR de la même façon (un message par seconde au plus) et garde les lignes brutes dans l'archive ; son débit seconde par seconde vient de `iperf3 --json-stream`, dont la sortie est réécrite comme celle de `-J` avant d'être enregistrée.

**Comparaison** (`quicktest/path_comparison.py`) : chaque résultat UDP contient `loaded_mtr` et `path_comparison` (destination et sauts, au repos, en charge ↑ et ↓, avec les écarts de perte et de latence ; un saut muet n'a pas de latence). L'écart à la destination n'est calculé que si les deux traces finissent sur le même hôte ; sinon le tableau le dit. Le résultat UDP ↓ porte la comparaison complète. La perte mesurée en charge inclut celle que provoque la charge elle-même.

Une étape iperf3 est tentée jusqu'à 3 fois, MTR au repos une fois. Pause de 10 secondes entre les étapes et avant un nouvel essai. L'arrêt interrompt la séquence ; la déconnexion du navigateur, non. Les fichiers de résultats se terminent par `_stepN_up.json` ou `_stepN_down.json`.

## 5. Alerte 1 Gbit/s (`measure/link_info.py`)

Une alerte est levée si la machine est un Raspberry Pi (`/proc/device-tree/model`), ou si l'interface de la route par défaut a négocié 1000 Mbit/s ou moins. Une vitesse inconnue ne déclenche rien. Elle est affichée et enregistrée avec les résultats.

## 6. Configuration réseau (`netconfig/wired.py`, `web/network.py`)

Toute la configuration est validée avant écriture (`core/validation.py`) ; une passerelle hors du sous-réseau de l'adresse est refusée. `netconfig/interfaces_file.py` lit `/etc/network/interfaces` et les fichiers inclus (`source`, `source-directory`), puis ne réécrit que le bloc IPv4 de `eth0`, dans le fichier principal ou dans le seul fichier inclus qui le définit (cas de DietPi, `interfaces.d/eth0.conf` ; les copies de ce fichier sont alors `/etc/network/interfaces.eth0.conf.bak` et `.speedbox-orig`) : les réglages d'adresse sont remplacés, les autres options et les autres blocs restent, et `allow-hotplug eth0` n'est ajouté que si rien ne démarre déjà l'interface.

Rien n'est écrit, et un message le dit, quand la modification n'est pas sûre :

- fichier principal ou inclus illisible, ou inclusion utilisant une syntaxe de shell non suivie ;
- `eth0` définie dans un fichier inclus, ou plusieurs fois ;
- n'importe quelle ligne terminée par `\`, commentaires compris ;
- `mapping` visant `eth0` ;
- option de pont ou d'agrégat qui nomme `eth0` ou peut la prendre (`bridge_ports all`, `regex`, motif) ;
- bloc existant autre que `iface eth0 inet static` ou `dhcp` ;
- `eth0` absente des fichiers alors qu'`ifup` manque ou que NetworkManager tourne.

Sinon, avant la première modification, l'original est copié dans `interfaces.speedbox-orig` (jamais réécrit ensuite) ; à chaque modification, la version précédente est copiée dans `interfaces.bak`. Le fichier est écrit de façon atomique, puis la configuration est appliquée (`ifdown`/`ifup` en DHCP, `ip addr`/`ip route` et `/etc/resolv.conf` en statique). Après un passage en DHCP, `ifup` pouvant réussir sans bail, l'absence d'adresse IPv4 sur `eth0` compte comme un échec : l'ancienne configuration est remise. Avant de passer de DHCP à une IP fixe, `ifdown` arrête le client DHCP, qui reprendrait sinon la main au renouvellement du bail.

Si l'application échoue (par exemple DHCP sans serveur), l'interface est arrêtée (`ifdown --force`), le fichier précédent restauré, puis l'interface relancée par `ifup` si ce fichier la décrit. Les adresses et la route par défaut relevées avant le changement sont remises si elles manquent. `ifup` dispose de 90 s ; au-delà, il est tué avec ses processus fils. Le message n'annonce la restauration que si la relance a réussi ; sinon il demande de redémarrer la SpeedBox. `/etc/resolv.conf` n'est pas restauré directement. Si la restauration du fichier échoue, le message renvoie à `interfaces.bak`.

## 7. Traductions (`static/js/i18n.js`)

`t(clé, paramètres)` cherche dans la langue courante, puis en français, puis renvoie la clé. La langue est gardée dans `localStorage`.
