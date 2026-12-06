"""Run the constructor's optics cell on a ring with known linear optics."""

from types import SimpleNamespace

import numpy as np
import pytest
import xpart as xp
import xtrack as xt

from errors import ERROR_FAMILY_SWITCHES
from constructor_cells import run_cells, run_optics_cells, settings_namespace


def test_nominal_optics_reports_configured_ips_and_preserves_the_ring(capsys):
    line = xt.Line(elements={
        'collision_left': xt.Marker(),
        'ring_map': xt.LineSegmentMap(length=100., qx=.31, qy=.32,
                                      dqx=1.7, dqy=-2.4, betx=2., bety=3.),
        'collision_right': xt.Marker()},
        element_names=['collision_left', 'ring_map', 'collision_right'])
    line.particle_ref = xp.Particles(p0c=45.6e9, mass0=xp.ELECTRON_MASS_EV)
    line.configure_radiation(model='mean')
    settings = line.get('ring_map').to_dict()
    names = list(line.element_names)
    namespace = run_optics_cells(
        line, {'COLLISION_POINTS': ['collision_left', 'collision_right']})
    twiss = namespace['tw4d']
    assert twiss.qx == pytest.approx(.31, abs=1e-10)
    assert twiss.qy == pytest.approx(.32, abs=1e-10)
    assert twiss.dqx == pytest.approx(1.7, abs=1e-7)
    assert twiss.dqy == pytest.approx(-2.4, abs=1e-7)
    for ip in ('collision_left', 'collision_right'):
        assert twiss['betx', ip] == pytest.approx(2.)
        assert twiss['bety', ip] == pytest.approx(3.)
    assert line._radiation_model is None
    assert all(switch not in line.vars for switch in ERROR_FAMILY_SWITCHES)
    assert list(line.element_names) == names
    np.testing.assert_equal(line.get('ring_map').to_dict(), settings)
    output = capsys.readouterr().out
    assert 'Qx = 0.3100000000' in output and 'Qy = 0.3200000000' in output
    assert 'dQx' in output and 'dQy' in output and '[m]' in output
    assert 'collision_left: betx = 2, bety = 3' in output
    assert 'collision_right: betx = 2, bety = 3' in output


def test_nominal_optics_switches_off_saved_errors_before_twiss(tmp_path):
    line = xt.Line(elements={'qf': xt.Quadrupole(length=.4, k1=.5), 'd1': xt.Drift(length=1.),
                             'qd': xt.Quadrupole(length=.4, k1=-.5), 'd2': xt.Drift(length=1.)})
    line.particle_ref = xp.Particles(p0c=45.6e9, mass0=xp.ELECTRON_MASS_EV)
    nominal = line.twiss(method='4d')
    for switch in ERROR_FAMILY_SWITCHES:
        line[switch] = 1.
    line.ref['qf'].k1 = .5 + .005 * line.ref['on_error_field']
    saved = tmp_path / 'errors_on.json'
    line.to_json(saved)
    line = xt.load(saved)
    assert line['qf'].k1 == pytest.approx(.505)

    ns = run_optics_cells(line, {'COLLISION_POINTS': []})
    twiss = ns['tw4d']
    assert ns['nominal_targets'] == dict(qx=round(nominal.qx, 4), qy=round(nominal.qy, 4),
                                        dqx=round(nominal.dqx, 2), dqy=round(nominal.dqy, 2))
    assert all(line[switch] == 0. for switch in ERROR_FAMILY_SWITCHES)
    assert line['qf'].k1 == pytest.approx(.5)
    assert twiss.qx == pytest.approx(nominal.qx, abs=1e-10)
    assert twiss.qy == pytest.approx(nominal.qy, abs=1e-10)


@pytest.mark.parametrize('installed', [False, True])
def test_matching_uses_loaded_optics_and_disables_installed_errors(installed, monkeypatch):
    line = xt.Line(elements={'ring': xt.LineSegmentMap(length=100., qx=.312345, qy=.327866,
                                                       dqx=1.738, dqy=-2.426)})
    line.particle_ref = xp.Particles(p0c=45.6e9, mass0=xp.ELECTRON_MASS_EV)
    ns = settings_namespace()
    ns.update(line=line, collision_ips=[], SIDEBAND=.35)
    run_cells(ns, 7)
    expected = dict(qx=.3123, qy=.3279, dqx=1.74, dqy=-2.43)
    assert ns['nominal_targets'] == expected

    line['ring'].qx = .41
    if installed:
        line['on_error_field'] = 1.
    steps = []
    ns['tw6d'] = SimpleNamespace(qs=.04)
    final_twiss = line.twiss(method='4d')

    def check_match(line, targets, tune_knobs, chromaticity_knobs):
        steps.append('match')
        assert targets == pytest.approx(dict(expected, qx=.28 + .35 * .04))
        assert ('on_error_field' in line.vars) == installed
        if installed:
            assert line['on_error_field'] == 0.

    def calculate_twiss(**kwargs):
        steps.append('twiss')
        return final_twiss

    monkeypatch.setattr(line, 'compensate_radiation_energy_loss', lambda: steps.append('compensate'))
    monkeypatch.setattr(line, 'twiss', calculate_twiss)
    ns.update(match_tune_chroma=check_match, tune_knobs=[], chromaticity_knobs=[],
              knobs=SimpleNamespace(record_matched_settings=lambda line: None))
    run_cells(ns, 14)
    assert steps == ['match', 'compensate', 'twiss']
    assert ns['tw_matched'] is final_twiss
    assert ns['nominal_targets'] == expected
