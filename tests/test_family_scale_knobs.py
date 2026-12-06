"""Family scaling preserves nominal fields and their existing dependencies."""


import numpy as np
import pytest
import xtrack as xt


@pytest.fixture(scope='module')
def knobs():
    from lattice_preparation import knobs
    return knobs


@pytest.fixture
def line(temp_context_default_func):
    env = xt.Environment()
    env['quad_base'] = .2
    env['sext_base'] = .1
    env['kqf2'] = 2 * env.ref['quad_base']
    env['kqd1'] = -3 * env.ref['quad_base']
    env.new('qf', xt.Quadrupole, length=1., k1='kqf2')
    env.new('qd', xt.Quadrupole, length=1., k1='kqd1')
    for name, family, coefficient in [
        ('sf1', 'ksf1', 3), ('sf2', 'ksf2', 2),
        ('sd1', 'ksd1', -3), ('sd2', 'ksd2', -2),
    ]:
        env[family] = coefficient * env.ref['sext_base']
        env.new(name, xt.Sextupole, length=.3, k2=family)
    return env.new_line(components=['qf', 'qd', 'sf1', 'sf2', 'sd1', 'sd2'])


@pytest.mark.parametrize('type', ['additive', 'scale'])
def test_initial_controls_preserve_fields_and_original_variables(knobs, line, type):
    variables = line.vars.get_table()
    original = line.get_table(attr=True)
    names = list(line.element_names)
    tune = knobs.install_tune_knobs(line, type=type)
    chrom = knobs.install_chromaticity_knobs(line, type=type)
    assert tune == ['kqf2_tune_corr', 'kqd1_tune_corr']
    assert chrom == ['ksf1_chromaticity_corr', 'ksf2_chromaticity_corr',
                     'ksd1_chromaticity_corr', 'ksd2_chromaticity_corr']
    initial_value = 0. if type == 'additive' else 1.
    np.testing.assert_array_equal(line.get(tune + chrom), np.full(6, initial_value))
    assert list(line.element_names) == names
    np.testing.assert_array_equal(line.get(list(variables.name)), variables.value)
    current = line.get_table(attr=True)
    for field in ['s', 'length', 'k1l', 'k2l']:
        np.testing.assert_array_equal(current[field], original[field])


def test_default_additive_mode_uses_existing_knob_names_and_switches(knobs, line):
    tune = knobs.install_tune_knobs(line)
    chrom = knobs.install_chromaticity_knobs(line)
    np.testing.assert_array_equal(line.get(tune + chrom), np.zeros(6))
    assert line['on_tune_corr'] == line['on_chromaticity_corr'] == 1.
    line['kqf2_tune_corr'] = .02
    line['ksf1_chromaticity_corr'] = .03
    assert line['qf'].k1 == pytest.approx(.42)
    assert line['sf1'].k2 == pytest.approx(.33)
    line['on_tune_corr'] = 0.
    line['on_chromaticity_corr'] = 0.
    assert line['qf'].k1 == pytest.approx(.4)
    assert line['sf1'].k2 == pytest.approx(.3)
    line['quad_base'] = .3
    assert line['qf'].k1 == pytest.approx(.6)
    groups = line.metadata['correction_knobs']
    assert groups['tunes']['type'] == groups['chromaticity']['type'] == 'additive'
    assert groups['tunes']['units'] == 'm^-2'
    assert groups['chromaticity']['units'] == 'm^-3'


def test_chromaticity_uses_model_selected_variables(knobs, line):
    families = []
    for name, original in zip(('sf1', 'sf2', 'sd1', 'sd2'), knobs.SEXTUPOLE_FAMILY_KNOBS):
        variable = 'model_' + original
        line.ref[variable] = line.ref[original]
        line.ref[name].k2 = line.ref[variable]
        families.append(variable)
    controls = knobs.install_chromaticity_knobs(line, families=families, type='scale')
    assert controls == [f'{variable}_chromaticity_corr' for variable in families]
    line[controls[0]] = 2.
    assert line['sf1'].k2 == pytest.approx(.6)
    assert line['sf2'].k2 == pytest.approx(.2)
    assert line.metadata['correction_knobs']['chromaticity']['family_knobs'] == families


def test_second_order_chromaticity_uses_model_selected_controls(knobs, line):
    families = ['model_qf', 'model_qd']
    for name, original, variable in zip(('qf', 'qd'), knobs.ARC_QUADRUPOLE_KNOBS, families):
        line.ref[variable] = line.ref[original]
        line.ref[name].k1 = line.ref[variable]
    controls = ['model_oct_f', 'model_oct_d']
    knobs.install_second_order_chrom_knobs(
        line, families=families, knobs=controls, switch='on_model_oct')
    line[controls[0]] = .03
    assert line['qf'].knl[3] == pytest.approx(.03)
    assert line['qd'].knl[3] == 0.
    assert line['qf'].k1 == pytest.approx(.4)
    line['on_model_oct'] = 0.
    assert line['qf'].knl[3] == 0.
    assert line.metadata['correction_knobs']['second_order_chrom']['family_knobs'] == families


def test_scale_switch_multiplies_the_whole_family_and_preserves_existing_settings(knobs, line):
    line['on_tune_corr'] = 0.
    line['on_chromaticity_corr'] = .5
    knobs.install_tune_knobs(line, type='scale')
    knobs.install_chromaticity_knobs(line, type='scale')
    assert line['qf'].k1 == 0.
    assert line['sf1'].k2 == pytest.approx(.15)
    line['kqf2_tune_corr'] = 1.05
    line['ksf1_chromaticity_corr'] = 1.02
    line['on_tune_corr'] = .5
    assert line['qf'].k1 == pytest.approx(.21)
    assert line['qd'].k1 == pytest.approx(-.3)
    assert line['sf1'].k2 == pytest.approx(.153)
    knobs.record_matched_settings(line)
    from optics_tuning.workflows.correction_workflow import ideal_knob_settings
    line['on_tune_corr'] = line['on_chromaticity_corr'] = 0.
    assert line['qf'].k1 == line['sf1'].k2 == 0.
    knobs.install_nonlinear_switch(line)
    line.set(ideal_knob_settings(line))
    assert line['qf'].k1 == pytest.approx(.21)
    assert line['sf1'].k2 == pytest.approx(.153)


def test_reinstall_connects_an_older_scale_to_its_switch_once(knobs, line, tmp_path):
    line['kqf2_tune_corr'] = 1.02
    line.ref['kqf2'] *= line.ref['kqf2_tune_corr']
    saved = tmp_path / 'knob_only_scale.json'
    line.to_json(saved)
    line = xt.load(saved, with_progress=False)
    for _ in range(2):
        knobs.install_tune_knobs(line, type='scale')
        assert line['kqf2_tune_corr'] == 1.02
        assert line['qf'].k1 == pytest.approx(.408 * line['on_tune_corr'])
        line['on_tune_corr'] = .5
    assert line['qf'].k1 == pytest.approx(.204)
    assert line['qd'].k1 == pytest.approx(-.3)


def test_tune_scales_follow_signed_families_and_upstream_changes(knobs, line):
    knobs.install_tune_knobs(line, type='scale')
    line['kqf2_tune_corr'] = 1.05
    line['kqd1_tune_corr'] = .95
    assert line['qf'].k1 == pytest.approx(.42)
    assert line['qd'].k1 == pytest.approx(-.57)
    line['quad_base'] = .3
    assert line['qf'].k1 == pytest.approx(.63)
    assert line['qd'].k1 == pytest.approx(-.855)
    line['kqf2_tune_corr'] = 0.
    assert line['qf'].k1 == 0.
    assert line['qd'].k1 == pytest.approx(-.855)


def test_chromaticity_scales_compose_once_with_nonlinear_switch(knobs, line):
    knobs.install_nonlinear_switch(line)
    knobs.install_chromaticity_knobs(line, type='scale')
    line['ksf1_chromaticity_corr'] = 1.02
    line['on_nonlinear'] = .5
    assert line['sf1'].k2 == pytest.approx(.153)
    assert line['sf2'].k2 == pytest.approx(.1)
    assert line['sd1'].k2 == pytest.approx(-.15)
    assert line['sd2'].k2 == pytest.approx(-.1)
    line['on_nonlinear'] = 0.
    assert line['sf1'].k2 == 0.
    line['on_nonlinear'] = 1.
    line['sext_base'] = .2
    assert line['sf1'].k2 == pytest.approx(.612)
    assert line['sd1'].k2 == pytest.approx(-.6)


def test_scales_and_nominal_values_survive_native_reload(knobs, line, tmp_path):
    knobs.install_tune_knobs(line, type='scale')
    knobs.install_chromaticity_knobs(line, type='scale')
    line['kqf2_tune_corr'] = 1.05
    line['ksd1_chromaticity_corr'] = .9
    path = tmp_path / 'scaled_line.json'
    line.to_json(path)
    loaded = xt.load(path, with_progress=False)
    assert loaded['qf'].k1 == pytest.approx(.42)
    assert loaded['sd1'].k2 == pytest.approx(-.27)
    groups = loaded.metadata['correction_knobs']
    for name in ['tunes', 'chromaticity']:
        assert groups[name]['units'] == '1'
        assert groups[name]['type'] == 'scale'
        loaded.set(groups[name]['nominal_values'])
    assert loaded['qf'].k1 == pytest.approx(.4)
    assert loaded['sd1'].k2 == pytest.approx(-.3)
    loaded['quad_base'] = .3
    assert loaded['qf'].k1 == pytest.approx(.6)
