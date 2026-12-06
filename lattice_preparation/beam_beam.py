"""Beam-beam preparation adapted from FCCeePerformanceStudies beam_beam.py.

Source working-tree snapshot f10928e5; source hashes are in ../PROJECT_HISTORY.md.
The single-line model uses a reversed, opposite-charge beam for the strong-beam optics.
"""

from collections import deque

import numpy as np
import pandas as pd
import xfields as xf
import xtrack as xt

from machine_parameters import MachineAndBeamParametersGenerator, horizontal_crossing_angle


def find_interaction_points(line: xt.Line) -> list[str]:
    """Return the four collision IP names for a recognized FCC-ee marker convention."""
    if "ipa.1" in line.element_names:
        ip_list = ["ipa.1", "ipd.1", "ipg.1", "ipj.1"]
    elif "ip.0" in line.element_names:
        ip_list = ["ip.0", "ip.2", "ip.4", "ip.6"]
    elif "ip:0" in line.element_names:
        ip_list = ["ip:0", "ip:2", "ip:4", "ip:6"]
    else:
        raise ValueError("No supported FCC-ee interaction-point marker pattern found in the line.")
    return ip_list


def _beam_beam_sigma_kwargs(sigmas, ip_name, slicer, beamstrahlung_on, half_xing_angle, num_slices):
    """Return the opposing beam's transverse covariances and optional beamstrahlung slice widths at one IP."""
    # Xfields needs the upper triangle of the transverse (x, px, y, py) covariance matrix.
    sigma_kwargs = {}
    for axes in ('11', '12', '13', '14', '22', '23', '24', '33', '34', '44'):
        sigma_kwargs[f'slices_other_beam_Sigma_{axes}'] = sigmas[f'Sigma{axes}', ip_name]

    if beamstrahlung_on:
        sigma_kwargs.update(
            {
                'slices_other_beam_zeta_bin_width_star_beamstrahlung': (
                    slicer.bin_widths_beamstrahlung / np.cos(half_xing_angle)
                ),
                'slices_other_beam_sqrtSigma_11_beamstrahlung': (
                    np.zeros(num_slices) + np.sqrt(sigmas['Sigma11', ip_name])
                ),
                'slices_other_beam_sqrtSigma_33_beamstrahlung': (
                    np.zeros(num_slices) + np.sqrt(sigmas['Sigma33', ip_name])
                ),
                'slices_other_beam_sqrtSigma_55_beamstrahlung': (
                    2.0 * slicer.bin_widths_beamstrahlung
                ),
            }
        )
    else:
        sigma_kwargs.update(
            {
                'slices_other_beam_zeta_bin_width_star_beamstrahlung': None,
                'slices_other_beam_sqrtSigma_11_beamstrahlung': None,
                'slices_other_beam_sqrtSigma_33_beamstrahlung': None,
                'slices_other_beam_sqrtSigma_55_beamstrahlung': None,
            }
        )

    return sigma_kwargs


def install_beam_beam_elements(line, reference_parameters, beam_beam_parameters,
                               ip_list=None, strong_beam_twiss=None):
    """Insert an inactive 3D beam-beam lens at each collision IP and return its name in IP order.

    Supply strong_beam_twiss for the opposing beam, or use reversed optics with opposite charge.
    """
    emittance_x = reference_parameters['normalized_emittance_x']
    emittance_y = reference_parameters['normalized_emittance_y']
    bunch_length = reference_parameters['bunch_length']
    population = reference_parameters['bunch_population']
    half_xing_angle = beam_beam_parameters['half_xing_angle']
    crossing_plane = beam_beam_parameters['xing_plane']
    beamstrahlung_on = beam_beam_parameters['beamstrahlung_on']
    num_slices = beam_beam_parameters['num_slices']
    binning_mode = beam_beam_parameters['binning_mode']

    particle_ref_rev = line.particle_ref.copy()
    particle_ref_rev.q0 = -particle_ref_rev.q0
    if strong_beam_twiss is None:
        strong_beam_twiss = line.twiss(method='6d', particle_ref=particle_ref_rev, reverse=True)
    if ip_list is None:
        ip_list = find_interaction_points(line)

    line.discard_tracker()
    sigmas = strong_beam_twiss.get_beam_covariance(nemitt_x=emittance_x, nemitt_y=emittance_y)
    slicer = xf.TempSlicer(n_slices=num_slices, sigma_z=bunch_length, mode=binning_mode)
    lens_names = []
    for ip in ip_list:
        sigma_kwargs = _beam_beam_sigma_kwargs(
            sigmas, ip, slicer, beamstrahlung_on, half_xing_angle, num_slices)
        lens = xf.BeamBeamBiGaussian3D(
            phi=half_xing_angle, alpha=crossing_plane, other_beam_q0=particle_ref_rev.q0,
            slices_other_beam_num_particles=slicer.bin_weights * population,
            slices_other_beam_zeta_center=slicer.bin_centers, **sigma_kwargs)
        name = f'beambeam_{ip}'
        line.insert(name, lens, at=ip)
        line[name].scale_strength = 0
        lens_names.append(name)

    line.build_tracker()
    return lens_names


# Longitudinal equilibrium and tune shifts during the beam-beam ramp


class _RampStepError(RuntimeError):
    """The trial strength has unusable optics or an unconverged equilibrium."""


class _RampBeamParameters(MachineAndBeamParametersGenerator):
    """Supply the lattice damping, synchrotron motion and IP beam sizes to CERN's equilibrium."""

    def __init__(self, twiss, beam, collisions, ip_list):
        super().__init__()
        self.energy = beam['energy'] * 1e-9  # GeV
        self.crossing_angle = horizontal_crossing_angle(collisions)
        self.bunch_intensity = beam['bunch_population']
        self.beamstrahlung_model = 'nohg_nocw'
        self.bunch_length_factor = beam['beamstrahlung_factor']
        self.n_ip = len(ip_list)
        self.beam = beam
        beta_x, beta_y = _ip_betas(twiss, ip_list).T
        self.ip_sigma_x = np.sqrt(beta_x * beam['emittance_x'])
        self.ip_sigma_y = np.sqrt(beta_y * beam['emittance_y'])

    def sigma_x(self):
        """Horizontal rms size [m] at each collision IP."""
        return self.ip_sigma_x

    def sigma_y(self):
        """Vertical rms size [m] at each collision IP."""
        return self.ip_sigma_y

    def tau_z(self):
        """Longitudinal damping time from the reference lattice [turns]."""
        return self.beam['longitudinal_damping_time']

    def beta_s(self):
        """Longitudinal beta [m] used in the equilibrium, from the reference lattice."""
        beam = self.beam
        return abs(beam['momentum_compaction'] * beam['circumference'] / (2*np.pi*beam['qs']))

    def sigma_delta_SR(self):
        """Natural relative rms energy spread of the reference beam."""
        return self.beam['energy_spread_SR']

    def eqm_bunch_lengths_no_hg_no_cw(self, lengths):
        """Sum beamstrahlung over the IPs and count the ring's synchrotron radiation once."""
        # Each local equation already multiplies its collision terms by n_ip.
        return np.mean(super().eqm_bunch_lengths_no_hg_no_cw(lengths))


def compute_longitudinal_sigmas(twiss, beam, collisions, ip_list):
    """Calculate the common rms bunch length [m] and relative energy spread of the two beams."""
    model = _RampBeamParameters(twiss, beam, collisions, ip_list)
    length_sr = model.sigma_z_SR()
    length_bs = model.sigma_z()
    if not np.isfinite(length_bs) or length_bs <= 0.:
        raise _RampStepError(f'Invalid equilibrium bunch length [m]: {length_bs}')

    # CERN may return the SR length on solver failure. Accept it only if the equation balances.
    unscaled = length_bs / model.bunch_length_factor
    residual = model.eqm_bunch_lengths_no_hg_no_cw([unscaled])
    imbalance = abs(residual) / (2 * unscaled**2 / model.tau_z())
    if not np.isfinite(imbalance) or imbalance > 1e-8:
        raise _RampStepError(f'Longitudinal equilibrium imbalance {imbalance:.3g} (limit 1e-8)')

    # Convert to relative spread with the slip factor and synchrotron tune at this ramp step.
    scale = 2*np.pi * twiss.qs / (twiss.line_length * abs(twiss.slip_factor))
    return dict(bunch_length_w_SR=length_sr, energy_spread_w_SR=length_sr * scale,
                bunch_length_s_SR=length_sr, energy_spread_s_SR=length_sr * scale,
                bunch_length_w_BS=length_bs, energy_spread_w_BS=length_bs * scale,
                bunch_length_s_BS=length_bs, energy_spread_s_BS=length_bs * scale)


def compute_beam_beam_tune_shift(twiss, beam, collisions, ip, particle_ref):
    """Estimate the small-amplitude tune shifts at one IP for Gaussian bunches at full population.

    Project the bunch length into the horizontal or vertical crossing plane, neglecting hourglass.
    Both half_xing_angle and the Xfields crossing-plane orientation xing_plane are in radians.
    """
    alpha = collisions['xing_plane']
    horizontal = abs(np.sin(alpha)) < 1e-12
    vertical = abs(np.cos(alpha)) < 1e-12
    if not (horizontal or vertical):
        raise ValueError(f'xing_plane={alpha:g} rad: the tune-shift estimate requires a horizontal '
                         '(0 rad) or vertical (pi/2 rad) crossing plane, modulo pi.')

    covariance = twiss.get_beam_covariance(
        nemitt_x=beam['normalized_emittance_x'], nemitt_y=beam['normalized_emittance_y'],
        gemitt_zeta=beam['bunch_length_BS'] * beam['energy_spread_BS'])
    sigma_x = np.sqrt(covariance['Sigma11', ip])
    sigma_y = np.sqrt(covariance['Sigma33', ip])
    projected_length = beam['bunch_length_BS'] * np.tan(collisions['half_xing_angle'])
    if horizontal:
        sigma_x = np.hypot(sigma_x, projected_length)
    else:
        sigma_y = np.hypot(sigma_y, projected_length)

    factor = (particle_ref.get_classical_particle_radius0() * beam['bunch_population']
              / (2*np.pi * float(particle_ref.gamma0[0])))
    xi_x = factor * twiss['betx', ip] / (sigma_x * (sigma_x + sigma_y))
    xi_y = factor * twiss['bety', ip] / (sigma_y * (sigma_x + sigma_y))
    return xi_x, xi_y


def _ip_betas(twiss, ip_list):
    """One row per IP, with horizontal and vertical beta in metres."""
    return np.array([[twiss['betx', ip], twiss['bety', ip]] for ip in ip_list])


def _set_slice_centres(lens, zeta):
    """Move slice centres to the requested lab zeta, preserving their transverse lab positions."""
    # Xfields stores slice positions in the crossing frame. A lab zeta shift changes x*, y* and zeta*.
    dzeta = zeta - np.asarray(lens.slices_other_beam_zeta_center)
    lens.slices_other_beam_x_center_star[:] += dzeta * lens.tan_phi * lens.cos_alpha
    lens.slices_other_beam_y_center_star[:] += dzeta * lens.tan_phi * lens.sin_alpha
    lens.slices_other_beam_zeta_center_star[:] += dzeta / lens.cos_phi


def _update_lens_sizes(line, strong_twiss, beam, collisions, ip_list, strong_bunch_length):
    """Update the opposing bunch's slice centres, transverse covariance and beamstrahlung widths."""
    covariance = strong_twiss.get_beam_covariance(
        nemitt_x=beam['normalized_emittance_x'], nemitt_y=beam['normalized_emittance_y'])
    num_slices = collisions['num_slices']
    slicer = xf.TempSlicer(n_slices=num_slices, sigma_z=strong_bunch_length, mode=collisions['binning_mode'])
    for ip in ip_list:
        lens = line.get(f'beambeam_{ip}')
        _set_slice_centres(lens, slicer.bin_centers)
        fields = _beam_beam_sigma_kwargs(covariance, ip, slicer, collisions['beamstrahlung_on'],
                                         collisions['half_xing_angle'], num_slices)
        for field, value in fields.items():
            if value is None:
                # Xfields stores absent beamstrahlung widths as zero-filled arrays.
                value = np.zeros(num_slices)
            setattr(lens, field, value)


def _forward_twiss(line):
    """Calculate the tracked beam optics with 45 nm transverse position steps at the ramp origin."""
    # All six finite-difference steps are 4.5% of the Xsuite defaults used in the ramp study.
    steps = dict(dx=45e-9, dy=45e-9, dpx=4.5e-9, dpy=4.5e-9, dzeta=450e-9, ddelta=4.5e-8)
    try:
        return line.twiss(method='6d', steps_R_matrix=steps)
    except AssertionError as exc:
        if 'particles were lost during twiss' not in str(exc).lower():
            raise
        raise _RampStepError(str(exc)) from exc
    except (xt.twiss.ClosedOrbitSearchError, ValueError, np.linalg.LinAlgError, RuntimeError,
            FloatingPointError) as exc:
        raise _RampStepError(str(exc) or type(exc).__name__) from exc


def _lens_settings(line, ip_list):
    """Copy the strength and slice fields changed when trying a ramp step."""
    settings = {}
    for ip in ip_list:
        lens = line[f'beambeam_{ip}']
        fields = {key: np.array(getattr(lens, key), copy=True) for key in lens._xofields
                  if key.startswith('slices_other_beam_') and
                  ('Sigma' in key or 'bin_width' in key or key.endswith('_center_star'))}
        fields['scale_strength'] = float(lens.scale_strength)
        settings[ip] = fields
    return settings


def _restore_lens_settings(line, settings):
    """Restore each lens to the optics and strength from a saved ramp step."""
    for ip, fields in settings.items():
        lens = line[f'beambeam_{ip}']
        for key, value in fields.items():
            setattr(lens, key, value)


def _ramp_one_strength(line, beam, collisions, ip_list, strength, tolerance, max_iterations):
    """Iterate lens sizes at one strength until the beta functions at all collision IPs settle."""
    for ip in ip_list:
        line[f'beambeam_{ip}'].scale_strength = strength
    weak_twiss = _forward_twiss(line)
    other_particle = line.particle_ref.copy()
    other_particle.q0 = -other_particle.q0
    for iteration in range(1, max_iterations + 1):
        try:
            strong_twiss = line.twiss(method='6d', particle_ref=other_particle, reverse=True)
        except Exception as exc:
            print(f'Reverse Twiss failed at strength {strength:g}, iteration {iteration}. '
                  f'Using the tracked beam optics: {exc}')
            strong_twiss = weak_twiss

        longitudinal = compute_longitudinal_sigmas(strong_twiss, beam, collisions, ip_list)
        # The scalar beta values in the ramp summary describe the first collision IP.
        beam['betastar_x'] = float(strong_twiss['betx', ip_list[0]])
        beam['betastar_y'] = float(strong_twiss['bety', ip_list[0]])
        beam['bunch_length'] = beam['bunch_length_BS'] = longitudinal['bunch_length_w_BS']
        beam['energy_spread'] = beam['energy_spread_BS'] = longitudinal['energy_spread_w_BS']
        _update_lens_sizes(line, strong_twiss, beam, collisions, ip_list, longitudinal['bunch_length_s_BS'])

        before = _ip_betas(weak_twiss, ip_list)
        weak_twiss = _forward_twiss(line)
        after = _ip_betas(weak_twiss, ip_list)
        change = np.max(np.abs((after - before) / before))
        if change <= tolerance:
            print(f'Beam-beam strength {strength:.2%}: iterations = {iteration}, max beta change = {change:.3%}')
            records = [dict(beam_beam_strength=strength, ip=ip, plane=plane, beta=beta,
                            iteration=iteration, beta_beating=change, converged=True)
                       for ip, betas in zip(ip_list, after) for plane, beta in zip(('x', 'y'), betas)]
            return records, longitudinal, weak_twiss
    raise _RampStepError(f'Beta functions did not converge after {max_iterations} iterations')


def update_beam_beam_following_dynamic_betas(line, beam_parameters, collisions, *, ip_list,
                                            beam_beam_strengths, start_element=None,
                                            beta_beating_tolerance=.01, max_iterations=20):
    """Ramp to the requested strength and keep the highest converged optics along the way.

    Retry a failed optics step at its midpoint until it succeeds or the gap is at most
    0.001 in lens strength. Return the accepted IP beta history and final beam parameters.
    By default, cycle to the first cavity for the ramp and restore the original line order afterwards.
    """
    strengths = [float(s) for s in beam_beam_strengths]
    if not strengths or not ip_list:
        raise ValueError('The beam-beam ramp needs strengths and collision IPs')
    if not all(0. <= s <= 1. for s in strengths) or any(b <= a for a, b in zip(strengths, strengths[1:])):
        raise ValueError('Beam-beam ramp strengths must increase within [0, 1]')
    if max_iterations < 1 or not beta_beating_tolerance > 0:
        raise ValueError('The ramp needs a positive beta tolerance and at least one iteration')
    beam = beam_parameters.copy()
    geometric_factor = float(line.particle_ref.beta0[0] * line.particle_ref.gamma0[0])
    beam['emittance_x'] = beam['normalized_emittance_x'] / geometric_factor
    beam['emittance_y'] = beam['normalized_emittance_y'] / geometric_factor

    for ip in ip_list:
        lens = line[f'beambeam_{ip}']
        if lens.num_slices_other_beam != collisions['num_slices']:
            raise ValueError(f'Installed slice count at {ip} differs from num_slices')

    if start_element is None:
        cavity_names = line.get_table().rows.match(element_type='Cavity').env_name
        if len(cavity_names) == 0:
            raise ValueError('The beam-beam ramp needs a cavity or an explicit start_element')
        start_element = cavity_names[0]
    start_index = line.element_names.index(start_element) if isinstance(start_element, str) else start_element
    original = _lens_settings(line, ip_list)
    achieved = 0.
    records = []
    line.cycle(start_index)
    try:
        for ip in ip_list:
            line[f'beambeam_{ip}'].scale_strength = 0.
        accepted = _lens_settings(line, ip_list)
        pending = deque(s for s in strengths if s > 0.)
        while pending:
            strength = pending[0]
            trial_beam = beam.copy()
            try:
                step, longitudinal, weak_twiss = _ramp_one_strength(
                    line, trial_beam, collisions, ip_list, strength, beta_beating_tolerance, max_iterations)
            except _RampStepError as exc:
                _restore_lens_settings(line, accepted)
                print(f'Beam-beam ramp step failed at {strength:.2%}: {exc}')
                if strength - achieved <= 0.001:
                    print(f'Beam-beam ramp stopped at {achieved:.4%} (target {strengths[-1]:.2%}).')
                    break
                # Leave the failed strength in the queue to retry after a smaller step.
                pending.appendleft((achieved + strength) / 2)
                continue
            achieved = strength
            beam = trial_beam
            accepted = _lens_settings(line, ip_list)
            records.extend(step)
            pending.popleft()

        if achieved == 0.:
            # Verify the nominal optics before reporting that only zero strength was usable.
            _forward_twiss(line)
            collisions['strength'] = 0.
            result = dict(beam_parameters, beam_beam_strength=0., target_reached=strengths[-1] == 0.,
                          longitudinal_sigmas=None, longitudinal_beamstrahlung_widths_updated=False,
                          converged=True)
            history = pd.DataFrame(columns=['beam_beam_strength', 'ip', 'plane', 'beta',
                                            'iteration', 'beta_beating', 'converged'])
            return history, result
        try:
            xi_x, xi_y = compute_beam_beam_tune_shift(weak_twiss, beam, collisions, ip_list[0], line.particle_ref)
        except Exception as exc:
            print(f'Beam-beam tune-shift estimate unavailable: {exc}')
            xi_x, xi_y = None, None
    except Exception:
        _restore_lens_settings(line, original)
        raise
    finally:
        # Undo the rotation even when the original first element occurs more than once.
        line.cycle(-start_index)

    updated = {key: beam[key] for key in ('betastar_x', 'betastar_y', 'bunch_length_BS', 'energy_spread_BS',
                                          'bunch_length', 'energy_spread')}
    updated.update(beta_star_ips=[ip_list[0]], beambeam_tuneshift_x=xi_x, beambeam_tuneshift_y=xi_y)
    beam_parameters.update(updated)
    collisions['strength'] = achieved
    result = dict(updated, beam_beam_strength=achieved, target_reached=achieved == strengths[-1],
                  longitudinal_sigmas=longitudinal,
                  longitudinal_beamstrahlung_widths_updated=collisions['beamstrahlung_on'], converged=True)
    return pd.DataFrame.from_records(records), result
