"""IP dispersion calibration, closure and beam-specific trim selection."""

import numpy as np
import pytest
import xtrack as xt

from ip_knob_entries import entry as ip_entry, ips, ip_recipe, native_line

from lattice_preparation import knobs, lattice_io


dy_knob, dpy_knob = 'ipa_dy_corr', 'ipa_dpy_corr'


def dispersion(line, exit_name, method='4d', ip='ipa'):
    tw = line.twiss(method=method, chrom=False)
    return np.array([tw[q, name] for name in (ip, exit_name) for q in ('dy', 'dpy')])


def one_ip_recipe_and_line(ip='ipa'):
    """Build the selected IP's magnets and markers for installer tests without a full lattice."""
    recipe = ip_recipe()
    recipe = {key: dict(switch=recipe[key]['switch'], knobs=[ip_entry(recipe[key], ip)]) for key in ('ip_dy', 'ip_dpy')}
    entry = ip_entry(recipe['ip_dy'], ip)
    elements = {name: xt.Sextupole(length=.6) for p in entry['targets'] for name in p['elements']}
    elements.update({ip: xt.Marker(), entry['exit']: xt.Marker()})
    return recipe, xt.Line(elements=elements)


@pytest.mark.parametrize('mode', ['z', 't'])
@pytest.mark.parametrize('beam,charge,ipd_exit,ipj_exit', [('p', 1, 1, 3), ('e', -1, 3, 1)])
def test_108_ipd_and_ipj_follow_the_selected_beam(mode, beam, charge, ipd_exit, ipj_exit):
    recipe = lattice_io.read_yaml(lattice_io.local_definition_path('LCC_108.4.0', mode, 'knobs'))
    elements = {}
    for entry in recipe['ip_dy']['knobs'][beam]:
        for target in entry['targets']:
            elements.update({name: xt.Sextupole(length=.6) for name in target['elements']})
        elements[entry['match_at']] = xt.Marker()
        elements[entry['exit']] = xt.Marker()
    line = xt.Line(elements=elements, particle_ref=xt.Particles(q0=charge))
    knobs.install_knobs(line, {key: recipe[key] for key in ('ip_dy', 'ip_dpy')})
    records = line.metadata['correction_knobs']
    assert line['on_ip_dy_corr'] == line['on_ip_dpy_corr'] == 0.
    for ip, index in [('ipd', ipd_exit), ('ipj', ipj_exit)]:
        for quantity, group in [('dy', 'ip_vertical_dispersion'), ('dpy', 'ip_vertical_dispersion_slope')]:
            command = f'{ip}_{quantity}_corr'
            layout = records[group]['knobs'][command]
            assert line[command] == 0.
            assert layout['exit'] == f'bpm_qf13r.{index}.{beam}'
            assert layout['weight_elements'][f'{ip}_{quantity}_weight_sdy_right'] == {
                f'sdy1r.{4 * index}.{beam}': 1, f'sdy2r.{4 * index}.{beam}': -1}


def test_same_sign_pair_rejected_before_installation():
    recipe, line = one_ip_recipe_and_line()
    pair = ip_entry(recipe['ip_dy'], 'ipa')['targets'][-1]['elements']
    for name in pair:
        pair[name] = 1
    variables = set(line.vars.keys())
    with pytest.raises(ValueError):
        knobs.install_ip_dy_knob(line, recipe['ip_dy'], ip='ipa')
    assert set(line.vars.keys()) == variables


def test_ip_command_uses_the_switch_named_in_its_definition():
    recipe, line = one_ip_recipe_and_line()
    entry = ip_entry(recipe['ip_dy'], 'ipa')
    recipe['ip_dy']['switch'] = 'enable_dispersion'
    weight = entry['targets'][0]
    magnet, sign = next(iter(weight['elements'].items()))

    knobs.install_lattice_knobs(line, recipe)
    line[dy_knob] = 2.e-4
    assert line[magnet].ksl[1] == 0.
    line[recipe['ip_dy']['switch']] = 1.
    assert line[magnet].ksl[1] == pytest.approx(sign * weight['weight']['value'] * line[dy_knob])
    assert 'on_' + dy_knob not in line.vars

    knobs.disable_correction_knobs(line)
    assert line['enable_dispersion'] == line[magnet].ksl[1] == 0.
    assert line[dy_knob] == 2.e-4 and line[weight['weight']['name']] == weight['weight']['value']

    recipe['ip_dy']['switch'] = 'different_switch'
    with pytest.raises(ValueError, match='different trim connections or controls'):
        knobs.install_ip_dy_knob(line, recipe['ip_dy'])
    assert 'different_switch' not in line.vars


@pytest.mark.parametrize('other_group', ['ip_dy', 'ip_dpy'])
def test_each_pair_weight_is_an_independent_control(other_group):
    recipe, line = one_ip_recipe_and_line()
    first_weight = ip_entry(recipe['ip_dy'], 'ipa')['targets'][0]['weight']['name']
    ip_entry(recipe[other_group], 'ipa')['targets'][1]['weight']['name'] = first_weight
    before = set(line.vars.keys())
    with pytest.raises(ValueError):
        knobs.install_lattice_knobs(line, recipe)
    assert set(line.vars.keys()) == before


def test_nominal_opposite_pairs_close_both_commands():
    line, recipe = native_line(), ip_recipe()
    assert {key for key in recipe if key.startswith(('ip_dy', 'ip_dpy'))} == {'ip_dy', 'ip_dpy'}
    definitions = {group: recipe[group] for group in ('ip_dy', 'ip_dpy')}
    for group, installer in [('ip_dy', knobs.install_ip_dy_knob),
                             ('ip_dpy', knobs.install_ip_dpy_knob)]:
        entries = recipe[group]
        requested = installer(line, entries, check_only=True)
        assert set(ips(entries)) == {'ipa', 'ipd', 'ipg', 'ipj'}
        assert all(name not in line.vars and 'on_' + name not in line.vars for name in requested)
        assert installer(line, entries, ip='ipa') == [ip_entry(entries, 'ipa')['knob_name']]
        assert ip_entry(entries, 'ipd')['knob_name'] not in line.vars

    installed = knobs.install_lattice_knobs(line, definitions)
    assert set(installed['ip_dy']) == {f'{ip}_dy_corr' for ip in ips(recipe['ip_dy'])}
    assert set(installed['ip_dpy']) == {f'{ip}_dpy_corr' for ip in ips(recipe['ip_dpy'])}
    options = dict(method='4d', chrom=False, coupling_edw_teng=True)
    reference = line.twiss(**options)
    sides = {'ipa': (12, 0), 'ipd': (0, 4), 'ipg': (4, 8), 'ipj': (8, 12)}
    for ip, (left, right) in sides.items():
        dy_name = ip_entry(recipe['ip_dy'], ip)['knob_name']
        dpy_name = ip_entry(recipe['ip_dpy'], ip)['knob_name']
        assert line[dy_name] == line[dpy_name] == 0.
        groups = [w['elements'] for w in ip_entry(recipe['ip_dy'], ip)['targets']]
        assert groups == [w['elements'] for w in ip_entry(recipe['ip_dpy'], ip)['targets']]
        assert {frozenset(pair) for pair in groups} == {
            frozenset((f'{family}1{side}.{idx}.p', f'{family}2{side}.{idx}.p'))
            for family in ('sdy', 'sfx') for side, idx in [('l', left), ('r', right)]}
        assert all(sorted(pair.values()) == [-1, 1] for pair in groups)
        end = ip_entry(recipe['ip_dy'], ip)['exit']
        assert end == ip_entry(recipe['ip_dpy'], ip)['exit']
        start_s = reference['s', f'bpm_qf13l.{left // 4}.p']
        end_s = reference['s', end]
        if start_s < end_s:
            outside = (reference.s <= start_s) | (reference.s >= end_s)
        else:  # The IPA insertion crosses the origin.
            outside = (reference.s >= end_s) & (reference.s <= start_s)

        line['on_ip_dy_corr'], line['on_ip_dpy_corr'] = 1., 1.
        for dy, dpy in [(1e-4, 0.), (0., -1e-4), (1e-4, 1e-4)]:
            line[dy_name], line[dpy_name] = dy, dpy
            for pair in groups:
                a, b = pair
                assert line[a].ksl[1] == pytest.approx(-line[b].ksl[1], abs=1e-16)
            tw = line.twiss(**options)
            for quantity, requested in [('dy', dy), ('dpy', dpy)]:
                assert tw[quantity, ip] - reference[quantity, ip] == pytest.approx(requested, abs=1e-8)
                assert np.max(abs((tw[quantity] - reference[quantity])[outside])) < 1e-8
            if dy == 0.:  # The four opposite-sign pairs suppress first-order coupling.
                for rdt, limit in [('f1001', 5e-7), ('f1010', 8e-8)]:
                    assert np.max(abs((tw[rdt] - reference[rdt])[outside])) < limit
        line[dy_name], line[dpy_name] = 0., 0.

    # Simultaneous commands at all four IPs should reproduce each selected target.
    for i, ip in enumerate(sides):
        sign = (-1) ** i
        line[f'{ip}_dy_corr'], line[f'{ip}_dpy_corr'] = sign * 1e-4, -sign * 8e-5
    combined = line.twiss(**options)
    for ip in sides:
        end = ip_entry(recipe['ip_dy'], ip)['exit']
        for q in ('dy', 'dpy'):
            assert combined[q, ip] - reference[q, ip] == pytest.approx(line[f'{ip}_{q}_corr'], abs=1e-8)
            assert combined[q, end] == pytest.approx(reference[q, end], abs=1e-8)


def test_individual_calibrations_and_reload(tmp_path, monkeypatch):
    line, recipe = native_line(), ip_recipe()
    line.ref['sf1a.0.p'].ksl[1] += 1e-7
    exit_name = ip_entry(recipe['ip_dy'], 'ipa')['exit']
    knobs.install_ip_dy_knob(line, recipe['ip_dy'], ip='ipa')
    knobs.install_ip_dpy_knob(line, recipe['ip_dpy'], ip='ipa')
    line['on_ip_dy_corr'], line[dy_knob] = 1., 20e-6
    line[dpy_knob] = -31e-6  # Stored setting of an initially disabled knob.

    for i, command, other, matcher in [(1, dpy_knob, dy_knob, knobs.match_ip_dpy_knob),
                                       (0, dy_knob, dpy_knob, knobs.match_ip_dy_knob)]:
        line[line.metadata['correction_knobs']['switches'][command]] = 0.
        before = dispersion(line, exit_name)
        other_value = line[other]
        targets = []
        match = xt.Line.match

        def trace_match(model, *args, **kwargs):
            opt = match(model, *args, **kwargs)
            targets.append({t.tar: t.value for t in opt.targets})
            return opt

        with monkeypatch.context() as patch:
            patch.setattr(xt.Line, 'match', trace_match)
            fitted = matcher(line, recipe, ip='ipa', amplitude=8e-5)['ipa']
        group = 'ip_dy' if i == 0 else 'ip_dpy'
        names = {pair['weight']['name'] for pair in ip_entry(recipe[group], 'ipa')['targets']}
        assert fitted['weights'] == {name: line[name] for name in names}
        assert all(name + '_offset' not in line.vars for name in names)
        coordinate = 'dy' if i == 0 else 'dpy'
        assert [t[coordinate, 'ipa'] for t in targets] == pytest.approx(
            [before[i] - 8e-5, before[i] + 8e-5], abs=1e-12)
        assert line[command] == line[line.metadata['correction_knobs']['switches'][command]] == 0.
        assert line[other] == other_value and line[line.metadata['correction_knobs']['switches'][other]] == 1.
        assert dispersion(line, exit_name) == pytest.approx(before, abs=1e-10)
        line[line.metadata['correction_knobs']['switches'][command]] = 1.
        for value in (0., -15e-6, 30e-6):
            line[command] = value
            expected = before.copy()
            expected[i] += value
            assert dispersion(line, exit_name) == pytest.approx(expected, abs=1e-8)
        line[line.metadata['correction_knobs']['switches'][command]] = 0.
        assert dispersion(line, exit_name) == pytest.approx(before, abs=1e-10)
        line[line.metadata['correction_knobs']['switches'][command]] = 1.

    # Reinstallation on a prepared line preserves the active command and its fitted weights.
    path = tmp_path / 'prepared.json'
    line.to_json(path)
    line = xt.load(path, with_progress=False)
    before = dispersion(line, exit_name)
    knobs.install_ip_dy_knob(line, recipe['ip_dy'], ip='ipa')
    knobs.install_ip_dpy_knob(line, recipe['ip_dpy'], ip='ipa')
    assert dispersion(line, exit_name) == pytest.approx(before, abs=1e-10)
    line[dy_knob] += 10e-6
    assert dispersion(line, exit_name) - before == pytest.approx((10e-6, 0., 0., 0.), abs=1e-8)


def test_independent_commands_on_radiating_line():
    line = native_line()
    recipe = ip_recipe()
    exit_name = ip_entry(recipe['ip_dy'], 'ipa')['exit']
    line.configure_radiation(model='mean')
    line.compensate_radiation_energy_loss()
    baseline = dispersion(line, exit_name, method='6d')

    knobs.match_ip_dy_knob(line, recipe, ip='ipa')
    knobs.match_ip_dpy_knob(line, recipe, ip='ipa')
    line['on_ip_dy_corr'], line['on_ip_dpy_corr'] = 1., 1.
    # Reverse one command at a time with the other command held away from zero.
    for dy, dpy in [(1e-4, 1e-4), (-1e-4, 1e-4), (-1e-4, -1e-4)]:
        line[dy_knob], line[dpy_knob] = dy, dpy
        measured = dispersion(line, exit_name, method='6d')
        assert measured - baseline == pytest.approx([dy, dpy, 0., 0.], rel=0, abs=2e-9)


def test_failed_match_preserves_the_operating_line(monkeypatch):
    line, recipe = native_line(), ip_recipe()
    knobs.install_ip_dy_knob(line, recipe['ip_dy'], ip='ipa')
    line['on_ip_dy_corr'], line[dy_knob] = .25, 60e-6
    initial = set(line.vars.keys())
    strength = line['sdy1l.12.p'].ksl[1]

    def fail(*args, **kwargs):
        raise RuntimeError('unreachable target')

    monkeypatch.setattr(xt.Line, 'match', fail)
    with pytest.raises(RuntimeError, match='unreachable target'):
        knobs.match_ip_dpy_knob(line, recipe, ip='ipa')
    assert set(line.vars.keys()) == initial
    assert line['on_ip_dy_corr'] == .25 and line[dy_knob] == 60e-6
    assert line['sdy1l.12.p'].ksl[1] == strength


def test_calibrating_one_ip_preserves_an_active_sibling_at_another_ip(monkeypatch):
    recipe = ip_recipe()
    section = recipe['ip_dy']
    entries = [ip_entry(section, name) for name in ('ipa', 'ipd')]
    elements = {}
    for knob in entries:
        elements[knob['match_at']] = xt.Marker()
        elements[knob['exit']] = xt.Marker()
        for target in knob['targets']:
            elements.update({host: xt.Sextupole(length=.6) for host in target['elements']})
    line = xt.Line(elements=elements)
    group = dict(switch=section['switch'], knobs=entries)
    knobs.install_ip_dy_knob(line, group)
    line['on_ip_dy_corr'] = .75
    line['ipa_dy_corr'], line['ipd_dy_corr'] = 1e-4, -2e-4
    ipd_trim = line['sdy2l.0.p'].ksl[1]
    assert ipd_trim != 0.

    def observe(model, **kwargs):
        assert model['sdy2l.12.p'].ksl[1] == 0.  # IPA command is disconnected for the fit.
        assert model['sdy2l.0.p'].ksl[1] == ipd_trim
        return {(q, at): 0. for q in ('dy', 'dpy') for at in ('ipa', entries[0]['exit'])}

    monkeypatch.setattr(xt.Line, 'twiss', observe)
    monkeypatch.setattr(xt.Line, 'match', lambda *args, **kwargs: None)
    knobs.match_ip_dy_knob(line, {'ip_dy': group}, ip='ipa')
    assert line['ipa_dy_corr'] == 0.
    assert (line['on_ip_dy_corr'], line['ipd_dy_corr'], line['sdy2l.0.p'].ksl[1]) == (.75, -2e-4, ipd_trim)


def test_switchless_ip_command_can_use_fixed_unit_weights():
    recipe, line = one_ip_recipe_and_line()
    section = recipe['ip_dy']
    del section['switch']
    target = ip_entry(section, 'ipa')['targets'][0]
    del target['weight']
    knobs.install_ip_dy_knob(line, section)
    line['ipa_dy_corr'] = 2.e-4
    for magnet, sign in target['elements'].items():
        assert line[magnet].ksl[1] == sign * 2.e-4
    assert 'on_ip_dy_corr' not in line.vars
    knobs.install_ip_dy_knob(line, section)
    with pytest.raises(ValueError, match='named weight'):
        knobs.match_ip_dy_knob(line, recipe, ip='ipa')
