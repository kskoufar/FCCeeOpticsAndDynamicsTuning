"""Orbit correction, including live BPM alignment and orbit metrics."""

from copy import copy
from types import SimpleNamespace
import numpy as np
import xtrack as xt

from lattice_preparation.errors import get_bpm_alignment_variables
from lattice_preparation.knobs import knob_magnet_groups
from optics_tuning.correction_optimizer import correction_optimizer
from optics_tuning.response_builders import combine_corrector_responses, orbit_response


default_orbit_corr_settings = SimpleNamespace(
    orbit_tol=1e-5,
    rcond=1e-6,
)


def build_orbit_corr_optimizer(line, reference, *, plane, observation_names,
                               settings=None, **twiss_kwargs):
    """Build orbit correction at the supplied observation locations."""
    if plane not in ('x', 'y'):
        raise ValueError('Orbit plane must be x or y')
    if settings is None:
        settings = copy(default_orbit_corr_settings)
    circuits = line.metadata['correction_knobs']['orbit']
    alignment = get_bpm_alignment_variables(line)
    monitors = list(observation_names)
    targets = []
    for name in monitors:
        offset = alignment.get(name, {}).get('shift_' + plane)
        # Installed offsets stay live during ramps; absent offsets describe an ideal BPM.
        value = 0. if offset is None else line.ref[offset]
        target = xt.Target(plane, at=name, value=value,
                           tol=1e-15, weight=1., tag=f'{plane}@{name}')
        targets.append(target)

    vary = []
    for knob in circuits[plane]['knobs']:
        vary.append(xt.Vary(knob, step=1e-7))
    optimizer = correction_optimizer(
        line=line, reference_twiss=reference, settings=settings,
        method='4d', delta0=0., chrom=False, radiation_integrals=False,
        allow_twiss_failure=False,
        co_guess=dict(x=0, px=0, y=0, py=0, zeta=0, delta=0),
        **twiss_kwargs,
        compute_metrics=compute_metrics, goal=goal,
        print_metrics=print_metrics,
        name=f'orbit {plane}', vary=vary, targets=targets)
    optimizer.plane = plane
    optimizer.monitor_names = monitors
    optimizer.monitor_indices = reference.rows.indices[optimizer.monitor_names]
    optimizer.alignment_variables = alignment
    optimizer.rcond = settings.rcond
    record = circuits[plane]
    groups = knob_magnet_groups(line, record)
    sources = [name for members in groups for name in members]
    physical = orbit_response(reference, monitors, sources, plane)
    switch = line.metadata['correction_knobs'].get('switches', {}).get('orbit')
    response, _ = combine_corrector_responses(line, physical, record, groups, switch)
    optimizer.set_response(response)
    optimizer.orbit_tol = settings.orbit_tol

    return optimizer


def monitor_alignment(optimizer):
    coordinates = []
    for coordinate in ('shift_x', 'shift_y', 'rot_s_rad'):
        values = []
        for name in optimizer.monitor_names:
            variable = optimizer.alignment_variables.get(name, {}).get(coordinate)
            value = 0. if variable is None else optimizer.line.env[variable]
            values.append(float(value))
        coordinates.append(np.array(values, dtype=float))
    return coordinates


def orbit_error(optimizer, tw):
    dx, dy, roll = monitor_alignment(optimizer)
    x = tw.x[optimizer.monitor_indices] - dx
    y = tw.y[optimizer.monitor_indices] - dy
    if optimizer.plane == 'x':
        return x * np.cos(roll) + y * np.sin(roll)
    return -x * np.sin(roll) + y * np.cos(roll)


def compute_metrics(optimizer, tw):
    error = orbit_error(optimizer, tw)
    return {f'orbit_{optimizer.plane}_rms': float(np.sqrt(np.mean(error**2)))}


def goal(optimizer, tw):
    return optimizer.compute_metrics(tw)[f'orbit_{optimizer.plane}_rms'] <= optimizer.orbit_tol


def print_metrics(optimizer, tw, *, log=print):
    rms = optimizer.compute_metrics(tw)[f'orbit_{optimizer.plane}_rms']
    log(f'Orbit {optimizer.plane}: RMS {1e6 * rms:.3f} um '
        f'(goal {1e6 * optimizer.orbit_tol:.3f} um)')
