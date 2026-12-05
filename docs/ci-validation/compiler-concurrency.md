# Windows compiler concurrency decision

The [six-trial run](https://github.com/zhusha483611-glitch/ditto-independent/actions/runs/47570522168)
at `e2a1f56ae7ed5b975dca58969f2160555aa67e4c` passed all six Release builds,
native tests, packaging checks, Linux sanitizer tests, and the aggregate gate.
This benchmark ran Release only; it is not evidence of Debug coverage.

All Windows runners exposed four logical CPUs and about 16 GiB RAM, using
MSVC 14.44.35207, SDK 10.0.26100.0, image win22 20261129.381.1 and MSBuild `/m:2`.
Dependency restore and sampler startup are outside the measured build interval.

| Compiler setting | Trial | CPU model | Build seconds | Sampled peak working set (GiB) |
| --- | --- | --- | ---: | ---: |
| /MP2 | 1 | AMD EPYC 7763 | 120.363 | 0.504 |
| /MP2 | 2 | AMD EPYC 9V45 | 77.471 | 0.520 |
| /MP3 | 1 | AMD EPYC 9V74 | 99.680 | 0.653 |
| /MP3 | 2 | Intel Xeon Platinum 8573C | 106.742 | 0.614 |
| /MP4 | 1 | AMD EPYC 9V45 | 70.227 | 0.724 |
| /MP4 | 2 | AMD EPYC 7763 | 101.769 | 0.757 |

Select **/MP4 for the main Release x64 project**, retaining `/m:2` in CI and
the existing precompiled-header exception. The two comparisons on matching CPU
models favor /MP4 over /MP2 by 9.35% and 15.45%, respectively. The /MP4 samples
retained more than 12 GiB available physical memory. Each comparison uses separate
VMs and only one sample per setting on that CPU model; this supports a bounded
default choice, not a statistically established speedup on every runner.
/MP3 has no matching-model baseline in this run.

The [recorded metrics](compiler-concurrency-47570522168.json) preserve the six
measurements and their sampling caveats. Only transient PowerShell remoting
metadata was removed and CPU model whitespace normalized. One-second process
sampling can miss short-lived processes and peaks; aggregate working sets count
shared pages multiple times. CPU seconds are approximate, not utilization.

The default workflow stays on Debug/Release, runs native Windows tests once on
Release, and uses the fixed `windows-x64-portable` artifact name for both upload
and tag-release download. The experimental matrix stays on its benchmark branch.
A fresh regular CI run must pass both build configurations and the aggregate gate;
the portable ZIP must match its SHA256 and contain the required runtime assets.
A tag publication and interactive Windows smoke test are separate validation.
