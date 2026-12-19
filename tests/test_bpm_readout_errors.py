"""Selected BPM prescriptions preserve residual offsets and live parent motion."""

from copy import deepcopy
from pathlib import Path

import numpy as np
import pytest
import xtrack as xt

from lattice_preparation.errors import static_error_family_switches
from lattice_preparation import errors
from shared.paths import read_yaml


def make_model(use_model_recipe=False):
    line = xt.Line(elements={})
    mapping = {}
    categories = [('arc', 'arc_quadrupole', 'ARC12'),
                  ('ds', 'arc_quadrupole', 'DS1R'),
                  ('fd', 'ip_to_fd_quadrupole', 'INS1'),
                  ('ir', 'fd_to_cs_quadrupole', 'INS1'),
                  ('outer', 'cs_to_ds_quadrupole', 'INS1'),
                  ('straight', 'straight_quadrupole', 'INS2')]
    for name, category, region in categories:
        line.append(name, xt.Quadrupole(length=1., k1=.3))
        line.append('bpm_' + name, xt.Marker())
        mapping[name.upper()] = [dict(circuit='c_' + name, region=region,
                                     category=category, elements=[name])]
    # An unselected BPM need not have a classified parent or a valid recipe.
    line.append('bpm_unselected', xt.Marker())
    definitions = dict(truncation=2.5, field_error_defaults=dict(reference_radius=.01))
    if use_model_recipe:
        path = Path(__file__).resolve().parents[1] / (
            'model_definitions/LCC_108.4.0/z/errors/fccee_z_errors.yaml')
        recipe = read_yaml(path)
        definitions['bpm_readout_errors'] = recipe['bpm_readout_errors']
    return line, mapping, definitions


def test_model_widths_follow_parent_categories_and_preserve_draws():
    line, mapping, definitions = make_model(use_model_recipe=True)
    baseline = dict(truncation=2.5, field_error_defaults=dict(reference_radius=.01),
                    excluded_elements=['bpm_unselected'])
    baseline['bpm_readout_errors'] = dict(
        shift_x=dict(systematic=0., random_sigma=10e-6),
        shift_y=dict(systematic=0., random_sigma=10e-6),
        rot_s_rad=dict(systematic=0., random_sigma=.001))
    old = errors.sample_errors(line, baseline, mapping, seed=52)
    before = deepcopy(line.to_dict())
    unchanged = deepcopy(definitions)
    actual = errors.sample_errors(line, definitions, mapping, seed=52)
    assert actual == errors.sample_errors(line, definitions, mapping, seed=52)
    assert definitions == unchanged
    np.testing.assert_equal(line.to_dict(), before)
    assert actual['magnets'] == old['magnets']
    assert len(actual['bpm_samples']) == 6
    assert 'bpm_unselected' not in actual['bpm_samples']
    for name, offsets in actual['bpm_samples'].items():
        x_factor = 4. if name in ('bpm_arc', 'bpm_ds') else 2.
        for axis, factor in [('shift_x', x_factor), ('shift_y', 2.), ('rot_s_rad', .5)]:
            assert offsets[axis]['random'] == pytest.approx(factor * old['bpm_samples'][name][axis]['random'])
            assert offsets[axis]['systematic'] == 0.
            assert len(offsets[axis]['contributions']) == 1
            assert offsets[axis]['contributions'][0]['element_name'] == name
    # Catalogue region names do not override the already-derived physical category.
    mapping['DS'][0]['region'] = 'INS3'
    mapping['STRAIGHT'][0]['region'] = 'ARC12'
    assert errors.sample_errors(line, definitions, mapping, seed=52) == actual
    errors.install_bpm_readout_errors(line, actual)
    stored = line.metadata['tuning_errors']['bpm_samples']
    for name, offsets in actual['bpm_samples'].items():
        index = 0 if name in ('bpm_arc', 'bpm_ds') else 1
        assert stored[name] == dict(prescription_index=index,
                                    prescription_name=definitions['bpm_readout_errors'][index]['name'],
                                    random={axis: term['random'] for axis, term in offsets.items()})
        for axis, term in errors.expanded_bpm_sample(stored[name]).items():
            assert dict(term, element_name=name, axis=axis) == offsets[axis]['contributions'][0]


@pytest.mark.parametrize('selection', [dict(elements=['bpm_ds']), dict(elements=['ds']),
                                      dict(families=['DS']), dict(circuits=['c_ds'])])
def test_select_one_bpm_by_its_name_or_parent_membership(selection):
    line, mapping, definitions = make_model()
    definitions['bpm_readout_errors'] = [dict(selection, axes=dict(shift_x=dict(systematic=3e-6)))]
    metadata = errors.install_errors(line, definitions, mapping)
    line['on_error_bpm'] = 1.
    assert set(metadata['magnets']) == {'ds'}
    assert set(metadata['bpm_samples']) == {'bpm_ds'}
    assert errors.get_bpm_alignment(line) == {'bpm_ds': {'shift_x': 3e-6}}


@pytest.mark.parametrize('excluded', ['ds', 'bpm_ds'])
def test_selected_bpm_exclusions_honor_parent_and_bpm_names(excluded):
    line, mapping, definitions = make_model(use_model_recipe=True)
    definitions['excluded_elements'] = [excluded]
    samples = errors.sample_errors(line, definitions, mapping)
    assert 'bpm_ds' not in samples['bpm_samples']
    assert 'ds' not in samples['magnets']
    assert len(samples['bpm_samples']) == 5


def test_overlapping_bpm_contributions_and_partial_overrides_add():
    line, mapping, definitions = make_model()
    definitions['bpm_readout_errors'] = [
        dict(elements=['arc'], axes=dict(shift_x=dict(systematic=2e-6, random_sigma=10e-6))),
        dict(name='extra', elements=['bpm_arc'], axes=dict(shift_x=dict(systematic=3e-6, random_sigma=20e-6)))]
    definitions['element_error_overrides'] = {
        'bpm_arc': dict(bpm_readout=dict(shift_x=[{}, dict(systematic=5e-6)]))}
    samples = errors.sample_errors(line, definitions, mapping, seed=11)
    values = samples['bpm_samples']['bpm_arc']['shift_x']
    first, second = values['contributions']
    assert values['systematic'] == pytest.approx(7e-6)
    assert values['random'] == first['random'] + second['random']
    assert first['random'] / 10e-6 != second['random'] / 20e-6
    assert first['name'] is None and second['name'] == 'extra'
    assert [first['definition'], second['definition']] == [0, 1]
    assert first['systematic'] == 2e-6 and second['systematic'] == 5e-6
    errors.install_bpm_readout_errors(line, samples)
    stored = line.metadata['tuning_errors']['bpm_samples']['bpm_arc']['shift_x']
    assert stored['systematic'] == values['systematic'] and stored['random'] == values['random']
    assert [term['definition'] for term in stored['contributions']] == [0, 1]


def test_distinct_bpm_rules_with_the_same_label_keep_their_axes():
    line, mapping, definitions = make_model()
    definitions['bpm_readout_errors'] = [
        dict(name='same', elements=['arc'], axes=dict(shift_x=dict(systematic=2e-6))),
        dict(name='same', elements=['arc'], axes=dict(shift_y=dict(systematic=-3e-6)))]
    data = errors.install_errors(line, definitions, mapping)
    sample = data['bpm_samples']['bpm_arc']
    assert sample['shift_x']['definition'] == 0 and sample['shift_y']['definition'] == 1
    assert errors.expanded_bpm_sample(sample) == sample
    line['on_error_bpm'] = 1.
    assert errors.get_bpm_alignment(line)['bpm_arc'] == dict(shift_x=2e-6, shift_y=-3e-6)


def test_bpm_controls_parent_motion_later_additions_and_native_reload(tmp_path):
    line, mapping, definitions = make_model()
    definitions['bpm_readout_errors'] = [dict(elements=['arc'], axes=dict(
        shift_x=dict(systematic=3e-6, random_sigma=40e-6),
        shift_y=dict(systematic=2e-6, random_sigma=20e-6),
        rot_s_rad=dict(systematic=5e-6, random_sigma=500e-6)))]
    definitions.update(
        magnet_misalignment_errors=[dict(elements=['arc'], axes=dict(
            shift_x=dict(systematic=30e-6), rot_s_rad=dict(systematic=400e-6)))],
        magnetic_centre_errors=[dict(elements=['arc'], axes=dict(shift_x=dict(systematic=-56e-6)))],
        girder_misalignment_errors=dict(shift_x=dict(systematic=100e-6), rot_s_rad=dict(systematic=200e-6)))
    metadata = errors.install_errors(line, definitions, mapping, seed=15)
    compact = metadata['bpm_samples']['bpm_arc']
    assert compact['prescription_index'] == 0 and compact['prescription_name'] is None
    assert compact['systematic'] == dict(shift_x=3e-6, shift_y=2e-6, rot_s_rad=5e-6)
    samples = errors.expanded_bpm_sample(compact)
    assert all(not {'contributions', 'axis', 'element_name'} & value.keys() for value in samples.values())
    line['on_error_alignment'] = line['on_error_girder'] = line['on_error_field'] = 1.
    for control in ('on_error_bpm', 'on_error_bpm_random',
                    'on_error_bpm_systematic', 'on_error_bpm_shift_x'):
        line[control] = .35
        actual = errors.get_bpm_alignment(line)['bpm_arc']
        for axis, values in samples.items():
            base = float(line['arc'].shift_x if axis == 'shift_x' else
                         line['arc'].shift_y if axis == 'shift_y' else line['err_girder_arc_rot_s_rad'])
            expected = base + (line['on_error_bpm'] * line['on_error_bpm_' + axis]
                               * (line['on_error_bpm_random'] * values['random']
                                  + line['on_error_bpm_systematic'] * values['systematic']))
            assert actual[axis] == pytest.approx(expected)
        line[control] = 1.
    before = errors.get_bpm_alignment(line)['bpm_arc']['shift_x']
    extra = dict(truncation=2.5, field_error_defaults=dict(reference_radius=.01), bpm_readout_errors=[
        dict(elements=['bpm_arc'], axes=dict(shift_x=dict(systematic=7e-6)))])
    errors.install_errors(line, extra, mapping, seed=29)
    first, second = metadata['bpm_samples']['bpm_arc']['shift_x']['contributions']
    assert first == samples['shift_x']
    assert second['seed'] == 29 and second['systematic'] == 7e-6
    assert errors.get_bpm_alignment(line)['bpm_arc']['shift_x'] == pytest.approx(before + 7e-6)
    # A later support displacement reaches the already-installed readout exactly once.
    errors.install_errors(line, dict(truncation=2.5, field_error_defaults=dict(reference_radius=.01),
        girder_misalignment_errors=dict(shift_x=dict(systematic=11e-6))), mapping, seed=37)
    assert errors.get_bpm_alignment(line)['bpm_arc']['shift_x'] == pytest.approx(before + 18e-6)
    assert errors.get_bpm_alignment(line)['bpm_arc']['rot_s_rad'] == pytest.approx(200e-6 + samples['rot_s_rad']['random'] + 5e-6)
    path = tmp_path / 'regional_bpm.json'
    line.to_json(path)
    loaded = xt.load(path, with_progress=False)
    assert errors.get_bpm_alignment(loaded) == errors.get_bpm_alignment(line)
    loaded['on_error_bpm'] = line['on_error_bpm'] = .2
    assert errors.get_bpm_alignment(loaded) == errors.get_bpm_alignment(line)
    for switch in (*static_error_family_switches, 'on_error_girder'):
        loaded[switch] = 0.
    assert errors.get_bpm_alignment(loaded)['bpm_arc'] == dict(shift_x=0., shift_y=0., rot_s_rad=0.)


@pytest.mark.parametrize('entries', [[], [dict(magnet_categories=['ip_to_fd_octupole'],
                                               axes=dict(shift_x=dict(random_sigma=1e-6)))]])
def test_empty_and_unmatched_bpm_sources_are_skipped(entries):
    line, mapping, definitions = make_model()
    definitions['bpm_readout_errors'] = entries
    samples = errors.sample_errors(line, definitions, mapping)
    assert samples['bpm_samples'] == {}
    assert samples['magnets'] == {}
    if entries:
        assert samples['selection_counts']['bpm_readout_errors'] == [dict(name=None, count=0)]


@pytest.mark.parametrize('excluded_name', ['bpm_qd1a.0', 'qd1a.0'])
def test_bpm_exclusions_match_the_bpm_or_its_parent(model_input, excluded_name):
    line = xt.load(model_input, with_progress=False)['z_p']
    original = read_yaml(model_input.parent.parent / 'errors/original_errors.yaml')
    definitions = dict(truncation=2.5, field_error_defaults=dict(reference_radius=.01),
                       bpm_readout_errors=original['bpm_readout_errors'],
                       excluded_elements=[excluded_name])
    metadata = errors.install_errors(line, definitions, {})
    assert set(metadata['bpm_samples']) == {'bpm_qf2a.0'}
    assert 'bpm_alignment_variables' not in metadata
    assert set(errors.get_bpm_alignment_variables(line)) == {'bpm_qf2a.0'}
    assert set(errors.get_bpm_alignment(line)) == {'bpm_qf2a.0'}
    assert 'err_bpm_qd1a.0_shift_x' not in line.vars
