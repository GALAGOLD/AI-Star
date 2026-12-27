@echo off
chcp 65001 >nul
cd /d "%~dp0"

:: Mode: hot_giant | earth | both
set NEB_MODE=earth

:: ---- FILTER TOGGLES (1 = enabled, 0 = disabled) ----
set HG_ENABLE_HARD_FILTERS=0
set ES_ENABLE_STRICT_FILTERS=0

set HG_ENABLE_DEPTH_CAP=0
set HG_ENABLE_RP_CAP=0
set HG_ENABLE_WUMA_CHECK=0
set HG_ENABLE_PSF_CHECK=0
set HG_ENABLE_ODD_EVEN_CHECK=0
set HG_ENABLE_MULTI_SECTOR=0

set ES_ENABLE_KEP1_CHECK=0
set ES_ENABLE_PSF_CHECK=0
set ES_ENABLE_ODD_EVEN_CHECK=0

:: ---- HG thresholds ----
set HG_MIN_MES=7.1
set HG_MIN_TRANSITS=3
set HG_DEPTH_MIN_PPM=3000
set HG_DEPTH_MAX_PPM=100000
set HG_PERIOD_MIN_D=0.7
set HG_PERIOD_MAX_D=15.0

set HG_MAX_DEPTH_PPM=50000
set HG_MAX_RP_RE=15.0
set HG_UNKNOWN_RP_MAX_DEPTH_PPM=30000
set HG_WUMA_PERIOD_MAX_D=1.2
set HG_WUMA_MIN_DEPTH_PPM=10000
set HG_PSF_RATIO_MIN=0.5
set HG_ODD_EVEN_MAX_SIGMA=2.5
set HG_MS_DEPTH_TOL=2.0
set HG_MS_PSF_MIN=0.3
set HG_MS_PERIOD_TOL=0.05

:: ---- ES thresholds ----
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

:: ---- Common ----
set MAX_FILES_PER_SECTOR=50
set MAX_SECTORS_PER_RUN=55
set SUBMIT_SLEEP=3
set MAX_PENDING_ATTEMPTS=5
set BATCH_SIZE=25
set PENDING_COOLDOWN=3600
set MAST_SLEEP=0.2

:: Skip menu if launched with --auto
if /i "%1"=="--auto" goto :loop

:menu
cls
set "V_HG=OFF"
if "%HG_ENABLE_HARD_FILTERS%"=="1" set "V_HG=ON"
set "V_ES=OFF"
if "%ES_ENABLE_STRICT_FILTERS%"=="1" set "V_ES=ON"
set "V_DEPTH=OFF"
if "%HG_ENABLE_DEPTH_CAP%"=="1" set "V_DEPTH=ON"
set "V_RP=OFF"
if "%HG_ENABLE_RP_CAP%"=="1" set "V_RP=ON"
set "V_WUMA=OFF"
if "%HG_ENABLE_WUMA_CHECK%"=="1" set "V_WUMA=ON"
set "V_PSF=OFF"
if "%HG_ENABLE_PSF_CHECK%"=="1" set "V_PSF=ON"
set "V_OE=OFF"
if "%HG_ENABLE_ODD_EVEN_CHECK%"=="1" set "V_OE=ON"
set "V_MS=OFF"
if "%HG_ENABLE_MULTI_SECTOR%"=="1" set "V_MS=ON"
set "V_EKEP1=OFF"
if "%ES_ENABLE_KEP1_CHECK%"=="1" set "V_EKEP1=ON"
set "V_EPSF=OFF"
if "%ES_ENABLE_PSF_CHECK%"=="1" set "V_EPSF=ON"
set "V_EOE=OFF"
if "%ES_ENABLE_ODD_EVEN_CHECK%"=="1" set "V_EOE=ON"

echo ============================================================
echo   NEB HUNT - FILTER CONFIGURATION
echo ============================================================
echo   Current mode: %NEB_MODE%
echo ------------------------------------------------------------
echo   0. Toggle NEB_MODE         [both / hot_giant / earth]
echo ------------------------------------------------------------
echo   1. HG hard filters         [%V_HG%]   (master switch)
echo   2. ES strict filters       [%V_ES%]   (master switch)
echo ------------------------------------------------------------
echo   3. HG depth cap ^>5%%       [%V_DEPTH%]
echo   4. HG Rp cap ^>15 R_E      [%V_RP%]
echo   5. HG W UMa check          [%V_WUMA%]
echo   6. HG PSF check ^>=0.5     [%V_PSF%]
echo   7. HG odd-even check       [%V_OE%]
echo   8. HG multi-sector         [%V_MS%]
echo   9. ES KEP1 check (label=1) [%V_EKEP1%]
echo  10. ES PSF check            [%V_EPSF%]
echo  11. ES odd-even check       [%V_EOE%]
echo ------------------------------------------------------------
echo   S. START LOOP
echo   Q. EXIT
echo ============================================================
set "choice="
set /p choice="Select an option: "

if /i "%choice%"=="0" (
    if "%NEB_MODE%"=="both" set NEB_MODE=hot_giant
    if "%NEB_MODE%"=="hot_giant" set NEB_MODE=earth
    if "%NEB_MODE%"=="earth" set NEB_MODE=both
    if "%NEB_MODE%"=="" set NEB_MODE=both
    goto :menu
)
if "%choice%"=="1" (
    if "%HG_ENABLE_HARD_FILTERS%"=="1" (set HG_ENABLE_HARD_FILTERS=0) else (set HG_ENABLE_HARD_FILTERS=1)
    goto :menu
)
if "%choice%"=="2" (
    if "%ES_ENABLE_STRICT_FILTERS%"=="1" (set ES_ENABLE_STRICT_FILTERS=0) else (set ES_ENABLE_STRICT_FILTERS=1)
    goto :menu
)
if "%choice%"=="3" (
    if "%HG_ENABLE_DEPTH_CAP%"=="1" (set HG_ENABLE_DEPTH_CAP=0) else (set HG_ENABLE_DEPTH_CAP=1)
    goto :menu
)
if "%choice%"=="4" (
    if "%HG_ENABLE_RP_CAP%"=="1" (set HG_ENABLE_RP_CAP=0) else (set HG_ENABLE_RP_CAP=1)
    goto :menu
)
if "%choice%"=="5" (
    if "%HG_ENABLE_WUMA_CHECK%"=="1" (set HG_ENABLE_WUMA_CHECK=0) else (set HG_ENABLE_WUMA_CHECK=1)
    goto :menu
)
if "%choice%"=="6" (
    if "%HG_ENABLE_PSF_CHECK%"=="1" (set HG_ENABLE_PSF_CHECK=0) else (set HG_ENABLE_PSF_CHECK=1)
    goto :menu
)
if "%choice%"=="7" (
    if "%HG_ENABLE_ODD_EVEN_CHECK%"=="1" (set HG_ENABLE_ODD_EVEN_CHECK=0) else (set HG_ENABLE_ODD_EVEN_CHECK=1)
    goto :menu
)
if "%choice%"=="8" (
    if "%HG_ENABLE_MULTI_SECTOR%"=="1" (set HG_ENABLE_MULTI_SECTOR=0) else (set HG_ENABLE_MULTI_SECTOR=1)
    goto :menu
)
if "%choice%"=="9" (
    if "%ES_ENABLE_KEP1_CHECK%"=="1" (set ES_ENABLE_KEP1_CHECK=0) else (set ES_ENABLE_KEP1_CHECK=1)
    goto :menu
)
if "%choice%"=="10" (
    if "%ES_ENABLE_PSF_CHECK%"=="1" (set ES_ENABLE_PSF_CHECK=0) else (set ES_ENABLE_PSF_CHECK=1)
    goto :menu
)
if "%choice%"=="11" (
    if "%ES_ENABLE_ODD_EVEN_CHECK%"=="1" (set ES_ENABLE_ODD_EVEN_CHECK=0) else (set ES_ENABLE_ODD_EVEN_CHECK=1)
    goto :menu
)
if /i "%choice%"=="s" goto :loop
if /i "%choice%"=="q" exit /b
goto :menu

:loop
echo ============================================
echo NEB LOOP (mode: %NEB_MODE%)
echo HG hard filters: %HG_ENABLE_HARD_FILTERS% ^| ES strict filters: %ES_ENABLE_STRICT_FILTERS%
echo ============================================
python -u neb_hunt.py
if errorlevel 1 (
  echo [WARN] neb_hunt failed, cooldown 10s
  timeout /t 10 /nobreak >nul
)
timeout /t 5 /nobreak >nul
goto :loop