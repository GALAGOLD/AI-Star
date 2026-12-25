# Star Search v0.1 — NEB Planet Hunt

Search for exoplanet candidates in TESS (NASA) data with validation via the GenLayer network.

## What it does

1. Downloads TGLC light curves from S3 (STScI)
2. Searches for transits using BLS (Box Least Squares)
3. Filters candidates using the KEP1 model (784-vector, 4-bit CNN)
4. Submits finalists to GenLayer validators
5. Receives verdicts: planet candidate / blend / eclipsing binary

## Requirements

- Python 3.10+
- Node.js 18+

## Quick Start

pip install -r requirements.txt
python bootstrap_and_diag.py
python neb_hunt.py

First run: ~2-3 hours (stellar radii cache from MAST). Subsequent runs: instant.

## Environment Variables

| Variable | Default | Purpose |
|---|---|---|
| NEB_MODE | both | both / hg / es |
| HG_MIN_MES | 7.1 | MES threshold for hot giants |
| ES_MIN_MES | 6.5 | MES threshold for super-Earths |
| MAST_SLEEP | 0.2 | Pause between MAST requests (sec) |
| MAX_PENDING_ATTEMPTS | 5 | Retries to the network |

## Important Notes

### MAJORITY_DISAGREE is not a network rejection

hunt.py waits for a verdict for 10 minutes. GenLayer finalizes in ~30 minutes.
If Python shows DISAGREE, it is a timeout, not a rejection.
Check the dashboard: https://neuralenginebyte.org/#/explorer

### Points per Verdict

| Verdict | Points |
|---|---|
| planet candidate | 10 |
| likely eclipsing binary | 3 |
| blend / already known | 1 |
| not enough data | 0 |

### Checking Results

python hunt.py show
python hunt.py score
python hunt.py board

## Links

- NEB: https://github.com/SilasEigen/neb
- Science: https://neuralenginebyte.org/science
- GenLayer: https://genlayer.com
- Explorer: https://neuralenginebyte.org/#/explorer
