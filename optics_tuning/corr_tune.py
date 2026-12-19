"""Tune correction: targets, response, metrics, goals and reporting."""

from copy import copy
from types import SimpleNamespace
import numpy as np
import xtrack as xt

from lattice_preparation.knobs import strength_knob_record
from optics_tuning.correction_optimizer import correction_optimizer


default_tune_corr_settings = SimpleNamespace(
    tune_tol=1e-5,
)


def build_tune_corr_optimizer(line, reference, *, settings=None, **twiss_kwargs):
    """Build a correction optimizer with local targets, response and diagnostics."""
    if settings is None:
        settings = copy(default_tune_corr_settings)
    circuits = strength_knob_record(line.metadata['correction_knobs']['tunes'])
    knobs = circuits['knob_names']
    response = build_tune_response(
        reference, line=line, tune_knobs=knobs, **twiss_kwargs)
    targets = [
        xt.Target('qx', value=reference.qx,
                  tol=settings.tune_tol, tag='qx'),
        xt.Target('qy', value=reference.qy,
                  tol=settings.tune_tol, tag='qy')
    ]
    vary = []
    for knob in knobs:
        vary.append(xt.Vary(knob, step=1e-7))
    optimizer = correction_optimizer(
        line=line, reference_twiss=reference, settings=settings,
        method='4d', delta0=0., chrom=False, radiation_integrals=False,
        allow_twiss_failure=False,
        co_guess=dict(x=0, px=0, y=0, py=0, zeta=0, delta=0),
        **twiss_kwargs,
        compute_metrics=compute_metrics, goal=goal,
        print_metrics=print_metrics,
        name='tunes',
        nominal_knob_values=circuits['matched_knob_values'],
        vary=vary, targets=targets)
    optimizer.rcond = 0.
    optimizer.set_response(response)
    optimizer.tune_tol = settings.tune_tol

    return optimizer


def install_tune_knobs(line, *, families=('kqf2', 'kqd1')):
    """Install new family trims initialized to zero and return their names.

    Append to the existing family expressions so all dependent magnets follow
    the corrections without changing their individual strength expressions.
    """
    knobs = [f'd{family}_tune' for family in families]
    switch = 'on_tune_corr'
    assert all(knob not in line.vars for knob in knobs), 'Tune correction knobs already exist'
    line[switch] = 1.
    for family, knob in zip(families, knobs):
        line[knob] = 0.
        line.ref[family] += line.ref[switch] * line.ref[knob]
    line.metadata.setdefault('correction_knobs', {})['tunes'] = dict(
        strength_variables=list(families), knob_names=knobs, operation='additive',
        knob_units='m^-2', matched_knob_values=dict.fromkeys(knobs, 0.))
    return knobs


def compute_metrics(optimizer, tw):
    reference = optimizer.reference
    tunes = np.array([tw.qx, tw.qy])
    return dict(tunes=tunes, tune_error=tunes - np.array([reference.qx, reference.qy]))


def tune_goal(tw, reference, *, tolerance):
    error = np.array([tw.qx - reference.qx, tw.qy - reference.qy])
    return bool(np.all(np.abs(error) < tolerance))


def goal(optimizer, tw):
    return tune_goal(tw, optimizer.reference, tolerance=optimizer.tune_tol)


def print_metrics(optimizer, tw, *, log=print):
    m = optimizer.compute_metrics(tw)
    log('Tunes:', m['tunes'], 'error', m['tune_error'])


def build_tune_response(tw, *, line, tune_knobs, **twiss_kwargs):
    """Measure both tunes for each installed family knob, restoring every probe."""
    baseline = np.array(line.get(tune_knobs))
    jac = np.empty((2, len(tune_knobs)))
    try:
        for j, knob in enumerate(tune_knobs):
            line[knob] = baseline[j] + 1e-7
            probe = line.twiss(method='4d', delta0=0., chrom=False, radiation_integrals=False,
                               co_guess=tw.particle_on_co, **twiss_kwargs)
            jac[:, j] = (np.array([probe.qx, probe.qy]) - np.array([tw.qx, tw.qy])) / 1e-7
            line.set(tune_knobs, baseline)
    finally:
        line.set(tune_knobs, baseline)
    return jac
