# Flow: Bare-Metal Linux Host Deploy (worker + server roles)

**Slug:** worker-deploy-baremetal

Deploys MediaVortex directly on a bare-metal Linux host with no containers, in one of two roles. The `worker` role runs `WorkerService` on every Linux worker host: LXC containers (larry CT 218), Intel Arc / Xe workstations (wakko) where hardware demucs runs against `torch.xpu`, and NVIDIA workstations (dot); one systemd unit per configured worker slot, all from a single Python venv on the host. The `server` role runs the always-on `WebService` on the farm server (`mediavortex-server`); one systemd unit, released by `deploy/deploy-server.py` (ST7).

## Entry Point

```bash
py deploy/deploy-baremetal-worker.py <target> [--role worker|server] [--sha <commit>]
py deploy/deploy-server.py [--sha <commit> | --rollback]
```

`<target>` is the host's friendly name from `infrastructure/terraform/inventory.toml` (e.g. `wakko`) or its IP. The script reads SSH user, IP, worker count, and torch variant, then runs the pipeline. `--sha` (default `HEAD`) names the committed tree to ship; the working tree is never shipped. The script syncs and renders units only; restarts happen in `deploy/deploy-worker.py` (workers) and `deploy/deploy-server.py` (server). Idempotent.

## Host Inventory

| Friendly | Hostname | IP | Host Type | CPU | GPU | Workers |
|---|---|---|---|---|---|---|
| wakko | client-b450m-01 | 10.0.0.230 | bare-metal (Linux Mint 22.3 Zena / Ubuntu 24.04 base) | Ryzen 7 3700X, 8C/16T | Intel Arc B580 (Battlemage) | `wakko-worker-1..2` |
| dot | client-z490v-01 | 10.0.0.193 | bare-metal (Linux Mint 22.3 / Ubuntu 24.04 base) | i9-10850K, 10C/20T | NVIDIA RTX 4060 (AD107) | `dot-worker-1..2` |
| mediavortex-workers | mediavortex-workers (CT 218) | 10.0.0.42 | LXC on Proxmox larry | Xeon (32 threads allocated) | none (CPU-only transcode) | `mediavortex-workers-worker-1..4` |
| mediavortex-server | mediavortex-server (CT 237) | 10.0.0.49 | LXC on Proxmox larry, same media bind mounts as CT 218 | 4 cores | none | role `server`: `WebService` (instance `mediavortex-server`) |

When adding a new bare-metal Linux worker host:

1. Add the host to `infrastructure/terraform/inventory.toml`:
   ```toml
   [[services]]
   name = "<friendly>"
   ssh_user = "root"
   worker_count = 4
   nics = [{ role = "primary", ip = "10.0.0.NNN" }]
   fstab_mounts = [
     { source = "10.0.0.42:/mnt/media_tv", target = "/mnt/media_tv", type = "nfs" },
     { source = "10.0.0.42:/mnt/movies",   target = "/mnt/movies",   type = "nfs" },
     { source = "10.0.0.42:/mnt/xxx",      target = "/mnt/xxx",      type = "nfs" },
   ]
   ```
2. Add a row to the table above.
3. Provision the host: `py infrastructure/terraform/mediavortex-baremetal-linux-bootstrap.py --host <friendly>` (installs `nfs-common`, Python 3.12, Intel `libze1` + `libze-intel-gpu1`, VA-API media drivers, systemd unit template, reconciles `/etc/fstab` from `fstab_mounts`).
4. Run `py deploy/deploy-baremetal-worker.py <friendly>`.

## Pipeline Overview

| ID | Stage | Owns |
|---|---|---|
| ST1 | Pre-Flight Checks | SSH reachability, Python 3.12 presence, DB reachability, mount non-empty, Intel Arc device visible |
| ST2 | Detect torch variant | `nvidia-smi` -> cu124, else `lspci` Intel Arc `[8086:e*xx]` -> xpu, else cpu |
| ST3 | Sync + Install | Pre-sync GC pass (`StepGarbageCollect`) frees disk BEFORE the sync to avoid death-spiral on full disk; then `git archive <sha>` streams the committed tree over SSH into `/opt/mediavortex/src-<sha16>` (VERSION file = full sha; a dir already holding that sha is reused untouched), venv at `/opt/mediavortex/host-venv-<fp16>` where `fp` hashes the torch variant + pin + the role's committed requirement blobs at `<sha>`, torch wheel from `download.pytorch.org/whl/<variant>` (only exception to requirements.txt rule -- needs variant-specific index-url), then `pip install -r` the role's requirement files (worker: `requirements.txt` + `WorkerService/requirements.txt`; server: `requirements.txt` + `WebService/requirements.txt`) only when the fingerprint changed. All non-torch software installs go through requirements.txt; enforced by `Tests/Contract/TestDeployPipInstallsRequirementsTxt.py`. Encoder capability probe (`StepReconcileCapabilities`, worker role only) runs right after ffmpeg is ensured: `Scripts/ReconcileNvencCapability.py` and `Scripts/ReconcileQsvCapability.py` each probe the host over SSH and write `Workers.nvenccapable` / `qsvcapable` for `<friendly>-worker-*`; a failing probe script fails the host. The required-device check below reads the flags the probe just wrote. Post-sync GC pass runs as final step to prune the current deploy's cohort. |
| ST4 | Systemd Apply | Render the role's unit with fully-resolved `src-<sha16>` + `host-venv-<fp16>` paths (worker: template `mediavortex-worker@.service`; server: `mediavortex-server.service`), write the role's identity env files, `systemctl daemon-reload` + `enable`. No restart. |
| ST5 | Post-Deploy Verification | `systemctl is-active` all N units; `Workers` rows Online/Paused; `WorkerShareMappings` populated; version match |
| ST6 | Runtime Pipeline | Per-worker startup -> `WorkerService.flow.md::ST0..ST13` ownership |
| ST7 | Server Release | `deploy/deploy-server.py`: ST3+ST4 with `--role server --sha <target>`, `systemctl restart mediavortex-server.service`, then `GET /api/Version` must report the target sha within 60s; otherwise the prior sha is redeployed the same way. One `DeployHistory` row per run. |

## Pre-Flight Checks (`ST1`)

The script runs these in order and exits non-zero on the first failure.

| Check | Command (effectively) | Expected | If it fails |
|---|---|---|---|
| Target resolvable | `inventory.toml` lookup or IP literal | A friendly name or routable IP | Add the host to `inventory.toml`. |
| SSH reachable | `ssh -o ConnectTimeout=5 root@<ip> hostname` | Hostname matches inventory | Check firewall, host is up. |
| Python 3.12 installed | `ssh ... 'python3.12 --version'` | Version string | `py infrastructure/terraform/mediavortex-baremetal-linux-bootstrap.py --host <friendly>` |
| DB reachable from target | `ssh ... 'nc -zw2 10.0.0.15 5432 && echo OK'` | `OK` | Verify postgres on `10.0.0.15`; check pg_hba.conf allows the target IP. |
| Required mounts non-empty | `ssh ... 'ls /mnt/media_tv \| head -1 && ls /mnt/movies \| head -1 && ls /mnt/xxx \| head -1'` | Each returns at least one filename | Re-run `mediavortex-baremetal-linux-bootstrap.py --host <friendly>`. |
| Intel Arc device visible (xpu targets) | `ssh ... 'lspci -nn \| grep -iE "vga\|3d\|display" \| grep -iE "\\[8086:e"'` + `ls /dev/dri/renderD*` | lspci row + at least one renderD device | Verify PCIe seating; kernel `i915`/`xe` driver loaded (`dmesg \| grep -i xe`); install `libze1 libze-intel-gpu1` on host. |

## Detect torch variant (`ST2`)

```python
def _DetectTorchVariant(Target):
    if ssh("nvidia-smi ..."):
        return "cu124"
    if ssh("lspci -nn ... [8086:e"):
        return "xpu"
    return "cpu"
```

Wheels come from `https://download.pytorch.org/whl/<variant>`:
- `cu124` -- CUDA 12.4 build; bundles `nvidia-*` runtime libs.
- `xpu` -- Intel XPU build; bundles `intel-pti` + `intel-sycl-rt` + `intel-cmplr-lib-rt`. Requires host packages `libze1` + `libze-intel-gpu1` (installed by the bootstrap script) to talk to `/dev/dri/renderD*`. No IPEX, no oneAPI apt install.
- `cpu` -- CPU-only fallback.

## Sync + Install (`ST3`)

```bash
# 1. Ship the committed tree of <sha> (git archive; no working-tree files, no .git)
git archive --format=tar <sha> | ssh root@<ip> '
  rm -rf /opt/mediavortex/src-<sha16>.tmp && mkdir -p /opt/mediavortex/src-<sha16>.tmp &&
  tar -x -C /opt/mediavortex/src-<sha16>.tmp &&
  printf %s <sha> > /opt/mediavortex/src-<sha16>.tmp/VERSION &&
  mv /opt/mediavortex/src-<sha16>.tmp /opt/mediavortex/src-<sha16>'

# 2. Create / reuse venv (torch pinned via index-url; everything else via the role's requirement files)
ssh root@<ip> '
  python3.12 -m venv /opt/mediavortex/host-venv-<fp16>
  /opt/mediavortex/host-venv-<fp16>/bin/pip install --index-url https://download.pytorch.org/whl/<variant> torch==2.6.0 torchaudio==2.6.0
  /opt/mediavortex/host-venv-<fp16>/bin/pip install -r /opt/mediavortex/src-<sha16>/requirements.txt -r /opt/mediavortex/src-<sha16>/<Role>/requirements.txt
'
```

A deploy whose requirement blobs and torch variant are unchanged reuses the venv (`.deps-fingerprint` matches) and installs nothing; a sha already present on the host is not re-shipped. Those two skips are what keep a code-only server release inside its time budget.

### Required-device check and GPU package hold (end of `ST3`)

After requirements install, before the unit is rendered:

1. **Required device.** The script reads `Workers.NvencCapable` / `Workers.QsvCapable` for the host's worker names and maps them with `DeviceForCapabilities` (the function the Demucs runtime uses): any NVENC worker -> `cuda`, else any QSV worker -> `xpu`, else `cpu`. It then runs a small tensor operation on that device with the venv just built. If torch cannot use the device the step prints `[FAIL]` with torch's message and the script exits 2; the fleet run reports the host FAILED and does not restart its workers. There is no downgrade to another device.
2. **GPU package hold.** On a `cuda` host every installed package whose name contains `nvidia` is put on `apt-mark hold`. On an `xpu` host the Intel compute runtime (`intel-opencl-icd`, `libze-intel-gpu1`, `libze1`, `libigc2`, `libigdgmm12`), the media driver (`intel-media-va-driver-non-free`, `libmfx-gen*`, `libvpl2`) and the HWE kernel metapackages (the Intel GPU driver ships in the kernel) are held. Held packages are skipped by `unattended-upgrades` and by a manual "install all updates". Upgrading them is a deliberate act: `apt-mark unhold`, upgrade, reboot, redeploy (which re-checks the device and re-holds). A GPU host where the pattern matches nothing fails the step.

A host with no `Workers` rows yet (first deploy) skips both steps with `[SKIP]`; the next deploy runs them.

## Systemd Apply (`ST4`)

Worker role -- template unit at `/etc/systemd/system/mediavortex-worker@.service` (paths are the resolved versioned dirs of this deploy, never symlinks):

```ini
[Unit]
Description=MediaVortex WorkerService instance %i
After=network-online.target
Wants=network-online.target

[Service]
Type=simple
User=root
WorkingDirectory=/opt/mediavortex/src-<sha16>
EnvironmentFile=/etc/mediavortex/worker.env
EnvironmentFile=/etc/mediavortex/instance-%i.env
Environment=PYTHONUNBUFFERED=1
Environment=HOME=/root
ExecStart=/opt/mediavortex/host-venv-<fp16>/bin/python /opt/mediavortex/src-<sha16>/WorkerService/Main.py
Restart=always
RestartSec=10
TimeoutStopSec=1800
KillSignal=SIGTERM
MemoryMax=<per-host cap>
LimitNOFILE=65536

[Install]
WantedBy=multi-user.target
```

Per-instance identity: `deploy-baremetal-worker.py::StepRenderSystemdUnit` writes one `/etc/mediavortex/instance-<N>.env` per slot with `MEDIAVORTEX_WORKER_NAME=<friendly>-worker-<N>`. Systemd's `%i` substitution selects the right env file per instance. `WorkerService.Main._ResolveWorkerName` reads `MEDIAVORTEX_WORKER_NAME` and fail-louds when unset. See `.claude/rules/claim-authority.md#worker-identity-is-deterministic-deploy-assigned`.

Server role -- single unit `/etc/systemd/system/mediavortex-server.service`: same shape with `Description=MediaVortex WebService`, `EnvironmentFile=/etc/mediavortex/worker.env` + `EnvironmentFile=/etc/mediavortex/server.env`, `ExecStart=<venv>/bin/python <src>/WebService/Main.py`, `Restart=always`, `RestartSec=2`, `TimeoutStopSec=15`. `server.env` holds `MEDIAVORTEX_WORKER_NAME=<friendly>` (`mediavortex-server`), the WebService instance name that `single-instance-startup` keys ownership on. The unit is enabled, so the WebService starts at boot.

Per-host MemoryMax cap (`_MemoryMaxByHost` in `deploy-baremetal-worker.py`) is sized to host RAM minus kernel + OS + service headroom. Cgroup cap must sit under host RAM so the cgroup gets the OOM kill instead of the kernel choosing an arbitrary victim.

| Friendly | Host RAM | Cap | Rationale |
|---|---|---|---|
| dot | 31 GB | 24G | Single Remux-capable worker (dot-worker-1); 24G leaves 7G for OS + host services. Demucs peak ~14G + AV1 libaom encode + 10-bit HEVC decode need >18G for 2h files (2026-09-19 OOM loop on Dancing with the Stars). |
| wakko | 15 GB | 14G | Host RAM ceiling forces low cap. Occasional OOM until RAM upgrade (`memory/KNOWN-ISSUES.md`). |
| mediavortex-workers (larry LXC 218) | 96 GB | 18G | 4 workers × 18G = 72G, leaves 24G for LXC host + Proxmox overhead. |
| larry (host) | 96 GB | 18G | Same as LXC. |
| mediavortex-server (larry LXC 237) | 8 GB | 6G | WebService + background runners only; 2G left for the OS. |

Default cap (`_MemoryMaxDefault`) is 18G — matches prior fleet-wide setting from `memorymax-and-single-remux-per-host` (2026-09-08). New hosts start at 18G until per-host tuning is added to `_MemoryMaxByHost`.

Apply per slot:
```bash
ssh root@<ip> '
  systemctl daemon-reload
  systemctl enable --now mediavortex-worker@1.service mediavortex-worker@2.service mediavortex-worker@3.service mediavortex-worker@4.service
'
```

CPU pinning is applied at runtime via `os.sched_setaffinity` inside `WorkerService/Main.py` using the `CPUSET` env var (4 threads per slot on a 16-thread Ryzen 7).

## Post-Deploy Verification (`ST5`)

The script polls the database for up to 90 seconds after the systemd restart. Verification fails the deploy if any of these don't hold within the window.

### 1. Units active

```bash
ssh root@<ip> 'systemctl is-active mediavortex-worker@1 mediavortex-worker@2 mediavortex-worker@3 mediavortex-worker@4'
```

Expected: all `active` -- none `failed`, `activating`, `deactivating`.

### 2. Workers rows present and Online with correct version

```bash
py Scripts/SQLScripts/QueryDatabase.py sql \
  "SELECT WorkerName, Status, FFmpegPath, SUBSTRING(Version,1,7) AS Ver, AGE(NOW(), LastHeartbeat) AS HeartbeatAge
   FROM Workers WHERE WorkerName LIKE '<friendly>-worker-%' ORDER BY WorkerName"
```

Expected per worker:
- `Status IN ('Online','Paused')`
- `FFmpegPath` is NOT NULL and points at a host FFmpeg binary
- `Ver` equals the first 7 chars of `git rev-parse HEAD` on the dev workstation at deploy time
- `HeartbeatAge < 60s`

### 3. Share mappings registered

```bash
py Scripts/SQLScripts/QueryDatabase.py sql \
  "SELECT WorkerName, DriveLetter, LocalPath FROM WorkerShareMappings
   WHERE WorkerName LIKE '<friendly>-worker-%' ORDER BY WorkerName, DriveLetter"
```

Expected: 3 rows per worker (T, M, Z), each pointing at the matching host mount.

### 4. Torch xpu smoke (Intel Arc targets)

```bash
ssh root@<ip> '/opt/mediavortex/host-venv/bin/python -c "
import torch
print(\"torch:\", torch.__version__)
print(\"xpu avail:\", torch.xpu.is_available())
print(\"xpu name:\", torch.xpu.get_device_name(0))
"'
```

Expected: `torch: 2.X.Y+xpu`, `xpu avail: True`, GPU name matches inventory (e.g. `Intel(R) Arc(TM) B580 Graphics`).

### 5. Capabilities loaded

```bash
py Scripts/SQLScripts/QueryDatabase.py sql \
  "SELECT WorkerName, TranscodeEnabled, QualityTestEnabled, ScanEnabled
   FROM Workers WHERE WorkerName LIKE '<friendly>-worker-%' ORDER BY WorkerName"
```

Default for new workers: `TranscodeEnabled=true`, others off. Adjust via Activity UI or direct SQL after verification passes.

## Troubleshooting

### `torch.xpu.is_available()` returns False

Check host `/dev/dri/` visibility and Level Zero loader presence:

```bash
ssh root@<ip> '
  ls -la /dev/dri
  ldconfig -p | grep libze_loader
  dpkg -l | grep -iE "libze1|libze-intel-gpu"
'
```

Expected: `renderD128` (or similar) present; `libze_loader.so.1` in ldconfig; `libze1` + `libze-intel-gpu1` installed. If any missing, run `mediavortex-baremetal-linux-bootstrap.py --host <friendly>` to reconcile.

### Worker registers but FFmpegPath is NULL

Host FFmpeg binary missing or not in venv's PATH. Verify:

```bash
ssh root@<ip> 'which ffmpeg && which ffprobe && ffmpeg -version | head -1'
```

Fix: install FFmpeg on the host (host distro package or download the BtbN static build to `/usr/local/bin/`).

### Worker stuck `Paused`, deploy verification times out

Mount validation failed. Surface the offending mount:

```bash
py Scripts/SQLScripts/QueryDatabase.py sql \
  "SELECT WorkerName, MountValidationError FROM Workers WHERE WorkerName LIKE '<friendly>-worker-%'"
```

Common cause: NFS mount empty (local filesystem showing through). Fix on the host (`mount -a`, check `/etc/fstab`), then `systemctl restart 'mediavortex-worker@*.service'`.

### Systemd unit crash-looping

```bash
ssh root@<ip> 'journalctl -u mediavortex-worker@1.service --no-pager -n 100'
```

Common causes:
- DB unreachable (`psycopg2.OperationalError`) -- check `10.0.0.15:5432`.
- Venv broken -- reinstall: `rm -rf /opt/mediavortex/host-venv && py deploy/deploy-baremetal-worker.py <friendly>`.
- torch xpu wheel mismatch -- delete `/opt/mediavortex/host-venv` and redeploy.

## Failure Modes

| Failure | Symptom | Resolution |
|---|---|---|
| Intel Arc device missing at boot | `torch.xpu.is_available()` False; `/dev/dri/renderD*` absent | Reseat card; check kernel driver (`dmesg \| grep -iE "xe\|i915"`). |
| PyTorch xpu wheel install fails | `pip install torch==*+xpu` returns 403 or timeout | Retry; check `download.pytorch.org/whl/xpu/` availability. |
| DB unreachable at unit start | `psycopg2.OperationalError` in journalctl, unit restarts | Verify `10.0.0.15:5432` is reachable from the target; check `pg_hba.conf`. |
| NFS mount missing on host | FFmpeg writes fail with ENOENT or EACCES | `mount -a`; verify `/etc/fstab`. |
| Required device not usable by torch | Deploy stops at the required-device check with `[FAIL]`; at runtime an Audio job fails with `DEMUCS_DEVICE_ERROR required device '<cuda\|xpu>' is not usable` | Fix the host; there is no CPU downgrade. Intel Arc: `lspci -vv -s <slot> \| grep 'BAR 2'` must show the full size, not 256MB -- Intel's compute runtime does not enable the card when Resizable BAR is off (BIOS: CSM disabled, Above 4G Decoding enabled, Re-Size BAR Support enabled; intel/compute-runtime issue 872). NVIDIA: userland libraries and loaded kernel module must be the same version (`nvidia-smi`); reboot after any driver upgrade. |

## Seams

| ID | Transition | Producer (writer) | Wire shape | Consumer (reader) expects | Verification |
|---|---|---|---|---|---|
| S1 | `ST3 -> ST4` (sync -> systemd apply) | `StepSyncSource` ships `git archive <sha>` and writes `VERSION` inside the versioned dir | `/opt/mediavortex/src-<sha16>/` = committed tree of `<sha>` + `VERSION` file holding the full sha | The unit's `WorkingDirectory` points at that dir; `Core.CodeVersion.ResolveCodeVersion` reads its `VERSION` at boot (no `.git` on a deployed tree) | `ssh root@<ip> 'cat $(systemctl show -p WorkingDirectory --value <unit>)/VERSION'` equals the deployed sha |
| S2 | `ST5` Workers row check | `WorkerService.flow.md::S1` (worker registration) | `Workers.(WorkerName, Status, FFmpegPath, Version)` | Deploy verification SQL within 90s window | `SELECT Status, FFmpegPath, SUBSTRING(Version,1,7) FROM Workers WHERE WorkerName LIKE '<friendly>-worker-%'` -- Online/Paused, non-NULL FFmpegPath, matching Ver |
| S3 | `ST5` share mappings | `WorkerService.flow.md::S2` (env var -> WorkerShareMappings) | `WorkerShareMappings.(WorkerName, DriveLetter, LocalMountPrefix)` -- 3 rows per worker (T, M, Z) | Used by every read/write of paths inside the process | `SELECT COUNT(*) FROM WorkerShareMappings WHERE WorkerName LIKE '<friendly>-worker-%'` = N_workers * 3 |
| S4 | host mount source-of-truth | Operator writes `infrastructure/terraform/inventory.toml` `fstab_mounts` | TOML config consumed by bare-metal bootstrap script | Systemd `RequiresMountsFor=` and env-var `MEDIAVORTEX_SHARE_MAPPINGS` reference the same paths | Diff systemd unit env against inventory entries -- mount paths match |
| S5 | `ST5 -> ST6` (version assertion) | Deploy script | Exit code 3 if `Workers.Version` (per worker) != stamped SHA from dev HEAD | Operator sees deploy failure; rolls back or retries | Console line `version=<sha7>` on success; exit 3 on mismatch |
| S6 | XPU device -> demucs | Host `/dev/dri/renderD*` + `libze1` + torch xpu wheel | `torch.xpu.is_available() == True`; `torch.xpu.get_device_name(0)` matches inventory GPU | Audio pre-encode pipeline calls `demucs.separate -d xpu` | `ST5` step 4 torch xpu smoke output |
| S7 | `--role` -> ST3/ST4 | `Roles` table in `deploy-baremetal-worker.py` | Per role: `Requirements` (fingerprint + pip), `UnitFile` + `UnitBody`, `IdentityFiles` (`instance-<N>.env` per worker slot / one `server.env`), `Units` to enable | ST3 installs exactly the role's requirement files; ST4 renders and enables exactly the role's units; the server's `DeployHistory` rows (`HostsAttempted='mediavortex-server'`) are excluded from the fleet's PriorSha | `Tests/Contract/TestFarmServer.py::TestHostRoles` |
| S8 | ST7 -> `DeployHistory` | `deploy-server.py` INSERT ... RETURNING Id at start, UPDATE at exit | `DeployHistory.(PriorSha, NewSha, HostsAttempted='mediavortex-server', HostsSucceeded, Outcome IN ('OK','FAILED'), ElapsedSeconds, ErrorMessage)` | `--rollback` reads `PriorSha` of the newest `Outcome='OK'` server row; operator audit | `SELECT Id, Outcome, SUBSTRING(PriorSha,1,8), SUBSTRING(NewSha,1,8), ElapsedSeconds FROM DeployHistory WHERE HostsAttempted='mediavortex-server' ORDER BY Id DESC LIMIT 5` |
| S9 | ST7 restart -> verify | Restarted WebService (`startup.S5`) | `GET http://<server>:5000/api/Version` -> `Data.Sha` | `deploy-server.py` declares success only when `Data.Sha` equals the target sha within 60s; anything else reverts to the prior sha | Deploy console `== SERVER ON <sha8> (DeployHistory Id=<n>) ==`; C6 drill: deploying a sha without `/api/Version` reverts |
| S10 | fleet run -> `DeployHistory` | `deploy-fleet.py` INSERT ... RETURNING Id at start, then sweeps older fleet rows still `RUNNING` to `KILLED`; UPDATE at exit | `DeployHistory.(PriorSha, NewSha, HostsAttempted, HostsSucceeded, Outcome IN ('OK','PARTIAL','FAILED','KILLED'), ElapsedSeconds, ErrorMessage)`; `HostsAttempted` NULL only while `RUNNING` | Next fleet run's PriorSha reads the newest `Outcome='OK'` non-server row; operator audit | `SELECT Id, Outcome, ElapsedSeconds, HostsSucceeded FROM DeployHistory WHERE HostsAttempted IS DISTINCT FROM 'mediavortex-server' ORDER BY Id DESC LIMIT 5` -- no `RUNNING` row older than the newest run |

## Runtime Pipeline (per worker) (`ST6`)

The deploy verifies the worker reaches Online. The per-step behavior that produces Online is owned by `WorkerService/worker-lifecycle.feature.md` and `WorkerService/WorkerService.feature.md`:

| Step | Owner doc | What it produces |
|---|---|---|
| DB connect | `WorkerService.feature.md` crit 1, 7 | psycopg2 pool to `10.0.0.15:5432` |
| Worker identity | -- | `WorkerName = MEDIAVORTEX_WORKER_NAME` from systemd env |
| Register worker | `WorkerService.feature.md` crit 9 | UPSERT into `Workers`; FFmpegPath resolved via `_ResolveBundledOrPathBinary` |
| Register share mappings | -- | UPSERT `WorkerShareMappings` from `MEDIAVORTEX_SHARE_MAPPINGS` |
| Mount validation | `worker-lifecycle.feature.md` crit 20, 21 | Each storage mount checked exists, non-empty, not local-fs |
| Load capabilities | `WorkerService.feature.md` crit 1, 2 | TranscodeEnabled / QualityTestEnabled / ScanEnabled / RemuxEnabled read |
| Crash recovery | `worker-lifecycle.feature.md` crit 10-13 | Orphaned ActiveJobs cleaned, `.ip` files removed |
| Health loop | -- | Heartbeat every 30s |
| Status poll | `worker-lifecycle.feature.md` crit 1-5 | Online/Paused transitions |
| Capability poll | `WorkerService.feature.md` crit 2 | Capability + concurrency changes within 15s |

## Server Release (`ST7`)

```bash
py deploy/release.py                     # the normal release: refuses a dirty tree or HEAD != origin/main, then deploy-server.py, then deploy-fleet.py, all under venv/ python
py deploy/deploy-server.py               # release CI-green origin/main
py deploy/deploy-server.py --sha <sha>   # release a specific commit already on origin/main
py deploy/deploy-server.py --rollback    # re-release the sha the last OK server deploy replaced
```

1. `git fetch origin main`; resolve the target sha. `--sha` must be an ancestor of `origin/main` (only committed main history ships). `--rollback` reads `PriorSha` of the newest `Outcome='OK'` server row (S8); two consecutive rollbacks toggle between the same two shas.
2. Read the running sha from the unit's `WorkingDirectory/VERSION` (empty on first deploy). INSERT the `DeployHistory` row (`Outcome='RUNNING'`).
3. Ship: `deploy-baremetal-worker.py mediavortex-server --role server --sha <target>` (ST3 + ST4), then `systemctl restart mediavortex-server.service`.
4. Verify: poll `GET /api/Version` every second for up to 60s until `Data.Sha` equals the target (S9).
5. Failure at any of 3-4: ship + restart the prior sha the same way, mark the row `FAILED` with both errors, exit 1. Success: mark the row `OK`, print per-step timings, exit 0.

There is no drain (seconds of downtime are acceptable for the server). Background runs the WebService started are cut off by the restart; its scans are marked Stopped by `startup.ST3` on the next start. Workers keep running throughout; they coordinate through the DB, not the WebService (`admin-workers.C8`).

| Failure | Symptom | Resolution |
|---|---|---|
| New sha does not start or does not serve `/api/Version` | `[FAIL] <sha8>: /api/Version did not report ...`; `reverting to <prior8>`; row `FAILED` | `journalctl -u mediavortex-server.service -n 100` on the server; fix forward and redeploy. |
| Revert also fails | Row `FAILED` with `revert to <prior8> FAILED: ...` | Server is down. Check `journalctl`; `--sha <known good>` once the cause is fixed. |
| `--sha` not on main | `[FAIL] <sha8> is not on origin/main` | Push/merge first; the server only runs main history. |
