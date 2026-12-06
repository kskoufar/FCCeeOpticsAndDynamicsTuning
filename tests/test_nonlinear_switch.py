"""Nonlinear switching has the same physical effect before and after slicing."""

import numpy as np
import pytest
import xpart as xp
import xtrack as xt

import errors
from lattice_preparation import knobs


def test_reloaded_line_reuses_its_nonlinear_switch(tmp_path):
    line = xt.Line(elements={'s': xt.Sextupole(length=1., k2=.4)})
    # Error preparation can create the variable before the magnets are connected.
    line['on_nonlinear'] = 0.
    assert knobs.install_nonlinear_switch(line) == ['s']
    assert line['on_nonlinear'] == 0.
    line['on_nonlinear'] = .5
    path = tmp_path / 'prepared.json'
    line.to_json(path)
    reloaded = xt.load(path, with_progress=False)
    assert knobs.install_nonlinear_switch(reloaded) == ['s']
    assert reloaded['on_nonlinear'] == .5
    assert reloaded['s'].k2 == pytest.approx(.2)
    reloaded['on_nonlinear'] = .25
    assert reloaded['s'].k2 == pytest.approx(.1)


def test_partial_ramp_preserves_existing_connections_without_records():
    line = xt.Line(elements={name: xt.Sextupole(length=1., k2=.4) for name in ('a', 'b')})
    line['on_nonlinear'] = .25
    line.ref['a'].k2 *= line.ref['on_nonlinear']
    for _ in range(2):
        knobs.install_nonlinear_switch(line)
        assert line['on_nonlinear'] == .25
        assert line['a'].k2 == line['b'].k2 == pytest.approx(.1)


def test_late_nonlinear_master_preserves_independent_octupole_trim():
    line = xt.Line(elements={'q': xt.Quadrupole(length=2., knl=[0, 0, 0, .3])})
    line['family'] = .2
    line.ref['q'].k1 = line.ref['family']
    knobs.install_second_order_chrom_knobs(line, families=['family'], knobs=['custom_trim'])
    line['custom_trim'] = .02
    for _ in range(2):
        knobs.install_nonlinear_switch(line)
        for ramp in (1., .5, 0.):
            line['on_nonlinear'] = ramp
            assert line['q'].knl[3] == pytest.approx(.3 * ramp + .04)


@pytest.mark.parametrize('mode', ['scale', 'additive'])
def test_family_strength_and_recorded_octupole_on_import_and_reload(mode, tmp_path):
    env = xt.Environment()
    env['family'], env['sf'] = .2, 2.
    env.new('q', xt.Quadrupole, length=2., k1='family', knl=[0., 0., 0., .3])
    env.new('s', xt.Sextupole, k2='sf')
    line = env.new_line(components=['q', 's'])
    # Imported octupole expression, including a non-neutral setting but no project records.
    line['oct'], line['oct_gate'] = .04, .5
    line.ref['q'].knl[3] += 2. * line.ref['oct_gate'] * line.ref['oct']
    recipe = dict(NONLINEAR=dict(knobs=[dict(knob_name='ramp')]),
                  SECOND_ORDER_CHROMATICITY=dict(switch='oct_gate', knobs=[
                      dict(knob_name='oct', targets=[dict(elements_controlled_by='family')])]),
                  CHROMATICITY=dict(switch='chroma_gate', knobs=[dict(knob_name='chroma', targets=[dict(variables='sf')])]))
    knobs.install_lattice_knobs(line, recipe, chromaticity_type=mode)
    line['chroma'], line['chroma_gate'] = 1.5, .5
    records = line.metadata['correction_knobs']
    assert records['chromaticity']['role'] == 'family_strength'
    assert records['second_order_chrom']['role'] == 'independent_field'
    assert records['second_order_chrom']['field'] == 'knl[3]'
    path = tmp_path / 'registered.json'
    line.to_json(path)
    saved = xt.load(path, with_progress=False)
    knobs.install_nonlinear_switch(saved, recipe['NONLINEAR'])
    for ramp in (0., .5, 1.):
        saved['ramp'] = ramp
        sextupole = 2. * .5 * 1.5 if mode == 'scale' else 2. + .5 * 1.5
        assert saved['s'].k2 == pytest.approx(ramp * sextupole)
        assert saved['q'].knl[3] == pytest.approx(ramp * .3 + 2. * .5 * .04)


def test_independent_trim_only_exempts_its_registered_target():
    env = xt.Environment()
    env['family'] = .2
    env.new('q', xt.Quadrupole, length=2., k1='family', knl=[0., 0., 0., .3])
    env.new('other', xt.Quadrupole, length=1., knl=[0., 0., 0., 0.])
    line = env.new_line(components=['q', 'other'])
    knobs.install_second_order_chrom_knobs(line, families=['family'], knobs=['oct'])
    line.ref['other'].knl[3] = .1 * line.ref['oct']
    line['oct'] = .02
    # Earlier JSON carries the same target names without the new role and field labels.
    record = line.metadata['correction_knobs']['second_order_chrom']
    for key in ('field', 'role', 'per_length'):
        del record[key]
    knobs.install_nonlinear_switch(line)
    line['on_nonlinear'] = .5
    assert line['q'].knl[3] == pytest.approx(.5 * .3 + 2. * .02)
    assert line['other'].knl[3] == pytest.approx(.5 * .1 * .02)


@pytest.mark.parametrize('name', ['custom_trim', 'dko_arc_f'])
def test_switchless_octupole_is_independent_of_the_nonlinear_master(name, tmp_path):
    line = xt.Line(elements={'q': xt.Quadrupole(length=2., knl=[0, 0, 0, .3])})
    line['family'] = .2
    line.ref['q'].k1 = line.ref['family']
    # Older study recipes use this selector spelling.
    octupoles = dict(knobs=[
        dict(knob_name=name, targets=[dict(elements_controlled_by='family', field='knl[3]')])])
    master = dict(knobs=[dict(knob_name='ramp')])

    knobs.install_second_order_chrom_knobs(line, octupoles)
    line[name] = .02
    knobs.install_nonlinear_switch(line, master)
    line['ramp'] = .25
    path = tmp_path / 'switchless_octupole.json'
    line.to_json(path)
    line = xt.load(path, with_progress=False)
    # Running the nonlinear installer alone uses the saved independent trims.
    knobs.install_nonlinear_switch(line, master)
    knobs.install_second_order_chrom_knobs(line, octupoles)

    assert line.metadata['correction_knobs']['switches']['second_order_chrom'] is None
    assert 'on_arc_octupole_corr' not in line.vars
    assert line['q'].knl[3] == pytest.approx(.25 * .3 + 2. * .02)
    line['ramp'] = 0.
    assert line['q'].knl[3] == pytest.approx(.04)


def test_active_steering_kicks_do_not_become_design_multipoles():
    line = xt.Line(elements={
        'hcor_empty': xt.Multipole(knl=[0.]),
        'vcor_empty': xt.Multipole(ksl=[0.]),
        'hcor_design': xt.Multipole(knl=[0.]),
    })
    line['design'] = 0.
    line.ref['hcor_design'].knl[0] = line.ref['design']
    knobs.install_nonlinear_switch(line)
    knobs.install_orbit_knobs(line)
    line['orbit_corr_hcor_empty_x'] = line['orbit_corr_hcor_design_x'] = .02
    line['orbit_corr_vcor_empty_y'] = .03
    line['design'] = .12

    knobs.install_nonlinear_switch(line)
    assert 'nominal_field_hcor_empty_knl_0' not in line.vars
    assert 'nominal_field_vcor_empty_ksl_0' not in line.vars
    assert 'hcor_design' in line.metadata['nominal_fields']
    assert line['hcor_design'].knl[0] == pytest.approx(.1)
    line['design'] = .08
    assert line['hcor_design'].knl[0] == pytest.approx(.06)


def test_ambiguous_ramp_rejected_before_other_magnets_change():
    line = xt.Line(elements={name: xt.Sextupole(length=1., k2=.4) for name in ('a', 'b')})
    line['on_nonlinear'] = .5
    line.ref['b'].k2 *= line.ref['on_nonlinear'] ** 2
    with pytest.raises(ValueError, match='on_nonlinear.*b'):
        knobs.install_nonlinear_switch(line)
    assert line.ref['a'].k2._expr is None
    assert 'correction_knobs' not in line.metadata


def test_missing_nominal_record_does_not_overwrite_a_live_multipole_reference():
    line = xt.Line(elements={'m': xt.Multipole(knl=[0., 0., .3], main_order=2)})
    knobs.install_nonlinear_switch(line)
    line['on_nonlinear'] = .5
    line.metadata.clear()
    with pytest.raises(ValueError, match='nominal_field_m_knl_2'):
        knobs.install_nonlinear_switch(line)
    assert line['nominal_field_m_knl_2'] == .3
    assert line['m'].knl[2] == .15
    assert not line.metadata


@pytest.mark.parametrize('mode', ['thin', 'thick'])
def test_sliced_parent_fields_follow_the_switch_once(mode, tmp_path):
    line = xt.Line(elements={
        'q': xt.Quadrupole(length=1., k1=.2),
        's1': xt.Sextupole(length=1., k2=.3),
        's2': xt.Sextupole(length=1., k2=-.4),
        'o': xt.Octupole(length=1., k3=.5),
        'b': xt.Bend(length=1., k0=.01, angle=.01),
        'rb': xt.RBend(length_straight=1., angle=.01, k0=.01),
        'm': xt.Multipole(length=1., isthick=True, knl=[0., 0., .6], main_order=2),
    })
    names = list(line.element_names)
    line['excitation'] = 0.
    line.extend_knl_ksl(order=4)
    line.extend_knl_rel_ksl_rel(order=4)
    for name in names:
        line.ref[name].knl[4] = .001 * line.ref['excitation']
        line.ref[name].ksl[3] = -.002 * line.ref['excitation']
        line.ref[name].knl_rel[3] = .0001 * line.ref['excitation']
        line.ref[name].ksl_rel[4] = -.0002 * line.ref['excitation']
    # An inactive environment element must not gain controls.
    line.env.new('unused', xt.Sextupole, length=1., k2=.7)
    path = tmp_path / 'unsliced.json'
    line.to_json(path)
    nominal = xt.load(path, with_progress=False)
    plain = xt.load(path, with_progress=False)
    sliced = xt.load(path, with_progress=False)
    sliced.slice_thick_elements(slicing_strategies=[xt.Strategy(slicing=xt.Teapot(3, mode=mode))])
    path = tmp_path / 'sliced_input.json'
    sliced.to_json(path)
    sliced = xt.load(path, with_progress=False)
    models = []
    for label, model in [('plain', plain), ('sliced', sliced)]:
        controlled = knobs.install_nonlinear_switch(model)
        assert controlled == names
        assert model.metadata['correction_knobs']['nonlinear_magnets'] == names
        assert model['unused'].k2 == .7
        output = tmp_path / f'{label}_prepared.json'
        model.to_json(output)
        models.append(xt.load(output, with_progress=False))
    for excitation in (0., 1., 1.7):
        nominal['excitation'] = excitation
        reference = nominal.get_table(attr=True)
        for ramp in (0., .5, 1.):
            for model in models:
                model['excitation'] = excitation
                model['on_nonlinear'] = ramp
                table = model.get_table(attr=True)
                for name in names:
                    rows = table.rows[(table.env_name == name) | (table.parent_name == name)]
                    for order in (2, 3, 4):
                        for skew in ('', 's'):
                            column = f'k{order}{skew}l'
                            assert sum(rows[column]) == pytest.approx(
                                ramp * reference[column, name], abs=1e-15)
                assert sum(table.k1l) == pytest.approx(sum(reference.k1l))


@pytest.mark.parametrize('mode', ['thin', 'thick'])
@pytest.mark.parametrize('main_order', [1, 2, 3])
@pytest.mark.parametrize('skew', [False, True])
def test_sliced_errors_and_tracking_match_installation_before_slicing(
        mode, main_order, skew, tmp_path):
    magnet_type = (xt.Quadrupole, xt.Sextupole, xt.Octupole)[main_order - 1]
    line = xt.Line(elements={'m': magnet_type(length=1., main_is_skew=skew),
                             'd': xt.Drift(length=.4)})
    line.particle_ref = xp.Particles(p0c=45.6e9, mass0=xp.ELECTRON_MASS_EV, q0=1.)
    line['excitation'] = .3
    suffix = 's' if skew else ''
    setattr(line.ref['m'], f'k{main_order}{suffix}', line.ref['excitation'])
    path = tmp_path / 'input.json'
    line.to_json(path)
    rules = [dict(elements='m', error_type=f'k{order}{suffix}', reference=reference,
                  systematic=coefficient, random_sigma=.0001)
             for order, reference, coefficient in ((0, 'live', .001),
                                                   (main_order, 'live', .01),
                                                   (4, 'live', .002),
                                                   (4, 'initial', .003))]
    rules.append(dict(elements='m', error_type='k2s', error_category='absolute',
                      integrated=True, systematic=.0002, random_sigma=.0001))
    models = []
    samples = []
    for sliced_first in (False, True):
        model = xt.load(path, with_progress=False)
        if sliced_first:
            model.slice_thick_elements(slicing_strategies=[xt.Strategy(slicing=xt.Teapot(3, mode=mode))])
            model.to_json(tmp_path / 'sliced_input.json')
            model = xt.load(tmp_path / 'sliced_input.json', with_progress=False)
        sampled = errors.sample_field_errors(model, rules)
        samples.append(sampled)
        errors.install_magnet_field_errors(model, sampled)
        assert knobs.install_nonlinear_switch(model) == ['m']
        if not sliced_first:
            model.slice_thick_elements(slicing_strategies=[xt.Strategy(slicing=xt.Teapot(3, mode=mode))])
        output = tmp_path / f'prepared_{sliced_first}.json'
        model.to_json(output)
        models.append(xt.load(output, with_progress=False))
    assert samples[0] == samples[1]
    columns = [f'k{order}{s}l' for order in range(5) for s in ('', 's')]
    for excitation in (.3, .6):
        for ramp in (0., .5, 1.):
            for error_scale in (0., .4, 1.):
                for model in models:
                    model['excitation'] = excitation
                    model['on_nonlinear'] = ramp
                    model['on_error_field'] = error_scale
                expected, actual = [model.get_table(attr=True) for model in models]
                for column in columns:
                    np.testing.assert_allclose(actual[column], expected[column], rtol=2e-13, atol=1e-16)
            particles = models[0].build_particles(x=[.001, -.002], y=[-.001, .003])
            reference = particles.copy()
            models[0].track(reference)
            models[1].track(particles)
            for coordinate in ('x', 'px', 'y', 'py', 'zeta', 'delta'):
                np.testing.assert_allclose(getattr(particles, coordinate), getattr(reference, coordinate),
                                           rtol=2e-13, atol=1e-15)


@pytest.mark.parametrize('parent_active', [False, True])
def test_replicas_retain_the_existing_switch_behavior(parent_active):
    line = xt.Line(elements={'s': xt.Sextupole(length=1., k2=.3),
                             'copy': xt.Replica(parent_name='s')},
                   element_names=['s', 'copy'] if parent_active else ['copy'])
    assert knobs.install_nonlinear_switch(line) == (['s'] if parent_active else [])
    line['on_nonlinear'] = .5
    assert line['s'].k2 == pytest.approx(.15 if parent_active else .3)


@pytest.mark.parametrize('errors_first', [True, False])
@pytest.mark.parametrize('derived_multipole', [True, False])
def test_live_reference_and_fixed_harmonic_take_one_ramp(errors_first, derived_multipole, tmp_path):
    env = xt.Environment()
    env['sf'] = 2.
    env.new('source', xt.Sextupole, length=1., k2='sf')
    env.new('sibling', xt.Sextupole, length=1., k2='sf')
    env.new('q', xt.Quadrupole, length=1., k1='sf')
    env.new('m', xt.Multipole, knl=[0., 0., 0., 0.], main_order=2)
    # The dependent magnet comes first in the line.
    line = env.new_line(components=['m', 'sibling', 'q', 'source'])
    if derived_multipole:
        line.ref['m'].knl[2] = .04 + .1 * line.ref['source'].k2
    else:
        line.ref['m'].knl[2] = .24
    line.ref['m'].knl[3] = .04 + .1 * line.ref['source'].k2
    rules = [dict(elements='m', error_type=harmonic, reference='live', systematic=.1)
             for harmonic in ('k0s', 'k4s')]

    if not errors_first:
        knobs.install_nonlinear_switch(line)
    sampled = errors.sample_field_errors(line, rules)
    errors.install_magnet_field_errors(line, sampled)
    knobs.install_nonlinear_switch(line)
    line['on_error_field'] = 1.
    assert line.ref['sibling'].k2._expr == line.ref['source'].k2._expr
    path = tmp_path / 'magnet_fields.json'
    line.to_json(path)
    line = xt.load(path, with_progress=False)
    knobs.install_nonlinear_switch(line)
    for family in (2., 4.):
        line['sf'] = family
        for ramp in (0., .5, 1.):
            line['on_nonlinear'] = ramp
            assert line['q'].k1 == family
            assert line['source'].k2 == line['sibling'].k2 == family * ramp
            main = ((.04 + .1 * family) if derived_multipole else .24) * ramp
            assert line['m'].knl[2] == pytest.approx(main)
            assert line['m'].knl[3] == pytest.approx((.04 + .1 * family) * ramp)
            for order in (0, 4):
                assert line['m'].ksl[order] == pytest.approx(.1 * main)


def test_imported_family_error_follows_its_calibration_and_lower_order_background():
    env = xt.Environment()
    env['sf'] = 2.
    env.new('s', xt.Sextupole, k2='sf', knl=[0., 0., 0., 0.])
    line = env.new_line(components=['s'])
    line.ref['s'].knl[0] = .03 + .1 * line.ref['sf']
    line.ref['s'].knl[3] = .04 + .1 * line.ref['sf'] ** 2
    for _ in range(2):
        knobs.install_nonlinear_switch(line)
        for ramp in (0., .5, 1.):
            line['on_nonlinear'] = ramp
            assert line['s'].knl[0] == pytest.approx(.03 + .1 * line['s'].k2)
            assert line['s'].knl[3] == pytest.approx(.04 * ramp + .1 * line['s'].k2 ** 2)


def test_prepared_double_ramp_on_live_field_is_removed():
    line = xt.Line(elements={'s': xt.Sextupole(k2=2., knl=[0., 0., 0., 0.])})
    line['on_nonlinear'] = 1.
    line.ref['s'].k2 *= line.ref['on_nonlinear']
    line.ref['s'].knl[3] = (.04 + .1 * line.ref['s'].k2) * line.ref['on_nonlinear']
    for _ in range(2):
        knobs.install_nonlinear_switch(line)
        line['on_nonlinear'] = .5
        assert line['s'].knl[3] == pytest.approx(.12)


def test_combined_magnet_ramps_its_nonlinear_fields_only():
    line = xt.Line(elements={'m': xt.Magnet(length=1., k1=.3, k2=.4, k3s=.5, knl=[0., 0., 0., 0., .6])})
    assert knobs.install_nonlinear_switch(line) == ['m']
    line['on_nonlinear'] = .5
    magnet = line['m']
    assert (magnet.k1, magnet.k2, magnet.k3s, magnet.knl[4]) == pytest.approx((.3, .2, .25, .3))
