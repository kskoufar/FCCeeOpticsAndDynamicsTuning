"""IP dispersion knobs on the native and prepared LCC_107.0.3 Z positron lines."""

from pathlib import Path

import numpy as np
import pytest
import xtrack as xt

from ip_knob_entries import entry as ip_entry, ips

from lattice_preparation import knobs, lattice_io
from optics_tuning.workflows.correction_workflow import ideal_knob_settings


PROJECT = Path(__file__).resolve().parents[1]
MODEL = PROJECT / 'model_definitions/LCC_107.0.3/z'
DY, DPY = 'ipa_dy_corr', 'ipa_dpy_corr'


def native_line_and_recipe():
    lattice = MODEL / 'lattices/fccee_z.json'
    if not lattice.is_file():
        pytest.skip('The native LCC_107.0.3 Z lattice is not cached')
    return (xt.load(lattice, with_progress=False)['fccee_p_ring'],
            lattice_io.read_yaml(MODEL / 'knobs/fccee_z_knobs.yaml'))


def dispersion(line, exit_name, method='4d', ip='ipa'):
    tw = line.twiss(method=method, chrom=False)
    return np.array([tw[q, name] for name in (ip, exit_name) for q in ('dy', 'dpy')])


def one_ip_recipe_and_line(ip='ipa'):
    """Build the selected IP's magnets and markers for installer tests without a full lattice."""
    recipe = lattice_io.read_yaml(MODEL / 'knobs/fccee_z_knobs.yaml')
    recipe = {key: dict(switch=recipe[key]['switch'], knobs=[ip_entry(recipe[key], ip)]) for key in ('IP_DY', 'IP_DPY')}
    entry = ip_entry(recipe['IP_DY'], ip)
    elements = {name: xt.Sextupole(length=.6) for p in entry['targets'] for name in p['elements']}
    elements.update({ip: xt.Marker(), entry['exit']: xt.Marker()})
    return recipe, xt.Line(elements=elements)


def test_same_sign_pair_rejected_before_installation():
    recipe, line = one_ip_recipe_and_line()
    pair = ip_entry(recipe['IP_DY'], 'ipa')['targets'][-1]['elements']
    for name in pair:
        pair[name] = 1
    variables = set(line.vars.keys())
    with pytest.raises(ValueError):
        knobs.install_ip_dy_knob(line, recipe['IP_DY'], ip='ipa')
    assert set(line.vars.keys()) == variables


def test_ip_command_uses_the_switch_named_in_its_definition():
    recipe, line = one_ip_recipe_and_line()
    entry = ip_entry(recipe['IP_DY'], 'ipa')
    recipe['IP_DY']['switch'] = 'enable_dispersion'
    weight = entry['targets'][0]
    magnet, sign = next(iter(weight['elements'].items()))

    knobs.install_lattice_knobs(line, recipe)
    line[DY] = 2.e-4
    assert line[magnet].ksl[1] == 0.
    line[recipe['IP_DY']['switch']] = 1.
    assert line[magnet].ksl[1] == pytest.approx(sign * weight['weight']['value'] * line[DY])
    assert 'on_' + DY not in line.vars

    recipe['IP_DY']['switch'] = 'different_switch'
    with pytest.raises(ValueError, match='different trim connections or controls'):
        knobs.install_ip_dy_knob(line, recipe['IP_DY'])
    assert 'different_switch' not in line.vars


@pytest.mark.parametrize('other_group', ['IP_DY', 'IP_DPY'])
def test_each_pair_weight_is_an_independent_control(other_group):
    recipe, line = one_ip_recipe_and_line()
    first_weight = ip_entry(recipe['IP_DY'], 'ipa')['targets'][0]['weight']['name']
    ip_entry(recipe[other_group], 'ipa')['targets'][1]['weight']['name'] = first_weight
    before = set(line.vars.keys())
    with pytest.raises(ValueError):
        knobs.install_lattice_knobs(line, recipe)
    assert set(line.vars.keys()) == before


@pytest.mark.parametrize('previous_paired', [False, True], ids=['SDM layout', 'experimental names'])
def test_earlier_dispersion_installation_cannot_stack_with_new_one(previous_paired):
    recipe, line = one_ip_recipe_and_line()
    entry = ip_entry(recipe['IP_DY'], 'ipa')
    if previous_paired:
        command, group = 'ipa_dy_v2_corr', 'ip_vertical_dispersion_v2'
        hosts = {p['weight']['name'].replace('_dy_', '_dy_v2_'): p['elements'] for p in entry['targets']}
        old_exit = entry['exit']
    else:
        command, group = 'ipa_dy_corr', 'ip_vertical_dispersion'
        hosts = {'ipa_dy_weight_sdm_left': {'sdm1l.6': 1}}
        old_exit = 'bpm_qd7r.0'
        line.append('sdm1l.6', xt.Sextupole(length=.6))

    switch = 'on_' + command
    line[command], line[switch] = 1e-4, 1.
    for weight, magnets in hosts.items():
        line[weight] = .5
        for magnet, sign in magnets.items():
            line.ref[magnet].ksl[1] += sign * line.ref[switch] * line.ref[weight] * line.ref[command]
    line.metadata['correction_knobs'] = {
        group: {'knobs': {command: {'ip': 'ipa', 'exit': old_exit, 'weight_elements': hosts}}},
        'switches': {command: switch},
    }
    before = line.to_dict()
    with pytest.raises(ValueError, match='source lattice'):
        knobs.install_ip_dy_knob(line, recipe['IP_DY'], ip='ipa')
    np.testing.assert_equal(line.to_dict(), before)


def test_sdm_slope_rejects_an_archived_sfx_knob_with_the_same_name():
    recipe, line = one_ip_recipe_and_line('ipd')
    for magnet in ('sdm1l.0', 'sdm1r.2'):
        line.append(magnet, xt.Sextupole(length=.6))
    line.append('bpm_qd7r.1', xt.Marker())
    # Recreate the saved four-pair experiment under its original command and metadata names.
    entry = ip_entry(recipe['IP_DPY'], 'ipd')
    entry['knob_name'] = 'ipd_dpy_v2_corr'
    for trim in entry['targets']:
        trim['weight']['name'] = trim['weight']['name'].replace('_dpy_', '_dpy_v2_')
    knobs.install_ip_dpy_knob(line, recipe['IP_DPY'], ip='ipd')
    records = line.metadata['correction_knobs']
    records['ip_vertical_dispersion_slope_v2'] = records.pop('ip_vertical_dispersion_slope')
    line['ipd_dpy_v2_corr'], line['on_ip_dpy_v2_corr'] = 1e-4, .75
    before = line.to_dict()
    with pytest.raises(ValueError):
        knobs.install_ip_dpy_knob_v2(line, ip='ipd')
    np.testing.assert_equal(line.to_dict(), before)


def test_nominal_opposite_pairs_close_both_commands():
    line, recipe = native_line_and_recipe()
    assert {key for key in recipe if key.startswith(('IP_DY', 'IP_DPY'))} == {'IP_DY', 'IP_DPY'}
    definitions = {group: recipe[group] for group in ('IP_DY', 'IP_DPY')}
    for group, installer in [('IP_DY', knobs.install_ip_dy_knob),
                             ('IP_DPY', knobs.install_ip_dpy_knob)]:
        entries = recipe[group]
        requested = installer(line, entries, check_only=True)
        assert set(ips(entries)) == {'ipa', 'ipd', 'ipg', 'ipj'}
        assert all(name not in line.vars and 'on_' + name not in line.vars for name in requested)
        assert installer(line, entries, ip='ipa') == [ip_entry(entries, 'ipa')['knob_name']]
        assert ip_entry(entries, 'ipd')['knob_name'] not in line.vars

    installed = knobs.install_lattice_knobs(line, definitions)
    assert set(installed['ip_dy']) == {f'{ip}_dy_corr' for ip in ips(recipe['IP_DY'])}
    assert set(installed['ip_dpy']) == {f'{ip}_dpy_corr' for ip in ips(recipe['IP_DPY'])}
    options = dict(method='4d', chrom=False, coupling_edw_teng=True)
    reference = line.twiss(**options)
    sides = {'ipa': (12, 0), 'ipd': (0, 4), 'ipg': (4, 8), 'ipj': (8, 12)}
    for ip, (left, right) in sides.items():
        dy_name = ip_entry(recipe['IP_DY'], ip)['knob_name']
        dpy_name = ip_entry(recipe['IP_DPY'], ip)['knob_name']
        assert line[dy_name] == line[dpy_name] == 0.
        groups = [w['elements'] for w in ip_entry(recipe['IP_DY'], ip)['targets']]
        assert groups == [w['elements'] for w in ip_entry(recipe['IP_DPY'], ip)['targets']]
        assert {frozenset(pair) for pair in groups} == {
            frozenset((f'{family}1{side}.{idx}', f'{family}2{side}.{idx}'))
            for family in ('sdy', 'sfx') for side, idx in [('l', left), ('r', right)]}
        assert all(sorted(pair.values()) == [-1, 1] for pair in groups)
        end = ip_entry(recipe['IP_DY'], ip)['exit']
        last_trim = reference.rows.indices[f'sfx2r.{right}'][0]
        assert end == ip_entry(recipe['IP_DPY'], ip)['exit'] == reference.name[last_trim + 1]
        start_s, end_s = reference['s', f'sfx2l.{left}'], reference['s', end]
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
        end = ip_entry(recipe['IP_DY'], ip)['exit']
        for q in ('dy', 'dpy'):
            assert combined[q, ip] - reference[q, ip] == pytest.approx(line[f'{ip}_{q}_corr'], abs=1e-8)
            assert combined[q, end] == pytest.approx(reference[q, end], abs=1e-8)


def test_individual_calibrations_and_reload(tmp_path, monkeypatch):
    line, recipe = native_line_and_recipe()
    line.ref['sf1a.0'].ksl[1] += 1e-7
    exit_name = ip_entry(recipe['IP_DY'], 'ipa')['exit']
    knobs.install_ip_dy_knob(line, recipe['IP_DY'], ip='ipa')
    knobs.install_ip_dpy_knob(line, recipe['IP_DPY'], ip='ipa')
    line['on_ip_dy_corr'], line[DY] = 1., 20e-6
    line[DPY] = -31e-6  # Stored setting of an initially disabled knob.

    for i, command, other, matcher in [(1, DPY, DY, knobs.match_ip_dpy_knob),
                                       (0, DY, DPY, knobs.match_ip_dy_knob)]:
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
        group = 'IP_DY' if i == 0 else 'IP_DPY'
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
    knobs.install_ip_dy_knob(line, recipe['IP_DY'], ip='ipa')
    knobs.install_ip_dpy_knob(line, recipe['IP_DPY'], ip='ipa')
    assert dispersion(line, exit_name) == pytest.approx(before, abs=1e-10)
    line[DY] += 10e-6
    assert dispersion(line, exit_name) - before == pytest.approx((10e-6, 0., 0., 0.), abs=1e-8)


def test_independent_commands_on_prepared_radiating_line():
    lattice = PROJECT / 'prepared_lattices/LCC_107.0.3/z/prepared_lattice.json'
    if not lattice.is_file():
        pytest.skip('The prepared LCC_107.0.3 Z lattice is not cached')
    line = xt.load(lattice, with_progress=False)
    recipe = lattice_io.read_yaml(MODEL / 'knobs/fccee_z_knobs.yaml')
    exit_name = ip_entry(recipe['IP_DY'], 'ipa')['exit']
    line.configure_radiation(model='mean')
    baseline = dispersion(line, exit_name, method='6d')

    knobs.match_ip_dy_knob(line, recipe, ip='ipa')
    knobs.match_ip_dpy_knob(line, recipe, ip='ipa')
    line['on_ip_dy_corr'], line['on_ip_dpy_corr'] = 1., 1.
    # Reverse one command at a time with the other command held away from zero.
    for dy, dpy in [(1e-4, 1e-4), (-1e-4, 1e-4), (-1e-4, -1e-4)]:
        line[DY], line[DPY] = dy, dpy
        measured = dispersion(line, exit_name, method='6d')
        assert measured - baseline == pytest.approx([dy, dpy, 0., 0.], rel=0, abs=2e-9)


def test_failed_match_preserves_the_operating_line(monkeypatch):
    line, recipe = native_line_and_recipe()
    knobs.install_ip_dy_knob(line, recipe['IP_DY'], ip='ipa')
    line['on_ip_dy_corr'], line[DY] = .25, 60e-6
    initial = set(line.vars.keys())
    strength = line['sdy1l.12'].ksl[1]

    def fail(*args, **kwargs):
        raise RuntimeError('unreachable target')

    monkeypatch.setattr(xt.Line, 'match', fail)
    with pytest.raises(RuntimeError, match='unreachable target'):
        knobs.match_ip_dpy_knob(line, recipe, ip='ipa')
    assert set(line.vars.keys()) == initial
    assert line['on_ip_dy_corr'] == .25 and line[DY] == 60e-6
    assert line['sdy1l.12'].ksl[1] == strength


def test_optional_sdm_slope_installs_and_closes_at_each_ip():
    line, recipe = native_line_and_recipe()
    knobs.install_lattice_knobs(line, {key: recipe[key] for key in ('IP_DY', 'IP_DPY')})
    commands = {f'{ip}_dpy_v2_corr' for ip in ips(recipe['IP_DPY'])}
    assert commands.isdisjoint(line.vars.keys())
    assert set(knobs.install_ip_dpy_knob_v2(line, check_only=True)) == commands
    assert commands.isdisjoint(line.vars.keys())
    assert knobs.install_ip_dpy_knob_v2(line, ip='ipd') == ['ipd_dpy_v2_corr']
    assert 'ipa_dpy_v2_corr' not in line.vars
    assert set(knobs.install_ip_dpy_knob_v2(line)) == commands

    reference = line.twiss(method='4d', chrom=False)
    # Each IP has two SDM singles and one signed SDY pair on either side.
    locations = {'ipa': (6, 0, 12, 0), 'ipd': (0, 2, 0, 4),
                 'ipg': (2, 4, 4, 8), 'ipj': (4, 6, 8, 12)}
    for index, (ip, (sdm_l, sdm_r, sdy_l, sdy_r)) in enumerate(locations.items()):
        command = f'{ip}_dpy_v2_corr'
        switch = 'on_ip_dpy_v2_corr'
        assert line[command] == line[switch] == 0.
        line[switch], line[command] = 1., -1e-4
        sdms = (f'sdm1l.{sdm_l}', f'sdm1r.{sdm_r}')
        sdys = (f'sdy2l.{sdy_l}', f'sdy1l.{sdy_l}', f'sdy1r.{sdy_r}', f'sdy2r.{sdy_r}')
        trims = [line[name].ksl[1] for name in (*sdms, *sdys)]
        assert all(value != 0. for value in trims)
        assert trims[2] == -trims[3] and trims[4] == -trims[5]
        assert all(line[name].ksl[1] == 0. for pair in ip_entry(recipe['IP_DPY'], ip)['targets']
                   for name in pair['elements'] if name.startswith('sfx'))
        tw = line.twiss(method='4d', chrom=False)
        exit_name = f'bpm_qd7r.{index}'
        delta = [tw[q, marker] - reference[q, marker] for marker in (ip, exit_name)
                 for q in ('dy', 'dpy')]
        np.testing.assert_allclose(delta, [0., -1e-4, 0., 0.], atol=1e-8, rtol=0.)
        # Reinstalling either design preserves the optional knob's command and connections.
        knobs.install_ip_dpy_knob(line, recipe['IP_DPY'], ip=ip)
        knobs.install_ip_dpy_knob_v2(line, ip=ip)
        assert [line[name].ksl[1] for name in (*sdms, *sdys)] == trims
        line[switch] = 0.
        assert all(line[name].ksl[1] == 0. for name in (*sdms, *sdys))
        line[command] = 0.


def test_optional_sdm_slope_matches_with_main_knobs_active():
    line, recipe = native_line_and_recipe()
    line.ref['sf1a.0'].ksl[1] += 1e-7
    knobs.install_ip_dy_knob(line, recipe['IP_DY'], ip='ipd')
    knobs.install_ip_dpy_knob(line, recipe['IP_DPY'], ip='ipd')
    main = {'ipd_dy_corr': 2e-5, 'ipd_dpy_corr': 3e-5, 'on_ip_dy_corr': 1., 'on_ip_dpy_corr': 1.}
    line.set(main)
    before = dispersion(line, 'bpm_qd7r.1', ip='ipd')
    fitted = knobs.match_ip_dpy_knob_v2(line, ip='ipd')['ipd']
    assert len(fitted['weights']) == 4
    clean = ideal_knob_settings(line)
    assert clean['ipd_dpy_v2_corr'] == clean['on_ip_dpy_v2_corr'] == 0.
    assert all(line[name] == value for name, value in main.items())
    assert line['ipd_dpy_v2_corr'] == line['on_ip_dpy_v2_corr'] == 0.
    line['on_ip_dpy_v2_corr'] = 1.
    for value in (0., -5e-5, 5e-5):
        line['ipd_dpy_v2_corr'] = value
        expected = before.copy()
        expected[1] += value
        np.testing.assert_allclose(dispersion(line, 'bpm_qd7r.1', ip='ipd'), expected, atol=1e-8, rtol=0.)
    line['on_ip_dpy_v2_corr'] = 0.
    np.testing.assert_allclose(dispersion(line, 'bpm_qd7r.1', ip='ipd'), before, atol=1e-10, rtol=0.)


def test_calibrating_one_ip_preserves_an_active_sibling_at_another_ip(monkeypatch):
    recipe = lattice_io.read_yaml(MODEL / 'knobs/fccee_z_knobs.yaml')
    section = recipe['IP_DY']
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
    ipd_trim = line['sdy2l.0'].ksl[1]
    assert ipd_trim != 0.

    def observe(model, **kwargs):
        assert model['sdy2l.12'].ksl[1] == 0.  # IPA command is disconnected for the fit.
        assert model['sdy2l.0'].ksl[1] == ipd_trim
        return {(q, at): 0. for q in ('dy', 'dpy') for at in ('ipa', entries[0]['exit'])}

    monkeypatch.setattr(xt.Line, 'twiss', observe)
    monkeypatch.setattr(xt.Line, 'match', lambda *args, **kwargs: None)
    knobs.match_ip_dy_knob(line, {'IP_DY': group}, ip='ipa')
    assert line['ipa_dy_corr'] == 0.
    assert (line['on_ip_dy_corr'], line['ipd_dy_corr'], line['sdy2l.0'].ksl[1]) == (.75, -2e-4, ipd_trim)


def test_switchless_ip_command_can_use_fixed_unit_weights():
    recipe, line = one_ip_recipe_and_line()
    section = recipe['IP_DY']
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
