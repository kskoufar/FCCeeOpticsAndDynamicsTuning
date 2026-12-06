"""A repeated request preserves saved family controls and completes missing connections."""

from copy import deepcopy

import pytest
import xtrack as xt

from lattice_preparation import knobs


@pytest.fixture
def line(temp_context_default_func):
    env = xt.Environment()
    env['kf'], env['kd'] = .4, -.2
    env.new('q1', xt.Quadrupole, length=2., k1='kf')
    env.new('q2', xt.Quadrupole, length=3., k1='kf')
    env.new('q3', xt.Quadrupole, length=4., k1='kd')
    return env.new_line(components=['q1', 'q2', 'q3'])


@pytest.mark.parametrize('suffix,install,group', [
    ('tune', knobs.install_tune_knobs, 'tunes'),
    ('chromaticity', knobs.install_chromaticity_knobs, 'chromaticity'),
])
@pytest.mark.parametrize('mode', ['additive', 'scale'])
def test_saved_trim_extension_and_repeat(line, suffix, install, group, mode, tmp_path):
    first, second = f'kf_{suffix}_corr', f'kd_{suffix}_corr'
    switch = f'on_{suffix}_corr'
    install(line, families=['kf'], type=mode)
    line[first] = .6
    line[switch] = .3
    old_field = line['q1'].k1
    path = tmp_path / 'partial.json'
    line.to_json(path)
    line = xt.load(path, with_progress=False)

    install(line, families=['kd'], type=mode, check_only=True)
    assert second not in line.vars
    install(line, families=['kd'], type=mode)
    assert install(line, families=['kf', 'kd'], type=mode) == [first, second]
    assert line['q1'].k1 == pytest.approx(old_field)
    assert line['q3'].k1 == pytest.approx(-.06 if mode == 'scale' else -.2)
    assert line[first] == .6
    assert line[second] == (1. if mode == 'scale' else 0.)
    assert line.metadata['correction_knobs'][group]['knobs'] == [first, second]
    assert line[switch] == .3


def test_confirm_modes_and_legacy_additive_from_actual_family_expression(line):
    knobs.install_tune_knobs(line, families=['kf'])
    saved = line.metadata['correction_knobs']['tunes']
    del saved['type']
    saved['source_note'] = 'upstream'
    knobs.install_tune_knobs(line, families=['kf'])
    assert line.metadata['correction_knobs']['tunes']['source_note'] == 'upstream'
    del line.metadata['correction_knobs']['tunes']
    line['kf_tune_corr'] = .1
    knobs.install_tune_knobs(line, families=['kf'])
    assert line['q1'].k1 == .5

    del line.metadata['correction_knobs']['tunes']
    with pytest.raises(ValueError, match='additive.*requested mode is scale'):
        knobs.install_tune_knobs(line, families=['kd', 'kf'], type='scale')
    assert 'kd_tune_corr' not in line.vars


def test_scale_incompatible_with_additive_and_bare_name(line):
    knobs.install_tune_knobs(line, families=['kf'], type='scale')
    del line.metadata['correction_knobs']['tunes']
    with pytest.raises(ValueError, match='scale.*requested mode is additive'):
        knobs.install_tune_knobs(line, families=['kd', 'kf'])
    assert line['on_tune_corr'] == 1.
    assert 'kd_tune_corr' not in line.vars
    line['kd_tune_corr'] = 0.
    with pytest.raises(ValueError, match='kd_tune_corr'):
        knobs.install_tune_knobs(line, families=['kd'])


def test_external_additive_trim_with_zero_base(line):
    line['on_tune_corr'], line['kf_tune_corr'] = .5, .02
    line.ref['kf'] = line.ref['on_tune_corr'] * line.ref['kf_tune_corr']
    knobs.install_tune_knobs(line, families=['kf'])
    assert line['q1'].k1 == .01
    assert line.metadata['correction_knobs']['tunes']['type'] == 'additive'


@pytest.mark.parametrize('install,suffix', [(knobs.install_tune_knobs, 'tune'),
                                            (knobs.install_chromaticity_knobs, 'chromaticity')])
def test_prepared_family_with_old_name_cannot_receive_a_second_trim(line, install, suffix):
    old = f'dkf_{suffix}'
    line[old] = .02
    line.ref['kf'] += line.ref[old]
    with pytest.raises(ValueError, match=f'{old}.*source lattice'):
        install(line, families=['kd', 'kf'])
    assert f'kd_{suffix}_corr' not in line.vars
    assert f'kf_{suffix}_corr' not in line.vars
    assert line['q1'].k1 == pytest.approx(.42)


def test_switch_driven_by_its_family_is_rejected_before_creating_knobs(line):
    line.ref['on_tune_corr'] = line.ref['kf']
    with pytest.raises(ValueError, match='on_tune_corr must be independent of kf'):
        knobs.install_tune_knobs(line, families=['kd', 'kf'])
    assert 'kd_tune_corr' not in line.vars and 'kf_tune_corr' not in line.vars


def test_second_order_reuses_only_connected_magnets(line, tmp_path):
    setup = dict(families=['kf', 'kd'], knobs=['oct_f', 'oct_d'], switch='oct_switch')
    line['oct_switch'], line['oct_f'] = .25, .02
    line.ref['q1'].knl[3] += line.ref['oct_switch'] * line.ref['oct_f'] * 2.
    path = tmp_path / 'one_quad.json'
    line.to_json(path)
    line = xt.load(path, with_progress=False)
    knobs.install_second_order_chrom_knobs(line, **setup, check_only=True)
    assert line['q2'].knl[3] == 0.
    assert 'oct_d' not in line.vars
    knobs.install_second_order_chrom_knobs(line, **setup)
    registered = deepcopy(line.metadata['correction_knobs'])
    knobs.install_second_order_chrom_knobs(line, **setup)
    assert line.metadata['correction_knobs'] == registered
    assert line['oct_f'] == .02
    assert line['oct_d'] == 0.
    assert line['q1'].knl[3] == pytest.approx(.01)
    assert line['q2'].knl[3] == pytest.approx(.015)
    line['oct_switch'] = 1.
    assert line['q1'].knl[3] == pytest.approx(.04)
    assert line['q2'].knl[3] == pytest.approx(.06)


def test_second_order_rejects_wrong_saved_wiring_before_installing_missing_family(line):
    knobs.install_second_order_chrom_knobs(line, families=['kf'], knobs=['oct_f'])
    switch = 'on_arc_octupole_corr'
    line[switch] = .5
    line['oct_f'] = .02
    line.ref['q2'].knl[3] = -3. * line.ref[switch] * line.ref['oct_f']
    with pytest.raises(ValueError, match='oct_f'):
        knobs.install_second_order_chrom_knobs(line, families=['kd', 'kf'], knobs=['oct_d', 'oct_f'])
    assert 'oct_d' not in line.vars
    assert line[switch] == .5
    assert line['q2'].knl[3] == pytest.approx(-.03)


def test_second_order_reports_an_element_name_collision_before_creating_controls(line):
    with pytest.raises(ValueError, match='q2 is a lattice element'):
        knobs.install_second_order_chrom_knobs(line, families=['kf', 'kd'], knobs=['oct_f', 'q2'])
    assert 'on_arc_octupole_corr' not in line.vars
    assert 'oct_f' not in line.vars


def test_shared_weighted_second_order_is_independent_of_the_nonlinear_master(line):
    definition = dict(switch='gate', knobs=[dict(knob_name='common_oct', targets=[
        dict(elements_controlled_by=['kf', 'kd'], weight=dict(name='oct_weight', value=2.))])])
    knobs.install_second_order_chrom_knobs(line, definition)
    line['common_oct'], line['gate'] = .01, .5
    knobs.install_nonlinear_switch(line)
    line['on_nonlinear'] = 0.
    line['oct_weight'] = 3.
    knobs.install_second_order_chrom_knobs(line, definition)
    for host in ['q1', 'q2', 'q3']:
        assert line[host].knl[3] == pytest.approx(.015 * line[host].length)


@pytest.mark.parametrize('source_knobs_present', [False, True])
def test_nominal_sextupole_match_uses_the_source_selection(model_input, source_knobs_present):
    line = xt.load(model_input, with_progress=False)['fccee_p_ring']
    # This DS sextupole shares ksf1 with sf1a.0, but is outside the nominal match.
    line.env.new('sf1br.0', xt.Sextupole, length=.3, k2='ksf1')
    line = line.env.new_line(components=[*line.element_names, 'sf1br.0'])
    patterns = {'sf.k2n.chroma.knob': 'sf[12]a.*', 'sd.k2n.chroma.knob': 'sd[12]a.*'}
    if source_knobs_present:
        for knob in patterns:
            line[knob] = .01
            prefix = knob[:2]
            for name in (f'{prefix}1a.0', f'{prefix}2a.0'):
                line.ref[name].k2 += line.ref[knob]
    knobs.install_matching_knobs(line, ['kqf2', 'kqd1'], patterns, check_only=True)
    knobs.install_nonlinear_switch(line)
    knobs.install_matching_knobs(line, ['kqf2', 'kqd1'], patterns)
    assert line['sf.k2n.chroma.knob'] == (.01 if source_knobs_present else 0.)
    line['sf.k2n.chroma.knob'] = .03
    assert line['sf1a.0'].k2 == pytest.approx(.33)
    assert line['sf2a.0'].k2 == pytest.approx(.23)
    assert line['sf1br.0'].k2 == pytest.approx(.30)
    assert line['sd1a.0'].k2 == pytest.approx(-.29 if source_knobs_present else -.30)
    line['on_nonlinear'] = 0.
    assert line['sf1a.0'].k2 == 0.

    # A saved knob connected to one extra DS sextupole would change the reference match.
    line.ref['sf1br.0'].k2 += line.ref['sf.k2n.chroma.knob']
    with pytest.raises(ValueError, match='sf1br.0 outside its matching selection'):
        knobs.install_matching_knobs(line, ['kqf2', 'kqd1'], patterns, check_only=True)
