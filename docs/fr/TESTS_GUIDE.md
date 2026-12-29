# Comprendre les tests de SpeedBox

*Public : toute personne qui lance un test avec SpeedBox, sans être spécialiste du réseau.*

SpeedBox mesure ; c'est à vous d'interpréter. L'application ne pose pas de diagnostic et ne certifie pas un lien. Les valeurs données dans ce guide sont des **repères indicatifs**, pas une norme : ce qui est acceptable dépend de l'usage et du type de liaison. Le détail technique est dans [Algorithmes](ALGORITHMS.md).

## Avant de commencer

- **Branchez-vous en Ethernet.** Le Wi-Fi ajoute ses propres pertes et variations.
- **Coupez les autres usages** du lien (téléchargements, sauvegardes), ils faussent la mesure.
- **Un test de débit remplit le lien** et consomme du volume : à 100 Mbit/s, environ 750 Mo par minute et par sens.
- **Testez vers un serveur que vous avez le droit d'utiliser.** Les serveurs publics sont partagés : évitez les débits élevés et les tests répétés, surtout en UDP.
- **Vérifiez la vitesse du port** (page d'accueil) : un câble ou un port abîmé peut la faire retomber à 100 Mbit/s.
- Choisissez un serveur **plus rapide que votre lien**. Certains serveurs publics n'acceptent que TCP ; votre pare-feu doit laisser passer le port choisi, en TCP et en UDP.
- Le résultat décrit **tout le trajet** jusqu'au serveur, serveur compris, pas seulement votre accès. En cas de doute, comparez avec un second serveur.

Les sens sont vus de la SpeedBox : **montant** = elle envoie, **descendant** = elle reçoit.

## Quel test pour quelle question ?

| Question | Test | Menu |
|---|---|---|
| La cible répond-elle, en combien de temps ? | Ping | Diagnostic |
| Où, sur le trajet, apparaît la perte ou le délai ? | MTR | Diagnostic |
| Le nom se traduit-il en adresse ? | DNS | Diagnostic |
| Quel débit obtient réellement une application ? | iperf3 TCP | SpeedTest |
| Le lien tient-il un débit donné sans perdre de paquets ? | iperf3 UDP | SpeedTest |

Ordre conseillé en cas de problème : ping, puis DNS, puis MTR, puis les débits.

## Ping

Le ping envoie de petits messages et attend les réponses (4 par défaut, 50 au maximum).

- **Perte** : part des messages restés sans réponse.
- **rtt min / avg / max** : temps aller-retour le plus court, moyen et le plus long, en millisecondes.
- **mdev** : écart habituel autour de la moyenne. Plus il est grand, plus le délai est irrégulier.

Repères : sur un réseau local filaire, environ 1 ms ; vers un serveur proche sur Internet, quelques dizaines de millisecondes ; d'un continent à l'autre, 100 ms ou plus est normal, car la distance compte.

Avec 4 messages, une seule perte fait 25 % : utilisez 50 messages pour juger d'une perte. Une absence totale de réponse ne prouve pas que la cible est en panne : beaucoup d'équipements ignorent le ping.

## DNS

Le DNS traduit un nom (`example.com`) en adresse IP. SpeedBox affiche la réponse brute de `nslookup`, et vous pouvez choisir le serveur DNS interrogé.

- **Une adresse est affichée** : la résolution fonctionne.
- **`NXDOMAIN`** : ce nom n'existe pas pour ce serveur DNS (vérifiez d'abord l'orthographe).
- **Délai dépassé ou `SERVFAIL`** : le serveur DNS ne répond pas ou n'arrive pas à résoudre.

Si un autre serveur DNS répond correctement, le problème vient probablement du premier. Ce test ne mesure pas le temps de réponse et n'est pas enregistré dans l'historique.

## MTR

MTR liste les routeurs traversés (les « sauts ») et les sonde en boucle : 10 cycles par défaut, 100 au maximum.

| Colonne | Signification |
|---|---|
| Loss% | Sondes sans réponse de ce saut |
| ASN | Numéro du réseau auquel appartient le saut : on voit où l'on change d'opérateur |
| Avg / Best / Wrst | Temps aller-retour moyen, meilleur, pire |
| StDev | Irrégularité du délai |

**La règle essentielle : regardez si le problème se prolonge jusqu'à la destination.** Un routeur peut répondre peu ou lentement aux sondes tout en transmettant parfaitement le trafic. SpeedBox en tient compte : couleurs et alertes ne signalent que ce qui persiste jusqu'au dernier saut.

- **Perte retenue** : jaune `(!)` jusqu'à 5 %, orange `(!!)` jusqu'à 20 %, rouge `(!!!)` au-delà.
- **▲** : hausse de latence qui se maintient (plus de 20 ms, ou plus du triple avec au moins 10 ms d’écart).

Ces couleurs attirent l'attention, elles ne désignent pas un coupable. MTR ne voit que le chemin aller, et les réponses peuvent revenir par une autre route. Avec 10 cycles, une perte vaut 10 % : utilisez 100 cycles (le maximum) et relancez avant de conclure ; une très faible perte reste difficile à établir.

Il est normal qu'un saut réponde plus vite qu'un saut précédent. Certains équipements (commutateurs, liaisons transparentes) n'apparaissent pas du tout dans la liste : une perte qui y naît se voit dès les premiers sauts visibles après eux.

### Au repos puis en charge

Un délai correct au repos peut s'envoler quand le lien est plein, à cause de files d'attente trop longues (« bufferbloat »). Pour le voir, lancez un test de débit, puis un ping ou un MTR **dans un second onglet**, et comparez avec la mesure au repos.

## Débit avec iperf3

iperf3 échange des données avec un serveur iperf3 et mesure ce qui arrive. Les valeurs « Montant » et « Descendant » sont les débits **reçus**, hors en-têtes réseau : ils sont toujours un peu inférieurs au débit inscrit sur le contrat ou sur le port.

Réglages du test manuel : sens (montant, descendant, bidirectionnel), protocole, débit par flux, durée (10 s par défaut) et nombre de flux (1 par défaut). En bidirectionnel, les deux sens chargent le lien en même temps.

Un débit TCP est un résultat, pas une cause : lien, perte, latence, machines et équipements traversés s'y mélangent. UDP permet d'isoler la perte.

### TCP : le débit utile

TCP est le mode utilisé par le web et les transferts de fichiers. Il accélère, puis ralentit quand il détecte une perte, et renvoie les données perdues.

- **Retransmissions** : paquets renvoyés par l'émetteur. Quelques-unes sont normales quand on pousse le lien à fond. Un nombre élevé avec un débit faible suggère des pertes. Il se juge par rapport à la durée et au volume transféré.
- **Un flux ou plusieurs ?** Un flux TCP attend les accusés de réception : plus la latence est grande, plus un flux seul plafonne. Ce plafond vaut à peu près la quantité de données « en vol » (la fenêtre) divisée par le temps aller-retour : avec 512 Ko et 20 ms, environ 200 Mbit/s. Si 4 flux donnent nettement plus qu'un seul, le lien a de la capacité et c'est la latence, la perte ou les réglages TCP qui limitent chaque flux.

### UDP : la qualité à un débit choisi

UDP envoie à la cadence demandée, sans ralentir ni renvoyer. On voit donc ce que le lien laisse réellement passer.

- **Perte** : part des paquets qui ne sont pas arrivés.
- **Gigue** (jitter) : variation du délai entre paquets. Elle gêne surtout la voix et la visio.
- **Hors séquence** : paquets arrivés dans le désordre, souvent parce que le trafic est réparti sur plusieurs chemins. La valeur est enregistrée dans le fichier de résultat.

Repères : proche de 0 % de perte est ce qu'on attend d'un bon lien filaire ; au-delà de 1 %, voix et vidéo peuvent se dégrader. TCP est bien plus sensible : sur une longue distance, 0,1 % de perte peut déjà brider nettement un flux (l'ampleur dépend des réglages des machines). Pour la voix, une gigue de quelques dizaines de millisecondes devient gênante. QuickTest colore la perte (orange au-dessus de 0 %, rouge au-dessus de 1 %) et la gigue (orange au-dessus de 1 ms, rouge au-dessus de 5 ms) : ce sont des aides visuelles, volontairement prudentes.

Si vous demandez plus que la capacité du lien, l'excédent est perdu : une forte perte est alors normale. Avec le bouton « Max », UDP demande 1 Gbit/s au total. De nombreux accès limitent volontairement le débit et jettent ce qui dépasse, y compris par à-coups en descendant : cette perte-là n'est pas une panne.

Les valeurs affichées sont des moyennes : une coupure d'une seconde s'y dilue. Le fichier de résultat conserve le rapport iperf3 détaillé.

### Trouver le débit tenable : la rampe UDP (manuelle)

Le mode [Qualification de ligne](#qualification-de-ligne) enchaîne des paliers en montant puis en descendant. Pour choisir vos paliers, procédez à la main :

1. Choisissez UDP et un seul sens.
2. Lancez un test à un débit bas, par exemple 10 ou 20 % du débit attendu.
3. Montez palier par palier avec les boutons de débit (10M, 20M, 50M, 100M, 200M, 500M, 1G), sans dépasser le débit attendu. Pour une valeur intermédiaire en montant, le débit cible de QuickTest est libre.
4. Notez perte et gigue à chaque palier.
5. Préférez 30 à 60 s par palier (10 s par défaut, c'est court). Arrêtez quand la perte apparaît nettement.
6. Recommencez dans l'autre sens.

Le dernier palier propre donne une estimation du débit tenable à cet instant. La forme des résultats oriente aussi la recherche :

- **perte seulement au-delà d'un certain débit** : limite de débit ou capacité atteinte ;
- **perte même à bas débit** : plutôt un élément défaillant (câble, port, liaison) ;
- **perte et gigue qui montent ensemble** : plutôt un encombrement.

## QuickTest

QuickTest enchaîne les mesures vers vos serveurs favoris (3 au maximum). Indiquez un débit cible (100 Mbit/s par défaut). Pour chaque serveur :

Le QuickTest peut durer plus de 20 minutes avec 3 serveurs. Il **continue si vous fermez la page** ou perdez le Wi-Fi. En revenant sur la page SpeedTest, depuis le même appareil ou un autre, un bandeau signale le test en cours : **Suivre** affiche sa progression, **Arrêter** l'interrompt. Le bouton **Masquer** ferme la fenêtre sans arrêter. Un seul QuickTest à la fois ; les étapes terminées sont dans l'historique, même après un arrêt.

1. MTR seul, au repos (60 cycles) : la référence ;
2. UDP envoi (↑) au débit cible, 60 s, avec un MTR en parallèle ;
3. UDP réception (↓), 60 s, avec un MTR en parallèle ;
4. TCP, 1 flux, plafonné au débit cible : ↑ puis ↓ ;
5. TCP, 4 flux se partageant le débit cible : ↑ puis ↓.

↑ signifie que la SpeedBox envoie, ↓ qu'elle reçoit. Le débit cible est un plafond dans les deux sens ; il porte sur les données utiles, les en-têtes s'ajoutent sur la ligne (environ 5 %). Comptez un peu plus de 8 minutes par serveur.

Pendant le MTR au repos et pendant chaque test UDP (marqué « + MTR en charge »), la fenêtre montre le chemin en direct : un tableau saut par saut et la courbe de latence vers la destination, sondes perdues comprises, avec la moyenne au repos en repère. Sous chaque résultat UDP, un bloc donne le MTR en charge et son écart avec le repos.

Sur un écran d'au moins 1200 × 600, la fenêtre s'élargit pendant le test : débit, MTR et résultats côte à côte, chaque colonne défilant seule si elle déborde. En dessous (mobile, zoom important), ils restent les uns sous les autres.

Le bilan et l'historique comparent, saut par saut, les pertes et la latence **au repos**, **en charge ↑** et **en charge ↓**. La ligne « Destination » est la plus parlante : un écart défavorable y est marqué ▲ (perte en plus, ou latence en hausse de plus de 20 ms). Une latence qui grimpe en charge indique une file d'attente qui se remplit ; une perte en charge seulement peut venir du débit demandé lui-même, s'il dépasse ce que la ligne porte. Si un MTR en charge échoue, le débit reste mesuré et le résultat le signale.

## Qualification de ligne

Ce mode enchaîne les mesures d'un circuit et les rassemble dans un dossier à transmettre au fournisseur. Il **ne pose pas de diagnostic** : il n'indique ni cause ni conformité.

### Déroulement

1. Onglet SpeedTest, carte **Qualification de ligne**, puis **Nouvelle campagne**.
2. Décrivez le circuit (référence, débit souscrit, symptôme, trafic en cours, type de service, second site éventuel) et choisissez trois serveurs différents.
3. Laissez la SpeedBox là où elle est (derrière votre routeur ou pare-feu, ou en direct sur la fibre), indiquez comment elle est raccordée et lancez. Rien ne part sans votre confirmation.
4. Téléchargez l'archive.

| Emplacement | Lignes (une ligne = une série de mesures vers une cible) |
|---|---|
| Principal (toujours) | T2, T3, T4, vers les cibles 1, 2 et 3 ; T6 vers le second site si vous y avez un serveur `iperf3 -s` |
| Réseau local (option à cocher) | T1, vers la cible 1, pour comparer : il faut déplacer la SpeedBox |
| Second site, s'il y en a un | T5, vers la cible 1 |

Sans option ni second site, tout s'enchaîne depuis un seul emplacement, sans rien débrancher (environ une demi-heure).

Chaque ligne comprend : recherche du serveur, MTU, 100 pings, MTR au repos, puis quatre paliers UDP à 10 % et 50 % (30 s), 90 % et 100 % (60 s) du débit souscrit, plafonné à 1000 Mbit/s, avec un MTR en charge. Les quatre paliers sont faits en montant, puis refaits en descendant (le serveur envoie, `-R`), au même débit, avec un second MTR en charge. Comptez environ 9 min par ligne (estimation). Après T2, quatre tests TCP de 30 s (1 puis 10 sessions, en montant puis en descendant) ont lieu seulement si la perte de chaque palier UDP est d'au plus 0,01 %.

Les paliers émettent beaucoup de données : environ 3,3 Go par ligne à 100 Mbit/s (les deux sens), dix fois plus à 1 Gbit/s. Prévenez les utilisateurs du lien.

Dans l'application, chaque ligne porte le nom du serveur visé. Si une ligne échoue (serveur muet ou occupé), **Utiliser ce serveur** lui en donne un autre, différent de ceux des autres lignes ; les lignes terminées sont conservées.

### Ligne à pertes : paliers non mesurés

iperf3 ouvre un test UDP avec un seul datagramme dans chaque sens : s'il se perd, le test échoue (`unable to read from stream socket`) avant d'avoir rien émis, au bout d'environ 6 à 30 s. La qualification relance alors le test, trois essais au plus, à 2 s d'intervalle. Un test qui a commencé n'est jamais relancé : une coupure ou un débit dépassé reste un résultat.

Si les trois essais échouent, le palier est marqué **non mesuré** (valeurs « - », jamais 0) et les suivants sont tentés tant que la cible répond au ping. La ligne reste terminée mais le dossier est **incomplet** ; le bouton de l'écran de fin la relance. Une ligne dont aucun palier n'a pu être ouvert, ou dont la cible ne répond plus, est « non réalisée ». Le nombre d'essais figure dans la fiche de contexte (`openings`) et dans `campaign.json` (`opening_attempts`).

Ces nouveaux essais concernent la qualification seulement. Le QuickTest réessaie déjà chaque étape (trois essais, quelle que soit l'erreur) ; le test manuel ne réessaie pas : relancez-le.

### Arrêt, reprise, blocages

- Vous pouvez fermer la page, la campagne continue. Une seule campagne tourne à la fois.
- Après un arrêt ou un redémarrage, les lignes terminées sont conservées et la ligne interrompue recommence du début. La reprise n'est jamais automatique.
- Le Wi-Fi, un port en half-duplex ou des erreurs en hausse sur le port pendant les contrôles bloquent la mesure.
- Pendant une campagne, les tests de débit, le ping, le MTR et le traceroute sont refusés. Redémarrer ou changer le réseau demande une confirmation et interrompt la campagne.
- Sur une SpeedBox installée par les scripts fournis, un redémarrage a lieu à 4 h : SpeedBox avertit si la durée prévue passe cette heure.

### Limites

- **Même débit dans les deux sens** : le questionnaire ne demande qu'un débit souscrit. Sur un accès asymétrique, le sens le plus lent sera dépassé.
- Les débits demandés sont des **données utiles** : sur la ligne, les en-têtes ajoutent environ 5 %.
- **1 Gbit/s au maximum.** Le dossier est marqué **préliminaire** si le débit souscrit dépasse 1000 Mbit/s ou si le port réseau ne peut pas le porter (1000 Mbit/s sur un port 1 Gbit/s, par exemple).
- Les serveurs publics de la liste **n'ont pas été revalidés**. Pour la remplacer, créez `config/qualification_targets.json` sur le modèle de `qualification/targets_default.json`.
- Le mode n'a été que **peu essayé sur Raspberry Pi** (Pi 5, un seul emplacement) : second site et mesure depuis le réseau local restent à essayer.
- **Aucune authentification** : toute personne qui atteint la SpeedBox peut lire, télécharger, arrêter ou supprimer les campagnes.

### Données et archive

Chaque campagne est conservée dans `results/campaigns/<identifiant>/` jusqu'à sa suppression depuis la page. « Effacer l'historique » ne la supprime pas. L'archive ZIP contient une fiche de contexte, `campaign.json` et les sorties brutes des commandes ; son nom finit par `_INCOMPLETE` s'il manque des mesures. Elle ne reprend pas les mots de passe de la SpeedBox, mais contient des adresses IP, les chemins réseau et vos textes libres : relisez-la avant de la transmettre.

## Localiser un problème

Changez **une seule chose à la fois** et comparez.

- **Plusieurs serveurs, sur des réseaux différents.** Perte vers un seul : cherchez sur ce trajet ou ce serveur. Perte vers tous : cherchez un point commun (machine de test, réseau local, accès). Le MTR aide à repérer les sauts partagés.
- **SpeedBox branchée directement sur la box ou le routeur**, puis à sa place habituelle : la différence vient de votre réseau local.
- **Votre propre serveur** sur un autre site (`iperf3 -s`) : vous maîtrisez alors les deux extrémités.
- **À d'autres heures**, si le problème est intermittent.

Si les débits mesurés sont bons mais qu'une application reste lente, regardez aussi le serveur et son disque, le protocole utilisé, un pare-feu ou antivirus qui inspecte le trafic, et la taille maximale des paquets (MTU), notamment avec un VPN : les petits échanges passent, les gros transferts bloquent. Seul le mode Qualification de ligne relève la MTU.

## Quand se méfier d'un résultat

- **Perte au-delà de la capacité** (UDP descendant) : à un débit supérieur à ce que le lien porte, la perte peut inclure des datagrammes encore en file d'attente à la fin du test.
- **« Non concluant »** (UDP) : l'émetteur a envoyé moins de 98 % du débit demandé. La mesure ne prouve rien sur le lien. En montant l'émetteur est la SpeedBox, en descendant c'est le serveur. En QuickTest et en qualification, un test est aussi « non concluant » quand une seconde dépasse le débit demandé de plus de 5 % : après un blocage, iperf3 rattrape en rafale. La pointe est affichée. Les deux bouts sont jugés : ce qui est émis à partir de 5 % au-dessus, ce qui est reçu à partir de 25 %, car la gigue du réseau regroupe les paquets. Après un blocage, la rafale peut n'apparaître que chez le récepteur.
- **Alerte 1 Gbit/s** : sur un Raspberry Pi ou un port à 1 Gbit/s ou moins, un débit inférieur à l'attendu peut venir de la machine de test. Aucun test ne dépasse 1 Gbit/s, et un lien 1 Gbit/s ne peut pas être validé à 100 % (environ 948 Mbit/s utiles au mieux en UDP).
- **Serveur occupé** : un serveur iperf3 accepte un test à la fois par port ; indiquez une plage de ports (`5200-5209`).
- **Une seule mesure** : refaites le test, à un autre moment et vers un autre serveur, avant de conclure.
