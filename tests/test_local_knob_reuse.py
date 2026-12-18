"""Complete a partial local-trim installation without altering live settings."""

from copy import deepcopy

import pytest
import xtrack as xt

from lattice_preparation import knobs


def test_orbit_kick_uses_the_lattice_prototype_for_each_corrector():
    env = xt.Environment()
    env.new('corrector_h', xt.Multipole)
    env.new('corrector_v', xt.Multipole)
    env.new('steer_a', 'corrector_h')
    env.new('vertical_family', 'corrector_v')
    env.new('steer_b', 'vertical_family')
    line = env.new_line(components=['steer_a', 'steer_a', 'steer_b'])
    recipe = dict(knobs=[dict(knob_name='kick_<element>', targets=[dict(elements='steer_*')])])
    knobs.install_orbit_knobs(line, recipe)
    line['kick_steer_a'], line['kick_steer_b'] = 2e-5, 3e-5
    assert (line['steer_a'].knl[0], line['steer_a'].ksl[0]) == (-2e-5, 0.)
    assert (line['steer_b'].knl[0], line['steer_b'].ksl[0]) == (0., 3e-5)


def test_orbit_plane_fallback_requires_an_untyped_corrector():
    env = xt.Environment()
    env.new('corrector_h', xt.Multipole)
    env.new('steer', 'corrector_h')
    env.new('hcor_untyped', xt.Multipole)
    line = env.new_line(components=['steer', 'hcor_untyped'])
    with pytest.raises(ValueError, match='steer: lattice plane is x, field .* requests y'):
        knobs.install_orbit_knobs(line, dict(knobs=[dict(knob_name='kick', targets=[dict(elements='steer', field='ksl[0]')])]))
    entry = dict(knob_name='kick', targets=[dict(elements='hcor_untyped')])
    with pytest.raises(ValueError, match='hcor_untyped.*field'):
        knobs.install_orbit_knobs(line, dict(knobs=[entry]))
    assert 'kick' not in line.vars
    entry['targets'][0]['field'] = 'ksl[0]'
    knobs.install_orbit_knobs(line, dict(knobs=[entry]))
    line['kick'] = 3e-5
    assert line['hcor_untyped'].ksl[0] == 3e-5


def test_added_corrector_reuses_the_family_plane_after_reload(tmp_path):
    env = xt.Environment()
    env.new('corrector_h', xt.Multipole)
    env.new('steer_q1', 'corrector_h')
    for name in ('q1', 'q2'):
        env.new(name, xt.Quadrupole, length=.5)
    line = env.new_line(components=['steer_q1', 'q1', 'q2'])
    recipe = dict(knobs=[dict(knob_name='kick_<element>', targets=[dict(elements='steer_*')])])
    knobs.install_orbit_knobs(line, recipe, at_all_quads=True)
    line['kick_steer_q2'] = 4e-5
    path = tmp_path / 'orbit.json'
    line.to_json(path)
    saved = xt.load(path, with_progress=False)
    knobs.install_orbit_knobs(saved, recipe)
    assert saved['steer_q2'].knl[0] == -4e-5


def test_extend_orbit_to_all_quads_after_json_reload(tmp_path):
    env = xt.Environment()
    env.new('q', xt.Quadrupole, length=.5)
    env.new('hcor_q', xt.Multipole, knl=[0.])
    line = env.new_line(components=['hcor_q', 'q'])
    horizontal, = knobs.install_orbit_knobs(line)
    line[horizontal] = 2e-5
    line['on_orbit_corr'] = .25
    orbit = line.metadata['correction_knobs']['orbit']
    orbit['x']['monitors'] = ['bpm']
    path = tmp_path / 'orbit.json'
    line.to_json(path)
    line = xt.load(path, with_progress=False)
    before = repr(line.ref['hcor_q'].knl[0].xdeps.expr)
    knobs.install_orbit_knobs(line, at_all_quads=True, check_only=True)
    assert 'vcor_q' not in line.element_dict
    assert 'orbit_corr_vcor_q_y' not in line.vars

    for _ in range(2):
        names = knobs.install_orbit_knobs(line, at_all_quads=True)
        assert names == [horizontal, 'orbit_corr_vcor_q_y']
        assert line['on_orbit_corr'] == .25
        assert line[horizontal] == 2e-5
        assert repr(line.ref['hcor_q'].knl[0].xdeps.expr) == before
        assert line['hcor_q'].knl[0] == pytest.approx(-5e-6)
        state = line.metadata['correction_knobs']
        assert state['orbit']['x']['monitors'] == ['bpm']
        assert state['added_correctors'] == ['vcor_q']
    assert line[names[1]] == 0.
    line[names[1]] = 3e-5
    assert line['vcor_q'].ksl[0] == pytest.approx(7.5e-6)


def test_orbit_variable_collision_precedes_placements():
    line = xt.Line(elements={'q': xt.Quadrupole(length=1.)})
    line['orbit_corr_vcor_q_y'] = 8.
    with pytest.raises(ValueError, match='orbit_corr_vcor_q_y'):
        knobs.install_orbit_knobs(line, at_all_quads=True)
    assert not {'hcor_q', 'vcor_q'}.intersection(line.element_dict)
    assert list(line.element_names) == ['q']
    assert 'on_orbit_corr' not in line.vars
    assert line.metadata == {}


def test_horizontal_orbit_sign_checked_even_when_record_exists():
    line = xt.Line(elements={'hcor_q': xt.Multipole(knl=[0.])})
    knob, = knobs.install_orbit_knobs(line)
    line[knob] = 4.e-5
    line.ref['hcor_q'].knl[0] = line.ref['on_orbit_corr'] * line.ref[knob]
    with pytest.raises(ValueError, match='orbit_corr_hcor_q_x'):
        knobs.install_orbit_knobs(line)
    assert line['hcor_q'].knl[0] == 4.e-5


@pytest.mark.parametrize('with_record', [True, False])
def test_extend_optics_preserves_existing_trim_and_switch(with_record):
    line = xt.Line(elements={'q1': xt.Quadrupole(k1=.4), 'q2': xt.Quadrupole(k1=-.25)})
    line['on_optics_corr'] = .25
    line['dk1_corr_optics_q1'] = .12
    line.ref['q1'].k1 += line.ref['on_optics_corr'] * line.ref['dk1_corr_optics_q1']
    if with_record:
        line.metadata['correction_knobs'] = {'optics': {
            'knobs': ['dk1_corr_optics_q1'], 'quadrupoles': ['q1'], 'units': 'm^-2'}}
    saved = deepcopy(line.metadata)
    knobs.install_optics_knobs(line, check_only=True)
    assert line.metadata == saved
    assert 'dk1_corr_optics_q2' not in line.vars
    for _ in range(2):
        knobs.install_optics_knobs(line)
        assert line['on_optics_corr'] == .25
        assert line['dk1_corr_optics_q2'] == 0.
        assert line['q1'].k1 == pytest.approx(.43)
        assert line['q2'].k1 == -.25
    line['dk1_corr_optics_q2'] = .08
    assert line['q2'].k1 == pytest.approx(-.23)


@pytest.mark.parametrize('through_family', [False, True])
def test_legacy_optics_prefix_reported_before_installing_any_knobs(through_family):
    line = xt.Line(elements={'q': xt.Quadrupole(), 'old': xt.Quadrupole()})
    line['on_optics_corr'] = .3
    line['dk1_corr_optimics_old'] = .2
    trim = line.ref['on_optics_corr'] * line.ref['dk1_corr_optimics_old']
    if through_family:
        line['old_family'] = trim
        trim = line.ref['old_family']
    line.ref['old'].k1 = trim
    with pytest.raises(ValueError, match='dk1_corr_optimics_old'):
        knobs.install_optics_knobs(line)
    assert 'dk1_corr_optics_q' not in line.vars
    assert line['old'].k1 == pytest.approx(.06)


def test_coupling_detects_legacy_shared_trim_without_records():
    line = xt.Line(elements={'s1': xt.Sextupole(), 's2': xt.Sextupole()})
    line['on_coupling_corr'] = .5
    line['dk1sl_coupling_s1'] = .1
    for name in line.element_names:
        line.ref[name].ksl[1] += line.ref['on_coupling_corr'] * line.ref['dk1sl_coupling_s1']
    with pytest.raises(ValueError, match='dk1sl_coupling_s1'):
        knobs.install_coupling_knobs(line)
    assert 'dk1sl_coupling_s2' not in line.vars
    assert line['s2'].ksl[1] == pytest.approx(.05)


def test_recognize_single_magnet_legacy_coupling_and_complete_missing():
    line = xt.Line(elements={'s1': xt.Sextupole(length=.35), 's2': xt.Sextupole(length=.4)})
    switch, knob = 'on_coupling_corr', 'dk1sl_coupling_s1'
    line[switch], line[knob] = .25, .02
    length = line['s1'].length
    line.ref['s1'].ksl[1] += line.ref[switch] * line.ref[knob] * length / length
    line.metadata['correction_knobs'] = {'coupling': {
        'knobs': [knob], 'magnet_groups': [['s1']], 'units': 'm^-1'}}
    before = repr(line.ref['s1'].ksl[1].xdeps.expr)
    assert knobs.install_coupling_knobs(line) == [knob, 'dk1sl_coupling_s2']
    assert repr(line.ref['s1'].ksl[1].xdeps.expr) == before
    assert line['s1'].ksl[1] == pytest.approx(.005)
    assert line['dk1sl_coupling_s2'] == 0.


def test_repeated_placements_get_one_orbit_trim():
    line = xt.Line(elements={'hcor_q': xt.Multipole(knl=[0.])}, element_names=['hcor_q'] * 2)
    knob, = knobs.install_orbit_knobs(line)
    line[knob] = 4e-5
    knobs.install_orbit_knobs(line)
    assert line['hcor_q'].knl[0] == -4e-5


def test_named_switchless_trims_drive_only_their_selected_elements_after_reload(tmp_path):
    line = xt.Line(elements={
        'q': xt.Quadrupole(k1=.3), 'unused': xt.Quadrupole(k1=.4),
        's': xt.Sextupole(k2=.2), 'corrector': xt.Multipole(knl=[0.], ksl=[0.])})
    optics = dict(knobs=[dict(knob_name='q_trim', targets=[dict(elements='q')])])
    coupling = dict(knobs=[dict(knob_name='s_skew', targets=[dict(elements='s', field='ksl[1]')])])
    orbit = dict(knobs=[dict(knob_name='kick_x', targets=[dict(elements='corrector', field='knl[0]')]),
                                        dict(knob_name='kick_y', targets=[dict(elements='corrector', field='ksl[0]')])])
    knobs.install_optics_knobs(line, optics)
    knobs.install_coupling_knobs(line, coupling)
    knobs.install_orbit_knobs(line, orbit)
    assert all(name not in line.vars for name in ('on_orbit_corr', 'on_optics_corr', 'on_coupling_corr'))
    line['q_trim'], line['s_skew'], line['kick_x'], line['kick_y'] = .03, .01, 1e-4, 2e-4
    path = tmp_path / 'switchless.json'
    line.to_json(path)
    line = xt.load(path, with_progress=False)
    knobs.install_optics_knobs(line, optics)
    knobs.install_coupling_knobs(line, coupling)
    knobs.install_orbit_knobs(line, orbit)
    assert line['q'].k1 == pytest.approx(.33)
    assert line['unused'].k1 == .4
    assert line['s'].k2 == .2
    assert line['s'].ksl[1] == .01
    assert line['corrector'].knl[0] == -1e-4
    assert line['corrector'].ksl[0] == 2e-4


def test_two_local_magnets_can_share_one_command():
    line = xt.Line(elements={'q1': xt.Quadrupole(), 'q2': xt.Quadrupole()})
    definition = dict(knobs=[dict(knob_name='q_trim', targets=[dict(element_type='Quadrupole')])])
    assert knobs.install_optics_knobs(line, definition) == ['q_trim']
    line['q_trim'] = .02
    assert line['q1'].k1 == line['q2'].k1 == .02
    knobs.install_optics_knobs(line, definition)


def test_orbit_signs_and_live_weight_for_shared_horizontal_kick():
    line = xt.Line(elements={'h1': xt.Multipole(), 'h2': xt.Multipole(), 'v': xt.Multipole()})
    definition = dict(knobs=[dict(knob_name='steer', targets=[
        dict(elements={'h1': 1, 'h2': -1}, field='knl[0]', weight=dict(name='ratio', value=2.))])])
    knobs.install_orbit_knobs(line, definition)
    line['steer'] = 1.e-4
    line['ratio'] = .5
    knobs.install_orbit_knobs(line, definition)
    assert line['h1'].knl[0] == -5.e-5
    assert line['h2'].knl[0] == 5.e-5
    assert line['v'].ksl[0] == 0.


def test_recover_only_the_requested_field_in_knob_and_lattice_order(tmp_path):
    line = xt.Line(elements={name: xt.Multipole() for name in ('a', 'b', 'c')})
    recipe = dict(knobs=[
        dict(knob_name='first', targets=[dict(elements='c', field='knl[0]')]),
        dict(knob_name='shared', targets=[dict(elements={'b': 1, 'a': -1}, field='knl[0]')])])
    knobs.install_orbit_knobs(line, recipe)
    # The same knob also drives a vertical field, outside the horizontal orbit group.
    line.ref['c'].ksl[0] += line.ref['shared']
    path = tmp_path / 'orbit.json'
    line.to_json(path)
    restored = xt.load(path, with_progress=False)
    record = restored.metadata['correction_knobs']['orbit']['x']
    assert record['knobs'] == ['first', 'shared']
    assert knobs.knob_magnet_groups(restored, record) == [['c'], ['a', 'b']]
    assert 'correctors' not in record and 'element_groups' not in record
    assert restored.metadata == line.metadata
