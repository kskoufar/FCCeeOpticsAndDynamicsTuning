"""Check the injection calculation without rebuilding a collider."""

import subprocess
import sys
from types import SimpleNamespace
from unittest.mock import MagicMock

import numpy as np
import pytest
import xtrack as xt

from injection_tuning import injection
from shared.paths import project_root


script = project_root / 'injection_tuning' / '000_injection.py'


def run_cell(number, **variables):
    """Run one numbered study cell with the supplied interactive state."""
    source = script.read_text().split('# %% ')[number].partition('\n')[2]
    namespace = dict(injection=injection, np=np, **variables)
    exec(compile(source, str(script), 'exec'), namespace)
    return namespace


def test_injection_import_cell_from_its_folder():
    program = '''
import sys
from pathlib import Path
cell = sys.stdin.read()
exec(cell)
first_path = sys.path.copy()
exec(cell)
assert sys.path == first_path
assert project_root == Path.cwd().parent
assert injection is sys.modules['injection_tuning.injection']
assert 'injection' not in sys.modules
assert get_beam_beam_lens_strengths.__module__ == 'lattice_preparation.beam_beam'
assert 'lattice_preparation.machine_parameters' not in sys.modules
assert 'lattice_preparation.circuits_and_families' not in sys.modules
'''
    result = subprocess.run(
        [sys.executable, '-B', '-E', '-c', program], cwd=script.parent,
        input=script.read_text().split('# %% 2.')[0], capture_output=True, text=True, timeout=30)
    assert result.returncode == 0, result.stderr


def test_t_requires_its_own_injected_beam():
    settings = run_cell(2)
    with pytest.raises(ValueError, match="injected_beam"):
        run_cell(5, mode='t', injected_beam=settings['injected_beam'])


@pytest.mark.parametrize('sign', [-1, 1])
def test_injection_offset_uses_local_dispersion_and_leaves_no_delay(monkeypatch, sign):
    line = xt.Line(elements={'septum.p': xt.Marker(), 'drift': xt.Drift(length=100.)})
    tw_c = SimpleNamespace(slip_factor=4e-5, line_length=100.)
    injected = dict(normalized_emittance_x=1e-5, normalized_emittance_y=2e-7,
                    bunch_length=2.55e-3, energy_spread=0.376e-3)

    def covariance(nemitt_x, nemitt_y, gemitt_zeta):
        assert (nemitt_x, nemitt_y) == (1e-5, 2e-7)
        assert gemitt_zeta == pytest.approx(2.55e-3 * 0.376e-3)
        return SimpleNamespace(sigma_x=[0.4e-3])

    def twiss(trial, **kwargs):
        assert kwargs == dict(method='6d', radiation_analysis=True)
        delta = -trial['injection_delay'].shift_zeta / (4e-5 * 100.)
        # With 10 mm separation this gives a two-cycle (-2%, -0.5%) around the -1% root.
        return SimpleNamespace(dx=[sign * 100 * abs(delta)], requested_delta=delta,
                               rows=[SimpleNamespace(get_beam_covariance=covariance)])

    monkeypatch.setattr(xt.Line, 'twiss', twiss)
    delta, separation, tw_i, _ = injection.injection_optics(line, tw_c, injected, 1e-3, 3e-3, -0.02)
    assert delta == pytest.approx(-0.01, rel=1e-3)
    assert tw_i.requested_delta == pytest.approx(delta)
    assert separation == pytest.approx(-sign * 0.010)
    assert 'injection_delay' not in line.element_dict
    with pytest.raises(RuntimeError, match='did not converge'):
        injection.injection_optics(line, tw_c, injected, 1e-3, 3e-3, -0.02, max_iterations=2)


@pytest.mark.parametrize('sigma_i, expected', [(0.4e-3, 0.012), (1.5e-3, 0.018)])
def test_bump_respects_both_clearances_and_the_injection_side(sigma_i, expected):
    result = run_cell(6, sigma_x_c=0.002, sigma_x_i=sigma_i, dx_c=-1.4, x_separation=-0.018,
                      septum_thickness=0.003, secondary_half_gap=11, momentum_cut=0.0125,
                      delta_margin=0.003)
    assert result['x_bump'] == pytest.approx(-expected)
    assert result['x_offset'] == pytest.approx(-expected - 0.018)


def test_bunch_uses_full_covariance_and_off_momentum_orbit_once():
    line = xt.Line(elements=[xt.Drift(length=1.)])
    line.particle_ref = xt.Particles(p0c=45.6e9, mass0=xt.ELECTRON_MASS_EV)
    line.build_tracker()
    orbit = [0.013, 1e-6, -1e-5, 1e-7, -0.017, -0.01]
    coordinates = ['x', 'px', 'y', 'py', 'zeta', 'delta']
    tw_i = SimpleNamespace(**{key: [value] for key, value in zip(coordinates, orbit)})
    sigma = np.diag([1e-6, 1e-10, 4e-10, 1e-14, 6e-6, 1e-7])
    sigma[0, 5] = sigma[5, 0] = -2e-7
    bunch = injection.generate_bunch(line, tw_i, SimpleNamespace(Sigma=[sigma]), 32, 107)
    expected = np.random.default_rng(107).multivariate_normal(orbit, sigma, size=32)
    for key, values in zip(coordinates, expected.T):
        np.testing.assert_allclose(getattr(bunch, key), values, atol=2e-15, rtol=0)


def test_clearance_fails_on_opposite_side_even_for_a_large_orbit(monkeypatch):
    tw_c = {('x', 'septum.e'): 0.001, ('delta', 'septum.e'): -0.0004}
    tw_i = xt.Table(dict(name=np.array(['septum.e']), x=np.array([0.025]),
                         delta=np.array([-0.0105])))
    tw_i.damping_constants_turns = np.ones(3)
    cov_i = {('sigma_x', 'septum.e'): 1e-3}
    monkeypatch.setattr(injection, 'injection_optics', lambda *args: (-0.0101, -0.018, tw_i, cov_i))
    result = run_cell(5, mode='z', injected_beam=run_cell(2)['injected_beam'],
                      circulating=dict(beta_relativistic=1., gamma_relativistic=89000.),
                      line=None, tw_c=tw_c, septum='septum.e', sigma_x_c=0.002,
                      septum_thickness=3e-3, delta_start=-0.0106)
    assert result['orbit_delta'] == pytest.approx(-0.0101)
    assert result['orbit_separation'] == pytest.approx(0.024)
    assert not result['clearance_ok']


def test_tracking_restores_optics_even_if_it_fails():
    line = MagicMock()
    lens = line['beambeam_ipa']
    lens.scale_strength = 0.

    def interrupt_tracking(particles, num_turns, turn_by_turn_monitor):
        assert lens.scale_strength == 0.75
        line.configure_radiation.assert_called_with(model='quantum', model_beamstrahlung='quantum')
        raise RuntimeError('tracking interrupted')

    line.track.side_effect = interrupt_tracking
    with pytest.raises(RuntimeError, match='tracking interrupted'):
        run_cell(8, line=line, lenses={'beambeam_ipa': 0.}, bunch=MagicMock(), n_turns=5,
                 machine={'beam_beam': {'ramp_strength': 0.75}})
    assert lens.scale_strength == 0.
    line.configure_radiation.assert_called_with(model='mean')
