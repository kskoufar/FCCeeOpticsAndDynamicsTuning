"""Successive error additions preserve nominal references and earlier effects."""

from copy import deepcopy

import numpy as np
import pytest
import xpart as xp
import xtrack as xt

from lattice_preparation.errors import static_error_family_switches
from lattice_preparation import errors
from lattice_preparation.circuits_and_families import main_field, remember_main_field
from error_records import mapping_for
from shared.paths import read_yaml


def add_fields(line, rules, api='common', seed=12345):
    if api == 'field_only':
        sampled = errors.sample_field_errors(line, rules, seed=seed)
    else:
        entries = [dict(elements=['m'], harmonics={rule['error_type']: {
            key: value for key, value in rule.items() if key not in ('elements', 'error_type')}})
            for rule in rules]
        sampled = errors.sample_errors(line, dict(
            truncation=3., field_error_defaults=dict(reference_radius=.01), field_errors=entries), {}, seed=seed)
    errors.install_magnet_field_errors(line, sampled)
    return sampled


def field_rule(order, skew, systematic, category='relative', reference='live'):
    return dict(elements='m', error_type=f'k{order}{"s" if skew else ""}',
                systematic=systematic, error_category=category, reference=reference, integrated=True)


@pytest.mark.parametrize('kind, order', [
    ('Multipole', 1), ('Multipole', 2), ('Multipole', 4),
    ('Quadrupole', 1), ('Sextupole', 2), ('Octupole', 3)])
@pytest.mark.parametrize('skew', [False, True])
@pytest.mark.parametrize('api', ['common', 'field_only'])
def test_later_relative_errors_use_the_clean_main_after_reload(kind, order, skew, api, tmp_path):
    magnet = (xt.Multipole(knl=[0.] * (order + 1), main_is_skew=skew)
              if kind == 'Multipole' else getattr(xt, kind)(length=1., main_is_skew=skew))
    line = xt.Line(elements={'m': magnet, 'd': xt.Drift(length=.4)})
    line['excitation'] = .3
    if kind == 'Multipole':
        getattr(line.ref['m'], 'ksl' if skew else 'knl')[order] = line.ref['excitation']
    else:
        setattr(line.ref['m'], f'k{order}{"s" if skew else ""}', line.ref['excitation'])
    column = f'k{order}{"s" if skew else ""}l'
    first = add_fields(line, [field_rule(order, skew, .01, 'absolute')], api, seed=11)
    original_samples = deepcopy(first)
    line['on_error_field'] = 1.
    original_summary = errors.get_field_error_summary(line)
    assert line.get_table(attr=True)[column, 'm'] == pytest.approx(.31)
    line['on_error_field'] = .4
    add_fields(line, [field_rule(order, skew, .1)], api, seed=22)
    assert line['on_error_field'] == .4
    assert line.get_table(attr=True)[column, 'm'] == pytest.approx(.316)
    assert first == original_samples
    assert errors.get_field_error_summary(line)[:1] == original_summary
    path = tmp_path / 'two_installations.json'
    line.to_json(path)
    line = xt.load(path, with_progress=False)
    saved = line.metadata['nominal_fields']['m']
    if kind == 'Multipole':
        assert saved['order'] == order and saved['is_skew'] == skew
        assert saved['fields_installed'] and saved['components'] and saved['initial_components']
    else:
        assert saved == {'initial_strength': .3}
    line['on_error_field'] = 1.
    assert line.get_table(attr=True)[column, 'm'] == pytest.approx(.34)
    line['excitation'] = .6
    add_fields(line, [field_rule(order, skew, .2, reference='initial')], api, seed=33)
    assert line.get_table(attr=True)[column, 'm'] == pytest.approx(.73)
    field = main_field(line, 'm', require_order=True)
    assert field['strength'] == pytest.approx(.6)
    assert field['initial_strength'] == pytest.approx(.3)
    metadata = line.metadata['tuning_errors']
    assert len(metadata['magnets']['m']['field_errors'][f'k{order}{"s" if skew else ""}']) == 3
    assert [item['seed'] for item in metadata['installations']] == [11, 22, 33]
    assert all(set(item) == {'source', 'seed', 'reference_radius_m', 'gaussian_cut'}
               for item in metadata['installations'])
    assert 'knobs' not in metadata
    assert errors.error_knob_names(line).count('on_error_field') == 1
    line['on_error_field'] = 0.
    assert line.get_table(attr=True)[column, 'm'] == pytest.approx(.6)


@pytest.mark.parametrize('api', ['common', 'field_only'])
def test_adding_errors_to_old_metadata_does_not_require_or_copy_noise_settings(api, tmp_path):
    line = xt.Line(elements={'m': xt.Quadrupole(length=1., k1=.3)})
    add_fields(line, [field_rule(1, False, .01, 'absolute')], api, seed=11)
    metadata = line.metadata['tuning_errors']
    metadata.update(metadata.pop('installations')[0])  # Earlier lines used only top-level fields.
    line.metadata['nominal_fields']['m'].update(order=1, is_skew=False, fields_installed=True)
    line['on_error_field'] = 1.
    metadata.update(slide=7, measurement_sigmas=dict(orbit_m=1e-6))
    path = tmp_path / 'legacy_error_metadata.json'
    line.to_json(path)
    line = xt.load(path, with_progress=False)
    add_fields(line, [field_rule(1, False, .1)], api, seed=22)
    metadata = line.metadata['tuning_errors']
    assert line.get_table(attr=True)['k1l', 'm'] == pytest.approx(.34)
    assert [entry['seed'] for entry in metadata['installations']] == [11, 22]
    assert not metadata.keys() & {'source', 'seed', 'reference_radius_m', 'gaussian_cut'}
    assert all(not {'slide', 'measurement_sigmas'} & record.keys()
               for record in metadata['installations'])
    # Existing saved fields are left intact; current sampling does not consume them.
    assert metadata['slide'] == 7
    assert metadata['measurement_sigmas'] == dict(orbit_m=1e-6)


def test_saved_multipole_retains_its_live_main_for_a_later_error(tmp_path):
    line = xt.Line(elements={'m': xt.Multipole(knl=[0., 0., .3], main_order=2)})
    line['excitation'] = .3
    line.ref['m'].knl[2] = line.ref['excitation']
    remember_main_field(line, 'm')
    path = tmp_path / 'multipole.json'
    line.to_json(path)
    line = xt.load(path, with_progress=False)
    add_fields(line, [field_rule(0, True, .1)])
    line['on_error_field'] = 1.
    assert line['m'].ksl[0] == pytest.approx(.03)
    line['excitation'] = .15
    assert line['m'].ksl[0] == pytest.approx(.015)


def test_two_absolute_octupole_errors_share_the_field_switch():
    line = xt.Line(elements={'m': xt.Quadrupole(length=1., k1=.3)})
    add_fields(line, [field_rule(3, False, .04, 'absolute')])
    add_fields(line, [field_rule(3, False, .06, 'absolute')], seed=22)
    for fraction in (0., .5, 1.):
        line['on_error_field'] = fraction
        assert line['m'].knl[3] == pytest.approx(fraction * .10)
        assert line['m'].k1 == .3


@pytest.mark.parametrize('kind', ['Multipole', 'Sextupole'])
@pytest.mark.parametrize('skew', [False, True])
def test_successive_field_installations_preserve_relative_and_absolute_terms(kind, skew, tmp_path):
    magnet = (xt.Multipole(knl=[0., 0., 0.], main_is_skew=skew)
              if kind == 'Multipole' else xt.Sextupole(length=1., main_is_skew=skew))
    line = xt.Line(elements={'m': magnet, 'd': xt.Drift(length=.4)})
    line['excitation'] = .3
    if kind == 'Multipole':
        getattr(line.ref['m'], 'ksl' if skew else 'knl')[2] = line.ref['excitation']
    else:
        setattr(line.ref['m'], 'k2s' if skew else 'k2', line.ref['excitation'])
    add_fields(line, [field_rule(2, skew, .01, 'absolute')])
    add_fields(line, [field_rule(2, skew, .1), field_rule(2, skew, .2, reference='initial'),
                      field_rule(4, True, .02, 'absolute'),
                      field_rule(0, False, .02)])
    path = tmp_path / 'successive_fields.json'
    line.to_json(path)
    line = xt.load(path, with_progress=False)
    for strength in (0., .15, .3):
        line['excitation'] = strength
        for fraction in (0., .4, 1.):
            line['on_error_field'] = fraction
            table = line.get_table(attr=True)
            expected = strength + fraction * (.01 + .1 * strength + .2 * .3)
            assert table[f'k2{"s" if skew else ""}l', 'm'] == pytest.approx(expected)
            assert table['k4sl', 'm'] == pytest.approx(fraction * .02)
            assert table['k0l', 'm'] == pytest.approx(fraction * .02 * strength)


@pytest.mark.parametrize('skew', [False, True])
def test_input_quality_is_preserved_without_entering_later_main_references(skew):
    line = xt.Line(elements={'m': xt.Multipole(knl=[0., 0.], main_order=1, main_is_skew=skew)})
    line['excitation'] = .3
    getattr(line.ref['m'], 'ksl' if skew else 'knl')[1] = line.ref['excitation']
    line.extend_knl_rel_ksl_rel(order=2)
    getattr(line.ref['m'], 'ksl_rel' if skew else 'knl_rel')[1] = .1
    add_fields(line, [field_rule(1, skew, .01, 'absolute')])
    add_fields(line, [field_rule(1, skew, .1)])
    line['on_error_field'] = 1.
    column = 'k1sl' if skew else 'k1l'
    assert line.get_table(attr=True)[column, 'm'] == pytest.approx(.37)
    line['excitation'] = .6
    assert line.get_table(attr=True)[column, 'm'] == pytest.approx(.73)
    line['on_error_field'] = 0.
    assert line.get_table(attr=True)[column, 'm'] == pytest.approx(.66)


def mechanical_recipe(**sources):
    return dict(truncation=3., **sources)


def test_standalone_installers_share_one_sample_record_per_recipe():
    line = xt.Line(elements={'q': xt.Quadrupole(length=1., k1=.3)})
    recipe = mechanical_recipe(
        magnet_misalignment_errors=[dict(elements=['q'], axes=dict(shift_x=dict(systematic=20e-6)))],
        field_errors=[dict(elements=['q'], error_category='absolute', harmonics=dict(k1=dict(systematic=.04)))])

    for batch in (1, 2):
        samples = errors.sample_errors(line, recipe, {}, seed=11)
        errors.install_magnet_misalignment_errors(line, samples)
        errors.install_magnet_field_errors(line, samples)
        assert line['on_error_alignment'] == (0. if batch == 1 else .5)
        assert line['on_error_field'] == (0. if batch == 1 else .25)
        line['on_error_alignment'] = .5
        line['on_error_field'] = .25
        assert line['q'].shift_x == pytest.approx(batch * 10e-6)
        assert line.get_table(attr=True)['k1l', 'q'] == pytest.approx(.3 + batch * .01)
        metadata = line.metadata['tuning_errors']
        assert [entry['seed'] for entry in metadata['installations']] == [11] * batch
        assert len(metadata['magnets']['q']['field_errors']['k1']) == batch
        assert metadata['magnets']['q']['alignment']['shift_x']['systematic'] == pytest.approx(batch * 20e-6)


def test_adding_offsets_after_reloading_a_compact_alignment(tmp_path):
    line = xt.Line(elements={'q': xt.Quadrupole(length=1.)})
    mapping = {'Q': [dict(category='arc_quadrupole', elements=['q'])]}
    recipe = mechanical_recipe(magnet_misalignment_errors=[dict(
        name='arc_quadrupole', elements=['q'], axes=dict(shift_x=dict(random_sigma=20e-6)))])
    errors.install_errors(line, recipe, mapping, seed=11)
    path = tmp_path / 'line.json.gz'
    line.to_json(path)
    line = xt.load(path)
    initial = line.metadata['tuning_errors']['magnets']['q']['alignment']
    assert initial['prescription_index'] == 0
    assert set(initial['random']) == {'shift_x'}
    draw = initial['random']['shift_x']
    for seed, offset in [(12, 0.), (13, 4e-6)]:
        recipe['magnet_misalignment_errors'][0]['axes']['shift_x'] = dict(systematic=offset)
        errors.install_errors(line, recipe, mapping, seed=seed)
    rows = errors.get_misalignment_error_summary(line)
    assert [row['random'] for row in rows] == [draw, 0., 0.]
    assert [row.get('seed') for row in rows] == [None, 12, 13]
    assert [row['systematic'] for row in rows] == [0., 0., 4e-6]
    assert all(row['name'] == 'arc_quadrupole' for row in rows)
    axis = line.metadata['tuning_errors']['magnets']['q']['alignment']['shift_x']
    assert axis['systematic'] == 4e-6
    assert 'systematic' not in axis['contributions'][1]
    line['on_error_alignment'] = 1.
    assert line['q'].shift_x == pytest.approx(draw + 4e-6)


def test_separate_alignment_prescriptions_keep_their_own_indices():
    line = xt.Line(elements={'q': xt.Quadrupole(length=1.)})
    mapping = {'Q': [dict(category='arc_quadrupole', elements=['q'])]}
    recipe = mechanical_recipe(magnet_misalignment_errors=[
        dict(name='arc_quadrupole', elements=['q'], axes={axis: dict(random_sigma=20e-6)})
        for axis in ('shift_x', 'shift_y')])
    samples = errors.sample_errors(line, recipe, mapping)
    errors.install_magnet_misalignment_errors(line, samples)
    magnet = line.metadata['tuning_errors']['magnets']['q']
    assert magnet['alignment']['shift_x']['definition'] == 0
    assert magnet['alignment']['shift_y']['definition'] == 1
    assert errors.expanded_alignment(magnet) == samples['magnets']['q']['alignment']


def test_repeated_alignment_reports_preserve_each_draw_and_its_origin(tmp_path):
    line = xt.Line(elements={'q': xt.Quadrupole(length=1., k1=.3)})
    recipe = mechanical_recipe(magnet_misalignment_errors=[
        dict(name=name, elements=['q'], axes=dict(shift_x=dict(random_sigma=20e-6)))
        for name in ('assembly', 'survey')])
    errors.install_errors(line, recipe, {}, seed=11)
    original = errors.get_misalignment_error_summary(line)
    assert [row['name'] for row in original] == ['assembly', 'survey']
    path = tmp_path / 'line.json.gz'
    line.to_json(path)
    line = xt.load(path)
    errors.install_errors(line, recipe, {}, seed=22)
    rows = errors.get_misalignment_error_summary(line)
    assert rows[:2] == original
    assert [row['seed'] for row in rows[2:]] == [22, 22]
    assert len({row['random'] for row in rows}) == 4
    line['on_error_alignment'] = 1.
    assert line['q'].shift_x == pytest.approx(sum(row['random'] for row in rows))


@pytest.mark.parametrize('cut', [0., -1., float('nan')])
def test_invalid_recipe_truncation_stops_before_drawing(cut, monkeypatch):
    line = xt.Line(elements={'q': xt.Quadrupole(length=1., k1=.3)})
    recipe = mechanical_recipe(magnet_misalignment_errors=[
        dict(elements=['q'], axes=dict(shift_x=dict(random_sigma=50e-6)))])
    recipe['truncation'] = cut
    monkeypatch.setattr(errors, 'truncated_normal', lambda *_: pytest.fail('Unexpected random draw'))
    with pytest.raises(ValueError, match='truncation'):
        errors.install_errors(line, recipe, {})
    assert line['q'].shift_x == 0. and 'tuning_errors' not in line.metadata


@pytest.mark.parametrize('source', ['magnet', 'girder'])
def test_mechanical_alignment_rejects_field_strength_before_installation(source):
    line = xt.Line(elements={'q': xt.Quadrupole(length=1., k1=.3)})
    mapping = {'Q': [dict(circuit='c', region='ARC12', category='arc_quadrupole', elements=['q'])]}
    axes = dict(shift_x=dict(systematic=50e-6), k1=dict(systematic=10.))
    if source == 'magnet':
        recipe = mechanical_recipe(magnet_misalignment_errors=[dict(elements=['q'], axes=axes)])
    else:
        recipe = mechanical_recipe(girder_misalignment_errors=axes)
    with pytest.raises(ValueError, match='k1'):
        errors.install_errors(line, recipe, mapping)
    assert line['q'].shift_x == 0.
    assert line['q'].k1 == .3
    assert 'tuning_errors' not in line.metadata


@pytest.mark.parametrize('section, layout', [
    ('magnet_misalignment_errors', 'entries'),
    ('girder_misalignment_errors', 'axes'),
    ('magnetic_centre_errors', 'entries'),
    ('magnetic_centre_errors', 'categories'),
    ('bpm_readout_errors', 'entries'),
    ('bpm_readout_errors', 'axes'),
    ('magnet_misalignment_errors', 'unmatched'),
])
@pytest.mark.parametrize('key, value', [('random_sigm', 50e-6), ('random_sigma', -50e-6)])
def test_invalid_alignment_statistic_stops_before_drawing(section, layout, key, value, monkeypatch):
    line = xt.Line(elements={'q': xt.Quadrupole(length=1., k1=.3), 'bpm_q': xt.Marker()})
    mapping = {'Q': [dict(circuit='c', region='ARC12', category='arc_quadrupole', elements=['q'])]}
    axes = dict(shift_y=dict(random_sigma=1e-6), shift_x={key: value})
    if layout == 'axes':
        definition = axes
    elif layout == 'categories':
        definition = {'arc_quadrupole': axes}
    elif layout == 'unmatched':
        definition = [dict(magnet_categories=['straight_quadrupole'], axes=axes)]
    else:
        definition = [dict(elements=['q'], axes=axes)]
    monkeypatch.setattr(errors, 'truncated_normal', lambda *_: pytest.fail('Unexpected random draw'))
    with pytest.raises(ValueError, match=rf'\b{key}\b') as caught:
        errors.install_errors(line, mechanical_recipe(**{section: definition}), mapping)
    assert section in str(caught.value) and 'shift_x' in str(caught.value)
    assert line['q'].shift_y == 0. and 'tuning_errors' not in line.metadata


@pytest.mark.parametrize('source', ['misalignment', 'magnetic_centre', 'girder_misalignment', 'bpm_readout'])
@pytest.mark.parametrize('key, value', [('systematicc', 20e-6), ('random_sigma', np.inf)])
def test_invalid_alignment_override_identifies_the_setting(source, key, value, monkeypatch):
    line = xt.Line(elements={'q': xt.Quadrupole(length=1., k1=.3), 'bpm_q': xt.Marker()})
    mapping = {'Q': [dict(circuit='c', region='ARC12', category='arc_quadrupole', elements=['q'])]}
    axes = dict(shift_x=dict(systematic=5e-6))
    entry = dict(elements=['q'], axes=axes)
    target = 'bpm_q' if source == 'bpm_readout' else 'q'
    patch = {key: value}
    if source == 'misalignment':
        patch = [{}, patch]  # Override only the second mechanical contribution.
    recipe = mechanical_recipe(
        magnet_misalignment_errors=[entry, entry], magnetic_centre_errors=[entry],
        bpm_readout_errors=[entry], girder_misalignment_errors=axes,
        element_error_overrides={target: {source: {'shift_x': patch}}})
    monkeypatch.setattr(errors, 'truncated_normal', lambda *_: pytest.fail('Unexpected random draw'))
    with pytest.raises(ValueError, match=key) as caught:
        errors.install_errors(line, recipe, mapping)
    message = str(caught.value)
    assert 'element_error_overrides' in message and source in message and 'shift_x' in message
    assert line['q'].shift_x == 0. and 'tuning_errors' not in line.metadata


@pytest.mark.parametrize('width', [{}, {'random_sigma': 0}])
def test_zero_or_omitted_alignment_width_keeps_the_fixed_shift(width):
    line = xt.Line(elements={'q': xt.Quadrupole(length=1., k1=.3)})
    axes = dict(shift_x=dict(random_sigma=50e-6), shift_y=dict(systematic=-20e-6, **width))
    recipe = mechanical_recipe(magnet_misalignment_errors=[dict(elements=['q'], axes=axes)])
    sample = errors.sample_errors(line, recipe, {}, seed=12345)['magnets']['q']['alignment']
    assert sample['shift_x']['systematic'] == 0. and sample['shift_x']['random'] != 0.
    assert sample['shift_y'] == dict(systematic=-20e-6, random=0., definition=0, name=None)


@pytest.mark.parametrize('units, shift_factor, roll_factor', [
    (dict(shift=2.5e-6, roll=4e-3), 2.5e-6, 4e-3),
    (dict(shift=2), 2, 1),
    (dict(roll=1e-310), 1, 1e-310),
    (dict(shift='um', roll='urad'), 1e-6, 1e-6),
    (dict(shift='m', roll='rad'), 1, 1),
])
def test_alignment_units_apply_to_all_sources_and_element_overrides(units, shift_factor, roll_factor):
    line = xt.Line(elements={'q': xt.Quadrupole(length=1., k1=.3), 'bpm_q': xt.Marker()})
    mapping = {'Q': [dict(circuit='c', region='ARC12', category='arc_quadrupole', elements=['q'])]}

    def recipe(shift, roll):
        return mechanical_recipe(
            magnet_misalignment_errors=[dict(elements=['q'], axes=dict(
                shift_s=dict(random_sigma=64 * shift), rot_s_rad=dict(systematic=32 * roll)))],
            girder_misalignment_errors=dict(shift_x=dict(systematic=32 * shift, random_sigma=8 * shift)),
            magnetic_centre_errors=[dict(elements=['q'], axes=dict(
                shift_y=dict(systematic=-16 * shift, random_sigma=4 * shift)))],
            bpm_readout_errors=[dict(elements=['q'], axes=dict(
                rot_s_rad=dict(systematic=32 * roll, random_sigma=8 * roll)))],
            field_errors=[dict(elements=['q'], harmonics=dict(
                b3=dict(systematic=3., random_sigma=2., reference_radius=.01)))],
            element_error_overrides={
                'q': dict(misalignment=dict(shift_s=[dict(systematic=8 * shift)]),
                          magnetic_centre=dict(shift_y=dict(random_sigma=16 * shift)),
                          girder_misalignment=dict(shift_x=dict(random_sigma=4 * shift)),
                          field=dict(b3=dict(systematic=1.))),
                'bpm_q': dict(bpm_readout=dict(rot_s_rad=dict(random_sigma=16 * roll)))})

    si = recipe(shift_factor, roll_factor)
    converted = recipe(1, 1)
    converted['alignment_units'] = units
    before = deepcopy(converted)
    expected = errors.sample_errors(line, si, mapping, seed=2026)
    assert errors.sample_errors(line, converted, mapping, seed=2026) == expected
    assert converted == before


@pytest.mark.parametrize('key, value', [
    ('shift', 'urad'), ('roll', 'um'), ('shift', True), ('roll', 0),
    ('shift', -1e-6), ('roll', float('nan')), ('shift', float('inf')),
])
def test_invalid_alignment_unit_identifies_the_setting(key, value):
    line = xt.Line(elements={'q': xt.Quadrupole(length=1., k1=.3)})
    definition = mechanical_recipe(alignment_units={key: value}, magnet_misalignment_errors=[
        dict(elements=['q'], axes=dict(shift_x=dict(systematic=5), rot_s_rad=dict(systematic=3)))])
    with pytest.raises(ValueError, match=key):
        errors.sample_errors(line, definition, {})


@pytest.mark.parametrize('girder_first', [False, True])
def test_later_support_and_bpm_errors_keep_parent_motion_once(girder_first, tmp_path):
    line = xt.Line(elements={'q': xt.Quadrupole(length=1., k1=.3, shift_x=.0002, rot_s_rad=.0005),
                             'bpm_q': xt.Marker(), 's': xt.Sextupole(length=.2, k2=.4)})
    mapping = {family: [dict(circuit=None, region=None, category=category, elements=[name])]
               for family, category, name in [('Q', 'arc_quadrupole', 'q'), ('S', 'arc_sextupole', 's')]}
    support = dict(girder_misalignment_errors=dict(
        shift_x=dict(systematic=.0002), rot_s_rad=dict(systematic=.0006)),
        magnet_misalignment_errors=[dict(elements=['q'], axes=dict(
            shift_x=dict(systematic=.0001), rot_s_rad=dict(systematic=.0004)))])
    first = mechanical_recipe(bpm_readout_errors=dict(
        shift_x=dict(systematic=.00001), rot_s_rad=dict(systematic=.00002)))
    if girder_first:
        first.update(support)
    errors.install_errors(line, first, mapping, seed=11)
    for switch in (*static_error_family_switches, 'on_error_girder'):
        line[switch] = 1.
    if not girder_first:
        errors.install_errors(line, mechanical_recipe(**support), mapping, seed=22)
    assert errors.get_bpm_alignment(line)['bpm_q']['shift_x'] == pytest.approx(.000510)
    assert errors.get_bpm_alignment(line)['bpm_q']['rot_s_rad'] == pytest.approx(.000620)
    extra = mechanical_recipe(
        girder_misalignment_errors=dict(shift_x=dict(systematic=.00006), rot_s_rad=dict(systematic=.00008)),
        magnet_misalignment_errors=[dict(elements=['q'], axes=dict(
            shift_x=dict(systematic=.00005), rot_s_rad=dict(systematic=.00004)))],
        bpm_readout_errors=dict(shift_x=dict(systematic=.000007), rot_s_rad=dict(systematic=.000009)))
    samples = deepcopy(line.metadata['tuning_errors']['bpm_samples'])
    errors.install_errors(line, extra, mapping, seed=33)
    assert line['q'].rot_s_rad == .0005  # Design tilt of the input quadrupole.
    assert line['q'].rot_s_rad_no_frame == pytest.approx(.0006 + .0004 + .00008 + .00004)
    assert line['q'].shift_x == pytest.approx(.000610)
    assert line['s'].shift_x == pytest.approx(.000260)
    assert errors.get_bpm_alignment(line)['bpm_q']['shift_x'] == pytest.approx(.000627)
    assert errors.get_bpm_alignment(line)['bpm_q']['rot_s_rad'] == pytest.approx(.000709)
    assert line.metadata['tuning_errors']['bpm_samples']['bpm_q']['shift_x']['contributions'][0]['systematic'] == samples['bpm_q']['shift_x']['systematic']
    errors.install_errors(line, mechanical_recipe(girder_misalignment_errors=dict(
        shift_x=dict(systematic=.0001), rot_s_rad=dict(systematic=.0002))), mapping, seed=44)
    assert errors.get_bpm_alignment(line)['bpm_q']['shift_x'] == pytest.approx(.000727)
    assert errors.get_bpm_alignment(line)['bpm_q']['rot_s_rad'] == pytest.approx(.000909)
    errors.install_errors(line, mechanical_recipe(
        magnetic_centre_errors=dict(arc_quadrupole=dict(shift_y=dict(systematic=.000003))),
        bpm_readout_errors=dict(shift_y=dict(systematic=.000005))), mapping, seed=55)
    assert errors.get_bpm_alignment(line)['bpm_q']['shift_y'] == pytest.approx(.000008)
    path = tmp_path / 'mechanical_additions.json'
    line.to_json(path)
    line = xt.load(path, with_progress=False)
    assert errors.get_bpm_alignment(line)['bpm_q']['rot_s_rad'] == pytest.approx(.000909)
    for switch in (*static_error_family_switches, 'on_error_girder'):
        line[switch] = 0.
    assert errors.get_bpm_alignment(line)['bpm_q']['shift_x'] == pytest.approx(.0002)
    assert errors.get_bpm_alignment(line)['bpm_q']['rot_s_rad'] == 0.


@pytest.mark.parametrize('mode', ['thin', 'thick'])
def test_added_parent_errors_track_like_the_known_sum_after_slicing(mode, tmp_path):
    line = xt.Line(elements={'m': xt.Multipole(length=1., isthick=True,
                    knl=[0., .3], main_order=1), 'd': xt.Drift(length=.4)})
    line.particle_ref = xp.Particles(p0c=45.6e9, mass0=xp.ELECTRON_MASS_EV, q0=1.)
    reference = line.copy()
    reference['m'].knl[1] = .34
    reference.extend_knl_ksl(order=2)
    reference['m'].ksl[2] = .002
    reference['m'].shift_x = .00001
    for model in (line, reference):
        model.slice_thick_elements(slicing_strategies=[xt.Strategy(slicing=xt.Teapot(3, mode=mode))])
    first = field_rule(1, False, .01, 'absolute')
    first['elements'] = ['m..0', 'm..1'] if mode == 'thin' else 'm'
    add_fields(line, [first], 'field_only')
    path = tmp_path / 'first.json'
    line.to_json(path)
    line = xt.load(path, with_progress=False)
    add_fields(line, [field_rule(1, False, .1), field_rule(2, True, .002, 'absolute')], 'field_only')
    errors.install_errors(line, mechanical_recipe(magnet_misalignment_errors=[dict(
        elements=['m'], axes=dict(shift_x=dict(systematic=.00001)))]), {})
    line['on_error_field'] = line['on_error_alignment'] = 1.
    first_particle = reference.build_particles(x=[.001, -.002], y=[-.001, .003])
    second_particle = first_particle.copy()
    reference.track(first_particle)
    line.track(second_particle)
    for coordinate in ('x', 'px', 'y', 'py', 'zeta', 'delta'):
        np.testing.assert_allclose(getattr(first_particle, coordinate), getattr(second_particle, coordinate),
                                   rtol=2e-13, atol=1e-15)


def test_missing_nominal_reference_in_an_old_file_preserves_existing_records():
    line = xt.Line(elements={'m': xt.Multipole(knl=[0., .3], main_order=1)})
    add_fields(line, [field_rule(1, False, .01, 'absolute')])
    del line.metadata['nominal_fields']
    before = deepcopy(line.to_dict())
    with pytest.raises(ValueError, match='No saved nominal field'):
        add_fields(line, [field_rule(1, False, .1)])
    np.testing.assert_equal(line.to_dict(), before)


@pytest.mark.parametrize('mixed', [False, True])
def test_later_model_information_uses_original_components_not_added_errors(mixed):
    line = xt.Line(elements={'m': xt.Multipole(knl=[.01, .3] if mixed else [0., 0.])})
    add_fields(line, [field_rule(1, True, .01, 'absolute')])
    first = errors.get_field_error_summary(line)
    line.metadata['magnet_definitions'] = {'m': dict(main_order=1)}
    add_fields(line, [field_rule(1, False, .1)])
    assert errors.get_field_error_summary(line)[:1] == first
    line['on_error_field'] = 1.
    field = main_field(line, 'm', require_order=True)
    assert not field['is_skew']
    assert field['strength'] == (.3 if mixed else 0.)
    assert line.get_table(attr=True)['k1l', 'm'] == pytest.approx(.33 if mixed else 0.)
    assert line.get_table(attr=True)['k1sl', 'm'] == pytest.approx(.01)


def test_later_category_selection_preserves_the_earlier_control_scope():
    line = xt.Line(elements={'m': xt.Quadrupole(length=1., k1=.3)})
    definition = mechanical_recipe(magnet_misalignment_errors=[dict(
        elements=['m'], axes=dict(shift_x=dict(systematic=.0001)))])
    errors.install_errors(line, definition, {})
    line['on_error_alignment'] = 1.
    definition['magnet_misalignment_errors'][0]['axes']['shift_x']['systematic'] = .00002
    mapping = {'Q': [dict(circuit=None, region=None, category='arc_quadrupole', elements=['m'])]}
    errors.install_errors(line, definition, mapping)
    assert line['m'].shift_x == pytest.approx(.00012)
    line['on_error_selected_shift_x'] = 0.
    assert line['m'].shift_x == pytest.approx(.00002)
    assert errors.get_misalignment_error_summary(line)[-1]['category'] == 'arc_quadrupole'


def test_adding_misalignment_preserves_a_partial_field_setting():
    line = xt.Line(elements={'m': xt.Quadrupole(length=1., k1=.3)})
    add_fields(line, [field_rule(1, False, .04, 'absolute')])
    assert 'on_errors' not in line.vars
    assert line.get_table(attr=True)['k1l', 'm'] == pytest.approx(.3)

    line['on_error_field'] = .25
    recipe = mechanical_recipe(magnet_misalignment_errors=[dict(
        elements=['m'], axes=dict(shift_x=dict(systematic=20e-6)))])
    errors.install_errors(line, recipe, {})
    assert line['on_error_field'] == .25
    assert line['on_error_alignment'] == line['on_error_bpm'] == 0.
    assert 'on_error_girder' not in line.vars
    assert line.get_table(attr=True)['k1l', 'm'] == pytest.approx(.31)
    assert line['m'].shift_x == 0.

    line['on_error_alignment'] = 1.
    line['on_error_field'] = 0.
    assert line['m'].shift_x == pytest.approx(20e-6)
    assert line.get_table(attr=True)['k1l', 'm'] == pytest.approx(.3)


def test_overlapping_field_definitions_add_with_independent_conventions(model_input, magnets_by_family):
    line = xt.load(model_input, with_progress=False)['z_p']
    definitions = read_yaml(model_input.parent.parent / 'errors/original_errors.yaml')
    definitions['field_errors'].append(dict(
        families=['QF2A'], error_category='relative', units='native', reference='live',
        harmonics=dict(k2=dict(systematic=.01, random_sigma=0.)), name='relative_extra'))
    definitions['field_errors'].append(dict(
        magnet_categories=['arc_quadrupole'], family_pattern='^QF.*$',
        error_category='absolute', units='native',
        switch='on_error_absolute_extra',
        harmonics=dict(k2=dict(systematic=.003, random_sigma=0.)), name='absolute_extra'))
    errors.install_errors(line, definitions, magnets_by_family)
    line['on_error_field'] = 1.
    assert line.get_table(attr=True)['k2l', 'qf2a.0'] == pytest.approx(.005)
    assert line.get_table(attr=True)['k2l', 'qd1a.0'] == 0.
    line['on_error_absolute_extra'] = 0.
    assert line.get_table(attr=True)['k2l', 'qf2a.0'] == pytest.approx(.002)


def test_individual_field_addition_targets_one_independent_magnet(model_input, error_families):
    line = xt.load(model_input, with_progress=False)['z_p']
    line['qf2a.0'].length = .5
    line.env.new('qf2a.1', xt.Quadrupole, length=.5, k1='kqf2')
    names = list(line.element_names)
    names.insert(names.index('qf2a.0') + 1, 'qf2a.1')
    line = line.env.new_line(components=names)
    families = dict(error_families, QF2A=['qf2a.0', 'qf2a.1'])
    mapping = mapping_for(line, model_input, families=families)
    definitions = read_yaml(model_input.parent.parent / 'errors/original_errors.yaml')
    for index in (0, 1):
        definitions['field_errors'].append(dict(
            elements=[f'qf2a.{index}'], error_category='absolute', units='native',
            harmonics=dict(k2=dict(systematic=.001 * index, random_sigma=.002)), name=f'piece_{index}'))
    sampled = errors.sample_errors(line, definitions, mapping)
    pieces = sampled['magnets']
    assert pieces['qf2a.0']['field_errors']['b2'] != pieces['qf2a.1']['field_errors']['b2']
    first = pieces['qf2a.0']['field_errors']['k2'][0]
    second = pieces['qf2a.1']['field_errors']['k2'][0]
    assert first['name'] == 'piece_0' and second['name'] == 'piece_1'
    assert first['random'] != second['random']
    errors.install_magnet_field_errors(line, sampled)
    line['on_error_field'] = 1.
    assert line.get_table(attr=True)['k2l', 'qf2a.0'] == pytest.approx(.5 * first['random'])
    assert line.get_table(attr=True)['k2l', 'qf2a.1'] == pytest.approx(.5 * (.001 + second['random']))


def test_extra_misalignment_is_another_main_list_entry(model_input, magnets_by_family):
    line = xt.load(model_input, with_progress=False)['z_p']
    definitions = read_yaml(model_input.parent.parent / 'errors/original_errors.yaml')
    definitions['magnet_misalignment_errors'].append(dict(
        name='individual_offset', elements=['qf2a.0'],
        axes=dict(shift_x=dict(systematic=20e-6, random_sigma=0.),
                  shift_y=dict(systematic=0., random_sigma=5e-6))))
    sampled = errors.sample_errors(line, definitions, magnets_by_family)
    assert sampled == errors.sample_errors(line, definitions, magnets_by_family)
    assert 'additional_misalignments' not in sampled
    errors.install_errors(line, definitions, magnets_by_family)
    misalignments = errors.get_misalignment_error_summary(line)
    line['on_error_alignment'] = 1.
    line['on_error_girder'] = line['on_error_field'] = 0.
    for axis in ('shift_x', 'shift_y'):
        rows = [row for row in misalignments
                if row['element_name'] == 'qf2a.0' and row['axis'] == axis]
        assert len(rows) == 2
        assert getattr(line['qf2a.0'], axis) == pytest.approx(
            sum(row['systematic'] + row['random'] for row in rows))
    before_quad = line['qf2a.0'].shift_x
    before_bpm = errors.get_bpm_alignment(line)['bpm_qf2a.0']['shift_x']
    line['on_error_alignment_systematic'] = 0.
    assert before_quad - line['qf2a.0'].shift_x == pytest.approx(20e-6)
    assert before_bpm - errors.get_bpm_alignment(line)['bpm_qf2a.0']['shift_x'] == pytest.approx(20e-6)
    line['on_error_alignment_random'] = 0.
    assert line['qf2a.0'].shift_x == 0. and line['qf2a.0'].shift_y == 0.


def test_overlapping_list_entries_add_with_independent_draws(model_input, error_families):
    line = xt.load(model_input, with_progress=False)['z_p']
    families = deepcopy(error_families)
    families['QF2A'] += families.pop('QD1A')
    mapping = mapping_for(line, model_input, families=families)
    definitions = read_yaml(model_input.parent.parent / 'errors/original_errors.yaml')
    for index in (1, 2):
        definitions['magnet_misalignment_errors'].append(dict(
            name='same label', families=['QF2A'],
            axes=dict(shift_x=dict(systematic=index * 1e-6, random_sigma=index * 2e-6))))
        definitions['field_errors'].append(dict(
            name='same label', families=['QF2A'], error_category='absolute',
            units='native', integrated=True,
            harmonics=dict(k2=dict(systematic=index * .001, random_sigma=index * .002))))
    errors.install_errors(line, definitions, mapping)
    misalignments = errors.get_misalignment_error_summary(line)
    fields = errors.get_field_error_summary(line)
    line['on_error_alignment'] = 1.
    random_values = {}
    for name in ('qf2a.0', 'qd1a.0'):
        alignment_rows = [row for row in misalignments
                          if row['element_name'] == name and row['axis'] == 'shift_x']
        field_rows = [row for row in fields
                      if row['element_name'] == name and row['error_type'] == 'k2']
        assert len(alignment_rows) == 3 and len(field_rows) == 2
        assert len({row['definition'] for row in field_rows}) == 2
        random_values[name] = [row['random'] for row in field_rows]
        assert random_values[name][0] / .002 != random_values[name][1] / .004
        line['on_error_field'] = line['on_error_girder'] = 0.
        assert line[name].shift_x == pytest.approx(sum(row['systematic'] + row['random'] for row in alignment_rows))
        line['on_error_field'] = 1.
        assert line.get_table(attr=True)['k2l', name] == pytest.approx(sum(row['systematic_integrated'] + row['random_integrated'] for row in field_rows))
    assert random_values['qf2a.0'] != random_values['qd1a.0']
