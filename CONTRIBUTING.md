# Contribuer a SpeedBox / Contributing to SpeedBox

Merci de votre interet pour SpeedBox ! Voici les guidelines pour contribuer.

*Thank you for your interest in SpeedBox! Here are the guidelines for contributing.*

---

## Comment contribuer / How to Contribute

1. **Fork** le depot sur GitHub
2. **Creer une branche** pour votre modification : `git checkout -b feature/ma-feature`
3. **Modifier** le code en respectant les conventions ci-dessous
4. **Tester** : lancer la suite de tests (voir Tests), puis vérifier sur un Raspberry Pi ou un système Debian équivalent
5. **Commit** avec un message clair et descriptif
6. **Push** votre branche : `git push origin feature/ma-feature`
7. **Ouvrir une Pull Request** avec une description de vos changements

---

## Conventions de code / Code Conventions

### Python

- Style **PEP 8**
- Pas de frameworks supplementaires — Flask + Flask-SocketIO uniquement
- Tous les appels `subprocess` utilisent des **listes** (pas `shell=True`)
- Valider les entrees utilisateur avec les fonctions de `core/validation.py`
- Suivre les processus avec `core.jobs.JobRegistry` (par `request.sid`)
- Nettoyer les processus dans des blocs `finally`
- Placer la logique testable dans le paquet concerné, pas dans `app.py` ni dans les handlers de `web/`
- Echapper toute donnee inseree en HTML avec `escapeHtml`
- Utiliser `except Exception` (pas de `bare except`)
- Les reponses API utilisent `{'success': True/False}` de maniere coherente
- Les messages serveur utilisent `message_key` pour l'i18n cote client

### JavaScript (templates)

- **Vanilla JS** uniquement — pas de jQuery, React, Vue, etc.
- Pas de build step — le code doit fonctionner directement dans le navigateur
- Utiliser `var` pour la compatibilite (pas de `let`/`const` dans les templates inline)
- Pour les strings utilisateur, toujours utiliser `t('key')` (jamais de texte en dur)
- Les handlers WebSocket doivent verifier `data.message_key` avant `data.message`

### CSS (style.css)

- Un seul fichier CSS, pas de preprocesseur
- Respecter la palette de couleurs existante (#0a0e17, #00d4ff, #131a2b)
- Minimum 44px de hauteur pour les elements interactifs (accessibilite tactile)
- Responsive : tester a 768px et 400px

### Internationalisation (i18n.js)

- **Toujours** ajouter les cles dans les deux langues (FR et EN)
- Nommer les cles par section : `nav.*`, `index.*`, `speedtest.*`, `diag.*`, `net.*`, `hist.*`, `srv.*`
- Utiliser `{variable}` pour l'interpolation dans les traductions
- Pour le HTML statique : `data-i18n="key"`
- Pour les placeholders : `data-i18n-placeholder="key"`
- Pour le JS dynamique : `t('key', {param: value})`

---

## Structure du projet / Project Structure

```
speedbox/
├── app.py                 # Assemblage et démarrage / assembly and start-up
├── boot_network.py        # Réseau lu sur la partition boot / network from the boot partition
├── core/                  # Validation, processus, secrets, chemins / shared basics
├── measure/               # iperf3, MTR, ping
├── storage/               # Résultats, listes de serveurs / results, server lists
├── netconfig/             # Interface filaire, VLAN / wired interface, VLANs
├── export/                # FTP/SFTP
├── quicktest/             # Séquence QuickTest
├── qualification/         # Campagnes de qualification / line qualification
├── web/                   # Pages, API REST, Socket.IO
├── defaults/              # Listes livrées / shipped lists
├── servers.json           # Figé (anciennes versions) / frozen, never edit
├── config/                # Configuration (secrets ignorés par Git)
├── results/               # Résultats (ignorés par Git)
├── static/                # CSS, i18n.js, bibliothèques incluses
├── templates/             # Pages Jinja2
├── tests/                 # pytest ; fixtures/ et js/dom_harness.js
├── image/                 # Scripts d'image DietPi
├── docs/                  # Documentation FR + EN
├── requirements.txt       # Dépendances
└── requirements-dev.txt   # Outils de test
```

Détail : [docs/fr/FILE_REFERENCE.md](docs/fr/FILE_REFERENCE.md) / [docs/en/FILE_REFERENCE.md](docs/en/FILE_REFERENCE.md).

Un nouveau paquet Python s'ajoute au `Dockerfile` par une ligne `COPY dossier/ dossier/` ; un module dans un paquet existant n'a rien à ajouter. Un test le vérifie. *A new Python package needs a `COPY folder/ folder/` line in the Dockerfile; a module in an existing package needs nothing. A test checks it.*

Dépendances / *Dependencies*: `core` → `measure` → `storage` → `quicktest`, `qualification` → `web` → `app.py` ; `netconfig` et `export` ne dépendent que de `core`.

---

## Tests

Les tests s'exécutent hors ligne : ni réseau, ni processus système réels pour l'application, ni écriture dans `/opt/speedbox`. *Tests run offline.*

```bash
python3 -m venv venv
venv/bin/pip install -r requirements-dev.txt

venv/bin/pytest            # suite complète / full suite
venv/bin/pytest --cov      # couverture / coverage
```

La CI (`.forgejo/workflows/tests.yml`) lance la suite et `python tools/ruff_baseline.py`, qui refuse toute nouvelle remarque ruff. La concordance avec `tc` sur de vrais iperf3 se vérifie avec `tools/netem-matrix/`. *CI runs the tests and refuses new ruff remarks; `tools/netem-matrix/` checks real iperf3 runs against `tc`.*

- **Node.js** est nécessaire pour les tests des scripts de pages (aucun paquet npm). Sans `node`, ils sont ignorés : vérifiez le résumé de pytest. *Node.js is required for the page script tests (no npm packages); without it they are skipped.*
- Écrivez le test avant la correction. *Write the test first.*
- Toute nouvelle sortie d'outil à analyser va dans `tests/fixtures/`, sans adresse ni nom privé. *No private addresses or names in fixtures.*
- Une dépendance ou un fichier tiers ajouté doit être reporté dans [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md). *Record new third-party components in the notices file.*

---

## Signaler un bug / Report a Bug

Ouvrir une **Issue** sur GitHub avec :
- Description du probleme
- Etapes pour reproduire
- Comportement attendu vs observe
- Version de l'OS et de Python
- Logs si disponibles (`journalctl -u speedbox`)

---

## Licence / License

En contribuant, vous acceptez que vos contributions soient sous licence **AGPL-3.0-only**, la meme licence que le projet.

*By contributing, you agree that your contributions will be licensed under **AGPL-3.0-only**, the same license as the project.*
