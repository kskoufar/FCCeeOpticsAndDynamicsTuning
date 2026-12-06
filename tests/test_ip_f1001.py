"""Compatibility of the original four-trim f1001 recipe on the 107 Z positron line."""

from pathlib import Path

import numpy as np
import pytest
import xtrack as xt

from ip_knob_entries import entry as ip_entry, ips

from lattice_preparation import knobs
from optics_tuning.workflows.correction_workflow import ideal_knob_settings


MODEL = Path(__file__).resolve().parents[1] / 'model_definitions/LCC_107.0.3/z'


def native_line():
    lattice = MODEL / 'lattices/fccee_z.json'
    if not lattice.is_file():
        pytest.skip('The native LCC_107.0.3 Z lattice is not cached')
    return xt.load(lattice, with_progress=False)['fccee_p_ring']


def legacy_f1001_recipe():
    """Return the QD0A/SCRAB recipe used by lines saved before independent f1010 knobs."""
    # Each row holds four real-knob weights (QD0AL/R, SCRABL/R) and two imaginary ones (SCRABL/R).
    calibrations = {
        'ipa': (.004383759466, -.004383755356, .0003612757566, -.0003612540924, .01126872645, .01126871604),
        'ipd': (.004383785602, -.004383755222, .0003612167332, -.0003612813538, .01126873414, .01126873709),
        'ipg': (.004383772657, -.004383756821, .0003612183598, -.0003612854800, .01126870486, .01126870717),
        'ipj': (.004383778669, -.004383763554, .0003612675148, -.0003612990581, .01126870474, .01126870694),
    }
    recipe = dict(switch='on_ip_f1001_corr', knobs=[])
    for right, (ip, values) in enumerate(calibrations.items()):
        left = (right - 1) % 4
        magnets = [(f'qd0al.{left}', 'qd0_left'), (f'qd0ar.{right}', 'qd0_right'),
                   (f'scrabl.{4 * left}', 'scrab_left'), (f'scrabr.{4 * right}', 'scrab_right')]
        for part, hosts, weights in [('real', magnets, values[:4]), ('imag', magnets[2:], values[4:])]:
            prefix = f'{ip}_f1001_{part[:2]}'
            recipe['knobs'].append(dict(match_at=ip, component=part, exit=f'bpm_qd10m.{2 * right}',
                                        knob_name=prefix + '_corr', targets=[
                dict(elements=magnet, weight=dict(name=prefix + '_weight_' + role, value=weight))
                for (magnet, role), weight in zip(hosts, weights, strict=True)]))
    return recipe


def twiss(line):
    return line.twiss(method='4d', chrom=False, coupling_edw_teng=True)


@pytest.mark.parametrize('selection', ['qd0al.*', {'qd0al.3': 1, 'qd0ar.0': -1}])
def test_independent_coupling_weight_requires_one_exact_host(selection):
    recipe = legacy_f1001_recipe()
    entry = {part: ip_entry(recipe, 'ipa', part) for part in ('real', 'imag')}
    entry['real']['targets'][0]['elements'] = selection
    line = xt.Line(elements={'ipa': xt.Marker(), entry['real']['exit']: xt.Marker()})
    with pytest.raises(ValueError, match='one exact magnet name'):
        knobs.install_ip_f1001_real_knob(line, recipe, ip='ipa')
    assert entry['real']['knob_name'] not in line.vars


def test_closed_f1001_knobs_at_four_ips():
    line, recipe = native_line(), legacy_f1001_recipe()
    baseline = twiss(line)
    assert set(ips(recipe)) == {'ipa', 'ipd', 'ipg', 'ipj'}
    assert knobs.install_ip_f1001_knobs(line, recipe, ip='ipd') == ['ipd_f1001_re_corr', 'ipd_f1001_im_corr']
    assert 'ipa_f1001_re_corr' not in line.vars
    commands = knobs.install_lattice_knobs(line, {'IP_F1001': recipe})['ip_f1001']
    assert len(commands) == 8 and all(line[name] == 0. for name in commands)
    line[recipe['switch']] = 1.
    reset = ideal_knob_settings(line)
    assert all(reset[name] == 0. for name in commands)

    for ip in ips(recipe):
        entry = {part: ip_entry(recipe, ip, part) for part in ('real', 'imag')}
        re, im = entry['real']['knob_name'], entry['imag']['knob_name']
        # Beam order from the exit clockwise around the ring to the left SCRAB entrance.
        crab_left, crab_right = [w['elements'] for w in entry['imag']['targets']]
        i = baseline.rows.indices[crab_right][0]
        assert baseline.name[i + 1] == entry['real']['exit']
        start, end = baseline['s', crab_left], baseline['s', entry['real']['exit']]
        if start < end:
            outside = (baseline.s <= start) | (baseline.s >= end)
        else:  # The IPA insertion crosses the origin of the line.
            outside = (baseline.s >= end) & (baseline.s <= start)
        for target in (1e-4, 1e-4j, -1e-4 + .7e-4j):
            line[re], line[im] = target.real, target.imag
            tw = twiss(line)
            assert tw['f1001', ip] - baseline['f1001', ip] == pytest.approx(target, abs=1e-8)
            assert np.max(np.abs((tw.f1001 - baseline.f1001)[outside])) < 1e-8
        line[re], line[im] = 0., 0.

    for knob in recipe['knobs']:
        line[knob['knob_name']] = 1e-4 if knob['component'] == 'real' else -5e-5
    combined = twiss(line)
    for ip in ips(recipe):
        assert combined['f1001', ip] - baseline['f1001', ip] == pytest.approx(1e-4 - 5e-5j, abs=1e-8)


def test_rematch_from_zero_preserves_operating_point(monkeypatch):
    line = native_line()
    definitions = legacy_f1001_recipe()
    definitions['knobs'] = [k for k in definitions['knobs'] if k['match_at'] == 'ipa']
    names = []
    for part in ('real', 'imag'):
        for w in ip_entry(definitions, 'ipa', part)['targets']:
            w['weight']['value'] = 0.
            names.append(w['weight']['name'])
    line.ref['sf1a.0'].ksl[1] += 5e-7
    base = twiss(line)
    assert abs(base['f1001', 'ipa']) > 1e-6
    re, im = knobs.install_ip_f1001_knobs(line, definitions)
    line[re], line[im] = 3e-5, -2e-5
    line['on_ip_f1001_corr'] = 1.
    shifts = []
    match = xt.Line.match

    def record_shift(model, *args, **kwargs):
        targets = {target.tar: target.value for target in kwargs['targets']}
        requested = complex(targets['f1001.real', 'ipa'], targets['f1001.imag', 'ipa'])
        shifts.append(requested - base['f1001', 'ipa'])
        return match(model, *args, **kwargs)

    monkeypatch.setattr(xt.Line, 'match', record_shift)
    fitted = knobs.match_ip_f1001_knobs(line, definitions, ip='ipa')
    assert shifts == pytest.approx([-1e-4, 1e-4, -1e-4j, 1e-4j], abs=1e-12)
    assert fitted['ipa'] == {n: line[n] for n in names}
    assert (line[re], line[im]) == (0., 0.)
    assert line['on_ip_f1001_corr'] == 0.
    line['on_ip_f1001_corr'] = 1.
    assert twiss(line)['f1001', 'ipa'] == pytest.approx(base['f1001', 'ipa'], abs=1e-9)
    line[re], line[im] = 3e-5, -2e-5
    fitted_tw = twiss(line)
    assert fitted_tw['f1001', 'ipa'] - base['f1001', 'ipa'] == pytest.approx(3e-5 - 2e-5j, abs=1e-8)
    exit_name = ip_entry(definitions, 'ipa')['exit']
    assert fitted_tw['f1001', exit_name] == pytest.approx(base['f1001', exit_name], abs=1e-8)


@pytest.mark.parametrize('first, second', [('real', 'imag'), ('imag', 'real')])
def test_reinstall_preserves_fields_and_calibration(tmp_path, first, second):
    recipe = legacy_f1001_recipe()
    entry = {part: ip_entry(recipe, 'ipa', part) for part in ('real', 'imag')}
    initial = {'ipa': xt.Marker(), entry['real']['exit']: xt.Marker()}
    for w in entry['real']['targets']:
        name = w['elements']
        if name.startswith('qd0'):
            initial[name] = xt.Quadrupole(length=.75, k1s=.002)
        else:
            initial[name] = xt.Sextupole(length=.6, ksl=[0., .003])
    line = xt.Line(elements=initial)
    knobs.install_coupling_knobs(line)
    installers = {'real': knobs.install_ip_f1001_real_knob, 'imag': knobs.install_ip_f1001_imag_knob}
    first_only = dict(switch=recipe['switch'], knobs=[entry[first]])
    installers[first](line, first_only, check_only=True)
    re, im = entry['real']['knob_name'], entry['imag']['knob_name']
    assert re not in line.vars and im not in line.vars
    assert installers[first](line, first_only) == [entry[first]['knob_name']]
    assert entry[second]['knob_name'] not in line.vars
    assert all(w['weight']['name'] not in line.vars for w in entry[second]['targets'])
    assert installers[second](line, recipe, ip='ipa') == [entry[second]['knob_name']]
    line[re], line[im] = 1e-4, 2e-4
    line['on_ip_f1001_corr'] = .25
    q = entry['real']['targets'][0]
    left = entry['imag']['targets'][0]
    line[q['weight']['name']] = .009
    line['dk1sl_coupling_' + left['elements']] = .005
    path = tmp_path / 'prepared.json'
    line.to_json(path)
    line = xt.load(path, with_progress=False)
    knobs.install_ip_f1001_knobs(line, recipe, ip='ipa')
    assert (line[re], line[im], line[q['weight']['name']]) == (1e-4, 2e-4, .009)
    assert line['on_ip_f1001_corr'] == .25
    assert line[q['elements']].k1s == pytest.approx(.002 + .25 * .009 * line[re] / .75)
    real_weight = next(w['weight']['name'] for w in entry['real']['targets'] if w['elements'] == left['elements'])
    expected = .003 + .005 + .25 * line[real_weight] * line[re] + .25 * line[left['weight']['name']] * line[im]
    assert line[left['elements']].ksl[1] == pytest.approx(expected)
    assert left['weight']['name'] not in ideal_knob_settings(line)


@pytest.mark.parametrize('bad_entry', ['missing_component', 'unknown_component', 'duplicate', 'selector'])
def test_invalid_component_or_target_fails_before_batch_installation(bad_entry):
    recipe = legacy_f1001_recipe()
    real = ip_entry(recipe, 'ipa', 'real')
    line = xt.Line(elements={'ipa': xt.Marker(), real['exit']: xt.Marker()})
    for target in real['targets']:
        line.append(target['elements'], xt.Quadrupole(length=.75))
    recipe['knobs'] = [real.copy(), ip_entry(recipe, 'ipa', 'imag').copy()]
    if bad_entry == 'duplicate':
        recipe['knobs'][1]['component'] = 'real'
    elif bad_entry == 'missing_component':
        del recipe['knobs'][1]['component']
    elif bad_entry == 'unknown_component':
        recipe['knobs'][1]['component'] = 'imga'
    else:
        recipe['knobs'][1]['targets'] = [dict(variables='kq')]
    with pytest.raises(ValueError, match='component|duplicate|elements'):
        knobs.install_knobs(line, {'IP_F1001': recipe})
    assert real['knob_name'] not in line.vars


def test_reinstall_detects_a_detached_rdt_trim():
    recipe = legacy_f1001_recipe()
    knob = ip_entry(recipe, 'ipa', 'real')
    line = xt.Line(elements={'ipa': xt.Marker(), knob['exit']: xt.Marker()})
    for target in knob['targets']:
        line.append(target['elements'], xt.Quadrupole(length=.75))
    knobs.install_ip_f1001_real_knob(line, recipe, ip='ipa')
    host = knob['targets'][0]['elements']
    line.ref[host].k1s = 0.
    with pytest.raises(ValueError, match='missing its expected skew trim'):
        knobs.install_ip_f1001_real_knob(line, recipe, ip='ipa')
