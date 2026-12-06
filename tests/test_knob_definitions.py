"""Standalone knobs connect lattice variables or selected element strengths."""

import pytest
import xtrack as xt

from lattice_preparation import knobs
from lattice_preparation.circuits_and_families import remember_main_field


@pytest.fixture
def line(temp_context_default_func):
    env = xt.Environment()
    env['kf'], env['kd'], env['bend_angle'] = .3, -.4, .1
    env.new('qf', xt.Quadrupole, length=2., k1='kf')
    env.new('qd', xt.Quadrupole, length=3., k1='kd')
    env.new('bend', xt.Bend, length=2., angle='bend_angle')
    env.new('skew', xt.Multipole, ksl=[0., .2])
    return env.new_line(components=['qf', 'qd', 'qf', 'bend', 'skew'])


def test_shared_variable_scale_preserves_values_through_reload_and_reinstall(line, tmp_path):
    definition = dict(knob_name='gradient_scale', targets=[dict(variables=['kf', 'kd'])])
    knobs.install_knob(line, definition, type='scale')
    assert line['gradient_scale'] == 1.
    line['gradient_scale'] = .5
    path = tmp_path / 'scaled.json'
    line.to_json(path)
    line = xt.load(path, with_progress=False)
    knobs.install_knob(line, definition, type='scale')
    assert line['gradient_scale'] == .5
    assert line['qf'].k1 == pytest.approx(.15)
    assert line['qd'].k1 == pytest.approx(-.2)


def test_shared_knob_cannot_be_extended_to_its_own_input(line):
    knobs.install_knob(line, dict(knob_name='gain', targets=[dict(variables='kf')]), type='scale')
    line.ref['gain'] = line.ref['kd']
    with pytest.raises(ValueError, match='gain already depends'):
        knobs.install_knob(line, dict(knob_name='gain', targets=[dict(variables=['kf', 'kd'])]), type='scale')
    assert line.ref['kd']._expr is None


def test_weighted_signed_targets_and_group_switch_survive_reload(line, tmp_path):
    pair = dict(elements={'qf': 1, 'qd': -1}, field='ksl[1]',
                weight=dict(name='pair_weight', value=2.))
    command = dict(knob_name='trim', targets=[pair, dict(elements='bend', field='knl[0]')])
    recipe = dict(CUSTOM=dict(switch='trim_on', knobs=[command]))
    assert knobs.install_knobs(line, recipe)['custom'] == ['trim']
    line['trim'] = .01
    assert line['qf'].ksl[1] == pytest.approx(.02)
    assert line['qd'].ksl[1] == pytest.approx(-.02)
    assert line['bend'].knl[0] == pytest.approx(.01)
    line['pair_weight'] = 3.
    path = tmp_path / 'weighted.json'
    line.to_json(path)
    line = xt.load(path, with_progress=False)
    knobs.install_knobs(line, recipe)
    assert line['pair_weight'] == 3.
    assert line['qf'].ksl[1] == pytest.approx(.03)
    line['trim_on'] = 0.
    assert line['qf'].ksl[1] == line['qd'].ksl[1] == line['bend'].knl[0] == 0.


def test_weighted_scale_changes_strength_relative_to_neutral_command(line):
    target = dict(elements={'qf': 1, 'qd': -1}, weight=dict(name='weight', value=2.))
    command = dict(knob_name='scale', targets=[target])
    knobs.install_knob(line, command, switch='gate', type='scale')
    assert (line['qf'].k1, line['qd'].k1) == (.3, -.4)
    line['scale'] = 1.25
    assert (line['qf'].k1, line['qd'].k1) == pytest.approx((.45, -.2))
    line['weight'] = .5
    knobs.install_knob(line, command, switch='gate', type='scale')
    assert (line['qf'].k1, line['qd'].k1) == pytest.approx((.3375, -.35))
    line['gate'] = 0.
    assert (line['qf'].k1, line['qd'].k1) == (0., 0.)
    with pytest.raises(ValueError, match='sign or weight'):
        knobs.install_knob(line, dict(command, targets=[dict(elements='qd')]), switch='gate', type='scale')


@pytest.mark.parametrize('selector', [
    dict(elements=['q*', 'qf']), dict(element_type=['Quadrupole']),
    dict(elements_controlled_by=['kf', 'kd'])])
def test_custom_selectors_union_the_requested_magnets(line, selector):
    command = dict(knob_name='trim', targets=[selector])
    knobs.install_knob(line, command)
    line['trim'] = .05
    assert (line['qf'].k1, line['qd'].k1) == pytest.approx((.35, -.35))
    assert (line['kf'], line['kd']) == (.3, -.4)


def test_overlapping_target_specifications_leave_line_unmodified(line):
    command = dict(knob_name='trim', targets=[
        dict(elements_controlled_by='kf', weight=dict(name='weight', value=2.)),
        dict(elements='qf')])
    with pytest.raises(ValueError, match='occurs more than once'):
        knobs.install_knob(line, command, switch='gate')
    assert {'weight', 'trim', 'gate'}.isdisjoint(line.vars.keys())
    assert line['qf'].k1 == .3


def test_weighted_independent_trim_stays_outside_nonlinear_ramp(temp_context_default_func):
    line = xt.Line(elements={'s': xt.Sextupole(length=1., k2=1.)})
    ramp = dict(knobs=[dict(knob_name='ramp')])
    command = dict(knob_name='trim', targets=[dict(elements='s', weight=dict(name='w', value=2.))])
    knobs.install_nonlinear_switch(line, ramp)
    knobs.install_knob(line, command, switch='gate')
    line['trim'], line['w'], line['ramp'] = .03, 3., 0.
    knobs.install_nonlinear_switch(line, ramp)
    knobs.install_knob(line, command, switch='gate')
    assert line['s'].k2 == pytest.approx(.09)
    line['ramp'] = .5
    assert line['s'].k2 == pytest.approx(.59)


def test_group_cannot_specify_two_lists_of_trims(line):
    group = dict(knob_weights=[dict(knob_name='trim_f', targets=[dict(variables='kf')])],
                 knobs=[dict(knob_name='trim_d', targets=[dict(variables='kd')])])
    with pytest.raises(ValueError, match='knob_weights'):
        knobs.install_tune_knobs(line, group)
    assert 'trim_f' not in line.vars and 'trim_d' not in line.vars


def test_nonlinear_command_cannot_also_gate_a_ring_group(line):
    recipe = dict(NONLINEAR=dict(knobs=[dict(knob_name='shared')]),
                  TUNE=dict(switch='shared', knobs=[dict(knob_name='trim', targets=[dict(variables='kf')])]))
    with pytest.raises(ValueError, match='shared'):
        knobs.install_lattice_knobs(line, recipe)
    assert 'shared' not in line.vars and 'trim' not in line.vars


@pytest.mark.parametrize('section,install', [
    ('NONLINEAR', knobs.install_nonlinear_switch),
    ('ORBIT', knobs.install_orbit_knobs),
    ('OPTICS', knobs.install_optics_knobs),
    ('COUPLING', knobs.install_coupling_knobs),
    ('TUNE', knobs.install_tune_knobs),
    ('CHROMATICITY', knobs.install_chromaticity_knobs),
    ('SECOND_ORDER_CHROMATICITY', knobs.install_second_order_chrom_knobs),
    ('IP_DY', knobs.install_ip_dy_knob),
    ('IP_DPY', knobs.install_ip_dpy_knob),
    ('IP_F1001', knobs.install_ip_f1001_real_knob),
    ('IP_F1001', knobs.install_ip_f1001_imag_knob),
    ('IP_F1001', knobs.install_ip_f1001_knobs),
    ('IP_F1010', knobs.install_ip_f1010_real_knob),
    ('IP_F1010', knobs.install_ip_f1010_imag_knob),
    ('IP_F1010', knobs.install_ip_f1010_knobs),
    ('IP_WAIST', knobs.install_ip_ax_knob),
    ('IP_WAIST', knobs.install_ip_ay_knob),
])
def test_missing_section_skips_named_installer_before_accessing_line(section, install):
    for check_only in (True, False):
        with pytest.warns(UserWarning, match=section):
            assert install(object(), None, check_only=check_only) == []


@pytest.mark.parametrize('recipe', [None, {}])
def test_requesting_custom_knobs_warns_when_the_recipe_has_no_custom_section(recipe):
    with pytest.warns(UserWarning, match='CUSTOM'):
        assert knobs.install_custom_knobs(object(), recipe) == []


@pytest.mark.parametrize('template', [False, True])
def test_selecting_a_type_creates_shared_or_independent_controls(line, template):
    name = 'trim_<element>' if template else 'trim'
    definition = dict(knob_name=name, targets=[dict(element_type='Quadrupole')])
    knobs.install_knob(line, definition, switch='trim_on')
    line['trim_on'] = .5
    line['trim_qf' if template else 'trim'] = .04
    assert line['qf'].k1 == pytest.approx(.32)  # qf occurs twice on this line.
    assert line['qd'].k1 == pytest.approx(-.4 if template else -.38)
    line['kf'] = .5
    assert line['qf'].k1 == pytest.approx(.52)
    assert line['skew'].ksl[1] == .2


def test_exact_element_and_indexed_field_in_native_units(line):
    knobs.install_knob(line, dict(knob_name='integrated_skew', targets=[dict(elements='qf', field='ksl[1]')]))
    line['integrated_skew'] = .003
    assert line['qf'].ksl[1] == .003  # The supplied value already includes magnet length.
    assert line['qd'].ksl[1] == 0.
    assert line['qf'].k1 == .3
    scale = dict(knob_name='skew_scale', targets=[dict(elements='skew')])
    knobs.install_knob(line, scale, type='scale')
    line['skew_scale'] = 0.
    knobs.install_knob(line, scale, type='scale')
    line['skew_scale'] = 1.1
    assert line['skew'].ksl[1] == pytest.approx(.22)


@pytest.mark.parametrize('mode,value', [('additive', .004), ('scale', 1.2)])
def test_bend_main_knob_uses_live_design_curvature_without_changing_geometry(line, mode, value):
    definition = dict(knob_name='bend_knob', targets=[dict(elements='bend')])
    knobs.install_knob(line, definition, type=mode)
    line['bend_knob'] = value
    for angle in (.1, .2):
        line['bend_angle'] = angle
        curvature = angle / line['bend'].length
        assert line['bend'].angle == angle
        assert line['bend'].h == curvature
        expected = curvature + value if mode == 'additive' else curvature * value
        assert line['bend'].k0 == pytest.approx(expected)
    knobs.install_knob(line, definition, type=mode)
    assert line['bend'].k0 == pytest.approx(expected)


def test_main_knobs_on_slices_use_each_physical_parent_once(line):
    line.slice_thick_elements(slicing_strategies=[
        xt.Strategy(slicing=None), xt.Strategy(slicing=xt.Teapot(2), element_type=xt.Quadrupole)])
    knobs.install_knob(line, dict(knob_name='trim_<element>', targets=[dict(element_type='Quadrupole')]))
    line['trim_qf'] = .05
    assert line['qf'].k1 == pytest.approx(.35)
    assert line['qd'].k1 == -.4


@pytest.mark.parametrize('target', [
    dict(variables='missing'), dict(variables='kf', elements='qf'), dict(variables=[]),
    dict(variables='kf', type='scale'),
    dict(elements='qf', field='ksl[99]'), dict(elements='qf', filed='ksl[1]'),
    dict(elements='missing'), dict(element_type='Unknown')])
def test_invalid_selection_leaves_the_controls_uninstalled(line, target):
    with pytest.raises(ValueError):
        knobs.install_knob(line, dict(knob_name='unused', targets=[target]), switch='gate', type='scale')
    assert 'gate' not in line.vars and 'unused' not in line.vars
    assert line['qf'].k1 == .3


@pytest.mark.parametrize('field', ['main', 'ksl[1]'])
def test_prepared_multipole_preserves_its_saved_error_reference(line, field):
    saved = remember_main_field(line, 'skew')
    # This absolute harmonic enters the physical field alongside the separate nominal record.
    line['absolute_error'] = .01
    line.ref['skew'].ksl[1] += line.ref['absolute_error']
    saved['fields_installed'] = True
    command = dict(knob_name='unused', targets=[dict(elements='skew', field=field)])
    with pytest.raises(ValueError, match='saved main field'):
        knobs.install_knob(line, command, type='scale')
    assert line['skew'].ksl[1] == pytest.approx(.21)
    assert line[saved['components']['ksl_1']] == .2
    assert 'unused' not in line.vars


def test_prepared_multipole_and_its_relative_error_follow_the_same_knob(line):
    saved = remember_main_field(line, 'skew')
    clean = line.ref[saved['components']['ksl_1']]
    line.ref['skew'].knl[0] = .03 * clean
    saved['fields_installed'] = True
    definition = dict(knob_name='trim', targets=[dict(elements='skew')])
    knobs.install_knob(line, definition, type='scale')
    line['trim'] = .5
    knobs.install_knob(line, definition, type='scale')
    assert line['skew'].ksl[1] == pytest.approx(.1)
    assert line['skew'].knl[0] == pytest.approx(.003)


@pytest.mark.parametrize('field', ['main', 'k2'])
def test_existing_coil_excitation_stays_connected(field):
    from test_sextupole_trim_errors import make_model, set_current
    from lattice_preparation import errors

    line, definitions, mapping = make_model()
    scale = dict(knob_name='host_scale', targets=[dict(elements='sf', field=field)])
    knobs.install_knob(line, scale, type='scale')
    host_excitation = line.ref['sf'].k2._expr
    rows = errors.install_sextupole_trim_errors(line, definitions, mapping)
    assert line.ref['sf'].k2._expr == host_excitation
    skew = next(row for row in rows if row['element_name'] == 'sf')
    set_current(line, skew, 1.)
    full = line[skew['a4']]
    line['host_scale'] = .8
    assert line[skew['a4']] != full
    knobs.install_knob(line, scale, type='scale')
    with pytest.raises(ValueError, match='trim-coil calibration'):
        knobs.install_knob(line, dict(scale, knob_name='late_scale'), type='scale')
    assert 'late_scale' not in line.vars
