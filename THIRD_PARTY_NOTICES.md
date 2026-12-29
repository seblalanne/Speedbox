# Notices des composants tiers / Third-party notices

SpeedBox est distribué sous **AGPL-3.0-only** ([LICENSE](LICENSE)). Les composants ci-dessous gardent leur propre licence.

*SpeedBox is licensed under AGPL-3.0-only. The components below keep their own licences.*

## 1. Fichiers inclus dans le dépôt / Files vendored in the repository

| Composant / Component | Version | Fichier / File | Licence | Copyright |
|---|---|---|---|---|
| [Chart.js](https://www.chartjs.org) | 4.4.0 | `static/js/chart.umd.min.js` | MIT | (c) 2023 Chart.js Contributors |
| [@kurkle/color](https://github.com/kurkle/color) (inclus dans / bundled in Chart.js) | 0.3.2 | `static/js/chart.umd.min.js` | MIT | (c) 2023 Jukka Kurkela |
| [Socket.IO client](https://socket.io) | 4.7.5 | `static/js/socket.io.min.js` | MIT | (c) 2014-2024 Guillermo Rauch |

Le client Socket.IO intègre aussi d'autres modules du projet Socket.IO (dont engine.io-client) : leurs notices ne figurent pas dans le fichier distribué et n'ont pas été vérifiées.

*The Socket.IO bundle also contains other Socket.IO project modules (including engine.io-client); their notices are not in the distributed file and have not been verified.*

### Licence MIT (composants ci-dessus / components above)

```
Permission is hereby granted, free of charge, to any person obtaining a copy of this
software and associated documentation files (the "Software"), to deal in the Software
without restriction, including without limitation the rights to use, copy, modify, merge,
publish, distribute, sublicense, and/or sell copies of the Software, and to permit persons
to whom the Software is furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all copies or
substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR IMPLIED,
INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY, FITNESS FOR A PARTICULAR
PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE AUTHORS OR COPYRIGHT HOLDERS BE LIABLE
FOR ANY CLAIM, DAMAGES OR OTHER LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR
OTHERWISE, ARISING FROM, OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER
DEALINGS IN THE SOFTWARE.
```

## 2. Dépendances Python / Python dependencies

Elles ne sont pas dans le dépôt : `pip` les installe, et elles sont présentes dans les images Docker et SD. Licences lues dans les métadonnées d'un environnement installé depuis `requirements.txt`. Seules les dépendances directes sont figées ; les versions des autres peuvent varier d'une installation à l'autre. Le texte complet de chaque licence est dans le dossier `*.dist-info` du paquet installé.

*Not in the repository: installed by `pip` and shipped in the Docker and SD images. Licences read from the metadata of an environment installed from `requirements.txt`. Only direct dependencies are pinned. Full licence texts are in each installed `*.dist-info` folder.*

| Paquet / Package | Version | Licence | Copyright |
|---|---|---|---|
| Flask | 3.1.3 | BSD-3-Clause | 2010 Pallets |
| Flask-SocketIO | 5.6.1 | MIT | 2014 Miguel Grinberg |
| gevent | 25.9.1 | MIT | Denis Bilenko et contributeurs / and contributors |
| paramiko | 5.0.1 | LGPL-2.1 | Jeff Forcier et contributeurs / and contributors |
| requests | 2.33.1 | Apache-2.0 | 2019 Kenneth Reitz |
| cryptography | 51.0.1 | Apache-2.0 OR BSD-3-Clause | Individual contributors |
| Werkzeug | 3.1.9 | BSD-3-Clause | 2007 Pallets |
| Jinja2 | 3.1.6 | BSD-3-Clause | 2007 Pallets |
| MarkupSafe | 3.0.4 | BSD-3-Clause | 2010 Pallets |
| click | 8.5.1 | BSD-3-Clause | 2014 Pallets |
| itsdangerous | 2.2.0 | BSD-3-Clause | 2011 Pallets |
| blinker | 1.9.0 | MIT | 2010 Jason Kirtland |
| python-socketio | 5.20.0 | MIT | 2015 Miguel Grinberg |
| python-engineio | 4.15.3 | MIT | 2015 Miguel Grinberg |
| simple-websocket | 1.2.2 | MIT | 2021 Miguel Grinberg |
| wsproto | 1.3.2 | MIT | 2017 Benno Rice and contributors |
| h11 | 0.16.0 | MIT | 2016 Nathaniel J. Smith and contributors |
| bidict | 0.24.1 | MPL-2.0 | 2009-2026 Joshua Bronson |
| greenlet | 3.5.6 | MIT AND PSF-2.0 | Armin Rigo, Christian Tismer and contributors |
| zope.event | 6.2 | ZPL-2.1 | Zope Foundation and contributors |
| zope.interface | 8.7 | ZPL-2.1 | Zope Foundation and contributors |
| bcrypt | 5.1.0 | Apache-2.0 | The Python Cryptographic Authority |
| PyNaCl | 1.6.2 | Apache-2.0 | The PyNaCl developers |
| libsodium (inclus dans / bundled in PyNaCl) | — | ISC | 2013-2026 Frank Denis |
| invoke | 3.0.3 | BSD-2-Clause | 2020 Jeff Forcier |
| cffi | 2.1.1 | MIT-0 | Armin Rigo, Maciej Fijalkowski |
| pycparser | 3.12 | BSD-3-Clause | 2008-2027 Eli Bendersky |
| urllib3 | 2.8.1 | MIT | 2008-2020 Andrey Petrov and contributors |
| certifi | 2026.11.20 | MPL-2.0 | Kenneth Reitz |
| charset-normalizer | 3.5.3 | MIT | 2025 TAHRI Ahmed R. |
| idna | 3.22 | BSD-3-Clause | 2013-2026 Kim Davies and contributors |

Attribution reprise du fichier `NOTICE` de requests : *Requests, Copyright 2019 Kenneth Reitz.*

Les outils de développement (`requirements-dev.txt` : pytest, pytest-cov, ruff et leurs dépendances) ne sont pas redistribués avec SpeedBox.

*Development tools are not redistributed with SpeedBox.*

## 3. Paquets système des images / System packages in the images

Les images Docker et SD contiennent des paquets Debian ou DietPi (Python, iperf3, mtr, iputils-ping, traceroute, ethtool, dnsutils, iproute2, net-tools, procps, et pour l'image SD hostapd, dnsmasq, iptables, entre autres). Plusieurs sont sous GPL. La licence de chacun est dans `/usr/share/doc/<paquet>/copyright` à l'intérieur de l'image ; cette liste n'a pas été vérifiée paquet par paquet sur les images publiées.

*The Docker and SD images contain Debian or DietPi packages, several of them GPL-licensed. Each licence is in `/usr/share/doc/<package>/copyright` inside the image; they have not been checked against the published images.*

## 4. Service externe / External service

La liste des serveurs publics (`defaults/public_servers.json`, et l'ancienne copie `config/public_servers.json`) est extraite de <https://iperf.fr/iperf-servers.php>. Ses conditions de réutilisation n'ont pas été vérifiées. *The public server list is taken from iperf.fr; its reuse terms have not been verified.*
