"""Exercise the constructor's radiation-equilibrium cell on a native electron ring."""

import numpy as np
import pytest
import xpart as xp
import xtrack as xt
from scipy.constants import c

from constructor_cells import run_radiation_cells


@pytest.mark.parametrize('rf_definition', ['frequency', 'harmonic'])
def test_radiation_equilibrium_preserves_model_rf_and_closes_energy_balance(
        temp_context_default_func, rf_definition):
    env = xt.Environment(particle_ref=xp.Particles(
        p0c=5e9, mass0=xp.ELECTRON_MASS_EV, q0=1.))
    names = []
    for cell in range(8):
        for plane, strength in [('f', .5), ('d', -.5)]:
            quad, drift, bend = [f'{kind}_{plane}{cell}' for kind in ('quad', 'drift', 'bend')]
            env.new(quad, xt.Quadrupole, length=.4, k1=strength, num_multipole_kicks=8)
            env.new(drift, xt.Drift, length=1.)
            env.new(bend, xt.Bend, length=1., angle=.02)
            names.extend([quad, drift, bend])
    line = env.new_line(components=names)
    if rf_definition == 'frequency':
        rf = dict(frequency=80 * float(line.particle_ref.beta0[0]) * c / line.get_length())
    else:
        rf = dict(harmonic=80.)
    env.new('fundamental', xt.Cavity, voltage=1e6, phase=np.pi, **rf)
    env.new('inactive_harmonic', xt.Cavity, voltage=0., harmonic=160., phase=np.pi)
    line.append('fundamental')
    line.append('inactive_harmonic')
    line['on_error_field'] = 0.
    line.configure_radiation(model=None)
    before = {name: {key: float(getattr(line.get(name), key)) for key in
                    ('voltage', 'frequency', 'harmonic', 'phase', 'lag')}
              for name in ('fundamental', 'inactive_harmonic')}
    element_names = list(line.element_names)
    namespace = run_radiation_cells(line)
    twiss = namespace['tw6d']
    assert line._radiation_model == 'mean' and line['on_error_field'] == 0.
    assert list(line.element_names) == element_names
    for name, settings in before.items():
        for key, value in settings.items():
            assert float(getattr(line.get(name), key)) == value
    assert twiss.energy_loss > 0.
    assert twiss.qs > 0.
    assert np.isfinite(twiss.damping_constants_s).all()
    assert np.all(twiss.damping_constants_s > 0.)
    assert twiss.eq_gemitt_x > 0. and twiss.eq_gemitt_zeta > 0.
    assert abs(twiss.delta[-1] - twiss.delta[0]) < 1e-10
    assert abs(line.get('fundamental').phase_taper) > 0.
    assert line.get('inactive_harmonic').voltage == 0.
