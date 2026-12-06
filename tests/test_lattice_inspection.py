"""Adjacency candidates come from geometry and leave the lattice unchanged."""

import numpy as np
import pytest
import xtrack as xt

from lattice_preparation.circuits_and_families import find_consecutive_elements, _inventory


@pytest.mark.parametrize('element_type', ['Sextupole', 'Quadrupole', 'Bend'])
def test_touching_runs_allow_thin_inserts_and_stop_at_finite_gaps(
        temp_context_default_func, element_type):
    magnet = getattr(xt, element_type)
    line = xt.Line(
        elements=[magnet(length=1.), xt.Marker(), xt.Multipole(knl=[0.]),
                  magnet(length=2.), magnet(length=.5), xt.Drift(length=.2),
                  magnet(length=.4), xt.Drift(length=.1),
                  magnet(length=.6), magnet(length=.7), xt.Marker()],
        element_names=['a', 'marker', 'thin', 'b', 'c', 'gap1',
                       'd', 'gap2', 'e', 'f', 'end_marker'])
    original = line.get_table(attr=True)
    names = list(line.element_names)
    metadata = line.metadata.copy()

    runs = find_consecutive_elements(line, element_type)

    assert runs == [['a', 'b', 'c'], ['e', 'f']]
    assert list(line.element_names) == names
    assert line.metadata == metadata
    current = line.get_table(attr=True)
    for field in ('s', 'length', 'k0l', 'k1l', 'k2l'):
        np.testing.assert_array_equal(current[field], original[field])


@pytest.mark.parametrize('sextupoles', [0, 1])
def test_absent_or_isolated_elements_produce_no_run(temp_context_default_func, sextupoles):
    elements = [xt.Drift(length=1.)]
    if sextupoles:
        elements.append(xt.Sextupole(length=.3))
    line = xt.Line(elements=elements)
    assert find_consecutive_elements(line, 'Sextupole') == []


@pytest.mark.parametrize('kind', ['RBend', 'Quadrupole', 'Sextupole'])
def test_touching_copies_remain_independent_magnets(kind, tmp_path):
    element = getattr(xt, kind)
    settings = {'RBend': dict(angle=.01), 'Quadrupole': dict(k1=.2),
                'Sextupole': dict(k2=.3)}[kind]
    settings['length_straight' if kind == 'RBend' else 'length'] = 1.
    line = xt.Line(elements={f'm.{i}': element(**settings) for i in range(3)})
    path = tmp_path / 'touching_magnets.json'
    line.to_json(path)
    line = xt.load(path, with_progress=False)
    before = line.to_dict()
    _, groups = _inventory(line)
    assert [g['names'] for g in groups] == [['m.0'], ['m.1'], ['m.2']]
    np.testing.assert_equal(line.to_dict(), before)


def test_touching_generic_magnets_keep_their_different_orders():
    line = xt.Line(elements={
        'm.0': xt.Multipole(length=1., isthick=True, knl=[0., .1], main_order=1),
        'm.1': xt.Multipole(length=1., isthick=True, knl=[0., 0., .1], main_order=2)})
    _, groups = _inventory(line)
    assert [(g['names'], g['order']) for g in groups] == [(['m.0'], 1), (['m.1'], 2)]


def test_real_slices_resolve_to_one_parent_with_its_full_span(tmp_path):
    line = xt.Line(elements={'q': xt.Quadrupole(length=2., k1=.2)})
    line.slice_thick_elements(slicing_strategies=[xt.Strategy(slicing=xt.Teapot(3))])
    path = tmp_path / 'sliced_quad.json'
    line.to_json(path)
    line = xt.load(path, with_progress=False)
    before = line.to_dict()
    _, groups = _inventory(line, element_names=['q'])
    assert len(groups) == 1
    assert groups[0]['names'] == ['q'] and groups[0]['order'] == 1
    assert groups[0]['s'] == 0. and groups[0]['end'] == 2. and groups[0]['centre'] == 1.
    np.testing.assert_equal(line.to_dict(), before)


def test_zero_multipole_is_retained_without_a_main_order():
    line = xt.Line(elements={'arbitrary_name': xt.Multipole(knl=[0.])})
    _, groups = _inventory(line)
    assert groups[0]['names'] == ['arbitrary_name']
    assert groups[0]['order'] is None
    line.metadata['magnet_definitions'] = {'arbitrary_name': {'main_order': 3}}
    _, groups = _inventory(line)
    assert groups[0]['order'] == 3



def test_ambiguous_multipole_remains_available_without_an_invented_order():
    line = xt.Line(elements={'m': xt.Multipole(knl=[.01, .3])})
    before = line.to_dict()
    _, groups = _inventory(line)
    assert groups[0]['names'] == ['m'] and groups[0]['order'] is None
    np.testing.assert_equal(line.to_dict(), before)
