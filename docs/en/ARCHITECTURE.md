# SpeedBox Architecture

## 1. Overview

```
Browser (framework-free JavaScript, Chart.js, Socket.IO client, i18n.js)
        |  HTTP (REST)  +  WebSocket (Socket.IO)
app.py  (Flask + Flask-SocketIO, gevent: assembly and start-up)
        |-- web/                                    pages, REST API, Socket.IO events
        |-- quicktest/, qualification/              QuickTest and qualification campaigns
        |-- storage/                                results, server lists
        |-- measure/                                iperf3, MTR, ping, machine limits
        |-- netconfig/, export/                     wired interface, VLANs; FTP/SFTP upload
        |-- core/                                   validation, processes, secret files, paths
boot_network.py  (before the network, without Flask or gevent) -> netconfig/, core/
System: iperf3, mtr, ping, traceroute, nslookup, ip, ethtool, ifup/ifdown
Files:  results/*.json, results/campaigns/, config/ (incl. servers.json)
```

No database and no build step. JavaScript libraries are vendored, so the interface works offline.

## 2. Principles

- `app.py` puts the application together and starts it; transport (routes, events) is in `web/`, testable logic in the other packages, mostly free of side effects.
- Dependencies go one way: `core` → `measure` → `storage` → `quicktest` and `qualification` → `web` → `app.py`; `netconfig` and `export` depend only on `core`.
- gevent's `monkey.patch_all()` is the first statement: a 60-second test does not block other connections.
- Translation happens in the browser (`static/js/i18n.js`); the server sends keys (`message_key`).
- Each page keeps its JavaScript in its template; shared functions are in `base.html`.

## 3. Speed test flow

1. The browser emits `start_iperf3`.
2. Values are validated (host, port or range, duration, streams, rate); a total above 1 Gbit/s is refused.
3. The throughput lock is taken: one test (manual or QuickTest) at a time.
4. iperf3 runs with a list of arguments; if the port is busy, the next one of the range is tried.
5. The JSON report is analysed and saved, then the intervals are replayed to the browser.
6. `iperf3_complete` is emitted. In every case the process is terminated and the lock released.

**Qualification.** The `qualification/` package registers its routes as a Blueprint and runs one campaign at a time in a background task, under the same throughput lock; progress is broadcast as `qualification_state`. `campaign.json` is replaced atomically; at service start-up, a campaign still marked running becomes interrupted and is not restarted.

## 4. Processes

`core.jobs.JobRegistry` ties each test to its browser session (`request.sid`). A stop request terminates the process (`terminate`, then `kill` after 3 seconds); so does a disconnection, except for the QuickTest. It goes on without a browser: `quicktest/broadcast.py` sends its progress to every page and replays it to one that connects (`quicktest_sync`), from which it can also be stopped. Only the Stop button discards the result of a manual test. A test launched while the previous, stopped one is still ending waits for it (10 s at most) instead of being refused. At most eight diagnostics (ping, MTR, traceroute, DNS) run at once, all pages together.

## 5. Data

One JSON file per result, dated in UTC. The history returns the 200 most recent, sorted by date; the raw iperf3 report is only served for a single result. Older results are read with the current MTR rule without being modified. An unchanged file is only read once; the test name is cut to 80 characters in the file name, not in the result.

## 6. Security

- **No authentication**, by design. See [Security and limitations](INSTALLATION.md#security-and-limitations).
- Write requests and Socket.IO connections from another origin are refused. Against DNS rebinding, a name that could be registered on the Internet may neither write nor read data (`web/host_guard.py`; only the pages and static files are served).
- Every value reaching a command or a system file goes through `core/validation.py`; no call uses `shell=True`; displayed data is escaped.
- The FTP password is encrypted at rest (Fernet, local key) and never sent back to the browser. The key is on the same machine: this does not protect against root access.
- FTP is cleartext; FTPS certificates and SFTP host keys are not verified.
- An HTTP request above 256 KiB is refused (413), and so is a Socket.IO message above 64 KiB.
- The service runs as root (network configuration, reboot).
