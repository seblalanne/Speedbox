# SpeedBox Algorithms

## 1. MTR analysis (`measure/mtr_tools.py`)

Command: `mtr -j -z -e -b -c <cycles> -m <hops> <host>`. Timeout: 2 x cycles + 60 seconds.

Loss or high latency on an intermediate hop that disappears afterwards usually comes from the router's ICMP handling, not from the path. For each hop SpeedBox therefore keeps **the lowest value from that hop to the destination**.

```
retained_loss(i)    = min(loss(j)    for j >= i)
retained_latency(i) = min(latency(j) for j >= i, known latencies)
```

| Retained loss | Class |
|---|---|
| 0% | `good` |
| up to 5% | `warn` |
| above 5 and up to 20% | `degraded` |
| above 20% | `critical` |

A latency rise is flagged (from the second hop) when the retained latency exceeds the previous one by more than 20 ms, or by more than three times with a rise of at least 10 ms.

## 2. iperf3 test (`measure/iperf_tools.py`)

Directions are seen from the SpeedBox: **upload** = SpeedBox to server.

| Option | When |
|---|---|
| `-J --forceflush -t <duration>` | always (`--forceflush` for manual tests) |
| `-R` / `--bidir` | download / bidirectional |
| `-u -l 1200 --get-server-output` | UDP |
| `-b` | rate per stream; "Max" = 1 Gbit/s shared between streams (manual test) |
| `-P <n>` | several streams |

- **Cap**: requested rate x streams <= 1 Gbit/s per direction, otherwise refused.
- **Rates**: `upload_mbps` and `download_mbps` are received rates.
- **Inconclusive UDP**: emitted rate below 98% of the requested rate in any direction.
- **UDP loss**: datagrams emitted minus the last one seen by the receiver (`sum_received.packets`, checked against its intervals), plus the holes it counted. Never `sum.packets`, which is the count of the sender. In download, the intervals the server lists after the end of reception are removed (without them, pro rata of the durations). A rest of at most 2 datagrams or 1 ms of emission is not counted. Without the receiver report: unknown.
- **Older iperf3 server** (3.18 client, 3.12 server): the totals say 0 lost upwards and 0 datagrams sent downwards. The holes then come from the text report of the server, and what was sent from the sum of its intervals.
- **Limit, bottleneck with a deep queue** (download): when the requested rate is above what the link carries and its queue is long, datagrams still queued at the end are counted as lost (8.9% measured at 110% of a 10 Mbit/s link, none destroyed). They cannot be told from a cut at the end of the measure.
- **No made-up figure**: the text report of the server is only used when whole (every stream in every interval, no hole in time, totals that agree). Otherwise the counters of iperf3 are kept; when they contradict the bytes received (loss understated by more than 0.1% of the datagrams, or overstated by more than 1%), loss and jitter are unknown.
- **UDP overshoot** (QuickTest, line qualification): an interval of at least 0.5 s above 105% of the requested rate, and by more than 2 datagrams, makes the measure inconclusive. Both ends are judged: the sender at 105% (the SpeedBox upwards, the server downwards), the receiver at 125% (the other end); the server side comes from the `--get-server-output` report. Normal seconds were measured up to +1.5%; after a 3 s stall of the sender, 197 Mbit/s for 50 requested.
- **Out of order**: counted by the receiver (server for upload, SpeedBox for download).

## 3. Port ranges (`measure/iperf_ports.py`)

Ports of the range are tried in order, 10 at most. The next one is tried if the server is busy, or if the connection is refused and a range is declared. Any other error is returned as is. When no port is available, the message lists the ports tried.

## 4. QuickTest (`quicktest/sequence.py`)

On favourite servers (3 at most), seven steps per server, in this order:

| Step | Settings |
|---|---|
| MTR at rest (reference) | 60 cycles, 20 hops |
| UDP ↑ then UDP ↓ | target rate (1 to 1000 Mbit/s), 60 s, 1 stream, MTR alongside |
| TCP x1 ↑ then ↓ | target rate, 60 s |
| TCP x4 ↑ then ↓ | target rate / 4 per stream, 60 s |

↑: the SpeedBox sends; ↓: the server sends (`-R`). TCP streams are held by `-b` and `--fq-rate`, with blocks of at most 1/400 of a second.

**MTR under load** (`measure/loaded_mtr.py`, shared with line qualification): started with each UDP iperf3 run (`-c 59 -G 1`, about 60 s), it does not lengthen the measure. It is stopped with any run that gives no result (busy port, lost opening, unreachable server, stop), and only the one of the retained run is kept. If it is still running 10 s after the measure, it is stopped. Its failure does not invalidate the rate: the result holds `loaded_mtr.error`.

**Live view** (`measure/mtr_live.py`, `quicktest/mtr.py`): the QuickTest MTRs are read with `mtr --raw`, one line per probe; the table, the curve (one message per round of probes) and the final report come from the same reading, in the shape of `mtr -j` reports. This mode gives no AS numbers, nor the name of a hop that answers only once: `measure/hop_lookup.py` asks the DNS for them (`dig`, origin `asn.cymru.com`, as mtr does) as soon as an address shows up, without any extra probe. When several hosts answer for a hop the last address is kept, as mtr does. MPLS labels are not recorded. A probe still in flight is not counted lost while running. Line qualification reads its MTRs the same way (at most one message per second) and keeps the raw lines in the archive; its second-by-second rate comes from `iperf3 --json-stream`, whose output is rewritten as `-J` would print it before being saved.

**Comparison** (`quicktest/path_comparison.py`): each UDP result holds `loaded_mtr` and `path_comparison` (destination and hops, at rest, under ↑ and ↓ load, with loss and latency gaps; a silent hop has no latency). The destination gap is only computed when both traces end on the same host; otherwise the table says so. The UDP ↓ result holds the full comparison. Loss measured under load includes what the load itself causes.

An iperf3 step is tried up to 3 times, the MTR at rest once. 10-second pause between steps and before a retry. Stop ends the sequence; closing the browser does not. Result files end in `_stepN_up.json` or `_stepN_down.json`.

## 5. 1 Gbit/s warning (`measure/link_info.py`)

Raised when the machine is a Raspberry Pi (`/proc/device-tree/model`), or when the default route interface negotiated 1000 Mbit/s or less. An unknown speed raises nothing. It is displayed and stored with the results.

## 6. Network configuration (`netconfig/wired.py`, `web/network.py`)

The whole configuration is validated before writing (`core/validation.py`); a gateway outside the address's subnet is refused. `netconfig/interfaces_file.py` reads `/etc/network/interfaces` and the included files (`source`, `source-directory`), then rewrites only the IPv4 stanza of `eth0`, in the main file or in the single included file that defines it (DietPi's `interfaces.d/eth0.conf`; its copies are then `/etc/network/interfaces.eth0.conf.bak` and `.speedbox-orig`): address settings are replaced, other options and stanzas stay, and `allow-hotplug eth0` is added only when nothing already brings the interface up.

Nothing is written, and a message says so, when the change is not safe:

- the main file or an included one cannot be read, or an include uses shell syntax that is not followed;
- `eth0` is defined in an included file, or more than once;
- any line ends with `\`, comments included;
- a `mapping` targets `eth0`;
- a bridge or bond option names `eth0` or may take it (`bridge_ports all`, `regex`, a pattern);
- the existing stanza is not `iface eth0 inet static` or `dhcp`;
- `eth0` is absent from the files while `ifup` is missing or NetworkManager is running.

Otherwise, before the first change, the original is copied to `interfaces.speedbox-orig` (never overwritten afterwards); on every change the previous version is copied to `interfaces.bak`. The file is written atomically, then the settings are applied (`ifdown`/`ifup` for DHCP, `ip addr`/`ip route` and `/etc/resolv.conf` for static). After switching to DHCP, since `ifup` can succeed without a lease, an `eth0` left with no IPv4 address counts as a failure: the previous configuration is put back. Before moving from DHCP to a static address, `ifdown` stops the DHCP client, which would otherwise take over again when the lease is renewed.

If applying fails (for instance DHCP with no server), the interface is taken down (`ifdown --force`), the previous file is restored, then the interface is brought up with `ifup` if that file describes it. The addresses and default route read before the change are put back if missing. `ifup` is given 90 s; past that it is killed along with its child processes. The message announces the restoration only when the reload succeeded; otherwise it asks to restart the SpeedBox. `/etc/resolv.conf` is not restored directly. If the file cannot be restored, the message points to `interfaces.bak`.

## 7. Translations (`static/js/i18n.js`)

`t(key, params)` looks up the current language, then French, then returns the key. The language is kept in `localStorage`.
