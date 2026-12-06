"""Aperture coefficients follow the carrier's symmetry, independently of beam names."""

from copy import deepcopy
from pathlib import Path

import pytest

from errors import aperture_sign, build_error_sign_mapping, print_error_sign_mapping
from lattice_io import read_yaml


@pytest.mark.parametrize('main_order,kind,expected', [
    (0, 'b', [1, -1, 1, -1, 1, -1, 1, -1]),
    (0, 'a', [-1, 1, -1, 1, -1, 1, -1, 1]),
    (1, 'b', [-1, 1, -1, 1, -1, 1, -1, 1]),
    (1, 'a', [1, -1, 1, -1, 1, -1, 1, -1]),
])
def test_normal_and_skew_factors_match_documented_aperture_symmetry(main_order, kind, expected):
    for n, factor in enumerate(expected, start=1):
        assert aperture_sign(1, f'{kind}{n}', main_order) == factor
        assert aperture_sign(2, f'{kind}{n}', main_order) == 1
    # A relative error of the normal main harmonic keeps its sign.
    assert aperture_sign(1, f'b{main_order + 1}', main_order) == 1


def test_error_order_does_not_determine_the_carrier():
    assert aperture_sign(1, 'a2', 0) == 1
    assert aperture_sign(1, 'a2', 1) == -1
    assert aperture_sign(1, 'b2', 0) == -1
    assert aperture_sign(1, 'b2', 1) == 1
    assert aperture_sign(1, 'b21', 0) == 1
    assert aperture_sign(1, 'a22', 1) == -1


@pytest.mark.parametrize('aperture', [-1, 0, 3])
def test_unknown_aperture_is_not_treated_as_inner(aperture):
    with pytest.raises(ValueError, match='aperture must be 1 or 2'):
        aperture_sign(aperture, 'b3', 0)


@pytest.mark.parametrize('harmonic', ['k0', 'k1s'])
def test_direct_strength_inputs_require_their_own_frame_convention(harmonic):
    with pytest.raises(ValueError, match='relative bN/aN'):
        aperture_sign(1, harmonic, 0)


@pytest.mark.parametrize('main_order', [None, 2, 3])
def test_other_carrier_designs_are_not_assigned_the_quadrupole_rule(main_order):
    with pytest.raises(ValueError, match='normal dipole.*normal quadrupole'):
        aperture_sign(1, 'b3', main_order)


def test_mapping_supports_both_actual_line_names_and_higher_harmonics():
    apertures = {
        'positron_model_line': {'ARC12': 2, 'DS2L': 2, 'ARC23': 1},
        'electron_model_line': {'ARC12': 1, 'DS2L': 1, 'ARC23': 2},
    }
    original = deepcopy(apertures)
    directions = {'positron_model_line': 'clockwise', 'electron_model_line': 'counterclockwise'}
    mapping = build_error_sign_mapping(apertures, directions, max_order=12)
    assert apertures == original
    assert set(mapping) == set(apertures)
    assert mapping['positron_model_line']['ARC23']['dipole']['b12']['systematic_factor'] == -1
    assert mapping['electron_model_line']['ARC23']['dipole']['b12'] == {
        'aperture_factor': 1, 'frame_factor': -1, 'systematic_factor': -1, 'random_factor': -1}
    assert mapping['electron_model_line']['ARC12']['quadrupole']['a12'] == {
        'aperture_factor': -1, 'frame_factor': -1, 'systematic_factor': 1, 'random_factor': 1}
    assert mapping['positron_model_line']['DS2L'] == mapping['positron_model_line']['ARC12']
    mapping['positron_model_line']['DS2L']['dipole']['b1']['systematic_factor'] = -1
    assert mapping['positron_model_line']['ARC12']['dipole']['b1']['systematic_factor'] == 1


def test_empty_definitions_create_no_fictitious_beams():
    assert build_error_sign_mapping({}, {}) == {}


@pytest.mark.parametrize('max_order', [0, -1])
def test_mapping_needs_at_least_one_harmonic(max_order):
    with pytest.raises(ValueError, match='at least 1'):
        build_error_sign_mapping({'beam': {'ARC12': 2}}, {'beam': 'clockwise'}, max_order=max_order)


def test_report_prints_one_table_per_beam_from_the_named_mapping(capsys):
    apertures = {
        'beam_p': {'ARC12': 2, 'DS2L': 2, 'ARC23': 1},
        'beam_e': {'ARC12': 1, 'DS2L': 1, 'ARC23': 2},
    }
    directions = {'beam_p': 'clockwise', 'beam_e': 'counterclockwise'}
    mapping = build_error_sign_mapping(apertures, directions)
    # Changing supplied review data must be visible, rather than recomputed.
    mapping['beam_p']['ARC12']['dipole']['b1']['systematic_factor'] = -1
    original = deepcopy(mapping)
    print_error_sign_mapping(mapping, apertures, arcs=['ARC12', 'ARC23'], status='Review only')
    output = capsys.readouterr().out
    assert output.count('Beam:') == 2
    assert output.count('Review only') == 2
    assert 'b1 b2 b3 b4 b5' in output
    assert 'a1 a2 a3 a4 a5' in output
    assert 'Dipole normal' in output and 'Quadrupole skew' in output
    assert 'Systematic factors:' in output
    assert 'DS2L' not in output
    p_output, e_output = output.split('Beam: beam_e')
    p_row = next(row.split() for row in p_output.splitlines() if row.startswith('ARC12'))
    e_row = next(row.split() for row in e_output.splitlines() if row.startswith('ARC12'))
    assert p_row[:3] == ['ARC12', 'Outer', '2']
    assert p_row[3:8] == ['-1', '+1', '+1', '+1', '+1']
    assert e_row[:3] == ['ARC12', 'Inner', '1']
    assert e_row[3:] == ['+1'] * 20
    assert mapping == original


def test_report_extends_headings_and_can_show_dispersion_suppressors(capsys):
    apertures = {'beam': {'DS2L': 2}}
    print_error_sign_mapping(build_error_sign_mapping(
        apertures, {'beam': 'clockwise'}, max_order=12), apertures)
    output = capsys.readouterr().out
    assert 'Region' in output
    assert 'b12' in output and 'a12' in output
    row = next(line.split() for line in output.splitlines() if line.startswith('DS2L'))
    assert row[:3] == ['DS2L', 'Outer', '2']
    assert row[3:] == ['+1'] * 48


def test_random_report_uses_common_reference_factors_from_the_dictionary(capsys):
    apertures = {'p': {'ARC12': 2, 'ARC23': 1}, 'e': {'ARC12': 1, 'ARC23': 2}}
    mapping = build_error_sign_mapping(apertures, {'p': 'clockwise', 'e': 'counterclockwise'})
    mapping['p']['ARC12']['dipole']['b1']['random_factor'] = -1
    before = deepcopy(mapping)
    print_error_sign_mapping(mapping, apertures, component='random')
    output = capsys.readouterr().out
    assert output.count('Beam:') == output.count('Random factors:') == 2
    assert 'aperture-2 independent draws' in output
    p_output, e_output = output.split('Beam: e')
    p_row = next(row.split() for row in p_output.splitlines() if row.startswith('ARC12'))
    assert p_row[3:8] == ['-1', '+1', '+1', '+1', '+1']
    e_rows = [row.split() for row in e_output.splitlines() if row.startswith('ARC')]
    # Aperture and coordinate conversions act on the entire sampled coefficient.
    assert e_rows[0][3:] == ['+1'] * 20
    assert e_rows[1][3:8] == ['+1', '-1', '+1', '-1', '+1']
    assert e_rows[1][8:13] == ['-1', '+1', '-1', '+1', '-1']
    assert mapping == before


def test_report_requires_a_named_statistical_component():
    with pytest.raises(ValueError, match='component must be'):
        print_error_sign_mapping({}, {}, component='both')


def test_frozen_assignments_describe_complementary_beams_in_original_catalogue_regions():
    folder = Path(__file__).resolve().parents[1] / 'model_definitions/LCC_107.0.3/z'
    definitions = read_yaml(folder / 'circuits/fccee_z_magnet_bores.yaml')
    catalogue = read_yaml(folder / 'circuits/fccee_z_circuits.yaml')
    assert 'Frozen' in definitions['STATUS'] and 'user-confirmed' in definitions['STATUS']
    assert len(definitions['ARCS']) == 8
    assert set(definitions['BEAM_APERTURES']) == {'fccee_p_ring', 'fccee_e_ring'}
    assert definitions['BEAM_DIRECTIONS'] == {
        'fccee_p_ring': 'clockwise', 'fccee_e_ring': 'counterclockwise'}
    apertures = definitions['BEAM_APERTURES']['fccee_p_ring']
    assert len(apertures) == 24
    assert set(apertures) <= set(catalogue['regions'])
    assert set(definitions['ARCS']) <= set(apertures)
    assert apertures['DS1R'] == apertures['ARC12'] == apertures['DS2L'] == 2
    assert apertures['DS2R'] == apertures['ARC23'] == apertures['DS3L'] == 1
    electron_apertures = definitions['BEAM_APERTURES']['fccee_e_ring']
    assert set(electron_apertures) == set(apertures)
    assert all(electron_apertures[region] == 3 - aperture
               for region, aperture in apertures.items())
    bounds = definitions['REGION_BOUNDARIES']
    assert set(bounds['fccee_p_ring']) == set(bounds['fccee_e_ring']) == set(apertures)
    assert bounds['fccee_p_ring']['DS3R'] == ['end_straight_start_ds_ipd', 'end_ds_start_arc_ipd']
    assert bounds['fccee_p_ring']['DS4R'] == ['end_straight_start_ds_ipf', 'end_ds_start_arc_ipf']
    assert all(bounds['fccee_e_ring'][region] == list(reversed(pair))
               for region, pair in bounds['fccee_p_ring'].items())
