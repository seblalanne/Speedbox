# SpeedBox File Reference

Role of each file, routes and events. See also [Architecture](ARCHITECTURE.md) and [Algorithms](ALGORITHMS.md).

## Repository root

| File | Role |
|---|---|
| `app.py` | Puts the Flask and Socket.IO application together, and starts it |
| `boot_network.py` | `eth0` settings read from the boot partition before the network starts (`speedbox-netfile.service`), without Flask or gevent |

## `core/` package

| File | Role |
|---|---|
| `validation.py` | Validation of every value that reaches a command line or a system file (host, ports and ranges, bit rate, interface, VLAN, addresses) |
| `private_files.py` | Secret files: replaced in one step, readable by their owner only |
| `jobs.py` | Running tests per browser session, process termination |
| `settings.py` | Where the box keeps its files |

## `measure/` package

| File | Role |
|---|---|
| `iperf_tools.py` | iperf3 commands, 1 Gbit/s cap, JSON report analysis, inconclusive UDP runs |
| `iperf_ports.py` | Tries the next port when one is busy or refuses the connection |
| `iperf_stream.py`, `iperf_shape.py` | iperf3 `--json-stream` output; report reduced to values of the expected type |
| `server_text.py` | Reading of the text report of the iperf3 server, only when it is whole |
| `server_report.py` | Server-side UDP intervals |
| `mtr_tools.py` | MTR command, report parsing, loss and latency classification |
| `mtr_live.py` | `mtr --raw` read probe by probe |
| `mtr_follow.py` | MTR read line by line while it runs |
| `loaded_mtr.py` | MTR run alongside a load, never left running after it (QuickTest, qualification) |
| `hop_lookup.py` | Name and AS number of the addresses of a path |
| `ping_tools.py` | Parses the `ping` summary |
| `link_info.py` | Detects machines that cannot qualify a 1 Gbit/s link |

## `storage/` package

| File | Role |
|---|---|
| `results_store.py` | Writing and reading result files |
| `server_store.py` | Saved servers: reading, takeover of the earlier list, writing |
| `public_servers.py` | Public server list: download, port ranges |

## `netconfig/` package

| File | Role |
|---|---|
| `interfaces_file.py` | Reading and rewriting the `eth0` stanza of `/etc/network/interfaces` and included files; refuses when the change is not safe |
| `wired.py` | Wired address: read, applied, put back when that fails |
| `vlan.py`, `vlan_store.py` | VLANs of the wired interface, kept to be made again at start-up |
| `readings.py`, `ip_command.py` | State of the interfaces; the `ip` command |

## `export/` package

| File | Role |
|---|---|
| `ftp_credentials.py` | Stored FTP password: never sent back to the browser |
| `transfer.py` | FTP and SFTP connections, destination folder |

## `quicktest/` package

| File | Role |
|---|---|
| `sequence.py` | QuickTest sequence |
| `mtr.py` | QuickTest MTRs, followed live |
| `broadcast.py` | Running QuickTest: sent to every page and replayed on reconnection |
| `path_comparison.py` | Path at rest and under load, hop by hop |

## `qualification/` package

| File | Role |
|---|---|
| `routes.py`, `guards.py` | Page and API; actions refused or to be confirmed during a campaign |
| `runner.py`, `session.py`, `line_run.py` | Life of a campaign, a position, a line |
| `preflight.py`, `measures.py` | Checks, measurement commands |
| `opening.py` | Test lost while opening: what may be run again, and how often |
| `retarget.py` | Server aimed at by each line, and replacement of one that does not answer |
| `plan.py`, `model.py`, `context.py` | Matrix and steps, campaign state, questionnaire |
| `targets.py`, `targets_default.json` | Test server list, replaceable by `config/qualification_targets.json` |
| `store.py`, `sheet.py`, `archive.py`, `progress.py` | Files, context sheet, ZIP, progress |

## `web/` package

| File | Role |
|---|---|
| `runtime.py` | Shared state of the running tests: Socket.IO, registry, throughput lock |
| `security.py`, `host_guard.py` | Refuses other origins, public names and framing |
| `http.py` | JSON body and refusals shared by the routes |
| `pages.py`, `system.py` | Pages, captive portal, status and reboot |
| `network.py`, `diagnostics.py` | Network configuration; ping, traceroute, MTR, DNS |
| `iperf3.py`, `quicktest.py` | Manual iperf3 test, QuickTest |
| `servers.py`, `history.py`, `ftp.py` | Saved and public servers, history, FTP/SFTP upload |

## HTTP routes

| Route | Method | Role |
|---|---|---|
| `/`, `/speedtest`, `/network`, `/diagnostic`, `/history` | GET | Pages |
| `/api/status` | GET | Interfaces, gateway, DNS, host name, uptime |
| `/api/link-alert` | GET | 1 Gbit/s warning for this machine, or `null` |
| `/api/public-servers` | GET | Cached public server list |
| `/api/public-servers/update` | POST | Refresh the list from iperf.fr |
| `/api/reboot` | POST | Restart the service or the system |
| `/api/network/config` | GET | Current `eth0` configuration |
| `/api/network/apply` | POST | Apply DHCP or a static address |
| `/api/network/vlan`, `/api/network/vlan/delete` | POST | Create, delete a VLAN |
| `/api/ping`, `/api/traceroute`, `/api/dns` | POST | Request/response tools |
| `/api/history` | GET | The 200 most recent results, without the raw iperf3 report |
| `/api/history/<file>` | GET | One full result |
| `/api/history/clear` | POST | Delete all results |
| `/api/servers` | GET, POST | Saved iperf3 servers |
| `/api/servers/<index>` | DELETE | Delete a server |
| `/api/servers/<index>/favorite` | POST | Toggle favourite |
| `/api/ftp/config` | GET, POST | FTP/SFTP configuration (password never returned) |
| `/api/ftp/test`, `/api/ftp/send` | POST | Test the connection, send results |
| `/qualification` | GET | Line qualification page |
| `/api/qualification` | GET, POST | List, create campaigns |
| `/api/qualification/targets` | GET | Proposed servers and machine alerts |
| `/api/qualification/<id>` | GET, DELETE | Read, delete a campaign |
| `/api/qualification/<id>/start`, `/stop` | POST | Start a position, stop |
| `/api/qualification/<id>/archive` | GET | ZIP archive |
| `/generate_204`, `/hotspot-detect.html`, etc. | GET | Captive portal |

## Socket.IO events

| From the browser | Server replies |
|---|---|
| `start_iperf3`, `stop_iperf3` | `iperf3_started`, `iperf3_port_retry`, `iperf3_interval`, `iperf3_complete`, `iperf3_stopped`, `iperf3_error` |
| `run_ping` | `ping_output`, `ping_complete`, `diag_error` |
| `run_mtr` | `mtr_started`, `mtr_progress`, `mtr_result`, `diag_error` |
| `run_dns` | `dns_result`, `diag_error` |
| `stop_diagnostic` | `diag_stopped` |
| `start_quicktest`, `stop_quicktest` | `quicktest_started`, `quicktest_step`, `quicktest_countdown`, `quicktest_port_retry`, `quicktest_interval`, `quicktest_mtr`, `quicktest_complete`, `quicktest_stopped`, `quicktest_error` |
| (broadcast by the server) | `qualification_state` |

## Interface

| File | Role |
|---|---|
| `templates/base.html` | Shared layout, navigation, shared JavaScript (escaping, toasts, dialogs) |
| `templates/index.html` | Home, status, reboot |
| `templates/speedtest.html` | Speed test and servers |
| `templates/_quicktest.html` | QuickTest dialog, included by pages |
| `templates/_path_comparison.html` | Table of that comparison (report and history) |
| `templates/network.html` | Network configuration, VLAN, FTP/SFTP |
| `templates/diagnostic.html` | Ping, MTR, DNS |
| `templates/history.html`, `templates/_history_quicktest.html` | History |
| `templates/_mtr_legend.html` | MTR legend |
| `templates/qualification.html`, `templates/_qualif_*.html` | Qualification page |
| `static/js/i18n_qualification.js` | FR/EN translations of the qualification mode |
| `static/js/i18n.js` | FR/EN translations |
| `static/js/chart.umd.min.js`, `static/js/socket.io.min.js` | Vendored libraries ([notices](../../THIRD_PARTY_NOTICES.md)) |
| `static/css/style.css` | Dark theme; three-column QuickTest on large screens |

## Data and configuration

| Path | Role | Tracked by Git |
|---|---|---|
| `config/servers.json` | Saved servers: `name`, `host`, `port`, `port_end` (optional), `favorite` | No (edited by the interface) |
| `defaults/servers.json`, `defaults/public_servers.json` | Shipped lists | Yes |
| `servers.json`, `config/public_servers.json` | Files of earlier versions, read only. Never change them: `git pull` would fail on existing installations | Yes (frozen) |
| `config/public_servers.cache.json` | Downloaded public server list | No |
| `config/.secret_key`, `config/.fernet_key` | Keys generated on first start, `chmod 600` | No |
| `config/ftp_config.json` | FTP settings, encrypted password (`password_enc`) | No |
| `results/*.json` | One file per test: `{name_}{type}_{YYYYMMDD_HHMMSSZ}.json` (UTC) | No |
| `results/campaigns/<id>/` | One campaign: `campaign.json` and raw outputs in `raw/` | No |

## Deployment and tooling

| File | Role |
|---|---|
| `install.sh`, `speedbox.service` | Debian/DietPi installation, systemd service |
| `image/` | DietPi automatic install scripts with WiFi access point ([details, in French](../../image/README-IMAGE.md)) |
| `Dockerfile`, `docker-compose.yml`, `README.docker.md` | Docker image |
| `.github/workflows/docker-publish.yml` | `amd64` and `arm64` build, published to `ghcr.io/seblalanne/speedbox` and `seblalanne/speedbox` (Docker Hub), on `main` and `v*.*.*` tags |
| `requirements.txt`, `requirements-dev.txt`, `pyproject.toml` | Dependencies, test tools, pytest and coverage settings |
| `tests/` | Offline tests; `tests/fixtures/` holds iperf3 and mtr outputs, `tests/js/` the fake DOM for page scripts |
