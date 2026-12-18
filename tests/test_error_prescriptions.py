"""Sample and install error prescriptions on a small FCC-ee lattice."""

import re
from copy import deepcopy
from pathlib import Path

import numpy as np
import pytest
import xpart as xp
import xtrack as xt

import errors as error_installation
from circuits_and_families import build_magnet_bore_mapping
from error_records import expanded_field_records, mapping_for, named_entry, original_recipe_records
from errors import ERROR_FAMILY_SWITCHES, STATIC_ERROR_FAMILY_SWITCHES, error_knob_names
from lattice_io import read_yaml
from optics_tuning import error_recipe


@pytest.mark.parametrize('mode', ['z', 't'])
def test_sss_alignment_uses_one_quadrupole_placement_and_one_sextupole_residual(mode, tmp_path):
    folder = Path(__file__).resolve().parents[1] / 'model_definitions/LCC_108.4.0' / mode / 'errors'
    recipe = read_yaml(folder / f'fccee_{mode}_errors.yaml')
    assert 'GIRDER_MISALIGNMENT_ERRORS' not in recipe
    entries = recipe['MAGNET_MISALIGNMENT_ERRORS']
    quad = named_entry(entries, 'arc_quadrupole')
    sext = named_entry(entries, 'arc_sextupole')
    assert sext['relative_to'] == 'arc_quadrupole'
    for axis in ('shift_x', 'shift_y', 'shift_s', 'rot_s_rad'):
        assert quad['axes'][axis]['random_sigma'] == (500e-6 if axis == 'shift_s' else 150e-6)
        assert sext['axes'][axis]['random_sigma'] == pytest.approx(np.hypot(100e-6, 100e-6))

    # Put one sextupole before its reference and another after it.
    line = xt.Line(elements={'s1': xt.Sextupole(length=.3), 'q': xt.Quadrupole(length=1., rot_s_rad=.01),
                             'bpm_q': xt.Marker(), 's2': xt.Sextupole(length=.3)})
    mapping = {'Q': [dict(category='arc_quadrupole', elements=['q'])],
               'S': [dict(category='arc_sextupole', elements=['s1', 's2'])]}
    alignment = dict(TRUNCATION=recipe['TRUNCATION'], MAGNET_MISALIGNMENT_ERRORS=[quad, sext],
                     BPM_READOUT_ERRORS=recipe['BPM_READOUT_ERRORS'])
    data = error_installation.install_errors(line, alignment, mapping, seed=51)
    assert 'girders' not in data and 'on_error_girder' not in line.vars
    assert line['on_error_alignment'] == 0.
    assert line['q'].shift_x == line['s1'].shift_x == line['s2'].shift_x == 0.
    line.to_json(tmp_path / 'sss.json')
    line = xt.load(tmp_path / 'sss.json')
    magnets = line.metadata['tuning_errors']['magnets']
    assert magnets['s1']['alignment'] != magnets['s2']['alignment']
    assert magnets['q']['alignment']['prescription_index'] == 0
    assert all(magnets[name]['alignment']['prescription_index'] == 1 for name in ('s1', 's2'))
    quad_draws = magnets['q']['alignment']['random']
    assert set(quad_draws) == {'shift_x', 'shift_y', 'shift_s', 'rot_s_rad'}
    for scale in (1., .35, 0.):
        line['on_error_alignment'] = scale
        assert line['q'].rot_s_rad == .01
        for axis, draw in quad_draws.items():
            attr = 'rot_s_rad_no_frame' if axis == 'rot_s_rad' else axis
            motion = scale * draw
            assert getattr(line['q'], attr) == pytest.approx(motion)
            for name in ('s1', 's2'):
                assert magnets[name]['relative_to'] == 'q'
                residual = scale * magnets[name]['alignment']['random'][axis]
                assert getattr(line[name], attr) == pytest.approx(motion + residual)
            line[f'on_error_arc_sextupole_{axis}'] = 0.
            assert getattr(line['s1'], attr) == pytest.approx(motion)
            line[f'on_error_arc_sextupole_{axis}'] = 1.
        for axis, draw in line.metadata['tuning_errors']['bpm_samples']['bpm_q']['random'].items():
            motion = scale * quad_draws[axis]
            for enabled in (0., 1.):
                line['on_error_bpm'] = enabled
                actual = error_installation.get_bpm_alignment(line)['bpm_q'][axis]
                assert actual == pytest.approx(motion + enabled * draw)


def test_sss_alignment_cannot_add_a_second_support_error():
    line = xt.Line(elements={'q': xt.Quadrupole(length=1.), 's': xt.Sextupole(length=.3)})
    mapping = {'Q': [dict(category='arc_quadrupole', elements=['q'])],
               'S': [dict(category='arc_sextupole', elements=['s'])]}
    axes = dict(shift_x=dict(systematic=100e-6))
    sext = dict(elements=['s'], relative_to='arc_quadrupole', axes=axes)
    recipe = dict(TRUNCATION=2.5, MAGNET_MISALIGNMENT_ERRORS=[sext], GIRDER_MISALIGNMENT_ERRORS=axes)
    with pytest.raises(ValueError, match='GIRDER_MISALIGNMENT_ERRORS'):
        error_installation.sample_errors(line, recipe, mapping)
    del recipe['GIRDER_MISALIGNMENT_ERRORS']
    sext['relative_to'] = 'wrong_category'
    with pytest.raises(ValueError, match='relative_to'):
        error_installation.sample_errors(line, recipe, mapping)


def test_error_installation_matches_original_recipe(model_input, error_families, magnets_by_family):
    original = xt.load(model_input, with_progress=False)['z_p']
    current = xt.load(model_input, with_progress=False)['z_p']
    definitions = read_yaml(model_input.parent.parent / 'errors' / 'original_errors.yaml')
    expected = error_recipe.install_errors(original, seed=67890)
    samples = error_installation.sample_errors(current, definitions, magnets_by_family, seed=67890)
    actual = error_installation.install_errors(current, definitions, magnets_by_family, seed=67890)
    for switch in (*STATIC_ERROR_FAMILY_SWITCHES, 'on_error_girder'):
        original[switch] = current[switch] = 1.
    # The realization is unchanged; the two global selectors become per-category controls.
    expected_knobs = set(expected['knobs']) - {'on_error_random', 'on_error_systematic'}
    for category in ('alignment', 'girder', 'field', 'bpm'):
        expected_knobs.add(f'on_error_{category}_random')
        expected_knobs.add(f'on_error_{category}_systematic')
    expected['knobs'] = sorted(expected_knobs)
    # The common installer records the selected definitions, without legacy noise metadata.
    expected.pop('slide')
    expected.pop('measurement_sigmas')
    expected['assumptions'][0] = 'Static errors from supplied definitions; coil fields installed separately.'
    assert 'bpm_alignment_variables' not in actual
    actual = dict(actual, bpm_alignment_variables=error_installation.get_bpm_alignment_variables(current))
    assert original_recipe_records(actual, samples, error_knob_names(current)) == expected
    before = original.get_table(attr=True)
    after = current.get_table(attr=True)
    np.testing.assert_array_equal(after['rot_s_rad_no_frame'], before['rot_s_rad'])
    for name in ('shift_x', 'shift_y', 'shift_s', 'k0l', 'k0sl',
                 'k1l', 'k1sl', 'k2l', 'k2sl', 'k3l', 'k3sl', 'k4l', 'k4sl'):
        np.testing.assert_array_equal(after[name], before[name], err_msg=name)


def test_static_reuse_requires_the_actual_switches():
    line = xt.Line(elements={'q': xt.Quadrupole(length=1.)})
    recipe = dict(TRUNCATION=2.5, SOURCE='study')
    samples = error_installation.sample_errors(line, recipe, {}, seed=11)
    error_installation.install_magnet_misalignment_errors(line, samples)
    line.metadata['tuning_errors']['knobs'] = list(STATIC_ERROR_FAMILY_SWITCHES)
    assert 'on_error_bpm' not in line.vars
    installed = error_installation.install_static_errors(
        line, recipe, {}, None, errors_path=Path('study.yaml'), seed=11)
    assert installed is not None
    assert 'knobs' not in line.metadata['tuning_errors']
    assert all(name in line.vars for name in STATIC_ERROR_FAMILY_SWITCHES)
    assert error_installation.install_static_errors(
        line, recipe, {}, None, errors_path=Path('study.yaml'), seed=11) is None


def test_sampling_errors_does_not_change_the_line(model_input, magnets_by_family):
    line = xt.load(model_input, with_progress=False)['z_p']
    definitions = read_yaml(model_input.parent.parent / 'errors/original_errors.yaml')
    before = line.get_table(attr=True)
    original = line.to_dict()

    sampled_errors = error_installation.sample_errors(line, definitions, magnets_by_family, seed=67890)

    np.testing.assert_equal(line.to_dict(), original)
    after = line.get_table(attr=True)
    for field in ('shift_x', 'shift_y', 'shift_s', 'rot_s_rad',
                  'k0l', 'k0sl', 'k1l', 'k1sl', 'k2l', 'k2sl', 'k3l', 'k3sl'):
        np.testing.assert_array_equal(after[field], before[field], err_msg=field)
    assert 'tuning_errors' not in line.metadata
    assert all(name not in line.vars for name in ERROR_FAMILY_SWITCHES)
    assert {'magnets', 'girders', 'bpm_samples'} <= sampled_errors.keys()
    assert 'samples' not in sampled_errors
    assert sampled_errors['seed'] == 67890
    assert sampled_errors['source'] == definitions['SOURCE']
    assert not {'slide', 'measurement_sigmas'} & sampled_errors.keys()

    error_installation.install_magnet_misalignment_errors(line, sampled_errors)
    metadata = line.metadata['tuning_errors']
    for name, sampled in sampled_errors['magnets'].items():
        if sampled['alignment']:
            installed = metadata['magnets'][name]
            assert error_installation.expanded_alignment(installed) == sampled['alignment']
            assert installed['alignment'] is not sampled['alignment']
            assert not installed.get('field_errors')
    assert 'girders' not in metadata and not metadata.get('bpm_samples')
    assert 'groups' not in metadata and 'axes' not in metadata
    assert metadata['installations'] == [sampled_errors['recipe']]
    assert not metadata.keys() & {'source', 'seed', 'reference_radius_m', 'gaussian_cut'}
    assert not {'slide', 'measurement_sigmas'} & metadata.keys()
    assert 'knobs' not in metadata
    for name in error_knob_names(line):
        assert line[name] == (0. if name in ERROR_FAMILY_SWITCHES else 1.)
    assert 'on_error_random' not in line.vars
    assert 'on_error_systematic' not in line.vars
    assert line['on_error_alignment_random'] == 1.
    assert line['on_error_alignment_systematic'] == 1.
    assert error_installation.get_bpm_alignment(line) == {}
    assert not any(name.startswith('err_bpm_') for name in line.vars.keys())


def test_current_baseline_retains_initial_arc_octupole_errors_and_allows_later_studies(model_input):
    line = xt.load(model_input, with_progress=False)['z_p']
    line.append('oct_study', xt.Octupole(length=.4, k3=2., shift_x=3e-5))
    mapping = mapping_for(line, model_input)
    assert mapping['uncatalogued'][0]['category'] == 'arc_octupole'
    definitions = read_yaml(model_input.parent.parent / 'errors/fccee_z_errors.yaml')
    beam = read_yaml(model_input.parent.parent / 'circuits/fccee_z_magnet_bores.yaml')
    before = deepcopy(line.get('oct_study').to_dict())
    bores = build_magnet_bore_mapping(line, 'z_p', beam)
    metadata = error_installation.install_errors(line, definitions, mapping, magnet_bore_mapping=bores)
    line['on_error_field'] = line['on_error_alignment'] = 1.
    record = metadata['magnets']['oct_study']
    assert record['category'] == 'arc_octupole'
    for axis in ('shift_x', 'shift_y', 'shift_s', 'rot_s_rad'):
        attr = 'rot_s_rad_no_frame' if axis == 'rot_s_rad' else axis
        assert float(getattr(line['oct_study'], attr)) == pytest.approx(
            before.get(attr, 0.) + record['alignment']['random'][axis])
    term, = record['field_errors']['b4']
    setting = metadata['field_settings'][term['setting']]
    assert setting['systematic'] == 0. and setting['random_sigma'] == 2.
    strength_before_addition = float(line.get_table(attr=True)['k3l', 'oct_study'])
    assert strength_before_addition == pytest.approx(2. * .4 * (1 + 1e-4 * term['random']))
    assert any(row['element_name'] == 'oct_study' for row in error_installation.get_field_error_summary(line))
    assert 'on_error_arc_octupole_b4' in error_knob_names(line)
    # A later study adds to the baseline using the clean nominal main strength.
    samples = error_installation.sample_field_errors(line, [dict(
        elements=['oct_study'], error_type='k3', error_category='relative',
        units='native', systematic=.01, random_sigma=0.)])
    error_installation.install_magnet_field_errors(line, samples)
    assert line.get_table(attr=True)['k3l', 'oct_study'] == pytest.approx(
        strength_before_addition + 2. * .4 * .01)
    line['on_error_field'] = line['on_error_alignment'] = 0.
    assert line.get_table(attr=True)['k3l', 'oct_study'] == pytest.approx(2. * .4)
    for axis in ('shift_x', 'shift_y', 'shift_s', 'rot_s_rad', 'rot_s_rad_no_frame'):
        assert float(getattr(line['oct_study'], axis)) == before.get(axis, 0.)


@pytest.mark.parametrize('category', ['alignment', 'girder', 'field', 'bpm'])
@pytest.mark.parametrize('random, systematic', [(1., 0.), (0., 1.), (.4, .7)])
def test_category_component_controls_match_original_recipe(
        model_input, magnets_by_family, category, random, systematic):
    reference = xt.load(model_input, with_progress=False)['z_p']
    current = xt.load(model_input, with_progress=False)['z_p']
    definitions = read_yaml(model_input.parent.parent / 'errors/original_errors.yaml')
    error_recipe.install_errors(reference, seed=67890)
    error_installation.install_errors(current, definitions, magnets_by_family, seed=67890)

    for target in ('alignment', 'girder', 'field', 'bpm'):
        reference[f'on_error_{target}'] = current[f'on_error_{target}'] = float(target == category)
        # Unrelated component controls must not gate this category's contribution.
        current[f'on_error_{target}_random'] = random if target == category else 0.
        current[f'on_error_{target}_systematic'] = systematic if target == category else 0.
    reference['on_error_random'] = random
    reference['on_error_systematic'] = systematic

    before = reference.get_table(attr=True)
    after = current.get_table(attr=True)
    np.testing.assert_array_equal(after['rot_s_rad_no_frame'], before['rot_s_rad'])
    for field in ('shift_x', 'shift_y', 'shift_s',
                  'k0l', 'k0sl', 'k1l', 'k1sl', 'k2l', 'k2sl', 'k3l', 'k3sl', 'k4l', 'k4sl'):
        np.testing.assert_array_equal(after[field], before[field], err_msg=field)
    assert error_installation.get_bpm_alignment(current) == error_recipe.get_bpm_alignment(reference)


def test_systematic_alignment_girder_and_bpm_controls(model_input, magnets_by_family):
    line = xt.load(model_input, with_progress=False)['z_p']
    definitions = read_yaml(model_input.parent.parent / 'errors/original_errors.yaml')
    named_entry(definitions['MAGNET_MISALIGNMENT_ERRORS'], 'arc_quadrupole')['axes']['shift_x']['systematic'] = 20e-6
    definitions['GIRDER_MISALIGNMENT_ERRORS']['shift_x']['systematic'] = 100e-6
    definitions['GIRDER_MISALIGNMENT_ERRORS']['rot_s_rad']['systematic'] = .002
    definitions['BPM_READOUT_ERRORS']['shift_x']['systematic'] = 5e-6
    definitions['BPM_READOUT_ERRORS']['rot_s_rad']['systematic'] = .001
    error_installation.install_errors(line, definitions, magnets_by_family)
    for category in ('alignment', 'girder', 'bpm'):
        line[f'on_error_{category}'] = 1.
        line[f'on_error_{category}_random'] = 0.
    line['on_error_field'] = 0.

    assert line['qf2a.0'].shift_x == pytest.approx(120e-6)
    bpm = error_installation.get_bpm_alignment(line)['bpm_qf2a.0']
    assert bpm['shift_x'] == pytest.approx(125e-6)
    assert bpm['rot_s_rad'] == pytest.approx(.003)
    line['on_error_bpm_systematic'] = 0.
    bpm = error_installation.get_bpm_alignment(line)['bpm_qf2a.0']
    assert bpm['shift_x'] == pytest.approx(120e-6)
    assert bpm['rot_s_rad'] == pytest.approx(.002)
    line['on_error_girder_systematic'] = 0.
    assert line['qf2a.0'].shift_x == pytest.approx(20e-6)
    bpm = error_installation.get_bpm_alignment(line)['bpm_qf2a.0']
    assert bpm['shift_x'] == pytest.approx(20e-6)
    assert bpm['rot_s_rad'] == 0.
    line['on_error_alignment_systematic'] = 0.
    assert line['qf2a.0'].shift_x == 0.


def test_random_alignment_and_systematic_fields_have_independent_controls(
        model_input, magnets_by_family):
    line = xt.load(model_input, with_progress=False)['z_p']
    definitions = read_yaml(model_input.parent.parent / 'errors/original_errors.yaml')
    records = error_installation.install_errors(line, definitions, magnets_by_family)
    line['on_error_alignment'] = line['on_error_field'] = 1.
    line['on_error_girder'] = line['on_error_bpm'] = 0.
    line['on_error_field_random'] = 0.
    fixed_field = line['b'].ksl_rel[2]  # The recipe's a3 has a fixed part only.
    assert fixed_field != 0.
    original_shift = line['qf2a.0'].shift_x
    offsets = error_installation.expanded_alignment(records['magnets']['qf2a.0'])

    line['on_error_alignment_random'] = 0.
    assert original_shift - line['qf2a.0'].shift_x == pytest.approx(offsets['shift_x']['random'], abs=1e-18)
    assert line['b'].ksl_rel[2] == fixed_field

    line['on_error_alignment_random'] = 1.
    line['on_error_field_systematic'] = 0.
    assert line['b'].ksl_rel[2] == 0.
    assert line['qf2a.0'].shift_x == offsets['shift_x']['random']


@pytest.mark.parametrize('category, installer', [
    ('alignment', error_installation.install_magnet_misalignment_errors),
    ('girder', error_installation.install_girder_misalignment_errors),
    ('field', error_installation.install_magnet_field_errors),
    ('magnetic_centre', error_installation.install_magnetic_centre_errors),
    ('bpm', error_installation.install_bpm_readout_errors)])
def test_error_categories_can_be_installed_separately(
        model_input, magnets_by_family, category, installer):
    reference = xt.load(model_input, with_progress=False)['z_p']
    current = xt.load(model_input, with_progress=False)['z_p']
    definitions = read_yaml(model_input.parent.parent / 'errors/original_errors.yaml')
    error_recipe.install_errors(reference, seed=67890)
    for switch in ('alignment', 'girder', 'field', 'bpm'):
        reference[f'on_error_{switch}'] = float(
            switch == category or switch == 'field' and category == 'magnetic_centre')
    if category == 'field':
        reference['on_error_arc_quad_b1'] = reference['on_error_arc_quad_a1'] = 0.
    elif category == 'magnetic_centre':
        for name in reference.metadata['tuning_errors']['knobs']:
            if re.fullmatch(r'on_error_.+_[ab]\d+', name):
                reference[name] = float(name in ('on_error_arc_quad_b1', 'on_error_arc_quad_a1'))

    sampled_errors = error_installation.sample_errors(current, definitions, magnets_by_family, seed=67890)
    installer(current, sampled_errors)
    assert ('girders' in current.metadata['tuning_errors']) == (category == 'girder')
    switch_name = 'on_error_field' if category == 'magnetic_centre' else f'on_error_{category}'
    assert set(current.vars.keys()).intersection(ERROR_FAMILY_SWITCHES) == {switch_name}
    assert current[switch_name] == 0.
    assert current[f'{switch_name}_random'] == current[f'{switch_name}_systematic'] == 1.
    current[switch_name] = 1.

    expected = reference.get_table(attr=True)
    actual = current.get_table(attr=True)
    np.testing.assert_array_equal(actual['rot_s_rad_no_frame'], expected['rot_s_rad'])
    for field in ('shift_x', 'shift_y', 'shift_s',
                  'k0l', 'k0sl', 'k1l', 'k1sl', 'k2l', 'k2sl', 'k3l', 'k3sl', 'k4l', 'k4sl'):
        np.testing.assert_array_equal(actual[field], expected[field], err_msg=field)
    if category == 'bpm':
        assert error_installation.get_bpm_alignment(current) == error_recipe.get_bpm_alignment(reference)
        assert 'on_error_girder_rot_s_rad' not in current.vars
    else:
        assert error_installation.get_bpm_alignment(current) == {}
    current[switch_name] = 0.
    nominal = xt.load(model_input, with_progress=False)['z_p'].get_table(attr=True)
    inactive = current.get_table(attr=True)
    for field in ('shift_x', 'shift_y', 'shift_s', 'rot_s_rad', 'rot_s_rad_no_frame', 'k0l', 'k1l', 'k2l'):
        np.testing.assert_array_equal(inactive[field], nominal[field], err_msg=field)


def test_error_installation_reads_tagged_parameters(model_input, error_families, magnets_by_family):
    line = xt.load(model_input, with_progress=False)['z_p']
    definitions = read_yaml(model_input.parent.parent / 'errors' / 'original_errors.yaml')
    definitions['FIELD_ERROR_DEFAULTS']['reference_radius'] = .02
    definitions['TRUNCATION'] = .5
    named_entry(definitions['FIELD_ERRORS'], 'arc_dipoles')['harmonics']['a3']['systematic'] = 1.5
    named_entry(definitions['FIELD_ERRORS'], 'arc_sext_sf')['harmonics']['b1'] = dict(systematic=3, random_sigma=0)
    definitions['MAGNETIC_CENTRE_ERRORS']['arc_quadrupole'] = dict(
        shift_x=dict(systematic=42e-6, random_sigma=0.), shift_y=dict(random_sigma=0.))
    metadata = error_installation.install_errors(line, definitions, magnets_by_family)
    line['on_error_field'] = 1.
    assert metadata['installations'][0]['reference_radius_m'] == .02
    assert metadata['installations'][0]['gaussian_cut'] == .5
    assert line['b'].ksl_rel[2] == pytest.approx(.75)
    term = metadata['magnets']['sf1a.0']['field_errors']['b1'][0]
    assert metadata['field_settings'][term['setting']]['systematic'] == 3 and term['random'] == 0.
    assert abs(metadata['magnets']['qf2a.0']['magnetic_centre']['shift_x']['systematic']) == 42e-6
    assert metadata['magnets']['qf2a.0']['magnetic_centre']['shift_x']['random'] == 0.
    assert metadata['magnets']['qf2a.0']['magnetic_centre']['shift_y'] == dict(systematic=0., random=0.)
    for family, members in error_families.items():
        category = magnets_by_family[family][0]['category']
        parameters = named_entry(definitions['MAGNET_MISALIGNMENT_ERRORS'], category)['axes']
        for name in members:
            record = metadata['magnets'][name]
            assert all(abs(term['random']) <= .5 * parameters[axis]['random_sigma']
                       for axis, term in error_installation.expanded_alignment(record).items())


@pytest.mark.parametrize('source', ['GIRDER_MISALIGNMENT_ERRORS', 'BPM_READOUT_ERRORS', 'MAGNETIC_CENTRE_ERRORS'])
def test_shared_sources_are_selected_only_when_requested(model_input, magnets_by_family, source):
    line = xt.load(model_input, with_progress=False)['z_p']
    original = read_yaml(model_input.parent.parent / 'errors/original_errors.yaml')
    definitions = dict(TRUNCATION=2.5, FIELD_ERROR_DEFAULTS=dict(reference_radius=.01),
                       **{source: original[source]})
    metadata = error_installation.install_errors(line, definitions, magnets_by_family)
    assert all(record['alignment'] == {} and record['field_errors'] == {}
               for record in metadata['magnets'].values())
    assert ('girders' in metadata) == (source == 'GIRDER_MISALIGNMENT_ERRORS')
    assert bool(metadata['bpm_samples']) == (source == 'BPM_READOUT_ERRORS')
    assert any('magnetic_centre' in record for record in metadata['magnets'].values()) == (source == 'MAGNETIC_CENTRE_ERRORS')


# Magnet selection and overlapping prescriptions

@pytest.mark.parametrize('excluded', [True, False])
def test_explicit_exclusions_remove_selected_elements(model_input, error_families, excluded, magnets_by_family):
    line = xt.load(model_input, with_progress=False)['z_p']
    definitions = read_yaml(model_input.parent.parent / 'errors' / 'original_errors.yaml')
    line.env.new('mk_depol1_l4', xt.Multipole, knl=[0.])
    line.insert('mk_depol1_l4', at=0.)
    definitions['FIELD_ERRORS'].append(dict(
        elements=['mk_depol1_l4'], error_category='absolute', units='native', integrated=True,
        harmonics=dict(k2=dict(systematic=.002, random_sigma=0.))))
    definitions['EXCLUDED_ELEMENTS'] = ['mk_depol1_l4'] if excluded else []
    metadata = error_installation.install_errors(line, definitions, magnets_by_family)
    line['on_error_field'] = 1.
    if excluded:
        assert 'mk_depol1_l4' not in metadata['magnets']
        assert line['mk_depol1_l4'].knl[0] == 0.
        assert line['mk_depol1_l4'].shift_x == 0.
    else:
        assert metadata['magnets']['mk_depol1_l4']['category'] == 'selected'
        assert line['mk_depol1_l4'].knl[2] == pytest.approx(.002)


def test_model_definitions_accept_multiple_field_contributions(model_input, magnets_by_family):
    reference = xt.load(model_input, with_progress=False)['z_p']
    current = xt.load(model_input, with_progress=False)['z_p']
    definitions = read_yaml(model_input.parent.parent / 'errors/original_errors.yaml')
    error_installation.install_errors(reference, definitions, magnets_by_family)
    modified = deepcopy(definitions)
    named_entry(modified['FIELD_ERRORS'], 'arc_quadrupole')['harmonics']['k1'] = [
        dict(error_category='relative', units='native', reference='live',
             systematic=.01, random_sigma=0.),
        dict(error_category='absolute', units='native', systematic=.001, random_sigma=0.)]
    error_installation.install_errors(current, modified, magnets_by_family)
    current['on_error_field'] = reference['on_error_field'] = 1.
    baseline = reference.get_table(attr=True)['k1l', 'qf2a.0']
    actual = current.get_table(attr=True)['k1l', 'qf2a.0']
    assert actual - baseline == pytest.approx(.003)
    assert len(current.metadata['tuning_errors']['magnets']['qf2a.0']['field_errors']['k1']) == 2


@pytest.mark.parametrize('selection, expected', [
    ({'families': ['QF2A']}, {'qf2a.0'}),
    ({'circuits': ['CIRCUIT_ipa_ipb_l_qf']}, {'qf2a.0'}),
    ({'elements': ['qf2a.0']}, {'qf2a.0'}),
    ({'magnet_categories': ['arc_quadrupole']}, {'qf2a.0', 'qd1a.0'}),
    ({'elements': ['qf2a.0'], 'families': ['QF2A']}, {'qf2a.0'}),
    ({'magnet_categories': ['arc_quadrupole'], 'family_pattern': '^QF.*$'}, {'qf2a.0'}),
    ({'magnet_categories': ['arc_quadrupole'], 'family_pattern': '^SF.*$'}, set()),
    ({'magnet_categories': ['arc_quadrupole'], 'family_pattern': '^qf.*$'}, set()),
    ({'elements': ['qf2a.0', 'qd1a.0'], 'family_pattern': 'QF2A'}, {'qf2a.0'}),
    ({'families': ['QF2A'], 'elements': ['qd1a.0'], 'family_pattern': '^QF.*$'}, {'qf2a.0'}),
    ({'circuits': ['CIRCUIT_ipa_ipb_l_qf'], 'family_pattern': '^QD.*$'}, set())])
def test_field_group_selections_and_harmonic_overrides(model_input, selection, expected):
    line = xt.load(model_input, with_progress=False)['z_p']
    mapping = mapping_for(line, model_input,
                          circuits={'CIRCUIT_ipa_ipb_l_qf': ['qf2a.0']})
    definitions = read_yaml(model_input.parent.parent / 'errors/original_errors.yaml')
    definitions['FIELD_ERRORS'].append(dict(
        selection, error_category='relative', units='native',
        harmonics=dict(k2=dict(systematic=.01, random_sigma=0.),
                       k3s=dict(error_category='absolute', systematic=.003, random_sigma=0.)), name='extra'))
    error_installation.install_errors(line, definitions, mapping)
    line['on_error_field'] = 1.
    for name in ('qf2a.0', 'qd1a.0'):
        strength = float(line[name].main_strength)
        table = line.get_table(attr=True)
        assert table['k2l', name] == pytest.approx(.01 * strength if name in expected else 0.)
        assert table['k3sl', name] == pytest.approx(.003 if name in expected else 0.)
    rows = [row for row in error_installation.get_field_error_summary(line) if row['name'] == 'extra']
    assert len(rows) == 2 * len(expected)


def test_family_pattern_uses_catalogue_names_and_preserves_selection_order(model_input):
    line = xt.load(model_input, with_progress=False)['z_p']
    catalogue = read_yaml(model_input.parent.parent / 'circuits/fccee_z_circuits_beam_1.yaml')
    families = catalogue['families']
    families['FAMILY_MAIN'] = families.pop('QF2A') + families.pop('QD1A')
    mapping = mapping_for(line, model_input, families=families)
    assignments = error_installation._by_element(mapping)
    selection = dict(elements=['qd1a.0', 'sf1a.0', 'qf2a.0', 'qd1a.0'],
                     family_pattern='FAMILY_MAIN')
    assert error_installation.select_error_elements(selection, mapping, assignments) == [
        'qd1a.0', 'qf2a.0']


def test_legacy_field_variant_is_rejected_before_changing_the_line(model_input, magnets_by_family):
    line = xt.load(model_input, with_progress=False)['z_p']
    definitions = read_yaml(model_input.parent.parent / 'errors/original_errors.yaml')
    group = named_entry(definitions['FIELD_ERRORS'], 'arc_sext_sf')
    group.pop('family_pattern')
    group['field_variant'] = 'sf'
    before = line.to_dict()
    with pytest.raises(ValueError, match='field_variant was replaced by family_pattern'):
        error_installation.install_errors(line, definitions, magnets_by_family)
    np.testing.assert_equal(line.to_dict(), before)


def test_category_edit_uses_catalogue_members_for_all_sources(
        model_input, error_families, magnets_by_family):
    first = xt.load(model_input, with_progress=False)['z_p']
    second = xt.load(model_input, with_progress=False)['z_p']
    definitions = read_yaml(model_input.parent.parent / 'errors' / 'original_errors.yaml')
    modified = deepcopy({key: value for key, value in definitions.items() if key.isupper()})
    families = dict(error_families)
    families['CATALOGUE_QF'] = families.pop('QF2A')
    renamed_mapping = mapping_for(second, model_input, families=families)
    assert 'QF2A' not in renamed_mapping
    named_entry(modified['MAGNET_MISALIGNMENT_ERRORS'], 'arc_quadrupole')['axes']['shift_x']['random_sigma'] *= 2
    expected = error_installation.install_errors(first, definitions, magnets_by_family)
    actual = error_installation.install_errors(second, modified, renamed_mapping)
    for name in ('qf2a.0', 'qd1a.0'):
        before, after = expected['magnets'][name], actual['magnets'][name]
        offsets = error_installation.expanded_alignment(before)
        offsets['shift_x']['random'] *= 2
        assert error_installation.expanded_alignment(after) == offsets
        assert after['magnetic_centre'] == before['magnetic_centre']
        assert after['field_errors'] == before['field_errors']
    assert actual['girders'] == expected['girders']
    assert actual['bpm_samples'] == expected['bpm_samples']


def test_catalogue_dictionary_order_preserves_error_realization(
        model_input, error_families, magnets_by_family):
    first = xt.load(model_input, with_progress=False)['z_p']
    second = xt.load(model_input, with_progress=False)['z_p']
    definitions = read_yaml(model_input.parent.parent / 'errors' / 'original_errors.yaml')
    families = {family: list(reversed(members)) for family, members
                in reversed(list(error_families.items()))}
    reordered_mapping = mapping_for(second, model_input, families=families)
    expected = error_installation.install_errors(first, definitions, magnets_by_family, seed=12345)
    actual = error_installation.install_errors(second, definitions, reordered_mapping, seed=12345)
    assert actual == expected


def test_circuit_membership_preserves_independent_magnet_errors(model_input, magnets_by_family):
    first = xt.load(model_input, with_progress=False)['z_p']
    second = xt.load(model_input, with_progress=False)['z_p']
    definitions = read_yaml(model_input.parent.parent / 'errors' / 'original_errors.yaml')
    circuits = {'CIRCUIT_ipa_ipb_l_qf': ['qf2a.0', 'qd1a.0']}
    circuit_mapping = mapping_for(second, model_input, circuits=circuits)
    expected = error_installation.install_errors(first, definitions, magnets_by_family)
    actual = error_installation.install_errors(second, definitions, circuit_mapping)
    assert actual == expected
    for family in ('QF2A', 'QD1A'):
        assert circuit_mapping[family][0]['region'] == 'ARC12'
        assert circuit_mapping[family][0]['circuit'] == 'CIRCUIT_ipa_ipb_l_qf'
    assert actual['magnets']['qf2a.0']['alignment'] != actual['magnets']['qd1a.0']['alignment']
    assert actual['magnets']['qf2a.0']['field_errors'] != actual['magnets']['qd1a.0']['field_errors']


def test_overlapping_mapping_rows_have_no_implicit_priority(model_input, magnets_by_family):
    line = xt.load(model_input, with_progress=False)['z_p']
    definitions = read_yaml(model_input.parent.parent / 'errors' / 'original_errors.yaml')
    magnets_by_family['QF2A'].append(deepcopy(magnets_by_family['QF2A'][0]))
    with pytest.raises(ValueError, match='Overlapping error definitions for qf2a.0'):
        error_installation.install_errors(line, definitions, magnets_by_family)


@pytest.mark.parametrize('main_order', [None, 3])
def test_unlisted_zero_multipole_does_not_require_classification(
        model_input, error_families, main_order):
    line = xt.load(model_input, with_progress=False)['z_p']
    line.env.new('oct0l.0', xt.Multipole, knl=[0., 0., 0., 0.])
    if main_order is not None:
        line.metadata['magnet_definitions'] = {'oct0l.0': {'main_order': main_order}}
    line.insert('oct0l.0', at=0.)
    definitions = read_yaml(model_input.parent.parent / 'errors' / 'original_errors.yaml')
    mapping = mapping_for(line, model_input)
    category = 'arc_octupole' if main_order is not None else None
    assert mapping['uncatalogued'] == [dict(circuit=None, region=None, category=category, elements=['oct0l.0'])]
    assert 'UNCATALOGUED_ELEMENTS' not in definitions
    metadata = error_installation.install_errors(line, definitions, mapping)
    if main_order is not None:
        assert metadata['magnets']['oct0l.0']['category'] == 'arc_octupole'
    else:
        assert 'oct0l.0' not in metadata['magnets']
        assert all(value == 0. for value in line['oct0l.0'].knl)
        assert line['oct0l.0'].shift_x == line['oct0l.0'].shift_y == 0.
    assert not any('oct0l.0' in members for members in error_families.values())


def test_splitting_one_family_and_circuit_by_region_preserves_installed_errors(
        model_input, error_families):
    first = xt.load(model_input, with_progress=False)['z_p']
    second = xt.load(model_input, with_progress=False)['z_p']
    families = deepcopy(error_families)
    families['QF2A'] += families.pop('QD1A')
    circuits = {'POWER_SUPPLY_MAIN': ['qf2a.0', 'qd1a.0']}
    combined = mapping_for(first, model_input, families=families, circuits=circuits,
                           regions={'ARC12': ['qf2a.0', 'qd1a.0']})
    split = mapping_for(second, model_input, families=families, circuits=circuits,
                        regions={'DS1R': ['qf2a.0'], 'ARC12': ['qd1a.0']})
    assert len(combined['QF2A']) == 1
    assert [row['region'] for row in split['QF2A']] == ['DS1R', 'ARC12']
    assert all(row['circuit'] == 'POWER_SUPPLY_MAIN' for row in split['QF2A'])
    assert all(row['category'] == 'arc_quadrupole' for row in split['QF2A'])

    definitions = read_yaml(model_input.parent.parent / 'errors/original_errors.yaml')
    definitions['MAGNET_MISALIGNMENT_ERRORS'].append(dict(families=['QF2A'], axes={
            'shift_x': dict(systematic=1e-6, random_sigma=2e-6)}, name='extra_family_offset'))
    expected = error_installation.install_errors(first, definitions, combined, seed=67890)
    actual = error_installation.install_errors(second, definitions, split, seed=67890)
    assert actual == expected
    # Only the stored catalogue grouping differs between the two lines.
    expected_line = first.to_dict()
    assert expected_line['metadata']['magnets_by_family'] == combined
    expected_line['metadata']['magnets_by_family'] = split
    np.testing.assert_equal(second.to_dict(), expected_line)


@pytest.mark.parametrize('labels', ['missing', 'repeated', 'renamed'])
def test_optional_names_do_not_change_samples_or_strengths(model_input, magnets_by_family, labels):
    definitions = read_yaml(model_input.parent.parent / 'errors/original_errors.yaml')
    definitions['MAGNET_MISALIGNMENT_ERRORS'].append(dict(
        name='extra', elements=['qf2a.0'],
        axes=dict(shift_x=dict(systematic=1e-6, random_sigma=2e-6))))
    modified = deepcopy(definitions)
    for key in ('MAGNET_MISALIGNMENT_ERRORS', 'FIELD_ERRORS'):
        for entry in modified[key]:
            if labels == 'missing':
                entry.pop('name')
            else:
                entry['name'] = 'same label' if labels == 'repeated' else 'renamed ' + entry['name']

    def without_names(value):
        if isinstance(value, dict):
            if 'alignment' in value:
                value = dict(value, alignment=error_installation.expanded_alignment(value))
            return {key: without_names(item) for key, item in value.items()
                    if key not in ('name', 'prescription_name')}
        if isinstance(value, list):
            return [without_names(item) for item in value]
        return value

    original = xt.load(model_input, with_progress=False)['z_p']
    changed = xt.load(model_input, with_progress=False)['z_p']
    expected = error_installation.install_errors(original, definitions, magnets_by_family)
    actual = error_installation.install_errors(changed, modified, magnets_by_family)
    for switch in (*STATIC_ERROR_FAMILY_SWITCHES, 'on_error_girder'):
        original[switch] = changed[switch] = 1.
    assert without_names(actual) == without_names(expected)
    for setting in actual['field_settings']:
        prescription = modified['FIELD_ERRORS'][setting['prescription_index']]
        assert setting['prescription_name'] == prescription.get('name')
    for attr in ('shift_x', 'shift_y', 'shift_s', 'rot_s_rad', 'rot_s_rad_no_frame', 'k0l', 'k1l', 'k2l', 'k3sl'):
        np.testing.assert_array_equal(original.get_table(attr=True)[attr], changed.get_table(attr=True)[attr])
    expected_label = None if labels == 'missing' else ('same label' if labels == 'repeated' else 'renamed extra')
    assert all(row['name'] == expected_label for row in error_installation.get_misalignment_error_summary(changed)
               if row['definition'] == len(modified['MAGNET_MISALIGNMENT_ERRORS']) - 1)
    assert all(isinstance(row['definition'], int) for row in error_installation.get_field_error_summary(changed))


@pytest.mark.parametrize('key', ['MAGNET_MISALIGNMENT_ERRORS', 'FIELD_ERRORS'])
def test_old_dictionary_sections_are_rejected_before_installation(model_input, magnets_by_family, key):
    line = xt.load(model_input, with_progress=False)['z_p']
    definitions = read_yaml(model_input.parent.parent / 'errors/original_errors.yaml')
    definitions[key] = {}
    before = line.to_dict()
    with pytest.raises(TypeError, match=key + ' must be a list'):
        error_installation.install_errors(line, definitions, magnets_by_family)
    np.testing.assert_equal(line.to_dict(), before)


@pytest.mark.parametrize('source', ['FIELD_ERRORS', 'MAGNET_MISALIGNMENT_ERRORS'])
def test_direct_selection_needs_no_catalogue_categories_or_lcc_markers(
        temp_context_default_func, source):
    line = xt.Line(elements={
        'target': xt.Quadrupole(length=1., k1=.2),
        'unselected_quad': xt.Quadrupole(length=1., k1=-.2),
        'unselected_zero': xt.Multipole(knl=[0.]),
        'bpm_unselected_orphan': xt.Marker()})
    line.particle_ref = xp.Particles(p0c=45.6e9, mass0=xp.ELECTRON_MASS_EV, q0=1.)
    before_quad = line['unselected_quad'].to_dict()
    before_zero = line['unselected_zero'].to_dict()
    definitions = dict(TRUNCATION=2.5, FIELD_ERROR_DEFAULTS=dict(reference_radius=.01))
    entry = dict(elements=['target'])
    if source == 'FIELD_ERRORS':
        definitions['FIELD_ERROR_DEFAULTS'].update(error_category='absolute', units='native', integrated=True)
        entry['harmonics'] = dict(k2=dict(systematic=.003, random_sigma=0.))
    else:
        entry['axes'] = dict(shift_x=dict(systematic=20e-6, random_sigma=5e-6))
    definitions[source] = [entry]
    metadata = error_installation.install_errors(line, definitions, {})
    line['on_error_field' if source == 'FIELD_ERRORS' else 'on_error_alignment'] = 1.
    assert set(metadata['magnets']) == {'target'}
    assert metadata['magnets']['target']['category'] == 'selected'
    assert 'girders' not in metadata and metadata['bpm_samples'] == {}
    np.testing.assert_equal(line['unselected_quad'].to_dict(), before_quad)
    np.testing.assert_equal(line['unselected_zero'].to_dict(), before_zero)
    if source == 'FIELD_ERRORS':
        assert line.get_table(attr=True)['k2l', 'target'] == pytest.approx(.003)
        assert metadata['magnets']['target']['alignment'] == {}
    else:
        assert line['target'].shift_x != 0.
        assert error_installation.get_field_error_summary(line) == []


def test_unselected_missing_category_does_not_block_named_field_errors(model_input, magnets_by_family):
    line = xt.load(model_input, with_progress=False)['z_p']
    line.env.new('oct_unknown.0', xt.Multipole, knl=[0., 0., 0., 0.])
    line.insert('oct_unknown.0', at=0.)
    definitions = read_yaml(model_input.parent.parent / 'errors/original_errors.yaml')
    definitions['FIELD_ERRORS'] = [dict(elements=['qf2a.0'], error_category='absolute', units='native',
                                       harmonics=dict(k2=dict(systematic=.001, random_sigma=0.)))]
    definitions['MAGNET_MISALIGNMENT_ERRORS'] = []
    for key in ('GIRDER_MISALIGNMENT_ERRORS', 'BPM_READOUT_ERRORS', 'MAGNETIC_CENTRE_ERRORS'):
        definitions[key] = {}
    metadata = error_installation.install_errors(line, definitions, magnets_by_family)
    line['on_error_field'] = 1.
    assert set(metadata['magnets']) == {'qf2a.0'}
    assert line['oct_unknown.0'].shift_x == 0.
    assert line.get_table(attr=True)['k2l', 'qf2a.0'] == pytest.approx(.001)


def test_retired_additional_misalignments_reports_how_to_migrate(model_input, magnets_by_family):
    line = xt.load(model_input, with_progress=False)['z_p']
    definitions = read_yaml(model_input.parent.parent / 'errors/original_errors.yaml')
    definitions['ADDITIONAL_MISALIGNMENTS'] = [dict(
        elements=['qf2a.0'], axes=dict(shift_x=dict(systematic=20e-6, random_sigma=0.)))]
    before = line.to_dict()
    with pytest.raises(ValueError, match='Move ADDITIONAL_MISALIGNMENTS entries to MAGNET_MISALIGNMENT_ERRORS'):
        error_installation.install_errors(line, definitions, magnets_by_family)
    np.testing.assert_equal(line.to_dict(), before)


def test_mapping_includes_zero_correctors_without_changing_default_samples(model_input):
    line = xt.load(model_input, with_progress=False)['z_p']
    definitions = read_yaml(model_input.parent.parent / 'errors/original_errors.yaml')
    original = error_installation.sample_errors(line, definitions, mapping_for(line, model_input))
    names = ['hcor_extra', 'vcor_extra', 'inj_kick_extra']
    for name in names:
        line.env.new(name, xt.Multipole, knl=[0.])
        line.insert(name, at=0.)
    mapping = mapping_for(line, model_input)
    unlisted = [name for row in mapping['uncatalogued'] for name in row['elements']]
    assert set(unlisted) == set(names)
    assert all(row['category'] is None and row['circuit'] is None and row['region'] is None
               for row in mapping['uncatalogued'])
    current = error_installation.sample_errors(line, definitions, mapping)
    assert current == original
    assert all(name not in current['magnets'] for name in names)


# Individual overrides, shared supports and sliced magnets

@pytest.mark.parametrize('source,component,parameter', [
    ('misalignment', 'shift_x', 'random_sigma'),
    ('field', 'b2', 'random_sigma'),
    ('magnetic_centre', 'shift_x', 'random_sigma'),
    ('girder_misalignment', 'shift_x', 'random_sigma'),
    ('bpm_readout', 'shift_x', 'random_sigma')])
def test_partial_element_overrides_preserve_other_parameters(
        model_input, error_families, source, component, parameter, magnets_by_family):
    first = xt.load(model_input, with_progress=False)['z_p']
    second = xt.load(model_input, with_progress=False)['z_p']
    definitions = read_yaml(model_input.parent.parent / 'errors' / 'original_errors.yaml')
    modified = deepcopy({key: value for key, value in definitions.items() if key.isupper()})
    dictionary = {
        'misalignment': named_entry(definitions['MAGNET_MISALIGNMENT_ERRORS'], 'arc_quadrupole')['axes'],
        'field': named_entry(definitions['FIELD_ERRORS'], 'arc_quadrupole')['harmonics'],
        'magnetic_centre': definitions['MAGNETIC_CENTRE_ERRORS']['arc_quadrupole'],
        'girder_misalignment': definitions['GIRDER_MISALIGNMENT_ERRORS'],
        'bpm_readout': definitions['BPM_READOUT_ERRORS']}[source]
    target = 'bpm_qf2a.0' if source == 'bpm_readout' else 'qf2a.0'
    modified['ELEMENT_ERROR_OVERRIDES'] = {
        target: {source: {component: {parameter: 2 * dictionary[component][parameter]}}}}
    unchanged = deepcopy(modified)
    expected = error_installation.install_errors(first, definitions, magnets_by_family)
    actual = error_installation.install_errors(second, modified, magnets_by_family)
    for switch in (*STATIC_ERROR_FAMILY_SWITCHES, 'on_error_girder'):
        first[switch] = second[switch] = 1.
    assert modified == unchanged  # An exception must not rewrite the shared defaults.
    expected = expanded_field_records(expected)
    actual = expanded_field_records(actual)
    record = expected['magnets']['qf2a.0']
    if source == 'misalignment':
        delta = record['alignment']['random']['shift_x']
        record['alignment']['random']['shift_x'] *= 2
        assert second['qf2a.0'].shift_x - first['qf2a.0'].shift_x == pytest.approx(delta)
    elif source == 'field':
        term = record['field_errors']['b2'][0]
        delta = 1e-4 * term['random']
        term['random'] *= 2
        term['random_sigma'] *= 2
        term['random_integrated'] *= 2
        assert second['qf2a.0'].knl_rel[1] - first['qf2a.0'].knl_rel[1] == pytest.approx(delta)
    elif source == 'magnetic_centre':
        delta = record['magnetic_centre']['shift_x']['random']
        record['magnetic_centre']['shift_x']['random'] *= 2
        assert second['qf2a.0'].shift_x - first['qf2a.0'].shift_x == pytest.approx(delta)
    elif source == 'girder_misalignment':
        delta = expected['girders']['qf2a.0']['shift_x']['random']
        expected['girders']['qf2a.0']['shift_x']['random'] *= 2
        supported = [name for name, magnet in actual['magnets'].items()
                     if magnet.get('girder') == 'qf2a.0']
        assert supported
        for name in supported:
            assert second[name].shift_x - first[name].shift_x == pytest.approx(delta)
    else:
        delta = expected['bpm_samples'][target]['shift_x']['random']
        expected['bpm_samples'][target]['shift_x']['random'] *= 2
        before = error_installation.get_bpm_alignment(first)
        after = error_installation.get_bpm_alignment(second)
        assert after[target]['shift_x'] - before[target]['shift_x'] == pytest.approx(delta)
    assert actual == expected
    assert second['qd1a.0'].shift_x == first['qd1a.0'].shift_x
    assert second['qd1a.0'].knl_rel[1] == first['qd1a.0'].knl_rel[1]


def test_touching_magnet_override_preserves_independent_draws(model_input, error_families):
    definitions = read_yaml(model_input.parent.parent / 'errors' / 'original_errors.yaml')
    modified = deepcopy({key: value for key, value in definitions.items() if key.isupper()})
    fields = named_entry(modified['FIELD_ERRORS'], 'arc_dipoles')['harmonics']
    alignment = named_entry(modified['MAGNET_MISALIGNMENT_ERRORS'], 'arc_dipole')['axes']
    modified['ELEMENT_ERROR_OVERRIDES'] = {'b.1': {
        'misalignment': {'shift_x': {'random_sigma': 2 * alignment['shift_x']['random_sigma']}},
        'field': {'b2': {'random_sigma': 2 * fields['b2']['random_sigma']}}}}
    lines = []
    for _ in range(2):
        line = xt.load(model_input, with_progress=False)['z_p']
        env = line.env
        env.new('b.0', xt.Bend, length=.5, k0=.01)
        env.new('b.1', xt.Bend, length=.5, k0=.01)
        names = list(line.element_names)
        index = names.index('b')
        names[index:index + 1] = ['b.0', 'b.1']
        lines.append(env.new_line(components=names))
    families = dict(error_families, B=['b.0', 'b.1'])
    split_mapping = mapping_for(lines[0], model_input, families=families)
    expected = error_installation.install_errors(lines[0], definitions, split_mapping)
    actual = error_installation.install_errors(lines[1], modified, split_mapping)
    for line in lines:
        line['on_error_field'] = line['on_error_alignment'] = 1.
    expected = expanded_field_records(expected)
    actual = expanded_field_records(actual)
    expected_piece = expected['magnets']['b.1']
    expected_piece['alignment']['random']['shift_x'] *= 2
    expected_piece['field_errors']['b2'][0]['random'] *= 2
    expected_piece['field_errors']['b2'][0]['random_sigma'] *= 2
    expected_piece['field_errors']['b2'][0]['random_integrated'] *= 2
    assert actual == expected
    assert {'b.0', 'b.1'} <= actual['magnets'].keys()
    assert actual['magnets']['b.0']['alignment'] != actual['magnets']['b.1']['alignment']
    assert lines[1]['b.0'].shift_x == lines[0]['b.0'].shift_x
    assert lines[1]['b.1'].shift_x == 2 * lines[0]['b.1'].shift_x
    assert lines[1]['b.1'].knl_rel[1] == 2 * lines[0]['b.1'].knl_rel[1]


@pytest.mark.parametrize('override,match', [
    ({'missing_magnet': {'misalignment': {'shift_x': {'random_sigma': 1e-6}}}}, 'Unknown override element'),
    ({'qf2a.0': {'misalignment': {'dxx': {'random_sigma': 1e-6}}}}, 'dxx')])
def test_element_override_typos_fail_without_changing_defaults(
        model_input, error_families, override, match, magnets_by_family):
    line = xt.load(model_input, with_progress=False)['z_p']
    definitions = read_yaml(model_input.parent.parent / 'errors' / 'original_errors.yaml')
    defaults = deepcopy(definitions['MAGNET_MISALIGNMENT_ERRORS'])
    definitions['ELEMENT_ERROR_OVERRIDES'] = override
    with pytest.raises(KeyError, match=match):
        error_installation.install_errors(line, definitions, magnets_by_family)
    assert definitions['MAGNET_MISALIGNMENT_ERRORS'] == defaults


@pytest.mark.parametrize('gap, shares_support', [(4.5, True), (4.51, False)])
def test_girder_gap_is_measured_between_magnet_faces_across_the_reference_origin(gap, shares_support):
    line = xt.Line(elements={
        'end_ds_start_straight_ipa': xt.Marker(), 'ipa': xt.Marker(),
        's': xt.Sextupole(length=.4), 'long': xt.Drift(length=30.),
        'q': xt.Quadrupole(length=1.), 'gap': xt.Drift(length=gap)})
    mapping = {'Q': [dict(category='arc_quadrupole', elements=['q'])],
               'S': [dict(category='arc_sextupole', elements=['s'])]}
    definitions = dict(TRUNCATION=2.5, FIELD_ERROR_DEFAULTS=dict(reference_radius=.01),
                       GIRDER_MISALIGNMENT_ERRORS=dict(shift_x=dict(random_sigma=1e-4)))
    if shares_support:
        samples = error_installation.sample_errors(line, definitions, mapping)
        assert samples['magnets']['s']['girder'] == 'q'
        assert list(samples['girders']) == ['q']
    else:
        with pytest.raises(ValueError, match='No neighbouring quadrupole for s'):
            error_installation.sample_errors(line, definitions, mapping)


@pytest.mark.parametrize('excluded_quads', [['qd1a.0'], ['qf2a.0', 'qd1a.0']],
                         ids=['nearest-quad', 'all-quads'])
def test_excluded_quadrupoles_remain_girder_references(model_input, magnets_by_family, excluded_quads):
    line = xt.load(model_input, with_progress=False)['z_p']
    line['qd1a.0'].shift_x = 12e-6
    originals = {name: line[name].to_dict() for name in excluded_quads}
    definitions = dict(TRUNCATION=2.5, FIELD_ERROR_DEFAULTS=dict(reference_radius=.01),
                       GIRDER_MISALIGNMENT_ERRORS=dict(shift_x=dict(systematic=150e-6, random_sigma=0.)),
                       EXCLUDED_ELEMENTS=excluded_quads)
    metadata = error_installation.install_errors(line, definitions, magnets_by_family)
    line['on_error_girder'] = 1.
    assert 'qd1a.0' in metadata['girders']
    for name in excluded_quads:
        assert name not in metadata['magnets']
        np.testing.assert_equal(line[name].to_dict(), originals[name])
    for name in ('sf1a.0', 'sf2a.0', 'sd1a.0', 'sd2a.0'):
        assert metadata['magnets'][name]['girder'] == 'qd1a.0'
        assert line[name].shift_x == pytest.approx(150e-6)


def test_excluded_touching_quad_keeps_its_neighbour_independent(model_input, error_families):
    line = xt.load(model_input, with_progress=False)['z_p']
    line['qd1a.0'].length = .5
    line['qd1a.0'].shift_x = 12e-6
    line.env.new('qd1a.1', xt.Quadrupole, length=.5, k1='kqd1')
    names = list(line.element_names)
    names.insert(names.index('qd1a.0') + 1, 'qd1a.1')
    line = line.env.new_line(components=names)
    families = dict(error_families, QD1A=['qd1a.0', 'qd1a.1'])
    mapping = mapping_for(line, model_input, families=families)
    definitions = dict(TRUNCATION=2.5, FIELD_ERROR_DEFAULTS=dict(reference_radius=.01),
                       GIRDER_MISALIGNMENT_ERRORS=dict(shift_x=dict(systematic=0., random_sigma=150e-6)),
                       EXCLUDED_ELEMENTS=['qd1a.0'])
    metadata = error_installation.install_errors(line, definitions, mapping)
    line['on_error_girder'] = 1.
    assert 'qd1a.0' not in metadata['magnets']
    assert metadata['magnets']['qd1a.1']['girder'] == 'qd1a.1'
    assert metadata['magnets']['sf1a.0']['girder'] == 'qd1a.1'
    assert line['qd1a.0'].shift_x == 12e-6
    assert line['qd1a.1'].shift_x == line['sf1a.0'].shift_x
    assert line['qd1a.1'].shift_x == metadata['girders']['qd1a.1']['shift_x']['random']


def test_sliced_input_uses_the_same_parent_errors_and_mapping(model_input):
    plain = xt.load(model_input, with_progress=False)['z_p']
    sliced = xt.load(model_input, with_progress=False)['z_p']
    sliced.slice_thick_elements(slicing_strategies=[
        xt.Strategy(slicing=None),
        xt.Strategy(slicing=xt.Teapot(3), name=r'^qf2a\.0$')])
    path = model_input.parent / 'sliced.json'
    sliced.to_json(path)
    sliced = xt.load(path, with_progress=False)
    definitions = read_yaml(model_input.parent.parent / 'errors/original_errors.yaml')
    plain_mapping = mapping_for(plain, model_input)
    sliced_mapping = mapping_for(sliced, model_input)
    assert sliced_mapping == plain_mapping
    plain_samples = error_installation.sample_errors(plain, definitions, plain_mapping)
    sliced_samples = error_installation.sample_errors(sliced, definitions, sliced_mapping)
    assert sliced_samples == plain_samples
    metadata = error_installation.install_errors(sliced, definitions, sliced_mapping)
    error_installation.install_errors(plain, definitions, plain_mapping)
    assert 'qf2a.0' in metadata['magnets']
    assert all('..' not in name for name in metadata['magnets'])
    assert all('..' not in row['element_name'] for row in error_installation.get_field_error_summary(sliced))
    assert 'bpm_qf2a.0' in error_installation.get_bpm_alignment_variables(sliced)
    for fraction in (0., .3, 1.):
        sliced['on_error_field'] = plain['on_error_field'] = fraction
        parent_rows = sliced.get_table(attr=True).rows[sliced.get_table().parent_name == 'qf2a.0']
        assert sum(parent_rows.k1l) == pytest.approx(plain.get_table(attr=True)['k1l', 'qf2a.0'])
