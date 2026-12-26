@echo off
cd /d "%~dp0"

:: Mode: hot_giant | earth | both
set NEB_MODE=both

:: Hot giant (base filter)
set HG_MIN_MES=7.1
set HG_MIN_TRANSITS=3
set HG_DEPTH_MIN_PPM=3000
set HG_DEPTH_MAX_PPM=100000
set HG_PERIOD_MIN_D=0.7
set HG_PERIOD_MAX_D=15.0

:: Hot giant (validator-mirror hard filters)
set HG_MAX_DEPTH_PPM=50000
set HG_MAX_RP_RE=15.0
set HG_WUMA_PERIOD_MAX_D=1.2
set HG_WUMA_MIN_DEPTH_PPM=10000
set HG_PSF_RATIO_MIN=0.5
set HG_ODD_EVEN_MAX_SIGMA=2.5
set HG_MS_DEPTH_TOL=2.0
set HG_MS_PSF_MIN=0.3
set HG_MS_PERIOD_TOL=0.05

:: Earth/super-earth
set ES_MIN_MES=7.1
set ES_MIN_TRANSITS=3
set ES_RP_MIN_RE=0.5
set ES_RP_MAX_RE=4.0
set ES_PERIOD_MIN_D=0.7
set ES_PERIOD_MAX_D=9.0
set ES_RSTAR_MAX_RSUN=0.9
set ES_PSF_RATIO_MIN=0.5
set ES_ODD_EVEN_MAX_SIGMA=2.5
set ES_DEPTH_HARD_MAX_PPM=50000

:: Common
set MAX_FILES_PER_SECTOR=50
set MAX_SECTORS_PER_RUN=55
set SUBMIT_SLEEP=3
set MAX_PENDING_ATTEMPTS=5
set BATCH_SIZE=25
set PENDING_COOLDOWN=3600
set MAST_SLEEP=0.2

:loop
echo ============================================
echo NEB LOOP (mode: %NEB_MODE%)
echo ============================================
python -u neb_hunt.py
if errorlevel 1 (
  echo [WARN] neb_hunt failed, cooldown 10s
  timeout /t 10 /nobreak >nul
)
timeout /t 5 /nobreak >nul
goto :loop