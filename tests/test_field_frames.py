"""Source-to-beam field signs, physical kicks and additive installation."""

from copy import deepcopy
from itertools import product
from math import factorial
from pathlib import Path

import numpy as np
import pytest
from scipy.constants import c
import xtrack as xt

from lattice_preparation import errors
from lattice_preparation.errors import field_error_signs, field_terms, field_error_coefficients
from shared.paths import read_yaml


def bore_map(aperture, direction, region='ARC12'):
    return dict(beam_name='beam', beam_direction=direction,
                magnets={'m': dict(region=region, aperture=aperture)})


def recipe(order, reference='live', frame='aperture_2_clockwise'):
    return dict(truncation=2.5, field_error_defaults=dict(
        reference_radius=.01, reference=reference, reference_frame=frame, units='1e-4'),
        field_errors=[dict(elements=['m'], harmonics={
            f'{kind}{n}': dict(systematic=.7, random_sigma=.2)
            for kind in ('b', 'a') for n in range(1, 6)})])


def membership(order):
    return {'M': [dict(region='ARC12', circuit=None, elements=['m'],
                       category='arc_dipole' if order == 0 else 'arc_quadrupole')]}


@pytest.mark.parametrize('order', [0, 1])
@pytest.mark.parametrize('aperture', [1, 2])
@pytest.mark.parametrize('direction', ['clockwise', 'counterclockwise'])
@pytest.mark.parametrize('reference', ['live', 'initial'])
def test_samples_retain_source_values_rng_and_full_signs(
        order, aperture, direction, reference, tmp_path, temp_context_default_func):
    strength = [.02] if order == 0 else [0., -.3]
    line = xt.Line(elements={'m': xt.Multipole(knl=strength)})
    line.particle_ref = xt.Particles(p0c=45.6e9, mass0=xt.ELECTRON_MASS_EV,
                                    q0=-1 if direction == 'counterclockwise' else 1)
    definitions = recipe(order, reference)
    before = deepcopy(line.to_dict())
    source = errors.sample_errors(line, recipe(order, reference, 'line'), membership(order))
    samples = errors.sample_errors(line, definitions, membership(order),
                                   magnet_bore_mapping=bore_map(aperture, direction))
    np.testing.assert_equal(line.to_dict(), before)
    errors.install_errors(line, definitions, membership(order),
                          magnet_bore_mapping=bore_map(aperture, direction))
    summary = errors.get_field_error_summary(line)
    line['on_error_field'] = 1.
    for row in summary:
        harmonic = row['error_type']
        term = samples['magnets']['m']['field_errors'][harmonic][0]
        source_term = source['magnets']['m']['field_errors'][harmonic][0]
        signs = term['signs']
        assert signs['beam'] == 'beam' and signs['region'] == signs['aperture_region'] == 'ARC12'
        assert signs['aperture'] == aperture and signs['beam_direction'] == direction
        assert signs['systematic_factor'] == signs['aperture_factor'] * signs['frame_factor']
        assert signs['random_factor'] == signs['systematic_factor']
        assert term['source_random'] == source_term['random']
        assert term['source_systematic'] == source_term['systematic']
        assert term['systematic'] == source_term['systematic'] * signs['systematic_factor']
        assert term['random'] == source_term['random'] * signs['random_factor']
        assert term['random_sigma'] == source_term['random_sigma']
        assert row['signs'] == signs
        assert row['source_random'] == term['source_random']
    # A second installation uses the captured clean main, with no new controls
    # or double sign conversion. Its own source realization is retained.
    first = line.get_table(attr=True)
    controls = errors.error_knob_names(line)
    errors.install_errors(line, definitions, membership(order),
                          magnet_bore_mapping=bore_map(aperture, direction))
    second = line.get_table(attr=True)
    nominal = before['elements']['m']['knl']
    for n in range(5):
        for skew in ('', 's'):
            baseline = nominal[n] if not skew and n < len(nominal) else 0.
            column = f'k{n}{skew}l'
            assert second[column, 'm'] - baseline == pytest.approx(
                2 * (first[column, 'm'] - baseline), abs=1e-15)
    assert errors.error_knob_names(line) == controls
    line['on_error_field'] = 0.
    path = tmp_path / 'signed.json'
    line.to_json(path)
    loaded = xt.load(path, with_progress=False)
    expected = errors.get_field_error_summary(line)
    restored = errors.get_field_error_summary(loaded)
    assert len(restored) == 2 * len(summary)
    assert sorted(restored, key=lambda row: row['error_type']) == sorted(expected, key=lambda row: row['error_type'])
    assert loaded.metadata['tuning_errors']['magnets']['m']['field_errors'] == (
        line.metadata['tuning_errors']['magnets']['m']['field_errors'])


@pytest.mark.parametrize('random_draw', [0., .17])
def test_full_conversion_matches_independent_physical_fields(random_draw, temp_context_default_func):
    """320 cases per draw: both carriers/apertures/directions/polarities, b/a1..5, references."""
    brho, radius, value = 5., .01, .7
    x, y = np.array([.003, -.002, .001, -.004]), np.array([.002, .001, -.003, -.001])
    magnet = xt.Multipole(knl=[0.] * 5, ksl=[0.] * 5)
    line = xt.Line(elements={'m': magnet})
    for main_harmonic, aperture, reverse, polarity, kind, n, reference in product(
            (1, 2), (1, 2), (False, True), (-1, 1), ('b', 'a'), range(1, 6), ('live', 'initial')):
        main_order, m = main_harmonic - 1, n - 1
        main_source = polarity * (.02 if main_harmonic == 1 else .2)
        charge = -1 if reverse else 1
        main_local = ((-1) ** main_harmonic if reverse else 1) * main_source
        direction = 'counterclockwise' if reverse else 'clockwise'
        signs = field_error_signs(aperture, f'{kind}{n}', main_order, direction)
        line.particle_ref = xt.Particles(p0c=brho * c, q0=charge, mass0=xt.ELECTRON_MASS_EV)
        term = field_terms(dict(systematic=value * signs['systematic_factor'], units='1e-4',
                                reference=reference), f'{kind}{n}', radius, 3.)[0]
        term['random'] = random_draw * signs['random_factor']
        main = dict(order=main_order, strength=main_local, initial_strength=main_local,
                    integrated=True, is_skew=False)
        coefficients = field_error_coefficients(line, 'm', term, main_order, main)
        delta = ((coefficients['systematic'] + coefficients['random'])
                 * (main_local if coefficients['relative_array'] else 1.))
        magnet.knl[:] = magnet.ksl[:] = 0.
        magnet.knl[main_order] = main_local
        array = magnet.knl if kind == 'b' else magnet.ksl
        array[m] += delta
        particles = xt.Particles(p0c=brho * c, q0=charge, mass0=xt.ELECTRON_MASS_EV, x=x, y=y)
        magnet.track(particles)

        # Physical mirror/reversal, independently of the project sign helper.
        # Each independent reference realization contains its mean and signed draw.
        epsilon = (value + random_draw) * 1e-4 * (1 if kind == 'b' else 1j)
        def source_field(w):
            return brho * main_source / factorial(main_order) * (w**main_order + epsilon * radius**(main_order-m) * w**m)
        w = x + 1j * y
        w_source = -np.conj(w) if reverse else w
        field = (source_field(w_source) if aperture == 2
                 else (-1)**main_order * np.conj(source_field(-np.conj(w_source))))
        if reverse:
            field = np.conj(field)
        normalized = field / (charge * brho)
        np.testing.assert_allclose(particles.px, -normalized.real, rtol=2e-13, atol=1e-17)
        np.testing.assert_allclose(particles.py, normalized.imag, rtol=2e-13, atol=1e-17)


@pytest.mark.parametrize('direction', ['clockwise', 'counterclockwise'])
def test_independent_draws_receive_the_same_reference_conversion_as_the_mean(direction):
    names = ['qA', 'qB', 'qC']
    line = xt.Line(elements={name: xt.Multipole(knl=[0., .3]) for name in names})
    definition = dict(truncation=2.5, field_error_defaults=dict(reference_radius=.01, units='1e-4'),
        field_errors=[dict(elements=names, harmonics=dict(a2=dict(systematic=1., random_sigma=.5)))])
    local = errors.sample_errors(line, definition, {}, seed=17)
    definition['field_error_defaults']['reference_frame'] = 'aperture_2_clockwise'
    mapping = {name: dict(region='ARC12' if name == 'qA' else 'ARC23',
                          aperture=2 if name == 'qA' else 1) for name in names}
    bores = dict(beam_name='beam', beam_direction=direction, magnets=mapping)
    samples = errors.sample_errors(line, definition, {}, seed=17, magnet_bore_mapping=bores)
    frame = 1 if direction == 'clockwise' else -1
    original_draws = []
    for name in names:
        term = samples['magnets'][name]['field_errors']['a2'][0]
        draw = local['magnets'][name]['field_errors']['a2'][0]['random']
        original_draws.append(draw)
        assert term['source_random'] == draw
        factor = frame * (1 if name == 'qA' else -1)
        assert term['random'] == factor * draw
        assert term['systematic'] == factor
        assert term['random_sigma'] == .5
    assert len(set(original_draws)) == 3
    errors.install_magnet_field_errors(line, samples)
    saved = line.metadata['tuning_errors']
    assert len(saved['field_settings']) == 2  # Separate apertures, shared settings for qB and qC.
    rows = errors.get_field_error_summary(line)
    assert [row['source_random'] for row in rows] == original_draws
    for name, row in zip(names, rows, strict=True):
        draw, = saved['magnets'][name]['field_errors']['a2']
        assert 'source_random' not in draw and 'signs' not in draw
        assert row['signs']['aperture'] == mapping[name]['aperture']
    rows[1]['signs']['aperture'] = 99
    assert errors.get_field_error_summary(line)[1]['signs']['aperture'] == 1


@pytest.mark.parametrize('mean', [0., 1., -.7])
@pytest.mark.parametrize('aperture,direction', [
    (1, 'clockwise'), (2, 'clockwise'),
    (1, 'counterclockwise'), (2, 'counterclockwise')])
def test_nonzero_mean_and_deviation_form_one_converted_error(mean, aperture, direction):
    line = xt.Line(elements={'m': xt.Multipole(knl=[0., .3])})
    definitions = recipe(1)
    definitions['field_errors'][0]['harmonics'] = {
        'a2': dict(systematic=mean, random_sigma=.5)}
    samples = errors.sample_errors(line, definitions, {}, seed=42,
        magnet_bore_mapping=bore_map(aperture, direction, region='ARC23'))
    term = samples['magnets']['m']['field_errors']['a2'][0]
    factor = term['signs']['systematic_factor']
    expected = factor * (mean + term['source_random'])
    assert term['source_systematic'] == mean
    assert term['random_sigma'] == .5
    assert term['signs']['random_factor'] == factor
    assert term['systematic'] + term['random'] == pytest.approx(expected)
    errors.install_magnet_field_errors(line, samples)
    line['on_error_field'] = 1.
    assert line.get_table(attr=True)['k1sl', 'm'] == pytest.approx(1e-4 * .3 * expected)


@pytest.mark.parametrize('patch,message', [
    ({'systematic_sign': 'alternating_arcs'}, 'Do not combine'),
    ({'b_ref': 2.}, 'without b_ref'),
    ({'error_category': 'absolute', 'b_ref': 2.}, 'relative bN/aN'),
    ({'reference_frame': 'guess'}, 'reference_frame must be'),
])
def test_invalid_or_double_conversions_are_explicit(patch, message):
    with pytest.raises(ValueError, match=message):
        field_terms(dict({'reference_frame': 'aperture_2_clockwise'}, **patch), 'b3', .01, 3.)


def test_direct_strength_and_field_only_inputs_do_not_silently_convert():
    with pytest.raises(ValueError, match='relative bN/aN'):
        field_terms(dict(reference_frame='aperture_2_clockwise'), 'k2', .01, 3.)
    line = xt.Line(elements={'m': xt.Multipole(knl=[0., .3])})
    with pytest.raises(ValueError, match='beam and region mapping'):
        errors.sample_field_errors(line, [dict(elements=['m'], error_type='b3',
                                              reference_frame='aperture_2_clockwise')])


@pytest.mark.parametrize('strengths,skew,message', [
    ([0., 0., .3], False, 'normal dipole.*normal quadrupole'),
    ([0., .3], True, 'requires a normal dipole or quadrupole'),
])
def test_other_carriers_do_not_receive_an_unreviewed_symmetry(strengths, skew, message):
    settings = dict(ksl=strengths) if skew else dict(knl=strengths)
    line = xt.Line(elements={'m': xt.Multipole(**settings)})
    with pytest.raises(ValueError, match=message):
        errors.sample_errors(line, recipe(len(strengths)-1), membership(1),
                             magnet_bore_mapping=bore_map(1, 'clockwise'))


def test_unknown_beam_direction_is_not_assumed_clockwise():
    with pytest.raises(ValueError, match='beam_direction must be'):
        field_error_signs(1, 'b3', 0, 'unknown')


@pytest.mark.parametrize('order', [0, 1])
def test_converted_overrides_and_missing_assignments_are_not_ignored(order):
    line = xt.Line(elements={'m': xt.Multipole(knl=[.3] if order == 0 else [0., .3])})
    definitions = recipe(order, frame='line')
    definitions['element_error_overrides'] = {'m': {'field': {
        'b3': {'reference_frame': 'aperture_2_clockwise'}}}}
    with pytest.raises(ValueError, match='requires magnet_bore_mapping'):
        errors.sample_errors(line, definitions, membership(order))
    with pytest.raises(ValueError, match='No magnet bore'):
        empty = dict(beam_name='beam', beam_direction='clockwise', magnets={})
        errors.sample_errors(line, definitions, membership(order), magnet_bore_mapping=empty)
    samples = errors.sample_errors(line, definitions, membership(order),
                                   magnet_bore_mapping=bore_map(1, 'counterclockwise'))
    assert 'signs' in samples['magnets']['m']['field_errors']['b3'][0]
    assert 'signs' not in samples['magnets']['m']['field_errors']['a3'][0]


def test_current_field_recipe_declares_group_units_and_reviewed_frames():
    folder = Path(__file__).resolve().parents[1] / 'model_definitions/LCC_108.4.0/z/errors'
    definitions = read_yaml(folder / 'fccee_z_errors.yaml')
    assert definitions['field_error_defaults']['reference_frame'] == 'line'
    assert 'units' not in definitions['field_error_defaults']
    for entry in definitions['field_errors']:
        assert entry['units'] == '1e-4'
        converted = bool({'arc_quadrupole', 'arc_dipole'} & set(entry['magnet_categories']))
        assert entry.get('reference_frame', 'line') == ('aperture_2_clockwise' if converted else 'line')
        assert all('systematic_sign' not in values for values in entry['harmonics'].values())
    assert 'magnetic_centre_errors' not in definitions  # b1/a1 carry the magnetic-centre error.


@pytest.mark.parametrize('direction', ['clockwise', 'counterclockwise'])
@pytest.mark.parametrize('mode,qf,qd', [
    # Each operating point's QF and QD ranges for b1, ΔG (b2) and b3, respectively.
    ('z', [(-249, -125), (-27.8, 18.8), (-14.51, -6.51)], [(-210, -88), (-23, 16.2), (-12.43, -4.43)]),
    ('w', [(-186, -66), (-19.5, 14.7), (-11.13, -3.13)], [(-168, -48), (-17.2, 13.3), (-10.10, -2.10)]),
    ('h', [(-142, -24), (-14.3, 12.1), (-8.71, -.71)], [(-136, -18), (-13.6, 12), (-8.35, -.35)]),
    ('t', [(-134, -16), (-13.5, 12.1), (-8.28, -.28)], [(-138, -20), (-14.9, 13.1), (-8.48, -.48)]),
])
def test_arc_manufacturing_fields_reproduce_each_modes_reported_bounds(mode, qf, qd, direction):
    folder = Path(__file__).resolve().parents[1] / 'model_definitions/LCC_108.4.0' / mode / 'errors'
    recipe = read_yaml(folder / f'fccee_{mode}_errors.yaml')
    assert 'magnetic_centre_errors' not in recipe
    line = xt.Line(elements={'qf': xt.Quadrupole(length=1., k1=.2), 'qd': xt.Quadrupole(length=1., k1=-.2),
                             'sf': xt.Sextupole(length=1., k2=.3), 'sd': xt.Sextupole(length=1., k2=-.3)})
    mapping = {n.upper(): [dict(region='ARC12', circuit='c', elements=[n], category=category)]
               for n, category in [('qf', 'arc_quadrupole'), ('qd', 'arc_quadrupole'),
                                   ('sf', 'arc_sextupole'), ('sd', 'arc_sextupole')]}
    bores = dict(beam_name='beam', beam_direction=direction,
                 magnets={n: dict(region='ARC12', aperture=2) for n in ('qf', 'qd')})
    sampled = errors.sample_errors(line, recipe, mapping, magnet_bore_mapping=bores)
    for name in mapping:
        record = sampled['magnets'][name.lower()]
        assert 'magnetic_centre' not in record
        if name in ('QF', 'QD'):
            limits = dict(zip(('b1', 'b2', 'b3'), qf if name == 'QF' else qd))
            symmetric = dict(a1=23, a2=12, a3=2, b4=3, a4=3, b5=.5, a5=.5)
        else:
            limits = {}
            symmetric = dict(b1=41.5, a1=41.4, b2=20.3, a2=20.1, b3=8.86, a3=3.18,
                             b4=5, a4=5, b5=1, a5=1)
        limits.update({harmonic: (-bound, bound) for harmonic, bound in symmetric.items()})
        assert record['field_errors'].keys() == limits.keys()
        for harmonic, bounds in limits.items():
            term, = record['field_errors'][harmonic]
            assert term['reference_radius'] == .01 and term['units'] == '1e-4'
            assert term['error_category'] == 'relative' and term['reference'] == 'live'
            width = term['random_sigma'] * (1 if int(harmonic[1:]) < 4 else 3)
            mean = term.get('source_systematic', term['systematic'])
            assert (mean - width, mean + width) == pytest.approx(bounds)

    errors.install_magnet_field_errors(line, sampled)
    line['on_error_field_random'] = 0.
    line['on_error_field'] = 1.
    strengths = line.get_table(attr=True)
    direction_sign = 1 if direction == 'clockwise' else -1  # Relative b1 in bore 2.
    for name, ranges in [('qf', qf), ('qd', qd)]:
        b1 = sum(ranges[0]) / 2
        expected_k0l = direction_sign * b1 * 1e-4 * .01 * line[name].k1 * line[name].length
        assert strengths['k0l', name] == pytest.approx(expected_k0l)
        assert line[name].shift_x == line[name].shift_y == 0.
