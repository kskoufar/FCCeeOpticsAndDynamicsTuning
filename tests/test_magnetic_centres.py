"""Magnetic-centre displacements, aperture signs and independent error controls."""

from copy import deepcopy
from pathlib import Path

import numpy as np
import pytest
import xtrack as xt

import errors
from lattice_io import read_yaml


def centre_recipe(frame='aperture_2_clockwise'):
    return dict(TRUNCATION=2.5, FIELD_ERROR_DEFAULTS=dict(reference_radius=.01), MAGNETIC_CENTRE_ERRORS=[dict(
        name='centre', elements=['q'], reference_frame=frame,
        axes=dict(shift_x=dict(systematic=-56e-6, random_sigma=62e-6),
                  shift_y=dict(systematic=2e-6, random_sigma=23e-6)))])


def bore_map(aperture, direction):
    return dict(beam_name='beam', beam_direction=direction,
                magnets={'q': dict(region='DS1R', aperture=aperture)})


@pytest.mark.parametrize('strength', [.3, -.3])
@pytest.mark.parametrize('aperture', [1, 2])
@pytest.mark.parametrize('direction', ['clockwise', 'counterclockwise'])
def test_displacements_use_one_aperture_beam_conversion(
        strength, aperture, direction, temp_context_default_func):
    line = xt.Line(elements={'q': xt.Multipole(
        knl=[0., strength], shift_x=11e-6, shift_y=-7e-6)})
    definitions = centre_recipe()
    before = deepcopy(line.to_dict())
    local = errors.sample_errors(line, centre_recipe('line'), {}, seed=42)
    bores = bore_map(aperture, direction)
    sampled = errors.sample_errors(line, definitions, {}, seed=42, magnet_bore_mapping=bores)
    assert definitions == centre_recipe()
    np.testing.assert_equal(line.to_dict(), before)
    centre = sampled['magnets']['q']['magnetic_centre']
    xfactor = (1 if aperture == 2 else -1) * (1 if direction == 'clockwise' else -1)
    for axis, factor, mean, sigma in (
            ('shift_x', xfactor, -56e-6, 62e-6), ('shift_y', 1, 2e-6, 23e-6)):
        offset = centre[axis]
        source = local['magnets']['q']['magnetic_centre'][axis]
        term = offset['contributions'][0]
        assert offset['systematic'] == factor * mean
        assert offset['random'] == factor * source['random']
        assert term['random_sigma'] == sigma
        assert term['source_systematic'] == mean
        assert term['source_random'] == source['random']
        assert term['signs']['systematic_factor'] == term['signs']['random_factor'] == factor
        assert term['signs']['aperture_region'] == 'DS1R'
    assert sampled['magnets']['q']['field_errors'] == {}

    errors.install_magnetic_centre_errors(line, sampled)
    for field, systematic, random in (
            (0., 1., 1.), (1., 1., 0.), (1., 0., 1.), (1., 1., 1.), (.35, .3, .2)):
        line['on_error_field'] = field
        line['on_error_field_systematic'] = systematic
        line['on_error_field_random'] = random
        for axis, baseline in (('shift_x', 11e-6), ('shift_y', -7e-6)):
            offset = centre[axis]
            expected = baseline + field * (
                systematic * offset['systematic'] + random * offset['random'])
            assert getattr(line['q'], axis) == pytest.approx(expected)
    line['on_error_field'] = 1.
    line['on_error_field_systematic'] = line['on_error_field_random'] = 1.
    for knob in ('on_error_arc_quadrupole_b1', 'on_error_field_k0'):
        line[knob] = 0.
        assert line['q'].shift_x == pytest.approx(11e-6)
        assert line['q'].shift_y != pytest.approx(-7e-6)
        line[knob] = 1.
    for knob in ('on_error_arc_quadrupole_a1', 'on_error_field_k0s'):
        line[knob] = 0.
        assert line['q'].shift_y == pytest.approx(-7e-6)
        assert line['q'].shift_x != pytest.approx(11e-6)
        line[knob] = 1.
    assert line['q'].knl[0] == line['q'].ksl[0] == 0.
    assert line['q'].knl[1] == strength


@pytest.mark.parametrize('exclude', [False, True])
def test_model_recipe_selects_catalogue_hardware_families_including_positive_qd(exclude):
    path = Path(__file__).resolve().parents[1] / (
        'model_definitions/LCC_107.0.3/z/errors/fccee_z_errors.yaml')
    recipe = read_yaml(path)
    assert 'ALIGNMENT_UNITS' not in recipe
    keys = ('FIELD_ERROR_DEFAULTS', 'TRUNCATION', 'MAGNETIC_CENTRE_ERRORS')
    definitions = {key: recipe[key] for key in keys}
    line = xt.Line(elements={name: xt.Multipole(knl=[0., strength]) for name, strength in
        [('qf', .2), ('qd', -.2), ('qd_positive', .1), ('ir', .1)]})
    mapping = {family: [dict(category=category, region='DS1R', circuit='c', elements=[name])]
               for name, family, category in [('qf', 'QF2A', 'arc_quadrupole'),
                 ('qd', 'QD1A', 'arc_quadrupole'), ('qd_positive', 'QD2M', 'arc_quadrupole'),
                 ('ir', 'QF1', 'ip_to_fd_quadrupole')]}
    if exclude:
        definitions['EXCLUDED_ELEMENTS'] = ['qd']
    bores = bore_map(2, 'clockwise')
    bores['magnets'] = {name: dict(region='DS1R', aperture=2) for name in mapping_names(mapping)}
    sampled = errors.sample_errors(line, definitions, mapping, magnet_bore_mapping=bores)
    assert set(sampled['magnets']) == ({'qf', 'qd_positive'} if exclude else {'qf', 'qd', 'qd_positive'})
    for name, record in sampled['magnets'].items():
        qf = name == 'qf'
        centre = record['magnetic_centre']
        assert centre['shift_x']['systematic'] == (-56e-6 if qf else -35e-6)
        assert centre['shift_y']['systematic'] == 0.
        for axis, sigma in [('shift_x', 62e-6 if qf else 61e-6), ('shift_y', 23e-6)]:
            terms = centre[axis]['contributions']
            assert len(terms) == 1
            assert terms[0]['random_sigma'] == sigma


def mapping_names(mapping):
    return [name for rows in mapping.values() for row in rows for name in row['elements']]


def test_overlapping_centres_overrides_and_later_installations_add(tmp_path):
    line = xt.Line(elements={'q': xt.Multipole(knl=[0., .3])})
    definitions = centre_recipe('line')
    definitions['MAGNETIC_CENTRE_ERRORS'].append(dict(
        elements=['q'], axes=dict(shift_x=dict(systematic=3e-6, random_sigma=4e-6))))
    definitions['MAGNET_MISALIGNMENT_ERRORS'] = [dict(
        elements=['q'], axes=dict(shift_x=dict(systematic=20e-6)))]
    definitions['ELEMENT_ERROR_OVERRIDES'] = dict(q=dict(
        magnetic_centre=dict(shift_x=[dict(systematic=-50e-6), {}])))
    original = deepcopy(definitions)
    sampled = errors.sample_errors(line, definitions, {}, seed=42)
    assert definitions == original
    offsets = sampled['magnets']['q']['magnetic_centre']
    for offset in offsets.values():
        assert len(offset['contributions']) == 2
        assert offset['systematic'] == sum(term['systematic'] for term in offset['contributions'])
        assert offset['random'] == sum(term['random'] for term in offset['contributions'])
    assert offsets['shift_x']['systematic'] == pytest.approx(-47e-6)
    assert offsets['shift_x']['contributions'][0]['random'] != offsets['shift_x']['contributions'][1]['random']
    errors.install_errors(line, definitions, {}, seed=42)
    line['on_error_field'] = line['on_error_alignment'] = 1.
    first = float(line['q'].shift_x)
    assert first == pytest.approx(20e-6 + offsets['shift_x']['systematic'] + offsets['shift_x']['random'])
    errors.install_errors(line, definitions, {}, seed=42)
    assert line['q'].shift_x == pytest.approx(2 * first)
    line['on_error_field'] = 0.
    assert line['q'].shift_x == pytest.approx(40e-6)
    line['on_error_alignment'] = 0.
    assert line['q'].shift_x == 0.
    line['on_error_field'] = 1.
    expected = 2 * (offsets['shift_x']['systematic'] + offsets['shift_x']['random'])
    assert line['q'].shift_x == pytest.approx(expected)
    path = tmp_path / 'centres.json'
    line.to_json(path)
    loaded = xt.load(path, with_progress=False)
    assert loaded.metadata == line.metadata
    assert loaded['q'].shift_x == pytest.approx(expected)
    loaded['on_error_field_random'] = 0.
    assert loaded['q'].shift_x == pytest.approx(-94e-6)


@pytest.mark.parametrize('kind, frame, message', [
    ('quad', 'unknown', 'reference_frame must be'),
    ('dipole', 'aperture_2_clockwise', 'centre offsets require a normal quadrupole'),
    ('skew_quad', 'aperture_2_clockwise', 'requires a normal dipole or quadrupole main'),
])
def test_unsupported_centre_conventions_do_not_change_the_line(kind, frame, message):
    element = (xt.Multipole(knl=[0., .3]) if kind == 'quad' else
               xt.Multipole(knl=[.01]) if kind == 'dipole' else
               xt.Multipole(knl=[0., 0.], ksl=[0., .3]))
    line = xt.Line(elements={'q': element})
    before = deepcopy(line.to_dict())
    with pytest.raises(ValueError, match=message):
        errors.install_errors(line, centre_recipe(frame), {}, magnet_bore_mapping=bore_map(2, 'clockwise'))
    np.testing.assert_equal(line.to_dict(), before)


@pytest.mark.parametrize('strength', [.3, -.3])
def test_installed_centre_gives_the_equivalent_dipole_kick(strength):
    shifted = xt.Line(elements={'q': xt.Multipole(knl=[0., strength])})
    definitions = centre_recipe()
    metadata = errors.install_errors(shifted, definitions, {}, magnet_bore_mapping=bore_map(1, 'clockwise'))
    shifted['on_error_field'] = 1.
    centre = metadata['magnets']['q']['magnetic_centre']
    dx = centre['shift_x']['systematic'] + centre['shift_x']['random']
    dy = centre['shift_y']['systematic'] + centre['shift_y']['random']
    field = xt.Line(elements={'q': xt.Multipole(
        knl=[-strength * dx, strength], ksl=[-strength * dy])})
    for q0 in (1., -1.):
        particle = xt.Particles(p0c=45.6e9, mass0=xt.ELECTRON_MASS_EV,
                                q0=q0, x=.0002, y=-.0003)
        first, second = particle.copy(), particle.copy()
        shifted.track(first)
        field.track(second)
        np.testing.assert_allclose([first.px[0], first.py[0]],
                                   [second.px[0], second.py[0]], atol=1e-18, rtol=1e-14)


def test_systematic_element_overrides_and_vertical_magnetic_centre(model_input, magnets_by_family):
    line = xt.load(model_input, with_progress=False)['fccee_p_ring']
    definitions = read_yaml(model_input.parent.parent / 'errors/original_errors.yaml')
    definitions['ELEMENT_ERROR_OVERRIDES'] = {
        'qf2a.0': {'misalignment': {'shift_y': {'systematic': 30e-6}},
                   'magnetic_centre': {'shift_y': {'systematic': 7e-6}}}}
    errors.install_errors(line, definitions, magnets_by_family)
    line['on_error_alignment'] = line['on_error_field'] = 1.
    line['on_error_alignment_random'] = line['on_error_field_random'] = 0.
    line['on_error_girder'] = 0.
    assert line['qf2a.0'].shift_y == pytest.approx(37e-6)
    assert line['qd1a.0'].shift_y == 0.
    line['on_error_field_systematic'] = 0.
    assert line['qf2a.0'].shift_y == pytest.approx(30e-6)


@pytest.mark.parametrize('axis', ['shift_x', 'shift_y'])
def test_partial_magnetic_centre_matches_an_explicit_zero_coordinate(
        model_input, magnets_by_family, axis):
    line = xt.load(model_input, with_progress=False)['fccee_p_ring']
    definitions = read_yaml(model_input.parent.parent / 'errors/original_errors.yaml')
    definitions['MAGNETIC_CENTRE_ERRORS']['arc_quadrupole'] = {
        axis: dict(systematic=7e-6, random_sigma=11e-6)}
    unchanged = deepcopy(definitions)
    other = 'shift_y' if axis == 'shift_x' else 'shift_x'
    explicit = deepcopy(definitions)
    explicit['MAGNETIC_CENTRE_ERRORS']['arc_quadrupole'][other] = {
        'systematic': 0., 'random_sigma': 0.}
    sampled = errors.sample_errors(line, definitions, magnets_by_family, seed=42)
    expected = errors.sample_errors(line, explicit, magnets_by_family, seed=42)
    assert definitions == unchanged
    assert sampled == expected  # Includes all later field and BPM draws.
    centre = sampled['magnets']['qf2a.0']['magnetic_centre']
    assert centre[other] == dict(systematic=0., random=0.)
    errors.install_magnetic_centre_errors(line, sampled)
    line['on_error_field'] = 1.
    for random, systematic in ((1., 1.), (0., 1.), (1., 0.)):
        line['on_error_field_random'] = random
        line['on_error_field_systematic'] = systematic
        value = random * centre[axis]['random'] + systematic * centre[axis]['systematic']
        assert getattr(line['qf2a.0'], axis) == pytest.approx(value)
        assert getattr(line['qf2a.0'], other) == 0.
    line['on_error_field'] = 0.
    assert line['qf2a.0'].shift_x == line['qf2a.0'].shift_y == 0.


def test_magnetic_centre_override_can_set_an_omitted_coordinate(model_input, magnets_by_family):
    line = xt.load(model_input, with_progress=False)['fccee_p_ring']
    definitions = read_yaml(model_input.parent.parent / 'errors/original_errors.yaml')
    definitions['MAGNETIC_CENTRE_ERRORS']['arc_quadrupole'] = {
        'shift_x': dict(systematic=33e-6, random_sigma=61e-6)}
    definitions['ELEMENT_ERROR_OVERRIDES'] = {
        'qf2a.0': {'magnetic_centre': {'shift_y': {'systematic': 7e-6}}}}
    sampled = errors.sample_errors(line, definitions, magnets_by_family)
    errors.install_magnetic_centre_errors(line, sampled)
    line['on_error_field'] = 1.
    assert line['qf2a.0'].shift_y == pytest.approx(7e-6)
    assert line['qd1a.0'].shift_y == 0.
    line['on_error_field_systematic'] = 0.
    assert line['qf2a.0'].shift_y == 0.
