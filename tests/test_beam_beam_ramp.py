"""Run the beam–beam ramp cell with real Xfields lenses on a small ring."""

from copy import deepcopy

import numpy as np
import pytest
import xfields as xf
import xpart as xp
import xtrack as xt

from lattice_preparation import beam_beam, machine_parameters
from constructor_cells import run_cells, settings_namespace


@pytest.mark.parametrize('length_factor', [1., 1.2])
@pytest.mark.parametrize(('betx_ipd', 'expected_length', 'expected_spread'), [
    (.09, .0149632368478, .0020740980368),   # Four identical IPs reproduce the original equilibrium.
    (.045, .0156365495811, .0021674278846),  # Squeeze only IPD.
])
def test_longitudinal_equilibrium_at_20_mrad_full_crossing_angle(length_factor, betx_ipd,
                                                                expected_length, expected_spread):
    ips = ['ipa', 'ipd', 'ipg', 'ipj']
    twiss = xt.TwissTable(data=dict(name=np.array(ips), betx=np.array([.09, betx_ipd, .09, .09]),
                                    bety=np.full(4, .0008), qs=.03, line_length=90658., slip_factor=1.5e-5),
                          col_names=['name', 'betx', 'bety'])
    beam = dict(energy=45.6e9, bunch_population=2e11, beamstrahlung_factor=length_factor,
                longitudinal_damping_time=1400., emittance_x=7e-10, emittance_y=1e-12, momentum_compaction=1.5e-5,
                circumference=twiss.line_length, qs=twiss.qs, energy_spread_sr=.0004)

    result = beam_beam.compute_longitudinal_sigmas(twiss, beam, dict(half_xing_angle=-.010), ips)
    # Reference values come from a scalar equilibrium solve summing i_0(2) and i_0(3) over the four IPs.
    for side in ('w', 's'):
        assert result[f'bunch_length_{side}_bs'] == pytest.approx(expected_length * length_factor, rel=1e-9)
        assert result[f'energy_spread_{side}_bs'] == pytest.approx(expected_spread * length_factor, rel=1e-9)
        assert result[f'bunch_length_{side}_sr'] == pytest.approx(.0028857337662, rel=1e-9)
        assert result[f'energy_spread_{side}_sr'] == pytest.approx(.0004, rel=1e-9)


@pytest.mark.parametrize('strength', [0., .55, 1.])
def test_ramp_matches_cern_generator_at_effective_population(strength):
    population = 2e11
    gen = machine_parameters.machine_and_beam_parameters_generator()
    gen.beamstrahlung_model = 'nohg_nocw'
    gen.bunch_length_factor = 1.2
    gen.energy, gen.energy_loss_per_turn, gen.voltage = 45.6, .035, 150e6
    gen.momentum_compaction, gen.rf_frequency = 4.15e-5, 400e6
    gen.bunch_intensity, gen._emittance_x, gen.xy_emittance_ratio = strength * population, 1.2e-9, 500.
    gen.beta_x, gen.hourglass_factor = .09, 1.
    gen.adjust_hourglass_to_beta_y(.0008)

    ips = ['ipa', 'ipd', 'ipg', 'ipj']
    twiss = xt.TwissTable(data=dict(name=np.array(ips), betx=np.full(4, gen.beta_x),
                                    bety=np.full(4, gen.beta_y()), qs=gen.q_s(),
                                    line_length=gen.circumference, slip_factor=gen.eta()),
                          col_names=['name', 'betx', 'bety'])
    # Supply identical longitudinal beta, damping time and natural spread to both calculations.
    beam = dict(energy=gen.energy*1e9, bunch_population=population,
                beamstrahlung_factor=gen.bunch_length_factor, longitudinal_damping_time=gen.tau_z(),
                emittance_x=gen.emittance_x(), emittance_y=gen.emittance_y(),
                momentum_compaction=gen.eta(), circumference=gen.circumference,
                qs=gen.q_s(), energy_spread_sr=gen.sigma_delta_sr())
    collision = dict(half_xing_angle=gen.crossing_angle/2)
    result = beam_beam.compute_longitudinal_sigmas(twiss, beam, collision, ips, strength)
    if strength:
        assert gen.sigma_z()/gen.bunch_length_factor > gen.sigma_z_sr()
    else:
        assert gen.sigma_z() == gen.sigma_z_sr() * gen.bunch_length_factor
    for side in ('w', 's'):
        assert result[f'bunch_length_{side}_bs'] == pytest.approx(gen.sigma_z(), rel=1e-12)
        assert result[f'energy_spread_{side}_bs'] == pytest.approx(gen.sigma_delta(), rel=1e-12)
    beam['bunch_length'] = gen.sigma_z()
    paired = beam_beam._paired_longitudinal_sigmas([twiss, twiss], [beam, beam], collision, ips, strength)
    assert paired == pytest.approx(result, rel=1e-10)
    assert beam['bunch_population'] == population
    if strength:
        # Exchanging the beam labels exchanges the solutions at the same strength.
        weaker = dict(beam, bunch_population=0.)
        pair = beam_beam._paired_longitudinal_sigmas([twiss, twiss], [beam, weaker], collision, ips, strength)
        swapped = beam_beam._paired_longitudinal_sigmas([twiss, twiss], [weaker, beam], collision, ips, strength)
        assert pair['bunch_length_w_bs'] == pytest.approx(beam['beamstrahlung_factor']*gen.sigma_z_sr())
        assert pair['bunch_length_s_bs'] > pair['bunch_length_w_bs']
        assert pair['bunch_length_s_bs'] == pytest.approx(swapped['bunch_length_w_bs'])


@pytest.fixture
def prepared_ring(temp_context_default_func):
    ns = settings_namespace()
    line = xt.Line(elements={
        'origin': xt.Marker(), 'ip': xt.Marker(),
        'rf800': xt.Cavity(frequency=800e6, voltage=0.),
        'rf400': xt.Cavity(frequency=400e6, voltage=0.),
        'arc': xt.LineSegmentMap(length=100., qx=.15, qy=.16, betx=2., bety=3.,
                                 longitudinal_mode='linear_fixed_qs', qs=.02, bets=1.)},
        element_names=['origin', 'rf800', 'arc', 'rf400', 'rf800', 'origin', 'ip'])
    line.particle_ref = xp.Particles(p0c=45.6e9, mass0=xp.ELECTRON_MASS_EV, q0=1.)
    beam = dict(rf_cavities=['rf400'], energy=45.6e9, normalized_emittance_x=2e-5, normalized_emittance_y=1e-7,
                bunch_length=.015, bunch_population=1e6, momentum_compaction=1e-5,
                circumference=100., qs=.02, energy_spread_sr=.0004,
                longitudinal_damping_time=400., beamstrahlung_factor=1.3,
                beta_star_ips=['ip'], betastar_x=2., betastar_y=3.)
    ns['beam_beam_settings'].update(ips=['ip'], num_slices=5)
    beam_beam.install_beam_beam_elements(line, beam, ns['beam_beam_settings'], ip_list=['ip'])
    ns.update(line=line, matched_beam_parameters=beam, machine_parameters=beam)
    return ns


@pytest.mark.parametrize('plane', [np.pi/2, np.pi/4])
def test_ramp_rejects_nonhorizontal_crossing(prepared_ring, plane):
    ns = prepared_ring
    ns['beam_beam_settings']['xing_plane'] = plane
    with pytest.raises(ValueError, match='require horizontal crossing'):
        run_cells(ns, 16)
    assert ns['line']['beambeam_ip'].scale_strength == 0.


@pytest.mark.parametrize('paired', [False, True])
@pytest.mark.parametrize('hold', [2, 20])
def test_fixed_betas_wait_for_opposing_bunch_length_to_settle(prepared_ring, monkeypatch, paired, hold):
    ns = prepared_ring
    line = ns['line']
    beam = ns['matched_beam_parameters']
    length = beam['bunch_length']
    # Every individual change is below 1%. A five-update window reveals the oscillation.
    # The paired solver also evaluates the physical equations once after the hold.
    factors = iter([1., 1., 1.006, 1., 1.006, 1., 1., 1., 1., 1.] + [1.] * (hold + int(paired)))
    def oscillating_lengths(*args):
        return dict(bunch_length_w_bs=length, bunch_length_s_bs=1.1 * length * next(factors),
                    energy_spread_w_bs=.001, energy_spread_s_bs=.001)

    twiss = line.twiss(method='6d')
    monkeypatch.setattr(beam_beam, '_forward_twiss', lambda ring: twiss)
    check = beam_beam._ramp_convergence(.01, 5, 10, 0)
    if paired:
        opposing_beam_line = line.copy()
        opposing_beam_line.particle_ref.q0 = -1.
        monkeypatch.setattr(beam_beam, '_paired_longitudinal_sigmas', oscillating_lengths)
        solve = beam_beam._ramp_pair
        rings, bunches = [line, opposing_beam_line], [beam.copy(), beam.copy()]
    else:
        monkeypatch.setattr(beam_beam, 'compute_longitudinal_sigmas', oscillating_lengths)
        solve = beam_beam._ramp_one_strength
        rings, bunches = line, beam.copy()
    options = dict(verify=False) if paired else {}
    rows, _, _ = solve(rings, bunches, ns['beam_beam_settings'], ['ip'], .3, check, **options)
    assert {row['iteration'] for row in rows} == {10}
    assert all(row['beta_beating'] == 0. and 0. < row['window_change'] < .01 for row in rows)
    check.start_hold(hold)
    rows, _, _ = solve(rings, bunches, ns['beam_beam_settings'], ['ip'], .3, check)
    assert {row['iteration'] for row in rows} == {10 + hold}
    if paired:
        assert all(row['hold_change'] <= .01 for row in rows)
        assert bunches[1]['bunch_length'] == pytest.approx(1.1 * length)
    else:
        assert all(row['hold_change'] == 0. for row in rows)
    assert next(factors, None) is None


def test_anderson_updates_both_lengths_together(prepared_ring):
    line = prepared_ring['line']
    beam = prepared_ring['matched_beam_parameters']
    mixer = beam_beam._anderson_mixing([line, line.copy()], [beam, beam], ['ip'])
    initial = mixer.state.copy()
    equilibrium = initial.copy()
    equilibrium[-2:] *= [1.1, .9]
    # Each ordinary update would reverse and double the error. Two mixed steps solve it.
    for _ in range(2):
        mixer.step(equilibrium - 2 * (mixer.state - equilibrium))
    np.testing.assert_allclose(mixer.state, equilibrium, rtol=1e-12, atol=1e-24)


@pytest.mark.parametrize('hold', [0, 3])
def test_stalled_mixing_cannot_pass_as_equilibrium(prepared_ring, monkeypatch, capsys, hold):
    ns = prepared_ring
    positron = ns['line']
    electron = positron.copy()
    electron.particle_ref.q0 = -1.
    rings = [positron, electron]
    nominal = [beam_beam._lens_settings(line, ['ip']) for line in rings]
    beam = ns['matched_beam_parameters']
    twiss = positron.twiss(method='6d')
    monkeypatch.setattr(beam_beam, '_forward_twiss', lambda ring: twiss)
    monkeypatch.setattr(beam_beam._anderson_mixing, 'step', lambda self, target: self.state)

    # Hold the trial optics fixed while the electron equilibrium length differs by 10%.
    length = beam['bunch_length']
    monkeypatch.setattr(beam_beam, '_paired_longitudinal_sigmas', lambda *args: dict(
        bunch_length_w_bs=length, bunch_length_s_bs=1.1 * length,
        energy_spread_w_bs=.001, energy_spread_s_bs=.001))
    _, result = beam_beam.ramp_lenses(
        positron, beam, ns['beam_beam_settings'], opposing_beam_line=electron, opposing_beam_parameters=beam,
        beam_beam_strengths=[1.], strength_resolution=1., confirmation_updates=hold)
    assert 'Unmixed beam-beam residual' in capsys.readouterr().out
    assert result['beam_beam_strength'] == 0. and not result['target_reached']
    assert result['beam_parameters'] == result['opposing_beam_parameters'] == beam
    for line, original in zip(rings, nominal):
        np.testing.assert_equal(beam_beam._lens_settings(line, ['ip']), original)


def test_slow_beta_drift_at_one_ip_accumulates_over_the_window():
    check = beam_beam._ramp_convergence(.01, 5, 20, 0)
    betas = np.ones((2, 4, 2))  # Two beams, four IPs, two planes.
    lengths = [.004, .005]
    for iteration in range(1, 6):
        previous = betas.copy()
        betas[1, 2, 1] *= 1.003
        assert not check.settled(iteration, previous, betas, lengths, lengths)
    assert check.beta_change == pytest.approx(.003)
    assert check.window_change == pytest.approx(.015)


@pytest.mark.parametrize('quantity', ['beta', 'bunch_length'])
def test_slow_drift_after_a_quiet_window_rejects_the_strength(quantity):
    check = beam_beam._ramp_convergence(.01, 5, 20, 50)
    betas = np.ones((2, 4, 2))
    lengths = np.ones(2)
    for iteration in range(1, 16):
        previous_betas, previous_lengths = betas.copy(), lengths.copy()
        if iteration > 5:
            if quantity == 'beta':
                betas[1, 2, 1] *= 1.001
            else:
                lengths[0] *= 1.001
        if iteration == 15:
            with pytest.raises(beam_beam._ramp_step_error, match='at fixed strength'):
                check.settled(iteration, previous_betas, betas, previous_lengths, lengths)
        else:
            assert not check.settled(iteration, previous_betas, betas, previous_lengths, lengths)
    assert check.window_change < .01


def test_cell_16_selects_ramp_for_current_mode_and_loaded_lines(monkeypatch):
    ns = settings_namespace()
    ns.update(line=object(), matched_beam_parameters={}, opposing_beam_line=object(),
              opposing_beam_parameters={})
    requested = []

    def record_ramp(line, parameters, collisions, *, beam_beam_strengths, **options):
        """Collect the requested fractions across interactive runs of cell 16."""
        requested.append(beam_beam_strengths)
        return None, dict(beam_parameters=parameters)

    monkeypatch.setattr(beam_beam, 'ramp_lenses', record_ramp)
    run_cells(ns, 16)
    ns['mode'] = 't'
    run_cells(ns, 16)
    ns.update(mode='z', opposing_beam_line=None, opposing_beam_parameters=None)
    run_cells(ns, 16)
    ns.update(opposing_beam_line=object(), opposing_beam_parameters={}, beam_beam_strengths=[.25, 1.])
    run_cells(ns, 16)
    assert requested == [[.5, 1.], [1.], [1.], [.25, 1.]]


def test_opposing_beam_limits_the_ramp_and_lenses_use_its_bunch_sizes(prepared_ring, monkeypatch):
    ns = prepared_ring
    tracked = ns['line']
    opposing_beam_line = tracked.copy()
    opposing_beam_line.particle_ref.q0 = -1.
    other = dict(ns['matched_beam_parameters'], bunch_population=2e6,
                 normalized_emittance_x=3e-5, bunch_length=.02)
    ns.update(opposing_beam_line=opposing_beam_line, opposing_beam_parameters=other, beam_beam_strengths=[.25, .251],
              tw_matched=tracked.twiss(method='6d'), opposing_beam_tw_matched=opposing_beam_line.twiss(method='6d'))
    run_cells(ns, 15)
    for ring, strong, charge in [(tracked, other, -1), (opposing_beam_line, ns['matched_beam_parameters'], 1)]:
        assert ring.element_names.count('beambeam_ip') == 1
        lens = ring['beambeam_ip']
        assert lens.other_beam_q0 == charge and lens.scale_strength == 0.
        assert sum(lens.slices_other_beam_num_particles) == pytest.approx(strong['bunch_population'])
    original = list(opposing_beam_line.element_names)
    opposing_beam_twiss = opposing_beam_line.twiss
    def limit(**kwargs):
        if opposing_beam_line['beambeam_ip'].scale_strength > .25:
            raise ValueError('other beam optics unstable')
        return opposing_beam_twiss(**kwargs)
    monkeypatch.setattr(opposing_beam_line, 'twiss', limit)
    matched = deepcopy(ns['matched_beam_parameters'])
    opposing_matched = deepcopy(other)
    run_cells(ns, 16)
    result = ns['ramp_result']
    assert result['beam_beam_strength'] == .25 and not result['target_reached']
    assert set(ns['beta_history'].beam) == {'e', 'p'}
    assert list(opposing_beam_line.element_names) == original
    assert ns['matched_beam_parameters'] == matched
    assert other == opposing_matched
    assert ns['machine_parameters'] == result['beam_parameters']
    opposing_beam_final_parameters = ns['opposing_beam_final_parameters']
    assert opposing_beam_final_parameters == result['opposing_beam_parameters']
    assert opposing_beam_final_parameters['bunch_length'] == result['longitudinal_sigmas']['bunch_length_s_bs']
    assert ns['machine_parameters']['bunch_length'] == result['longitudinal_sigmas']['bunch_length_w_bs']
    assert opposing_beam_final_parameters['bunch_population'] == other['bunch_population']
    for ring, side, source in [(tracked, 's', other), (opposing_beam_line, 'w', ns['matched_beam_parameters'])]:
        lens = ring['beambeam_ip']
        assert lens.scale_strength == .25
        assert sum(lens.slices_other_beam_num_particles) == pytest.approx(source['bunch_population'])
        slicer = xf.TempSlicer(n_slices=5, sigma_z=result['longitudinal_sigmas'][f'bunch_length_{side}_bs'],
                               mode='unicharge')
        np.testing.assert_allclose(lens.slices_other_beam_zeta_center, slicer.bin_centers, atol=1e-15)


def test_paired_ramp_exchanges_incoming_covariances(prepared_ring, monkeypatch):
    ns = prepared_ring
    positron = ns['line']
    electron = positron.copy()
    electron.particle_ref.q0 = -1.
    positron_beam = ns['matched_beam_parameters']
    electron_beam = dict(positron_beam, normalized_emittance_x=3.e-5, bunch_population=2.e6)
    rings = (positron, electron)
    # Couple both rings so the cross-plane covariances also test the frame change.
    for ring, skew in zip(rings, (.003, -.004)):
        ring.insert('test_skew', xt.Multipole(ksl=[0., skew]), at=0.)
    ns.update(opposing_beam_line=electron, opposing_beam_parameters=electron_beam, tw_matched=positron.twiss(method='6d'),
              opposing_beam_tw_matched=electron.twiss(method='6d'))
    run_cells(ns, 15)

    for ring in rings:
        ring.cycle(ring.element_names.index('rf800'))

    incoming = []
    forward = beam_beam._forward_twiss
    def observe(ring):
        tw = forward(ring)
        beam = positron_beam if ring is positron else electron_beam
        cov = tw.get_beam_covariance(nemitt_x=beam['normalized_emittance_x'],
                                     nemitt_y=beam['normalized_emittance_y'])
        assert not np.isclose(cov['Sigma34', 'beambeam_ip'], cov['Sigma34', 'ip'], atol=1e-20)
        incoming.append(cov['Sigma', 'beambeam_ip'][:4, :4])
        return tw

    # The final unmixed update must use the entrances from the preceding pair of Twiss tables.
    monkeypatch.setattr(beam_beam, '_forward_twiss', observe)
    history, result = beam_beam.ramp_lenses(
        positron, positron_beam, ns['beam_beam_settings'], ip_list=['ip'], beam_beam_strengths=[.25],
        opposing_beam_line=electron, opposing_beam_parameters=electron_beam, beta_beating_tolerance=1.,
        max_iterations=1, convergence_window=1, confirmation_updates=0)
    assert result['target_reached'] and set(history.iteration) == {1}
    reverse = np.diag([-1., 1., 1., -1.])
    assert len(incoming) == 6  # Initial, mixed, then unmixed optics for both beams.
    for ring, opposing_beam_cov in zip(rings, reversed(incoming[2:4])):
        expected = reverse @ opposing_beam_cov @ reverse.T
        for i, j in zip(*np.triu_indices(4)):
            slices = getattr(ring['beambeam_ip'], f'slices_other_beam_Sigma_{i+1}{j+1}')
            np.testing.assert_allclose(slices, expected[i, j], rtol=1e-9, atol=1e-22)


def test_tune_shift_uses_the_xfields_crossing_plane_angle(prepared_ring):
    ns = prepared_ring
    line = ns['line']
    beam = dict(ns['matched_beam_parameters'], bunch_length_bs=.015, energy_spread_bs=.001)
    twiss = line.twiss(method='6d')

    def tune_shifts(plane_angle, half_angle):
        settings = dict(xing_plane=plane_angle, half_xing_angle=half_angle)
        return beam_beam.compute_beam_beam_tune_shift(twiss, beam, settings, 'ip', line.particle_ref)

    xi_x, xi_y = tune_shifts(0., 0.)
    beta_gamma = float(line.particle_ref.beta0[0] * line.particle_ref.gamma0[0])
    sigma_x = np.sqrt(twiss['betx', 'ip'] * beam['normalized_emittance_x'] / beta_gamma)
    sigma_y = np.sqrt(twiss['bety', 'ip'] * beam['normalized_emittance_y'] / beta_gamma)
    half_angle = .015
    crossing_offset = beam['bunch_length_bs'] * np.tan(half_angle)
    projected_x = np.hypot(sigma_x, crossing_offset)
    projected_y = np.hypot(sigma_y, crossing_offset)
    for horizontal in (0., np.pi):
        size_ratio = (sigma_x + sigma_y) / (projected_x + sigma_y)
        np.testing.assert_allclose(tune_shifts(horizontal, half_angle),
                                   size_ratio * np.array([xi_x * sigma_x / projected_x, xi_y]), rtol=1e-10, atol=0.)
    for vertical in (np.pi / 2, -np.pi / 2):
        size_ratio = (sigma_x + sigma_y) / (sigma_x + projected_y)
        np.testing.assert_allclose(tune_shifts(vertical, half_angle),
                                   size_ratio * np.array([xi_x, xi_y * sigma_y / projected_y]), rtol=1e-10, atol=0.)
    with pytest.raises(ValueError, match='xing_plane=1 rad'):
        tune_shifts(1., half_angle)


def test_round_beam_tune_shift_at_head_on_and_crossing_angles(prepared_ring):
    line = prepared_ring['line']
    twiss = line.twiss(method='6d')
    beam = dict(prepared_ring['matched_beam_parameters'], bunch_length_bs=.015, energy_spread_bs=.001)
    particle = line.particle_ref
    betx, bety = twiss['betx', 'ip'], twiss['bety', 'ip']
    sigma = 25e-6
    beta_gamma = float(particle.beta0[0] * particle.gamma0[0])
    beam['normalized_emittance_x'] = beta_gamma * sigma**2 / betx
    round_emittance_y = beta_gamma * sigma**2 / bety

    factor = beam['bunch_population'] * particle.get_classical_particle_radius0() / (
        4 * np.pi * float(particle.gamma0[0]) * sigma**2)
    head_on = factor * np.array([betx, bety])
    half_angle = np.arctan(sigma / beam['bunch_length_bs'])  # Piwinski angle = 1.
    r = np.sqrt(2.)  # At this angle the projected size is r times the head-on size.
    reduction_parallel = 2. / (r * (1. + r))
    reduction_perpendicular = 2. / (1. + r)
    cases = [(0., 0., head_on),
             (0., half_angle, head_on * [reduction_parallel, reduction_perpendicular]),
             (np.pi / 2, half_angle, head_on * [reduction_perpendicular, reduction_parallel])]
    for plane, angle, expected in cases:
        settings = dict(xing_plane=plane, half_xing_angle=angle)
        for scale in (1., 1. - 1e-8, 1. + 1e-8):
            beam['normalized_emittance_y'] = round_emittance_y * scale
            shifts = beam_beam.compute_beam_beam_tune_shift(twiss, beam, settings, 'ip', particle)
            np.testing.assert_allclose(shifts, expected, rtol=2e-8, atol=0.)


def test_reverse_twiss_fallback_completes_ramp_and_restores_origin(prepared_ring, monkeypatch, capsys):
    ns = prepared_ring
    ns['beam_beam_strengths'] = np.linspace(.3, 1., 8)
    line = ns['line']
    original_names = list(line.element_names)
    original_twiss = line.twiss
    matched = deepcopy(ns['matched_beam_parameters'])
    lens = line['beambeam_ip']

    def twiss(**options):
        assert list(line.element_names[:2]) == ['rf800', 'arc']
        if options.get('reverse'):
            assert 'steps_R_matrix' not in options
            raise ValueError('test reverse Twiss failure')
        assert options['steps_R_matrix'] == pytest.approx(
            dict(dx=22.5e-9, dy=22.5e-9, dpx=2.25e-9, dpy=2.25e-9, dzeta=225e-9, ddelta=2.25e-8),
            rel=1e-12, abs=0.)
        return original_twiss(**options)

    monkeypatch.setattr(line, 'twiss', twiss)
    run_cells(ns, 16)
    table = ns['beta_history']
    strengths = np.arange(3, 11) / 10
    np.testing.assert_allclose(table['beam_beam_strength'], np.repeat(strengths, 2))
    assert list(table['plane']) == ['x', 'y'] * len(strengths)
    assert table['beta_beating'].max() <= .01
    assert table['window_change'].max() <= .01
    assert table['iteration'].min() >= 5
    assert lens.scale_strength == ns['beam_beam_settings']['strength'] == 1.
    assert list(line.element_names) == original_names
    assert 'Using the tracked beam optics' in capsys.readouterr().out
    dynamic = ns['ramp_result']
    assert dynamic['target_reached']
    assert dynamic['beam_beam_strength'] == 1.
    assert ns['matched_beam_parameters'] == matched
    final = dynamic['beam_parameters']
    assert 'opposing_beam_parameters' not in dynamic
    assert final == ns['machine_parameters']
    assert final['beta_star_ips'] == ['ip']
    assert final['bunch_length'] > 0 and final['energy_spread'] > 0
    assert np.isfinite(final['beambeam_tuneshift_y'])
    slicer = xf.TempSlicer(n_slices=ns['beam_beam_settings']['num_slices'], mode=ns['beam_beam_settings']['binning_mode'],
                           sigma_z=dynamic['longitudinal_sigmas']['bunch_length_s_bs'])
    np.testing.assert_allclose(lens.slices_other_beam_zeta_center, slicer.bin_centers, atol=1e-15)
    np.testing.assert_allclose(lens.slices_other_beam_zeta_bin_width_beamstrahlung,
                               slicer.bin_widths_beamstrahlung)
    np.testing.assert_allclose(lens.slices_other_beam_zeta_bin_width_star_beamstrahlung,
                               slicer.bin_widths_beamstrahlung / lens.cos_phi)
    reloaded = xf.BeamBeamBiGaussian3D.from_dict(lens.to_dict())
    np.testing.assert_array_equal(reloaded.slices_other_beam_zeta_bin_width_star_beamstrahlung,
                                  lens.slices_other_beam_zeta_bin_width_star_beamstrahlung)


def test_slice_centres_match_xfields_at_an_oblique_crossing(temp_context_default_func):
    settings = dict(phi=.015, alpha=.72, other_beam_q0=-1, slices_other_beam_num_particles=[1., 1.],
                    slices_other_beam_x_center=[1e-4, -2e-4], slices_other_beam_y_center=[2e-5, -1e-5],
                    slices_other_beam_px_center=[2e-5, -1e-5], slices_other_beam_py_center=[-1e-5, 1e-5],
                    slices_other_beam_Sigma_11=1e-6, slices_other_beam_Sigma_12=0.,
                    slices_other_beam_Sigma_22=1e-8, slices_other_beam_Sigma_33=1e-8,
                    slices_other_beam_Sigma_34=0., slices_other_beam_Sigma_44=1e-9)
    lens = xf.BeamBeamBiGaussian3D(slices_other_beam_zeta_center=[.01, -.01], **settings)
    new_centres = np.array([.02, -.02])
    expected = xf.BeamBeamBiGaussian3D(slices_other_beam_zeta_center=new_centres, **settings)
    beam_beam._set_slice_centres(lens, new_centres)
    for axis in ('x', 'px', 'y', 'py', 'zeta', 'pzeta'):
        field = f'slices_other_beam_{axis}_center_star'
        np.testing.assert_allclose(getattr(lens, field), getattr(expected, field), rtol=1e-13, atol=1e-17)


def test_full_strength_can_succeed_after_intermediate_steps(prepared_ring, monkeypatch):
    ns = prepared_ring
    line = ns['line']
    original_twiss = line.twiss
    lens = line['beambeam_ip']
    ns['beam_beam_strengths'] = [1.]
    trials = []

    def twiss(**options):
        strength = lens.scale_strength
        if not options.get('reverse') and (not trials or strength != trials[-1]):
            trials.append(strength)
            if strength == 1. and .75 not in trials:
                raise ValueError('One-turn matrix is unstable.')
        return original_twiss(**options)

    monkeypatch.setattr(line, 'twiss', twiss)
    run_cells(ns, 16)
    assert [strength for strength in trials if strength > 0.] == [1., .5, 1., .75, 1.]
    history = ns['beta_history']
    assert history['beam_beam_strength'].tolist() == [.5, .5, .75, .75, 1., 1.]
    assert ns['ramp_result']['target_reached']
    assert lens.scale_strength == ns['beam_beam_settings']['strength'] == 1.


@pytest.mark.parametrize('strengths, retained', [([.25, .5, .75], .5), ([.75], .375)])
def test_confirm_only_the_endpoint_and_restore_lower_candidate(prepared_ring, monkeypatch, strengths, retained):
    ns = prepared_ring
    line = ns['line']
    lens = line['beambeam_ip']
    step = beam_beam._ramp_one_strength
    calls = []

    accepted = {}
    def trial(ring, beam, collisions, ips, strength, check):
        hold = check.confirmation_updates
        calls.append((strength, hold))
        if hold and strength in accepted:
            length, covariance, iteration = accepted[strength]
            assert beam['bunch_length'] == length
            np.testing.assert_array_equal(lens.slices_other_beam_Sigma_11, covariance)
            assert lens.scale_strength == strength and check.iteration == iteration
        if hold and strength == .75:
            lens.scale_strength = .99
            lens.slices_other_beam_Sigma_11 = np.full(lens.num_slices_other_beam, 99.)
            beam['bunch_length'] = 99.
            raise beam_beam._ramp_step_error('drift at fixed strength')
        assert beam['bunch_length'] < 1. and np.max(lens.slices_other_beam_Sigma_11) < 1.
        result = step(ring, beam, collisions, ips, strength, check)
        if not hold:
            accepted[strength] = (beam['bunch_length'], np.array(lens.slices_other_beam_Sigma_11), check.iteration)
        return result

    monkeypatch.setattr(beam_beam, '_ramp_one_strength', trial)
    history, result = beam_beam.ramp_lenses(
        line, ns['matched_beam_parameters'], ns['beam_beam_settings'], ip_list=['ip'],
        beam_beam_strengths=strengths, confirmation_updates=6)
    assert calls == [(strength, 0) for strength in strengths] + [(.75, 6), (retained, 6)]
    assert result['beam_beam_strength'] == lens.scale_strength == retained
    assert not result['target_reached']
    assert history.beam_beam_strength.max() == retained
    assert history.loc[history.beam_beam_strength < retained, 'hold_change'].isna().all()
    assert history.loc[history.beam_beam_strength == retained, 'hold_change'].notna().all()


@pytest.mark.parametrize('failure', ['solver', 'negative', 'nan', 'unbalanced'])
def test_invalid_equilibrium_retries_and_keeps_last_accepted_lengths(prepared_ring, monkeypatch, capsys, failure):
    ns = prepared_ring
    lens = ns['line'].get('beambeam_ip')
    # Use enough beamstrahlung to distinguish an SR-only fallback from a physical equilibrium.
    ns['matched_beam_parameters']['bunch_population'] *= 100
    lens.slices_other_beam_num_particles[:] *= 100
    ns['beam_beam_strengths'] = [.5, .5015]
    ns['beam_beam_strength_resolution'] = .001
    original_root = machine_parameters.root
    accepted_centres = []

    def solve(equations, guess):
        result = original_root(equations, guess)
        if lens.scale_strength > .501:
            accepted_centres.append(np.array(lens.slices_other_beam_zeta_center))
            if failure == 'solver':
                result.success = False
            else:
                result.x[0] *= {'negative': -1., 'nan': np.nan, 'unbalanced': 2.}[failure]
        return result

    monkeypatch.setattr(machine_parameters, 'root', solve)
    run_cells(ns, 16)
    assert 'Longitudinal equilibrium imbalance' in capsys.readouterr().out
    assert len(accepted_centres) == 2  # Failed above the initial step and again after the midpoint succeeded.
    result = ns['ramp_result']
    assert not result['target_reached']
    assert result['beam_beam_strength'] == lens.scale_strength == pytest.approx(.50075)
    # The final hold recomputes the equilibrium and the corresponding slice centres.
    slicer = xf.TempSlicer(n_slices=ns['beam_beam_settings']['num_slices'], mode=ns['beam_beam_settings']['binning_mode'],
                           sigma_z=result['longitudinal_sigmas']['bunch_length_s_bs'])
    np.testing.assert_allclose(lens.slices_other_beam_zeta_center, slicer.bin_centers, rtol=1e-13, atol=1e-18)
    np.testing.assert_allclose(lens.slices_other_beam_zeta_center, accepted_centres[-1], rtol=1e-12, atol=1e-18)


def test_ramp_with_beamstrahlung_widths_disabled(prepared_ring, monkeypatch):
    ns = prepared_ring
    lens = ns['line']['beambeam_ip']
    ns['beam_beam_settings']['beamstrahlung_on'] = False
    solve = beam_beam.compute_longitudinal_sigmas

    def unequal_bunch_lengths(*args):
        result = solve(*args)
        result['bunch_length_s_bs'] *= 1.1
        return result

    monkeypatch.setattr(beam_beam, 'compute_longitudinal_sigmas', unequal_bunch_lengths)
    run_cells(ns, 16)
    dynamic = ns['ramp_result']
    assert dynamic['target_reached'] and lens.scale_strength == 1.
    assert not dynamic['longitudinal_beamstrahlung_widths_updated']
    slicer = xf.TempSlicer(n_slices=ns['beam_beam_settings']['num_slices'], mode=ns['beam_beam_settings']['binning_mode'],
                           sigma_z=dynamic['longitudinal_sigmas']['bunch_length_s_bs'])
    np.testing.assert_allclose(lens.slices_other_beam_zeta_center, slicer.bin_centers, atol=1e-15)
    for field in ('slices_other_beam_zeta_bin_width_beamstrahlung',
                  'slices_other_beam_zeta_bin_width_star_beamstrahlung',
                  'slices_other_beam_sqrtSigma_11_beamstrahlung',
                  'slices_other_beam_sqrtSigma_33_beamstrahlung',
                  'slices_other_beam_sqrtSigma_55_beamstrahlung'):
        np.testing.assert_array_equal(getattr(lens, field), np.zeros(ns['beam_beam_settings']['num_slices']))


@pytest.mark.parametrize('failure', ['forward_twiss', 'beta_iteration'])
def test_refinement_retains_last_converged_optics(prepared_ring, monkeypatch, failure):
    ns = prepared_ring
    line = ns['line']
    lens = line.get('beambeam_ip')
    original_names = list(line.element_names)
    limit = .7364
    original_twiss = line.twiss
    original_update = beam_beam._update_lens_sizes
    original_step = beam_beam._ramp_one_strength
    accepted_lenses = {}
    accepted_beams = {}
    failed_strengths = []
    beta_calls = 0

    def update(line, covariances, collisions, ips, strong_bunch_length):
        original_update(line, covariances, collisions, ips, strong_bunch_length)
        if lens.scale_strength > limit:
            # Distinguish partial updates at failed strengths from all converged states.
            beam_beam._set_slice_centres(lens, 2 * np.asarray(lens.slices_other_beam_zeta_center))
            lens.slices_other_beam_sqrtSigma_55_beamstrahlung = np.full(collisions['num_slices'], -1.)
            failed_strengths.append(lens.scale_strength)
        else:
            accepted_lenses[lens.scale_strength] = deepcopy(lens.to_dict())

    def step(line, beam, collisions, ips, strength, check):
        result = original_step(line, beam, collisions, ips, strength, check)
        accepted_beams[strength] = beam.copy()
        return result

    def twiss(**options):
        nonlocal beta_calls
        if options.get('reverse'):
            return original_twiss(**options)
        if failure == 'forward_twiss' and lens.slices_other_beam_sqrtSigma_55_beamstrahlung[0] < 0.:
            raise ValueError('One-turn matrix is unstable.')
        tracked = original_twiss(**options)
        if failure == 'beta_iteration' and lens.scale_strength > limit:
            beta_calls += 1
            if beta_calls % 2 == 0:
                tracked.betx[:] *= 2.
        return tracked

    monkeypatch.setattr(beam_beam, '_update_lens_sizes', update)
    monkeypatch.setattr(beam_beam, '_ramp_one_strength', step)
    monkeypatch.setattr(line, 'twiss', twiss)
    matched = deepcopy(ns['matched_beam_parameters'])
    history, dynamic = beam_beam.ramp_lenses(
        line, matched, ns['beam_beam_settings'], ip_list=['ip'], beam_beam_strengths=[.5, 1.],
        max_iterations=7)

    assert matched == ns['matched_beam_parameters']
    machine = dynamic['beam_parameters']
    achieved = dynamic['beam_beam_strength']
    assert achieved <= limit < min(failed_strengths)
    assert min(failed_strengths) - achieved <= .001
    assert dynamic['converged'] and not dynamic['target_reached']
    assert lens.scale_strength == ns['beam_beam_settings']['strength'] == achieved
    assert list(line.element_names) == original_names
    assert history['beam_beam_strength'].tolist() == list(np.repeat(sorted(accepted_lenses), 2))
    assert history['converged'].all()
    np.testing.assert_equal(lens.to_dict(), accepted_lenses[achieved])
    for key in ['betastar_x', 'betastar_y', 'bunch_length', 'energy_spread']:
        assert machine[key] == accepted_beams[achieved][key]
    assert dynamic['longitudinal_sigmas']['bunch_length_w_bs'] == machine['bunch_length']


@pytest.mark.parametrize('zero_works', [True, False])
def test_no_positive_strength_works(prepared_ring, monkeypatch, zero_works):
    ns = prepared_ring
    line = ns['line']
    lens = line['beambeam_ip']
    original_lens = deepcopy(lens.to_dict())
    original_names = list(line.element_names)
    matched = deepcopy(ns['matched_beam_parameters'])
    original_twiss = line.twiss
    trials = []
    ns['beam_beam_strengths'] = [.008]
    ns['beam_beam_strength_resolution'] = .001

    def twiss(**options):
        if not options.get('reverse'):
            trials.append(lens.scale_strength)
            if lens.scale_strength > 0. or not zero_works:
                raise ValueError('One-turn matrix is unstable.')
        return original_twiss(**options)

    monkeypatch.setattr(line, 'twiss', twiss)
    if zero_works:
        run_cells(ns, 16)
        dynamic = ns['ramp_result']
        assert ns['beam_beam_settings']['strength'] == dynamic['beam_beam_strength'] == 0.
        assert dynamic['beam_parameters'] == matched
        assert not dynamic['target_reached']
        assert dynamic['longitudinal_sigmas'] is None
        history = ns['beta_history']
        assert history.empty
        assert list(history.columns) == ['beam_beam_strength', 'ip', 'plane', 'beta',
                                         'iteration', 'beta_beating', 'window_change', 'hold_change', 'converged']
        assert min(strength for strength in trials if strength > 0.) <= .001
    else:
        with pytest.raises((ValueError, RuntimeError), match='(?i)twiss|unstable'):
            run_cells(ns, 16)
    assert 0. in trials
    assert list(line.element_names) == original_names
    np.testing.assert_equal(lens.to_dict(), original_lens)
    assert ns['machine_parameters'] == ns['matched_beam_parameters'] == matched


def test_failure_after_lens_update_restores_previous_state(prepared_ring, monkeypatch):
    ns = prepared_ring
    line = ns['line']
    lens = line['beambeam_ip']
    names = list(line.element_names)
    ns['beam_beam_strengths'] = [.1]
    run_cells(ns, 16)
    ns['beam_beam_strengths'] = [.3]
    original = deepcopy(lens.to_dict())
    reference = deepcopy(ns['machine_parameters'])
    previous_ramp = ns['ramp_result']
    update = beam_beam._update_lens_sizes

    def fail_after_update(*args):
        assert list(line.element_names[:2]) == ['rf800', 'arc']
        update(*args)
        raise RuntimeError('test lens update failure')

    monkeypatch.setattr(beam_beam, '_update_lens_sizes', fail_after_update)
    with pytest.raises(RuntimeError, match='test lens update failure'):
        run_cells(ns, 16)
    np.testing.assert_equal(lens.to_dict(), original)
    assert list(line.element_names) == names
    assert ns['machine_parameters'] == reference
    assert ns['ramp_result'] is previous_ramp
    assert ns['beam_beam_settings']['strength'] == .1


def test_collisions_off_skips_the_ramp():
    ns = settings_namespace()
    ns['ramp_strengths'] = [.5, 1.]
    ns['beam_beam_settings']['collisions'] = False
    ns['matched_beam_parameters'] = {'beta_star_ips': ['ipa', 'ipd', 'ipg', 'ipj']}
    ns['opposing_beam_parameters'] = {'bunch_length': .02}
    run_cells(ns, 16)
    assert ns['machine_parameters'] == ns['matched_beam_parameters']
    assert ns['opposing_beam_final_parameters'] == ns['opposing_beam_parameters']
    assert ns['ramp_strengths'] is None
    assert ns['beta_history'] is None
    assert ns['ramp_result'] is None
