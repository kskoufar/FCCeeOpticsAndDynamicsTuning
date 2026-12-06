"""Run the beam–beam ramp cell with real Xfields lenses on a small ring."""

from copy import deepcopy

import numpy as np
import pytest
import xfields as xf
import xpart as xp
import xtrack as xt

import beam_beam
import machine_parameters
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
                circumference=twiss.line_length, qs=twiss.qs, energy_spread_SR=.0004)

    result = beam_beam.compute_longitudinal_sigmas(twiss, beam, dict(num_IPs=4, half_xing_angle=-.010), ips)
    # Reference values come from a scalar equilibrium solve summing I_0(2) and I_0(3) over the four IPs.
    for side in ('w', 's'):
        assert result[f'bunch_length_{side}_BS'] == pytest.approx(expected_length * length_factor, rel=1e-9)
        assert result[f'energy_spread_{side}_BS'] == pytest.approx(expected_spread * length_factor, rel=1e-9)
        assert result[f'bunch_length_{side}_SR'] == pytest.approx(.0028857337662, rel=1e-9)
        assert result[f'energy_spread_{side}_SR'] == pytest.approx(.0004, rel=1e-9)


@pytest.mark.parametrize('population', [0., 2e11])
def test_ramp_matches_cern_generator_with_identical_inputs(population):
    gen = machine_parameters.MachineAndBeamParametersGenerator()
    gen.beamstrahlung_model = 'nohg_nocw'
    gen.bunch_length_factor = 1.2
    gen.energy, gen.energy_loss_per_turn, gen.voltage = 45.6, .035, 150e6
    gen.momentum_compaction, gen.rf_frequency = 4.15e-5, 400e6
    gen.bunch_intensity, gen._emittance_x, gen.xy_emittance_ratio = population, 1.2e-9, 500.
    gen.beta_x, gen.hourglass_factor = .09, 1.
    gen.adjust_hourglass_to_beta_y(.0008)

    ips = ['ipa', 'ipd', 'ipg', 'ipj']
    twiss = xt.TwissTable(data=dict(name=np.array(ips), betx=np.full(4, gen.beta_x),
                                    bety=np.full(4, gen.beta_y()), qs=gen.q_s(),
                                    line_length=gen.circumference, slip_factor=gen.eta()),
                          col_names=['name', 'betx', 'bety'])
    # Supply identical longitudinal beta, damping time and natural spread to both calculations.
    beam = dict(energy=gen.energy*1e9, bunch_population=gen.bunch_intensity,
                beamstrahlung_factor=gen.bunch_length_factor, longitudinal_damping_time=gen.tau_z(),
                emittance_x=gen.emittance_x(), emittance_y=gen.emittance_y(),
                momentum_compaction=gen.eta(), circumference=gen.circumference,
                qs=gen.q_s(), energy_spread_SR=gen.sigma_delta_SR())
    result = beam_beam.compute_longitudinal_sigmas(twiss, beam, dict(half_xing_angle=gen.crossing_angle/2), ips)
    if population:
        assert gen.sigma_z()/gen.bunch_length_factor > gen.sigma_z_SR()
    else:
        assert gen.sigma_z() == gen.sigma_z_SR() * gen.bunch_length_factor
    for side in ('w', 's'):
        assert result[f'bunch_length_{side}_BS'] == pytest.approx(gen.sigma_z(), rel=1e-12)
        assert result[f'energy_spread_{side}_BS'] == pytest.approx(gen.sigma_delta(), rel=1e-12)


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
                circumference=100., qs=.02, energy_spread_SR=.0004,
                longitudinal_damping_time=400., beamstrahlung_factor=1.3,
                beta_star_ips=['ip'], betastar_x=2., betastar_y=3.)
    ns['BEAM_BEAM'].update(num_IPs=1, num_slices=5)
    beam_beam.install_beam_beam_elements(line, beam, ns['BEAM_BEAM'], ip_list=['ip'])
    ns.update(line=line, matched_beam_parameters=beam, machine_parameters=beam, collision_ips=['ip'])
    return ns


@pytest.mark.parametrize('plane', [np.pi/2, np.pi/4])
def test_ramp_rejects_nonhorizontal_crossing(prepared_ring, plane):
    ns = prepared_ring
    ns['BEAM_BEAM']['xing_plane'] = plane
    with pytest.raises(ValueError, match='require horizontal crossing'):
        run_cells(ns, 17)
    assert ns['line']['beambeam_ip'].scale_strength == 0.


def test_tune_shift_uses_the_xfields_crossing_plane_angle(prepared_ring):
    ns = prepared_ring
    line = ns['line']
    beam = dict(ns['matched_beam_parameters'], bunch_length_BS=.015, energy_spread_BS=.001)
    twiss = line.twiss(method='6d')

    def tune_shifts(plane_angle, half_angle):
        settings = dict(xing_plane=plane_angle, half_xing_angle=half_angle)
        return beam_beam.compute_beam_beam_tune_shift(twiss, beam, settings, 'ip', line.particle_ref)

    xi_x, xi_y = tune_shifts(0., 0.)
    beta_gamma = float(line.particle_ref.beta0[0] * line.particle_ref.gamma0[0])
    sigma_x = np.sqrt(twiss['betx', 'ip'] * beam['normalized_emittance_x'] / beta_gamma)
    sigma_y = np.sqrt(twiss['bety', 'ip'] * beam['normalized_emittance_y'] / beta_gamma)
    half_angle = .015
    crossing_offset = beam['bunch_length_BS'] * np.tan(half_angle)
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
    beam = dict(prepared_ring['matched_beam_parameters'], bunch_length_BS=.015, energy_spread_BS=.001)
    particle = line.particle_ref
    betx, bety = twiss['betx', 'ip'], twiss['bety', 'ip']
    sigma = 25e-6
    beta_gamma = float(particle.beta0[0] * particle.gamma0[0])
    beam['normalized_emittance_x'] = beta_gamma * sigma**2 / betx
    round_emittance_y = beta_gamma * sigma**2 / bety

    factor = beam['bunch_population'] * particle.get_classical_particle_radius0() / (
        4 * np.pi * float(particle.gamma0[0]) * sigma**2)
    head_on = factor * np.array([betx, bety])
    half_angle = np.arctan(sigma / beam['bunch_length_BS'])  # Piwinski angle = 1.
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
            dict(dx=45e-9, dy=45e-9, dpx=4.5e-9, dpy=4.5e-9, dzeta=450e-9, ddelta=4.5e-8),
            rel=1e-12, abs=0.)
        return original_twiss(**options)

    monkeypatch.setattr(line, 'twiss', twiss)
    run_cells(ns, 17)
    table = ns['beam_beam_beta_evolution']
    strengths = np.arange(3, 11) / 10
    np.testing.assert_allclose(table['beam_beam_strength'], np.repeat(strengths, 2))
    assert list(table['plane']) == ['x', 'y'] * len(strengths)
    assert table['beta_beating'].max() <= .01
    assert lens.scale_strength == ns['BEAM_BEAM']['strength'] == 1.
    assert list(line.element_names) == original_names
    assert 'Using the tracked beam optics' in capsys.readouterr().out
    dynamic = ns['beam_beam_dynamic_parameters']
    assert dynamic['target_reached']
    assert dynamic['beam_beam_strength'] == 1.
    assert ns['matched_beam_parameters'] == matched
    assert dynamic['beta_star_ips'] == ns['machine_parameters']['beta_star_ips'] == ['ip']
    assert dynamic['bunch_length'] == ns['machine_parameters']['bunch_length'] > 0
    assert ns['machine_parameters']['energy_spread'] > 0
    assert np.isfinite(dynamic['beambeam_tuneshift_y'])
    slicer = xf.TempSlicer(n_slices=ns['BEAM_BEAM']['num_slices'], mode=ns['BEAM_BEAM']['binning_mode'],
                           sigma_z=dynamic['longitudinal_sigmas']['bunch_length_s_BS'])
    np.testing.assert_allclose(lens.slices_other_beam_zeta_center, slicer.bin_centers, atol=1e-15)
    np.testing.assert_allclose(lens.slices_other_beam_zeta_bin_width_star_beamstrahlung,
                               slicer.bin_widths_beamstrahlung / lens.cos_phi)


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


def test_failed_strength_can_succeed_after_an_intermediate_step(prepared_ring, monkeypatch):
    ns = prepared_ring
    line = ns['line']
    original_twiss = line.twiss
    lens = line['beambeam_ip']
    ns['BEAM_BEAM_STRENGTHS'] = [.5, 1.]
    trials = []

    def twiss(**options):
        strength = lens.scale_strength
        if not options.get('reverse') and (not trials or strength != trials[-1]):
            trials.append(strength)
            if strength == 1. and .75 not in trials:
                raise ValueError('One-turn matrix is unstable.')
        return original_twiss(**options)

    monkeypatch.setattr(line, 'twiss', twiss)
    run_cells(ns, 17)
    assert [strength for strength in trials if strength > 0.] == [.5, 1., .75, 1.]
    history = ns['beam_beam_beta_evolution']
    assert history['beam_beam_strength'].tolist() == [.5, .5, .75, .75, 1., 1.]
    assert ns['beam_beam_dynamic_parameters']['target_reached']
    assert lens.scale_strength == ns['BEAM_BEAM']['strength'] == 1.


@pytest.mark.parametrize('failure', ['solver', 'negative', 'nan', 'unbalanced'])
def test_invalid_equilibrium_retries_and_keeps_last_accepted_lengths(prepared_ring, monkeypatch, capsys, failure):
    ns = prepared_ring
    lens = ns['line'].get('beambeam_ip')
    # Use enough beamstrahlung to distinguish an SR-only fallback from a physical equilibrium.
    ns['matched_beam_parameters']['bunch_population'] *= 100
    lens.slices_other_beam_num_particles[:] *= 100
    ns['BEAM_BEAM_STRENGTHS'] = [.5, .5015]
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
    run_cells(ns, 17)
    assert 'Longitudinal equilibrium imbalance' in capsys.readouterr().out
    assert len(accepted_centres) == 2  # Failed above the initial step and again after the midpoint succeeded.
    result = ns['beam_beam_dynamic_parameters']
    assert not result['target_reached']
    assert result['beam_beam_strength'] == lens.scale_strength == pytest.approx(.50075)
    np.testing.assert_array_equal(lens.slices_other_beam_zeta_center, accepted_centres[-1])


def test_ramp_with_beamstrahlung_widths_disabled(prepared_ring, monkeypatch):
    ns = prepared_ring
    lens = ns['line']['beambeam_ip']
    ns['BEAM_BEAM']['beamstrahlung_on'] = False
    solve = beam_beam.compute_longitudinal_sigmas

    def unequal_bunch_lengths(*args):
        result = solve(*args)
        result['bunch_length_s_BS'] *= 1.1
        return result

    monkeypatch.setattr(beam_beam, 'compute_longitudinal_sigmas', unequal_bunch_lengths)
    run_cells(ns, 17)
    dynamic = ns['beam_beam_dynamic_parameters']
    assert dynamic['target_reached'] and lens.scale_strength == 1.
    assert not dynamic['longitudinal_beamstrahlung_widths_updated']
    slicer = xf.TempSlicer(n_slices=ns['BEAM_BEAM']['num_slices'], mode=ns['BEAM_BEAM']['binning_mode'],
                           sigma_z=dynamic['longitudinal_sigmas']['bunch_length_s_BS'])
    np.testing.assert_allclose(lens.slices_other_beam_zeta_center, slicer.bin_centers, atol=1e-15)
    for field in ('slices_other_beam_zeta_bin_width_star_beamstrahlung',
                  'slices_other_beam_sqrtSigma_11_beamstrahlung',
                  'slices_other_beam_sqrtSigma_33_beamstrahlung',
                  'slices_other_beam_sqrtSigma_55_beamstrahlung'):
        np.testing.assert_array_equal(getattr(lens, field), np.zeros(ns['BEAM_BEAM']['num_slices']))


@pytest.mark.parametrize('failure', ['forward_twiss', 'beta_iteration'])
def test_refinement_retains_last_converged_optics(prepared_ring, monkeypatch, failure):
    ns = prepared_ring
    line = ns['line']
    lens = line.get('beambeam_ip')
    original_names = list(line.element_names)
    limit = .7364
    original_twiss = line.twiss
    original_update = beam_beam._update_lens_sizes
    accepted_lenses = {}
    accepted_beams = {}
    failed_strengths = []
    beta_calls = 0

    def update(line, twiss, beam, collisions, ips, strong_bunch_length):
        original_update(line, twiss, beam, collisions, ips, strong_bunch_length)
        if lens.scale_strength > limit:
            # Distinguish partial updates at failed strengths from all converged states.
            beam_beam._set_slice_centres(lens, 2 * np.asarray(lens.slices_other_beam_zeta_center))
            lens.slices_other_beam_sqrtSigma_55_beamstrahlung = np.full(collisions['num_slices'], -1.)
            failed_strengths.append(lens.scale_strength)
        else:
            accepted_lenses[lens.scale_strength] = deepcopy(lens.to_dict())
            accepted_beams[lens.scale_strength] = beam.copy()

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
    monkeypatch.setattr(line, 'twiss', twiss)
    machine = ns['matched_beam_parameters'].copy()
    history, dynamic = beam_beam.update_beam_beam_following_dynamic_betas(
        line, machine, ns['BEAM_BEAM'], ip_list=['ip'], beam_beam_strengths=[.5, 1.],
        max_iterations=2)

    achieved = dynamic['beam_beam_strength']
    assert achieved <= limit < min(failed_strengths)
    assert min(failed_strengths) - achieved <= .001
    assert dynamic['converged'] and not dynamic['target_reached']
    assert lens.scale_strength == ns['BEAM_BEAM']['strength'] == achieved
    assert list(line.element_names) == original_names
    assert history['beam_beam_strength'].tolist() == list(np.repeat(sorted(accepted_lenses), 2))
    assert history['converged'].all()
    np.testing.assert_equal(lens.to_dict(), accepted_lenses[achieved])
    for key in ['betastar_x', 'betastar_y', 'bunch_length', 'energy_spread']:
        assert machine[key] == dynamic[key] == accepted_beams[achieved][key]
    assert dynamic['longitudinal_sigmas']['bunch_length_w_BS'] == machine['bunch_length']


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
    ns['BEAM_BEAM_STRENGTHS'] = [.008]

    def twiss(**options):
        if not options.get('reverse'):
            trials.append(lens.scale_strength)
            if lens.scale_strength > 0. or not zero_works:
                raise ValueError('One-turn matrix is unstable.')
        return original_twiss(**options)

    monkeypatch.setattr(line, 'twiss', twiss)
    if zero_works:
        run_cells(ns, 17)
        dynamic = ns['beam_beam_dynamic_parameters']
        assert ns['BEAM_BEAM']['strength'] == dynamic['beam_beam_strength'] == 0.
        assert not dynamic['target_reached']
        assert dynamic['longitudinal_sigmas'] is None
        history = ns['beam_beam_beta_evolution']
        assert history.empty
        assert list(history.columns) == ['beam_beam_strength', 'ip', 'plane', 'beta',
                                         'iteration', 'beta_beating', 'converged']
        assert min(strength for strength in trials if strength > 0.) <= .001
    else:
        with pytest.raises((ValueError, RuntimeError), match='(?i)twiss|unstable'):
            run_cells(ns, 17)
    assert 0. in trials
    assert list(line.element_names) == original_names
    np.testing.assert_equal(lens.to_dict(), original_lens)
    assert ns['machine_parameters'] == ns['matched_beam_parameters'] == matched


def test_failure_after_lens_update_restores_previous_state(prepared_ring, monkeypatch):
    ns = prepared_ring
    line = ns['line']
    lens = line['beambeam_ip']
    names = list(line.element_names)
    ns['BEAM_BEAM_STRENGTHS'] = [.1]
    run_cells(ns, 17)
    ns['BEAM_BEAM_STRENGTHS'] = [.3]
    original = deepcopy(lens.to_dict())
    reference = deepcopy(ns['machine_parameters'])
    previous_ramp = ns['beam_beam_dynamic_parameters']
    update = beam_beam._update_lens_sizes

    def fail_after_update(*args):
        assert list(line.element_names[:2]) == ['rf800', 'arc']
        update(*args)
        raise RuntimeError('test lens update failure')

    monkeypatch.setattr(beam_beam, '_update_lens_sizes', fail_after_update)
    with pytest.raises(RuntimeError, match='test lens update failure'):
        run_cells(ns, 17)
    np.testing.assert_equal(lens.to_dict(), original)
    assert list(line.element_names) == names
    assert ns['machine_parameters'] == reference
    assert ns['beam_beam_dynamic_parameters'] is previous_ramp
    assert ns['BEAM_BEAM']['strength'] == .1


def test_collisions_off_skips_the_ramp():
    ns = settings_namespace()
    ns['BEAM_BEAM']['collisions'] = False
    ns['matched_beam_parameters'] = {'beta_star_ips': ['ipa', 'ipd', 'ipg', 'ipj']}
    run_cells(ns, 17)
    assert ns['machine_parameters'] == ns['matched_beam_parameters']
    assert ns['beam_beam_beta_evolution'] is None
    assert ns['beam_beam_dynamic_parameters'] is None
