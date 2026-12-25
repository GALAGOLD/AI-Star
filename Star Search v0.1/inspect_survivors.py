"""
Inspect bls_cache for earth-like candidates from previous runs.
Usage: python inspect_survivors.py
"""
import json
import os

BLS = "data/bls_cache.json"
OUT = "data/neb_output.json"
EARTH_LOG = "data/earth_candidates.json"

with open(BLS) as f:
    bls = json.load(f)

print(f"Total bls_cache entries: {len(bls)}")
ok = [(k, v) for k, v in bls.items() if v.get("ok")]
print(f"OK entries: {len(ok)}")

# Earth-like range (broad filter to catch all plausible survivors)
earth_like = []
for k, v in ok:
    depth = v.get("depth", 0) * 1e6
    mes = v.get("mes", 0)
    tr = v.get("transits", 0)
    period = v.get("period", 0)
    if 100 <= depth <= 5000 and mes >= 5 and tr >= 3 and period >= 0.45:
        parts = k.split("|")
        earth_like.append({
            "tic": parts[0] if len(parts) > 0 else "?",
            "sector": parts[1] if len(parts) > 1 else "?",
            "depth_ppm": round(depth, 1),
            "mes": round(mes, 2),
            "transits": tr,
            "period": round(period, 4),
            "duration": round(v.get("duration", 0), 4),
        })

earth_like.sort(key=lambda x: x["mes"], reverse=True)
print(f"\nEarth-like candidates ({len(earth_like)}), top 30:")
for c in earth_like[:30]:
    print(f"  TIC {c['tic']}  sec={c['sector']}  depth={c['depth_ppm']}ppm  "
          f"MES={c['mes']}  tr={c['transits']}  P={c['period']}d")

print("\nLast neb_output.json (batch predictions):")
if os.path.exists(OUT):
    with open(OUT) as f:
        outs = json.load(f)
    for i, o in enumerate(outs):
        print(f"  [{i}] label={o.get('label')}  "
              f"out0={o.get('out0')}  out1={o.get('out1')}  margin={o.get('margin')}")
else:
    print("  (not found)")

print("\nCurrent earth_candidates.json:")
if os.path.exists(EARTH_LOG):
    with open(EARTH_LOG) as f:
        el = json.load(f)
    print(f"  {len(el)} records")
    for e in el[:10]:
        print(f"  TIC {e.get('tic')} P={e.get('period')} status={e.get('status')} "
              f"reason={e.get('reason', '-')}")
else:
    print("  (not created yet — first run of new version will create it)")