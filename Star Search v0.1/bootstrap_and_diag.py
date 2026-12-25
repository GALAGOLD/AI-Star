import os
import re
import sys
import json
import subprocess
import requests

BASE = os.getcwd()
SKILL_DIR = os.path.join(BASE, ".agents", "skills", "planet-hunt")
SKILL_MD = os.path.join(SKILL_DIR, "SKILL.md")
HUNT_PY = os.path.join(SKILL_DIR, "scripts", "hunt.py")
DATA_DIR = os.path.join(BASE, "data")
FITS_DIR = os.path.join(DATA_DIR, "fits_cache")

os.makedirs(FITS_DIR, exist_ok=True)

SKILL_MD_URL = "https://raw.githubusercontent.com/SilasEigen/neb/main/skills/planet-hunt/SKILL.md"
HUNT_PY_URL = "https://raw.githubusercontent.com/SilasEigen/neb/main/skills/planet-hunt/scripts/hunt.py"
TESS_BIN_URL = "https://huggingface.co/NeuralEngineByte/neb-chain-models/resolve/main/tess.bin"

def download(url, path):
    if os.path.exists(path) and os.path.getsize(path) > 0:
        print(f"[OK] already exists: {path}")
        return True
    print(f"[DL] {url} -> {path}")
    try:
        r = requests.get(url, timeout=60)
        r.raise_for_status()
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "wb") as f:
            f.write(r.content)
        print(f"[OK] saved {len(r.content)} bytes")
        return True
    except Exception as e:
        print(f"[ERR] {e}")
        return False

# 1. Скачиваем SKILL.md и hunt.py
download(SKILL_MD_URL, SKILL_MD)
download(HUNT_PY_URL, HUNT_PY)

# 2. Скачиваем веса модели
download(TESS_BIN_URL, os.path.join(BASE, "tess.bin"))

# 3. Печатаем строки про TGLC из SKILL.md и hunt.py
print("\n=== TGLC lines from SKILL.md ===")
if os.path.exists(SKILL_MD):
    txt = open(SKILL_MD, encoding="utf-8", errors="ignore").read()
    for ln in txt.splitlines():
        if any(k in ln.lower() for k in ("tglc", "archive.stsci", "hlsp", "gaiaid", "cam", "ccd", "http")):
            print(ln.strip())
else:
    print("SKILL.md not found")

print("\n=== TGLC lines from hunt.py ===")
if os.path.exists(HUNT_PY):
    txt = open(HUNT_PY, encoding="utf-8", errors="ignore").read()
    for ln in txt.splitlines():
        if any(k in ln.lower() for k in ("tglc", "archive.stsci", "hlsp", "gaiaid", "cam", "ccd")):
            print(ln.strip())
else:
    print("hunt.py not found")

# 4. Диагностика одной звезды: TIC 416522410 (sector 55, точно есть в TGLC)
def find_gaia_exofop(tic):
    try:
        r = requests.get(f"https://exofop.ipac.caltech.edu/tess/gototicid.php?target={tic}&json", timeout=30)
        data = r.json()
        def walk(o):
            if isinstance(o, dict):
                for k, v in o.items():
                    kl = str(k).lower()
                    if "gaia" in kl and "dr3" in kl and v:
                        try:
                            iv = int(str(v).split(".")[0])
                            if iv > 0:
                                return iv
                        except Exception:
                            pass
                for v in o.values():
                    res = walk(v)
                    if res:
                        return res
            elif isinstance(o, list):
                for v in o:
                    res = walk(v)
                    if res:
                        return res
            return None
        return walk(data)
    except Exception as e:
        print("ExoFOP error:", e)
        return None

TIC = "416522410"
SECTOR = 55
gaia = find_gaia_exofop(TIC)
print(f"\n=== Diagnostic for TIC {TIC}, sector {SECTOR}, Gaia DR3 = {gaia} ===")

if gaia:
    patterns = []
    # базовые варианты
    for secfmt in (f"{SECTOR:04d}", f"{SECTOR:02d}"):
        for suffix in ("llc", "lc"):
            fname = f"hlsp_tglc_tess_ffi_gaiaid-{gaia}-s{SECTOR:04d}-cam{{cam}}-ccd{{ccd}}_tess_v1_{suffix}.fits"
            patterns.append(f"https://archive.stsci.edu/hlsps/tglc/s{secfmt}/cam{{cam}}-ccd{{ccd}}/{fname}")
            patterns.append(f"https://mast.stsci.edu/api/v0.1/Download/file?uri=mast:HLSP/tglc/s{secfmt}/cam{{cam}}-ccd{{ccd}}/{fname}")

    found = False
    for cam in range(1, 5):
        for ccd in range(1, 5):
            for pat in patterns:
                url = pat.format(cam=cam, ccd=ccd)
                try:
                    r = requests.head(url, timeout=15, allow_redirects=True)
                    if r.status_code == 200:
                        print(f"[FOUND] cam={cam} ccd={ccd}: {url}")
                        found = True
                        break
                except Exception:
                    pass
            if found:
                break
        if found:
            break
    if not found:
        print("[NOT FOUND] Ni odin variant URL dlya TIC 416522410 ne vernul 200")
else:
    print("Gaia DR3 ne nayden dlya TIC", TIC)