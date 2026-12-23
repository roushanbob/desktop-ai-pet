# DesktopPetAI UI benchmark

Linux x86-64, Python 3.12.14, Qt 6.12.1 offscreen, 100% scaling, 148 px pet. These measurements do not establish Windows performance. No Windows host was available. The Windows benchmark launcher and Actions job are included for native measurements.

Each value in the first two result columns is the median of three fresh processes. The last column is a separate check after adding the tray menu shortcut for on-demand measurements. All runs use the same UI workload. Results vary with system activity and some runs overlapped other tests. See the raw JSON files in `benchmarks/`.

| Phase and metric | v1.1 | v1.2 optimized UI | v1.2 packaged code, one run |
|---|---:|---:|---:|
| idle CPU (% of one core) | 0.70 | 0.87 | 0.92 |
| idle mean RAM (MiB) | 79.38 | 78.82 | 79.14 |
| idle highest observed RAM (MiB) | 79.38 | 78.82 | 79.14 |
| all states CPU (% of one core) | 3.23 | 2.63 | 2.60 |
| all states mean RAM (MiB) | 99.63 | 81.26 | 81.57 |
| all states highest observed RAM (MiB) | 111.88 | 81.56 | 81.83 |
| idle after cycle CPU (% of one core) | 0.70 | 0.53 | 0.39 |
| idle after cycle mean RAM (MiB) | 111.88 | 81.56 | 81.83 |
| idle after cycle highest observed RAM (MiB) | 111.88 | 81.56 | 81.83 |
| sleep CPU (% of one core) | 0.72 | 0.58 | 0.51 |
| sleep mean RAM (MiB) | 111.88 | 81.56 | 81.83 |
| sleep highest observed RAM (MiB) | 111.88 | 81.56 | 81.83 |
| hidden CPU (% of one core) | 0.27 | 0.41 | 0.25 |
| hidden mean RAM (MiB) | 111.88 | 81.56 | 81.83 |
| hidden highest observed RAM (MiB) | 111.88 | 81.56 | 81.83 |

## Workload

The benchmark creates the desktop controller and displays the pet with default settings. After a two-second warm-up, it measures idle, cycles all eight states for about 1.8 seconds each, returns to idle, enters sleep and hides the pet. Animation and Qt rendering are active. No private configuration, screen capture, keyboard hooks, network, microphone or speech inference are used. Time and resident memory cover the main process. Memory samples are spaced about 200 ms apart.

The previous implementation kept all visited animations at source resolution. The new version caches two animations at display density, pauses hidden animations, and plays sleep frames at 55% speed. Repeatedly switching between more than two states can require decoding evicted frames again. The chat view now keeps the latest 100 rows. The foreground-window timer stops when ghost mode and context moods are both disabled.
