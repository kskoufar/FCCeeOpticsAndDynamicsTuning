"""Recover the clean reference when the zero IP target needs a nonzero skew trim."""

import pytest
import xtrack as xt

from optics_tuning.workflows.correction_workflow import ideal_knob_settings, prepare_reference


def test_reference_disables_the_seed_correction_and_preserves_its_calibration(monkeypatch):
    line = xt.Line(elements={'sext': xt.Sextupole(length=.6)})
    line.set(dict(ip_corr=.75, ipa_f1001_re_corr=40e-6, zero_trim=3e-5, f1001_weight=.4,
                  on_error_bpm=.8, on_nonlinear=1.))
    line.ref['sext'].ksl[1] = line.ref['ip_corr'] * (
        line.ref['zero_trim'] + line.ref['f1001_weight'] * line.ref['ipa_f1001_re_corr'])
    line.metadata['correction_knobs'] = {
        'switches': {'ip_setpoints': 'ip_corr'},
        'ip_f1001': {'knobs': {'ipa_f1001_re_corr': {'ip': 'ipa'}}},
    }
    operating_strength = line['sext'].ksl[1]
    assert operating_strength == pytest.approx(.75 * (3e-5 + .4 * 40e-6))

    # The performance scan saves and restores every control returned by ideal_knob_settings.
    ideal = ideal_knob_settings(line)
    saved = {name: line[name] for name in ideal}
    line.set(ideal)
    assert line['sext'].ksl[1] == 0.
    line.set(saved)
    assert line['ip_corr'] == .75 and line['ipa_f1001_re_corr'] == 40e-6
    assert line['sext'].ksl[1] == operating_strength

    # The reference uses the clean optics, then restores the study's BPM setting.
    monkeypatch.setattr(line, 'twiss', lambda **kwargs: line['sext'].ksl[1])
    assert prepare_reference(line) == 0.
    assert line['ip_corr'] == 0. and line['on_error_bpm'] == .8
    assert line['zero_trim'] == 3e-5 and line['f1001_weight'] == .4


@pytest.mark.parametrize('group, command', [
    ('ip_vertical_dispersion', 'ipa_dy_corr'),
    ('ip_vertical_dispersion_slope', 'ipa_dpy_corr'),
    ('ip_f1001', 'ipa_f1001_re_corr'),
    ('ip_f1010', 'ipa_f1010_im_corr'),
    ('ip_waist', 'ipa_ax_corr'),
])
def test_reference_disables_the_individual_ip_knob_offset(group, command, monkeypatch):
    line = xt.Line(elements={'sext': xt.Sextupole(length=.6)})
    switch = 'on_' + command
    line.set({command: 4e-5, switch: .5, 'offset': 3e-5, 'weight': .4,
              'on_error_bpm': 1., 'on_nonlinear': 1.})
    line.ref['sext'].ksl[1] = line.ref[switch] * (line.ref['offset'] + line.ref['weight'] * line.ref[command])
    line.metadata['correction_knobs'] = {
        'switches': {command: switch}, group: {'knobs': {command: {'ip': 'ipa'}}},
    }
    ideal = ideal_knob_settings(line)
    assert ideal[command] == ideal[switch] == 0.
    assert 'offset' not in ideal and 'weight' not in ideal
    assert line['sext'].ksl[1] > 0.

    monkeypatch.setattr(line, 'twiss', lambda **kwargs: line['sext'].ksl[1])
    assert prepare_reference(line) == 0.
    assert line[command] == line[switch] == 0.
    assert line['offset'] == 3e-5 and line['weight'] == .4
