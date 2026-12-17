"""Dispersion and coupling shifts at IPA on the native 108.4 Z positron line."""

from collections import defaultdict

import numpy as np
import pytest
import xtrack as xt

from ip_knob_entries import entry as ip_entry, ip_recipe, native_line

from lattice_preparation import knobs
from optics_tuning.workflows.correction_workflow import ideal_knob_settings
from test_ip_dispersion import one_ip_recipe_and_line


COMMANDS = ('ipa_dy_corr', 'ipa_dpy_corr', 'ipa_f1001_re_corr', 'ipa_f1001_im_corr')


def ip_and_exit_values(line, recipe):
    """Read (dy, dpy, Re f1001, Im f1001) at IPA and at their respective bump exits."""
    tw = line.twiss(method='4d', chrom=False, coupling_edw_teng=True)
    end_d = ip_entry(recipe['IP_DY'], 'ipa')['exit']
    end_f = ip_entry(recipe['IP_F1001'], 'ipa')['exit']
    ip_f, exit_f = tw['f1001', 'ipa'], tw['f1001', end_f]
    ip = (tw['dy', 'ipa'], tw['dpy', 'ipa'], ip_f.real, ip_f.imag)
    exits = (tw['dy', end_d], tw['dpy', end_d], exit_f.real, exit_f.imag)
    return ip, exits


def gate(line, command):
    return line.metadata['correction_knobs']['switches'][command]


def trim_strengths(line):
    """Sample one integrated skew strength from each family participating in the IPA fit."""
    quad = line['qf19l.3.p']
    return np.array([line['sdy1l.12.p'].ksl[1], line['sfx1l.12.p'].ksl[1],
                     quad.length * quad.k1s, line['scrabl.12.p'].ksl[1]])


@pytest.mark.parametrize('radiation,line_method,override,expected', [
    (None, None, None, '4d'),
    ('mean', None, None, '6d'),
    ('mean', '4d', None, '4d'),
    (None, '6d', None, '6d'),
    ('mean', '4d', '6d', '6d'),
    ('mean', '6d', '4d', '4d'),
])
def test_ip_matchers_follow_study_twiss_method(monkeypatch, radiation, line_method, override, expected):
    recipe, line = one_ip_recipe_and_line()
    coupling = ip_recipe()['IP_F1001']
    coupling['knobs'] = [k for k in coupling['knobs'] if k['match_at'] == 'ipa']
    recipe['IP_F1001'] = coupling
    coupling = ip_entry(coupling, 'ipa', 'real')
    line.append(coupling['exit'], xt.Marker())
    for trim in coupling['targets']:
        name = trim['elements']
        element = xt.Quadrupole if name.startswith('q') else xt.Sextupole
        line.append(name, element(length=1.))
    line.configure_radiation(model=radiation)
    if line_method:
        line.twiss_default['method'] = line_method

    # Inspect both optics calls without solving on this small line of trim hosts.
    def reference(model, *, method, **kwargs):
        assert method == expected
        assert model._radiation_model == (None if method == '4d' else radiation)
        return defaultdict(float)

    def first_match(model, *, method, **kwargs):
        assert method == expected
        assert model._radiation_model == (None if method == '4d' else radiation)
        raise RuntimeError('reached first calibration fit')

    monkeypatch.setattr(xt.Line, 'twiss', reference)
    monkeypatch.setattr(xt.Line, 'match', first_match)
    options = {'method': override} if override else {}
    for matcher, settings in [(knobs.match_ip_knobs, recipe),
                              (knobs.match_ip_f1001_imag_knob, {'IP_F1001': recipe['IP_F1001']}),
                              (knobs.match_ip_f1001_real_knob, recipe)]:
        with pytest.raises(RuntimeError, match='reached first calibration fit'):
            matcher(line, settings, ip='ipa', **options)
        assert line._radiation_model == radiation
        assert line.twiss_default.get('method') == line_method


def test_group_switch_scales_all_its_ip_commands():
    line, recipe = native_line(), ip_recipe()
    groups = ('IP_DY', 'IP_DPY', 'IP_F1001')
    definitions = {group: recipe[group] for group in groups}
    knobs.install_lattice_knobs(line, definitions)
    switches = {group: recipe[group]['switch'] for group in groups}
    assert all(line[switch] == 0. for switch in switches.values())
    assert all('on_' + command not in line.vars for command in COMMANDS)
    baseline = trim_strengths(line)
    line.set(dict(zip(COMMANDS, (8e-5, -4e-5, 6e-5, -2e-5))))
    assert np.array_equal(trim_strengths(line), baseline)

    for group, switch in switches.items():
        line[switch] = 1.
        full = trim_strengths(line)
        assert np.any(abs(full - baseline) > 1e-12)
        line[switch] = .5
        knobs.install_lattice_knobs(line, definitions)
        assert trim_strengths(line) == pytest.approx((full + baseline) / 2, abs=1e-14)
        line[switch] = 0.


def test_seeded_ip_targets_and_rerun(tmp_path, monkeypatch):
    line, recipe = native_line(), ip_recipe()

    # Two independent skew errors. The second shares a host with the dispersion trims.
    clean, _ = ip_and_exit_values(line, recipe)
    line['arc_skew_error'], line['local_skew_error'] = -1.75e-6, 2e-8
    line.ref['sf1a.0.p'].ksl[1] += line.ref['arc_skew_error']
    line.ref['sdy1l.12.p'].ksl[1] += line.ref['local_skew_error']
    seeded, exits = ip_and_exit_values(line, recipe)
    uncorrected = trim_strengths(line)
    assert max(abs(np.subtract(seeded, clean))) > 1e-7

    amplitude = 1e-5
    matched_fields = {}
    match = xt.Line.match

    def record_fit(model, *args, **kwargs):
        opt = match(model, *args, **kwargs)
        targets = {t.tar: t.value for t in opt.targets}
        ip_values = tuple(targets[q, 'ipa'] for q in ('dy', 'dpy', 'f1001.real', 'f1001.imag'))
        change = np.subtract(ip_values, seeded)
        index = np.argmax(abs(change))
        sign = np.sign(change[index])
        expected = np.zeros(4)
        expected[index] = sign * amplitude
        np.testing.assert_allclose(change, expected, atol=1e-12, rtol=0.)
        assert sign in (-1, 1)
        matched_fields[index, sign] = trim_strengths(model)
        return opt

    with monkeypatch.context() as patch:
        patch.setattr(xt.Line, 'match', record_fit)
        knobs.match_ip_knobs(line, recipe, ip='ipa', amplitude=amplitude)

    assert 'on_ipa_joint_corr' not in line.vars
    assert all(line[name] == line[gate(line, name)] == 0. for name in COMMANDS)
    assert trim_strengths(line) == pytest.approx(uncorrected, abs=1e-14)
    line.set({gate(line, name): 1. for name in COMMANDS})
    assert trim_strengths(line) == pytest.approx(uncorrected, abs=1e-14)
    zero = (0., 0., 0., 0.)
    assert len(matched_fields) == 2 * len(COMMANDS)
    for i, name in enumerate(COMMANDS):
        plus, minus = matched_fields[i, 1], matched_fields[i, -1]
        line[name] = amplitude
        assert trim_strengths(line) - uncorrected == pytest.approx((plus - minus) / 2, abs=1e-12)
        line[gate(line, name)] = 0.
        assert trim_strengths(line) == pytest.approx(uncorrected, abs=1e-12)
        line[gate(line, name)] = 1.
        line[name] = 0.

    targets = [zero, (2e-6, -3.5e-6, 1.5e-6, -3e-6),
               (-2e-6, 3.5e-6, -1.5e-6, 3e-6)]
    for target in targets:
        line.set(dict(zip(COMMANDS, target)))
        actual, closed = ip_and_exit_values(line, recipe)
        assert actual == pytest.approx(np.add(seeded, target), abs=1e-8)
        assert closed == pytest.approx(exits, abs=1e-8)

    # Individual installers and a save/reload must retain the active calibration.
    before = trim_strengths(line)
    knobs.install_ip_dy_knob(line, recipe['IP_DY'], ip='ipa')
    knobs.install_ip_dpy_knob(line, recipe['IP_DPY'], ip='ipa')
    knobs.install_ip_f1001_knobs(line, recipe['IP_F1001'], ip='ipa')
    assert trim_strengths(line) == pytest.approx(before, abs=1e-14)
    path = tmp_path / 'prepared.json'
    line.to_json(path)
    line = xt.load(path, with_progress=False)
    assert trim_strengths(line) == pytest.approx(before, abs=1e-14)
    ideal = ideal_knob_settings(line)
    assert all(ideal[gate(line, name)] == 0. for name in COMMANDS)
    line.set({gate(line, name): 0. for name in COMMANDS})
    before, closed = ip_and_exit_values(line, recipe)
    assert before == pytest.approx(seeded, abs=1e-10)
    assert closed == pytest.approx(exits, abs=1e-10)
    assert line['sdy1l.12.p'].ksl[1] == pytest.approx(2e-8)

    # A new error seed changes the reference. A zero shift must leave that reference in place.
    line['arc_skew_error'], line['local_skew_error'] = 1.1e-6, -3e-8
    second_seed, second_exits = ip_and_exit_values(line, recipe)
    assert max(abs(a - b) for a, b in zip(seeded, second_seed)) > 1e-5
    line.set(dict.fromkeys(COMMANDS, 0.))
    knobs.match_ip_knobs(line, recipe, ip='ipa', amplitude=amplitude)
    assert all(line[gate(line, name)] == 0. for name in COMMANDS)
    line.set({gate(line, name): 1. for name in COMMANDS})
    corrected, closed = ip_and_exit_values(line, recipe)
    assert corrected == pytest.approx(second_seed, abs=1e-10)
    assert closed == pytest.approx(second_exits, abs=1e-8)

    # A failed fit must leave the operating commands and trim strengths intact.
    line.set(dict(zip(COMMANDS, targets[-1])))
    before = trim_strengths(line)

    def fail_match(*args, **kwargs):
        raise RuntimeError('unreachable target')

    with monkeypatch.context() as patch:
        patch.setattr(xt.Line, 'match', fail_match)
        with pytest.raises(RuntimeError, match='unreachable target'):
            knobs.match_ip_knobs(line, recipe, ip='ipa')
    assert tuple(line[name] for name in COMMANDS) == targets[-1]
    assert all(line[gate(line, name)] == 1. for name in COMMANDS)
    assert trim_strengths(line) == pytest.approx(before, abs=1e-14)
    line.set({gate(line, name): 0. for name in COMMANDS})
    before, closed = ip_and_exit_values(line, recipe)
    assert before == pytest.approx(second_seed, abs=1e-10)
    assert closed == pytest.approx(second_exits, abs=1e-10)

    # An individual dispersion refit uses the four SDY/SFX pairs even after a joint match.
    line.set(dict.fromkeys(COMMANDS, 0.))
    before, exits = ip_and_exit_values(line, recipe)
    slope = knobs.match_ip_dpy_knob(line, recipe, ip='ipa')['ipa']
    assert set(slope['weights']) == {p['weight']['name'] for p in ip_entry(recipe['IP_DPY'], 'ipa')['targets']}
    coupled_strengths = trim_strengths(line)[2:]
    assert line['on_ip_dpy_corr'] == 0.
    line['on_ip_dpy_corr'] = 1.
    line['ipa_dpy_corr'] = -25e-6
    after, closed = ip_and_exit_values(line, recipe)
    assert after[:2] == pytest.approx((before[0], before[1] - 25e-6), abs=1e-8)
    assert closed[:2] == pytest.approx(exits[:2], abs=1e-8)
    assert trim_strengths(line)[2:] == pytest.approx(coupled_strengths, abs=1e-14)


def test_refitting_a_saved_joint_layout_only_switches_off_the_selected_ip(monkeypatch):
    line, recipe = native_line(), ip_recipe()
    layouts = {ip: knobs._ip_trim_layout(line, recipe, ip) for ip in ('ipa', 'ipd')}
    knobs._connect_ip_setpoints(line, recipe, layouts)
    # Recreate the two stored offset conventions: common to the IP and owned by one command.
    line['ip_corr'] = 1.
    records = line.metadata['correction_knobs']
    records['switches']['ip_setpoints'] = 'ip_corr'
    for ip, layout in layouts.items():
        prior = records['ip_setpoints'][ip]
        prior['absolute_targets'] = list(layout['commands'])
        prior['individual_offsets'] = {}
        command = layout['commands']['dy']
        switches = {line.ref[gate(line, name)] for name in layout['commands'].values()}
        for offset, trim in layout['trims'].items():
            line[offset] = 0.
            for magnet, sign in trim['elements'].items():
                field, scale = knobs._ip_skew_field(line, magnet)
                strength = 0.
                for coefficient, term in knobs._terms(field._expr):
                    if switches.intersection(knobs._factors(term)):
                        term = line.ref['ip_corr'] * term
                    strength += coefficient * term
                field._set_to_expr(strength + sign * scale * line.ref['ip_corr'] * line.ref[offset])
        offset, trim = next(iter(layout['trims'].items()))
        line[offset] = 2e-8
        local_offset = trim['weights'][command] + '_offset'
        line[local_offset] = 3e-8
        prior['individual_offsets'][command] = [local_offset]
        for magnet, sign in trim['elements'].items():
            field, scale = knobs._ip_skew_field(line, magnet)
            field._set_to_expr(field._expr + sign * scale * line.ref['ip_corr']
                               * line.ref[gate(line, command)] * line.ref[local_offset])
    ipd_trim = next(iter(layouts['ipd']['trims'].values()))
    ipd_magnet = next(iter(ipd_trim['elements']))
    active = line[ipd_magnet].ksl[1]
    assert abs(active) == pytest.approx(2e-8)
    shared = {gate(line, command) for command in COMMANDS}
    line.set(dict.fromkeys(shared, 1.))
    ipd_when_enabled = line[ipd_magnet].ksl[1]
    line.set(dict.fromkeys(shared, 0.))

    def fail_match(*args, **kwargs):
        raise RuntimeError('failed test fit')

    with monkeypatch.context() as patch:
        patch.setattr(xt.Line, 'match', fail_match)
        with pytest.raises(RuntimeError, match='failed test fit'):
            knobs.match_ip_knobs(line, recipe, ip='ipa')
    assert 'on_ipa_joint_corr' not in line.vars
    assert 'ipa_joint' not in line.metadata['correction_knobs']['switches']
    assert np.any(trim_strengths(line))

    knobs.match_ip_knobs(line, recipe, ip='ipa')
    assert line['ip_corr'] == 1.
    assert all(line[gate(line, command)] == 0. for command in COMMANDS)
    assert line[ipd_magnet].ksl[1] == pytest.approx(active, abs=1e-14)
    line.set(dict.fromkeys(shared, 1.))
    assert trim_strengths(line) == pytest.approx(np.zeros(4), abs=1e-14)
    assert line[ipd_magnet].ksl[1] == pytest.approx(ipd_when_enabled, abs=1e-14)


def test_individual_f1001_calibration_with_paired_dispersion_active(monkeypatch):
    line, recipe = native_line(), ip_recipe()
    line.ref['sf1a.0.p'].ksl[1] += -1.75e-6
    line.ref['sdy1l.12.p'].ksl[1] += 2e-8
    knobs.match_ip_dy_knob(line, recipe, ip='ipa')
    knobs.match_ip_dpy_knob(line, recipe, ip='ipa')
    knobs.install_ip_f1001_knobs(line, recipe['IP_F1001'], ip='ipa')
    line.set(dict(zip(COMMANDS, (14e-6, -23e-6, 31e-6, -17e-6))))
    line.set({gate(line, command): 1. for command in COMMANDS})

    entries = (ip_entry(recipe['IP_DY'], 'ipa'), ip_entry(recipe['IP_DPY'], 'ipa'),
               ip_entry(recipe['IP_F1001'], 'ipa', 'real'), ip_entry(recipe['IP_F1001'], 'ipa', 'imag'))
    known_weights = [[w['weight']['name'] for w in entry['targets']] for entry in entries]
    quantities = ('dy', 'dpy', 'f1001.real', 'f1001.imag')
    targets = []
    original_match = xt.Line.match

    def record_targets(model, *args, **kwargs):
        opt = original_match(model, *args, **kwargs)
        targets.append({t.tar: t.value for t in opt.targets})
        return opt

    monkeypatch.setattr(xt.Line, 'match', record_targets)
    amplitude = 25e-6
    for index, match in enumerate((knobs.match_ip_f1001_real_knob, knobs.match_ip_f1001_imag_knob), start=2):
        command = COMMANDS[index]
        targets.clear()
        previous = line[command]
        line[command] = 0.
        reference, exits = ip_and_exit_values(line, recipe)
        without = trim_strengths(line)
        line[command] = previous
        other_settings = {name: line[name] for name in COMMANDS if name != command}
        other_weights = {name: line[name] for i, column in enumerate(known_weights)
                         if i != index for name in column}
        fitted = match(line, recipe, ip='ipa', amplitude=amplitude)
        assert [t[quantities[index], 'ipa'] for t in targets] == pytest.approx(
            [reference[index] - amplitude, reference[index] + amplitude], abs=1e-10)
        assert fitted.keys() == {'ipa'}
        weights = fitted['ipa']['weights']
        assert len(weights) == 8 and set(known_weights[index]) <= weights.keys()
        assert weights.keys().isdisjoint(other_weights)
        known_weights[index] = list(weights)
        assert all(line[name] == value for name, value in other_settings.items())
        assert all(line[name] == value for name, value in other_weights.items())
        assert line[command] == 0.
        assert 'ipd_dy_corr' not in line.vars
        assert line[gate(line, command)] == 1.  # The other f1001 component is active.
        assert trim_strengths(line) == pytest.approx(without, abs=1e-12)
        line[gate(line, command)] = 1.

        for requested in (0., -amplitude, amplitude):
            line[command] = requested
            actual, closed = ip_and_exit_values(line, recipe)
            expected = list(reference)
            expected[index] += requested
            # With another RDT command active, bound the residuals to 1% of the requested shift.
            rdt_tolerance = max(1e-10, .01 * abs(requested))
            assert actual[2:] == pytest.approx(expected[2:], abs=rdt_tolerance), command
            assert closed[2:] == pytest.approx(exits[2:], abs=rdt_tolerance), command
            # The eight RDT trims leave dispersion free. Check its observed Z scale separately.
            assert abs(actual[0] - reference[0]) < 1e-8
            assert abs(actual[1] - reference[1]) < 1e-6
            assert abs(closed[0] - exits[0]) < 1e-6
            assert abs(closed[1] - exits[1]) < 1e-7
            np.testing.assert_array_equal(trim_strengths(line)[:2], without[:2])
