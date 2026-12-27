# Star Search v0.1 - NEB Planet Hunt

Search for exoplanet candidates in TESS (NASA) data with validation via the GenLayer network.

## What it does

- Downloads TGLC light curves from S3 (STScI)
- Searches for transits using BLS (Box Least Squares)
- Filters candidates (HG and/or ES) using configurable local checks and the KEP1 model (784-vector, 4-bit CNN)
- Submits finalists to GenLayer validators
- Receives verdicts: planet candidate / likely eclipsing binary / blend / already known / not enough data

## Requirements

- Python 3.10+
- Node.js 18+

## Quick Start

~~~bat
pip install -r requirements.txt
python bootstrap_and_diag.py
run_neb_model.bat
~~~

`run_neb_model.bat` opens an interactive menu: choose mode (`both` / `hot_giant` / `earth`), toggle filters, then press `S` to start the loop.

Direct `python neb_hunt.py` also works, but then all filter toggles keep their environment defaults (all ON, mode = both).

First run: ~2-3 hours (stellar radii cache from MAST, ~4,000-5,000 TIC).
Subsequent runs: instant.

## Environment Variables

| Variable | Default | Purpose |
|---|---|---|
| `NEB_MODE` | `both` | `both` / `hot_giant` / `earth` |
| `HG_MIN_MES` | `7.1` | MES threshold for hot giants |
| `ES_MIN_MES` | `7.1` | MES threshold for super-Earths |
| `MAST_SLEEP` | `0.2` | Pause between MAST requests (sec) |
| `MAX_PENDING_ATTEMPTS` | `5` | Retries to the network |
| `MAX_FILES_PER_SECTOR` | `50` | TGLC files per sector per pass |
| `MAX_SECTORS_PER_RUN` | `55` | Sectors per pass |

## NEB_MODE meaning

- `both` - HG (hot giants) and ES (super-Earths) candidates are both checked.
- `hot_giant` - ES candidates are skipped; only HG are checked.
- `earth` - HG candidates are skipped; only ES are checked.

Important: with `NEB_MODE=earth`, `hg_ok` is forced to `False` inside `analyze_tic` - HG candidates never reach `apply_kep1`, regardless of HG filter toggles. Same in reverse for `hot_giant`.

## Filter toggles (run_neb_model.bat menu)

All toggles default to ON (all local strict checks enabled).

### HG (hot giant) - master switch: `HG_ENABLE_HARD_FILTERS`

| Toggle | Rejects |
|---|---|
| `HG_ENABLE_DEPTH_CAP` | depth > 5% (eclipsing binary) |
| `HG_ENABLE_RP_CAP` | Rp > 15 R_E (brown dwarf / star); if star radius unknown - depth > 3% |
| `HG_ENABLE_WUMA_CHECK` | P < 1.2 d + depth > 1% (contact binary / W UMa) |
| `HG_ENABLE_PSF_CHECK` | PSF / aperture depth ratio < 0.5 |
| `HG_ENABLE_ODD_EVEN_CHECK` | odd-even sigma > 2.5 |
| `HG_ENABLE_MULTI_SECTOR` | try confirmation from another sector if PSF < 0.5 |

### ES (super-Earth) - master switch: `ES_ENABLE_STRICT_FILTERS`

| Toggle | Rejects |
|---|---|
| `ES_ENABLE_KEP1_CHECK` | KEP1 label != 1 |
| `ES_ENABLE_PSF_CHECK` | PSF / aperture depth ratio < 0.5 |
| `ES_ENABLE_ODD_EVEN_CHECK` | odd-even sigma > 2.5 |

## Recommended configurations

| Goal | Settings |
|---|---|
| Balanced (default) | `NEB_MODE=both`, `HG_ENABLE_HARD_FILTERS=1`, `ES_ENABLE_STRICT_FILTERS=1` |
| Only planet candidates that pass strict local checks | `both`, all ON |
| Only ES, rely on validators | `NEB_MODE=earth`, `ES_ENABLE_STRICT_FILTERS=0` |
| Only HG, rely on validators | `NEB_MODE=hot_giant`, `HG_ENABLE_HARD_FILTERS=0` |
| Everything to validators | `both`, both masters `0` |

Warning: with `both` + `HG_ENABLE_HARD_FILTERS=0`, HG candidates (depth 5-8%, brown dwarfs, W UMa) will flood the network and burn gas on `MAJORITY_DISAGREE`. Only useful for testing.

## Important Notes

### MAJORITY_DISAGREE is not a rejection

`MAJORITY_DISAGREE` means the validators did not reach consensus (usually because an external archive answered differently or timed out for some validators). The verdict is **not stored** in the registry - no points, no penalty. The transaction is finalized, but nothing is written. Check the explorer later; a late verdict sometimes appears:

https://neuralenginebyte.org/#/explorer

The current `neb_hunt.py` classifies verdicts as:

- `agree` -> `ok`, TIC added to `seen`
- `disagree` -> `skip`, TIC added to `seen` (no automatic retry - previous versions retried and burned gas)
- `transient` (JSON decode / timeout / rate limit) -> retried via `pending_retries.json` up to `MAX_PENDING_ATTEMPTS`

### Star radius cache

Stellar radii are fetched from MAST (TIC catalog). Network errors are not cached as `None` - the next pass retries. Only a definitive "no such star / no radius in catalog" answer is cached as `None`. This prevents permanent `Rp=None` from transient MAST failures.

## Points per Verdict

| Verdict | Points |
|---|---|
| planet candidate | 10 |
| likely eclipsing binary | 3 |
| blend / already known | 1 |
| not enough data | 0 |

## Checking Results

`hunt.py` lives in `.agents/skills/planet-hunt/scripts/`:

~~~bat
python .agents\skills\planet-hunt\scripts\hunt.py show
python .agents\skills\planet-hunt\scripts\hunt.py score
python .agents\skills\planet-hunt\scripts\hunt.py board
~~~

Or run from that folder:

~~~bat
cd .agents\skills\planet-hunt\scripts
python hunt.py show
~~~

## Auxiliary scripts

- `manual_submit.py` / `manual_submit.bat` - resend candidates that did not pass through the pipeline
- `fix_bls_cache.py` / `fix_bls_cache.bat` - clean corrupt entries in `bls_cache.json`
- `inspect_survivors.py` - inspect earth-like candidates in `bls_cache.json`
- `diag2.py` - TGLC S3 path diagnostics for one star
- `bootstrap_and_diag.py` - download `SKILL.md`, `hunt.py`, `tess.bin` and print diagnostics

## Links

- NEB: https://github.com/SilasEigen/neb
- Science: https://neuralenginebyte.org/science
- GenLayer: https://genlayer.com
- Explorer: https://neuralenginebyte.org/#/explorer