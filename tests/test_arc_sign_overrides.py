"""Arc requirements use the selected, overridden settings before random draws."""

from copy import deepcopy

import numpy as np
import pytest
import xtrack as xt

from lattice_preparation import errors
from shared.paths import read_yaml


def make_line(tmp_path, markers, length):
    elements = {f'end_straight_start_ds_{i}': xt.Marker() for i in range(markers)}
    elements.update(q=xt.Multipole(knl=[0., .3]), d=xt.Drift(length=length))
    path = tmp_path / 'input.json'
    xt.Line(elements=elements).to_json(path)
    return xt.load(path, with_progress=False)


@pytest.mark.parametrize('markers, length', [(0, 1.), (4, 1.), (8, 0.)])
@pytest.mark.parametrize('harmonic', ['b5', 'main'])
@pytest.mark.parametrize('base, patch, required', [
    (dict(systematic=.01, systematic_sign='constant'),
     dict(systematic_sign='alternating_arcs'), True),
    (dict(systematic=0., systematic_sign='alternating_arcs'),
     dict(systematic=.01), True),
    (dict(systematic=.01, systematic_sign='alternating_arcs'),
     dict(systematic_sign='constant'), False),
    (dict(systematic=.01, systematic_sign='alternating_arcs'),
     dict(systematic=0.), False),
    (dict(systematic=.01, systematic_sign='constant'),
     dict(systematic=0., systematic_sign='alternating_arcs'), False),
])
def test_field_overrides_enable_and_disable_arc_requirements(
        tmp_path, markers, length, harmonic, base, patch, required):
    line = make_line(tmp_path, markers, length)
    definitions = dict(truncation=3., field_error_defaults=dict(reference_radius=.01),
        field_errors=[dict(elements=['q'], harmonics={harmonic: dict(base, random_sigma=.002)})],
        element_error_overrides={'q': {'field': {harmonic: patch}}})
    before = deepcopy(line.to_dict())
    if required:
        message = 'positive line length' if markers == 8 else 'Expected eight arc starts'
        with pytest.raises(ValueError, match=message):
            errors.sample_errors(line, definitions, {})
    else:
        sampled = errors.sample_errors(line, definitions, {})
        term = sampled['magnets']['q']['field_errors']['b2' if harmonic == 'main' else harmonic][0]
        expected = dict(base, **patch)
        assert term['systematic'] == expected['systematic']
        assert term['systematic_sign'] == expected['systematic_sign']
        assert term['random'] != 0.
    np.testing.assert_equal(line.to_dict(), before)


@pytest.mark.parametrize('markers, length', [(0, 1.), (4, 1.), (8, 0.)])
@pytest.mark.parametrize('base, patch, required', [
    (dict(shift_x=dict(systematic=0.)), dict(shift_x=dict(systematic=.000033)), True),
    (dict(shift_x=dict(systematic=.000033)), dict(shift_x=dict(systematic=0.)), False),
    (dict(shift_y=dict(random_sigma=.00002)), dict(shift_x=dict(systematic=.000033)), True),
    (dict(shift_x=dict(systematic=0.)), dict(shift_y=dict(systematic=.00002)), False),
])
def test_centre_overrides_enable_and_disable_arc_requirements(
        tmp_path, markers, length, base, patch, required):
    line = make_line(tmp_path, markers, length)
    mapping = {'Q': [dict(circuit=None, region=None, category='arc_quadrupole', elements=['q'])]}
    definitions = dict(truncation=3., field_error_defaults=dict(reference_radius=.01),
                       magnetic_centre_errors=dict(arc_quadrupole=base),
                       element_error_overrides={'q': {'magnetic_centre': patch}})
    before = deepcopy(line.to_dict())
    if required:
        message = 'positive line length' if markers == 8 else 'Expected eight arc starts'
        with pytest.raises(ValueError, match=message):
            errors.sample_errors(line, definitions, mapping)
    else:
        centre = errors.sample_errors(line, definitions, mapping)['magnets']['q']['magnetic_centre']
        assert centre['shift_x']['systematic'] == 0.
        assert centre['shift_y']['systematic'] == patch.get('shift_y', {}).get('systematic', 0.)
    np.testing.assert_equal(line.to_dict(), before)


@pytest.mark.parametrize('excluded', [False, True])
def test_an_unselected_or_excluded_override_does_not_require_arcs(excluded):
    line = xt.Line(elements={'q': xt.Multipole(knl=[0., .3]),
                             'other': xt.Multipole(knl=[0., .2])})
    definitions = dict(truncation=3., field_error_defaults=dict(reference_radius=.01),
        field_errors=[dict(elements=['q', 'other'] if excluded else ['q'],
                           harmonics=dict(b5=dict(systematic=.01)))],
        excluded_elements=['other'] if excluded else [],
        element_error_overrides={'other': {'field': {'b5': {'systematic_sign': 'alternating_arcs'}}}})
    sampled = errors.sample_errors(line, definitions, {})
    assert set(sampled['magnets']) == {'q'}


def test_selected_fallback_category_also_checks_its_centre_signs(tmp_path):
    line = make_line(tmp_path, 0, 1.)
    definitions = dict(truncation=3., field_error_defaults=dict(reference_radius=.01),
        magnet_misalignment_errors=[dict(elements=['q'], axes={})],
        magnetic_centre_errors=dict(selected=dict(shift_x=dict(systematic=.000033))))
    with pytest.raises(ValueError, match='Expected eight arc starts'):
        errors.sample_errors(line, definitions, {})


def test_overrides_match_the_same_final_definitions_with_identical_draws(tmp_path):
    elements = {}
    names = [f'q{i}' for i in range(8)]
    for i, name in enumerate(names):
        elements[f'end_straight_start_ds_{i}'] = xt.Marker()
        elements[f'd{i}a'] = xt.Drift(length=.5)
        elements[name] = xt.Multipole(knl=[0., .3])
        elements['bpm_' + name] = xt.Marker()
        elements[f'd{i}b'] = xt.Drift(length=.5)
    path = tmp_path / 'eight_arcs.json'
    xt.Line(elements=elements).to_json(path)
    line = xt.load(path, with_progress=False)
    mapping = {'Q': [dict(circuit=None, region=None, category='arc_quadrupole', elements=names)]}
    definitions = dict(truncation=3., field_error_defaults=dict(reference_radius=.01),
        field_errors=[dict(elements=names, harmonics=dict(b5=dict(systematic=0., random_sigma=.002)))],
        magnet_misalignment_errors=[dict(elements=names, axes=dict(shift_x=dict(random_sigma=.00001)))],
        magnetic_centre_errors=dict(arc_quadrupole=dict(
            shift_x=dict(systematic=0., random_sigma=.000061), shift_y=dict(random_sigma=.000022))),
        girder_misalignment_errors=dict(shift_x=dict(random_sigma=.00015), rot_s_rad=dict(random_sigma=.00015)),
        bpm_readout_errors=dict(shift_x=dict(random_sigma=.00001), rot_s_rad=dict(random_sigma=.001)),
        element_error_overrides={name: dict(
            field=dict(b5=dict(systematic=.001, systematic_sign='alternating_arcs')),
            magnetic_centre=dict(shift_x=dict(systematic=.000033))) for name in names})
    direct = deepcopy(definitions)
    direct.pop('element_error_overrides')
    direct['field_errors'][0]['harmonics']['b5'].update(systematic=.001, systematic_sign='alternating_arcs')
    direct['magnetic_centre_errors']['arc_quadrupole']['shift_x']['systematic'] = .000033
    before = deepcopy(line.to_dict())
    sampled = errors.sample_errors(line, definitions, mapping, seed=2026)
    assert sampled == errors.sample_errors(line, direct, mapping, seed=2026)
    for i, name in enumerate(names):
        record = sampled['magnets'][name]
        assert record['arc_index'] == i
        assert record['field_errors']['b5'][0]['systematic'] == (-1)**i * .001
        assert record['magnetic_centre']['shift_x']['systematic'] == (-1)**i * .000033
    np.testing.assert_equal(line.to_dict(), before)

    # Starting in another arc keeps the same arc signs and random draws per magnet.
    line.cycle('q5')
    assert errors.sample_errors(line, definitions, mapping, seed=2026) == sampled
    assert line.element_names[0] == 'q5'


def test_failed_later_arc_request_preserves_existing_errors(tmp_path):
    line = make_line(tmp_path, 0, 1.)
    definitions = dict(truncation=3., field_error_defaults=dict(reference_radius=.01), field_errors=[dict(
        elements=['q'], harmonics=dict(k1=dict(systematic=.01, error_category='absolute', integrated=True)))])
    errors.install_errors(line, definitions, {})
    line['on_error_field'] = .4
    definitions['element_error_overrides'] = {'q': {'field': {'k1': {'systematic_sign': 'alternating_arcs'}}}}
    before = deepcopy(line.to_dict())
    with pytest.raises(ValueError, match='Expected eight arc starts'):
        errors.install_errors(line, definitions, {})
    np.testing.assert_equal(line.to_dict(), before)
    assert line.get_table(attr=True)['k1l', 'q'] == pytest.approx(.304)


@pytest.mark.parametrize('enable', [False, True])
def test_arc_requirement_uses_all_overridden_contributions(tmp_path, enable):
    line = make_line(tmp_path, 0, 1.)
    sign = 'constant' if enable else 'alternating_arcs'
    terms = [dict(systematic=.01, random_sigma=.001, systematic_sign=sign),
             dict(systematic=.02, random_sigma=.002, systematic_sign=sign)]
    patches = ([{}, dict(systematic_sign='alternating_arcs')] if enable else
               [dict(systematic=0.), dict(systematic=0.)])
    definitions = dict(truncation=3., field_error_defaults=dict(reference_radius=.01),
        field_errors=[dict(elements=['q'], harmonics=dict(b5=terms))],
        element_error_overrides={'q': {'field': {'b5': patches}}})
    if enable:
        with pytest.raises(ValueError, match='Expected eight arc starts'):
            errors.sample_errors(line, definitions, {})
    else:
        sampled = errors.sample_errors(line, definitions, {})
        assert all(term['systematic'] == 0. for term in sampled['magnets']['q']['field_errors']['b5'])


def test_custom_arc_harmonic_does_not_inherit_alternating_signs(model_input, magnets_by_family):
    line = xt.load(model_input, with_progress=False)['z_p']
    definitions = read_yaml(model_input.parent.parent / 'errors/original_errors.yaml')
    definitions['field_errors'].append(dict(
        magnet_categories=['arc_dipole'],
        harmonics=dict(a2=dict(systematic=2., random_sigma=0.)), name='constant_skew'))
    sampled = errors.sample_errors(line, definitions, magnets_by_family)
    record = sampled['magnets']['b']
    original, extra = record['field_errors']['a2']
    assert original['systematic'] == (-1)**record['arc_index']
    assert extra['systematic'] == 2.


def test_constant_field_errors_do_not_require_alternating_arc_markers(temp_context_default_func):
    line = xt.Line(elements={'q': xt.Quadrupole(length=1., k1=.2)})
    definitions = dict(truncation=2.5, field_error_defaults=dict(reference_radius=.01), field_errors=[
        dict(elements=['q'], harmonics=dict(b3=dict(systematic=.001, random_sigma=0.)))])
    errors.sample_errors(line, definitions, {})
    definitions['field_errors'][0]['harmonics']['b3']['systematic_sign'] = 'alternating_arcs'
    with pytest.raises(ValueError, match='Expected eight arc starts'):
        errors.sample_errors(line, definitions, {})


def test_unmatched_categories_do_not_require_arc_markers(temp_context_default_func):
    line = xt.Line(elements={'q': xt.Quadrupole(length=1., k1=.2)})
    definitions = dict(truncation=2.5, field_error_defaults=dict(reference_radius=.01), field_errors=[
        dict(elements=['q'], harmonics=dict(b3=dict(systematic=.001, random_sigma=0.))),
        dict(magnet_categories=['arc_dipole'], harmonics=dict(
            b3=dict(systematic=.001, random_sigma=0., systematic_sign='alternating_arcs')))],
        magnetic_centre_errors=dict(arc_quadrupole={
            'shift_x': dict(systematic=33e-6, random_sigma=61e-6),
            'shift_y': dict(systematic=0., random_sigma=22e-6)}))
    sampled = errors.sample_errors(line, definitions, {})
    assert set(sampled['magnets']) == {'q'}
    assert len(sampled['magnets']['q']['field_errors']['b3']) == 1
    assert 'magnetic_centre' not in sampled['magnets']['q']
