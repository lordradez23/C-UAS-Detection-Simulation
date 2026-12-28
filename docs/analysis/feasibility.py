"""First-order feasibility budget behind the numbers in the PRD and SRS.

Standard library only:  python3 docs/analysis/feasibility.py
These are design-point estimates, not simulation results. Every input marked
ASSUMED is a parameter of a generic sensor, not of a real product.
"""

import math
import random

C, K, T0 = 2.998e8, 1.381e-23, 290.0


def db(x):
    return 10 * math.log10(x)


def lin(x):
    return 10 ** (x / 10)


# --- Radar: generic X-band, four fixed panels, electronically scanned (ASSUMED)
F, P_AVG, G, NF, LOSS = 9.4e9, 10.0, lin(28.5), lin(5), lin(8)
CPI, PRF, BW, R_MAX, PFA = 10e-3, 10e3, 30e6, 5000.0, 1e-6
AZ_BEAM, EL_BEAM, EL_COVER, SCAN = 4.0, 10.0, 30.0, 1.0
LAM = C / F


def radar_snr(r, rcs):
    return P_AVG * G**2 * LAM**2 * rcs * CPI / ((4 * math.pi) ** 3 * r**4 * K * T0 * NF * LOSS)


def pd_sw1(snr):
    """Swerling 1, one coherent interval, square-law detector."""
    return PFA ** (1 / (1 + snr))


def confirm_ranges(rcs, speed, m=4, n=5, runs=4000, seed=1):
    """Range at which an inbound radial target first satisfies m-of-n."""
    rng, out = random.Random(seed), []
    for _ in range(runs):
        r, hist = R_MAX - rng.random() * speed * SCAN, []
        while r > 100:
            hist = [*hist, rng.random() < pd_sw1(radar_snr(r, rcs))][-n:]
            if sum(hist) >= m:
                break
            r -= speed * SCAN
        out.append(r)
    return sorted(out)


print("RADAR")
print(
    f"  range res {C / 2 / BW:.1f} m | velocity res {LAM / 2 / CPI:.2f} m/s | "
    f"unambiguous +/-{LAM * PRF / 4:.0f} m/s, {C / 2 / PRF / 1000:.0f} km"
)
beams = math.ceil(90 / AZ_BEAM) * math.ceil(EL_COVER / EL_BEAM)
print(f"  beams/panel {beams}, dwell use {beams * CPI:.2f} s of {SCAN:.1f} s scan")
for r in (1000, 2000, 2500, 3000, 4000, 5000):
    s1, s2 = radar_snr(r, 0.01), radar_snr(r, 0.02)
    print(
        f"  {r:5d} m  SNR {db(s1):5.1f} dB  Pd {pd_sw1(s1):.2f} (0.01 m2) | "
        f"SNR {db(s2):5.1f} dB  Pd {pd_sw1(s2):.2f} (0.02 m2)"
    )

print("CONFIRMATION RANGE (4-of-5) AND WARNING TIME TO 500 m BOUNDARY")
for rcs in (0.01, 0.02):
    for v in (20, 40):
        c = confirm_ranges(rcs, v)
        p10, p50 = c[len(c) // 10], c[len(c) // 2]
        print(
            f"  rcs {rcs} v {v} m/s: median {p50:.0f} m, 90% of runs beyond {p10:.0f} m, "
            f"warning at that range {(p10 - 500) / v:.0f} s"
        )

print("NOISE FALSE TRACKS")
cells = R_MAX / (C / 2 / BW) * (PRF * CPI) * beams * 4
plots = cells * PFA
r = 3000.0
gate = (
    (2 * 45 / R_MAX) * (2 * 60 / (2 * math.pi * r)) * min(1, 2 * 90 / (math.radians(EL_COVER) * r))
)
print(f"  cells/scan {cells:.2e}, false plots/scan {plots:.1f}, gate occupancy {plots * gate:.1e}")
for m, n in ((3, 4), (4, 5)):
    rate = plots * math.comb(n - 1, m - 1) * (plots * gate) ** (m - 1) * 3600 / SCAN
    print(f"  {m}-of-{n}: {rate:.1e} false tracks/h from thermal noise")

print("RF (passive, 2.4 GHz)")
noise = db(K * T0 * 10e6) + 30 + 6  # 10 MHz, NF 6 dB
for r in (1000, 3000, 5000):
    fspl = 20 * math.log10(4 * math.pi * r * 2.44e9 / C)
    print(
        f"  {r} m: SNR {20 + 6 - fspl - noise:.1f} dB free space, "
        f"{20 + 6 - fspl - 20 - noise:.1f} dB with 20 dB obstruction"
    )  # EIRP 20 dBm, Gr 6 dBi

print("ACOUSTIC (75 dB SPL at 1 m, 16 mics = 12 dB, 12 dB harmonic gain; ASSUMED)")
for amb in (40, 45, 55):
    r = 1.0
    while 75 - 20 * math.log10(r) - 0.005 * r - amb + 24 > 6:
        r += 1
    print(f"  ambient {amb} dB: detection to {r:.0f} m")

print("EO/IR (0.35 m target, 2 deg narrow field of view)")
for name, px in (("EO", 1920), ("IR", 640)):
    ifov = math.radians(2) / px
    print(
        "  "
        + name
        + ": "
        + ", ".join(f"{0.35 / (ifov * r):.0f} px at {r} m" for r in (500, 1000, 2000, 3000))
    )

print("STATISTICS")
print(f"  runs for Pd 0.90 +/-0.03 at 95%: {math.ceil(1.96**2 * 0.9 * 0.1 / 0.03**2)}")
print(f"  event-free hours to show rate < 1/h at 95%: {-math.log(0.05):.1f}")
