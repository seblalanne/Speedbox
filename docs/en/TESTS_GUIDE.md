# Understanding SpeedBox tests

*Audience: anyone running a test with SpeedBox, network specialist or not.*

SpeedBox measures; interpreting is up to you. The application does not diagnose faults and does not certify a link. The values in this guide are **indicative rules of thumb**, not a standard: what is acceptable depends on the use and the type of link. Technical details are in [Algorithms](ALGORITHMS.md).

## Before you start

- **Plug in with Ethernet.** WiFi adds its own loss and variation.
- **Stop other traffic** on the link (downloads, backups), it distorts the measurement.
- **A throughput test fills the link** and uses data: at 100 Mbit/s, about 750 MB per minute and per direction.
- **Only test against a server you are allowed to use.** Public servers are shared: avoid high rates and repeated tests, especially in UDP.
- **Check the port speed** (home page): a damaged cable or port can drop it to 100 Mbit/s.
- Pick a server **faster than your link**. Some public servers accept TCP only; your firewall must let the chosen port through, in TCP and UDP.
- A result describes the **whole path** to the server, server included, not only your access line. When in doubt, compare with a second server.

Directions are seen from the SpeedBox: **upload** = it sends, **download** = it receives.

## Which test for which question?

| Question | Test | Menu |
|---|---|---|
| Does the target answer, and how fast? | Ping | Diagnostic |
| Where on the path does loss or delay appear? | MTR | Diagnostic |
| Does the name resolve to an address? | DNS | Diagnostic |
| What throughput does an application really get? | iperf3 TCP | SpeedTest |
| Can the link carry a given rate without losing packets? | iperf3 UDP | SpeedTest |

Suggested order when something is wrong: ping, then DNS, then MTR, then throughput.

## Ping

Ping sends small messages and waits for the answers (4 by default, 50 at most).

- **Loss**: share of messages left unanswered.
- **rtt min / avg / max**: shortest, average and longest round-trip time, in milliseconds.
- **mdev**: typical deviation from the average. The larger it is, the more irregular the delay.

Rules of thumb: about 1 ms on a wired local network; a few tens of milliseconds to a nearby Internet server; 100 ms or more between continents is normal, because distance matters.

With 4 messages, a single loss is 25%: use 50 messages to judge loss. No answer at all does not prove the target is down: many devices ignore ping.

## DNS

DNS turns a name (`example.com`) into an IP address. SpeedBox shows the raw `nslookup` answer, and you can choose which DNS server to query.

- **An address is shown**: resolution works.
- **`NXDOMAIN`**: this name does not exist for that DNS server (check the spelling first).
- **Timeout or `SERVFAIL`**: the DNS server does not answer or cannot resolve.

If another DNS server answers correctly, the problem is probably the first one. This test does not measure response time and is not saved in the history.

## MTR

MTR lists the routers crossed (the "hops") and probes them repeatedly: 10 cycles by default, 100 at most.

| Column | Meaning |
|---|---|
| Loss% | Probes this hop did not answer |
| ASN | Number of the network the hop belongs to: shows where you change operator |
| Avg / Best / Wrst | Average, best and worst round-trip time |
| StDev | Irregularity of the delay |

**The key rule: check whether the problem carries on to the destination.** A router may answer probes rarely or slowly while forwarding traffic perfectly. SpeedBox accounts for this: colours and markers only flag what persists up to the last hop.

- **Retained loss**: yellow `(!)` up to 5%, orange `(!!)` up to 20%, red `(!!!)` above.
- **▲**: latency rise that holds (more than 20 ms, or more than three times with a rise of at least 10 ms).

These colours draw attention, they do not name a culprit. MTR only sees the forward path, and answers may come back another way. With 10 cycles, one lost probe is 10%: use 100 cycles (the maximum) and run it again before concluding; a very small loss rate remains hard to establish.

It is normal for a hop to answer faster than an earlier one. Some equipment (switches, transparent links) does not appear in the list at all: loss born there shows from the first visible hops after it.

### Idle, then under load

A delay that is fine on an idle link may soar when the link is full, because of oversized queues ("bufferbloat"). To see it, start a throughput test, then a ping or MTR **in a second tab**, and compare with the idle measurement.

## Throughput with iperf3

iperf3 exchanges data with an iperf3 server and measures what arrives. The "Upload" and "Download" values are the **received** rates, without network headers: they are always a little below the rate written on your contract or port.

Manual test settings: direction (upload, download, bidirectional), protocol, rate per stream, duration (10 s by default) and number of streams (1 by default). In bidirectional mode, both directions load the link at the same time.

A TCP rate is an outcome, not a cause: link, loss, latency, machines and equipment on the way are all mixed into it. UDP lets you isolate loss.

### TCP: usable throughput

TCP is what the web and file transfers use. It speeds up, slows down when it detects loss, and resends what was lost.

- **Retransmissions**: packets sent again by the sender. A few are normal when the link is pushed to its limit. A high number with a low rate suggests loss. Judge it against the duration and the volume transferred.
- **One stream or several?** A TCP stream waits for acknowledgements: the higher the latency, the lower the ceiling of a single stream That ceiling is roughly the amount of data "in flight" (the window) divided by the round-trip time: with 512 KB and 20 ms, about 200 Mbit/s. If 4 streams give much more than one, the link has capacity and latency, loss or TCP settings limit each stream.

### UDP: quality at a chosen rate

UDP sends at the requested pace, without slowing down or resending. You see what the link really lets through.

- **Loss**: share of packets that did not arrive.
- **Jitter**: variation of the delay between packets. It mostly hurts voice and video calls.
- **Out of order**: packets arriving in the wrong order, often because traffic is spread over several paths. The value is saved in the result file.

Rules of thumb: close to 0% loss is what to expect from a good wired link; above 1%, voice and video may degrade. TCP is far more sensitive: over a long distance, 0.1% loss can already hold a single stream back noticeably (how much depends on the machines' settings). For voice, a jitter of a few tens of milliseconds becomes noticeable. QuickTest colours loss (orange above 0%, red above 1%) and jitter (orange above 1 ms, red above 5 ms): these are visual aids, deliberately cautious.

If you ask for more than the link can carry, the excess is lost: heavy loss is then expected. With the "Max" button, UDP asks for 1 Gbit/s in total. Many access lines deliberately limit the rate and drop whatever exceeds it, including short bursts in download: that loss is not a fault.

The displayed values are averages: a one-second dropout gets diluted. The result file keeps the detailed iperf3 report.

### Finding the sustainable rate: the UDP ramp (manual)

The [Line qualification](#line-qualification) mode chains upload then download steps. To choose your own steps, proceed by hand:

1. Choose UDP and a single direction.
2. Run a test at a low rate, for instance 10 or 20% of the expected rate.
3. Go up step by step with the rate buttons (10M, 20M, 50M, 100M, 200M, 500M, 1G), without exceeding the expected rate. For an intermediate value in upload, the QuickTest target rate is free.
4. Note loss and jitter at each step.
5. Prefer 30 to 60 s per step (the 10 s default is short). Stop when loss clearly appears.
6. Repeat in the other direction.

The last clean step estimates the rate the link can sustain at that moment. The pattern of results also points the way:

- **loss only above a given rate**: a rate limit or the capacity has been reached;
- **loss even at low rates**: rather a faulty element (cable, port, link);
- **loss and jitter rising together**: rather congestion.

## QuickTest

QuickTest chains measurements towards your favorite servers (3 at most). Give a target rate (100 Mbit/s by default). For each server:

A QuickTest can last more than 20 minutes with 3 servers. It **goes on if you close the page** or lose the Wi-Fi. Back on the SpeedTest page, from the same device or another one, a banner announces the running test: **Follow** shows its progress, **Stop** ends it. **Hide** closes the window without stopping. One QuickTest at a time; finished steps are in the history, even after a stop.

1. MTR alone, at rest (60 cycles): the reference;
2. UDP upload (↑) at the target rate, 60 s, with an MTR alongside;
3. UDP download (↓), 60 s, with an MTR alongside;
4. TCP, 1 stream, capped at the target rate: ↑ then ↓;
5. TCP, 4 streams sharing the target rate: ↑ then ↓.

↑ means the SpeedBox sends, ↓ that it receives. The target rate is a ceiling in both directions; it applies to payload, headers come on top on the line (about 5%). Allow a little over 8 minutes per server.

During the MTR at rest and each UDP test (marked “+ MTR under load”), the window shows the path live: a hop-by-hop table and the latency curve to the destination, lost probes included, with the average at rest as a reference. Under each UDP result, a block gives the MTR under load and its gap with the path at rest.

On a screen of 1200×600 or more, the window widens while the test runs: rate, MTR and results sit side by side, each column scrolling on its own if it overflows. Below that (mobile, strong zoom), they stay one under the other.

The report and the history compare, hop by hop, loss and latency **at rest**, **under ↑ load** and **under ↓ load**. The "Destination" row tells the most: an unfavourable gap is marked ▲ (more loss, or latency up by more than 20 ms). Latency rising under load shows a queue filling up; loss under load only may come from the requested rate itself, when it exceeds what the line carries. If an MTR under load fails, the rate is still measured and the result says so.

## Line qualification

This mode chains the measurements of a circuit and gathers them in a dossier for your provider. It **does not diagnose**: it states neither a cause nor compliance.

### How to run it

1. SpeedTest tab, **Line qualification** card, then **New campaign**.
2. Describe the circuit (reference, subscribed rate, symptom, running traffic, service type, second site if any) and pick three different servers.
3. Leave SpeedBox where it is (behind your router or firewall, or directly on the fibre), say how it is connected and start. Nothing runs without your confirmation.
4. Download the archive.

| Location | Lines (one line = one set of measurements towards one target) |
|---|---|
| Main one (always) | T2, T3, T4, towards targets 1, 2 and 3; T6 towards the second site if you run `iperf3 -s` there |
| Local network (tick the option) | T1, towards target 1, to compare: SpeedBox has to be moved |
| Second site, if any | T5, towards target 1 |

Without the option or a second site, everything runs from a single place with nothing to unplug (about half an hour).

Each line runs: server lookup, MTU, 100 pings, idle MTR, then four UDP steps at 10% and 50% (30 s), 90% and 100% (60 s) of the subscribed rate, capped at 1000 Mbit/s, with a loaded MTR. The four steps run in upload, then again in download (the server sends, `-R`) at the same rate, with a second loaded MTR. Allow about 9 min per line (estimate). After T2, four 30 s TCP tests (1 then 10 sessions, upload then download) run only if the loss of every UDP step is at most 0.01%.

The steps send a lot of data: about 3.3 GB per line at 100 Mbit/s (both directions), ten times more at 1 Gbit/s. Warn the people using the link.

In the application, each line carries the name of the server it aims at. When a line fails (silent or busy server), **Use this server** gives it another one, different from those of the other lines; completed lines are kept.

### Lossy line: steps not measured

iperf3 opens a UDP test with a single datagram each way: if it is lost, the test fails (`unable to read from stream socket`) before anything is sent, after about 6 to 30 s. The qualification then runs it again, three runs at most, 2 s apart. A test that has started is never run again: a cut or an exceeded rate is a result.

If all three fail, the step is marked **not measured** (values "-", never 0) and the next ones are tried as long as the target answers ping. The line stays complete but the dossier is **incomplete**; the button on the end screen runs it again. A line where no step could be opened, or whose target no longer answers, is "not completed". The number of runs is in the context sheet (`openings`) and in `campaign.json` (`opening_attempts`).

These retries apply to the qualification only. QuickTest already retries each step (three runs, whatever the error); the manual test does not: start it again.

### Stop, resume, blockers

- You may close the page, the campaign goes on. Only one campaign runs at a time.
- After a stop or a reboot, completed lines are kept and the interrupted line starts again from the beginning. It never resumes by itself.
- Wi-Fi, a half-duplex port or port errors increasing during the checks block the measurement.
- While a campaign runs, throughput tests, ping, MTR and traceroute are refused. Rebooting or changing the network asks for a confirmation and interrupts the campaign.
- A SpeedBox installed with the provided scripts reboots at 4 a.m.: SpeedBox warns when the planned duration crosses that time.

### Limits

- **Same rate both ways**: the questionnaire asks for one subscribed rate. On an asymmetric access, the slower direction is exceeded.
- Requested rates are **payload**: headers add about 5% on the line.
- **1 Gbit/s at most.** The dossier is marked **preliminary** when the subscribed rate exceeds 1000 Mbit/s or the network port cannot carry it (1000 Mbit/s on a 1 Gbit/s port, for instance).
- The listed public servers **have not been re-verified**. To replace the list, create `config/qualification_targets.json` after the model of `qualification/targets_default.json`.
- The mode has been **little tried on a Raspberry Pi** (Pi 5, single place): the second site and the measurement from the local network are still untested.
- **No authentication**: anyone who reaches SpeedBox can read, download, stop or delete campaigns.

### Data and archive

Each campaign is kept in `results/campaigns/<id>/` until you delete it from the page. Clearing the history does not remove it. The ZIP archive holds a context sheet, `campaign.json` and the raw command outputs; its name ends with `_INCOMPLETE` when measurements are missing. It does not include SpeedBox passwords, but it does contain IP addresses, network paths and your free text: read it through before sending it.

## Locating a problem

Change **one thing at a time** and compare.

- **Several servers, on different networks.** Loss towards one only: look at that path or server. Loss towards all: look for something they share (test machine, local network, access line). MTR helps to spot shared hops.
- **SpeedBox plugged straight into the router**, then at its usual place: the difference comes from your local network.
- **Your own server** at another site (`iperf3 -s`): you then control both ends.
- **At other times of day**, if the problem comes and goes.

If measured rates are good but an application is still slow, also look at the server and its disk, the protocol in use, a firewall or antivirus inspecting traffic, and the maximum packet size (MTU), especially with a VPN: small exchanges pass, large transfers stall. Only the line qualification mode records the MTU.

## When to be wary of a result

- **Loss above capacity** (UDP download): at a rate above what the link carries, the loss may include datagrams still queued when the test ended.
- **"Inconclusive"** (UDP): the sender emitted less than 98% of the requested rate. The measurement proves nothing about the link. In upload the sender is the SpeedBox, in download it is the server. In QuickTest and line qualification, a run is also "inconclusive" when one second exceeds the requested rate by more than 5%: after a stall, iperf3 catches up in a burst. The peak is shown. Both ends are judged: what is sent from 5% above, what is received from 25% above, because network jitter bunches packets. After a stall, the burst may only show at the receiver.
- **1 Gbit/s warning**: on a Raspberry Pi or a port of 1 Gbit/s or less, a lower than expected rate may come from the test machine. No test exceeds 1 Gbit/s, and a 1 Gbit/s link cannot be validated at 100% (about 948 Mbit/s of UDP payload at best).
- **Server busy**: an iperf3 server runs one test at a time per port; give a port range (`5200-5209`).
- **A single measurement**: run the test again, at another time and against another server, before concluding.
