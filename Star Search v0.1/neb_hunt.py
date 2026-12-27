"""
NEB HUNT — adaptive (hot giant + earth/super-earth), batched, MES-corrected.

Fixes:
  Silas review:
    - detrend_and_bls: np.minimum(y, 5*mad) — dips preserved (np.clip cut them)
    - BLS uses dy = 1.4826 * mad — MES matches contract scale (was ~1.5x inflated)
    - ES_MIN_MES = 7.1 (contract)
    - sky.json re-downloaded on each run
    - legacy bls_cache entries without mes_v2 are recomputed once
  HG validator-mirror (0.9):
    - depth > 5% rejected (EB)
    - Rp > 15 R_E rejected (brown dwarf / star)
    - W UMa: P < 1.2d + depth > 1% rejected (contact binary)
    - PSF ratio >= 0.5 or multi-sector consistency required before submit
    - odd-even sigma <= 2.5 required before submit
  Pending:
    - final disagree -> skip (was retrying and burning gas)
  Star cache:
    - do NOT cache None on network error; None only when MAST definitively
      answered "no star / no radius".
    - safe type check against corrupt (dict/bool) entries.
  Filter toggles:
    - all filters can be disabled via env vars set in run_neb_model.bat
    - NEB_MODE now actually gates HG vs ES candidates
    - ES KEP1 gate is togglable (ES_ENABLE_KEP1_CHECK)
"""
import os, re, sys, json, time, glob, math, subprocess
import requests
import numpy as np
import pandas as pd
from astropy.io import fits
from astropy.timeseries import BoxLeastSquares
import xml.etree.ElementTree as ET

try:
    from astroquery.mast import Catalogs
    HAVE_ASTROQUERY = True
except ImportError:
    HAVE_ASTROQUERY = False

BASE = os.path.dirname(os.path.abspath(__file__))
DATA_DIR = os.path.join(BASE, "data")
TGLC_DIR = os.path.join(DATA_DIR, "tglc")
os.makedirs(DATA_DIR, exist_ok=True)
os.makedirs(TGLC_DIR, exist_ok=True)

NEB_MODE = os.environ.get("NEB_MODE", "both").lower()
SKY_PATH = os.path.join(DATA_DIR, "sky.json")
SEEN_PATH = os.path.join(DATA_DIR, f"seen_tics_neb_{NEB_MODE}.json")
BLS_CACHE_PATH = os.path.join(DATA_DIR, "bls_cache.json")
TGLC_CACHE_PATH = os.path.join(DATA_DIR, "tglc_cache.json")
S3_STATE_PATH = os.path.join(DATA_DIR, "s3_state.json")
PENDING_PATH = os.path.join(DATA_DIR, "pending_retries.json")
INPUT_JSON = os.path.join(DATA_DIR, "neb_input.json")
OUTPUT_JSON = os.path.join(DATA_DIR, "neb_output.json")
LOG_PATH = os.path.join(DATA_DIR, "submit_log.json")
STAR_CACHE_PATH = os.path.join(DATA_DIR, "star_cache.json")
EARTH_LOG = os.path.join(DATA_DIR, "earth_candidates.json")
HG_LOG = os.path.join(DATA_DIR, "hot_giant_candidates.json")

HUNT_PATH = os.environ.get("HUNT_PATH", os.path.join(BASE, ".agents", "skills", "planet-hunt", "scripts", "hunt.py"))
RUNNER_PATH = os.path.join(BASE, "neb_runner.js")
S3_BASE = "https://stpubdata.s3.amazonaws.com"
TGLC_PREFIX = "mast/hlsp/tglc"

HG_MIN_MES = float(os.environ.get("HG_MIN_MES", "7.1"))
HG_MIN_TRANSITS = int(os.environ.get("HG_MIN_TRANSITS", "3"))
HG_DEPTH_MIN_PPM = float(os.environ.get("HG_DEPTH_MIN_PPM", "3000"))
HG_DEPTH_MAX_PPM = float(os.environ.get("HG_DEPTH_MAX_PPM", "100000"))
HG_PERIOD_MIN_D = float(os.environ.get("HG_PERIOD_MIN_D", "0.7"))
HG_PERIOD_MAX_D = float(os.environ.get("HG_PERIOD_MAX_D", "15.0"))

HG_MAX_DEPTH_PPM = float(os.environ.get("HG_MAX_DEPTH_PPM", "50000"))
HG_MAX_RP_RE = float(os.environ.get("HG_MAX_RP_RE", "15.0"))
HG_UNKNOWN_RP_MAX_DEPTH_PPM = float(os.environ.get("HG_UNKNOWN_RP_MAX_DEPTH_PPM", "30000"))
HG_WUMA_PERIOD_MAX_D = float(os.environ.get("HG_WUMA_PERIOD_MAX_D", "1.2"))
HG_WUMA_MIN_DEPTH_PPM = float(os.environ.get("HG_WUMA_MIN_DEPTH_PPM", "10000"))
HG_PSF_RATIO_MIN = float(os.environ.get("HG_PSF_RATIO_MIN", "0.5"))
HG_ODD_EVEN_MAX_SIGMA = float(os.environ.get("HG_ODD_EVEN_MAX_SIGMA", "2.5"))
HG_MS_DEPTH_TOL = float(os.environ.get("HG_MS_DEPTH_TOL", "2.0"))
HG_MS_PSF_MIN = float(os.environ.get("HG_MS_PSF_MIN", "0.3"))
HG_MS_PERIOD_TOL = float(os.environ.get("HG_MS_PERIOD_TOL", "0.05"))

# ---- Filter toggles ----
HG_ENABLE_HARD_FILTERS = os.environ.get("HG_ENABLE_HARD_FILTERS", "1") == "1"
HG_ENABLE_DEPTH_CAP = HG_ENABLE_HARD_FILTERS and os.environ.get("HG_ENABLE_DEPTH_CAP", "1") == "1"
HG_ENABLE_RP_CAP = HG_ENABLE_HARD_FILTERS and os.environ.get("HG_ENABLE_RP_CAP", "1") == "1"
HG_ENABLE_WUMA_CHECK = HG_ENABLE_HARD_FILTERS and os.environ.get("HG_ENABLE_WUMA_CHECK", "1") == "1"
HG_ENABLE_PSF_CHECK = HG_ENABLE_HARD_FILTERS and os.environ.get("HG_ENABLE_PSF_CHECK", "1") == "1"
HG_ENABLE_ODD_EVEN_CHECK = HG_ENABLE_HARD_FILTERS and os.environ.get("HG_ENABLE_ODD_EVEN_CHECK", "1") == "1"
HG_ENABLE_MULTI_SECTOR = HG_ENABLE_HARD_FILTERS and os.environ.get("HG_ENABLE_MULTI_SECTOR", "1") == "1"

ES_MIN_MES = float(os.environ.get("ES_MIN_MES", "7.1"))
ES_MIN_TRANSITS = int(os.environ.get("ES_MIN_TRANSITS", "3"))
ES_RP_MIN_RE = float(os.environ.get("ES_RP_MIN_RE", "0.5"))
ES_RP_MAX_RE = float(os.environ.get("ES_RP_MAX_RE", "4.0"))
ES_PERIOD_MIN_D = float(os.environ.get("ES_PERIOD_MIN_D", "0.7"))
ES_PERIOD_MAX_D = float(os.environ.get("ES_PERIOD_MAX_D", "9.0"))
ES_RSTAR_MAX_RSUN = float(os.environ.get("ES_RSTAR_MAX_RSUN", "0.9"))
ES_PSF_RATIO_MIN = float(os.environ.get("ES_PSF_RATIO_MIN", "0.5"))
ES_ODD_EVEN_MAX_SIGMA = float(os.environ.get("ES_ODD_EVEN_MAX_SIGMA", "2.5"))
ES_DEPTH_HARD_MAX_PPM = float(os.environ.get("ES_DEPTH_HARD_MAX_PPM", "50000"))

ES_ENABLE_STRICT_FILTERS = os.environ.get("ES_ENABLE_STRICT_FILTERS", "1") == "1"
ES_ENABLE_PSF_CHECK = ES_ENABLE_STRICT_FILTERS and os.environ.get("ES_ENABLE_PSF_CHECK", "1") == "1"
ES_ENABLE_ODD_EVEN_CHECK = ES_ENABLE_STRICT_FILTERS and os.environ.get("ES_ENABLE_ODD_EVEN_CHECK", "1") == "1"
ES_ENABLE_KEP1_CHECK = ES_ENABLE_STRICT_FILTERS and os.environ.get("ES_ENABLE_KEP1_CHECK", "1") == "1"

MAX_FILES_PER_SECTOR = int(os.environ.get("MAX_FILES_PER_SECTOR", "50"))
MAX_SECTORS_PER_RUN = int(os.environ.get("MAX_SECTORS_PER_RUN", "55"))
SUBMIT_SLEEP = float(os.environ.get("SUBMIT_SLEEP", "3"))
MAX_PENDING_ATTEMPTS = int(os.environ.get("MAX_PENDING_ATTEMPTS", "5"))
BATCH_SIZE = int(os.environ.get("BATCH_SIZE", "25"))
PENDING_COOLDOWN = float(os.environ.get("PENDING_COOLDOWN", "3600"))
MAST_SLEEP = float(os.environ.get("MAST_SLEEP", "0.2"))

GLOBAL_BINS = 583
LOCAL_BINS = 201
R_SUN_KM = 696340.0
R_EARTH_KM = 6371.0
RSUN_OVER_REARTH = R_SUN_KM / R_EARTH_KM
MAD_TO_SIGMA = 1.4826


def log(msg):
    print(str(msg), flush=True)


def read_json(path, default=None):
    if not os.path.exists(path):
        return default
    try:
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return default


def write_json(path, obj):
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(obj, f)
        f.flush()
        os.fsync(f.fileno())
    os.replace(tmp, path)


def ensure_sky():
    try:
        r = requests.get("https://neuralenginebyte.org/science/sky.json", timeout=60)
        r.raise_for_status()
        os.makedirs(DATA_DIR, exist_ok=True)
        with open(SKY_PATH, "wb") as f:
            f.write(r.content)
        log(f"[sky] downloaded {len(r.content)} bytes")
    except Exception as e:
        log(f"[sky] download failed: {e} (using cached file if any)")


def load_sky_tics():
    d = read_json(SKY_PATH, [])
    tics = set()
    def walk(o):
        if isinstance(o, dict):
            if "tic" in o:
                tics.add(str(o["tic"]))
            for v in o.values():
                if isinstance(v, (dict, list)):
                    walk(v)
        elif isinstance(o, list):
            for v in o:
                if isinstance(v, (dict, list)):
                    walk(v)
                elif isinstance(v, (str, int)):
                    tics.add(str(v))
    walk(d)
    return tics


def load_seen():
    d = read_json(SEEN_PATH, [])
    return set(str(x) for x in d) if isinstance(d, list) else set()


def save_seen(s):
    write_json(SEEN_PATH, sorted(s))


def load_cache(p):
    d = read_json(p, {})
    return d if isinstance(d, dict) else {}


def save_cache(p, o):
    write_json(p, o)


# ================= Star radius =================

def get_star_radius(tic, star_cache):
    key = str(tic)
    if key in star_cache:
        v = star_cache[key]
        if isinstance(v, (int, float)) and not isinstance(v, bool) and v > 0:
            return float(v)
        return None
    if not HAVE_ASTROQUERY:
        return None
    try:
        res = Catalogs.query_criteria(catalog="Tic", ID=int(tic)).to_pandas()
        if len(res) == 0:
            star_cache[key] = None
            return None
        rad = res.iloc[0].get("rad", None)
        if rad is None or not np.isfinite(rad) or rad <= 0:
            star_cache[key] = None
            return None
        star_cache[key] = float(rad)
        return float(rad)
    except Exception:
        return None


def prepopulate_star_cache(bls_cache, star_cache):
    if not HAVE_ASTROQUERY:
        log("[star-prepopulate] astroquery not available, skipping")
        return
    tics_to_check = set()
    for k, v in bls_cache.items():
        if not isinstance(v, dict) or not v.get("ok"):
            continue
        depth = float(v.get("depth", 0)) * 1e6
        mes = float(v.get("mes", 0))
        tr = int(v.get("transits", 0))
        period = float(v.get("period", 0))
        if (depth <= ES_DEPTH_HARD_MAX_PPM
                and ES_PERIOD_MIN_D <= period <= ES_PERIOD_MAX_D
                and mes >= ES_MIN_MES and tr >= ES_MIN_TRANSITS):
            parts = k.split("|")
            if parts and parts[0].isdigit() and parts[0] not in star_cache:
                tics_to_check.add(parts[0])
    if not tics_to_check:
        log(f"[star-prepopulate] nothing to fetch (cached={len(star_cache)})")
        return
    tics_list = sorted(tics_to_check)
    log(f"[star-prepopulate] fetching {len(tics_list)} TICs one-by-one "
        f"(cached={len(star_cache)}, sleep={MAST_SLEEP}s)")
    error_streak = 0
    for i, tic in enumerate(tics_list):
        try:
            res = Catalogs.query_criteria(catalog="Tic", ID=int(tic)).to_pandas()
            if len(res) > 0:
                rad = res.iloc[0].get("rad", None)
                star_cache[tic] = float(rad) if (rad is not None and np.isfinite(rad) and rad > 0) else None
            else:
                star_cache[tic] = None
            error_streak = 0
        except Exception as e:
            error_streak += 1
            log(f"[star-prepopulate] TIC {tic} error (streak={error_streak}): {e}")
            if error_streak >= 10:
                log("[star-prepopulate] too many errors, sleeping 30s")
                time.sleep(30)
                error_streak = 0
        if (i + 1) % 50 == 0 or (i + 1) == len(tics_list):
            log(f"[star-prepopulate] {i + 1}/{len(tics_list)} done, cached={len(star_cache)}")
        time.sleep(MAST_SLEEP)
    save_cache(STAR_CACHE_PATH, star_cache)
    log(f"[star-prepopulate] finished, cached={len(star_cache)}")


# ================= TGLC =================

def read_tglc_full(path):
    try:
        with fits.open(path) as hdul:
            hdr = hdul[0].header
            tic = int(hdr.get("TICID", 0))
            if tic <= 0:
                return None
            sector = int(hdr.get("SECTOR", 0))
            cam = int(hdr.get("CAMERA", 0))
            ccd = int(hdr.get("CCD", 0))
            table = hdul[1].data
            cols = [c.name for c in hdul[1].columns]
            if "cal_aper_flux" not in cols:
                return None
            t = np.array(table["time"], dtype=np.float64)
            f_aper = np.array(table["cal_aper_flux"], dtype=np.float64)
            f_psf = (np.array(table["cal_psf_flux"], dtype=np.float64)
                     if "cal_psf_flux" in cols else None)
            tess_flags = (np.array(table["TESS_flags"]) if "TESS_flags" in cols else np.zeros_like(t))
            tglc_flags = (np.array(table["TGLC_flags"]) if "TGLC_flags" in cols else np.zeros_like(t))
            mask = (tess_flags == 0) & (tglc_flags == 0) & np.isfinite(t) & np.isfinite(f_aper)
            if f_psf is not None:
                mask = mask & np.isfinite(f_psf)
            t = t[mask]
            f_aper = f_aper[mask]
            if f_psf is not None:
                f_psf = f_psf[mask]
            if len(t) < 50:
                return None
            med = np.median(f_aper)
            if abs(med) > 1e-12:
                f_aper = f_aper / med
            if f_psf is not None:
                med_psf = np.median(f_psf)
                if abs(med_psf) > 1e-12:
                    f_psf = f_psf / med_psf
            return tic, sector, cam, ccd, t, f_aper, f_psf
    except Exception:
        return None


# ================= BLS =================

def detrend_and_bls(time, flux, min_transits=3):
    mask = np.isfinite(time) & np.isfinite(flux)
    time = np.asarray(time, dtype=np.float64)[mask]
    flux = np.asarray(flux, dtype=np.float64)[mask]
    if len(time) < 50:
        return None
    order = np.argsort(time)
    time, flux = time[order], flux[order]
    med = np.median(flux)
    if abs(med) < 1e-12:
        med = 1.0
    y = flux / med - 1.0
    dt = float(np.median(np.diff(time))) if len(time) > 1 else 0.02
    window = max(11, int(0.5 / max(dt, 1e-4)))
    if window % 2 == 0:
        window += 1
    trend = pd.Series(y).rolling(window=window, center=True, min_periods=1).median().values
    y = y - trend
    mad = float(np.median(np.abs(y - np.median(y))))
    if mad < 1e-9:
        mad = float(np.std(y))
    if mad < 1e-9:
        return None
    y = np.minimum(y, 5.0 * mad)
    t_span = float(time[-1] - time[0])
    max_period = min(20.0, t_span / max(min_transits, 2))
    if max_period <= 0.3:
        return None
    periods = np.linspace(0.3, max_period, 2000)
    durations = np.array([0.02, 0.04, 0.06, 0.08, 0.1, 0.15])
    durations = durations[durations < min(0.5 * periods[0], 0.25)]
    if len(durations) == 0:
        durations = np.array([0.01])
    try:
        bls = BoxLeastSquares(time, y, dy=np.full_like(y, MAD_TO_SIGMA * mad))
        res = bls.power(periods, durations)
        idx = int(np.argmax(res.power))
        period = float(res.period[idx])
        depth = float(res.depth[idx])
        duration = float(res.duration[idx]) if hasattr(res, "duration") else float(durations[0])
        mes = (float(res.depth_snr[idx]) if hasattr(res, "depth_snr")
               else float(res.power[idx] / max(MAD_TO_SIGMA * mad, 1e-9)))
        transits = int(np.floor(t_span / period)) if period > 0 else 0
        if not np.isfinite(period) or period <= 0:
            return None
        return time, y, mad, period, duration, depth, mes, transits
    except Exception:
        return None


def multi_sector_bls(paths, min_transits=3):
    all_t, all_y, all_mad = [], [], []
    for path in paths:
        res = read_tglc_full(path)
        if res is None:
            continue
        tic, sector, cam, ccd, t, f_aper, f_psf = res
        bls_res = detrend_and_bls(t, f_aper, min_transits)
        if bls_res is None:
            continue
        time_arr, y, mad, _, _, _, _, _ = bls_res
        all_t.append(time_arr)
        all_y.append(y)
        all_mad.append(mad)
    if len(all_t) < 2:
        return None
    t = np.concatenate(all_t)
    y = np.concatenate(all_y)
    mad = float(np.median(all_mad))
    if mad < 1e-9:
        return None
    order = np.argsort(t)
    t, y = t[order], y[order]
    t_span = float(t[-1] - t[0])
    max_period = min(20.0, t_span / max(min_transits, 2))
    if max_period <= 0.3:
        return None
    periods = np.linspace(0.3, max_period, 2000)
    durations = np.array([0.02, 0.04, 0.06, 0.08, 0.1, 0.15])
    durations = durations[durations < min(0.5 * periods[0], 0.25)]
    if len(durations) == 0:
        return None
    try:
        bls = BoxLeastSquares(t, y, dy=np.full_like(y, MAD_TO_SIGMA * mad))
        res = bls.power(periods, durations)
        idx = int(np.argmax(res.power))
        period = float(res.period[idx])
        depth = float(res.depth[idx])
        duration = float(res.duration[idx]) if hasattr(res, "duration") else float(durations[0])
        mes = (float(res.depth_snr[idx]) if hasattr(res, "depth_snr")
               else float(res.power[idx] / max(MAD_TO_SIGMA * mad, 1e-9)))
        transits = int(np.floor(t_span / period)) if period > 0 else 0
        if not np.isfinite(period) or period <= 0:
            return None
        return {"period": period, "duration": duration, "depth": depth,
                "mes": mes, "transits": transits, "n_sectors": len(all_t)}
    except Exception:
        return None


def multi_sector_consistency(gaia, target_period, target_depth, target_dest):
    other_files = [f for f in glob.glob(os.path.join(TGLC_DIR, "s*", "cam*-ccd*", f"{gaia}.fits"))
                   if os.path.abspath(f) != os.path.abspath(target_dest)]
    if not other_files:
        return {"ok": False, "reason": "no_other_sectors"}
    consistent = []
    for f in other_files:
        res = read_tglc_full(f)
        if not res:
            continue
        _tic, sec2, _c2, _cc2, t2, f_aper2, f_psf2 = res
        bls2 = detrend_and_bls(t2, f_aper2, min_transits=3)
        if not bls2:
            continue
        _t2, _y2, _m2, p2, d2, depth2, mes2, transits2 = bls2
        if target_period > 0 and abs(p2 - target_period) / target_period > HG_MS_PERIOD_TOL:
            continue
        if mes2 < HG_MIN_MES or transits2 < HG_MIN_TRANSITS:
            continue
        if target_depth > 0:
            if depth2 < target_depth / HG_MS_DEPTH_TOL or depth2 > target_depth * HG_MS_DEPTH_TOL:
                continue
        psf_d2 = psf_depth_ratio(t2, f_aper2, f_psf2, p2, d2)
        if psf_d2 is None or psf_d2 < HG_MS_PSF_MIN:
            continue
        consistent.append({"sector": sec2, "period": p2, "depth": depth2,
                           "mes": mes2, "psf_d": psf_d2})
    if not consistent:
        return {"ok": False, "reason": "inconsistent_or_no_psf"}
    best = min(consistent, key=lambda c: abs(c["period"] - target_period))
    return {"ok": True, "sector": best["sector"], "period": best["period"],
            "depth": best["depth"], "mes": best["mes"], "psf_d": best["psf_d"],
            "n_consistent": len(consistent)}


# ================= Phase / vetting =================

def phase_center(t, y, period):
    phase = (t % period) / period
    nb = 128
    bins = np.clip((phase * nb).astype(int), 0, nb - 1)
    prof = np.zeros(nb); cnt = np.zeros(nb)
    np.add.at(prof, bins, y); np.add.at(cnt, bins, 1)
    prof = np.where(cnt > 0, prof / np.maximum(cnt, 1), 0.0)
    center = (int(np.argmin(np.where(cnt > 0, prof, np.inf))) + 0.5) / nb
    phase_c = ((phase - center + 0.5) % 1.0) - 0.5
    return phase, phase_c, center


def psf_depth_ratio(t, f_aper, f_psf, period, duration, center=None):
    if f_psf is None:
        return None
    if center is None:
        res = detrend_and_bls(t, f_aper)
        if not res:
            return None
        time_arr, y_ap, mad_ap, _, _, _, _, _ = res
        _, _, center = phase_center(time_arr, y_ap, period)
    mask_a = np.isfinite(t) & np.isfinite(f_aper)
    t_a = t[mask_a]; f_a = f_aper[mask_a]
    med_a = np.median(f_a)
    if abs(med_a) < 1e-12:
        return None
    y_a = f_a / med_a - 1.0
    mask_p = np.isfinite(t) & np.isfinite(f_psf)
    t_p = t[mask_p]; f_p = f_psf[mask_p]
    med_p = np.median(f_p)
    if abs(med_p) < 1e-12:
        return None
    y_p = f_p / med_p - 1.0
    half_phase = 0.5 * duration / period
    phase_a = (t_a % period) / period
    phase_c_a = ((phase_a - center + 0.5) % 1.0) - 0.5
    in_a = np.abs(phase_c_a) <= half_phase
    out_a = np.abs(phase_c_a) > 2.0 * half_phase
    if in_a.sum() < 3 or out_a.sum() < 10:
        return None
    depth_a = float(np.median(y_a[out_a]) - np.median(y_a[in_a]))
    phase_p = (t_p % period) / period
    phase_c_p = ((phase_p - center + 0.5) % 1.0) - 0.5
    in_p = np.abs(phase_c_p) <= half_phase
    out_p = np.abs(phase_c_p) > 2.0 * half_phase
    if in_p.sum() < 3 or out_p.sum() < 10:
        return None
    depth_p = float(np.median(y_p[out_p]) - np.median(y_p[in_p]))
    if depth_a <= 0:
        return None
    return depth_p / depth_a


def odd_even_sigma(t, y, period, duration, center=None):
    if center is None:
        _, _, center = phase_center(t, y, period)
    phase = (t % period) / period
    phase_c = ((phase - center + 0.5) % 1.0) - 0.5
    half_phase = 0.5 * duration / period
    in_transit = np.abs(phase_c) <= half_phase
    if in_transit.sum() < 4:
        return None
    t_center = float(t[np.argmin(np.abs(phase_c))])
    epochs = np.round((t - t_center) / period).astype(int)
    odd_depths, even_depths = [], []
    for e in np.unique(epochs[in_transit]):
        mask = in_transit & (epochs == e)
        if mask.sum() < 2:
            continue
        d = float(-np.median(y[mask]))
        if d <= 0:
            continue
        (odd_depths if e % 2 != 0 else even_depths).append(d)
    if len(odd_depths) < 1 or len(even_depths) < 1:
        return None
    d_odd = float(np.median(odd_depths))
    d_even = float(np.median(even_depths))
    all_d = odd_depths + even_depths
    sigma = float(np.std(all_d)) / math.sqrt(max(min(len(odd_depths), len(even_depths)), 1))
    if sigma < 1e-9:
        return None
    return abs(d_odd - d_even) / sigma


# ================= Model vector =================

def quantize_view(values):
    v = np.asarray(values, dtype=np.float64)
    if v.size == 0:
        return np.zeros(len(values), dtype=np.int32)
    finite = np.isfinite(v)
    if not finite.any():
        return np.zeros(len(v), dtype=np.int32)
    v = v - float(np.median(v[finite]))
    v = np.where(np.isfinite(v), v, 0.0)
    mn = float(np.min(v))
    if mn < -1e-12:
        v = v / (-mn)
    depth = np.clip(-v, 0.0, 1.0)
    return np.clip(np.round(depth * 7.0), 0, 7).astype(np.int32)


def build_784(time, y, period, duration, mad):
    phase = (time % period) / period
    nb = 128
    bins = np.clip((phase * nb).astype(int), 0, nb - 1)
    prof = np.zeros(nb); cnt = np.zeros(nb)
    np.add.at(prof, bins, y); np.add.at(cnt, bins, 1)
    prof = np.where(cnt > 0, prof / np.maximum(cnt, 1), 0.0)
    center_phase = (int(np.argmin(np.where(cnt > 0, prof, np.inf))) + 0.5) / nb
    phase_c = ((phase - center_phase + 0.5) % 1.0) - 0.5
    gph = phase_c + 0.5
    gbins = np.clip((gph * GLOBAL_BINS).astype(int), 0, GLOBAL_BINS - 1)
    gsum = np.zeros(GLOBAL_BINS); gcnt = np.zeros(GLOBAL_BINS)
    np.add.at(gsum, gbins, y); np.add.at(gcnt, gbins, 1)
    gprof = np.where(gcnt > 0, gsum / np.maximum(gcnt, 1), np.nan)
    gmed = np.nanmedian(gprof) if np.isfinite(gprof).any() else 0.0
    gprof = np.where(np.isfinite(gprof), gprof, gmed)
    global_q = quantize_view(gprof)
    half_w = min(0.5, max(2.0 * duration / period, 0.01))
    lmask = np.abs(phase_c) <= half_w
    if lmask.sum() < 20:
        lmask = np.ones_like(phase_c, dtype=bool); half_w = 0.5
    lp = phase_c[lmask]; ly = y[lmask]
    lp_norm = np.clip((lp + half_w) / (2 * half_w + 1e-9), 0, 1)
    lbins = np.clip((lp_norm * LOCAL_BINS).astype(int), 0, LOCAL_BINS - 1)
    lsum = np.zeros(LOCAL_BINS); lcnt = np.zeros(LOCAL_BINS)
    np.add.at(lsum, lbins, ly); np.add.at(lcnt, lbins, 1)
    lprof = np.where(lcnt > 0, lsum / np.maximum(lcnt, 1), np.nan)
    lmed = np.nanmedian(lprof) if np.isfinite(lprof).any() else 0.0
    lprof = np.where(np.isfinite(lprof), lprof, lmed)
    local_q = quantize_view(lprof)
    return np.concatenate([global_q, local_q]).tolist()


# ================= Node (batched) =================

def run_node(vectors):
    write_json(INPUT_JSON, vectors)
    if os.path.exists(OUTPUT_JSON):
        os.remove(OUTPUT_JSON)
    try:
        r = subprocess.run(["node", RUNNER_PATH, INPUT_JSON], capture_output=True, text=True, timeout=600)
    except Exception as e:
        log(f"[node] exception: {e}")
        return []
    if r.returncode != 0:
        log(f"[node] rc={r.returncode} stderr={r.stderr.strip()[:400]}")
        return []
    if not os.path.exists(OUTPUT_JSON):
        return []
    outputs = read_json(OUTPUT_JSON, [])
    return outputs if isinstance(outputs, list) else []


def run_node_batch(vectors, batch_size=None):
    if batch_size is None:
        batch_size = BATCH_SIZE
    all_outputs = []
    n_chunks = (len(vectors) + batch_size - 1) // batch_size
    for ci in range(n_chunks):
        chunk = vectors[ci * batch_size:(ci + 1) * batch_size]
        outputs = run_node(chunk)
        if len(outputs) != len(chunk):
            log(f"[batch] chunk {ci + 1}/{n_chunks} failed ({len(outputs)}/{len(chunk)}), retrying individually")
            for v in chunk:
                single = run_node([v])
                all_outputs.append(single[0] if (single and len(single) == 1)
                                   else {"label": 0, "out0": 0, "out1": 0, "margin": 0})
        else:
            all_outputs.extend(outputs)
    return all_outputs


# ================= Submit / logging =================

def log_candidate(path, record):
    try:
        log_entries = read_json(path, []) or []
        key_tic = str(record.get("tic"))
        key_period = round(float(record.get("period", 0)), 4)
        for i, e in enumerate(log_entries):
            if str(e.get("tic")) == key_tic and round(float(e.get("period", 0)), 4) == key_period:
                log_entries[i] = record
                write_json(path, log_entries[-1000:])
                return
        log_entries.append(record)
        write_json(path, log_entries[-1000:])
    except Exception as e:
        log(f"[log] {path} error: {e}")


def classify_verdict(rc, out, err):
    combined = (out + " " + err).lower()
    if rc == 0 and ("majority_agree" in combined or "accepted, and the verdict is not in the registry" in combined
                    or '"label"' in out or '"points"' in out):
        return "agree"
    if "majority_disagree" in combined or "no_majority" in combined:
        return "disagree"
    if (rc != 0 or "jsondecodeerror" in combined or "expecting value" in combined
            or "429" in combined or "timeout" in combined or "rate limit" in combined):
        return "transient"
    return "unknown"


def submit_candidate(tic, gaia, sector, cam, ccd, period, mes, transits, seen, log_entries):
    if str(tic) in seen:
        return "skip"
    try:
        p = subprocess.run([sys.executable, HUNT_PATH, "first", str(tic), f"{period:.5f}"],
                           capture_output=True, text=True, timeout=120)
        first_out = (p.stdout or "").strip()
        last = first_out.splitlines()[-1].strip() if first_out else ""
        if last and last != "-1":
            log(f"[skip] TIC {tic} already credited (first={last})")
            return "skip"
    except Exception as e:
        log(f"[first] error TIC {tic}: {e}")
    log(f"[submit] TIC {tic} P={period:.5f} sec={sector} cam={cam} ccd={ccd} gaia={gaia}")
    try:
        p = subprocess.run([sys.executable, HUNT_PATH, "submit", str(tic), str(gaia),
                            str(sector), str(cam), str(ccd), f"{period:.5f}"],
                           capture_output=True, text=True, timeout=900)
        out = (p.stdout or "").strip()
        err = (p.stderr or "").strip()
        log(f"[submit] rc={p.returncode} out={out[:800]} err={err[:800]}")
        verdict = classify_verdict(p.returncode, out, err)
        log(f"[submit] TIC {tic} verdict={verdict}")
        log_entries.append({"tic": tic, "gaia": gaia, "sector": sector, "cam": cam, "ccd": ccd,
                            "period": period, "mes": mes, "transits": transits,
                            "rc": p.returncode, "verdict": verdict})
        time.sleep(SUBMIT_SLEEP)
        if verdict == "agree":
            return "ok"
        if verdict == "disagree":
            return "skip"
        return "retry"
    except Exception as e:
        log(f"[submit] exception TIC {tic}: {e}")
        return "retry"


def add_to_pending(pending, tic, gaia, sector, cam, ccd, period, mes, transits):
    tic_s = str(tic)
    existing = next((p for p in pending if str(p.get("tic")) == tic_s), None)
    if existing:
        existing["attempts"] = int(existing.get("attempts", 0)) + 1
        existing["next_try"] = time.time() + PENDING_COOLDOWN
    else:
        pending.append({"tic": tic_s, "gaia": gaia, "sector": sector, "cam": cam, "ccd": ccd,
                        "period": period, "mes": mes, "transits": transits,
                        "attempts": 1, "next_try": time.time() + PENDING_COOLDOWN})


def process_pending(pending, seen, log_entries):
    if not pending:
        return []
    now = time.time()
    remaining = []
    for item in pending:
        tic = str(item.get("tic"))
        if tic in seen:
            continue
        if now < float(item.get("next_try", 0)):
            remaining.append(item)
            continue
        status = submit_candidate(item["tic"], item["gaia"], item["sector"], item["cam"], item["ccd"],
                                  item["period"], item.get("mes", 0.0), item.get("transits", 0), seen, log_entries)
        if status in ("ok", "skip"):
            seen.add(tic)
        elif status == "retry":
            attempts = int(item.get("attempts", 0)) + 1
            if attempts < MAX_PENDING_ATTEMPTS:
                item["attempts"] = attempts
                item["next_try"] = time.time() + PENDING_COOLDOWN
                remaining.append(item)
            else:
                log(f"[pending] giving up TIC {tic} after {attempts} attempts")
                seen.add(tic)
    return remaining


# ================= S3 =================

def list_tglc_sector(sector, limit=50, start_after=None):
    prefix = f"{TGLC_PREFIX}/s{sector:04d}/"
    params = {"list-type": "2", "prefix": prefix, "max-keys": str(min(limit, 1000))}
    if start_after:
        params["start-after"] = start_after
    r = requests.get(S3_BASE + "/", params=params, timeout=60)
    r.raise_for_status()
    root = ET.fromstring(r.text)
    keys = [elem.text for elem in root.iter() if elem.tag.endswith("Key")]
    return keys[:limit]


def parse_key(key):
    parts = key.split("/")
    sector = int(parts[3][1:])
    cam_ccd = parts[4]
    cam = int(cam_ccd.split("-")[0][3:])
    ccd = int(cam_ccd.split("-")[1][3:])
    m = re.search(r"gaiaid-(\d+)-s", parts[-1])
    gaia = int(m.group(1)) if m else None
    return {"gaia": gaia, "sector": sector, "cam": cam, "ccd": ccd, "key": key}


def _fits_ok(path):
    try:
        if os.path.getsize(path) < 2880:
            return False
        with open(path, "rb") as f:
            head = f.read(8)
        return head[:6] == b"SIMPLE"
    except OSError:
        return False


def download_fits(key, dest, max_retries=3):
    if os.path.exists(dest) and os.path.getsize(dest) > 0:
        if _fits_ok(dest):
            return dest
        try:
            os.remove(dest)
        except OSError:
            pass
    url = f"{S3_BASE}/{key}"
    os.makedirs(os.path.dirname(dest), exist_ok=True)
    part = dest + ".part"
    for attempt in range(1, max_retries + 1):
        try:
            with requests.get(url, timeout=120, stream=True) as r:
                r.raise_for_status()
                expected = r.headers.get("Content-Length")
                written = 0
                with open(part, "wb") as f:
                    for chunk in r.iter_content(chunk_size=1 << 20):
                        if chunk:
                            f.write(chunk)
                            written += len(chunk)
                if expected is not None and written != int(expected):
                    raise IOError(f"size mismatch {written} != {expected}")
            if not _fits_ok(part):
                raise IOError("not a valid FITS")
            os.replace(part, dest)
            return dest
        except Exception as e:
            log(f"[dl] attempt {attempt}/{max_retries} failed {key}: {e}")
            try:
                if os.path.exists(part):
                    os.remove(part)
            except OSError:
                pass
            if attempt < max_retries:
                time.sleep(min(2 ** attempt, 10))
    return None


# ================= Core =================

def analyze_tic(dest, info, seen, sky_tics, bls_cache, star_cache, tglc_cache):
    res = read_tglc_full(dest)
    if res is None:
        return None
    tic, sector_hdr, cam_hdr, ccd_hdr, t, f_aper, f_psf = res
    tic_str = str(tic)
    cache_key = f"{info['sector']}|{info['cam']}|{info['ccd']}|{info['gaia']}"
    tglc_cache[cache_key] = {"tic": tic, "sector": sector_hdr, "cam": cam_hdr, "ccd": ccd_hdr,
                             "gaia": info["gaia"], "path": dest}
    if tic_str in sky_tics or tic_str in seen:
        return None

    bls_key = f"{tic}|{sector_hdr}|{cam_hdr}|{ccd_hdr}"
    c = bls_cache.get(bls_key, {})
    depth_val = c.get("depth", 0) if isinstance(c, dict) else 0
    if (isinstance(c, dict) and c.get("ok")
            and isinstance(depth_val, (int, float)) and not isinstance(depth_val, bool)
            and depth_val > 0 and c.get("mes_v2") is True):
        period = float(c["period"]); duration = float(c["duration"]); depth = float(c["depth"])
        mes = float(c["mes"]); transits = int(c["transits"]); mad = float(c.get("mad", 0.0))
        time_arr = None; y = None
    else:
        res_bls = detrend_and_bls(t, f_aper, min_transits=3)
        if not res_bls:
            seen.add(tic_str)
            return None
        time_arr, y, mad, period, duration, depth, mes, transits = res_bls
        bls_cache[bls_key] = {"ok": True, "period": period, "duration": duration,
                              "depth": depth, "mes": mes, "transits": transits,
                              "mad": mad, "mes_v2": True}

    depth_ppm = depth * 1e6
    hg_ok = (HG_PERIOD_MIN_D <= period <= HG_PERIOD_MAX_D and mes >= HG_MIN_MES
             and transits >= HG_MIN_TRANSITS and HG_DEPTH_MIN_PPM <= depth_ppm <= HG_DEPTH_MAX_PPM)
    es_basic_ok = (depth_ppm <= ES_DEPTH_HARD_MAX_PPM and ES_PERIOD_MIN_D <= period <= ES_PERIOD_MAX_D
                   and mes >= ES_MIN_MES and transits >= ES_MIN_TRANSITS)

    # ---- NEB_MODE actually gates HG vs ES ----
    if NEB_MODE == "earth":
        hg_ok = False
    elif NEB_MODE == "hot_giant":
        es_basic_ok = False

    if not hg_ok and not es_basic_ok:
        seen.add(tic_str)
        return None

    rstar = None; rp_earth = None
    if es_basic_ok or hg_ok:
        rstar = get_star_radius(tic, star_cache)
        if rstar is not None and depth > 0:
            rp_earth = rstar * math.sqrt(depth) * RSUN_OVER_REARTH

    # ---- HG hard filters (togglable) ----
    if hg_ok:
        if HG_ENABLE_DEPTH_CAP and depth_ppm > HG_MAX_DEPTH_PPM:
            seen.add(tic_str); return None
        if HG_ENABLE_WUMA_CHECK and period < HG_WUMA_PERIOD_MAX_D and depth_ppm > HG_WUMA_MIN_DEPTH_PPM:
            seen.add(tic_str); return None
        if HG_ENABLE_RP_CAP:
            if rstar is not None and depth > 0:
                if rp_earth > HG_MAX_RP_RE:
                    seen.add(tic_str); return None
            else:
                if depth_ppm > HG_UNKNOWN_RP_MAX_DEPTH_PPM:
                    seen.add(tic_str); return None

    es_ok = (es_basic_ok and rstar is not None and rstar <= ES_RSTAR_MAX_RSUN
             and rp_earth is not None and ES_RP_MIN_RE <= rp_earth <= ES_RP_MAX_RE)
    if not hg_ok and not es_ok:
        seen.add(tic_str)
        return None

    if time_arr is None:
        res2 = detrend_and_bls(t, f_aper, min_transits=3)
        if not res2:
            seen.add(tic_str)
            return None
        time_arr, y, mad, period, duration, depth, mes, transits = res2

    vec = build_784(time_arr, y, period, duration, mad)
    psf_ratio = None; oe_sigma = None
    if es_ok or hg_ok:
        psf_ratio = psf_depth_ratio(t, f_aper, f_psf, period, duration)
        oe_sigma = odd_even_sigma(time_arr, y, period, duration)

    return {"tic": tic, "tic_str": tic_str, "info": info, "dest": dest,
            "sector": sector_hdr, "cam": cam_hdr, "ccd": ccd_hdr,
            "period": period, "duration": duration, "depth": depth, "depth_ppm": depth_ppm,
            "mes": mes, "transits": transits, "mad": mad,
            "time_arr": time_arr, "y": y, "t": t, "f_aper": f_aper, "f_psf": f_psf,
            "rstar": rstar, "rp_earth": rp_earth, "hg_ok": hg_ok, "es_ok": es_ok,
            "psf_ratio": psf_ratio, "oe_sigma": oe_sigma, "vec": vec,
            "kep1_label": None, "kep1_margin": None}


def build_es_record(cand, status, reasons=None):
    rec = {"tic": cand["tic"], "period": cand["period"],
           "mes": round(cand["mes"], 2), "transits": cand["transits"],
           "depth_ppm": round(cand["depth_ppm"], 1),
           "rstar": round(cand["rstar"], 3) if cand["rstar"] else None,
           "rp_earth": round(cand["rp_earth"], 2) if cand["rp_earth"] else None,
           "psf_ratio": round(cand["psf_ratio"], 3) if cand["psf_ratio"] is not None else None,
           "odd_even_sigma": round(cand["oe_sigma"], 2) if cand["oe_sigma"] is not None else None,
           "kep1_label": cand.get("kep1_label"), "kep1_margin": cand.get("kep1_margin"),
           "status": status}
    if reasons:
        rec["reasons"] = reasons
    return rec


def apply_kep1(cand, out, seen, log_entries, pending):
    tic = cand["tic"]; tic_str = cand["tic_str"]
    label = int(out.get("label", 0)); margin = int(out.get("margin", 0))
    cand["kep1_label"] = label; cand["kep1_margin"] = margin
    info = cand["info"]; period = cand["period"]; depth_ppm = cand["depth_ppm"]
    mes = cand["mes"]; transits = cand["transits"]; rstar = cand["rstar"]
    rp_earth = cand["rp_earth"]; psf_ratio = cand["psf_ratio"]; oe_sigma = cand["oe_sigma"]
    depth = cand["depth"]

    if cand["hg_ok"] and label == 1:
        psf_ok = (not HG_ENABLE_PSF_CHECK) or (psf_ratio is not None and psf_ratio >= HG_PSF_RATIO_MIN)
        oe_ok = (not HG_ENABLE_ODD_EVEN_CHECK) or (oe_sigma is None or oe_sigma <= HG_ODD_EVEN_MAX_SIGMA)
        ms_confirmed = False

        if not psf_ok and HG_ENABLE_MULTI_SECTOR:
            ms = multi_sector_consistency(info["gaia"], period, depth, cand["dest"])
            if ms["ok"]:
                log(f"[hg-ms] TIC {tic} multi-sector consistent "
                    f"(n={ms['n_consistent']}, sec={ms['sector']}, psf_d={ms['psf_d']:.2f})")
                psf_ok = True
                ms_confirmed = True
            else:
                log(f"[hg-skip] TIC {tic} multi-sector failed: {ms['reason']}")

        if not (psf_ok and oe_ok):
            log(f"[hg-skip] TIC {tic} PSF={psf_ratio} OE={oe_sigma} failed")
            seen.add(tic_str)
            return "hg_psf_fail"

        log(f"[hg] TIC {tic} P={period:.4f} depth={depth_ppm:.0f}ppm MES={mes:.1f} "
            f"Rp={rp_earth} R_E PSF={psf_ratio} OE={oe_sigma} ms={ms_confirmed} -> submit")
        status = submit_candidate(tic, info["gaia"], cand["sector"], cand["cam"],
                                  cand["ccd"], period, mes, transits, seen, log_entries)
        log_candidate(HG_LOG, {"tic": tic, "period": period, "mes": round(mes, 2),
                               "transits": transits, "depth_ppm": round(depth_ppm, 1),
                               "rstar": rstar, "rp_earth": round(rp_earth, 2) if rp_earth else None,
                               "psf_ratio": round(psf_ratio, 3) if psf_ratio is not None else None,
                               "oe_sigma": round(oe_sigma, 2) if oe_sigma is not None else None,
                               "kep1_label": label, "kep1_margin": margin,
                               "ms_confirmed": ms_confirmed,
                               "submit_status": status, "mode": "hot_giant"})
        if status in ("ok", "skip"):
            seen.add(tic_str)
        else:
            add_to_pending(pending, tic_str, info["gaia"], cand["sector"],
                           cand["cam"], cand["ccd"], period, mes, transits)
        return "hg_submit"

    if cand["hg_ok"] and label == 0:
        log(f"[hg-veto-kep1] TIC {tic} P={period:.4f} margin={margin}")

    if cand["es_ok"]:
        kep1_ok = (not ES_ENABLE_KEP1_CHECK) or (label == 1)
        psf_ok = (not ES_ENABLE_PSF_CHECK) or (psf_ratio is not None and psf_ratio >= ES_PSF_RATIO_MIN)
        oe_ok = (not ES_ENABLE_ODD_EVEN_CHECK) or (oe_sigma is None or oe_sigma <= ES_ODD_EVEN_MAX_SIGMA)
        if kep1_ok and psf_ok and oe_ok:
            log(f"[es] TIC {tic} P={period:.4f} Rp={rp_earth:.2f}R_E MES={mes:.1f} "
                f"PSF={psf_ratio} kep1={label}({margin}) -> submit")
            status = submit_candidate(tic, info["gaia"], cand["sector"], cand["cam"],
                                      cand["ccd"], period, mes, transits, seen, log_entries)
            log_candidate(EARTH_LOG, build_es_record(cand, "submitted_psf"))
            if status in ("ok", "skip"):
                seen.add(tic_str)
            else:
                add_to_pending(pending, tic_str, info["gaia"], cand["sector"],
                               cand["cam"], cand["ccd"], period, mes, transits)
            return "es_submit"
        if kep1_ok and oe_ok and not psf_ok:
            gaia = info["gaia"]
            other_files = [f for f in glob.glob(os.path.join(TGLC_DIR, "s*", "cam*-ccd*", f"{gaia}.fits"))
                           if os.path.abspath(f) != os.path.abspath(cand["dest"])]
            if other_files:
                log(f"[es-ms] TIC {tic} trying multi-sector ({len(other_files) + 1} files)")
                ms = multi_sector_bls([cand["dest"]] + other_files, min_transits=3)
                if (ms and ms["mes"] >= ES_MIN_MES and ms["transits"] >= ES_MIN_TRANSITS
                        and abs(ms["period"] - period) / max(period, 1e-6) < 0.01):
                    log(f"[es-ms] TIC {tic} confirmed ms_mes={ms['mes']:.1f} n_sec={ms['n_sectors']} -> submit")
                    status = submit_candidate(tic, info["gaia"], cand["sector"], cand["cam"],
                                              cand["ccd"], period, ms["mes"], ms["transits"],
                                              seen, log_entries)
                    rec = build_es_record(cand, "submitted_ms")
                    rec["ms_info"] = {"mes": round(ms["mes"], 2), "transits": ms["transits"],
                                      "n_sectors": ms["n_sectors"]}
                    log_candidate(EARTH_LOG, rec)
                    if status in ("ok", "skip"):
                        seen.add(tic_str)
                    else:
                        add_to_pending(pending, tic_str, info["gaia"], cand["sector"],
                                       cand["cam"], cand["ccd"], period, ms["mes"], ms["transits"])
                    return "es_submit_ms"
        reasons = []
        if not kep1_ok:
            reasons.append("kep1_0")
        if not psf_ok:
            reasons.append("psf_fail")
        if not oe_ok:
            reasons.append(f"oe_{oe_sigma:.1f}")
        log(f"[es-log] TIC {tic} P={period:.4f} Rp={rp_earth:.2f}R_E MES={mes:.1f} "
            f"kep1={label}({margin}) reasons={reasons}")
        log_candidate(EARTH_LOG, build_es_record(cand, "logged_only", reasons))
        seen.add(tic_str)
        return "es_logged"

    seen.add(tic_str)
    return "skip"


# ================= Main =================

def main():
    ensure_sky()
    sky_tics = load_sky_tics()
    seen = load_seen()
    bls_cache = load_cache(BLS_CACHE_PATH)
    tglc_cache = load_cache(TGLC_CACHE_PATH)
    s3_state = load_cache(S3_STATE_PATH)
    star_cache = load_cache(STAR_CACHE_PATH)
    log_entries = read_json(LOG_PATH, []) or []
    pending = read_json(PENDING_PATH, []) or []
    log(f"[init] mode={NEB_MODE} sky={len(sky_tics)} seen={len(seen)} bls={len(bls_cache)} "
        f"tglc={len(tglc_cache)} stars={len(star_cache)} pending={len(pending)}")
    log(f"[filters] HG_hard={HG_ENABLE_HARD_FILTERS} depth={HG_ENABLE_DEPTH_CAP} rp={HG_ENABLE_RP_CAP} "
        f"wuma={HG_ENABLE_WUMA_CHECK} psf={HG_ENABLE_PSF_CHECK} oe={HG_ENABLE_ODD_EVEN_CHECK} "
        f"ms={HG_ENABLE_MULTI_SECTOR} | ES_strict={ES_ENABLE_STRICT_FILTERS} "
        f"es_kep1={ES_ENABLE_KEP1_CHECK} es_psf={ES_ENABLE_PSF_CHECK} es_oe={ES_ENABLE_ODD_EVEN_CHECK}")
    if not sky_tics:
        log("[warn] sky_tics empty - miners filter disabled")

    legacy = sum(1 for k, v in bls_cache.items()
                 if isinstance(v, dict) and v.get("ok") and not v.get("mes_v2"))
    if legacy > 0:
        log(f"[legacy-bls] {legacy} entries without mes_v2 (old MES ~1.5x inflated); recomputing on access")

    prepopulate_star_cache(bls_cache, star_cache)

    if pending:
        log(f"[pending] checking {len(pending)} items")
        pending = process_pending(pending, seen, log_entries)
        save_seen(seen); write_json(LOG_PATH, log_entries); write_json(PENDING_PATH, pending)

    pending_tics = set(str(p.get("tic")) for p in pending)
    sectors = list(range(1, 56))[:MAX_SECTORS_PER_RUN]
    total_keys = 0
    for sector in sectors:
        if pending:
            due = [p for p in pending if time.time() >= float(p.get("next_try", 0))]
            if due:
                log(f"[pending] {len(due)} due at sector {sector}")
                pending = process_pending(pending, seen, log_entries)
                pending_tics = set(str(p.get("tic")) for p in pending)
                save_seen(seen); write_json(LOG_PATH, log_entries); write_json(PENDING_PATH, pending)
        start_after = s3_state.get(str(sector))
        try:
            keys = list_tglc_sector(sector, limit=MAX_FILES_PER_SECTOR, start_after=start_after)
        except Exception as e:
            log(f"[sector {sector}] list error: {e}")
            continue
        log(f"[sector {sector}] files={len(keys)} start_after={start_after}")
        if not keys:
            continue
        total_keys += len(keys)
        candidates = []
        processed_tics_sector = set()
        for key in keys:
            info = parse_key(key)
            if not info["gaia"]:
                continue
            dest = os.path.join(TGLC_DIR, f"s{info['sector']:04d}",
                                f"cam{info['cam']}-ccd{info['ccd']}", f"{info['gaia']}.fits")
            if not os.path.exists(dest):
                if download_fits(key, dest) is None:
                    continue
            try:
                cand = analyze_tic(dest, info, seen, sky_tics, bls_cache, star_cache, tglc_cache)
                if cand is None:
                    continue
                tic_str = cand["tic_str"]
                if tic_str in pending_tics:
                    log(f"[skip] TIC {tic_str} in pending")
                    continue
                if tic_str in processed_tics_sector:
                    continue
                candidates.append(cand)
                processed_tics_sector.add(tic_str)
            except Exception as e:
                log(f"[proc] error {dest}: {e}")
        if candidates:
            vectors = [c["vec"] for c in candidates]
            log(f"[batch] KEP1 on {len(vectors)} vectors")
            outputs = run_node_batch(vectors)
            if len(outputs) != len(candidates):
                log(f"[batch] WARN outputs={len(outputs)} cands={len(candidates)}")
                while len(outputs) < len(candidates):
                    outputs.append({"label": 0, "out0": 0, "out1": 0, "margin": 0})
            for cand, out in zip(candidates, outputs):
                try:
                    apply_kep1(cand, out, seen, log_entries, pending)
                except Exception as e:
                    log(f"[apply] error TIC {cand['tic']}: {e}")
        save_seen(seen)
        save_cache(TGLC_CACHE_PATH, tglc_cache)
        save_cache(BLS_CACHE_PATH, bls_cache)
        save_cache(STAR_CACHE_PATH, star_cache)
        write_json(LOG_PATH, log_entries)
        write_json(PENDING_PATH, pending)
        s3_state[str(sector)] = keys[-1]
        save_cache(S3_STATE_PATH, s3_state)
    if total_keys == 0:
        log("[idle] no new TGLC keys; sleeping 600s")
        time.sleep(600)
    log("[done] pass complete")


if __name__ == "__main__":
    main()