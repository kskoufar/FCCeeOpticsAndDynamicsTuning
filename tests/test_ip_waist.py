"""Independent horizontal and vertical waist knobs on the native 107 Z positron ring."""

from copy import deepcopy
from pathlib import Path

import numpy as np
import pytest
import xtrack as xt

from ip_knob_entries import entry as ip_entry, ips
from lattice_preparation import knobs, lattice_io
from optics_tuning.workflows.correction_workflow import ideal_knob_settings


MODEL = Path(__file__).resolve().parents[1] / 'model_definitions/LCC_107.0.3/z'


def native_line_and_recipe():
    lattice = MODEL / 'lattices/fccee_z.json'
    if not lattice.is_file():
        pytest.skip('The native LCC_107.0.3 Z lattice is not cached')
    line = xt.load(lattice, with_progress=False)['fccee_p_ring']
    recipe = lattice_io.read_yaml(MODEL / 'knobs/fccee_z_knobs.yaml')
    return line, recipe


def twiss(line):
    return line.twiss(method='4d', chrom=False)


def waist_beta(tw, ip, plane):
    return tw['bet' + plane, ip] / (1. + tw['alf' + plane, ip]**2)


def outside_insertion(tw, entry):
    """Select the ring outside the trim region, including the insertion crossing IPA."""
    start, end = tw['s', entry['entrance']], tw['s', entry['exit']]
    if start < end:
        return (tw.s <= start) | (tw.s >= end)
    return (tw.s >= end) & (tw.s <= start)


def test_nominal_waists_and_closure_at_all_four_ips():
    line, recipe = native_line_and_recipe()
    section = recipe['IP_WAIST']
    reference = twiss(line)
    assert set(ips(section)) == {'ipa', 'ipd', 'ipg', 'ipj'}
    knobs.install_lattice_knobs(line, {'IP_WAIST': section})
    switch = section['switch']
    assert line[switch] == 0.
    line[switch] = 1.
    for ip in ips(section):
        entry = ip_entry(section, ip, 'ax')
        ax, ay = entry['knob_name'], ip_entry(section, ip, 'ay')['knob_name']
        assert line[ax] == line[ay] == 0.
        outside = outside_insertion(reference, entry)
        for x, y in ((.001, 0.), (0., -.001), (-.001, .001)):
            line[ax], line[ay] = x, y
            tw = twiss(line)
            for plane, target in (('x', x), ('y', y)):
                assert tw['alf' + plane, ip] - reference['alf' + plane, ip] == pytest.approx(target, abs=3e-7)
                assert waist_beta(tw, ip, plane) / waist_beta(reference, ip, plane) == pytest.approx(1., abs=1e-5)
                beta_beat = tw['bet' + plane] / reference['bet' + plane] - 1.
                assert np.max(abs(beta_beat[outside])) < 1e-5
                exit_name = entry['exit']
                beta_ratio = tw['bet' + plane, exit_name] / reference['bet' + plane, exit_name]
                exit_alpha_error = tw['alf' + plane, exit_name] - reference['alf' + plane, exit_name] * beta_ratio
                assert abs(exit_alpha_error) < 1e-5
        line[ax], line[ay] = 0., 0.

    # All four IPs can be set together, including opposite signs in the two planes.
    for i, ip in enumerate(ips(section)):
        line[f'{ip}_ax_corr'] = (-1)**i * .001
        line[f'{ip}_ay_corr'] = (-1)**(i + 1) * .0007
    combined = twiss(line)
    for ip in ips(section):
        for plane in 'xy':
            change = combined['alf' + plane, ip] - reference['alf' + plane, ip]
            assert change == pytest.approx(line[f'{ip}_a{plane}_corr'], abs=1e-5)


def test_individual_waist_shift_match_and_reinstall(tmp_path, monkeypatch):
    line, recipe = native_line_and_recipe()
    section = recipe['IP_WAIST']
    ip = 'ipa'  # The segment crosses the tracking origin.
    entry = ip_entry(section, ip, 'ax')
    ax, ay = entry['knob_name'], ip_entry(section, ip, 'ay')['knob_name']
    switch = section['switch']
    # A prepared line can have earlier corrections and no waist knobs. A failed fit must leave it intact.
    knobs.install_ip_dy_knob(line, recipe['IP_DY'], ip=ip)
    original_metadata = deepcopy(line.metadata)
    original_controls = set(line.vars.keys())

    def fail(*args, **kwargs):
        raise RuntimeError('unreachable waist')

    with monkeypatch.context() as patch:
        patch.setattr(xt.Line, 'match', fail)
        with pytest.raises(RuntimeError, match='unreachable waist'):
            knobs.match_ip_ax_knob(line, recipe, ip=ip)
    assert line.metadata == original_metadata
    assert set(line.vars.keys()) == original_controls

    # Match from this seed directly, then keep the horizontal knob active while fitting vertical.
    line.ref['qd0al.3'].k1 += 3e-8
    knobs.match_ip_ax_knob(line, recipe, ip=ip)
    assert all(w['weight']['name'] + '_offset' not in line.vars for w in entry['targets'])
    assert ay not in line.vars and 'ipd_ax_corr' not in line.vars
    assert line[switch] == 0.
    line[switch] = 1.
    line[ax] = 2e-4
    before = twiss(line)
    assert abs(before['alfy', ip]) > 1e-5
    ax_weights = {w['weight']['name']: line[w['weight']['name']] for w in entry['targets']}
    knobs.match_ip_ay_knob(line, recipe, ip=ip)
    assert line[ay] == 0.
    assert (line[ax], line[switch]) == (2e-4, 1.)
    assert all(line[name] == value for name, value in ax_weights.items())
    assert twiss(line)['alfy', ip] == pytest.approx(before['alfy', ip], abs=1e-10)
    for command in (0., 2e-4, -2e-4):
        line[ay] = command
        measured = twiss(line)
        assert measured['alfy', ip] - before['alfy', ip] == pytest.approx(command, abs=1e-7)
        assert measured['alfx', ip] == pytest.approx(before['alfx', ip], abs=1e-7)
        for plane in 'xy':
            assert waist_beta(measured, ip, plane) == pytest.approx(waist_beta(before, ip, plane), rel=1e-5)

    # Refit an active horizontal command. Its reference includes the live vertical shift.
    line[ax] = 0.
    horizontal_reference = twiss(line)
    knobs.match_ip_ax_knob(line, recipe, ip=ip)
    assert line[ax] == 0.
    assert line[ay] == -2e-4 and line[switch] == 1.
    line[ax] = 1e-4
    operating = twiss(line)
    assert operating['alfx', ip] - horizontal_reference['alfx', ip] == pytest.approx(1e-4, abs=1e-7)
    assert operating['alfy', ip] == pytest.approx(horizontal_reference['alfy', ip], abs=1e-7)
    magnet_names = [w['elements'] for w in entry['targets']]
    strengths = [line[n].k1 for n in magnet_names]
    line.to_json(tmp_path / 'waists.json')
    line = xt.load(tmp_path / 'waists.json', with_progress=False)
    knobs.install_ip_ax_knob(line, section, ip=ip)
    knobs.install_ip_ay_knob(line, section, ip=ip)
    assert [line[n].k1 for n in magnet_names] == pytest.approx(strengths, abs=1e-15)
    ideal = ideal_knob_settings(line)
    assert all(ideal[n] == 0. for n in (ax, ay, switch))
    assert all(n not in ideal for n in ax_weights)
