"""Beam-beam preparation adapted from FCCeePerformanceStudies beam_beam.py.

Source working-tree snapshot f10928e5; source hashes are in ../PROJECT_HISTORY.md.
The single-line model uses a reversed, opposite-charge beam for the strong-beam optics.
"""

from collections import deque

import numpy as np
import pandas as pd
import xfields as xf
import xtrack as xt
from scipy import constants
from scipy.optimize import root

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


_UPPER = np.triu_indices(4)
_SIGMA_FIELDS = tuple(f'slices_other_beam_Sigma_{i+1}{j+1}' for i, j in zip(*_UPPER))


def _transverse_covariances(twiss, beam, rows):
    """Return one (x, px, y, py) covariance matrix per requested Twiss row."""
    sigmas = twiss.get_beam_covariance(
        nemitt_x=beam['normalized_emittance_x'], nemitt_y=beam['normalized_emittance_y'])
    return np.array([sigmas['Sigma', row][:4, :4] for row in rows])


def _lens_slice_fields(covariance, slicer, beamstrahlung_on):
    """Return the opposing beam's transverse covariances and lab-frame slice sizes at one IP."""
    fields = dict(zip(_SIGMA_FIELDS, covariance[_UPPER]))

    if beamstrahlung_on:
        widths = slicer.bin_widths_beamstrahlung
        sigma_x = np.sqrt(covariance[0, 0])
        sigma_y = np.sqrt(covariance[2, 2])
    else:
        widths = np.zeros(slicer.num_slices)
        sigma_x = sigma_y = 0.

    fields['slices_other_beam_zeta_bin_width_beamstrahlung'] = widths
    fields['slices_other_beam_sqrtSigma_11_beamstrahlung'] = np.full(slicer.num_slices, sigma_x)
    fields['slices_other_beam_sqrtSigma_33_beamstrahlung'] = np.full(slicer.num_slices, sigma_y)
    fields['slices_other_beam_sqrtSigma_55_beamstrahlung'] = 2.0 * widths
    return fields


def install_beam_beam_elements(line, reference_parameters, beam_beam_parameters,
                               ip_list=None, strong_beam_twiss=None):
    """Insert an inactive 3D beam-beam lens at each collision IP and return its name in IP order.

    The constructor supplies IPs in beam_beam_parameters['ips'].
    Pass the opposing beam's parameters and its Twiss in the tracked beam's frame.
    With a single line, the reversed-line approximation supplies those optics.
    """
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
        ip_list = beam_beam_parameters.get('ips')
    if ip_list is None:
        ip_list = find_interaction_points(line)

    existing = {name for name in line.element_names if name.startswith('beambeam_')}
    for ip in ip_list:
        name = f'beambeam_{ip}'
        if name in existing and not isinstance(line[name], xf.BeamBeamBiGaussian3D):
            raise ValueError(f'{name} already names a different element')
    line.discard_tracker()
    # A saved preparation can already have lenses. Replace them at the same IPs.
    for ip in ip_list:
        if f'beambeam_{ip}' in existing:
            line.remove(f'beambeam_{ip}')
            line.env.elements.remove(f'beambeam_{ip}')
    covariances = _transverse_covariances(strong_beam_twiss, reference_parameters, ip_list)
    slicer = xf.TempSlicer(n_slices=num_slices, sigma_z=bunch_length, mode=binning_mode)
    lens_names = []
    for ip, covariance in zip(ip_list, covariances):
        fields = _lens_slice_fields(covariance, slicer, beamstrahlung_on)
        lens = xf.BeamBeamBiGaussian3D(
            phi=half_xing_angle, alpha=crossing_plane, other_beam_q0=particle_ref_rev.q0,
            slices_other_beam_num_particles=slicer.bin_weights * population,
            slices_other_beam_zeta_center=slicer.bin_centers, **fields)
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

    def __init__(self, twiss, beam, collisions, ip_list, strength):
        super().__init__()
        self.energy = beam['energy'] * 1e-9  # GeV
        self.crossing_angle = horizontal_crossing_angle(collisions)
        # Twiss supplies the beam sizes. The radiation integrals also need the charge at this step.
        self.bunch_intensity = strength * beam['bunch_population']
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


def compute_longitudinal_sigmas(twiss, beam, collisions, ip_list, strength=1.):
    """Calculate the common rms length [m] and relative energy spread at this fraction of nominal population."""
    model = _RampBeamParameters(twiss, beam, collisions, ip_list, strength)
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


def _paired_longitudinal_sigmas(twisses, beams, collisions, ips, strength=1.):
    """Solve both no-hourglass bunch lengths with the opposing population and sizes at each IP."""
    models = [_RampBeamParameters(tw, beam, collisions, ips, strength) for tw, beam in zip(twisses, beams)]
    radius = constants.value('classical electron radius')
    natural = np.array([m.sigma_z_SR() for m in models])

    def balance(lengths):
        residuals = []
        for i, own in enumerate(models):
            opposing_beam = models[1-i]
            # Arguments of CERN's I_0: opposite x, own z, opposite z, own x,
            # opposite y, own y, opposite bunch population. Sum over the common IPs.
            sizes = (opposing_beam.sigma_x(), lengths[i], lengths[1-i], own.sigma_x(),
                     opposing_beam.sigma_y(), own.sigma_y(), opposing_beam.bunch_intensity)
            excitation = (55 / (24*np.sqrt(3)) * own.beta_s()**2 * own.tau_z() / 4
                          * radius**2 * own.gamma()**5 * 137 * np.sum(own.I_0(3, *sizes)))
            damping = own.tau_z() / 2 * (4/3) * radius * own.gamma()**3 * np.sum(own.I_0(2, *sizes))
            residuals.append((natural[i]**2 + excitation - (1 + damping)*lengths[i]**2)
                             / natural[i]**2)
        return residuals

    guess = [beam['bunch_length'] / model.bunch_length_factor for beam, model in zip(beams, models)]
    # Solve for log(length / natural length) so both trial bunch lengths stay positive.
    solution = root(lambda log_ratio: balance(natural*np.exp(log_ratio)), np.log(guess/natural),
                    tol=1e-10)
    equilibrium = natural*np.exp(solution.x)
    # Near the SR-only solution the step can stagnate at machine precision.
    # The balance of excitation and damping determines whether the solution is usable.
    if not np.all(np.isfinite(equilibrium) & (equilibrium > 0)) or not np.all(np.abs(solution.fun) <= 1e-8):
        raise _RampStepError(f'The two bunch lengths did not reach equilibrium; residuals {solution.fun}')
    lengths = equilibrium * [m.bunch_length_factor for m in models]
    spreads = [2*np.pi*tw.qs / (tw.line_length*abs(tw.slip_factor)) for tw in twisses]
    return dict(bunch_length_w_SR=natural[0], energy_spread_w_SR=natural[0]*spreads[0],
                bunch_length_s_SR=natural[1], energy_spread_s_SR=natural[1]*spreads[1],
                bunch_length_w_BS=lengths[0], energy_spread_w_BS=lengths[0]*spreads[0],
                bunch_length_s_BS=lengths[1], energy_spread_s_BS=lengths[1]*spreads[1])


def compute_beam_beam_tune_shift(twiss, beam, collisions, ip, particle_ref, *, strong_twiss=None):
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

    source = twiss if strong_twiss is None else strong_twiss
    covariance = source.get_beam_covariance(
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


def _update_lens_sizes(line, covariances, collisions, ip_list, strong_bunch_length):
    """Apply the opposing bunch's size and length in the receiving beam's frame."""
    num_slices = collisions['num_slices']
    slicer = xf.TempSlicer(n_slices=num_slices, sigma_z=strong_bunch_length, mode=collisions['binning_mode'])
    for ip, covariance in zip(ip_list, covariances):
        lens = line.get(f'beambeam_{ip}')
        _set_slice_centres(lens, slicer.bin_centers)
        fields = _lens_slice_fields(covariance, slicer, collisions['beamstrahlung_on'])
        for field, value in fields.items():
            setattr(lens, field, value)
        # Xfields converts this width at installation and reload. An in-place update must do it here.
        lens.slices_other_beam_zeta_bin_width_star_beamstrahlung = (
            lens.slices_other_beam_zeta_bin_width_beamstrahlung / lens.cos_phi)


def _forward_twiss(line):
    """Calculate the tracked beam optics with 22.5 nm transverse position steps at the ramp origin."""
    # All six finite-difference steps are 2.25% of the Xsuite defaults used in the ramp study.
    steps = dict(dx=22.5e-9, dy=22.5e-9, dpx=2.25e-9, dpy=2.25e-9, dzeta=225e-9, ddelta=2.25e-8)
    species = 'positron' if line.particle_ref.q0 > 0 else 'electron'
    try:
        return line.twiss(method='6d', steps_R_matrix=steps)
    except AssertionError as exc:
        if 'particles were lost during twiss' not in str(exc).lower():
            raise
        raise _RampStepError(f'{species} Twiss: {exc}') from exc
    except (xt.twiss.ClosedOrbitSearchError, ValueError, np.linalg.LinAlgError, RuntimeError,
            FloatingPointError) as exc:
        raise _RampStepError(f'{species} Twiss: {str(exc) or type(exc).__name__}') from exc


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


class _RampConvergence:
    """Check that the IP betas and bunch lengths stay near their first settled values."""

    def __init__(self, tolerance, window, max_iterations, confirmation_updates, labels=None):
        self.tolerance = tolerance
        self.changes = deque(maxlen=window)
        self.max_iterations = max_iterations
        self.confirmation_updates = confirmation_updates
        self.labels = labels
        self.reference = None
        self.hold_change = 0.
        self.iteration = 0
        self.mixer = None  # Keep the pair's history when resuming this strength for confirmation.

    def start_hold(self, updates):
        """Count further updates from the first quiet window at this strength."""
        self.confirmation_updates = updates
        self.finish = self.iteration + updates

    def iterations(self):
        """Continue the accepted step, or start at iteration one for a new strength."""
        stop = self.max_iterations + self.confirmation_updates if self.reference is None else self.finish
        return range(self.iteration + 1, stop + 1)

    def settled(self, iteration, previous_betas, betas, previous_lengths, lengths):
        """Return True after the fixed-strength check, or reject a drifting trial."""
        self.iteration = iteration
        beta_change = np.abs(np.asarray(betas) / previous_betas - 1.)
        length_change = np.abs(np.asarray(lengths) / previous_lengths - 1.)
        self.changes.append(np.append(beta_change, length_change))
        self.beta_change = beta_change.max()
        # Sum each quantity separately so an oscillation cannot cancel itself.
        movement = np.sum(self.changes, axis=0)
        self.window_change = movement.max()
        quiet = len(self.changes) == self.changes.maxlen and self.window_change <= self.tolerance
        values = np.append(betas, lengths)
        if self.reference is None:
            if quiet:
                self.reference = values
                self.finish = iteration + self.confirmation_updates
            elif iteration == self.max_iterations:
                label = self.labels[movement.argmax()] if self.labels else 'IP beta or bunch length'
                raise _RampStepError(f'{label} moved {self.window_change:.3%} over the last '
                                     f'{self.changes.maxlen} updates (iteration {iteration})')
        else:
            excursions = np.abs(values / self.reference - 1.)
            index = excursions.argmax()
            excursion = excursions[index]
            if not excursion <= self.tolerance:
                label = self.labels[index] if self.labels else 'IP beta or bunch length'
                raise _RampStepError(f'{label} moved {excursion:.3%} at fixed strength '
                                     f'({self.reference[index]:.6g} to {values[index]:.6g} m)')
            self.hold_change = max(self.hold_change, excursion)
        if self.reference is None or iteration < self.finish:
            return False
        if not quiet:
            label = self.labels[movement.argmax()] if self.labels else 'IP beta or bunch length'
            raise _RampStepError(f'{label} moved {self.window_change:.3%} over the final '
                                 f'{self.changes.maxlen} updates at fixed strength')
        return True


def _ramp_observables(lines, ips):
    """Name the beta functions and bunch lengths in the convergence check's order."""
    beams = ['positron' if ring.particle_ref.q0 > 0 else 'electron' for ring in lines]
    betas = [f'{beam} {plane} at {ip}' for beam in beams for ip in ips for plane in ('betx', 'bety')]
    if len(beams) == 1:
        beams.append('opposing beam estimate')
    return betas + [f'{beam} bunch length' for beam in beams]


def _ramp_one_strength(line, beam, collisions, ip_list, strength, check):
    """Iterate at fixed strength until the bunch lengths and the IP beta functions settle."""
    for ip in ip_list:
        line[f'beambeam_{ip}'].scale_strength = strength
    weak_twiss = _forward_twiss(line)
    opposing_beam_particle = line.particle_ref.copy()
    opposing_beam_particle.q0 = -opposing_beam_particle.q0
    # The reversed line may have a different bunch length at the start of a hold.
    lengths = check.reference[-2:] if check.reference is not None else [beam['bunch_length']] * 2
    for iteration in check.iterations():
        try:
            strong_twiss = line.twiss(method='6d', particle_ref=opposing_beam_particle, reverse=True)
        except Exception as exc:
            print(f'Reverse Twiss failed at strength {strength:g}, iteration {iteration}. '
                  f'Using the tracked beam optics: {exc}')
            strong_twiss = weak_twiss

        longitudinal = compute_longitudinal_sigmas(strong_twiss, beam, collisions, ip_list, strength)
        previous_lengths = lengths
        lengths = [longitudinal['bunch_length_w_BS'], longitudinal['bunch_length_s_BS']]
        # The scalar beta values in the ramp summary describe the first collision IP.
        beam['betastar_x'] = float(strong_twiss['betx', ip_list[0]])
        beam['betastar_y'] = float(strong_twiss['bety', ip_list[0]])
        beam['bunch_length'] = beam['bunch_length_BS'] = longitudinal['bunch_length_w_BS']
        beam['energy_spread'] = beam['energy_spread_BS'] = longitudinal['energy_spread_w_BS']
        covariances = _transverse_covariances(strong_twiss, beam, ip_list)
        _update_lens_sizes(line, covariances, collisions, ip_list, longitudinal['bunch_length_s_BS'])

        before = _ip_betas(weak_twiss, ip_list)
        weak_twiss = _forward_twiss(line)
        after = _ip_betas(weak_twiss, ip_list)
        if check.settled(iteration, before, after, previous_lengths, lengths):
            records = [dict(beam_beam_strength=strength, ip=ip, plane=plane, beta=beta,
                            iteration=iteration, beta_beating=check.beta_change, window_change=check.window_change,
                            hold_change=check.hold_change if check.confirmation_updates else np.nan, converged=True)
                       for ip, betas in zip(ip_list, after) for plane, beta in zip(('x', 'y'), betas)]
            return records, longitudinal, weak_twiss
    raise _RampStepError('IP betas and bunch lengths did not settle')


def _covariance_matrices(moments):
    """Reconstruct each symmetric 4 by 4 matrix from its ten independent entries."""
    matrices = np.empty((*moments.shape[:-1], 4, 4))
    i, j = _UPPER
    matrices[..., i, j] = matrices[..., j, i] = moments
    return matrices


class _AndersonMixing:
    """Advance both beams' IP covariances and bunch lengths together at one fixed strength."""

    def __init__(self, lines, beams, ips):
        """Store the ten moments per IP in beam order, followed by both bunch lengths."""
        # The lens on the opposite line holds this beam's moments, common to all slices.
        moments = []
        for line in reversed(lines):
            for ip in ips:
                lens = line.get(f'beambeam_{ip}')
                moments.append([getattr(lens, field)[0] for field in _SIGMA_FIELDS])
        lengths = [beam['bunch_length'] for beam in beams]
        self.state = np.r_[np.ravel(moments), lengths]

        # Scale Sigma_ij by sigma_i * sigma_j so different units have comparable weight.
        i, j = _UPPER
        variances = np.array(moments)[:, i == j]
        scales = np.sqrt(variances[:, i] * variances[:, j])
        self.scale = np.r_[scales.ravel(), lengths]
        self.states = deque(maxlen=21)  # Up to 20 successive differences.
        self.residuals = deque(maxlen=21)

    def step(self, target):
        """Use recent changes to reduce the residual, then take 60% of the remaining correction."""
        x = self.state / self.scale
        residual = (target - self.state) / self.scale
        if not np.all(np.isfinite(residual)):
            raise _RampStepError('Non-finite beam-beam residual')
        self.states.append(x)
        self.residuals.append(residual)
        if len(self.states) > 1:
            dx = np.diff(self.states, axis=0).T
            dr = np.diff(self.residuals, axis=0).T
            # Discard nearly dependent directions as the two beams approach equilibrium.
            weights = np.linalg.lstsq(dr, residual, rcond=1e-8)[0]
            x = x - dx @ weights
            residual = residual - dr @ weights
        self.state = (x + .6 * residual) * self.scale
        return self.state


def _pair_target(twisses, beams, collisions, ips, strength):
    """Calculate the physical lens inputs for both beams from the same pair of Twiss tables."""
    longitudinal = _paired_longitudinal_sigmas(twisses, beams, collisions, ips, strength)
    lengths = [longitudinal['bunch_length_w_BS'], longitudinal['bunch_length_s_BS']]
    entrances = [f'beambeam_{ip}' for ip in ips]
    # The opposing beam's forward frame reverses x and py.
    reverse = np.diag([-1., 1., 1., -1.])
    moments = []
    for twiss, beam in zip(twisses, beams):
        incoming = _transverse_covariances(twiss, beam, entrances)
        for covariance in incoming:
            moments.append((reverse @ covariance @ reverse)[_UPPER])
    return np.r_[np.ravel(moments), lengths], longitudinal


def _apply_pair_state(state, lines, beams, collisions, ips):
    """Set both opposing lenses before recalculating either beam's optics."""
    lengths = state[-2:]
    if not np.all(np.isfinite(state)) or np.any(lengths <= 0):
        raise _RampStepError('Invalid beam moments or bunch length')
    covariances = _covariance_matrices(state[:-2].reshape(2, len(ips), -1))
    if np.any(np.linalg.eigvalsh(covariances) <= 0):
        raise _RampStepError('Non-positive transverse covariance')
    for i, beam in enumerate(beams):
        beam['bunch_length'] = lengths[i]
        _update_lens_sizes(lines[1-i], covariances[i], collisions, ips, lengths[i])
    twisses = [_forward_twiss(line) for line in lines]
    return twisses, np.array([_ip_betas(tw, ips) for tw in twisses])


def _ramp_pair(lines, beams, collisions, ips, strength, check, *, verify=True):
    """Find a common equilibrium and confirm it with one update without mixing."""
    for line in lines:
        for ip in ips:
            line[f'beambeam_{ip}'].scale_strength = strength
    if check.mixer is None:
        check.mixer = _AndersonMixing(lines, beams, ips)
    mixer = check.mixer
    twisses = [_forward_twiss(line) for line in lines]
    betas = np.array([_ip_betas(tw, ips) for tw in twisses])
    for iteration in check.iterations():
        previous_betas, previous_lengths = betas, mixer.state[-2:]
        target, longitudinal = _pair_target(twisses, beams, collisions, ips, strength)
        state = mixer.step(target)
        twisses, betas = _apply_pair_state(state, lines, beams, collisions, ips)
        if check.settled(iteration, previous_betas, betas, previous_lengths, state[-2:]):
            break
    else:
        raise _RampStepError('IP betas and bunch lengths did not settle')

    if verify:
        # A small mixed step alone can hide a disagreement with the physical equations.
        target, longitudinal = _pair_target(twisses, beams, collisions, ips, strength)
        residual = np.max(np.abs((target - state) / mixer.scale))
        if not residual <= check.tolerance:
            raise _RampStepError(f'Unmixed beam-beam residual {residual:.3g} exceeds {check.tolerance:g}')
        previous_betas = betas
        twisses, betas = _apply_pair_state(target, lines, beams, collisions, ips)
        # The physical update must also satisfy the final window and hold limits.
        check.settled(iteration + 1, previous_betas, betas, state[-2:], target[-2:])

    records = []
    for i, side in enumerate(('w', 's')):
        beam = beams[i]
        beam['betastar_x'], beam['betastar_y'] = betas[i, 0]
        beam['bunch_length_BS'] = beam['bunch_length']
        beam['energy_spread'] = beam['energy_spread_BS'] = longitudinal[f'energy_spread_{side}_BS']
        species = 'p' if lines[i].particle_ref.q0 > 0 else 'e'
        for ip, pair in zip(ips, betas[i]):
            for plane, beta in zip(('x', 'y'), pair):
                records.append(dict(beam=species, beam_beam_strength=strength, ip=ip,
                                    plane=plane, beta=beta, iteration=iteration,
                                    beta_beating=check.beta_change, window_change=check.window_change,
                                    hold_change=check.hold_change if check.confirmation_updates else np.nan,
                                    converged=True))
    return records, longitudinal, twisses


def ramp_lenses(line, beam_parameters, collisions, *, ip_list=None,
                beam_beam_strengths, start_element=None,
                beta_beating_tolerance=.01, max_iterations=20,
                opposing_beam_line=None, opposing_beam_parameters=None,
                convergence_window=5, confirmation_updates=20,
                strength_resolution=.001):
    """Ramp to the requested strength and keep the highest converged optics along the way.

    Use collisions['ips'] unless an explicit ip_list is supplied.
    Strength is the fraction of nominal bunch population for both beams. Xfields scales
    the kick with scale_strength, so the installed slice populations stay nominal.
    Over the last convergence_window updates, the sum of absolute relative changes for
    each IP beta and bunch length must stay within beta_beating_tolerance on both beams.
    Resume the accepted state at the proposed final strength for confirmation_updates more iterations.
    Each quantity must stay within the same tolerance of its reference value and finish with a quiet window.
    For two lines, Anderson mixing accelerates the search. An ordinary update checks the final equilibrium.
    Retry a failed ramp step at its midpoint down to strength_resolution. If the final hold
    fails, try the preceding accepted strengths in descending order.
    By default, cycle to the first cavity for the ramp and restore the original line order afterwards.

    Return beta_history and ramp_result. Each beam's final parameters are in
    'beam_parameters' and, for two lines, 'opposing_beam_parameters'.
    The lenses and collisions['strength'] change. The matched parameter dictionaries stay unchanged.
    """
    if ip_list is None:
        ip_list = collisions['ips']
    strengths = [float(s) for s in beam_beam_strengths]
    if not strengths or not ip_list:
        raise ValueError('The beam-beam ramp needs strengths and collision IPs')
    if not all(0. <= s <= 1. for s in strengths) or any(b <= a for a, b in zip(strengths, strengths[1:])):
        raise ValueError('Beam-beam ramp strengths must increase within [0, 1]')
    if not 1 <= convergence_window <= max_iterations or not beta_beating_tolerance > 0:
        raise ValueError('The ramp needs a positive tolerance and 1 <= convergence_window <= max_iterations')
    if confirmation_updates < 0:
        raise ValueError('confirmation_updates must be nonnegative')
    if not strength_resolution > 0:
        raise ValueError('strength_resolution must be positive')
    if (opposing_beam_line is None) != (opposing_beam_parameters is None):
        raise ValueError('Supply both the opposing beam line and its matched parameters')
    lines = [line] if opposing_beam_line is None else [line, opposing_beam_line]
    beams = [beam_parameters.copy()]
    if opposing_beam_line is not None:
        beams.append(opposing_beam_parameters.copy())

    origins = []
    for ring, beam in zip(lines, beams):
        factor = float(ring.particle_ref.beta0[0] * ring.particle_ref.gamma0[0])
        beam['emittance_x'] = beam['normalized_emittance_x'] / factor
        beam['emittance_y'] = beam['normalized_emittance_y'] / factor
        for ip in ip_list:
            if ring[f'beambeam_{ip}'].num_slices_other_beam != collisions['num_slices']:
                raise ValueError(f'Installed slice count at {ip} differs from num_slices')
        origin = start_element if ring is line else None
        if origin is None:
            cavities = ring.get_table().rows.match(element_type='Cavity').env_name
            if len(cavities) == 0:
                raise ValueError('The ramp needs a cavity or an explicit start element')
            origin = cavities[0]
        origins.append(ring.element_names.index(origin) if isinstance(origin, str) else origin)

    labels = _ramp_observables(lines, ip_list)

    def new_check():
        """Start the short convergence test for a new strength."""
        return _RampConvergence(beta_beating_tolerance, convergence_window, max_iterations, 0, labels)

    def run_step(strength, starting_beams, check, *, verify=True):
        """Solve from copies so a failed step cannot alter the retained bunch parameters."""
        trial = [beam.copy() for beam in starting_beams]
        if opposing_beam_line is None:
            step, longitudinal, twiss = _ramp_one_strength(
                line, trial[0], collisions, ip_list, strength, check)
            return trial, step, longitudinal, [twiss]
        step, longitudinal, twisses = _ramp_pair(
            lines, trial, collisions, ip_list, strength, check, verify=verify)
        return trial, step, longitudinal, twisses

    original = [_lens_settings(ring, ip_list) for ring in lines]
    achieved = 0.
    records = []
    cycled = []
    try:
        for ring, origin in zip(lines, origins):
            ring.cycle(origin)
            cycled.append((ring, origin))
            for ip in ip_list:
                ring[f'beambeam_{ip}'].scale_strength = 0.
        nominal = accepted = [_lens_settings(ring, ip_list) for ring in lines]
        nominal_beams = beams
        candidates = []
        pending = deque(s for s in strengths if s > 0.)
        while pending:
            strength = pending[0]
            check = new_check()
            try:
                trial, step, longitudinal, twisses = run_step(
                    strength, beams, check, verify=confirmation_updates == 0)
            except _RampStepError as exc:
                for ring, settings in zip(lines, accepted):
                    _restore_lens_settings(ring, settings)
                print(f'Beam-beam ramp step failed at {strength:.2%}: {exc}')
                if strength - achieved <= strength_resolution + 1e-15:
                    break
                # Leave the failed strength in the queue to retry after a smaller step.
                pending.appendleft((achieved + strength) / 2)
                continue
            achieved = strength
            beams = trial
            accepted_twisses = twisses
            accepted_longitudinal = longitudinal
            accepted = [_lens_settings(ring, ip_list) for ring in lines]
            if confirmation_updates:
                candidates.append((strength, beams, accepted, len(records), check))
            records.extend(step)
            pending.popleft()

        # Resume from the end of the short check at the highest accepted strength.
        if candidates:
            achieved = 0.
            while candidates:
                strength, starting_beams, lens_settings, first_row, check = candidates.pop()
                for ring, settings in zip(lines, lens_settings):
                    _restore_lens_settings(ring, settings)
                del records[first_row:]
                check.start_hold(confirmation_updates)
                try:
                    beams, step, accepted_longitudinal, accepted_twisses = run_step(
                        strength, starting_beams, check)
                except _RampStepError as exc:
                    print(f'Beam-beam confirmation failed at {strength:.2%}: {exc}')
                    # Below the first ramp point, use the nominal optics to try a smaller strength.
                    if not candidates and strength > strength_resolution:
                        candidates.append((strength / 2, nominal_beams, nominal, 0, new_check()))
                    continue
                records.extend(step)
                achieved = strength
                break
        summary = f'Beam-beam strength retained: {achieved:.2%} (target {strengths[-1]:.2%})'
        if achieved and confirmation_updates:
            summary += f', largest change during {confirmation_updates} further updates: {check.hold_change:.3%}'
        print(summary)
        if achieved == 0.:
            # Verify the nominal optics before reporting that only zero strength was usable.
            for ring, settings in zip(lines, nominal):
                _restore_lens_settings(ring, settings)
                _forward_twiss(ring)
            collisions['strength'] = 0.
            result = dict(beam_parameters=beam_parameters.copy(),
                          beam_beam_strength=0., target_reached=strengths[-1] == 0.,
                          longitudinal_sigmas=None, longitudinal_beamstrahlung_widths_updated=False,
                          converged=True)
            history = pd.DataFrame(columns=['beam_beam_strength', 'ip', 'plane', 'beta',
                                            'iteration', 'beta_beating', 'window_change', 'hold_change', 'converged'])
            if opposing_beam_line is not None:
                history['beam'] = pd.Series(dtype=str)
                result['opposing_beam_parameters'] = opposing_beam_parameters.copy()
            return history, result

        # Each beam has its own IP betas and responds to the opposing bunch.
        final_updates = []
        for i, ring in enumerate(lines):
            opposing_beam_index = 1 - i if opposing_beam_line is not None else i
            try:
                source = (accepted_twisses[opposing_beam_index].reverse()
                          if opposing_beam_line is not None else None)
                xi_x, xi_y = compute_beam_beam_tune_shift(
                    accepted_twisses[i], beams[opposing_beam_index], collisions, ip_list[0], ring.particle_ref,
                    strong_twiss=source)
            except Exception as exc:
                print(f'Beam-beam tune-shift estimate unavailable: {exc}')
                xi_x, xi_y = None, None
            updated = {key: beams[i][key] for key in ('betastar_x', 'betastar_y', 'bunch_length_BS',
                                                       'energy_spread_BS', 'bunch_length', 'energy_spread')}
            updated.update(beta_star_ips=[ip_list[0]], beambeam_tuneshift_x=xi_x, beambeam_tuneshift_y=xi_y)
            final_updates.append(updated)
    except Exception:
        for ring, settings in zip(lines, original):
            _restore_lens_settings(ring, settings)
        raise
    finally:
        # Undo the rotation even when the original first element occurs more than once.
        for ring, origin in cycled:
            ring.cycle(-origin)

    collisions['strength'] = achieved
    result = dict(beam_parameters=dict(beam_parameters, **final_updates[0]),
                  beam_beam_strength=achieved, target_reached=achieved == strengths[-1],
                  longitudinal_sigmas=accepted_longitudinal,
                  longitudinal_beamstrahlung_widths_updated=collisions['beamstrahlung_on'], converged=True)
    if opposing_beam_line is not None:
        result['opposing_beam_parameters'] = dict(opposing_beam_parameters, **final_updates[1])
    return pd.DataFrame.from_records(records), result
