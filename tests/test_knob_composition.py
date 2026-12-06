"""A saved strength retains the order of its tuning and study controls on reinstallation."""

from copy import deepcopy

import numpy as np
import pytest
import xtrack as xt

from lattice_preparation import knobs


def model():
    env = xt.Environment()
    env['kf'] = .2
    env.new('q', xt.Quadrupole, length=2., k1='kf', knl=[0., 0., 0., .08])
    env.new('s', xt.Sextupole, length=.5, k2=1.4)
    env.new('h', xt.Multipole, knl=[0.])
    return env.new_line(components=['q', 's', 'h'])


def test_custom_layers_preserve_all_study_controls_and_independent_octupole(tmp_path):
    line = model()
    recipe = dict(
        NONLINEAR=dict(knobs=[dict(knob_name='ramp')]),
        ORBIT=dict(knobs=[dict(knob_name='kick', targets=[dict(elements='h', field='knl[0]')])]),
        OPTICS=dict(knobs=[dict(knob_name='optics_q', targets=[dict(elements='q')])]),
        COUPLING=dict(knobs=[dict(knob_name='skew_s', targets=[dict(elements='s', field='ksl[1]')])]),
        TUNE=dict(switch='ts', knobs=[dict(knob_name='tune', targets=[dict(variables='kf')])]),
        SECOND_ORDER_CHROMATICITY=dict(knobs=[
            dict(knob_name='oct', targets=[dict(elements_controlled_by='kf', field='knl[3]')])]))

    def install(line):
        knobs.install_lattice_knobs(line, recipe)
        knobs.install_knob(line, dict(knob_name='gain', targets=[dict(variables='kf')]), switch='gain_switch', type='scale')
        knobs.install_knob(line, dict(knob_name='offset', targets=[dict(variables='kf')]))
        knobs.install_knob(line, dict(knob_name='q_gain', targets=[dict(elements='q')]), type='scale')
        knobs.install_knob(line, dict(knob_name='kick_gain', targets=[dict(elements='h', field='knl[0]')]), type='scale')
        knobs.install_knob(line, dict(knob_name='skew_gain', targets=[dict(elements='s', field='ksl[1]')]), type='scale')
        knobs.install_knob(line, dict(knob_name='oct_gain', targets=[dict(elements='q', field='knl[3]')]), type='scale')
        knobs.install_knob(line, dict(knob_name='sext_bias', targets=[dict(elements='s')]))

    install(line)
    line.set(dict(tune=.02, ts=.5, gain=1.2, gain_switch=.5, offset=.04, q_gain=1.5,
                  kick=.01, kick_gain=1.1, optics_q=.003, skew_s=.004, skew_gain=.7,
                  oct=.03, oct_gain=1.3, sext_bias=.1, ramp=0.))
    assert line['q'].k1 == pytest.approx((((.2 + .5 * .02) * .5 * 1.2 + .04) + .003) * 1.5)
    assert line['h'].knl[0] == pytest.approx(-.01 * 1.1)
    assert line['s'].ksl[1] == pytest.approx(.004 * .7)
    assert line['q'].knl[3] == pytest.approx(.03 * 2 * 1.3)
    assert line['s'].k2 == pytest.approx(.1)
    path = tmp_path / 'composed.json'
    line.to_json(path)
    line = xt.load(path, with_progress=False)
    before = deepcopy(line.to_dict())
    install(line)
    np.testing.assert_equal(line.to_dict(), before)
    line['ramp'] = .5
    assert line['q'].knl[3] == pytest.approx((.5 * .08 + .03 * 2) * 1.3)
    assert line['s'].k2 == pytest.approx(.5 * 1.4 + .1)


def test_unregistered_outer_factor_cannot_disguise_a_changed_additive_trim():
    line = model()
    tune = dict(knobs=[dict(knob_name='trim', targets=[dict(variables='kf')])])
    knobs.install_tune_knobs(line, tune)
    line['unknown_gain'] = 2.
    line.ref['kf'] *= line.ref['unknown_gain']
    with pytest.raises(ValueError, match='trim|connection'):
        knobs.install_tune_knobs(line, tune)


def test_installing_the_custom_trim_before_the_nonlinear_ramp_retains_that_order():
    line = model()
    custom = dict(knob_name='extra', targets=[dict(elements='s')])
    knobs.install_knob(line, custom)
    assert line.metadata['correction_knobs']['custom']['extra']['targets'][str(line.ref['s'].k2)] == 'lattice_field'
    knobs.install_nonlinear_switch(line)
    line['extra'], line['on_nonlinear'] = .1, .5
    assert line['s'].k2 == pytest.approx(.5 * (1.4 + .1))
    before = deepcopy(line.to_dict())
    knobs.install_knob(line, custom)
    knobs.install_nonlinear_switch(line)
    np.testing.assert_equal(line.to_dict(), before)


def test_registered_independent_study_trim_stays_outside_the_ramp_when_the_field_gains_a_term():
    line = model()
    knobs.install_nonlinear_switch(line)
    knobs.install_knob(line, dict(knob_name='extra', targets=[dict(elements='s')]))
    assert line.metadata['correction_knobs']['custom']['extra']['targets'][str(line.ref['s'].k2)] == 'independent_field'
    line['extra'], line['lattice_bias'] = .1, .02
    line.ref['s'].k2 += line.ref['lattice_bias']
    knobs.install_nonlinear_switch(line)
    for ramp in (0., .5, 1.):
        line['on_nonlinear'] = ramp
        assert line['s'].k2 == pytest.approx((1.4 + .02) * ramp + .1)


def test_tune_scale_and_local_trim_can_follow_custom_knobs():
    line = model()
    family_offset = dict(knob_name='extra', targets=[dict(variables='kf')])
    local_gain = dict(knob_name='gain', targets=[dict(elements='q')])
    tune = dict(switch='ts', knobs=[dict(knob_name='tune', targets=[dict(variables='kf')])])
    local = dict(switch='os', knobs=[dict(knob_name='optics', targets=[dict(elements='q')])])
    knobs.install_knob(line, family_offset)
    knobs.install_knob(line, local_gain, type='scale')
    knobs.install_tune_knobs(line, tune, type='scale')
    knobs.install_optics_knobs(line, local)
    line.set(dict(extra=.03, ts=.5, tune=1.2, gain=1.3, os=.7, optics=.01))
    assert line['q'].k1 == pytest.approx((.2 + .03) * .5 * 1.2 * 1.3 + .7 * .01)
    before = deepcopy(line.to_dict())
    knobs.install_knob(line, family_offset)
    knobs.install_knob(line, local_gain, type='scale')
    knobs.install_tune_knobs(line, tune, type='scale')
    knobs.install_optics_knobs(line, local)
    np.testing.assert_equal(line.to_dict(), before)


def test_upgrading_an_earlier_family_scale_leaves_the_later_study_offset_independent():
    line = model()
    line['kf_tune_corr'] = 1.2
    line.ref['kf'] *= line.ref['kf_tune_corr']
    offset = dict(knob_name='extra', targets=[dict(variables='kf')])
    knobs.install_knob(line, offset)
    line['extra'] = .03
    knobs.install_tune_knobs(line, families=['kf'], type='scale')
    line['on_tune_corr'] = 0.
    assert line['q'].k1 == pytest.approx(.03)
    line['on_tune_corr'] = .5
    assert line['q'].k1 == pytest.approx(.2 * 1.2 * .5 + .03)
    before = deepcopy(line.to_dict())
    knobs.install_knob(line, offset)
    knobs.install_tune_knobs(line, families=['kf'], type='scale')
    np.testing.assert_equal(line.to_dict(), before)
