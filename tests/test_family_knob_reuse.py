"""A repeated request preserves saved family controls and completes missing connections."""

from copy import deepcopy

import pytest
import xtrack as xt

from lattice_preparation import knobs
from lattice_preparation.lattice_io import local_definition_path, read_yaml


@pytest.fixture
def line(temp_context_default_func):
    env = xt.Environment()
    env['kf'], env['kd'] = .4, -.2
    env.new('q1', xt.Quadrupole, length=2., k1='kf')
    env.new('q2', xt.Quadrupole, length=3., k1='kf')
    env.new('q3', xt.Quadrupole, length=4., k1='kd')
    return env.new_line(components=['q1', 'q2', 'q3'])


@pytest.mark.parametrize('mode,beam,kind', [('z', 'e', 'additive'), ('t', 'p', 'scale')])
@pytest.mark.parametrize('section,install,element_type,field,families', [
    ('TUNE', knobs.install_tune_knobs, xt.Quadrupole, 'k1', {'kqf2': .2, 'kqd1': -.3}),
    ('CHROMATICITY', knobs.install_chromaticity_knobs, xt.Sextupole, 'k2',
     {'ksf1': .4, 'ksf2': .5, 'ksd1': -.3, 'ksd2': -.6}),
])
def test_family_trims_select_one_beam(mode, beam, kind, section, install, element_type, field,
                                      families, temp_context_default_func):
    env = xt.Environment()
    for species in ('p', 'e'):
        magnets = []
        for family, strength in families.items():
            variable = f'{family}.{species}'
            magnet = f'magnet_{variable}'
            env[variable] = strength
            env.new(magnet, element_type, length=1., **{field: env.ref[variable]})
            magnets.append(magnet)
        env.new_line(components=magnets, name=species)

    recipe = read_yaml(local_definition_path('LCC_108.4.0', mode, 'knobs'))
    group = recipe[section]
    line = env[beam]
    with pytest.raises(ValueError, match='select beam'):
        install(line, group)
    assert group['switch'] not in env.vars
    line.particle_ref = xt.Particles(q0=1 if beam == 'p' else -1)
    with pytest.warns(UserWarning, match='missing'):
        tunes, chromaticities = knobs.install_correction_knobs(
            line, {section: group}, tune_type=kind, chromaticity_type=kind)
    names = tunes if section == 'TUNE' else chromaticities
    assert names == [f'{family}_{section.lower()}_corr' for family in families]
    installed = knobs.install_knobs(line, {section: group}, tune_type=kind, chromaticity_type=kind, beam=beam)
    assert installed[section.lower()] == names
    neutral = 0. if kind == 'additive' else 1.
    for name in names:
        assert line[name] == neutral
    other = 'p' if beam == 'e' else 'e'
    for name, (family, original) in zip(names, families.items()):
        line[name] = neutral + .1
        expected = original + .1 if kind == 'additive' else original * 1.1
        assert getattr(line[f'magnet_{family}.{beam}'], field) == pytest.approx(expected)
        assert getattr(env[other][f'magnet_{family}.{other}'], field) == original
    record = 'tunes' if section == 'TUNE' else 'chromaticity'
    entry = line.metadata['correction_knobs'][record]
    assert entry['strength_variables'] == [f'{family}.{beam}' for family in families]
    assert entry['knob_names'] == names
    assert 'role' not in entry and 'knob_by_strength_variable' not in entry


@pytest.mark.parametrize('suffix,install,group', [
    ('tune', knobs.install_tune_knobs, 'tunes'),
    ('chromaticity', knobs.install_chromaticity_knobs, 'chromaticity'),
])
@pytest.mark.parametrize('mode', ['additive', 'scale'])
def test_saved_trim_extension_and_repeat(line, suffix, install, group, mode, tmp_path):
    first, second = f'kf_{suffix}_corr', f'kd_{suffix}_corr'
    switch = f'on_{suffix}_corr'
    install(line, families=['kf'], type=mode)
    line[first] = .6
    line[switch] = .3
    old_field = line['q1'].k1
    path = tmp_path / 'partial.json'
    line.to_json(path)
    line = xt.load(path, with_progress=False)

    install(line, families=['kd'], type=mode, check_only=True)
    assert second not in line.vars
    install(line, families=['kd'], type=mode)
    assert install(line, families=['kf', 'kd'], type=mode) == [first, second]
    assert line['q1'].k1 == pytest.approx(old_field)
    assert line['q3'].k1 == pytest.approx(-.06 if mode == 'scale' else -.2)
    assert line[first] == .6
    assert line[second] == (1. if mode == 'scale' else 0.)
    assert line.metadata['correction_knobs'][group]['knob_names'] == [first, second]
    assert line[switch] == .3


def test_confirm_modes_and_legacy_additive_from_actual_family_expression(line):
    knobs.install_tune_knobs(line, families=['kf'])
    line.metadata['correction_knobs']['tunes'] = dict(
        family_knobs=['kf'], knobs=['kf_tune_corr'], units='m^-2', source_note='upstream')
    knobs.install_tune_knobs(line, families=['kf'])
    entry = line.metadata['correction_knobs']['tunes']
    assert entry['source_note'] == 'upstream'
    assert entry['operation'] == 'additive' and entry['strength_variables'] == ['kf']
    assert 'family_knobs' not in entry
    del line.metadata['correction_knobs']['tunes']
    line['kf_tune_corr'] = .1
    knobs.install_tune_knobs(line, families=['kf'])
    assert line['q1'].k1 == .5

    del line.metadata['correction_knobs']['tunes']
    with pytest.raises(ValueError, match='additive.*requested mode is scale'):
        knobs.install_tune_knobs(line, families=['kd', 'kf'], type='scale')
    assert 'kd_tune_corr' not in line.vars


@pytest.mark.parametrize('group,install', [
    ('tunes', knobs.install_tune_knobs),
    ('chromaticity', knobs.install_chromaticity_knobs),
])
def test_shared_knob_reuses_legacy_mapping_and_matched_values(line, tmp_path, group, install):
    from optics_tuning.workflows.correction_workflow import nominal_family_settings

    recipe = dict(switch='enabled', knobs=[
        dict(knob_name='pair', targets=[dict(variables=['kf', 'kd'])])])
    install(line, recipe, type='scale')
    legacy = dict(family_knobs=['kf', 'kd'], knobs=['pair'], type='scale', units='1',
                  role='family_strength', knob_by_family={'kd': 'pair', 'kf': 'pair'},
                  nominal_values={'pair': 1.04}, nominal_switch_value=.6)
    line.metadata['correction_knobs'][group] = deepcopy(legacy)
    path = tmp_path / 'old.json'
    line.to_json(path)
    loaded = xt.load(path, with_progress=False)
    expected = {'pair': 1.04, 'enabled': .6}
    assert nominal_family_settings(loaded.metadata['correction_knobs']) == expected
    install(loaded, recipe, type='scale', check_only=True)
    assert loaded.metadata['correction_knobs'][group] == legacy
    for _ in range(2):
        assert install(loaded, recipe, type='scale') == ['pair']
        groups = loaded.metadata['correction_knobs']
        assert groups[group] == dict(strength_variables=['kf', 'kd'], knob_names=['pair'],
                                     operation='scale', knob_units='1',
                                     knob_by_strength_variable={'kf': 'pair', 'kd': 'pair'},
                                     matched_knob_values={'pair': 1.04}, matched_switch_value=.6)
        assert nominal_family_settings(groups) == expected
    loaded.set(expected)
    assert loaded['q1'].k1 == pytest.approx(.4 * 1.04 * .6)
    assert loaded['q3'].k1 == pytest.approx(-.2 * 1.04 * .6)


def test_scale_incompatible_with_additive_and_bare_name(line):
    knobs.install_tune_knobs(line, families=['kf'], type='scale')
    del line.metadata['correction_knobs']['tunes']
    with pytest.raises(ValueError, match='scale.*requested mode is additive'):
        knobs.install_tune_knobs(line, families=['kd', 'kf'])
    assert line['on_tune_corr'] == 1.
    assert 'kd_tune_corr' not in line.vars
    line['kd_tune_corr'] = 0.
    with pytest.raises(ValueError, match='kd_tune_corr'):
        knobs.install_tune_knobs(line, families=['kd'])


def test_external_additive_trim_with_zero_base(line):
    line['on_tune_corr'], line['kf_tune_corr'] = .5, .02
    line.ref['kf'] = line.ref['on_tune_corr'] * line.ref['kf_tune_corr']
    knobs.install_tune_knobs(line, families=['kf'])
    assert line['q1'].k1 == .01
    assert line.metadata['correction_knobs']['tunes']['operation'] == 'additive'


@pytest.mark.parametrize('install,suffix', [(knobs.install_tune_knobs, 'tune'),
                                            (knobs.install_chromaticity_knobs, 'chromaticity')])
def test_prepared_family_with_old_name_cannot_receive_a_second_trim(line, install, suffix):
    old = f'dkf_{suffix}'
    line[old] = .02
    line.ref['kf'] += line.ref[old]
    with pytest.raises(ValueError, match=f'{old}.*source lattice'):
        install(line, families=['kd', 'kf'])
    assert f'kd_{suffix}_corr' not in line.vars
    assert f'kf_{suffix}_corr' not in line.vars
    assert line['q1'].k1 == pytest.approx(.42)


def test_switch_driven_by_its_family_is_rejected_before_creating_knobs(line):
    line.ref['on_tune_corr'] = line.ref['kf']
    with pytest.raises(ValueError, match='on_tune_corr must be independent of kf'):
        knobs.install_tune_knobs(line, families=['kd', 'kf'])
    assert 'kd_tune_corr' not in line.vars and 'kf_tune_corr' not in line.vars


@pytest.mark.parametrize('mode,beam', [('z', 'p'), ('t', 'e')])
def test_second_order_recipe_selects_quadrupoles_on_one_beam(mode, beam, temp_context_default_func):
    env = xt.Environment()
    for species in ('p', 'e'):
        magnets = []
        for family, strength in [('kqf2', .2), ('kqd1', -.3)]:
            variable = f'{family}.{species}'
            magnet = f'magnet_{variable}'
            env[variable] = strength
            env.new(magnet, xt.Quadrupole, length=2., k1=env.ref[variable], knl=[0., 0., 0., .1])
            magnets.append(magnet)
        env.new_line(components=magnets, name=species)

    section = 'SECOND_ORDER_CHROMATICITY'
    group = read_yaml(local_definition_path('LCC_108.4.0', mode, 'knobs'))[section]
    with pytest.raises(ValueError, match='select beam'):
        knobs.install_second_order_chrom_knobs(env[beam], group)
    names = knobs.install_knobs(env[beam], {section: group}, beam=beam)[section.lower()]
    assert names == ['dko_arc_f', 'dko_arc_d']
    assert [env[name] for name in names] == [0., 0.]
    env['dko_arc_f'], env['dko_arc_d'] = .01, -.02
    for species in ('p', 'e'):
        qf, qd = [env[name] for name in env[species].element_names]
        assert (qf.k1, qd.k1) == (.2, -.3)
        expected = (.12, .06) if species == beam else (.1, .1)
        assert (qf.knl[3], qd.knl[3]) == pytest.approx(expected)


def test_second_order_reuses_only_connected_magnets(line, tmp_path):
    setup = dict(families=['kf', 'kd'], knobs=['oct_f', 'oct_d'], switch='oct_switch')
    line['oct_switch'], line['oct_f'] = .25, .02
    line.ref['q1'].knl[3] += line.ref['oct_switch'] * line.ref['oct_f'] * 2.
    path = tmp_path / 'one_quad.json'
    line.to_json(path)
    line = xt.load(path, with_progress=False)
    knobs.install_second_order_chrom_knobs(line, **setup, check_only=True)
    assert line['q2'].knl[3] == 0.
    assert 'oct_d' not in line.vars
    knobs.install_second_order_chrom_knobs(line, **setup)
    registered = deepcopy(line.metadata['correction_knobs'])
    knobs.install_second_order_chrom_knobs(line, **setup)
    assert line.metadata['correction_knobs'] == registered
    assert line['oct_f'] == .02
    assert line['oct_d'] == 0.
    assert line['q1'].knl[3] == pytest.approx(.01)
    assert line['q2'].knl[3] == pytest.approx(.015)
    line['oct_switch'] = 1.
    assert line['q1'].knl[3] == pytest.approx(.04)
    assert line['q2'].knl[3] == pytest.approx(.06)


def test_second_order_rejects_wrong_saved_wiring_before_installing_missing_family(line):
    knobs.install_second_order_chrom_knobs(line, families=['kf'], knobs=['oct_f'])
    switch = 'on_arc_octupole_corr'
    line[switch] = .5
    line['oct_f'] = .02
    line.ref['q2'].knl[3] = -3. * line.ref[switch] * line.ref['oct_f']
    with pytest.raises(ValueError, match='oct_f'):
        knobs.install_second_order_chrom_knobs(line, families=['kd', 'kf'], knobs=['oct_d', 'oct_f'])
    assert 'oct_d' not in line.vars
    assert line[switch] == .5
    assert line['q2'].knl[3] == pytest.approx(-.03)


def test_second_order_reports_an_element_name_collision_before_creating_controls(line):
    with pytest.raises(ValueError, match='q2 is a lattice element'):
        knobs.install_second_order_chrom_knobs(line, families=['kf', 'kd'], knobs=['oct_f', 'q2'])
    assert 'on_arc_octupole_corr' not in line.vars
    assert 'oct_f' not in line.vars


def test_shared_weighted_second_order_is_independent_of_quadrupole_strength(line):
    definition = dict(switch='gate', knobs=[dict(knob_name='common_oct', targets=[
        dict(elements_controlled_by=['kf', 'kd'], weight=dict(name='oct_weight', value=2.))])])
    knobs.install_second_order_chrom_knobs(line, definition)
    line['common_oct'], line['gate'] = .01, .5
    line['kf'], line['kd'] = 0., 0.
    line['oct_weight'] = 3.
    knobs.install_second_order_chrom_knobs(line, definition)
    for host in ['q1', 'q2', 'q3']:
        assert line[host].knl[3] == pytest.approx(.015 * line[host].length)
