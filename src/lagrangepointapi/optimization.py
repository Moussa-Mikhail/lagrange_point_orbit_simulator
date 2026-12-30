"""A local search over the satellite fields, independent of the displayed simulation."""

from collections.abc import Callable, Mapping
from math import inf, isfinite

import numpy as np

from lagrangepointapi.session import Session
from lagrangepointinputs.parameters import PARAMETER_GROUPS
from lagrangepointsimulator import Simulator
from lagrangepointsimulator.analytics import summarize


def _score(sim: Simulator) -> float:
    """A singular or non-finite trial must not replace a valid orbit."""
    try:
        with np.errstate(all="ignore"):
            sim.simulate()
            ratio = summarize(sim).instability
    except ArithmeticError:
        return inf
    return ratio if ratio is not None and isfinite(ratio) else inf


def minimize_instability(
    inputs: Mapping[str, str], fixed: set[str], *, cancelled: Callable[[], bool] = bool
) -> dict[str, str] | None:
    """Return only changed field texts, or None on cancellation. Both inputs and fixed use the form labels.

    Compare full runs at the user's time step and duration. Try both directions around each coordinate in turn,
    halving the steps after each sweep. Keep the previous value on ties, including blank default angles.
    """
    session = Session()
    if error := session.apply_inputs(inputs):
        raise ValueError(error)
    sim = session.sim
    free = {p.attribute: p.label for p in PARAMETER_GROUPS["Satellite Parameters"] if p.label not in fixed}
    if not free:
        raise ValueError("All satellite parameters are fixed. Clear at least one Fix box.")
    if sim.time_step == 0:
        raise ValueError("Choose a non-zero time step to minimize instability.")

    initial = {
        "speed": sim.speed,
        "vel_angle": sim.actual_vel_angle,
        "perturbation_angle": sim.actual_perturbation_angle,
        "perturbation_size": sim.perturbation_size,
    }
    # The ratio is undefined at the Lagrange point. Seed a free offset at 1% of the star-planet distance.
    if sim.perturbation_size == 0:
        if "perturbation_size" not in free:
            raise ValueError("Instability is undefined at zero offset. Unfix perturbation size or set it to non-zero.")
        sim.perturbation_size = 0.01 * sim.planet_distance

    steps = {
        "speed": 0.05,
        "vel_angle": 5.0,
        "perturbation_angle": 15.0,
        "perturbation_size": abs(sim.perturbation_size) / 4,
    }
    best = initial | {"perturbation_size": sim.perturbation_size}
    if cancelled():
        return None
    score = _score(sim)
    if not isfinite(score):
        raise ValueError("The starting orbit has no finite instability.")

    for sweep in range(8):
        for attribute, step in steps.items():
            if attribute not in free or score == 1:
                continue
            center = best[attribute]
            for delta in (-step, step):
                if cancelled():
                    return None
                value = center + delta / 2**sweep
                setattr(sim, attribute, value)
                trial = _score(sim)
                if trial < score:
                    best[attribute], score = value, trial
            setattr(sim, attribute, best[attribute])

    if cancelled():
        return None
    return {label: str(best[key]) for key, label in free.items() if best[key] != initial[key]}
