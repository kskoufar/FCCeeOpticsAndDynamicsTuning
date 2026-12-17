"""Installation, calibration and reloading of the IP difference-resonance knobs."""

import pytest
import xtrack as xt

from ip_knob_entries import entry as ip_entry, ip_recipe, native_line

from lattice_preparation import knobs
from optics_tuning.workflows.correction_workflow import ideal_knob_settings


def twiss(line):
    return line.twiss(method='4d', chrom=False, coupling_edw_teng=True)


@pytest.mark.parametrize('selection', ['qd0al.*', {'qd0al.3': 1, 'qd0ar.0': -1}])
def test_independent_coupling_weight_requires_one_exact_host(selection):
    recipe = ip_recipe()['IP_F1001']
    entry = {part: ip_entry(recipe, 'ipa', part) for part in ('real', 'imag')}
    entry['real']['targets'][0]['elements'] = selection
    line = xt.Line(elements={'ipa': xt.Marker(), entry['real']['exit']: xt.Marker()})
    with pytest.raises(ValueError, match='one exact magnet name'):
        knobs.install_ip_f1001_real_knob(line, recipe, ip='ipa')
    assert entry['real']['knob_name'] not in line.vars


def test_rematch_from_zero_preserves_operating_point(monkeypatch):
    line = native_line()
    definitions = ip_recipe()['IP_F1001']
    definitions['knobs'] = [k for k in definitions['knobs'] if k['match_at'] == 'ipa']
    names = []
    for part in ('real', 'imag'):
        for w in ip_entry(definitions, 'ipa', part)['targets']:
            w['weight']['value'] = 0.
            names.append(w['weight']['name'])
    line.ref['sf1a.0.p'].ksl[1] += 5e-7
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
    recipe = {'IP_F1001': definitions}
    amplitude = 2e-5
    real = knobs.match_ip_f1001_real_knob(line, recipe, ip='ipa', amplitude=amplitude)
    imag = knobs.match_ip_f1001_imag_knob(line, recipe, ip='ipa', amplitude=amplitude)
    assert shifts == pytest.approx([-amplitude, amplitude, -1j * amplitude, 1j * amplitude], abs=1e-12)
    fitted = real['ipa']['weights'] | imag['ipa']['weights']
    assert fitted == {n: line[n] for n in names}
    assert (line[re], line[im]) == (0., 0.)
    assert line['on_ip_f1001_corr'] == 0.
    line['on_ip_f1001_corr'] = 1.
    assert twiss(line)['f1001', 'ipa'] == pytest.approx(base['f1001', 'ipa'], abs=1e-9)
    exit_name = ip_entry(definitions, 'ipa')['exit']
    for shift in (-amplitude, amplitude, -1j * amplitude, 1j * amplitude):
        line[re], line[im] = shift.real, shift.imag
        fitted_tw = twiss(line)
        assert fitted_tw['f1001', 'ipa'] - base['f1001', 'ipa'] == pytest.approx(shift, abs=1e-8)
        assert fitted_tw['f1001', exit_name] == pytest.approx(base['f1001', exit_name], abs=1e-8)


@pytest.mark.parametrize('first, second', [('real', 'imag'), ('imag', 'real')])
def test_reinstall_preserves_fields_and_calibration(tmp_path, first, second):
    recipe = ip_recipe()['IP_F1001']
    entry = {part: ip_entry(recipe, 'ipa', part) for part in ('real', 'imag')}
    initial = {'ipa': xt.Marker(), entry['real']['exit']: xt.Marker()}
    for w in entry['real']['targets']:
        name = w['elements']
        if name.startswith('q'):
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
    left = next(t for t in entry['imag']['targets'] if t['elements'].startswith('scrabl.'))
    line[q['weight']['name']] = .009
    line['dk1sl_coupling_' + left['elements']] = .005
    path = tmp_path / 'prepared.json'
    line.to_json(path)
    line = xt.load(path, with_progress=False)
    knobs.install_ip_f1001_knobs(line, recipe, ip='ipa')
    assert (line[re], line[im], line[q['weight']['name']]) == (1e-4, 2e-4, .009)
    assert line['on_ip_f1001_corr'] == .25
    imag_q_weight = next(t['weight']['name'] for t in entry['imag']['targets'] if t['elements'] == q['elements'])
    assert line[q['elements']].k1s == pytest.approx(.002 + .25 * (.009 * line[re] + line[imag_q_weight] * line[im]) / .75)
    real_weight = next(w['weight']['name'] for w in entry['real']['targets'] if w['elements'] == left['elements'])
    expected = .003 + .005 + .25 * line[real_weight] * line[re] + .25 * line[left['weight']['name']] * line[im]
    assert line[left['elements']].ksl[1] == pytest.approx(expected)
    assert left['weight']['name'] not in ideal_knob_settings(line)


@pytest.mark.parametrize('bad_entry', ['missing_component', 'unknown_component', 'duplicate', 'selector'])
def test_invalid_component_or_target_fails_before_batch_installation(bad_entry):
    recipe = ip_recipe()['IP_F1001']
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
    recipe = ip_recipe()['IP_F1001']
    knob = ip_entry(recipe, 'ipa', 'real')
    line = xt.Line(elements={'ipa': xt.Marker(), knob['exit']: xt.Marker()})
    for target in knob['targets']:
        line.append(target['elements'], xt.Quadrupole(length=.75))
    knobs.install_ip_f1001_real_knob(line, recipe, ip='ipa')
    host = knob['targets'][0]['elements']
    line.ref[host].k1s = 0.
    with pytest.raises(ValueError, match='missing its expected skew trim'):
        knobs.install_ip_f1001_real_knob(line, recipe, ip='ipa')
