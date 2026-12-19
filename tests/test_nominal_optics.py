"""Run the constructor's optics cell on a ring with known linear optics."""

from types import SimpleNamespace

import numpy as np
import pytest
import xpart as xp
import xtrack as xt

from shared import lattice_tools
from lattice_preparation.errors import error_family_switches, disable_error_families
from constructor_cells import run_cells, run_optics_cells, settings_namespace


def test_nominal_optics_preserves_the_ring_and_reports_only_on_request(capsys):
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
    namespace = run_optics_cells(line, ['collision_left', 'collision_right'])
    twiss = namespace['tw4d']
    assert twiss.qx == pytest.approx(.31, abs=1e-10)
    assert twiss.qy == pytest.approx(.32, abs=1e-10)
    assert twiss.dqx == pytest.approx(1.7, abs=1e-7)
    assert twiss.dqy == pytest.approx(-2.4, abs=1e-7)
    for ip in ('collision_left', 'collision_right'):
        assert twiss['betx', ip] == pytest.approx(2.)
        assert twiss['bety', ip] == pytest.approx(3.)
    assert line._radiation_model is None
    assert all(switch not in line.vars for switch in error_family_switches)
    assert list(line.element_names) == names
    np.testing.assert_equal(line.get('ring_map').to_dict(), settings)
    output = capsys.readouterr().out
    assert 'Nominal tunes' not in output and 'Chromaticities' not in output
    assert 'Interaction-point beta functions' not in output

    lattice_tools.print_4d_optics(twiss, namespace['beam_beam_settings']['ips'])
    output = capsys.readouterr().out
    assert 'Qx = 0.3100000000' in output and 'Qy = 0.3200000000' in output
    assert 'dQx' in output and 'dQy' in output and '[m]' in output
    assert 'collision_left: betx = 2, bety = 3' in output
    assert 'collision_right: betx = 2, bety = 3' in output


def test_nominal_optics_measures_loaded_errors_until_user_disables_them(tmp_path):
    line = xt.Line(elements={'qf': xt.Quadrupole(length=.4, k1=.5), 'd1': xt.Drift(length=1.),
                             'qd': xt.Quadrupole(length=.4, k1=-.5), 'd2': xt.Drift(length=1.)})
    line.particle_ref = xp.Particles(p0c=45.6e9, mass0=xp.ELECTRON_MASS_EV)
    nominal = line.twiss(method='4d')
    for switch in error_family_switches:
        line[switch] = 1.
    line.ref['qf'].k1 = .5 + .005 * line.ref['on_error_field']
    with_errors = line.twiss(method='4d')
    saved = tmp_path / 'errors_on.json'
    line.to_json(saved)
    line = xt.load(saved)
    assert line['qf'].k1 == pytest.approx(.505)

    ns = run_optics_cells(line, [])
    twiss = ns['tw4d']
    for quantity in ('qx', 'qy', 'dqx', 'dqy'):
        assert twiss[quantity] == pytest.approx(with_errors[quantity])
    assert all(line[switch] == 1. for switch in error_family_switches)
    disable_error_families(line)
    twiss = run_optics_cells(line, [])['tw4d']
    assert all(line[switch] == 0. for switch in error_family_switches)
    assert line['qf'].k1 == pytest.approx(.5)
    assert twiss.qx == pytest.approx(nominal.qx, abs=1e-10)
    assert twiss.qy == pytest.approx(nominal.qy, abs=1e-10)


@pytest.mark.parametrize('installed', [False, True])
@pytest.mark.parametrize(('sideband', 'qx_target'), [(None, .4123), (0., .40), (.35, .414)])
def test_matching_uses_tapered_optics_and_keeps_user_error_settings(installed, sideband, qx_target, monkeypatch):
    line = xt.Line(elements={'ring': xt.LineSegmentMap(length=100., qx=.312345, qy=.327866,
                                                       dqx=1.738, dqy=-2.426)})
    line.particle_ref = xp.Particles(p0c=45.6e9, mass0=xp.ELECTRON_MASS_EV)
    ns = settings_namespace()
    ns.update(line=line, sideband=sideband)
    ns['beam_beam_settings']['ips'] = []
    if installed:
        run_cells(ns, 7)  # The optional 4D measurement differs from the tapered optics.
    expected = dict(qx=.4123, qy=.3281, dqx=1.81, dqy=-2.39)

    line['ring'].qx = .41
    if installed:
        line['on_error_field'] = 1.
    steps = []
    ns['tw6d'] = SimpleNamespace(qx=.412345, qy=.328123, dqx=1.812, dqy=-2.394, qs=.04)
    final_twiss = line.twiss(method='4d')

    def check_match(line, targets, tune_knobs, chromaticity_knobs):
        steps.append('match')
        assert targets == pytest.approx(dict(expected, qx=qx_target))
        assert ('on_error_field' in line.vars) == installed
        if installed:
            assert line['on_error_field'] == 1.

    def calculate_twiss(**kwargs):
        steps.append('twiss')
        return final_twiss

    monkeypatch.setattr(line, 'compensate_radiation_energy_loss', lambda: steps.append('compensate'))
    monkeypatch.setattr(line, 'twiss', calculate_twiss)
    ns.update(tune_knobs=[], chromaticity_knobs=[])
    monkeypatch.setattr(lattice_tools, 'match_tune_chroma', check_match)
    monkeypatch.setattr(ns['knobs'], 'record_matched_settings', lambda line: None)
    run_cells(ns, 13)
    assert steps == ['match', 'compensate', 'twiss']
    assert ns['tw_matched'] is final_twiss
    assert ns['targets'] == pytest.approx(dict(expected, qx=qx_target))
    assert 'matched_working_point' not in line.metadata


def test_matcher_runs_each_time_with_the_supplied_targets(monkeypatch):
    knobs = settings_namespace()['knobs']
    targets = dict(qx=170.16234, qy=138.2, dqx=4.05, dqy=5.1)
    line = SimpleNamespace(compensate_radiation_energy_loss=lambda: None,
                           twiss=lambda **kwargs: targets.copy())
    calls = []
    monkeypatch.setattr(lattice_tools, 'match_tune_chroma',
                        lambda line, values, *args: calls.append(values.copy()))
    monkeypatch.setattr(knobs, 'record_matched_settings', lambda line: None)

    first = knobs.match_tune_and_chroma(line, targets, [], [])
    second = knobs.match_tune_and_chroma(line, targets, [], [])
    assert calls == [targets, targets]
    assert first is not second


def test_matching_uses_each_beams_current_synchrotron_tune(monkeypatch):
    ns = settings_namespace()
    ns['sideband'] = .2
    nominal = dict(qx=.3123, qy=.3279, dqx=1.74, dqy=-2.43)
    for prefix, qs in [('', .04), ('opposing_beam_', .05)]:
        ns[prefix + 'line'] = SimpleNamespace(
            compensate_radiation_energy_loss=lambda: None,
            twiss=lambda **kwargs: nominal)
        ns[prefix + 'tw6d'] = SimpleNamespace(**nominal, qs=qs)
    ns.update(tune_knobs=[], chromaticity_knobs=[], opposing_beam_tune_knobs=[], opposing_beam_chroma_knobs=[])
    monkeypatch.setattr(lattice_tools, 'match_tune_chroma', lambda *args: None)
    monkeypatch.setattr(ns['knobs'], 'record_matched_settings', lambda line: None)

    run_cells(ns, 13)

    assert ns['targets'] == pytest.approx(dict(nominal, qx=.28 + .2 * .04))
    assert ns['opposing_beam_targets'] == pytest.approx(dict(nominal, qx=.30 + .2 * .05))
