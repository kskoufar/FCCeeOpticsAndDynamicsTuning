"""Physical field modes, references and selectors, independent of the LCC recipe."""

from copy import deepcopy
from types import SimpleNamespace

import numpy as np
import pytest
from scipy.constants import c
import xpart as xp
import xtrack as xt

from lattice_preparation import errors
from lattice_preparation.circuits_and_families import has_installed_field_errors, main_field
from lattice_preparation.errors import select_field_elements


def quadrupole(k1=.2):
    line = xt.Line(elements={'q': xt.Quadrupole(length=1.5, k1=k1)})
    line.particle_ref = xp.Particles(p0c=100 * c, q0=1., mass0=xp.ELECTRON_MASS_EV)
    return line


def install_and_enable_fields(line, samples):
    errors.install_magnet_field_errors(line, samples)
    summary = errors.get_field_error_summary(line)
    line['on_error_field'] = 1.
    return summary


def test_shared_settings_preserve_independent_draws_and_inline_records(tmp_path):
    line = xt.Line(elements={'q1': xt.Quadrupole(length=1., k1=.2),
                             'q2': xt.Quadrupole(length=1., k1=-.3)})
    rule = dict(elements=['q1', 'q2'], error_type='b3', systematic=2., random_sigma=1., units='1e-4')
    samples = errors.sample_field_errors(line, [rule])
    before = deepcopy(samples)
    errors.install_magnet_field_errors(line, samples)
    assert samples == before
    saved = line.metadata['tuning_errors']
    assert 'assumptions' not in saved
    setting, = saved['field_settings']
    assert setting['units'] == '1e-4' and setting['random_sigma'] == 1.
    assert setting['harmonic'] == 'b3' and setting['reference_radius_m'] == .01
    assert setting['prescription_index'] is None and setting['prescription_name'] is None
    assert not {'error_type', 'reference_radius', 'definition', 'name'} & setting.keys()
    rows = errors.get_field_error_summary(line)
    assert rows[0]['error_type'] == 'b3' and rows[0]['reference_radius'] == .01
    assert rows[0]['random'] != rows[1]['random']
    assert [row['reference_strength'] for row in rows] == pytest.approx([.2, -.3])
    for name, magnet in saved['magnets'].items():
        assert not {'names', 'arc_index', 'girder'} & magnet.keys()
        draw, = magnet['field_errors']['b3']
        assert draw['setting'] == 0
        assert draw['random'] == samples['magnets'][name]['field_errors']['b3'][0]['random']
        assert set(draw) == {'setting', 'random'}
        assert magnet['field_reference_strength'] == line[name].k1

    # A later installation on an earlier line can contain both storage formats.
    q1 = saved['magnets']['q1']
    first = q1['field_errors']['b3'][0]
    first.update(reference_strength=q1.pop('field_reference_strength'),
                 systematic_integrated=rows[0]['systematic_integrated'],
                 random_integrated=rows[0]['random_integrated'])
    assert errors.get_field_error_summary(line) == rows
    del first['setting']
    first.update(samples['magnets']['q1']['field_errors']['b3'][0],
                 status='applied', target_array=setting['target_array'])
    path = tmp_path / 'mixed.json.gz'
    line.to_json(path)
    loaded = xt.load(path)
    assert errors.get_field_error_summary(loaded) == rows
    assert all(has_installed_field_errors(loaded, name) for name in ('q1', 'q2'))


@pytest.mark.parametrize('harmonic, category, gain', [
    ('b3', 'relative', 60.), ('a3', 'relative', 60.),
    ('k2', 'relative', .3), ('k2s', 'relative', .3),
    ('b3', 'absolute', 600.), ('a3', 'absolute', 600.),
    ('k2', 'absolute', 1.5), ('k2s', 'absolute', 1.5)])
@pytest.mark.parametrize('fixed, random', [(1., 0.), (0., 1.), (1., 1.), (.4, .7)])
def test_field_modes_and_components(harmonic, category, gain, fixed, random):
    line = quadrupole()
    rule = dict(elements=['q'], error_type=harmonic, error_category=category,
                systematic=2e-4, random_sigma=1e-4)
    if category == 'absolute' and harmonic[0] in ('a', 'b'):
        rule['b_ref'] = 2.
    samples = errors.sample_field_errors(line, [rule])
    # Supply a known realization to isolate conversion from random sampling.
    samples['magnets']['q']['field_errors'][harmonic][0]['random'] = 1e-4
    summary = install_and_enable_fields(line, samples)
    assert not {'slide', 'measurement_sigmas'} & samples.keys()
    assert not {'slide', 'measurement_sigmas'} & line.metadata['tuning_errors'].keys()
    line['on_error_field_systematic'] = fixed
    line['on_error_field_random'] = random
    skew = harmonic.startswith('a') or harmonic.endswith('s')
    column = 'k2sl' if skew else 'k2l'
    assert line.get_table(attr=True)[column, 'q'] == pytest.approx(gain * (fixed * 2e-4 + random * 1e-4))
    assert summary[0]['status'] == 'applied'
    assert 'field_error_summary' not in line.metadata['tuning_errors']
    line['on_error_field'] = 0.
    assert line.get_table(attr=True)[column, 'q'] == 0.


@pytest.mark.parametrize('reference, after', [('live', .024), ('initial', .012)])
def test_live_and_initial_relative_references(reference, after, tmp_path):
    line = quadrupole()
    line['base_k1'] = .2
    line.ref['q'].k1 = line.ref['base_k1']
    samples = errors.sample_field_errors(line, [dict(elements='q', error_type='b3', reference=reference,
                                                     systematic=2., units='1e-4')])
    summary = install_and_enable_fields(line, samples)
    assert summary[0]['systematic_integrated'] == pytest.approx(.012)
    assert line.get_table(attr=True)['k2l', 'q'] == pytest.approx(.012)
    path = tmp_path / 'field_errors.json'
    line.to_json(path)
    loaded = xt.load(path, with_progress=False)
    loaded['base_k1'] = .4
    assert loaded.get_table(attr=True)['k2l', 'q'] == pytest.approx(after)
    assert errors.get_field_error_summary(loaded) == summary
    loaded['on_error_field_systematic'] = 0.
    assert loaded.get_table(attr=True)['k2l', 'q'] == 0.


@pytest.mark.parametrize('category', ['relative', 'absolute'])
@pytest.mark.parametrize('reference', ['live', 'initial'])
@pytest.mark.parametrize('harmonic', ['b3', 'a3'])
@pytest.mark.parametrize('b_ref', [0., 2.])
def test_external_reference_field_is_independent_of_main_strength(category, reference, harmonic, b_ref):
    line = quadrupole()
    samples = errors.sample_field_errors(line, [dict(elements='q', error_type=harmonic, error_category=category,
                                                     reference=reference, b_ref=b_ref, systematic=2e-4)])
    summary = install_and_enable_fields(line, samples)
    column = 'k2sl' if harmonic == 'a3' else 'k2l'
    # epsilon * b_ref * 2! / (B_rho * reference_radius^2), integrated over 1.5 m.
    expected = 2e-4 * b_ref * 2 / (100. * .01**2) * 1.5
    assert summary[0]['reference'] == 'external'
    assert summary[0]['systematic_integrated'] == pytest.approx(expected)
    assert 'field_reference_strength' not in line.metadata['tuning_errors']['magnets']['q']
    assert line.get_table(attr=True)[column, 'q'] == pytest.approx(expected)
    line['q'].k1 = .8
    assert line.get_table(attr=True)[column, 'q'] == pytest.approx(expected)


@pytest.mark.parametrize('standalone', [True, False])
def test_external_field_failure_leaves_line_ready_for_retry(standalone):
    line = xt.Line(elements={'q': xt.Quadrupole(length=1., k1=.2)})
    recipe = dict(truncation=2.5, field_error_defaults=dict(reference_radius=.01),
                  field_errors=[dict(elements=['q'], error_category='absolute', harmonics=dict(
                      k2=dict(systematic=.001),
                      a3=dict(systematic=1e-4, units='fraction', b_ref=2.)))])

    def install():
        if standalone:
            samples = errors.sample_errors(line, recipe, {})
            errors.install_magnet_field_errors(line, samples)
        else:
            errors.install_errors(line, recipe, {})

    before = deepcopy(line.to_dict())
    with pytest.raises(ValueError, match='reference particle'):
        install()
    np.testing.assert_equal(line.to_dict(), before)

    line.particle_ref = xp.Particles(p0c=100 * c, q0=-1., mass0=xp.ELECTRON_MASS_EV)
    for installations in (1, 2):
        install()
        line['on_error_field'] = 1.
        assert line['q'].knl[2] == pytest.approx(installations * .001)
        # The electron's signed rigidity is -100 T m.
        assert line['q'].ksl[2] == pytest.approx(installations * -.04)


@pytest.mark.parametrize('harmonic, expected', [('k2', .0003), ('b3', .12)])
def test_absolute_errors_apply_to_zero_main_field(harmonic, expected):
    line = quadrupole(k1=0.)
    samples = errors.sample_field_errors(line, [dict(elements='q', error_type=harmonic, error_category='absolute',
                                                     b_ref=2., systematic=2e-4)])
    summary = install_and_enable_fields(line, samples)
    assert summary[0]['status'] == 'applied'
    assert line.get_table(attr=True)['k2l', 'q'] == pytest.approx(expected)


def test_live_zero_reference_can_be_excited_later():
    line = quadrupole(k1=0.)
    samples = errors.sample_field_errors(line, [dict(elements='q', error_type='b3', reference='live', systematic=2e-4)])
    summary = install_and_enable_fields(line, samples)
    assert summary[0]['status'] == 'applied'
    assert line.get_table(attr=True)['k2l', 'q'] == 0.
    line['q'].k1 = .2
    assert line.get_table(attr=True)['k2l', 'q'] == pytest.approx(.012)
    assert errors.get_field_error_summary(line) == summary
    assert summary[0]['reference_strength'] == summary[0]['systematic_integrated'] == 0.


def test_initial_zero_reference_is_reported_without_inventing_a_reference():
    line = quadrupole(k1=0.)
    samples = errors.sample_field_errors(line, [dict(elements='q', error_type='b3', systematic=2e-4)])
    summary = install_and_enable_fields(line, samples)
    assert summary[0]['status'] == 'skipped_no_main_field'
    assert not has_installed_field_errors(line, 'q')
    assert line.get_table(attr=True)['k2l', 'q'] == 0.


@pytest.mark.parametrize('integrated, expected', [(None, .0015), (False, .0015), (True, .001)])
def test_absolute_integrated_and_gradient_input(integrated, expected):
    line = quadrupole()
    samples = errors.sample_field_errors(line, [dict(elements='q', error_type='k2', error_category='absolute',
                                                     integrated=integrated, systematic=.001, random_sigma=0.)])
    install_and_enable_fields(line, samples)
    assert line.get_table(attr=True)['k2l', 'q'] == pytest.approx(expected)


@pytest.mark.parametrize('integrated, field_integral', [(False, .2), (True, .1), (None, .2)])
def test_external_reference_length_on_a_two_metre_magnet(integrated, field_integral):
    line = quadrupole()
    line['q'].length = 2.
    rule = dict(elements='q', error_type='b1', error_category='absolute',
                b_ref=.1, integrated=integrated, systematic=.001, units='fraction')
    samples = errors.sample_field_errors(line, [rule])
    install_and_enable_fields(line, samples)
    # For b1, the kick is the fractional coefficient times the field integral divided by rigidity.
    assert line['q'].knl[0] == pytest.approx(.001 * field_integral / 100.)


def test_legacy_field_units_apply_only_to_b_and_a_coefficients():
    line = xt.Line(elements={'q': xt.Quadrupole(length=2., k1=.2)})
    entries = [dict(elements=['q'], harmonics=dict(
        b3=dict(systematic=1.), k1s=dict(systematic=.25),
        k2s=dict(error_category='absolute', integrated=False, systematic=1.)))]
    definitions = dict(truncation=2.5, field_error_defaults=dict(reference_radius=.01, units='1e-4'),
                       field_errors=entries)
    errors.install_errors(line, definitions, {})
    line['on_error_field'] = 1.
    assert {row['error_type']: row['units'] for row in errors.get_field_error_summary(line)} == {
        'b3': '1e-4', 'k1s': 'native', 'k2s': 'native'}
    table = line.get_table(attr=True)
    assert table['k2l', 'q'] == pytest.approx(.008)  # b3 at 10 mm.
    assert table['k1sl', 'q'] == pytest.approx(.1)  # 25% of the main k1 L.
    assert table['k2sl', 'q'] == pytest.approx(2.)  # 1 m^-3 over 2 m.


@pytest.mark.parametrize('units, value', [('1e-4', 10.), ('fraction', .001)])
def test_explicit_relative_k_units_and_absolute_native_term_add(units, value):
    line = quadrupole()
    entry = dict(elements=['q'], units=units, harmonics=dict(k1s=[
        dict(systematic=value),
        dict(error_category='absolute', integrated=True, units='native', systematic=.2)]))
    definitions = dict(truncation=2.5, field_error_defaults=dict(reference_radius=.01), field_errors=[entry])
    errors.install_errors(line, definitions, {})
    line['on_error_field'] = 1.
    assert line.get_table(attr=True)['k1sl', 'q'] == pytest.approx(.001 * (.2 * 1.5) + .2)


@pytest.mark.parametrize('level', ['group', 'harmonic', 'element'])
@pytest.mark.parametrize('units', ['fraction', '1e-4'])
def test_absolute_k_rejects_relative_units_before_installation(level, units):
    line = quadrupole()
    term = dict(error_category='absolute', systematic=1.)
    group = dict(elements=['q'], harmonics=dict(k2=term))
    override = {}
    definitions = dict(truncation=2.5, field_error_defaults=dict(reference_radius=.01), field_errors=[group],
                       element_error_overrides={'q': {'field': {'k2': override}}})
    {'group': group, 'harmonic': term, 'element': override}[level]['units'] = units
    with pytest.raises(ValueError, match='native'):
        errors.install_errors(line, definitions, {})
    assert 'tuning_errors' not in line.metadata
    assert line.get_table(attr=True)['k2l', 'q'] == 0.


def test_thin_absolute_field_and_orders_above_the_old_limit():
    line = xt.Line(elements={'oct': xt.Multipole(knl=[0., 0., 0., .17], main_order=3)})
    samples = errors.sample_field_errors(line, [dict(elements='oct', error_type='k6s', error_category='absolute',
                                                     systematic=.003)])
    install_and_enable_fields(line, samples)
    assert line['oct'].ksl[6] == .003
    line['on_error_field_systematic'] = 0.
    assert line['oct'].ksl[6] == 0.


def test_relative_and_absolute_contributions_share_a_harmonic_but_have_separate_switches():
    line = quadrupole()
    rules = [dict(elements='q', error_type='b3', reference='live', systematic=2e-4, switch='relative_part'),
             dict(elements='q', error_type='b3', error_category='absolute', b_ref=2.,
                  systematic=1e-4, switch='absolute_part')]
    samples = errors.sample_field_errors(line, rules)
    summary = install_and_enable_fields(line, samples)
    assert len(summary) == 2
    assert line.get_table(attr=True)['k2l', 'q'] == pytest.approx(.072)
    line['absolute_part'] = 0.
    line['q'].k1 = .4
    assert line.get_table(attr=True)['k2l', 'q'] == pytest.approx(.024)
    line['absolute_part'] = 1.
    assert line.get_table(attr=True)['k2l', 'q'] == pytest.approx(.084)


def test_initial_reference_is_captured_before_other_errors_change_the_lowest_field():
    rules = [dict(elements='oct', error_type='b2', systematic=1e-4),
             dict(elements='oct', error_type='b3', systematic=2e-4)]
    lines = []
    for definitions in [rules, list(reversed(rules))]:
        line = xt.Line(elements={'oct': xt.Multipole(knl=[0., 0., 0., .17], main_order=3)})
        samples = errors.sample_field_errors(line, definitions)
        summary = install_and_enable_fields(line, samples)
        assert all(row['main_order'] == 3 and row['main_harmonic'] == 'b4' for row in summary)
        lines.append(line)
    np.testing.assert_array_equal(lines[0]['oct'].knl, lines[1]['oct'].knl)


def test_field_selectors_use_names_patterns_types_and_deduplicate_thin_parents():
    line = quadrupole()
    assert select_field_elements(line, ['q', 'q']) == ['q']
    assert select_field_elements(line, ['Quadrupole', 'q.*']) == ['q']
    line.slice_thick_elements(slicing_strategies=[xt.Strategy(slicing=xt.Teapot(3))])
    assert select_field_elements(line, ['Quadrupole', 'q.*']) == ['q']
    samples = errors.sample_field_errors(line, [dict(elements='Quadrupole', error_type='k1',
                                                     error_category='absolute', systematic=.001)])
    summary = install_and_enable_fields(line, samples)
    assert len(summary) == 1 and summary[0]['element_name'] == 'q'
    assert line['q'].knl[1] == pytest.approx(.0015)


def test_field_selectors_only_address_magnets_placed_on_the_selected_line():
    env = xt.Environment()
    for name in ('q', 'q_other', 'q_template'):
        env.new(name, xt.Quadrupole, length=1., k1=.2)
    line = env.new_line(components=['q', 'q'])
    other = env.new_line(components=['q_other'])
    for name in ('q_other', 'q_template'):
        with pytest.raises(ValueError, match='absent from the selected line'):
            select_field_elements(line, ['q', name])
    selectors = ['q::1', '^q.*$', 'Quadrupole']
    assert select_field_elements(line, selectors) == ['q']
    samples = errors.sample_field_errors(line, [dict(elements=selectors, error_type='k1', error_category='absolute',
                                                     systematic=.001)])
    install_and_enable_fields(line, samples)
    assert line['q'].knl[1] == pytest.approx(.001)
    assert other['q_other'].knl[1] == 0


@pytest.mark.parametrize('level', ['root', 'defaults', 'group', 'harmonic', 'override'])
def test_recipe_reports_misspelled_keys_before_sampling(level):
    line = quadrupole()
    rule = dict(magnet_categories=['arc_sextupole'], harmonics={'b3': {}})
    recipe = dict(truncation=3., field_error_defaults=dict(reference_radius=.01), field_errors=[rule],
                  element_error_overrides={'q': {'field': {'b3': {}}}})
    target = dict(root=recipe, defaults=recipe['field_error_defaults'], group=rule,
                  harmonic=rule['harmonics']['b3'], override=recipe['element_error_overrides']['q']['field']['b3'])
    target[level]['random_sigam'] = 1.
    with pytest.raises(ValueError, match='unknown key .*random_sigam'):
        errors.sample_errors(line, recipe, {})


def test_recipe_counts_include_empty_prescriptions_and_respect_exclusions(capsys):
    line = quadrupole()
    mapping = {'Q': [dict(circuit='Q1', category='custom_quad', elements=['q'], region='ARC')]}
    rules = [dict(name='selected twice', elements=['q'], magnet_categories=['custom_quad'],
                  harmonics=dict(b3={})),
             dict(magnet_categories=['ip_to_fd_octupole'], harmonics=dict(b3={}))]
    recipe = dict(truncation=3., field_error_defaults=dict(reference_radius=.01), field_errors=rules)
    counts = errors.sample_errors(line, recipe, mapping)['selection_counts']
    assert counts['field_errors'] == [dict(name='selected twice', count=1), dict(name=None, count=0)]
    errors.print_error_selection_counts(counts)
    assert capsys.readouterr().out.splitlines()[-1].split() == ['field_errors[1]', '0']
    recipe['excluded_elements'] = ['q']
    assert errors.sample_errors(line, recipe, mapping)['selection_counts']['field_errors'][0]['count'] == 0
    rules[0]['magnet_categories'].append('arc_quadrupol')
    with pytest.raises(ValueError, match='Unknown magnet_categories: arc_quadrupol'):
        errors.sample_errors(line, recipe, mapping)


def test_field_sampling_is_reproducible_bounded_and_does_not_change_inputs():
    line = quadrupole()
    rules = [dict(elements='q', error_type='b3', systematic=.002, random_sigma=.001,
                  truncation=.5)]
    original = deepcopy(rules)
    before = line.to_dict()
    first = errors.sample_field_errors(line, rules, seed=42)
    second = errors.sample_field_errors(line, rules, seed=42)
    assert first == second and rules == original
    np.testing.assert_equal(line.to_dict(), before)
    value = first['magnets']['q']['field_errors']['b3'][0]['random']
    assert 0 < abs(value) <= .0005


@pytest.mark.parametrize('level', ['harmonic', 'element'])
def test_invalid_field_truncation_override_stops_before_drawing(level, monkeypatch):
    line = quadrupole()
    term = dict(random_sigma=.001)
    patch = {}
    settings = term if level == 'harmonic' else patch
    settings['truncation'] = np.nan
    recipe = dict(truncation=2.5, field_error_defaults=dict(reference_radius=.01),
                  field_errors=[dict(elements=['q'], harmonics=dict(b3=term))],
                  element_error_overrides={'q': {'field': {'b3': patch}}})
    monkeypatch.setattr(errors, 'truncated_normal', lambda *_: pytest.fail('Unexpected random draw'))
    with pytest.raises(ValueError, match='truncation'):
        errors.install_errors(line, recipe, {})
    assert 'tuning_errors' not in line.metadata


@pytest.mark.parametrize('key', ['random_sigma', 'reference_radius', 'integrated'])
@pytest.mark.parametrize('level, value, location', [
    ('defaults', -1., 'field_error_defaults'),
    ('group', np.nan, 'field_errors[0]'),
    ('harmonic', np.inf, 'field_errors[0].harmonics.b3[1]'),
    ('element', -np.inf, "element_error_overrides['q'].field.b3[1]"),
])
def test_invalid_field_setting_identifies_its_recipe_entry(key, level, value, location, monkeypatch):
    line = quadrupole()
    defaults, term, patch = dict(reference_radius=.01), {}, {}
    # The group overrides the default, and even an unmatched harmonic must be checked.
    elements = [] if level == 'harmonic' else ['q']
    group = dict(elements=elements, random_sigma=.001, reference_radius=.02, integrated=False,
                 harmonics=dict(b3=[{}, term]))
    recipe = dict(truncation=2.5, field_error_defaults=defaults,
                  field_errors=[group], element_error_overrides={'q': {'field': {'b3': [{}, patch]}}})
    settings = {'defaults': defaults, 'group': group, 'harmonic': term, 'element': patch}
    settings[level][key] = value
    monkeypatch.setattr(errors, 'truncated_normal', lambda *_: pytest.fail('Unexpected random draw'))
    with pytest.raises(ValueError, match=key) as caught:
        errors.install_errors(line, recipe, {})
    assert f'{location}.{key}' in str(caught.value)
    assert 'tuning_errors' not in line.metadata and 'on_error_field' not in line.vars


@pytest.mark.parametrize('key', ['truncation', 'reference_radius'])
def test_field_only_checks_default_even_when_the_rule_overrides_it(key):
    rule = dict(elements='q', error_type='b3', truncation=.5, reference_radius=.02)
    with pytest.raises(ValueError, match=key):
        errors.sample_field_errors(quadrupole(), [rule], **{key: 0.})


def test_invalid_recipe_radius_stops_before_sampling_even_with_a_harmonic_override(monkeypatch):
    line = quadrupole()
    term = dict(reference_radius=.02, random_sigma=.001)
    recipe = dict(truncation=2.5, field_error_defaults=dict(reference_radius=-.01),
                  field_errors=[dict(elements=['q'], harmonics=dict(b3=term))])
    monkeypatch.setattr(errors, 'truncated_normal', lambda *_: pytest.fail('Unexpected random draw'))
    with pytest.raises(ValueError, match=r'field_error_defaults\.reference_radius'):
        errors.install_errors(line, recipe, {})
    assert 'tuning_errors' not in line.metadata and 'on_error_field' not in line.vars


@pytest.mark.parametrize('level', ['group', 'harmonic', 'element'])
def test_relative_b3_can_take_its_radius_locally(level):
    line = quadrupole()
    term = dict(systematic=.001)
    group = dict(elements=['q'], harmonics=dict(b3=term))
    override = {}
    recipe = dict(truncation=2.5, field_errors=[group], element_error_overrides=override)
    if level == 'element':
        override['q'] = dict(field=dict(b3=dict(reference_radius=.02)))
    elif level == 'group':
        group['reference_radius'] = .02
    else:
        term['reference_radius'] = .02
    metadata = errors.install_errors(line, recipe, {})
    assert metadata['installations'][0]['reference_radius_m'] is None
    line['on_error_field'] = 1.
    assert line.get_table(attr=True)['k2l', 'q'] == pytest.approx(.03)


def test_only_field_conversions_with_a_radius_power_require_a_radius():
    line = quadrupole()
    harmonics = dict(b2=dict(systematic=.001), b1=dict(b_ref=2., systematic=.001),
                     k2=dict(error_category='absolute', systematic=.001), k2s=dict(systematic=.001))
    recipe = dict(truncation=2.5, field_errors=[dict(elements=['q'], harmonics=harmonics)])
    harmonics['a3'] = dict(systematic=.001)
    with pytest.raises(ValueError, match='a3 needs reference_radius'):
        errors.install_errors(line, recipe, {})
    assert 'tuning_errors' not in line.metadata
    del harmonics['a3']
    errors.install_errors(line, recipe, {})
    line['on_error_field'] = 1.
    table = line.get_table(attr=True)
    assert table['k1l', 'q'] == pytest.approx(.3 * 1.001)
    assert table['k0l', 'q'] == pytest.approx(1.5 * .001 * 2. / 100.)
    assert table['k2l', 'q'] == pytest.approx(1.5 * .001)
    assert table['k2sl', 'q'] == pytest.approx(.3 * .001)


def test_relative_b3_and_a3_use_their_declared_radii():
    line = quadrupole()
    entry = dict(elements=['q'], harmonics=dict(
        b3=dict(systematic=.001), a3=dict(systematic=.001, reference_radius=.04)))
    recipe = dict(truncation=2.5, field_error_defaults=dict(reference_radius=.02),
                  field_errors=[entry])
    metadata = errors.install_errors(line, recipe, {})
    line['on_error_field'] = 1.
    assert metadata['installations'][0]['reference_radius_m'] == .02
    # For a quadrupole, k2 L = 2 * (k1 L) * b3 / reference_radius, and likewise for a3.
    table = line.get_table(attr=True)
    assert table['k2l', 'q'] == pytest.approx(2 * .2 * 1.5 * .001 / .02)
    assert table['k2sl', 'q'] == pytest.approx(2 * .2 * 1.5 * .001 / .04)


@pytest.mark.parametrize('key, value', [
    ('truncation', np.nan), ('random_sigma', -1.), ('random_sigma', True),
    ('random_sigma', '0.001'), ('random_sigma', None),
    ('reference_radius', True), ('reference_radius', '0.02'), ('reference_radius', None),
    ('integrated', 'false'), ('integrated', 'true'), ('integrated', 'null'),
    ('integrated', 0), ('integrated', 1),
])
def test_field_only_checks_later_rule_before_first_draw(key, value, monkeypatch):
    rules = [dict(elements='q', error_type='b3', random_sigma=.001),
             {'elements': 'q', 'error_type': 'a4', key: value}]
    monkeypatch.setattr(errors, 'truncated_normal', lambda *_: pytest.fail('Unexpected random draw'))
    with pytest.raises(ValueError, match=rf'a4\.{key}'):
        errors.sample_field_errors(quadrupole(), rules)


def test_truncated_normal_checks_its_cut_before_using_the_rng():
    rng = SimpleNamespace(normal=lambda: pytest.fail('Unexpected random draw'))
    with pytest.raises(ValueError, match='truncation'):
        errors.truncated_normal(rng, np.nan)


def test_infinite_truncation_preserves_the_full_gaussian_draw():
    seed = 755  # The first standard Gaussian draw lies below -4.
    rule = dict(elements='q', error_type='b3', random_sigma=.001)
    sample = errors.sample_field_errors(quadrupole(), [rule], seed=seed, truncation=np.inf)
    term = sample['magnets']['q']['field_errors']['b3'][0]
    assert term['random'] == .001 * np.random.default_rng(seed).normal()


def test_empty_selection_and_nonmagnetic_initial_reference_are_reported():
    line = xt.Line(elements={'drift': xt.Drift(length=1.)})
    samples = errors.sample_field_errors(line, [dict(elements='Quadrupole', error_type='b3', systematic=1e-4)])
    assert install_and_enable_fields(line, samples) == []
    second = xt.Line(elements={'drift': xt.Drift(length=1.)})
    samples = errors.sample_field_errors(second, [dict(elements='drift', error_type='b3', systematic=1e-4)])
    summary = install_and_enable_fields(second, samples)
    assert summary[0]['status'] == 'skipped_no_main_field'


@pytest.mark.parametrize('settings, message', [
    ({'error_category': 'wrong'}, 'error_category'),
    ({'reference': 'wrong'}, 'reference'),
    ({'units': 'wrong'}, 'units'),
    ({'reference_radius': 0.}, 'reference_radius'),
    ({'error_category': 'absolute'}, 'b_ref')])
def test_field_settings_do_not_silently_change_physical_conventions(settings, message):
    line = quadrupole()
    rule = dict(elements='q', error_type='b3', **settings)
    with pytest.raises(ValueError, match=message):
        errors.sample_field_errors(line, [rule])


@pytest.mark.parametrize('reference', ['live', 'initial'])
def test_existing_dipole_does_not_replace_quadrupole_reference(reference, tmp_path):
    line = quadrupole()
    line['q'].knl[0] = 1e-5
    path = tmp_path / 'quad_with_dipole.json'
    line.to_json(path)
    line = xt.load(path, with_progress=False)
    samples = errors.sample_field_errors(line, [dict(elements='q', error_type='b2',
                                                     reference=reference, systematic=.01)])
    summary = install_and_enable_fields(line, samples)
    assert summary[0]['main_order'] == 1
    assert summary[0]['main_harmonic'] == 'b2'
    assert line.get_table(attr=True)['k1l', 'q'] == pytest.approx(.303)
    line['q'].k1 = .4
    expected_error = .006 if reference == 'live' else .003
    assert line.get_table(attr=True)['k1l', 'q'] == pytest.approx(.6 + expected_error)
    assert line['q'].knl[0] == 1e-5


@pytest.mark.parametrize('reference', ['live', 'initial'])
@pytest.mark.parametrize('skew', [False, True])
def test_generic_multipole_uses_declared_component_with_other_orders(reference, skew, tmp_path):
    main = [0., 0., 0., -.17]
    line = xt.Line(elements={'m': xt.Multipole(
        knl=[1e-5, 0., 0., 0.] if skew else [1e-5, 0., 0., -.17],
        ksl=main if skew else [0.], main_order=3, main_is_skew=skew)})
    line.particle_ref = xp.Particles(p0c=45.6e9, mass0=xp.ELECTRON_MASS_EV, q0=1.)
    path = tmp_path / 'mixed_fields.json'
    line.to_json(path)
    line = xt.load(path, with_progress=False)
    harmonic = 'a4' if skew else 'b4'
    samples = errors.sample_field_errors(line, [dict(elements='m', error_type=harmonic,
                                                     reference=reference, systematic=.01)])
    summary = install_and_enable_fields(line, samples)
    assert summary[0]['main_order'] == 3
    assert summary[0]['main_harmonic'] == ('a4' if skew else 'b4')
    column = 'k3sl' if skew else 'k3l'
    assert line.get_table(attr=True)[column, 'm'] == pytest.approx(-.1717)
    line['on_error_field'] = 0.
    assert line.get_table(attr=True)[column, 'm'] == pytest.approx(-.17)


def test_ambiguous_generic_multipole_requires_model_information():
    line = xt.Line(elements={'m': xt.Multipole(knl=[1e-5, 0., 0., .17])})
    rule = dict(elements='m', error_type='b4', systematic=.01)
    with pytest.raises(ValueError, match='main_order'):
        errors.sample_field_errors(line, [rule])
    line.metadata['magnet_definitions'] = {'m': {'main_order': 3}}
    samples = errors.sample_field_errors(line, [rule])
    install_and_enable_fields(line, samples)
    assert line.get_table(attr=True)['k3l', 'm'] == pytest.approx(.1717)


def test_zero_generic_multipole_can_take_absolute_errors_without_main_field():
    line = xt.Line(elements={'m': xt.Multipole(knl=[0.])})
    samples = errors.sample_field_errors(line, [dict(elements='m', error_type='k2',
                                                     error_category='absolute', systematic=.003)])
    summary = install_and_enable_fields(line, samples)
    assert line['m'].knl[2] == .003
    assert summary[0]['main_order'] is None


@pytest.mark.parametrize('reference', ['initial', 'live'])
def test_zero_generic_multipole_needs_an_order_only_for_a_live_reference(reference):
    line = xt.Line(elements={'m': xt.Multipole(knl=[0.])})
    samples = errors.sample_field_errors(line, [dict(elements='m', error_type='b3',
                                                     reference=reference, systematic=.01)])
    if reference == 'live':
        with pytest.raises(ValueError, match='main_order'):
            install_and_enable_fields(line, samples)
    else:
        rows = install_and_enable_fields(line, samples)
        assert rows[0]['status'] == 'skipped_no_main_field'
        assert all(value == 0. for value in line['m'].knl)


def test_single_skew_order_is_inferred_before_live_errors_are_added():
    line = xt.Line(elements={'m': xt.Multipole(knl=[0.], ksl=[0., .3])})
    samples = errors.sample_field_errors(line, [dict(elements='m', error_type='a2',
                                                     reference='live', systematic=.01)])
    install_and_enable_fields(line, samples)
    assert line['m'].main_order == 1 and line['m'].main_is_skew
    assert line.get_table(attr=True)['k1sl', 'm'] == pytest.approx(.303)



def sample_rules(line, rules, api):
    if api == 'field_only':
        return errors.sample_field_errors(line, rules)
    entries = []
    for rule in rules:
        settings = {k: v for k, v in rule.items() if k not in ('elements', 'error_type')}
        entries.append(dict(elements=[rule['elements']], harmonics={rule['error_type']: settings}))
    definitions = dict(truncation=3., field_error_defaults=dict(reference_radius=.01), field_errors=entries)
    return errors.sample_errors(line, definitions, {})


@pytest.mark.parametrize('api', ['field_only', 'common'])
@pytest.mark.parametrize('kind', ['Quadrupole', 'Multipole'])
@pytest.mark.parametrize('skew', [False, True])
@pytest.mark.parametrize('reverse', [False, True])
@pytest.mark.parametrize('relative_input', ['field', 'gradient', 'gradient_with_b_ref'])
def test_live_and_absolute_main_errors_add_independently(
        api, kind, skew, reverse, relative_input, tmp_path):
    if kind == 'Quadrupole':
        magnet = xt.Quadrupole(length=1., main_is_skew=skew)
    else:
        magnet = xt.Multipole(knl=[0., 0.], main_order=1, main_is_skew=skew)
    line = xt.Line(elements={'m': magnet, 'd': xt.Drift(length=1.)})
    line['base_strength'] = .3
    if kind == 'Quadrupole':
        setattr(line.ref['m'], 'k1s' if skew else 'k1', line.ref['base_strength'])
    else:
        array = line.ref['m'].ksl if skew else line.ref['m'].knl
        array[1] = line.ref['base_strength']
    harmonic = ('a2' if skew else 'b2') if relative_input == 'field' else ('k1s' if skew else 'k1')
    rules = [dict(elements='m', error_type=harmonic, reference='live',
                  systematic=.1, switch='relative_part'),
             dict(elements='m', error_type='k1s' if skew else 'k1',
                  error_category='absolute', integrated=True, systematic=.02, switch='absolute_part')]
    if relative_input == 'gradient_with_b_ref':
        rules[0]['b_ref'] = 2.  # Direct k inputs use the main strength, not b_ref.
    samples = sample_rules(line, list(reversed(rules)) if reverse else rules, api)
    errors.install_magnet_field_errors(line, samples)
    summary = errors.get_field_error_summary(line)
    assert sum(row['systematic_integrated'] for row in summary) == pytest.approx(.05)
    column = 'k1sl' if skew else 'k1l'
    for family_scale in (0., .5, 1.):
        line['on_error_field'] = family_scale
        assert line.get_table(attr=True)[column, 'm'] == pytest.approx(.3 + family_scale * .05)
    line['absolute_part'] = 0.
    assert line.get_table(attr=True)[column, 'm'] == pytest.approx(.33)
    line['absolute_part'] = 1.
    line['relative_part'] = 0.
    assert line.get_table(attr=True)[column, 'm'] == pytest.approx(.32)
    line['relative_part'] = 1.
    path = tmp_path / 'independent_errors.json'
    line.to_json(path)
    loaded = xt.load(path, with_progress=False)
    loaded['base_strength'] = .6
    assert loaded.get_table(attr=True)[column, 'm'] == pytest.approx(.68)
    loaded['base_strength'] = 0.
    assert loaded.get_table(attr=True)[column, 'm'] == pytest.approx(.02)


def test_field_summary_preserves_each_installation_when_main_order_changes(tmp_path):
    line = xt.Line(elements={'m': xt.Multipole(knl=[0., .2, .4], main_order=1)})
    rule = dict(elements='m', error_type='b3', reference='live', units='1e-4', systematic=2.)
    for order in (1, 2):
        line.metadata['magnet_definitions'] = {'m': dict(main_order=order)}
        samples = errors.sample_field_errors(line, [rule], reference_radius=.01)
        errors.install_magnet_field_errors(line, samples)
    path = tmp_path / 'changed_order.json'
    line.to_json(path)
    rows = errors.get_field_error_summary(xt.load(path))
    assert [r['reference_strength'] for r in rows] == [.2, .4]
    # b3 uses the quadrupole conversion 2/R first, then the sextupole's own strength.
    assert [r['systematic_integrated'] for r in rows] == pytest.approx([.008, .00008])


def test_live_and_initial_main_errors_keep_separate_references():
    line = xt.Line(elements={'m': xt.Multipole(knl=[0., .3], main_order=1)})
    line['base_strength'] = .3
    line.ref['m'].knl[1] = line.ref['base_strength']
    samples = errors.sample_field_errors(line, [dict(elements='m', error_type='b2', reference='initial', systematic=.1),
                             dict(elements='m', error_type='b2', reference='live', systematic=.1)])
    install_and_enable_fields(line, samples)
    assert line.get_table(attr=True)['k1l', 'm'] == pytest.approx(.36)
    line['base_strength'] = .6
    assert line.get_table(attr=True)['k1l', 'm'] == pytest.approx(.69)


@pytest.mark.parametrize('main_order', [2, 3])
@pytest.mark.parametrize('skew', [False, True])
def test_mixed_live_and_absolute_errors_follow_the_family_switch(main_order, skew, tmp_path):
    line = xt.Line(elements={'m': xt.Multipole(
        knl=[0.] * (main_order + 1), main_order=main_order, main_is_skew=skew)})
    line['base_strength'] = .3
    array = line.ref['m'].ksl if skew else line.ref['m'].knl
    array[main_order] = line.ref['base_strength']
    suffix = 's' if skew else ''
    rules = []
    for order in (0, main_order, 4):
        rules.append(dict(elements='m', error_type=f'k{order}{suffix}', reference='live', systematic=.1))
        rules.append(dict(elements='m', error_type=f'k{order}{suffix}', error_category='absolute',
                          integrated=True, systematic=.02))
    samples = errors.sample_field_errors(line, rules)
    install_and_enable_fields(line, samples)
    path = tmp_path / 'mixed_errors.json'
    line.to_json(path)
    line = xt.load(path, with_progress=False)
    for strength in (.3, .6, 0.):
        line['base_strength'] = strength
        for fraction in (0., .25, .5, 1.):
            line['on_error_field'] = fraction
            table = line.get_table(attr=True)
            assert table[f'k0{suffix}l', 'm'] == pytest.approx(fraction * (.1 * strength + .02))
            assert table[f'k{main_order}{suffix}l', 'm'] == pytest.approx(strength + fraction * (.1 * strength + .02))
            assert table[f'k4{suffix}l', 'm'] == pytest.approx(fraction * (.1 * strength + .02))
    line['on_error_field'] = 0.
    assert line.get_table(attr=True)[f'k0{suffix}l', 'm'] == 0.


@pytest.mark.parametrize('category', ['relative', 'absolute'])
def test_exact_slice_names_apply_once_to_parent(category, tmp_path):
    line = quadrupole()
    line.slice_thick_elements(slicing_strategies=[xt.Strategy(slicing=xt.Teapot(3))])
    path = tmp_path / 'slice_selection.json'
    line.to_json(path)
    line = xt.load(path, with_progress=False)
    assert select_field_elements(line, ['q..0', 'q..1', 'q']) == ['q']
    assert select_field_elements(line, ['q..0', 'Quadrupole', 'q.*']) == ['q']
    samples = errors.sample_field_errors(line, [dict(elements=['q..0', 'q..1'], error_type='k1',
                                                     error_category=category, systematic=.001)])
    summary = install_and_enable_fields(line, samples)
    assert len(summary) == 1 and summary[0]['element_name'] == 'q'
    assert summary[0]['status'] == 'applied'
    expected = .3 * .001 if category == 'relative' else 1.5 * .001
    assert sum(line.get_table(attr=True).k1l) == pytest.approx(.3 + expected)


@pytest.mark.parametrize('api', ['field_only', 'common'])
@pytest.mark.parametrize('external', [False, True])
def test_absolute_errors_need_no_main_order_for_a_mixed_multipole(api, external, tmp_path):
    line = xt.Line(elements={'m': xt.Multipole(knl=[.01, .3]), 'd': xt.Drift(length=1.)})
    line.particle_ref = xp.Particles(p0c=100 * c, q0=1., mass0=xp.ELECTRON_MASS_EV)
    path = tmp_path / 'ambiguous_absolute.json'
    line.to_json(path)
    line = xt.load(path, with_progress=False)
    rule = dict(elements='m', error_type='b3' if external else 'k2',
                error_category='absolute', systematic=.001)
    if external:
        rule['b_ref'] = 2.
    samples = sample_rules(line, [rule], api)
    assert samples['groups'][0]['order'] is None
    errors.install_magnet_field_errors(line, samples)
    summary = errors.get_field_error_summary(line)
    line['on_error_field'] = 1.
    assert summary[0]['status'] == 'applied' and summary[0]['main_order'] is None
    assert line['m'].knl[2] == pytest.approx(.4 if external else .001)
    np.testing.assert_array_equal(line.get('m').knl[:2], [.01, .3])


@pytest.mark.parametrize('reference', ['live', 'initial'])
def test_common_relative_errors_still_require_main_order_for_mixed_multipole(reference):
    line = xt.Line(elements={'m': xt.Multipole(knl=[.01, .3]), 'd': xt.Drift(length=1.)})
    samples = sample_rules(line, [dict(elements='m', error_type='b3', reference=reference,
                                      systematic=.001)], 'common')
    with pytest.raises(ValueError, match='main_order'):
        errors.install_magnet_field_errors(line, samples)


def test_older_multi_element_records_keep_per_element_field_values():
    line = xt.Line(elements={n: xt.Quadrupole(length=1., k1=.3) for n in ('a', 'b')})
    samples = errors.sample_field_errors(line, [
        dict(elements='a', error_type='k1', error_category='absolute', systematic=.01),
        dict(elements='b', error_type='k1', error_category='absolute', systematic=.02)])
    records = samples['magnets']
    samples['groups'] = [dict(samples['groups'][0], names=['a', 'b'])]
    samples['magnets'] = {'a': dict(records['a'], names=['a', 'b'], element_errors=records)}
    errors.install_magnet_field_errors(line, samples)
    line['on_error_field'] = 1.
    assert line.get_table(attr=True)['k1l', 'a'] == pytest.approx(.31)
    assert line.get_table(attr=True)['k1l', 'b'] == pytest.approx(.32)


@pytest.mark.parametrize('api', ['field_only', 'common'])
@pytest.mark.parametrize('reference', ['live', 'initial'])
def test_gradient_b_ref_does_not_hide_an_ambiguous_main_order(api, reference):
    line = xt.Line(elements={'m': xt.Multipole(knl=[.01, .3]), 'd': xt.Drift(length=1.)})
    rule = dict(elements='m', error_type='k2', reference=reference, b_ref=2., systematic=.01)
    with pytest.raises(ValueError, match='main_order'):
        samples = sample_rules(line, [rule], api)
        errors.install_magnet_field_errors(line, samples)


@pytest.mark.parametrize('location', ['defaults', 'override'])
@pytest.mark.parametrize('reference', ['live', 'initial'])
@pytest.mark.parametrize('skew', [False, True])
def test_gradient_b_ref_in_defaults_or_overrides_keeps_the_lattice_reference(
        location, reference, skew, tmp_path):
    line = xt.Line(elements={'m': xt.Multipole(
        knl=[0., 0.], main_order=1, main_is_skew=skew), 'd': xt.Drift(length=1.)})
    line['base_strength'] = .3
    array = line.ref['m'].ksl if skew else line.ref['m'].knl
    array[1] = line.ref['base_strength']
    harmonic = 'k1s' if skew else 'k1'
    definitions = dict(truncation=3., field_error_defaults=dict(reference_radius=.01), field_errors=[
        dict(elements=['m'], harmonics={harmonic: dict(reference=reference, systematic=.1)}),
        dict(elements=['m'], harmonics={harmonic: dict(
            error_category='absolute', integrated=True, systematic=.02)})])
    if location == 'defaults':
        definitions['field_error_defaults']['b_ref'] = 2.
    else:
        definitions['element_error_overrides'] = {'m': {'field': {harmonic: [{'b_ref': 2.}, {}]}}}
    samples = errors.sample_errors(line, definitions, {})
    errors.install_magnet_field_errors(line, samples)
    summary = errors.get_field_error_summary(line)
    line['on_error_field'] = 1.
    assert summary[0]['reference'] == reference
    assert summary[1]['reference'] == 'absolute'
    column = 'k1sl' if skew else 'k1l'
    assert line.get_table(attr=True)[column, 'm'] == pytest.approx(.35)
    path = tmp_path / 'gradient_reference.json'
    line.to_json(path)
    line = xt.load(path, with_progress=False)
    line['base_strength'] = .6
    expected = .68 if reference == 'live' else .65
    assert line.get_table(attr=True)[column, 'm'] == pytest.approx(expected)


@pytest.mark.parametrize('api', ['field_only', 'common'])
@pytest.mark.parametrize('skew', [False, True])
def test_absolute_main_error_does_not_scale_existing_relative_fields(api, skew, tmp_path):
    line = xt.Line(elements={'m': xt.Multipole(
        knl=[0., 0.] if skew else [0., .3],
        ksl=[0., .3] if skew else [0.],
        knl_rel=[0., 0.] if skew else [0., .1],
        ksl_rel=[0., .1] if skew else [0.], main_order=1, main_is_skew=skew),
        'd': xt.Drift(length=1.)})
    path = tmp_path / 'existing_relative_input.json'
    line.to_json(path)
    line = xt.load(path, with_progress=False)
    rule = dict(elements='m', error_type='k1s' if skew else 'k1',
                error_category='absolute', integrated=True, systematic=.02)
    samples = sample_rules(line, [rule], api)
    errors.install_magnet_field_errors(line, samples)
    summary = errors.get_field_error_summary(line)
    column = 'k1sl' if skew else 'k1l'
    assert summary[0]['systematic_integrated'] == .02
    for family_scale in (0., .5, 1.):
        line['on_error_field'] = family_scale
        assert line.get_table(attr=True)[column, 'm'] == pytest.approx(.33 + family_scale * .02)


@pytest.mark.parametrize('api', ['field_only', 'common'])
@pytest.mark.parametrize('skew', [False, True])
@pytest.mark.parametrize('main_order', [0, 1, 2, 3])
@pytest.mark.parametrize('new_reference', [None, 'live', 'initial'])
def test_existing_relative_expressions_keep_their_reference(
        api, skew, main_order, new_reference, tmp_path):
    line = xt.Line(elements={'m': xt.Multipole(
        knl=[0.] * (main_order + 1), main_order=main_order, main_is_skew=skew),
        'd': xt.Drift(length=1.)})
    line.metadata['magnet_definitions'] = {'m': dict(main_order=main_order, main_is_skew=skew)}
    line['excitation'] = .3
    line['native_ratio'] = .1
    main_array = line.ref['m'].ksl if skew else line.ref['m'].knl
    other_array = line.ref['m'].knl if skew else line.ref['m'].ksl
    main_array[main_order] = line.ref['excitation']
    other_array[main_order] = .04
    line.extend_knl_rel_ksl_rel(order=4, element_names=['m'])
    relative_factors = {
        'knl': {main_order: 1., 4: 2.},
        'ksl': {main_order: -.5, 4: -1.}}
    if main_order != 0:
        relative_factors['knl'][0] = .25
        relative_factors['ksl'][0] = -.125
    for array_name, factors in relative_factors.items():
        for order, factor in factors.items():
            getattr(line.ref['m'], array_name + '_rel')[order] = factor * line.ref['native_ratio']
    path = tmp_path / 'native_relative_expressions.json'
    line.to_json(path)
    line = xt.load(path, with_progress=False)
    harmonic = f'k{main_order}' + ('s' if skew else '')
    rules = [dict(elements='m', error_type=harmonic, error_category='absolute',
                  integrated=True, systematic=.02, random_sigma=.01, switch='absolute_part')]
    if new_reference:
        rules.append(dict(elements='m', error_type=harmonic, reference=new_reference,
                          systematic=.05, switch='relative_part'))
    samples = sample_rules(line, rules, api)
    absolute_random = samples['magnets']['m']['field_errors'][harmonic][0]['random']
    errors.install_magnet_field_errors(line, samples)
    path = tmp_path / 'native_relative_prepared.json'
    line.to_json(path)
    line = xt.load(path, with_progress=False)

    # Input coefficients remain nominal; only the newly sampled terms use error switches.
    states = [(0., 1., 1., 1., 1.), (.5, 1., 1., 1., 1.), (.8, .25, .75, .6, .4)]
    for excitation, ratio in ((.3, .1), (0., -1.), (-.6, -1.)):
        line['excitation'] = excitation
        line['native_ratio'] = ratio
        for field, systematic, random, absolute_part, relative_part in states:
            line['on_error_field'] = field
            line['on_error_field_systematic'] = systematic
            line['on_error_field_random'] = random
            line['absolute_part'] = absolute_part
            if new_reference:
                line['relative_part'] = relative_part
            table = line.get_table(attr=True)
            for array_name, factors in relative_factors.items():
                suffix = 's' if array_name == 'ksl' else ''
                is_main_array = (array_name == 'ksl') == skew
                for order, factor in factors.items():
                    raw = (excitation if is_main_array else .04) if order == main_order else 0.
                    expected = raw + excitation * ratio * factor
                    if is_main_array and order == main_order:
                        added = absolute_part * (.02 * systematic + absolute_random * random)
                        if new_reference:
                            reference = excitation if new_reference == 'live' else .3
                            added += relative_part * .05 * reference * systematic
                        expected += field * added
                    assert table[f'k{order}{suffix}l', 'm'] == pytest.approx(expected, abs=1e-15)


@pytest.mark.parametrize('skew', [False, True])
def test_zero_valued_existing_relative_expression_remains_live(skew):
    line = xt.Line(elements={'m': xt.Multipole(
        knl=[0., 0.] if skew else [0., .3],
        ksl=[0., .3] if skew else [0.], main_order=1, main_is_skew=skew)})
    line['quality'] = 0.
    line.extend_knl_rel_ksl_rel(order=1, element_names=['m'])
    relative_array = line.ref['m'].ksl_rel if skew else line.ref['m'].knl_rel
    relative_array[1] = line.ref['quality']
    samples = errors.sample_field_errors(line, [dict(elements='m', error_type='k1s' if skew else 'k1',
                                                     error_category='absolute', integrated=True, systematic=.02)])
    install_and_enable_fields(line, samples)
    line['quality'] = -1.
    column = 'k1sl' if skew else 'k1l'
    assert line.get_table(attr=True)[column, 'm'] == pytest.approx(.02)
    line['quality'] = .1
    assert line.get_table(attr=True)[column, 'm'] == pytest.approx(.35)


@pytest.mark.parametrize('api', ['field_only', 'common'])
@pytest.mark.parametrize('declared_order', [None, 1])
@pytest.mark.parametrize('skew_reference', [False, True])
def test_existing_relative_fields_preserve_the_inputs_native_reference(
        api, declared_order, skew_reference, tmp_path):
    line = xt.Line(elements={'m': xt.Multipole(
        knl=[.01, .3], ksl=[.02, 0.], knl_rel=[0., .1],
        main_order=0, main_is_skew=skew_reference), 'd': xt.Drift(length=1.)})
    if declared_order is not None:
        line.metadata['magnet_definitions'] = {'m': dict(main_order=declared_order, main_is_skew=False)}
    path = tmp_path / 'native_and_design_reference.json'
    line.to_json(path)
    line = xt.load(path, with_progress=False)
    expected_quad = .3 + .1 * (.02 if skew_reference else .01)
    samples = sample_rules(line, [dict(elements='m', error_type='k0', error_category='absolute',
                                      integrated=True, systematic=.03)], api)
    errors.install_magnet_field_errors(line, samples)
    line['on_error_field'] = 1.
    assert line.get_table(attr=True)['k1l', 'm'] == pytest.approx(expected_quad)
    assert line.get_table(attr=True)['k0l', 'm'] == pytest.approx(.04)


@pytest.mark.parametrize('main_order', [1, 2])
@pytest.mark.parametrize('skew', [False, True])
def test_existing_relative_fields_preserve_nominal_tracking(main_order, skew, tmp_path):
    line = xt.Line(elements={'m': xt.Multipole(
        knl=[0.] * (main_order + 1), main_order=main_order, main_is_skew=skew),
        'd': xt.Drift(length=.4)})
    line['excitation'] = .3
    line['quality'] = .1
    array = line.ref['m'].ksl if skew else line.ref['m'].knl
    array[main_order] = line.ref['excitation']
    line.extend_knl_rel_ksl_rel(order=4, element_names=['m'])
    line.ref['m'].knl_rel[0] = .01 * line.ref['quality']
    line.ref['m'].knl_rel[4] = line.ref['quality']
    line.ref['m'].ksl_rel[main_order] = -.2 * line.ref['quality']
    line.particle_ref = xp.Particles(p0c=45.6e9, mass0=xp.ELECTRON_MASS_EV, q0=1.)
    path = tmp_path / 'tracking_input.json'
    line.to_json(path)
    baseline = xt.load(path, with_progress=False)
    line = xt.load(path, with_progress=False)
    samples = errors.sample_field_errors(line, [dict(elements='m', error_type=f'k{main_order}',
                                                     error_category='absolute', integrated=True, systematic=.02)])
    install_and_enable_fields(line, samples)
    line['on_error_field'] = 0.
    for excitation in (0., .2, .4):
        for model in (baseline, line):
            model['excitation'] = excitation
            model['quality'] = .2
        first = baseline.build_particles(x=[1e-3, -2e-3, 3e-3], y=[-1e-3, 1e-3, 2e-3])
        second = first.copy()
        baseline.track(first)
        line.track(second)
        for coordinate in ('x', 'px', 'y', 'py', 'zeta', 'delta'):
            np.testing.assert_allclose(getattr(first, coordinate), getattr(second, coordinate),
                                       rtol=2e-13, atol=1e-15)


@pytest.mark.parametrize('dependency', ['relative_entry', 'main_entry', 'raw_entry', 'repeated_field'])
def test_existing_field_to_field_expressions_keep_the_nominal_values(dependency, tmp_path):
    line = xt.Line(elements={'m': xt.Multipole(knl=[0., .3, 0.],
                                               knl_rel=[.01, .1, 0.], main_order=1)})
    line['excitation'] = .3
    line['quality'] = .1
    line.ref['m'].knl[1] = line.ref['excitation']
    line.ref['m'].knl_rel[1] = line.ref['quality']
    if dependency == 'relative_entry':
        line.ref['m'].knl_rel[2] = 2 * line.ref['m'].knl_rel[1]
    elif dependency == 'main_entry':
        line.ref['m'].knl_rel[2] = line.ref['quality'] / line.ref['m'].knl[1]
    elif dependency == 'repeated_field':
        line.ref['m'].knl[2] = (line.ref['quality'] * line.ref['m'].knl[1]
                                + line.ref['m'].knl[1] * line.ref['quality'])
    else:
        line.ref['m'].knl[2] = 2 * line.ref['m'].knl[1]
    path = tmp_path / 'linked_native_fields.json'
    line.to_json(path)
    baseline = xt.load(path, with_progress=False)
    line = xt.load(path, with_progress=False)
    samples = errors.sample_field_errors(line, [dict(elements='m', error_type='k1', error_category='absolute',
                                                     integrated=True, systematic=.02)])
    install_and_enable_fields(line, samples)
    path = tmp_path / 'linked_prepared_fields.json'
    line.to_json(path)
    line = xt.load(path, with_progress=False)
    for excitation, quality in ((.3, .1), (.6, .2)):
        for model in (baseline, line):
            model['excitation'] = excitation
            model['quality'] = quality
        before = baseline.get_table(attr=True)
        after = line.get_table(attr=True)
        assert after['k1l', 'm'] == pytest.approx(before['k1l', 'm'] + .02)
        for order in (0, 2):
            assert after[f'k{order}l', 'm'] == pytest.approx(before[f'k{order}l', 'm'])


@pytest.mark.parametrize('api', ['field_only', 'common'])
@pytest.mark.parametrize('reverse', [False, True])
@pytest.mark.parametrize('reference', ['live', 'initial'])
@pytest.mark.parametrize('skew', [False, True])
def test_absolute_and_relative_rules_use_one_model_main_definition(
        api, reverse, reference, skew, tmp_path):
    line = xt.Line(elements={'m': xt.Multipole(
        knl=[.01, 0.] if skew else [.01, .3], ksl=[0., .3] if skew else [0.]),
        'd': xt.Drift(length=1.)})
    line.metadata['magnet_definitions'] = {'m': dict(main_order=1, main_is_skew=skew)}
    path = tmp_path / 'declared_mixed_multipole.json'
    line.to_json(path)
    line = xt.load(path, with_progress=False)
    rules = [dict(elements='m', error_type='k2', error_category='absolute',
                  integrated=True, systematic=.001),
             dict(elements='m', error_type='a2' if skew else 'b2', reference=reference,
                  systematic=.01)]
    samples = sample_rules(line, list(reversed(rules)) if reverse else rules, api)
    assert samples['magnets']['m']['main_order'] == 1
    errors.install_magnet_field_errors(line, samples)
    summary = errors.get_field_error_summary(line)
    line['on_error_field'] = 1.
    assert all(row['main_order'] == 1 for row in summary)
    assert all(row['main_harmonic'] == ('a2' if skew else 'b2') for row in summary)
    column = 'k1sl' if skew else 'k1l'
    assert line.get_table(attr=True)[column, 'm'] == pytest.approx(.303)
    assert line.get_table(attr=True)['k2l', 'm'] == pytest.approx(.001)


@pytest.mark.parametrize('category', ['relative', 'absolute'])
def test_main_order_in_an_error_rule_requests_a_model_declaration(category):
    line = quadrupole()
    before = line.to_dict()
    rule = dict(elements='q', error_type='k2', error_category=category,
                main_order=1, systematic=.01)
    with pytest.raises(ValueError, match='magnet/model definition') as failure:
        errors.sample_field_errors(line, [rule])
    assert '1=quadrupole' in str(failure.value)
    np.testing.assert_equal(line.to_dict(), before)


@pytest.mark.parametrize('api', ['field_only', 'common'])
@pytest.mark.parametrize('main_order', [0, 1, 3, 4])
@pytest.mark.parametrize('skew', [False, True])
def test_inferred_original_order_survives_added_fields_and_json_reload(
        api, main_order, skew, tmp_path):
    line = xt.Line(elements={'m': xt.Multipole(
        knl=[0.] * (main_order + 1), main_is_skew=skew), 'd': xt.Drift(length=1.)})
    # The native order is left at its default, like the downloaded octupoles/decapoles.
    line['excitation'] = .3
    array = line.ref['m'].ksl if skew else line.ref['m'].knl
    array[main_order] = line.ref['excitation']
    path = tmp_path / 'clean_single_order.json'
    line.to_json(path)
    line = xt.load(path, with_progress=False)
    before = line.to_dict()
    rules = [dict(elements='m', error_type='k1' if main_order == 0 else 'k0',
                  error_category='absolute', integrated=True, systematic=.01),
             dict(elements='m', error_type='k0s' if main_order == 0 else 'k1s',
                  error_category='absolute', integrated=True, systematic=.02)]
    samples = sample_rules(line, rules, api)
    np.testing.assert_equal(line.to_dict(), before)
    record = samples['magnets']['m']
    assert record['main_order'] == main_order and record['main_is_skew'] == skew
    errors.install_magnet_field_errors(line, samples)
    summary = errors.get_field_error_summary(line)
    line['on_error_field'] = 1.
    expected_harmonic = ('a' if skew else 'b') + str(main_order + 1)
    assert all(row['main_order'] == main_order and row['main_harmonic'] == expected_harmonic
               for row in summary)
    path = tmp_path / 'prepared_multiple_orders.json'
    line.to_json(path)
    line = xt.load(path, with_progress=False)
    # The installed skew error must not turn a switched-off normal magnet into a skew one.
    line['excitation'] = 0.
    field = main_field(line, 'm', require_order=True)
    assert field['order'] == main_order
    assert field['is_skew'] == skew
    expected_main = .02 if skew and main_order in (0, 1) else 0.
    assert field['strength'] == 0.
    column = f'k{main_order}{"s" if skew else ""}l'
    assert line.get_table(attr=True)[column, 'm'] == pytest.approx(expected_main)


@pytest.mark.parametrize('api', ['field_only', 'common'])
def test_unknown_original_order_is_not_inferred_from_an_installed_error(api, tmp_path):
    line = xt.Line(elements={'m': xt.Multipole(knl=[0.]), 'd': xt.Drift(length=1.)})
    samples = sample_rules(line, [dict(elements='m', error_type='k2', error_category='absolute',
                                      integrated=True, systematic=.01)], api)
    assert samples['magnets']['m']['main_order'] is None
    errors.install_magnet_field_errors(line, samples)
    line['on_error_field'] = 1.
    path = tmp_path / 'originally_unknown.json'
    line.to_json(path)
    line = xt.load(path, with_progress=False)
    assert main_field(line, 'm') is None
    with pytest.raises(ValueError, match='original main field') as failure:
        main_field(line, 'm', require_order=True)
    message = str(failure.value)
    assert '0=dipole' in message and '1=quadrupole' in message and '2=sextupole' in message
    # A model declaration can supply the genuinely missing design information.
    line.metadata['magnet_definitions'] = {'m': dict(main_order=1, main_is_skew=False)}
    assert main_field(line, 'm', require_order=True)['order'] == 1


def test_older_prepared_metadata_does_not_trigger_inference_from_modified_strengths():
    line = xt.Line(elements={'m': xt.Multipole(knl=[0., 0., .01])})
    line.metadata['tuning_errors'] = {'magnets': {'m': dict(names=['m'])}}
    with pytest.raises(ValueError, match='Xsuite indexing'):
        main_field(line, 'm', require_order=True)


@pytest.mark.parametrize('order', [0, 1, 2, 3, 4])
@pytest.mark.parametrize('skew', [False, True])
def test_summary_uses_xsuite_main_order_and_a_separate_harmonic_label(order, skew):
    line = xt.Line(elements={'m': xt.Multipole(
        knl=[0.] * (order + 1) if skew else [0.] * order + [.3],
        ksl=[0.] * order + [.3] if skew else [0.], main_order=order, main_is_skew=skew)})
    samples = errors.sample_field_errors(line, [dict(elements='m', error_type='k5', error_category='absolute',
                                                     integrated=True, systematic=.001)])
    install_and_enable_fields(line, samples)
    row = errors.get_field_error_summary(line)[0]
    assert row['main_order'] == order
    assert row['main_harmonic'] == ('a' if skew else 'b') + str(order + 1)


@pytest.mark.parametrize('name, harmonic, column', [
    ('hcor_example', 'k0', 'k0l'),
    ('vcor_example', 'k0s', 'k0sl'),
    ('inj_kick_example', 'k0', 'k0l')])
@pytest.mark.parametrize('strength', [0., .002])
def test_correctors_and_kickers_accept_the_same_field_errors_in_both_samplers(
        name, harmonic, column, strength, tmp_path):
    magnet = xt.Multipole(knl=[0.] if harmonic == 'k0s' else [strength],
                          ksl=[strength] if harmonic == 'k0s' else [0.])
    line = xt.Line(elements={name: magnet, 'd': xt.Drift(length=1.)})
    path = tmp_path / 'corrector_input.json'
    line.to_json(path)
    prepared = []
    for api in ('common', 'field_only'):
        model = xt.load(path, with_progress=False)
        rule = dict(elements=name, error_type=harmonic, error_category='absolute',
                    integrated=True, systematic=.001, random_sigma=.0002)
        samples = sample_rules(model, [rule], api)
        assert list(samples['magnets']) == [name]
        errors.install_magnet_field_errors(model, samples)
        prepared.append((model, samples))
    terms = [dict(samples['magnets'][name]['field_errors'][harmonic][0])
             for model, samples in prepared]
    # The common API records YAML entry 0; the direct API has no YAML entry.
    assert terms[0].pop('definition') == 0
    assert terms[1].pop('definition') is None
    assert terms[0] == terms[1]
    random = terms[0]['random']
    for family_scale, systematic, random_factor in ((0., 1., 1.), (.5, 1., 1.), (1., .3, .7)):
        expected = strength + family_scale * (.001 * systematic + random * random_factor)
        for model, samples in prepared:
            model['on_error_field'] = family_scale
            model['on_error_field_systematic'] = systematic
            model['on_error_field_random'] = random_factor
            assert model.get_table(attr=True)[column, name] == pytest.approx(expected)
    output = tmp_path / 'corrector_prepared.json'
    prepared[0][0].to_json(output)
    reloaded = xt.load(output, with_progress=False)
    assert reloaded.get_table(attr=True)[column, name] == pytest.approx(expected)


@pytest.mark.parametrize('name', ['hcor_example', 'vcor_example', 'inj_kick_example'])
@pytest.mark.parametrize('excluded', [False, True])
def test_corrector_alignment_respects_only_requested_element_exclusions(name, excluded, tmp_path):
    line = xt.Line(elements={name: xt.Multipole(knl=[0.]), 'd': xt.Drift(length=1.)})
    path = tmp_path / 'alignment_input.json'
    line.to_json(path)
    line = xt.load(path, with_progress=False)
    definitions = dict(truncation=3., field_error_defaults=dict(reference_radius=.01),
                       excluded_elements=[name] if excluded else [],
                       magnet_misalignment_errors=[dict(elements=[name], axes=dict(
                           shift_x=dict(systematic=.0001), rot_s_rad=dict(systematic=.0002)))])
    samples = errors.sample_errors(line, definitions, {})
    assert (name in samples['magnets']) == (not excluded)
    errors.install_magnet_misalignment_errors(line, samples)
    line['on_error_alignment'] = 1.
    factor = 0. if excluded else 1.
    assert line[name].shift_x == pytest.approx(factor * .0001)
    assert line[name].rot_s_rad_no_frame == pytest.approx(factor * .0002)
    assert line[name].rot_s_rad == 0.
    line['on_error_alignment'] = 0.
    assert line[name].shift_x == line[name].rot_s_rad_no_frame == 0.


def test_zero_length_quadrupole_accepts_an_absolute_integrated_error(tmp_path):
    line = xt.Line(elements={'q': xt.Multipole(knl=[0., .3])})
    path = tmp_path / 'thin_quad.json'
    line.to_json(path)
    line = xt.load(path, with_progress=False)
    assert line.get_length() == 0.
    rule = dict(elements='q', error_type='k1', error_category='absolute',
                integrated=True, systematic=.01)
    sampled = sample_rules(line, [rule], 'common')
    errors.install_magnet_field_errors(line, sampled)
    line['on_error_field'] = 1.
    assert line.get_table(attr=True)['k1l', 'q'] == pytest.approx(.31)


@pytest.mark.parametrize('source', ['field', 'alignment', 'both'])
@pytest.mark.parametrize('mapped', [False, True])
def test_zero_length_sampling_matches_the_same_magnets_with_a_drift(source, mapped, tmp_path):
    definitions = dict(truncation=3., field_error_defaults=dict(reference_radius=.01))
    names = ['q1', 'q2']
    if source in ('field', 'both'):
        definitions['field_errors'] = [dict(elements=names, harmonics=dict(
            k1=dict(error_category='absolute', units='native', integrated=True,
                    systematic=.01, random_sigma=.002),
            k2s=dict(error_category='absolute', units='native', integrated=True,
                     systematic=-.02, random_sigma=.001)))]
    if source in ('alignment', 'both'):
        definitions['magnet_misalignment_errors'] = [dict(elements=names, axes=dict(
            shift_x=dict(systematic=.0001, random_sigma=.00002),
            rot_s_rad=dict(systematic=-.0002, random_sigma=.00001)))]
    mapping = {'Q': [dict(circuit='CQ', region='test', category='test_quadrupole',
                           elements=names)]} if mapped else {}
    models = []
    samples = []
    for label, drift in [('zero', False), ('positive', True)]:
        elements = {'q1': xt.Multipole(knl=[0., .3]), 'q2': xt.Multipole(knl=[0., -.2])}
        if drift:
            elements['d'] = xt.Drift(length=1.)
        model = xt.Line(elements=elements)
        path = tmp_path / f'{label}_input.json'
        model.to_json(path)
        model = xt.load(path, with_progress=False)
        before = model.to_dict()
        sampled = errors.sample_errors(model, definitions, mapping, seed=1234)
        np.testing.assert_equal(model.to_dict(), before)
        samples.append(sampled)
        errors.install_magnet_misalignment_errors(model, sampled)
        errors.install_magnet_field_errors(model, sampled)
        path = tmp_path / f'{label}_prepared.json'
        model.to_json(path)
        models.append(xt.load(path, with_progress=False))
    assert samples[0] == samples[1]
    category = 'test_quadrupole' if mapped else 'selected'
    assert all(row['category'] == category and row['arc_index'] == 0
               for row in samples[0]['magnets'].values())
    for family_scale, fixed, random in ((0., 1., 1.), (.5, 1., 1.), (1., .3, .7)):
        for model in models:
            for kind in ('field', 'alignment'):
                model[f'on_error_{kind}'] = family_scale
                model[f'on_error_{kind}_systematic'] = fixed
                model[f'on_error_{kind}_random'] = random
        first, second = [model.get_table(attr=True) for model in models]
        for name, strength in [('q1', .3), ('q2', -.2)]:
            for column in ('k1l', 'k2sl', 'shift_x', 'rot_s_rad_no_frame'):
                assert first[column, name] == pytest.approx(second[column, name])
            record = samples[0]['magnets'][name]
            if record['field_errors']:
                term = record['field_errors']['k1'][0]
                expected = strength + family_scale * (fixed * term['systematic'] + random * term['random'])
                assert first['k1l', name] == pytest.approx(expected)
            if record['alignment']:
                term = record['alignment']['shift_x']
                expected = family_scale * (fixed * term['systematic'] + random * term['random'])
                assert first['shift_x', name] == pytest.approx(expected)


@pytest.mark.parametrize('markers', [0, 8])
@pytest.mark.parametrize('systematic', [0., .01])
def test_zero_length_arc_signs_require_geometry_only_for_a_nonzero_systematic(
        markers, systematic):
    elements = {f'end_straight_start_ds_{i}': xt.Marker() for i in range(markers)}
    elements['q'] = xt.Multipole(knl=[0., .3])
    line = xt.Line(elements=elements)
    definitions = dict(truncation=3., field_error_defaults=dict(reference_radius=.01), field_errors=[dict(
        elements=['q'], harmonics=dict(k1=dict(error_category='absolute', units='native',
            integrated=True, systematic=systematic, random_sigma=.002, systematic_sign='alternating_arcs')))])
    if systematic:
        message = 'positive line length' if markers else 'Expected eight arc starts'
        before = line.to_dict()
        with pytest.raises(ValueError, match=message):
            errors.sample_errors(line, definitions, {})
        np.testing.assert_equal(line.to_dict(), before)
    else:
        sampled = errors.sample_errors(line, definitions, {})
        assert sampled['magnets']['q']['arc_index'] == 0
        assert sampled['magnets']['q']['field_errors']['k1'][0]['random'] != 0.


@pytest.mark.parametrize('markers', [0, 8])
def test_zero_length_magnetic_centre_signs_require_arc_geometry(markers):
    elements = {f'end_straight_start_ds_{i}': xt.Marker() for i in range(markers)}
    elements['q'] = xt.Multipole(knl=[0., .3])
    line = xt.Line(elements=elements)
    mapping = {'Q': [dict(circuit=None, region=None, category='arc_quadrupole', elements=['q'])]}
    definitions = dict(truncation=3., field_error_defaults=dict(reference_radius=.01), magnetic_centre_errors=dict(
        arc_quadrupole=dict(shift_x=dict(systematic=.000033))))
    message = 'positive line length' if markers else 'Expected eight arc starts'
    with pytest.raises(ValueError, match=message):
        errors.sample_errors(line, definitions, mapping)


def test_valid_arc_indices_are_preserved_for_element_overrides():
    elements = {}
    for i in range(8):
        elements[f'end_straight_start_ds_{i}'] = xt.Marker()
        elements[f'd{i}'] = xt.Drift(length=1.)
        elements[f'q{i}'] = xt.Multipole(knl=[0., .3])
    line = xt.Line(elements=elements)
    names = [f'q{i}' for i in range(8)]
    definitions = dict(truncation=3., field_error_defaults=dict(reference_radius=.01), field_errors=[dict(
        elements=names, harmonics=dict(k1=dict(error_category='absolute', units='native',
                                              integrated=True, systematic=.01)))],
        element_error_overrides={'q0': {'field': {'k1': {'systematic_sign': 'alternating_arcs'}}}})
    sampled = errors.sample_errors(line, definitions, {})
    # Thin quads lie just before the following marker; the final one wraps to arc 0.
    assert [sampled['magnets'][name]['arc_index'] for name in names] == [1, 2, 3, 4, 5, 6, 7, 0]
    assert sampled['magnets']['q0']['field_errors']['k1'][0]['systematic'] == -.01


def test_unknown_zero_multipole_accepts_explicit_absolute_errors_and_alignment():
    line = xt.Line(elements={'idle': xt.Multipole(knl=[0.]), 'gap': xt.Drift(length=1.)})
    definitions = dict(truncation=2.5, field_error_defaults=dict(reference_radius=.01),
                       field_errors=[dict(elements=['idle'], error_category='absolute', units='native',
                                          harmonics={'k2': dict(systematic=.003)})],
                       magnet_misalignment_errors=[dict(elements=['idle'],
                                                       axes={'shift_x': dict(systematic=1e-4)})])
    metadata = errors.install_errors(line, definitions, {})
    line['on_error_field'] = line['on_error_alignment'] = 1.
    assert metadata['magnets']['idle']['category'] == 'selected'
    assert errors.get_field_error_summary(line)[0]['main_order'] is None
    assert line['idle'].knl[2] == .003 and line['idle'].shift_x == 1e-4
    line['on_error_field'] = line['on_error_alignment'] = 0.
    assert line['idle'].knl[2] == line['idle'].shift_x == 0.


def test_main_error_follows_a_declared_skew_main_component():
    line = xt.Line(elements={'q': xt.Quadrupole(length=1.5, k1s=.2, main_is_skew=True)})
    definitions = dict(truncation=2.5, field_error_defaults=dict(reference_radius=.01),
                       field_errors=[dict(elements=['q'], reference='live',
                                          harmonics={'main': dict(systematic=.01)})])
    samples = errors.sample_errors(line, definitions, {})
    assert set(samples['magnets']['q']['field_errors']) == {'a2'}
    errors.install_magnet_field_errors(line, samples)
    line['on_error_field'] = 1.
    assert line.get_table(attr=True)['k1sl', 'q'] == pytest.approx(.303)
    assert line.get_table(attr=True)['k1l', 'q'] == 0.
