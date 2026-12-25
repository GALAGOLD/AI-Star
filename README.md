tar Search v0.1 — NEB Planet Hunt
Search for exoplanet candidates in TESS (NASA) data with validation via the GenLayer network.
What it does
Downloads TGLC light curves from S3 (STScI)
Searches for transits using BLS (Box Least Squares)
Filters candidates using the KEP1 model (784-vector, 4-bit CNN)
Submits finalists to GenLayer validators
Receives verdicts: planet candidate / blend / eclipsing binary
Requirements
Python 3.10+
Node.js 18+
Quick Start
pip install -r requirements.txt
python bootstrap_and_diag.py    # setup: hunt.py + tess.bin
python neb_hunt.py              # main pipeline
First run: ~2-3 hours (populating stellar radii cache from MAST).
Subsequent runs: instant (cache is already built).
Environment Variables
Variable
Default
Purpose
NEB_MODE
both
both / hg / es
HG_MIN_MES
7.1
MES threshold for hot giants
ES_MIN_MES
6.5
MES threshold for super-Earths
MAST_SLEEP
0.2
Pause between MAST requests (sec)
MAX_PENDING_ATTEMPTS
5
Retries to the network
Project Structure
1├── neb_hunt.py              # main pipeline
2├── neb_runner.js            # KEP1 model runner
3├── neb-model.js             # model logic
4├── tess.bin                 # model weights
5├── hunt.py                  # submission to GenLayer validators
6├── bootstrap_and_diag.py    # environment setup
7├── inspect_survivors.py     # candidate analysis
8└── data/                    # created automatically
Important Notes
MAJORITY_DISAGREE ≠ Network Rejection
hunt.py waits for a verdict for 10 minutes. GenLayer finalizes transactions in ~30 minutes.
If Python shows DISAGREE, it's just a timeout, not a rejection.
Check the dashboard: https://neuralenginebyte.org/#/explorer
Points per Verdict
Verdict
Points
planet candidate
10
likely eclipsing binary
3
blend / already known
1
not enough data
0
Checking Results
bash

123
Links
NEB: https://github.com/SilasEigen/neb
Science: https://neuralenginebyte.org/science
GenLayer: https://genlayer.com
Explorer: https://neuralenginebyte.org/#/explorer

