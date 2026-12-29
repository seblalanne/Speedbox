# Guide de personnalisation de SpeedBox

Ce document explique comment personnaliser SpeedBox : ajouter des langues, modifier le theme, ajouter des outils, changer l'interface reseau, desactiver des fonctionnalites, et executer sans root.

---

## 1. Ajouter une langue

SpeedBox utilise un systeme i18n cote client base sur un dictionnaire JavaScript. Ajouter une langue ne necessite aucune recompilation ni outil externe.

### Etape 1 : Ajouter le dictionnaire

Ouvrir `static/js/i18n.js` et ajouter un nouveau bloc dans l'objet `TRANSLATIONS`. Exemple pour l'allemand :

```javascript
const TRANSLATIONS = {
    fr: {
        'nav.home': 'Accueil',
        'nav.speedtest': 'Test de debit',
        // ...
    },
    en: {
        'nav.home': 'Home',
        'nav.speedtest': 'Speed Test',
        // ...
    },
    de: {
        'nav.home': 'Startseite',
        'nav.speedtest': 'Geschwindigkeitstest',
        'nav.diagnostic': 'Diagnose',
        'nav.network': 'Netzwerk',
        'nav.history': 'Verlauf',
        // ... toutes les ~250 cles doivent etre traduites
    }
};
```

**Important** : Toutes les cles presentes dans le bloc `fr` doivent etre reproduites dans le nouveau bloc. Les cles sont organisees par categorie :

| Prefixe | Section |
|---------|---------|
| `nav.*` | Barre de navigation |
| `index.*` | Page d'accueil / dashboard |
| `speedtest.*` | Page de test de debit |
| `qt.*` | QuickTest (modal et resultats) |
| `diag.*` | Page de diagnostic |
| `net.*` | Page reseau |
| `hist.*` | Page d'historique |
| `srv.*` | Gestion des serveurs |

### Etape 2 : Modifier toggleLang()

La fonction `toggleLang()` doit cycler entre toutes les langues disponibles :

```javascript
// Avant (2 langues)
function toggleLang() {
    setLang(getLang() === 'fr' ? 'en' : 'fr');
}

// Apres (3 langues)
function toggleLang() {
    const langs = ['fr', 'en', 'de'];
    const current = getLang();
    const index = langs.indexOf(current);
    const next = langs[(index + 1) % langs.length];
    setLang(next);
}
```

### Etape 3 : Mettre a jour getLocale()

Ajouter la nouvelle locale pour le formatage des dates et nombres :

```javascript
// Avant
function getLocale() {
    return getLang() === 'fr' ? 'fr-FR' : 'en-GB';
}

// Apres
function getLocale() {
    const locales = {
        'fr': 'fr-FR',
        'en': 'en-GB',
        'de': 'de-DE'
    };
    return locales[getLang()] || 'fr-FR';
}
```

### Etape 4 : Mettre a jour les boutons de langue

Dans `base.html`, le bouton de changement de langue affiche la prochaine langue. Adapter le texte affiche dans `applyTranslations()` ou dans le template si necessaire.

### Verification

1. Recharger la page dans le navigateur
2. Cliquer sur le bouton de langue pour cycler jusqu'a la nouvelle langue
3. Verifier que toutes les pages sont traduites
4. Les cles manquantes s'affichent en francais (fallback) ou comme cle brute

---

## 2. Changer le theme

Le theme de SpeedBox est defini dans `static/css/style.css`. Le theme par defaut est sombre avec un accent bleu cyan.

### Palette de couleurs actuelle

```css
/* Arriere-plans */
body             { background: #0a0e17; }  /* Fond principal, tres sombre */
.card, .navbar   { background: #131a2b; }  /* Cartes et barre de navigation */

/* Accent */
a, .active       { color: #00d4ff; }       /* Bleu cyan */
.btn-primary     { background: #00d4ff; }

/* Texte */
.text-primary    { color: #e0e0e0; }       /* Texte principal, gris clair */
.text-secondary  { color: #8899aa; }       /* Texte secondaire */
.label           { color: #77aacc; }       /* Labels de formulaire */

/* Semantique */
.success         { color: #00ff88; }       /* Vert */
.error           { color: #ff4466; }       /* Rouge */
.warning         { color: #ffdd57; }       /* Jaune */
```

### Creer un theme clair

Pour passer a un theme clair, inverser les couleurs de fond et de texte :

```css
/* Theme clair - remplacements principaux */
body {
    background: #f5f7fa;
    color: #1a1a2e;
}

.card, .navbar {
    background: #ffffff;
    border-color: #e0e0e0;
    box-shadow: 0 2px 8px rgba(0, 0, 0, 0.08);
}

/* Adapter l'accent pour un fond clair */
a, .active {
    color: #0095cc;  /* Version plus sombre du cyan */
}

/* Texte */
.text-primary { color: #1a1a2e; }
.text-secondary { color: #666680; }
.label { color: #336688; }

/* Terminal : conserver un fond sombre */
.terminal {
    background: #1e1e2e;
    color: #e0e0e0;
}
```

### Modifier la carte hero

La carte hero de la page d'accueil utilise un gradient :

```css
.hero-card {
    background: linear-gradient(135deg, #0a1628 0%, #1a2a4a 50%, #0a1628 100%);
    border: 1px solid #00d4ff33;
}
```

Pour un theme clair :

```css
.hero-card {
    background: linear-gradient(135deg, #e8f4fd 0%, #d0e8f7 50%, #e8f4fd 100%);
    border: 1px solid #0095cc33;
}
```

### Couleurs des toasts

Les toasts de notification ont leurs propres couleurs :

```css
.toast.success { background: #0a2a1a; border-left: 4px solid #00ff88; }
.toast.error   { background: #2a0a1a; border-left: 4px solid #ff4466; }
.toast.info    { background: #0a1a2a; border-left: 4px solid #00d4ff; }
```

Pour un theme clair :

```css
.toast.success { background: #e8f8ef; border-left: 4px solid #00cc66; }
.toast.error   { background: #fde8ec; border-left: 4px solid #cc3355; }
.toast.info    { background: #e8f0f8; border-left: 4px solid #0095cc; }
```

### Conseils

- Modifier un fichier CSS a la fois et recharger le navigateur pour voir les changements
- Utiliser les DevTools du navigateur (F12) pour tester les couleurs en direct
- Les graphiques Chart.js utilisent des couleurs definies dans le JavaScript des templates — les modifier dans les scripts des templates concernes

---

## 3. Ajouter un outil de diagnostic

Exemple avec `whois`.

### Backend (`web/diagnostics.py`)

```python
@on_diagnostic('whois')                        # evenement `run_whois`
def handle_whois(data):
    host = parse_host(data.get('host', ''))   # core/validation.py : jamais d'entree brute
    if not host:
        diag_error('whois', message_key='srv.invalid_target')
        return
    try:
        result = subprocess.run(['whois', host], capture_output=True, text=True, timeout=30)
        emit('whois_result', {'output': result.stdout})
    except Exception as e:
        diag_error('whois', message=str(e))
```

`on_diagnostic` verifie que les donnees sont un objet et reserve une des places de diagnostic. Pour un outil long et arretable, suivre `handle_ping` et `stream_ping` : `jobs.add`, `job.attach(process)`, puis `stop_process` et `jobs.remove` dans `finally`, et ajouter son nom a `DIAGNOSTIC_TOOLS` (`web/runtime.py`).

Dans un autre module de `web/`, declarer un evenement avec `on_object_event(event, refuse)` (`web/runtime.py`) et une route avec le `blueprint` du module. Un nouveau blueprint s'ajoute a la boucle d'enregistrement de `app.py`, et un nouveau module a ses imports. Une page qui doit rester lisible par un nom public s'ajoute a `OPEN_ENDPOINTS` (`web/security.py`).

### Frontend et traductions

Ajouter une section dans `templates/diagnostic.html` sur le modele DNS. Echapper toute donnee inseree en HTML avec `escapeHtml`. Ajouter les cles dans les deux langues de `static/js/i18n.js`. Ajouter les tests dans `tests/` (voir [CONTRIBUTING](../../CONTRIBUTING.md)).

---

## 4. Changer l'interface reseau par defaut

L'affichage d'etat suit la variable d'environnement `ETH_INTERFACE`, sinon `eth0` si elle existe, sinon l'interface de la route par defaut.

```ini
# sudo systemctl edit speedbox
[Service]
Environment=ETH_INTERFACE=end0
```

La **configuration** reseau (page Reseau) reste liee a `eth0` : `parse_eth0_config()` et `write_eth0_config()` dans `netconfig/wired.py`, `api_network_apply()` dans `web/network.py`. `wlan0` est egalement fixe.

---

## 5. Desactiver des fonctionnalites

Supprimer les routes ou handlers dans `web/`, puis les sections des templates :

| Fonction | Routes et handlers | Templates |
|---|---|---|
| FTP/SFTP | `web/ftp.py` : routes `/api/ftp/*` | `network.html` |
| Configuration reseau | `web/network.py` : `/api/network/apply`, `/api/network/vlan*` | `network.html` |
| QuickTest | `web/quicktest.py` : `start_quicktest`, `stop_quicktest` | `_quicktest.html` et les pages qui l'incluent |
| Redemarrage | `web/system.py` : `/api/reboot` | `index.html` |

Desactiver la configuration reseau et le redemarrage est conseille si des personnes non fiables peuvent atteindre la SpeedBox.

---

## 6. Executer sans les droits root

SpeedBox s'execute par defaut en tant que root car plusieurs commandes systeme l'exigent. Il est possible de le configurer pour utiliser un utilisateur dedie avec des droits sudo cibles.

### Commandes necessitant root

| Commande | Usage | Necessaire ? |
|----------|-------|-------------|
| `ip addr show` | Lire la configuration IP | Non (lisible par tous) |
| `ip addr add/del` | Modifier la configuration IP | Oui |
| `ip addr flush` | Vider la configuration IP | Oui |
| `ip link set` | Activer/desactiver une interface | Oui |
| `ip route` | Modifier les routes | Oui |
| `ethtool` | Lire la vitesse de liaison | Oui |
| `ifup` / `ifdown` | Activer/desactiver une interface | Oui |
| `reboot` | Redemarrer le systeme | Oui |

> **Note** : `iperf3`, `mtr`, `ping`, `traceroute`, `nslookup` n'ont pas besoin de root.

### Etape 1 : Creer un utilisateur dedie

```bash
sudo useradd -r -s /bin/false -d /opt/speedbox speedbox
sudo chown -R speedbox:speedbox /opt/speedbox
```

### Etape 2 : Configurer sudo

Creer un fichier sudoers dedie :

```bash
sudo visudo -f /etc/sudoers.d/speedbox
```

Contenu :

```
speedbox ALL=(ALL) NOPASSWD: /sbin/ip
speedbox ALL=(ALL) NOPASSWD: /usr/sbin/ethtool
speedbox ALL=(ALL) NOPASSWD: /sbin/ifup
speedbox ALL=(ALL) NOPASSWD: /sbin/ifdown
speedbox ALL=(ALL) NOPASSWD: /sbin/reboot
```

> **Note** : Les chemins des commandes peuvent varier selon la distribution. Utiliser `which ip`, `which ethtool`, etc. pour verifier.

### Etape 3 : Modifier les appels subprocess

Les commandes sont lancees par `netconfig/ip_command.py` (`run_ip`, toutes les commandes `ip` de modification), `netconfig/wired.py` (`ifup`, `ifdown`) et `netconfig/readings.py` (`ethtool`) ; `web/system.py` appelle deja `sudo`. Pour chaque commande necessitant root, ajouter `'sudo'` en debut de liste :

```python
# Avant
subprocess.run(['ip', *arguments], ...)          # run_ip
subprocess.run(['ifdown', '--force', interface], ...)

# Apres
subprocess.run(['sudo', 'ip', *arguments], ...)
subprocess.run(['sudo', 'ifdown', '--force', interface], ...)
```

Pour faciliter la maintenance, creer une fonction utilitaire :

```python
def run_privileged(cmd, **kwargs):
    """Execute une commande avec sudo si necessaire."""
    return subprocess.run(['sudo'] + cmd, **kwargs)
```

### Etape 4 : Modifier le service systemd

Dans `speedbox.service`, changer l'utilisateur :

```ini
[Service]
User=speedbox
Group=speedbox
```

### Etape 5 : Gerer les permissions des fichiers

L'utilisateur `speedbox` doit pouvoir ecrire dans les repertoires de donnees :

```bash
sudo chown -R speedbox:speedbox /opt/speedbox/config
sudo chown -R speedbox:speedbox /opt/speedbox/results
sudo chmod 700 /opt/speedbox/config
sudo chmod 700 /opt/speedbox/results
```

### Etape 6 : Redemarrer le service

```bash
sudo systemctl daemon-reload
sudo systemctl restart speedbox
```

### Verification

```bash
# Verifier que le service tourne sous l'utilisateur speedbox
ps aux | grep app.py

# Verifier les permissions
ls -la /opt/speedbox/config/
ls -la /opt/speedbox/results/
```

### Compromis

Executer sans root :
- **Avantage** : meilleure securite, principe du moindre privilege
- **Inconvenient** : configuration supplementaire, risque de permissions manquantes
- **Recommandation** : utiliser le mode root pour une installation personnelle sur un reseau de confiance, le mode utilisateur dedie pour un deploiement accessible depuis un reseau etendu
