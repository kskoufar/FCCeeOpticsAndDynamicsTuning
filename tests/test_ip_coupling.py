"""Local coupling commands, beam selection and closure of coupling bumps."""

import numpy as np
import pytest
import xtrack as xt

from lattice_preparation import knobs, lattice_io
from optics_tuning.workflows.correction_workflow import ideal_knob_settings
from ip_knob_entries import entry as ip_entry, ips, ip_recipe, native_line
from test_ip_f1001 import twiss


def commands(definitions, ip):
    return [ip_entry(definitions[group], ip, part)['knob_name']
            for group in ('IP_F1001', 'IP_F1010') for part in ('real', 'imag')]


def coupling_at(table, ip):
    return np.array([table[q, ip] for q in ('f1001.real', 'f1001.imag', 'f1010.real', 'f1010.imag')])


def integrated_skew_trims(line, names):
    trims = []
    for name in names:
        magnet = line.get(name)
        trims.append(magnet.k1s * magnet.length if isinstance(magnet, xt.Quadrupole) else magnet.ksl[1])
    return np.array(trims)


@pytest.mark.parametrize('mode', ['z', 't'])
@pytest.mark.parametrize('beam,charge', [('p', 1), ('e', -1)])
@pytest.mark.parametrize('ip,p_index,e_index', [
    ('ipa', 0, 0), ('ipd', 1, 3), ('ipg', 2, 2), ('ipj', 3, 1)])
def test_108_coupling_knobs_share_trims_and_switch_independently(mode, beam, charge, ip, p_index, e_index):
    definitions = lattice_io.read_yaml(lattice_io.local_definition_path('LCC_108.4.0', mode, 'knobs'))
    right = p_index if beam == 'p' else e_index
    left = (right - 1) % 4
    hosts = [f'{name}.{beam}' for name in (
        f'qf19l.{left}', f'qd16l.{left}', f'qd18l.{left}', f'scrabl.{4 * left}',
        f'qd0ar.{right}', f'qf17r.{right}', f'qf19r.{right}', f'scrabr.{4 * right}')]
    exit_name = f'bpm_qd10m.{2 * right}.{beam}'
    elements = {name: (xt.Sextupole if name.startswith('scrab') else xt.Quadrupole)(length=.5)
                for name in hosts}
    elements.update({ip: xt.Marker(), exit_name: xt.Marker()})
    line = xt.Line(elements=elements, particle_ref=xt.Particles(q0=charge))
    expected = {}
    for term, install, shifts in (
            ('f1001', knobs.install_ip_f1001_knobs, (3e-5, -2e-5)),
            ('f1010', knobs.install_ip_f1010_knobs, (-1e-5, 4e-5))):
        group = definitions['IP_' + term.upper()]
        section = {'knobs': group['knobs'][beam]}
        re_cmd, im_cmd = install(line, group, ip=ip)
        assert (re_cmd, im_cmd) == (f'{ip}_{term}_re_corr', f'{ip}_{term}_im_corr')
        assert line[f'on_ip_{term}_corr'] == line[re_cmd] == line[im_cmd] == 0.
        selected = [entry for entry in section['knobs'] if entry['match_at'] == ip]
        batch = {'IP_' + term.upper(): {**group, 'knobs': {beam: selected}}}
        assert knobs.install_knobs(line, batch)['ip_' + term] == [re_cmd, im_cmd]
        expected[term] = np.zeros(len(hosts))
        for component, shift in zip(('real', 'imag'), shifts):
            entry = ip_entry(section, ip, component)
            weights = {t['elements']: t['weight']['value'] for t in entry['targets']}
            assert entry['exit'] == exit_name and set(weights) == set(hosts)
            expected[term] += shift * np.array([weights[m] for m in hosts])
        line[re_cmd], line[im_cmd] = shifts

    np.testing.assert_array_equal(integrated_skew_trims(line, hosts), np.zeros(8))
    for diff_on, sum_on in ((1, 0), (0, 1), (1, 1), (0, 0)):
        line['on_ip_f1001_corr'], line['on_ip_f1010_corr'] = diff_on, sum_on
        trims = diff_on * expected['f1001'] + sum_on * expected['f1010']
        np.testing.assert_allclose(integrated_skew_trims(line, hosts), trims)


def test_nominal_signed_coupling_knobs_and_bump_closure_at_all_ips():
    line, definitions = native_line(), ip_recipe()
    reference = twiss(line)
    groups = {g: definitions[g] for g in ('IP_F1001', 'IP_F1010')}
    knobs.install_lattice_knobs(line, groups)
    singles = np.eye(4) * 1e-4
    mixed = np.array([2, -4, 3, -1]) * 1e-5
    switches = [g['switch'] for g in groups.values()]
    assert all(line[name] == 0. for name in switches)
    line.set(dict.fromkeys(switches, 1.))
    for ip in ips(groups['IP_F1001']):
        entry = ip_entry(groups['IP_F1001'], ip, 'real')
        names = commands(groups, ip)
        assert all(line[n] == 0. for n in names)
        hosts = [w['elements'] for w in entry['targets']]
        assert {e.split('.')[0] for e in hosts} == {
            'qf19l', 'qd16l', 'qd18l', 'scrabl', 'qd0ar', 'qf17r', 'qf19r', 'scrabr'}
        nominal_trims = integrated_skew_trims(line, hosts)
        # QD10M BPMs bound this insertion. IPA crosses the tracking origin.
        right = ('ipa', 'ipd', 'ipg', 'ipj').index(ip)
        start = reference['s', f'bpm_qd10m.{(2 * right - 1) % 8}.p']
        end = reference['s', entry['exit']]
        outside = ((reference.s <= start) | (reference.s >= end) if start < end
                   else (reference.s >= end) & (reference.s <= start))
        for target in np.vstack((singles, -singles)):
            line.set(dict(zip(names, target, strict=True)))
            measured = twiss(line)
            assert coupling_at(measured, ip) - coupling_at(reference, ip) == pytest.approx(target, abs=1e-7)
            for q in ('f1001', 'f1010'):
                assert max(abs((measured[q] - reference[q])[outside])) < 1e-7
            if np.count_nonzero(target) == 1:
                trims = integrated_skew_trims(line, hosts)
                assert max(abs(trims - nominal_trims)) < 8.4e-4  # Reviewed Z integrated trim bound [m^-1].
        line.set(dict.fromkeys(names, 0.))

    # Activate all four insertions at once with different signed settings.
    for i, ip in enumerate(ips(groups['IP_F1001'])):
        target = mixed * (-1)**i
        line.set(dict(zip(commands(groups, ip), target, strict=True)))
    measured = twiss(line)
    for ip in ips(groups['IP_F1001']):
        target = [line[n] for n in commands(groups, ip)]
        assert coupling_at(measured, ip) - coupling_at(reference, ip) == pytest.approx(target, abs=5e-7)


def test_seeded_individual_sum_knob_switch_and_reload(tmp_path):
    line, definitions = native_line(), ip_recipe()
    ip = 'ipa'
    line.ref['sf1a.0.p'].ksl[1] += 2e-8
    knobs.install_ip_f1001_real_knob(line, definitions['IP_F1001'], ip=ip)
    old = commands(definitions, ip)[0]
    line[old], line[definitions['IP_F1001']['switch']] = 2e-5, 1.
    before = twiss(line)
    baseline = coupling_at(before, ip)
    exit_name = ip_entry(definitions['IP_F1010'], ip, 'real')['exit']
    assert abs(baseline[2]) > 1e-7
    entry = ip_entry(definitions['IP_F1010'], ip, 'real')
    command = entry['knob_name']
    switch = definitions['IP_F1010']['switch'] = 'enable_sum_resonance'
    knobs.match_ip_f1010_real_knob(line, definitions, ip=ip)
    assert (line[command], line[switch]) == (0., 0.)
    assert 'on_' + command not in line.vars
    assert coupling_at(twiss(line), ip) == pytest.approx(baseline, abs=2e-9)
    assert (line[old], line[definitions['IP_F1001']['switch']]) == (2e-5, 1.)
    assert 'ipd_f1010_re_corr' not in line.vars
    line[switch] = 1.
    for target in (0., -1e-4, 1e-4):
        line[command] = target
        measured = twiss(line)
        expected = baseline.copy()
        expected[2] += target
        assert coupling_at(measured, ip) == pytest.approx(expected, abs=5e-8)
        assert coupling_at(measured, exit_name) == pytest.approx(coupling_at(before, exit_name), abs=5e-8)

    path = tmp_path / 'coupled.json'
    line.to_json(path)
    line = xt.load(path, with_progress=False)
    knobs.install_ip_f1010_real_knob(line, definitions['IP_F1010'], ip=ip)
    assert coupling_at(twiss(line), ip) == pytest.approx(expected, abs=5e-8)
    ideal = ideal_knob_settings(line)
    assert ideal[switch] == 0.
    line[switch] = 0.
    assert coupling_at(twiss(line), ip) == pytest.approx(baseline, abs=2e-9)


def test_individually_calibrated_coupling_knobs_with_mixed_commands():
    line, definitions = native_line(), ip_recipe()
    ip = 'ipg'
    line.ref['sf1a.0.p'].ksl[1] += 2e-8
    reference = twiss(line)
    exit_name = ip_entry(definitions['IP_F1010'], ip, 'real')['exit']
    names = commands(definitions, ip)
    knobs.match_ip_f1001_real_knob(line, definitions, ip=ip)
    knobs.match_ip_f1001_imag_knob(line, definitions, ip=ip)
    knobs.match_ip_f1010_real_knob(line, definitions, ip=ip)
    knobs.match_ip_f1010_imag_knob(line, definitions, ip=ip)
    switches = [definitions[g]['switch'] for g in ('IP_F1001', 'IP_F1010')]
    assert all(line[n] == 0. for n in names + switches)
    assert coupling_at(twiss(line), ip) == pytest.approx(coupling_at(reference, ip), abs=2e-9)
    line.set(dict.fromkeys(switches, 1.))
    for target in (np.zeros(4), np.array([-5, 3, 1, -2]) * 1e-5):
        line.set(dict(zip(names, target, strict=True)))
        measured = twiss(line)
        assert coupling_at(measured, ip) - coupling_at(reference, ip) == pytest.approx(target, abs=5e-8)
        # Simultaneous Z commands leave a measurable residual at the exit.
        assert coupling_at(measured, exit_name) == pytest.approx(coupling_at(reference, exit_name), abs=1e-7)


def test_joint_dispersion_and_f1001_match_preserves_active_f1010_knob():
    line, definitions = native_line(), ip_recipe()
    ip = 'ipd'
    definitions['IP_DY']['switch'] = 'enable_ipd_dispersion'
    line.ref['sf1a.0.p'].ksl[1] += 2e-8
    knobs.install_ip_f1010_imag_knob(line, definitions['IP_F1010'], ip=ip)
    sum_knob = ip_entry(definitions['IP_F1010'], ip, 'imag')['knob_name']
    line[definitions['IP_F1010']['switch']], line[sum_knob] = 1., 2e-5
    reference = twiss(line)
    knobs.match_ip_knobs(line, definitions, ip=ip, amplitude=1e-5)
    assert (line[definitions['IP_F1010']['switch']], line[sum_knob]) == (1., 2e-5)
    joint = [ip_entry(definitions[g], ip)['knob_name'] for g in ('IP_DY', 'IP_DPY')] + commands(definitions, ip)[:2]
    assert 'on_' + ip + '_joint_corr' not in line.vars
    switches = [definitions[g]['switch'] for g in ('IP_DY', 'IP_DPY', 'IP_F1001')]
    assert all(line[name] == 0. for name in switches)
    assert coupling_at(twiss(line), ip) == pytest.approx(coupling_at(reference, ip), abs=2e-9)
    assert 'ip_corr' not in line.vars
    line.set(dict.fromkeys(switches, 1.))
    targets = (5e-6, -10e-6, 5e-6, -15e-6)
    line.set(dict(zip(joint, targets, strict=True)))
    measured = twiss(line)
    for q, target in zip(('dy', 'dpy', 'f1001.real', 'f1001.imag'), targets, strict=True):
        assert measured[q, ip] - reference[q, ip] == pytest.approx(target, abs=1e-8)
    assert measured['f1010', ip] == pytest.approx(reference['f1010', ip], abs=1e-8)
    for q in ('dy', 'dpy'):
        end = ip_entry(definitions['IP_DY'], ip)['exit']
        assert measured[q, end] == pytest.approx(reference[q, end], abs=1e-8)
    for q in ('f1001', 'f1010'):
        end = ip_entry(definitions['IP_F1001'], ip, 'real')['exit']
        assert measured[q, end] == pytest.approx(reference[q, end], abs=1e-8)

    # Refit one coupling command while the other three joint commands remain in use.
    line[joint[2]] = 0.
    operating = twiss(line)
    knobs.match_ip_f1001_real_knob(line, definitions, ip=ip, amplitude=2e-5)
    assert line[joint[2]] == 0.
    assert line[definitions['IP_F1001']['switch']] == 1.
    line[joint[2]] = -2e-5
    after = twiss(line)
    assert after['f1001.real', ip] - operating['f1001.real', ip] == pytest.approx(-2e-5, abs=1e-8)
    # The individual coupling fit holds the other RDT components at the IP and exit.
    for q in ('f1001.imag', 'f1010'):
        assert after[q, ip] == pytest.approx(operating[q, ip], abs=1e-8)
    for q in ('f1001', 'f1010'):
        assert after[q, end] == pytest.approx(operating[q, end], abs=1e-8)
