<p align="center">
  <img src="docs/readme/hero.svg" width="100%" alt="Animation: a car drives through a tunnel. Outside it sends camera data straight to an edge server; inside, with no coverage, it goes through the car ahead.">
</p>

<p align="center">
  <img src="https://img.shields.io/badge/Go-00ADD8?style=for-the-badge&logo=go&logoColor=white" alt="Go">
  <img src="https://img.shields.io/badge/Python-3776AB?style=for-the-badge&logo=python&logoColor=white" alt="Python">
  <img src="https://img.shields.io/badge/PyTorch-EE4C2C?style=for-the-badge&logo=pytorch&logoColor=white" alt="PyTorch">
  <img src="https://img.shields.io/badge/gRPC-244C5A?style=for-the-badge" alt="gRPC">
  <img src="https://img.shields.io/badge/CARLA-0.9.16-333333?style=for-the-badge" alt="CARLA 0.9.16">
  <img src="https://img.shields.io/badge/Linux-tc%2Fnetem-FCC624?style=for-the-badge&logo=linux&logoColor=black" alt="Linux tc/netem">
</p>

<p align="center">
  <a href="#results">Results</a> ·
  <a href="#how-it-works">How it works</a> ·
  <a href="#repository-layout">Repository layout</a> ·
  <a href="#running-it">Running it</a> ·
  <a href="#limitations">Limitations</a>
</p>

A car runs a small object detector on board and can ask a much stronger one on a nearby edge server for help. The network between them keeps changing, and inside a tunnel it disappears. For every camera frame, this system picks the most accurate option that still fits a **100 ms** deadline, and it can route data through the car ahead when there is no coverage.

<table>
  <tr>
    <td align="center" width="33%"><h3>+21%</h3>detection accuracy (mAP) inside<br>the tunnel with the V2V relay</td>
    <td align="center" width="33%"><h3>under 5%</h3>missed deadlines on weak networks,<br>versus 18–26% for the best fixed setups</td>
    <td align="center" width="33%"><h3>133 runs</h3>each replaying the same<br>recorded CARLA drives</td>
  </tr>
</table>

<details>
<summary><b>Türkçe özet</b></summary>
<br>

Araçtaki hafif model ile uç sunucudaki ağır model arasında nesne tespiti yükünü ağın durumuna göre kare kare bölen, tünelde veriyi öndeki araç üzerinden (V2V relay) ileten bir sistem. Karar motoru Go, modeller Python ile yazıldı. Ağ koşulları Linux `tc/netem` ile emüle edildi. İskenderun Teknik Üniversitesi Bilgisayar Mühendisliği bitirme projesi, 2026–2027.

</details>

## The problem, in four frames

<p align="center"><img src="docs/readme/journey.webp" width="100%" alt="Four CARLA frames: approaching the tunnel, just inside, deep inside with no coverage, and leaving"></p>

<sub>Frames from our CARLA recording with ground-truth boxes. Uplink values come from the emulated tunnel trace.</sub>

## Results

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/readme/bandwidth-dark.png">
  <img src="docs/readme/bandwidth-light.png" width="100%" alt="Accuracy and deadline misses versus uplink bandwidth for the adaptive system and three fixed configurations">
</picture>

- **Weak network (1–5 Mbit/s):** higher mAP than every fixed configuration tested, with 1.6–4.7% deadline misses versus 18–26% for the most accurate fixed one.
- **Stronger network (8–20 Mbit/s):** within 0.008 mAP of the best fixed configuration at each speed, without being told the bandwidth.

Driving through a tunnel (162 m, no coverage deep inside):

| | mAP, all frames | mAP, inside tunnel | Deadline misses |
|---|---|---|---|
| On-board model only | 0.448 | 0.414 | 0.0% |
| Best fixed configuration | 0.587 | 0.414 | 3.3% |
| Adaptive | 0.598 | 0.414 | 0.7% |
| **Adaptive + V2V relay** | **0.631** | **0.501** | 1.7% |

Mean of 3 runs over 2,536 frames (on-board only: 1 run).

## How it works

<p align="center"><img src="docs/readme/modes.webp" width="100%" alt="Three modes: full frame, uncertain crops only, no image"></p>

<sub>The crops shown for M2 are illustrative.</sub>

```mermaid
flowchart LR
    R[CARLA recording<br/>10 FPS] --> V[Vehicle service<br/>YOLOv8n, CPU<br/>Python]
    V --> P[Proxy and decision engine<br/>Go]
    P -->|direct link| M[MEC receiver<br/>Go]
    P -->|sidelink| Y[Relay car<br/>Go]
    Y -->|uplink| M
    M --> H[Heavy service<br/>YOLOv8x, GPU<br/>Python]
```

- **Passive estimation:** bandwidth and RTT come from the system's own transfers, smoothed with an EWMA. A Z-score test catches sudden drops.
- **Safe fallback:** if the server does not answer in time, the frame closes with the on-board result. The vehicle never waits blind.
- **Relay:** the car ahead broadcasts its link state 10 times per second. Each path has its own estimator, and the better one wins.
- **Record and replay:** drives are recorded once in CARLA and replayed in real time, so every method sees identical frames and network conditions.
- **Network emulation:** vehicle, relay and server live in separate Linux network namespaces. `tc netem` changes bandwidth, delay and loss on every frame.

## Repository layout

| Path | Contents |
|---|---|
| `recorder/` | CARLA drive recording and ground-truth extraction |
| `vpi/` | Replays a recording as a live sensor stream |
| `models/` | Vehicle and server model services |
| `proxy/` | Frame loop, decision engine, network emulation |
| `relay/`, `mec/` | Relay car and edge server receivers |
| `proto/` | gRPC service definitions |
| `netem/` | Namespaces, links and the tunnel network trace |
| `experiments/` | Profiling, evaluation and plots |
| `scripts/` | Service startup and experiment runs |
| `docs/` | Development log (Turkish) and figures |

## Running it

Developed on a single Linux laptop (RTX 4060 8 GB, 16 GB RAM). Needs Go, Python 3.10, an NVIDIA GPU and root access for `tc`. **Recordings and model weights are not in the repository**, so the experiments need your own CARLA recordings first. Setup commands for the network and the four services are at the top of `docs/CHANGELOG.md` (in Turkish).

## Limitations

- One tunnel, five recordings, simulated images. No real-vehicle or real 5G measurements.
- Bandwidth, delay and sidelink range are assumptions, emulated with `netem`.
- The hysteresis margin was chosen on the same recordings used for reporting.
- The prototype uses one relay car and does not encrypt relayed data.

---

<p align="center">Built by <b>Mehmet Ali Dönmez</b><br>Graduation project, Computer Engineering, İskenderun Technical University, 2026–2027</p>
