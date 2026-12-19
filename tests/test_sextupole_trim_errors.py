"""Live coil fields: relative normalization, clipping, controls and persistence."""

from copy import deepcopy
from pathlib import Path

import numpy as np
import pytest
from scipy.constants import c
import xtrack as xt

from lattice_preparation import errors, knobs
from shared.paths import read_yaml


def make_model(charge=1., *, install_coupling=True, install_static=True):
    path = Path(__file__).resolve().parents[1] / 'model_definitions/LCC_108.4.0/z/errors/fccee_z_errors.yaml'
    response = read_yaml(path)['skew_trim_coil_induced_errors']
    env = xt.Environment()
    rigidity = 45.6e9 / c
    for family, strength in [('ksf1', 2 * 23.4 / rigidity), ('ksf2', .2),
                             ('ksd1', -2 * 13.1 / rigidity), ('ksd2', -.2)]:
        env[family] = strength
    for name, family, length in [('sf', 'ksf1', .3), ('sd', 'ksd1', .52), ('ir', 'ksf2', .3)]:
        env.new(name, xt.Sextupole, length=length, k2=family,
                knl=[2e-6, 0., 0., 0.], ksl=[1e-6, 2e-4, 0., 4e-4])
    line = env.new_line(components=['sf', 'sd', 'ir'])
    line.particle_ref = xt.Particles(p0c=45.6e9, mass0=xt.ELECTRON_MASS_EV, q0=charge)
    mapping = {family: [dict(circuit='c', region='DS1R', category=category, elements=[name])]
               for family, name, category in [('SF1A', 'sf', 'arc_sextupole'),
                 ('SD1A', 'sd', 'arc_sextupole'), ('SFIR', 'ir', 'fd_to_cs_sextupole')]}
    definitions = dict(truncation=2.5, field_error_defaults=dict(reference_radius=.01, units='1e-4'),
        field_errors=[dict(elements=['sf', 'sd'], harmonics=dict(
            b3=dict(systematic=20., random_sigma=.2), a4=dict(systematic=-.1)))],
        skew_trim_coil_induced_errors=deepcopy(response))
    if install_static:
        errors.install_errors(line, definitions, mapping)
    if install_coupling:
        knobs.install_coupling_knobs(line)
    return line, definitions, mapping


def expected_response(family, current, field):
    """Independent numerical statement of the user-approved fits and limits."""
    if field == 0.:
        return 0., 0.
    bounded = np.clip(current, -3.1, 3.1)
    u = bounded / 3.1
    if family == 'sf':
        b1 = np.clip(-5.98 * u**2 - 3.12 * u**4, -9.05, 0.)
        bounds = (-400., 400.)
    else:
        b1 = np.clip(-7.2 * u**2 - 77.4 * u**4 + 40.7 * u**6, -44.3, 0.)
        bounds = (-800., 800.)
    a4 = np.clip(-3460 * bounded / abs(field) - .0225, *bounds)
    return b1, a4


def set_current(line, row, current):
    rigidity = float(line.particle_ref.p0c[0] / c / line.particle_ref.q0)
    command = .043 * current * float(line[row['element_name']].length) / rigidity
    line[row['knob']] = command
    return command


@pytest.mark.parametrize('charge', [1., -1.])
@pytest.mark.parametrize('mode, energy, current, sf, sd', [
    # Figure 2 markers: (reference gradient [T/m²], induced b1, |a4|).
    ('z', 45.6, 2.58, (23.4, -5.7, 381), (13.1, -28.6, 683)),
    ('w', 80.0, 4.66, (60.1, -1.0, 270), (21.6, -29.8, 744)),
    ('h', 120., 6.67, (262.3, .50, 86), (241.9, .61, 97)),
    ('t', 182.5, 10.07, (417.9, 6.6, 81), (370.8, 3.43, 94)),
])
def test_108_trim_fields_follow_each_modes_plotted_curves(charge, mode, energy, current, sf, sd):
    line, _, mapping = make_model(charge, install_static=False)
    line.particle_ref = xt.Particles(p0c=energy * 1e9, mass0=xt.ELECTRON_MASS_EV, q0=charge)
    rigidity = energy * 1e9 / c
    line['ksf1'], line['ksd1'] = 2 * sf[0] / rigidity, -2 * sd[0] / rigidity
    line['sd'].length = .48
    root = Path(__file__).resolve().parents[1] / 'model_definitions/LCC_108.4.0'
    recipe = read_yaml(root / mode / 'errors' / f'fccee_{mode}_errors.yaml')
    rows = errors.install_sextupole_trim_errors(line, recipe, mapping)
    assert {row['calibration_family'] for row in rows} == {'sf', 'sd'}
    assert line['on_error_field'] == 0.
    line['on_coupling_corr'] = 1.
    limit = recipe['skew_trim_coil_induced_errors']['response_current_limit_a']
    for row in rows:
        _, b1, a4 = sf if row['calibration_family'] == 'sf' else sd
        assert line[row['b1']] == 0.
        assert line[row['a4']] == pytest.approx(-.0225)
        for sign in (-1, 1):
            set_current(line, row, sign * current)
            assert line[row['current_a']] == pytest.approx(sign * current)
            assert line[row['b1']] == pytest.approx(b1, rel=.04, abs=.08)
            assert line[row['a4']] == pytest.approx(-sign * a4, rel=.05)
            set_current(line, row, sign * limit)
            at_limit = [line[row['b1']], line[row['a4']]]
            if mode == 'z':
                cap = 400 if row['calibration_family'] == 'sf' else 800
                assert line[row['a4']] == pytest.approx(-sign * cap)
            set_current(line, row, sign * 2 * limit)
            assert [line[row['b1']], line[row['a4']]] == pytest.approx(at_limit)


def expected_integrated(line, row):
    element = line[row['element_name']]
    rigidity = float(line.particle_ref.p0c[0] / c / line.particle_ref.q0)
    main = float(element.k2) * float(element.length)
    field = abs(rigidity * float(element.k2) / 2)
    b1, a4 = expected_response(row['calibration_family'], float(line[row['current_a']]), field)
    return b1, a4, 1e-4 * b1 * .01**2 * main / 2, 1e-4 * a4 * 3 / .01 * main


def assert_acyclic_dependencies(line):
    """A read-back cycle can silently give stale fields in a hash-dependent order."""
    manager = line.env._xdeps_manager
    visited, active = set(), set()

    def visit(task):
        assert task not in active, f'Cycle in installed trim-field dependencies: {task}'
        if task in visited:
            return
        active.add(task)
        for dependent in manager.rtasks.get(task, []):
            visit(dependent)
        active.remove(task)
        visited.add(task)

    for task in manager.tasks:
        visit(task)


def test_switchless_skew_trim_coil_uses_the_command_current_after_reload(tmp_path):
    line, definitions, mapping = make_model(install_coupling=False)
    recipe = dict(knobs=[dict(knob_name='skew_<element>', targets=[dict(element_type='Sextupole', field='ksl[1]')])])
    knobs.install_coupling_knobs(line, recipe)
    # A variable of the older default name can exist independently in the accelerator model.
    line['on_coupling_corr'] = 0.
    rows = errors.install_sextupole_trim_errors(line, definitions, mapping)
    row = next(row for row in rows if row['element_name'] == 'sf')
    command = set_current(line, row, 1.5)
    assert line['sf'].ksl[1] == pytest.approx(2e-4 + command)
    assert line[row['current_a']] == pytest.approx(1.5)
    assert line[row['b1']] == pytest.approx(expected_response('sf', 1.5, 23.4)[0])
    path = tmp_path / 'ungated_coil.json'
    line.to_json(path)
    line = xt.load(path, with_progress=False)
    assert errors.install_sextupole_trim_errors(line, definitions, mapping) == rows
    set_current(line, row, -.75)
    assert line[row['current_a']] == pytest.approx(-.75)


@pytest.mark.parametrize('charge', [1., -1.])
@pytest.mark.parametrize('family, name', [('sf', 'sf'), ('sd', 'sd')])
def test_live_fields_follow_only_the_actual_coupling_command(charge, family, name):
    line, definitions, mapping = make_model(charge)
    baseline = line.copy()
    unchanged = deepcopy(definitions)
    original_samples = deepcopy(line.metadata['tuning_errors']['magnets'])
    records = errors.install_sextupole_trim_errors(line, definitions, mapping)
    assert definitions == unchanged
    assert line.metadata['tuning_errors']['magnets'] == original_samples
    assert {row['element_name'] for row in records} == {'sf', 'sd'}
    assert line['on_error_field'] == 0.
    row = next(row for row in records if row['element_name'] == name)
    for current in (-100., -3.1, -1., 0., .7, 3.1, 100.):
        command = set_current(line, row, current)
        baseline[row['knob']] = command
        line['on_error_field'] = baseline['on_error_field'] = 1.
        assert line[row['current_a']] == pytest.approx(current)
        assert line[row['knob']] == command  # The requested correction is not clipped.
        assert line[name].ksl[1] == pytest.approx(2e-4 + command)
        b1, a4, dipole, octupole = expected_integrated(line, row)
        assert line[row['b1']] == pytest.approx(b1)
        assert line[row['a4']] == pytest.approx(a4)
        bounds = definitions['skew_trim_coil_induced_errors']['families'][family]
        for harmonic in ('b1', 'a4'):
            low, high = bounds['harmonics'][harmonic]['limits']
            assert low <= line[row[harmonic]] <= high
        assert line[name].knl[0] - baseline[name].knl[0] == pytest.approx(dipole, abs=1e-18, rel=1e-12)
        assert line[name].ksl[3] - baseline[name].ksl[3] == pytest.approx(octupole, abs=1e-18, rel=1e-12)
    # Coupling off means zero current; the approved a4 intercept is retained.
    line['on_coupling_corr'] = 0.
    assert line[row['current_a']] == 0.
    assert line[row['b1']] == 0.
    assert line[row['a4']] == -.0225
    assert line['ir'].knl[0] == baseline['ir'].knl[0]
    assert line['ir'].ksl[3] == baseline['ir'].ksl[3]


@pytest.mark.parametrize('control, dipole_factor, octupole_factor', [
    ('on_error_field', .4, .4),
    ('on_error_field_systematic', .4, .4), ('on_error_field_random', 1., 1.),
    ('on_error_arc_sextupole_b1', .4, 1.), ('on_error_field_k0', .4, 1.),
    ('on_error_arc_sextupole_a4', 1., .4), ('on_error_field_k3s', 1., .4),
])
def test_trim_fields_reuse_existing_controls(control, dipole_factor, octupole_factor):
    line, definitions, mapping = make_model()
    baseline = line.copy()
    records = errors.install_sextupole_trim_errors(line, definitions, mapping)
    row = records[0]
    command = set_current(line, row, 1.)
    baseline[row['knob']] = command
    line['on_error_field'] = baseline['on_error_field'] = 1.
    line[control] = .4
    if control in baseline.vars:
        baseline[control] = .4
    _, _, dipole, octupole = expected_integrated(line, row)
    name = row['element_name']
    assert line[name].knl[0] - baseline[name].knl[0] == pytest.approx(dipole_factor * dipole, abs=1e-18, rel=1e-12)
    assert line[name].ksl[3] - baseline[name].ksl[3] == pytest.approx(octupole_factor * octupole, abs=1e-18, rel=1e-12)
    assert not any('trim' in name for name in errors.error_knob_names(line))


@pytest.mark.parametrize('name, family', [('sf', 'ksf1'), ('sd', 'ksd1')])
def test_live_chromaticity_and_zero_main_are_safe(name, family):
    line, definitions, mapping = make_model()
    baseline = line.copy()
    records = errors.install_sextupole_trim_errors(line, definitions, mapping)
    row = next(row for row in records if row['element_name'] == name)
    # Exercise installing chromaticity controls after the coil fields.
    for model in (line, baseline):
        knobs.install_chromaticity_knobs(model)
        model['on_error_field'] = 1.
    assert_acyclic_dependencies(line)
    command = set_current(line, row, 1.)
    baseline[row['knob']] = command
    nominal = float(line[family])
    for changed in (nominal, nominal / 2, 0., -nominal, 1e-25, nominal):
        for model in (line, baseline):
            model['d' + family + '_chromaticity'] = changed - nominal
        b1, a4, dipole, octupole = expected_integrated(line, row)
        assert np.isfinite(line[row['b1']]) and np.isfinite(line[row['a4']])
        assert line[row['b1']] == pytest.approx(b1)
        assert line[row['a4']] == pytest.approx(a4)
        assert line[name].knl[0] - baseline[name].knl[0] == pytest.approx(dipole, abs=1e-18, rel=1e-12)
        assert line[name].ksl[3] - baseline[name].ksl[3] == pytest.approx(octupole, abs=1e-18, rel=1e-12)
        assert line[name].ksl[1] == pytest.approx(2e-4 + command)


@pytest.mark.parametrize('sliced', [False, True])
def test_json_reload_preserves_dynamic_caps_and_physical_kicks(tmp_path, sliced):
    line, definitions, mapping = make_model()
    if sliced:
        line.slice_thick_elements(slicing_strategies=[
            xt.Strategy(slicing=None), xt.Strategy(slicing=xt.Teapot(3), name=r'^sf$')])
    baseline = line.copy()
    records = errors.install_sextupole_trim_errors(line, definitions, mapping)
    path = tmp_path / 'live_trim.json'
    line.to_json(path)
    loaded = xt.load(path, with_progress=False)
    assert loaded.metadata == line.metadata
    for row in records:
        for current in (-50., .5, 50.):
            command = set_current(loaded, row, current)
            line[row['knob']] = baseline[row['knob']] = command
            for model in (loaded, line, baseline):
                model['on_error_field'] = 1.
            for component in ('current_a', 'b1', 'a4'):
                assert loaded[row[component]] == pytest.approx(line[row[component]])
            _, _, dipole, octupole = expected_integrated(loaded, row)
            name = row['element_name']
            assert loaded[name].knl[0] - baseline[name].knl[0] == pytest.approx(dipole, abs=1e-18, rel=1e-12)
            assert loaded[name].ksl[3] - baseline[name].ksl[3] == pytest.approx(octupole, abs=1e-18, rel=1e-12)
    # Independently replace live fields by their numeric integrated values.
    reference = baseline.copy()
    for row in records:
        _, _, dipole, octupole = expected_integrated(loaded, row)
        reference[row['element_name']].knl[0] += dipole
        reference[row['element_name']].ksl[3] += octupole
    particle = xt.Particles(p0c=45.6e9, mass0=xt.ELECTRON_MASS_EV, x=.001, y=-.002)
    first, second = particle.copy(), particle.copy()
    loaded.track(first)
    reference.track(second)
    for coordinate in ('x', 'px', 'y', 'py', 'zeta', 'delta'):
        np.testing.assert_allclose(getattr(first, coordinate), getattr(second, coordinate), atol=1e-15, rtol=1e-12)


@pytest.mark.parametrize('install_static', [False, True])
def test_disjoint_models_and_later_static_fields_preserve_earlier_errors(install_static):
    line, definitions, mapping = make_model(install_static=install_static)
    sf = deepcopy(definitions)
    sf['skew_trim_coil_induced_errors']['families'].pop('sd')
    first = errors.install_sextupole_trim_errors(line, sf, mapping)
    assert line['on_error_field'] == 0.
    assert line['on_error_field_systematic'] == 1.
    if not install_static:
        assert 'on_error_alignment' not in line.vars
    previous_functions = deepcopy(line.functions._value.to_dict())
    sd = deepcopy(definitions)
    sd['skew_trim_coil_induced_errors']['families'].pop('sf')
    second = errors.install_sextupole_trim_errors(line, sd, mapping)
    assert len(first) == len(second) == 1
    models = line.metadata['tuning_errors']['sextupole_trim_errors']
    assert [model['variable_prefix'] for model in models] == ['trim_error_0', 'trim_error_1']
    assert [errors.expanded_trim_model(m)['elements'] for m in models] == [first, second]
    for name in ('sf', 'sd'):
        assert line.metadata['nominal_fields'][name] == {
            'initial_strength': pytest.approx(line[name].k2 * line[name].length)}
    for name, value in previous_functions['_funcs'].items():
        np.testing.assert_equal(line.functions._value.to_dict()['_funcs'][name], value)
    for row in first + second:
        set_current(line, row, 1.)
    line['on_error_field'] = .6
    before = [float(line['sf'].knl[0]), float(line['sf'].ksl[3])]
    samples = errors.sample_field_errors(line, [dict(elements=['sf'], error_type='b1', systematic=2., units='1e-4')])
    errors.install_magnet_field_errors(line, samples)
    main = float(line['sf'].k2) * float(line['sf'].length)
    assert line['sf'].knl[0] - before[0] == pytest.approx(.6 * 1e-4 * 2. * .01**2 * main / 2)
    assert line['sf'].ksl[3] == before[1]
    assert line['on_error_field'] == .6
    before = deepcopy(line.to_dict())
    assert errors.install_sextupole_trim_errors(line, definitions, mapping) == first + second
    np.testing.assert_equal(line.to_dict(), before)


def test_absent_unselected_and_excluded_models_add_nothing(capsys):
    empty = xt.Line(elements={'d': xt.Drift(length=1.)})
    assert errors.install_sextupole_trim_errors(empty, {}, {}) == []
    line, definitions, mapping = make_model()
    definitions['excluded_elements'] = ['sf', 'sd']
    definitions['skew_trim_coil_induced_errors']['reference_radius'] = np.inf
    before = deepcopy(line.to_dict())
    records = errors.install_sextupole_trim_errors(line, definitions, mapping)
    assert records == []
    errors.print_trim_selection_counts(definitions, records)
    output = capsys.readouterr().out
    assert 'sf: 0 sextupoles' in output and 'sd: 0 sextupoles' in output
    np.testing.assert_equal(line.to_dict(), before)


@pytest.mark.parametrize('key', ['sextupole_trim_errors', 'corrector_induced_fields'])
def test_reload_recognizes_a_coil_recorded_by_the_previous_installer(tmp_path, key):
    line, definitions, mapping = make_model()
    records = errors.install_sextupole_trim_errors(line, definitions, mapping)
    # Previous prepared lattices stored the same element/knob pairs under this key.
    metadata = line.metadata['tuning_errors']
    metadata[key] = metadata.pop('sextupole_trim_errors')
    model, = metadata[key]
    del model['variable_prefix']
    model['elements'] = records
    saved_calibration = model['calibration']
    saved_calibration['skew_gradient_per_amp'] = saved_calibration.pop('skew_gradient_per_ampere')
    path = tmp_path / 'previous_installation.json'
    line.to_json(path)
    loaded = xt.load(path, with_progress=False)
    # Reordering polynomial powers in the YAML describes the same calibration.
    b1 = definitions['skew_trim_coil_induced_errors']['families']['sf']['harmonics']['b1']
    b1['coefficients'] = dict(reversed(b1['coefficients'].items()))
    before = deepcopy(loaded.to_dict())
    assert errors.install_sextupole_trim_errors(loaded, definitions, mapping) == records
    np.testing.assert_equal(loaded.to_dict(), before)


def test_compact_trim_model_reconstructs_only_the_installed_harmonics():
    line, definitions, mapping = make_model(install_static=False)
    families = definitions['skew_trim_coil_induced_errors']['families']
    del families['sf']['harmonics']['a4']
    del families['sd']['harmonics']['b1']
    sf, sd = errors.install_sextupole_trim_errors(line, definitions, mapping)
    model, = line.metadata['tuning_errors']['sextupole_trim_errors']
    assert model['variable_prefix'] == 'trim_error_0'
    assert all(set(row) == {'element_name', 'calibration_family', 'category', 'knob'}
               for row in model['elements'])
    assert sf['b1'] == 'trim_error_0_b1_sf' and 'a4' not in sf
    assert sd['a4'] == 'trim_error_0_a4_sd' and 'b1' not in sd
    assert errors.install_sextupole_trim_errors(line, definitions, mapping, check_only=True) == [sf, sd]
    expanded = errors.expanded_trim_model(model)
    assert expanded['elements'] == [sf, sd]
    assert errors.compact_trim_model(expanded) == model
    expanded['elements'][1]['current_a'] = 'custom_sd_current'
    assert errors.compact_trim_model(expanded) == expanded


def test_install_all_preserves_existing_coil_and_adds_missing_coil():
    line, definitions, mapping = make_model()
    first, = errors.install_sextupole_trim_errors(line, dict(definitions, excluded_elements=['sd']), mapping)
    line['on_error_field'] = .7
    command = set_current(line, first, 1.5)
    strengths = (line['sf'].knl[0], line['sf'].ksl[3])
    first_again, second = errors.install_sextupole_trim_errors(line, definitions, mapping)
    assert first_again == first and second['element_name'] == 'sd'
    assert line[first['knob']] == command and line['on_error_field'] == .7
    assert (line['sf'].knl[0], line['sf'].ksl[3]) == strengths
    set_current(line, second, 1.)
    assert line[second['b1']] == pytest.approx(expected_integrated(line, second)[0])


@pytest.mark.parametrize('problem', [
    'calibration', 'rigidity', 'current', 'coefficient', 'clamp', 'disconnected', 'wrong_gain', 'prefix', 'lost_record'])
def test_conflicting_coil_preserves_the_line_including_missing_coil(problem):
    line, definitions, mapping = make_model()
    row, = errors.install_sextupole_trim_errors(line, dict(definitions, excluded_elements=['sd']), mapping)
    if problem == 'calibration':
        definitions['skew_trim_coil_induced_errors']['skew_gradient_per_ampere'] *= 2
    elif problem == 'rigidity':
        line.particle_ref = xt.Particles(p0c=90e9, mass0=xt.ELECTRON_MASS_EV, q0=1)
    elif problem == 'current':
        line.ref[row['current_a']] *= 2
    elif problem == 'coefficient':
        line.ref[row['b1']] *= 2
    elif problem == 'clamp':
        line.functions['trim_error_0_sf_a4'] = xt.FunctionPieceWiseLinear(x=[-1., 1.], y=[-1., 1.])
    elif problem == 'disconnected':
        line['sf'].ksl[3] = 0.
    elif problem == 'wrong_gain':
        line.ref['sf'].knl[0] *= .5
    elif problem == 'prefix':
        line.metadata['tuning_errors']['sextupole_trim_errors'][0]['variable_prefix'] = 'trim_error_9'
    else:
        del line.metadata['tuning_errors']['sextupole_trim_errors']
    before = deepcopy(line.to_dict())
    for check_only in (True, False):
        with pytest.raises(ValueError, match='sf'):
            errors.install_sextupole_trim_errors(line, definitions, mapping, check_only=check_only)
        np.testing.assert_equal(line.to_dict(), before)


def test_partial_installation_on_a_line_copy_preserves_the_original_records():
    original, definitions, mapping = make_model()
    first, = errors.install_sextupole_trim_errors(original, dict(definitions, excluded_elements=['sd']), mapping)
    line = original.copy()
    before = deepcopy(original.to_dict())
    assert errors.install_sextupole_trim_errors(line, definitions, mapping)[0] == first
    np.testing.assert_equal(original.to_dict(), before)


def test_preflight_can_check_the_calibration_before_installing_coupling():
    line, definitions, mapping = make_model(install_coupling=False, install_static=False)
    before = deepcopy(line.to_dict())
    assert errors.install_sextupole_trim_errors(line, definitions, mapping, check_only=True) == []
    with pytest.raises(ValueError, match='coupling knobs'):
        errors.install_sextupole_trim_errors(line, definitions, mapping)
    np.testing.assert_equal(line.to_dict(), before)


def test_another_family_uses_its_own_fit_and_installed_trim():
    line, definitions, mapping = make_model()
    mapping['CHROM-A'] = mapping.pop('SFIR')
    response = definitions['skew_trim_coil_induced_errors']
    response.update(magnet_categories=['fd_to_cs_sextupole'], skew_gradient_per_ampere=.08,
                    response_current_limit_a=2., reference_radius=.02)
    response['families'] = {'alternate': dict(family_pattern='CHROM-.*', harmonics={
        'b1': dict(coefficients={2: -4.}, limits=[-3., 0.]),
        'a4': dict(coefficients=dict(slope=-2., offset=.25), limits=[-1., 1.])})}

    # Simulate a lattice whose coupling installer uses a different knob name.
    coupling = line.metadata['correction_knobs']['coupling']
    index = knobs.knob_magnet_groups(line, coupling).index(['ir'])
    knob = 'ir_skew_trim'
    coupling['knobs'][index] = knob
    line[knob] = 0.
    line.ref['ir'].ksl[1] = 2e-4 + line.ref['on_coupling_corr'] * line.ref[knob]
    row, = errors.install_sextupole_trim_errors(line, definitions, mapping)
    assert (row['element_name'], row['calibration_family'], row['knob']) == ('ir', 'alternate', knob)

    # A 1 A command with a 2 A limit gives u=0.5 for this calibration.
    rigidity = 45.6e9 / c
    line['on_error_field'] = 1.
    line[knob] = .08 * float(line['ir'].length) / rigidity
    main = float(line['ir'].k2) * float(line['ir'].length)
    expected_a4 = .25 - 2. / abs(rigidity * float(line['ir'].k2) / 2.)
    assert line[row['current_a']] == pytest.approx(1.)
    assert line[row['b1']] == pytest.approx(-1.)
    assert line[row['a4']] == pytest.approx(expected_a4)
    assert line['ir'].knl[0] == pytest.approx(2e-6 - 1e-4 * .02**2 / 2 * main)
    assert line['ir'].ksl[3] == pytest.approx(4e-4 + 1e-4 * expected_a4 * 3 / .02 * main)


@pytest.mark.parametrize('problem', ['missing_knob', 'grouped_knob', 'zero_length', 'lost_reference'])
def test_invalid_calibration_input_does_not_partially_install(problem):
    line, definitions, mapping = make_model()
    if problem == 'missing_knob':
        line.ref['sf'].ksl[1] = 0.
    elif problem == 'grouped_knob':
        # Legacy split coils need the original piece grouping.
        record = line.metadata['correction_knobs']['coupling']
        record['magnet_groups'] = knobs.knob_magnet_groups(line, record)
        record['magnet_groups'][0].append('other')
    elif problem == 'zero_length':
        line['sf'].length = 0.
    else:
        line.metadata['nominal_fields'].pop('sf')
    before = deepcopy(line.to_dict())
    with pytest.raises(ValueError):
        errors.install_sextupole_trim_errors(line, definitions, mapping)
    np.testing.assert_equal(line.to_dict(), before)


@pytest.mark.parametrize('radius', [0., -.01, np.inf, np.nan, '0.01', True])
def test_invalid_trim_radius_stops_before_installation(radius):
    line, definitions, mapping = make_model()
    definitions['skew_trim_coil_induced_errors']['reference_radius'] = radius
    before = deepcopy(line.to_dict())
    with pytest.raises(ValueError, match=r'skew_trim_coil_induced_errors\.reference_radius'):
        errors.install_sextupole_trim_errors(line, definitions, mapping)
    np.testing.assert_equal(line.to_dict(), before)


def test_invalid_trim_radius_identifies_the_previous_section_name():
    line, definitions, mapping = make_model()
    calibration = definitions.pop('skew_trim_coil_induced_errors')
    calibration['reference_radius'] = np.inf
    definitions['sextupole_trim_response'] = calibration
    with pytest.raises(ValueError, match=r'sextupole_trim_response\.reference_radius'):
        errors.install_sextupole_trim_errors(line, definitions, mapping)


def test_recheck_coil_response_inside_later_custom_field_factors(tmp_path):
    line, definitions, mapping = make_model()
    records = errors.install_sextupole_trim_errors(line, definitions, mapping)
    row = next(row for row in records if row['element_name'] == 'sf')
    line['on_error_field'] = 1.
    set_current(line, row, .8)
    before = (line['sf'].knl[0], line['sf'].ksl[3])
    custom = [dict(knob_name='dip_gain', targets=[dict(elements='sf', field='knl[0]')]),
              dict(knob_name='oct_gain', targets=[dict(elements='sf', field='ksl[3]')])]
    for definition in custom:
        knobs.install_knob(line, definition, type='scale')
    line['dip_gain'], line['oct_gain'] = 1.2, .8
    path = tmp_path / 'scaled_coil_kicks.json'
    line.to_json(path)
    line = xt.load(path, with_progress=False)
    assert errors.install_sextupole_trim_errors(line, definitions, mapping) == records
    for definition in custom:
        knobs.install_knob(line, definition, type='scale')
    np.testing.assert_allclose([line['sf'].knl[0], line['sf'].ksl[3]], [1.2 * before[0], .8 * before[1]])
    assert line[row['current_a']] == pytest.approx(.8)

def test_shared_weighted_command_uses_each_hosts_physical_trim(tmp_path):
    line, definitions, mapping = make_model(install_coupling=False)
    recipe = dict(switch='gate', knobs=[dict(knob_name='shared_trim', targets=[
        dict(elements={'sf': 1, 'sd': -1}, weight=dict(name='calibration', value=2.))])])
    knobs.install_coupling_knobs(line, recipe)
    rows = errors.install_sextupole_trim_errors(line, definitions, mapping)
    line['gate'], line['shared_trim'] = .5, 1.e-4
    path = tmp_path / 'weighted.json'
    line.to_json(path)
    line = xt.load(path, with_progress=False)
    assert errors.install_sextupole_trim_errors(line, definitions, mapping) == rows
    rigidity = float(line.particle_ref.p0c[0] / c / line.particle_ref.q0)
    for weight in [2., .8]:
        line['calibration'] = weight
        for row in rows:
            name = row['element_name']
            sign = 1 if name == 'sf' else -1
            added_skew = sign * line['gate'] * weight * line['shared_trim']
            assert line[name].ksl[1] == pytest.approx(2.e-4 + added_skew)
            assert line[row['current_a']] == pytest.approx(rigidity * added_skew / (.043 * line[name].length))
