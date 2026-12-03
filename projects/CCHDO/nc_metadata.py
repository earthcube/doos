#!/usr/bin/env python3
"""Extract metadata from a NetCDF file into JSON.

Usage:
    python nc_metadata.py [file.nc] [--summary]

``--summary`` adds a ``summary`` block of per-cast positions, times and
pressure ranges (values, not just attributes), used by
``nc_to_croissant.py --geo``.
"""

import argparse
import json
from pathlib import Path

import netCDF4 as nc
import numpy as np

# pressure_qc flag meanings whose pressures are not used for ranges
BAD_QC_MEANINGS = {"bad_measurement", "not_reported", "not_sampled"}


def extract_metadata(nc_path: Path) -> dict:
    ds = nc.Dataset(nc_path)

    global_attrs = {a: str(getattr(ds, a)) for a in ds.ncattrs()}

    dimensions = {name: len(dim) for name, dim in ds.dimensions.items()}

    variables = {}
    for name, var in ds.variables.items():
        var_attrs = {a: str(getattr(var, a)) for a in var.ncattrs()}
        variables[name] = {
            "dimensions": list(var.dimensions),
            "shape": list(var.shape),
            "dtype": str(var.dtype),
            "attributes": var_attrs,
        }

    ds.close()

    return {
        "source_file": nc_path.name,
        "global_attributes": global_attrs,
        "dimensions": dimensions,
        "variables": variables,
    }


def _bad_qc_values(qc_var) -> set[int]:
    """Flag values of a CF flag variable whose meaning is in BAD_QC_MEANINGS."""
    values = np.atleast_1d(getattr(qc_var, "flag_values", []))
    meanings = str(getattr(qc_var, "flag_meanings", "")).split()
    return {int(v) for v, m in zip(values, meanings) if m in BAD_QC_MEANINGS}


def _num(value) -> float | None:
    """Plain float for JSON, or None for masked / non-finite values."""
    if value is np.ma.masked:
        return None
    value = float(value)
    return value if np.isfinite(value) else None


def extract_summary(nc_path: Path) -> dict:
    """Per-cast position, time and valid pressure range of a CCHDO profile file.

    Pressures flagged bad / not reported / not sampled in ``pressure_qc`` are
    ignored. Casts with no valid pressure are left out. Times are ISO 8601 UTC.
    """
    ds = nc.Dataset(nc_path)
    ds.set_auto_mask(True)
    try:
        lat = ds["latitude"][:]
        lon = ds["longitude"][:]
        pres = ds["pressure"][:]
        if "pressure_qc" in ds.variables:
            bad = _bad_qc_values(ds["pressure_qc"])
            if bad:
                pres = np.ma.masked_where(np.isin(np.ma.filled(ds["pressure_qc"][:], -1), list(bad)), pres)
        btm = ds["btm_depth"][:] if "btm_depth" in ds.variables else None
        times = None
        if "time" in ds.variables:
            tvar = ds["time"]
            times = nc.num2date(tvar[:], tvar.units, getattr(tvar, "calendar", "standard"))
        station = None
        if "station" in ds.variables:
            raw = ds["station"][:]
            # netCDF4 decodes char arrays with _Encoding itself; else join the chars
            station = nc.chartostring(raw) if raw.ndim == 2 and raw.dtype.itemsize == 1 else raw

        casts = []
        for i in range(len(lat)):
            valid = np.ma.compressed(pres[i])
            lat_i, lon_i = _num(lat[i]), _num(lon[i])
            if valid.size == 0 or lat_i is None or lon_i is None:
                continue
            cast = {
                "index": i,
                "latitude": lat_i,
                "longitude": lon_i,
                "pressure_min": float(valid.min()),
                "pressure_max": float(valid.max()),
                "levels": int(valid.size),
            }
            if station is not None:
                cast["station"] = str(station[i]).strip()
            if times is not None and times[i] is not np.ma.masked:
                cast["time"] = times[i].strftime("%Y-%m-%dT%H:%M:%SZ")
            if btm is not None and _num(btm[i]) is not None:
                cast["btm_depth"] = _num(btm[i])
            casts.append(cast)
    finally:
        ds.close()

    if not casts:
        return {"casts": [], "cast_count": 0}
    pmins = [c["pressure_min"] for c in casts]
    pmaxs = [c["pressure_max"] for c in casts]
    btms = [c["btm_depth"] for c in casts if "btm_depth" in c]
    summary = {
        "cast_count": len(casts),
        "pressure_min": min(pmins),
        "pressure_max": max(pmaxs),
        "pressure_units": "dbar",
        "casts": casts,
    }
    if btms:
        summary["btm_depth_min"] = min(btms)
        summary["btm_depth_max"] = max(btms)
    return summary


def main():
    parser = argparse.ArgumentParser(description="Extract NetCDF metadata into JSON.")
    parser.add_argument("nc_file", nargs="?", default="33RR20220430_bottle.nc")
    parser.add_argument("--summary", action="store_true",
                        help="Also write per-cast positions, times and pressure ranges")
    args = parser.parse_args()
    nc_path = Path(args.nc_file)
    out_path = nc_path.with_suffix(".metadata.json")

    metadata = extract_metadata(nc_path)
    if args.summary:
        metadata["summary"] = extract_summary(nc_path)

    with open(out_path, "w") as f:
        json.dump(metadata, f, indent=2)

    print(f"Wrote metadata to {out_path}")
    print(f"  Global attributes : {len(metadata['global_attributes'])}")
    print(f"  Dimensions        : {len(metadata['dimensions'])}")
    print(f"  Variables         : {len(metadata['variables'])}")


if __name__ == "__main__":
    main()
