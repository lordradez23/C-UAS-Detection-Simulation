"""Signal-level (L2) radar model: pulse-by-pulse I/Q for one target in its range cell.

Every reflecting point contributes a phase of -4 pi R / wavelength, with R its own
distance at each pulse. Doppler, rotor flashes and wingbeats all follow from that;
none is added by hand. Noise power is 1 per pulse. Range compression is assumed
ideal, so only the time axis across pulses is modelled.
"""

import math
from collections.abc import Callable

import numpy as np
from numpy.typing import NDArray

from cuas.geometry import Array
from cuas.scenario import Platform, Radar
from cuas.sim.radar_equation import mean_snr
from cuas.sim.shapes import SHAPES, Rotor, Shape, Wings

ComplexArray = NDArray[np.complex128]


SPEED_SPREAD = 0.03  # relative difference in speed between rotors


def synthesise(
    radar: Radar,
    platform: Platform,
    rcs_m2: float,
    position: Array,
    velocity: Array,
    duration_s: float,
    rng: np.random.Generator,
    *,
    noise: bool = True,
    moving_parts: bool = True,
    shape: Shape | None = None,
) -> ComplexArray:
    """I/Q samples, one per pulse, for a target at ``position`` relative to the radar.

    ``moving_parts=False`` leaves out rotors and wings, for comparison with L1, whose
    detection probability counts the body alone. ``shape`` replaces the typical one for
    this platform.
    """
    pulses = round(duration_s * radar.pulse_rate_hz)
    time = np.arange(pulses) / radar.pulse_rate_hz
    track = position + time[:, None] * velocity
    distance = np.linalg.norm(track, axis=1)
    towards = position / np.linalg.norm(position)

    def amplitude(rcs: float) -> float:
        snr_per_pulse = mean_snr(radar, float(distance[0]), rcs, 1 / radar.pulse_rate_hz)
        return math.sqrt(snr_per_pulse)

    fade = complex(*rng.normal(0, math.sqrt(0.5), 2))  # Swerling 1: fixed within the dwell
    echo = np.full(pulses, fade * amplitude(rcs_m2), dtype=np.complex128)
    if moving_parts:
        echo += _moving_parts(
            shape or SHAPES[platform], radar, amplitude, towards, velocity, time, rng
        )
    echo *= np.exp(-4j * np.pi * distance / radar.wavelength_m)
    if noise:
        echo += rng.normal(0, math.sqrt(0.5), (pulses, 2)) @ np.array([1, 1j])
    return echo


def _moving_parts(
    shape: Shape,
    radar: Radar,
    amplitude: Callable[[float], float],
    towards: Array,
    velocity: Array,
    time: Array,
    rng: np.random.Generator,
) -> ComplexArray:
    # Beyond the first few metres, a point's extra distance is its offset along the line of sight.
    offsets, share = (
        _rotor_points(shape, radar, towards, velocity, time, rng)
        if isinstance(shape, Rotor)
        else _wing_points(shape, radar, towards, velocity, time, rng)
    )
    part_rcs = shape.blade_rcs_m2 if isinstance(shape, Rotor) else shape.wing_rcs_m2
    moving = np.exp(-4j * np.pi * offsets / radar.wavelength_m).sum(axis=0)
    return np.asarray(amplitude(part_rcs) * share * moving, dtype=np.complex128)


def _heading(velocity: Array) -> float:
    return math.atan2(velocity[0], velocity[1])


def _points_along(length_m: float, radar: Radar) -> Array:
    """Positions along a blade or wing, close enough together to act as a solid edge."""
    n = math.ceil(length_m / (radar.wavelength_m / 8))
    return (np.arange(n) + 0.5) * length_m / n


def _rotor_points(
    rotor: Rotor,
    radar: Radar,
    towards: Array,
    velocity: Array,
    time: Array,
    rng: np.random.Generator,
) -> tuple[Array, float]:
    """Offset of each blade point along the line of sight, over time, and its share."""
    radii = _points_along(rotor.radius_m, radar)
    heading = _heading(velocity)
    across = np.array([math.cos(heading), -math.sin(heading), 0.0])
    second = (
        np.array([0.0, 0.0, 1.0])
        if rotor.faces_forward
        else np.array([math.sin(heading), math.cos(heading), 0.0])
    )
    offsets = []
    for _ in range(rotor.count):
        speed = rotor.speed_hz * (1 + SPEED_SPREAD * rng.normal())
        start = rng.uniform(0, 2 * np.pi)
        for blade in range(rotor.blades):
            angle = start + 2 * np.pi * (speed * time + blade / rotor.blades)
            along = np.cos(angle) * (across @ towards) + np.sin(angle) * (second @ towards)
            offsets.append(radii[:, None] * along)
    return np.concatenate(offsets), 1 / len(radii)


def _wing_points(
    wings: Wings,
    radar: Radar,
    towards: Array,
    velocity: Array,
    time: Array,
    rng: np.random.Generator,
) -> tuple[Array, float]:
    """Two-section wings: the outer half lags the inner by a quarter beat."""
    half = wings.span_m / 2
    along_section = _points_along(half, radar)
    heading = _heading(velocity)
    across = np.array([math.cos(heading), -math.sin(heading), 0.0])
    phase = 2 * np.pi * wings.beat_hz * time + rng.uniform(0, 2 * np.pi)
    inner = wings.amplitude_rad * np.sin(phase)
    outer = inner + 0.5 * wings.amplitude_rad * np.sin(phase - np.pi / 2)
    offsets = []
    for side in (-1.0, 1.0):
        sideways, up = side * float(across @ towards), float(towards[2])
        inner_step = np.cos(inner) * sideways + np.sin(inner) * up
        outer_step = np.cos(outer) * sideways + np.sin(outer) * up
        offsets.append(along_section[:, None] * inner_step)
        offsets.append(half * inner_step + along_section[:, None] * outer_step)
    return np.concatenate(offsets), 1 / (2 * len(along_section))


def doppler_power(iq: ComplexArray) -> Array:
    """Power in each Doppler bin, in units of mean noise power per bin."""
    return np.asarray(np.abs(np.fft.fft(iq)) ** 2 / len(iq), dtype=np.float64)


def doppler_bin(radar: Radar, radial_velocity: float, pulses: int) -> int:
    """Bin in which a point moving at this radial velocity appears, aliasing included."""
    frequency = -2 * radial_velocity / radar.wavelength_m
    return round(frequency / radar.pulse_rate_hz * pulses) % pulses


def spectrogram(
    radar: Radar, iq: ComplexArray, window: int = 64, step: int = 4
) -> tuple[Array, Array, Array]:
    """Radial velocity content over time: times, velocities (ascending) and power.

    Power is in units of mean noise power.
    """
    taper = np.hanning(window)
    starts = np.arange(0, len(iq) - window + 1, step)
    frames = np.stack([iq[s : s + window] for s in starts]) * taper
    power = np.abs(np.fft.fftshift(np.fft.fft(frames, axis=1), axes=1)) ** 2 / np.sum(taper**2)
    frequency = np.fft.fftshift(np.fft.fftfreq(window, 1 / radar.pulse_rate_hz))
    velocity = -frequency * radar.wavelength_m / 2
    times = (starts + window / 2) / radar.pulse_rate_hz
    return times, velocity[::-1], power[:, ::-1].T


SIGNATURE_WINDOW = 128  # pulses: 12.8 ms, or 1.25 m/s, with the default radar
SIGNATURE_STEP = 32


def signature_power(radar: Radar, iq: ComplexArray, body_velocity: float) -> tuple[Array, Array]:
    """What the radar passes on from a long dwell: velocities, and power over time in dB.

    Returns within the Doppler notch are removed, as in the search. Velocities are then
    counted from ``body_velocity``, so that the picture shows what the target's parts do
    and not how fast it is going. 0 dB is the mean noise level.
    """
    pulses = np.arange(len(iq))
    frequency = np.fft.fftfreq(len(iq), 1 / radar.pulse_rate_hz)
    spectrum = np.fft.fft(iq)
    spectrum[np.abs(frequency) * radar.wavelength_m / 2 < radar.notch_mps] = 0
    shift = 4j * np.pi * body_velocity / radar.wavelength_m / radar.pulse_rate_hz
    centred = np.fft.ifft(spectrum) * np.exp(shift * pulses)
    _, velocities, power = spectrogram(radar, centred, SIGNATURE_WINDOW, SIGNATURE_STEP)
    return velocities, 10 * np.log10(np.maximum(power, 0.01))
