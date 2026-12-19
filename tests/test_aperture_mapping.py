"""JSON marker positions locate magnets for the beam’s magnet-bore assignments."""

from copy import deepcopy

import numpy as np
import pytest
import xtrack as xt

from lattice_preparation import errors
from lattice_preparation.circuits_and_families import build_magnet_bore_mapping


def model():
    line = xt.Line(elements={
        'a': xt.Marker(), 'q': xt.Quadrupole(length=1., k1=.3),
        'b': xt.Marker(), 'thin': xt.Multipole(knl=[.01]),
        'd': xt.Bend(length=2., k0=.01), 'c': xt.Marker(),
        'straight_q': xt.Quadrupole(length=1., k1=.2),
        'rest': xt.Drift(length=1.)})
    definitions = dict(
        beam_directions={'p': 'clockwise', 'e': 'counterclockwise'},
        beam_apertures={'p': {'DS3R': 2, 'ARC34': 2}, 'e': {'DS3R': 1, 'ARC34': 1}},
        region_boundaries={'p': {'DS3R': ['a', 'b'], 'ARC34': ['b', 'c']},
                           'e': {'DS3R': ['b', 'a'], 'ARC34': ['c', 'b']}})
    return line, definitions


def test_marker_faces_are_start_inclusive_end_exclusive_and_leave_straights_unmapped():
    line, definitions = model()
    before = deepcopy(line.to_dict())
    original = deepcopy(definitions)
    mapping = build_magnet_bore_mapping(line, 'p', definitions)
    assert mapping['beam_name'] == 'p' and mapping['beam_direction'] == 'clockwise'
    assert mapping['magnets'] == {
        'q': dict(region='DS3R', aperture=2),
        'thin': dict(region='ARC34', aperture=2),
        'd': dict(region='ARC34', aperture=2)}
    assert 'straight_q' not in mapping['magnets']
    np.testing.assert_equal(line.to_dict(), before)
    assert definitions == original


def test_the_same_section_can_wrap_across_the_line_origin():
    line, definitions = model()
    names = list(line.element_names)
    split = names.index('b')
    cycled = line.env.new_line(components=names[split:] + names[:split])
    assert build_magnet_bore_mapping(cycled, 'p', definitions) == build_magnet_bore_mapping(line, 'p', definitions)


def test_each_beam_uses_its_own_marker_order_and_aperture_assignment():
    line, definitions = model()
    assert build_magnet_bore_mapping(line, 'unknown_beam', definitions) is None
    opposite = line.env.new_line(components=list(reversed(line.element_names)))
    mapping = build_magnet_bore_mapping(opposite, 'e', definitions)
    assert mapping['beam_name'] == 'e' and mapping['beam_direction'] == 'counterclockwise'
    assert mapping['magnets']['q'] == dict(region='DS3R', aperture=1)
    assert mapping['magnets']['d'] == dict(region='ARC34', aperture=1)
    assert 'straight_q' not in mapping['magnets']


def test_actual_slices_keep_the_parent_aperture():
    line, definitions = model()
    before = build_magnet_bore_mapping(line, 'p', definitions)
    line.slice_thick_elements([xt.Strategy(slicing=None),
                              xt.Strategy(slicing=xt.Teapot(2), element_type=xt.Quadrupole)])
    after = build_magnet_bore_mapping(line, 'p', definitions)
    assert after == before
    assert all(not name.startswith('q..') for name in after['magnets'])


def test_a_magnet_crossing_a_section_boundary_is_not_assigned_from_its_centre():
    line = xt.Line(elements={
        'a': xt.Marker(), 'q': xt.Quadrupole(length=1., k1=.3),
        'b': xt.Marker(), 'rest': xt.Drift(length=1.)})
    # Inserting inside the quadrupole creates slices of one physical parent.
    line.insert('middle', xt.Marker(), at=.5)
    definitions = dict(beam_directions={'p': 'clockwise'}, beam_apertures={'p': {'DS': 2, 'ARC': 1}},
                       region_boundaries={'p': {'DS': ['a', 'middle'], 'ARC': ['middle', 'b']}})
    assert 'q' not in build_magnet_bore_mapping(line, 'p', definitions)['magnets']


def test_overlap_is_not_resolved_by_dictionary_order():
    line, definitions = model()
    definitions['region_boundaries']['p']['ARC34'] = ['a', 'c']
    with pytest.raises(ValueError, match='Overlapping magnet bore sections for q'):
        build_magnet_bore_mapping(line, 'p', definitions)


def test_missing_marker_is_not_replaced_with_a_catalogue_region():
    line, definitions = model()
    definitions['region_boundaries']['p']['DS3R'][0] = 'missing_json_marker'
    with pytest.raises(KeyError, match='missing_json_marker'):
        build_magnet_bore_mapping(line, 'p', definitions)


@pytest.mark.parametrize('catalogue_region', ['INS3', 'DS3R', 'unknown', None])
def test_sampling_uses_physical_region_and_preserves_catalogue_region(catalogue_region):
    line, definitions = model()
    rule = dict(truncation=2.5, field_error_defaults=dict(
        reference_radius=.01, units='1e-4', reference_frame='aperture_2_clockwise'),
        field_errors=[dict(elements=['q'], harmonics=dict(a2=dict(systematic=1., random_sigma=.2)))])
    catalogue = {'Q': [dict(region=catalogue_region, circuit=None, category='arc_quadrupole', elements=['q'])]}
    original = deepcopy(catalogue)
    bores = build_magnet_bore_mapping(line, 'p', definitions)
    samples = errors.sample_errors(line, rule, catalogue, magnet_bore_mapping=bores)
    assert 'magnet_bore_mapping' not in samples
    term = samples['magnets']['q']['field_errors']['a2'][0]
    assert term['signs']['region'] == catalogue_region
    assert term['signs']['aperture_region'] == 'DS3R'
    assert term['signs']['aperture'] == 2
    assert term['systematic'] == 1.
    assert term['source_random'] == term['random']
    assert catalogue == original


def test_moving_the_same_magnet_to_an_unmapped_straight_does_not_reuse_its_catalogue_aperture():
    line, definitions = model()
    moved = line.env.new_line(components=['a', 'rest', 'b', 'd', 'c', 'q'])
    rule = dict(truncation=2.5, field_error_defaults=dict(
        reference_radius=.01, reference_frame='aperture_2_clockwise'),
        field_errors=[dict(elements=['q'], harmonics=dict(a2=dict(systematic=1.)))])
    catalogue = {'Q': [dict(region='DS3R', circuit=None, category='arc_quadrupole', elements=['q'])]}
    bores = build_magnet_bore_mapping(moved, 'p', definitions)
    with pytest.raises(ValueError, match='No magnet bore for q'):
        errors.sample_errors(moved, rule, catalogue, magnet_bore_mapping=bores)
