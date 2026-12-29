# Matrice réseau iperf3

Vérifie que les chiffres affichés par SpeedBox concordent avec ce que le réseau a
réellement perdu. Chaque essai monte un client et un serveur iperf3 (3.12, 3.16, 3.18)
dans deux conteneurs, dégrade le lien avec `netem`, construit la commande et lit le
résultat avec le code de l'application (`iperf_tools`, `iperf_stream`), puis compare
les pertes annoncées au compteur d'abandons de `tc`.

## Prérequis

- Linux avec Docker, le module `sch_netem`, et le droit de lancer des conteneurs
  `--cap-add NET_ADMIN` (le réseau de l'hôte n'est pas modifié).
- Python 3.11 ou plus récent sur l'hôte, sans dépendance.
- Environ 500 Mo pour les trois images, construites au premier lancement.

## Lancer

```bash
python3 tools/netem-matrix/matrix.py                  # rapide, environ 4 minutes
python3 tools/netem-matrix/matrix.py --full           # complet : avant une version
python3 tools/netem-matrix/matrix.py --scenario reorder --scenario P4_cut_end
```

`--jobs N` (4 par défaut) règle le nombre de paires simultanées, `--output DIR` le
dossier des sorties brutes et de `matrix.json`, `--rebuild` reconstruit les images.

Code de sortie : `0` tout est dans les seuils, `1` au moins un essai en échec, `2` le
banc n'a pas pu fonctionner (Docker, construction d'image, `netem`).

Le test n'a de sens que sur une machine peu chargée : un processeur saturé fait perdre
des datagrammes hors de `netem`, ce qui apparaît comme un écart.

## Ce qui est joué

| | rapide | complet |
|---|---|---|
| Paires client>serveur | 3.18>3.12, 3.12>3.18, 3.16>3.16, 3.18>3.18 | les 9 |
| Sain, pertes 1 %, coupure milieu, coupure fin, délai 300 ms, réordonnancement | oui | oui |
| 4 flux (`-P 4`) | pertes | tous les cas, plus serveur `-J` |
| Deux sens à la fois | pertes | sain, pertes, délai, coupure fin, en 1 et 4 flux |
| Ouverture UDP perdue (qualification) | levée, montant | levée et définitive, deux sens |

Un flux, client 3.18 : le QuickTest lit `--json-stream`, comme dans l'application.

## Seuils (`verdict.py`)

- Écart entre pertes de l'application et de `tc`, par sens : 0,2 % des datagrammes émis
  (0,5 % sous réordonnancement), jamais moins de 5 datagrammes.
- Datagrammes émis : au moins 90 % de l'attendu.
- Une perte inconnue, une erreur, un dépassement de débit signalé à tort, ou une
  dégradation que `tc` n'a pas appliquée : échec.
- Ouverture définitivement perdue : palier « non mesuré », tous les chiffres inconnus.
- Une erreur d'ouverture propre à iperf3 est rejouée deux fois (`attempts` dans
  `matrix.json`).

## Limites

- UDP seulement : `tc` ne permet pas de comparer les débits TCP au datagramme près.
- Pas de goulot à file profonde : en descendant, les datagrammes encore en file à la fin
  du test sont comptés perdus (limite connue de l'application).
- Conteneurs sur un même hôte : ni Raspberry Pi, ni carte réseau réelle.

## Nettoyage

Les conteneurs et le réseau portent le préfixe `sbx-netem-<identifiant>` et sont
supprimés par leur nom exact à la fin, y compris sur Ctrl+C ou `SIGTERM`. Après un
`kill -9`, les conteneurs s'arrêtent seuls au bout d'une heure ; il reste le réseau :

```bash
docker network ls --filter label=sbx-netem
docker network rm <nom>
```

Les images restent en cache : `docker image rm sbx-netem:v312 sbx-netem:v316 sbx-netem:v318`.

L'outil n'entre pas dans l'image Docker de SpeedBox.
