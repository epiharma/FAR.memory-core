> Historical seconds-based implementation record. Current API and migration results are in [clock-migration.md](clock-migration.md) and [clock-migration-validation.md](clock-migration-validation.md).

# In-memory performance characterization

At 1,536 live nodes, median online export took 24.81 ms and offline restore took 1,067.33 ms. The same operations at 96 nodes took 2.41 ms and 11.72 ms. Restore was the longest measured operation. These results cover a sparse temporal chain on one Windows machine. FAR has no approved production latency or throughput threshold.

## Reproduction

Windows 11 x64 build 26300, Intel Core Ultra 7 155U, 14 logical CPUs, standard GIL-enabled CPython 3.14.2. Each of three trials ran 96, 384 and 1,536 nodes in that order. Each invocation used a fresh process. All nine exited 0. Package and harness identity are recorded in [validation](validation.md).

```powershell
$env:PYTHONPATH = 'src'
foreach ($trial in 1..3) {
    foreach ($size in 96,384,1536) {
        python examples/benchmark.py --size $size --config examples/benchmark.toml
        if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
    }
}
```

The [driver](../examples/benchmark.py) emits one JSON record per process. The [TOML file](../examples/benchmark.toml) sets the workload and all eight Memory parameters. Payload generation and retrieval selection use seed 63917. UUID generation and thread scheduling vary. The following measurements use wall time from a monotonic high-resolution timer.

- The first third consists of individual sensory writes. The next third uses individual mixed writes. The last third submits the mixed stream in batches of eight. Timestamps advance by one experience second per point. After the sensory phase, every eighth point alternates between Pain and Bliss at intensity 0.75. Other points alternate sensory and action fragments with 128-byte payloads.
- Logical clock time stays at zero during ingest. Base weight is 1, decay 0.5 and depth 10. Initial, retrieval and propagation coefficients are 3,600, 2 and 4 seconds. The transition gap is 1 second and GC cadence 3,600 wall seconds. These values describe this experiment.
- Four callers start at a barrier and each retrieves 32 sampled nodes. Forty indexed sensory queries return up to ten matches. The strategy compares first-byte distances. A separate outage makes every eligible index publication fail once. Explicit retry must rebuild all entries from the graph and payload stores.
- After online export, the harness stops Memory, pauses the clock, times offline restore and checks byte-identical online re-export after restart. Restart and asynchronous reindex time are outside the restore timer. It pins one store generation, jumps the clock to the last deadline and times a single logical expiration. It samples queued physical cleanup before releasing the writer lock and checks drainage afterward.

## Measurements

Rates are nodes per second. Each latency triplet gives p50 / p95 / p99 in milliseconds. Each cell is the median of three per-process statistics. Quantiles use nearest rank. Batch latency measures one eight-node API call. The smallest workload has only four batch calls per trial, so its upper quantiles both select the slowest batch.

| Live nodes / edges | Sensory nodes/s | Sensory write ms | Mixed nodes/s | Mixed write ms | Batch nodes/s | Batch call ms |
|---|---:|---|---:|---|---:|---|
| 96 / 95 | 3,609 | 0.267 / 0.484 / 1.216 | 2,371 | 0.307 / 0.927 / 1.092 | 8,014 | 0.937 / 1.299 / 1.299 |
| 384 / 383 | 3,091 | 0.300 / 0.863 / 1.242 | 2,389 | 0.324 / 0.864 / 2.251 | 5,197 | 1.101 / 2.959 / 2.959 |
| 1,536 / 1,535 | 2,538 | 0.330 / 0.754 / 1.811 | 2,012 | 0.407 / 0.991 / 1.923 | 3,606 | 1.984 / 3.617 / 5.068 |

| Nodes | Concurrent retrieve ms | Search ms | Expire all ms | Export ms | Restore ms | Peak process working set MiB | Run duration ms (min–max) |
|---:|---|---|---:|---:|---:|---:|---:|
| 96 | 0.019 / 0.027 / 0.065 | 0.132 / 0.145 / 0.218 | 0.58 | 2.41 | 11.72 | 23.94 | 67–86 |
| 384 | 0.039 / 0.046 / 0.080 | 0.431 / 0.716 / 0.896 | 1.79 | 5.75 | 91.30 | 25.69 | 292–326 |
| 1,536 | 0.267 / 0.389 / 0.714 | 1.504 / 3.056 / 5.034 | 8.73 | 24.81 | 1,067.33 | 33.88 | 1,928–2,160 |

Peak working set comes from Windows GetProcessMemoryInfo and includes the interpreter. Duration covers startup through final reclamation, excluding process launch and input generation. At the largest size the three restore times were 1,201.61, 1,067.33 and 1,015.34 ms. One trial had retrieval p99 of 8.64 ms. Short runs and host scheduling make a single tail percentile a poor predictor of sustained latency.

| Nodes | Indexable IDs | Pending after sensory / mixed / batch | Final index drain ms | Failed IDs before retry / after | Retry + drain ms | Heap entries after retrieves | Cleanup pending before / after drain | Pinned fragment bytes after expiry |
|---:|---:|---|---:|---|---:|---:|---|---:|
| 96 | 88 | 32 / 17 / 45 | 1.22 | 88 / 0 | 1.55 | 304 | 96 / 0 | 11,264 |
| 384 | 352 | 61 / 23 / 49 | 0.72 | 352 / 0 | 6.45 | 832 | 384 / 0 | 45,056 |
| 1,536 | 1,408 | 38 / 16 / 56 | 1.10 | 1,408 / 0 | 25.88 | 2,944 | 1,536 / 0 | 180,224 |

Pending index counts subtract published eligible entries from committed eligible fragments at the end of each phase. They are point samples. Pending jobs that do no encoding are excluded. All expected entries appeared after drain in every run. Snapshot sizes were 49,961, 199,700 and 799,691 bytes.

## Scaling and resource lifetime

- Restore validates pairs of timestamps and historical predecessor sets. Increasing the chain from 384 to 1,536 nodes multiplied median restore time by 11.7. The decoder contains quadratic scans. Measuring these scans separately would distinguish validation cost from graph replacement and weight rebuilding.
- The reference store copies maps for each mutation. Writes also scan temporal candidates and visit bounded neighborhoods. Batching shared that work across inputs and gave the highest observed node throughput at each size. Chain degree was at most two. Overlapping audio or video intervals could produce a much denser graph.
- Search scans encoded candidates. Median latency rose from 0.132 to 1.504 ms over the three sizes. A real media strategy would add encoding and scoring costs. No CPU profiler or separate lock-wait timer was used to apportion latency.
- Each positive reinforcement can leave a stale heap entry until its old deadline is reached. Repeated positive retrievals with a fixed clock can grow the heap indefinitely at a fixed live-node count. Zero-credit retrievals now leave its size unchanged. Restore rebuilds one entry per live node. After the expiration burst the heap, index and cleanup backlog all reached zero.
- One pinned generation retained all original fragment bytes across logical and physical expiration. The generation handle became collectible after release in every trial. Long-lived readers can retain distinct generations. The process peak includes transient allocations and cannot establish a leak bound.
- The failed-ID set held one entry per failed fragment and drained after service recovery. Producers can outrun the single maintenance worker, or a persistent outage can accumulate failures and physical cleanup. These short trials establish recovery under the injected outage. Longer runs with realistic arrival rates, payload sizes and clock advancement would be needed to estimate steady-state memory.
