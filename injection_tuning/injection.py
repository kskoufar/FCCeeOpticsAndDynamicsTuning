"""Beam optics and particle generation for the FCC-ee injection study."""

import numpy as np
import xtrack as xt


def beam_covariance(twiss, beam):
    """Return the 6D covariance including dispersion, using normalized transverse emittances [m]."""
    return twiss.get_beam_covariance(
        nemitt_x=beam['normalized_emittance_x'],
        nemitt_y=beam['normalized_emittance_y'],
        gemitt_zeta=beam['bunch_length'] * beam['energy_spread'])


def injection_optics(line, tw_c, injected, sigma_x_c, septum_thickness, delta_start,
                     tolerance=1e-3, max_iterations=20):
    """Solve the five-sigma separation at the first element (septum) on a copy of the line.

    Return the requested momentum offset, signed separation [m], 6D Twiss and septum covariance.
    The time delay represents the RF frequency shift for optics only.
    """
    if not np.isfinite(delta_start) or delta_start >= 0:
        raise ValueError('The initial momentum offset must be negative')
    if not np.isfinite(tw_c.slip_factor) or tw_c.slip_factor == 0:
        raise ValueError('A nonzero slip factor is required for off-momentum optics')
    if not np.isfinite(septum_thickness) or septum_thickness < 0:
        raise ValueError('Septum thickness must be nonnegative')

    trial = line.copy()
    trial.append('injection_delay', xt.TimeDelay())
    trial.build_tracker()
    delta = delta_start
    lower = upper = None
    for iteration in range(1, max_iterations + 1):
        trial['injection_delay'].shift_zeta = -tw_c.slip_factor * delta * tw_c.line_length
        # Keep the damping rates. An off-momentum trial may have no equilibrium energy spread.
        tw_i = trial.twiss(method='6d', radiation_analysis=True)
        cov_i = beam_covariance(tw_i.rows[0], injected)
        dx_i = tw_i.dx[0]
        if not np.isfinite(dx_i) or dx_i == 0:
            raise ValueError(f'Invalid horizontal dispersion at the septum for delta = {delta:.6%}')

        separation = 5 * sigma_x_c + septum_thickness + 5 * cov_i.sigma_x[0]
        if not np.isfinite(separation) or separation <= 0:
            raise ValueError(f'Invalid beam separation for delta = {delta:.6%}')
        delta_target = -abs(separation / dx_i)
        print(f'{iteration:2d}  delta = {delta:.6%}  Dx = {dx_i:.5f} m  target = {delta_target:.6%}')
        if abs(delta_target / delta - 1) <= tolerance:
            return delta, np.copysign(separation, dx_i * delta), tw_i, cov_i

        # Direct updates can jump across the integer tune at Z. Bisect once the root is bracketed.
        if delta < delta_target:
            lower = delta
        else:
            upper = delta
        delta = (lower + upper) / 2 if lower is not None and upper is not None else delta_target

    raise RuntimeError(f'Injection offset did not converge in {max_iterations} iterations')


def generate_bunch(line, tw_i, cov_i, n_particles, seed):
    """Sample a correlated Gaussian around the off-momentum orbit at the septum."""
    orbit = [tw_i.x[0], tw_i.px[0], tw_i.y[0], tw_i.py[0], tw_i.zeta[0], tw_i.delta[0]]
    rng = np.random.default_rng(seed)
    samples = rng.multivariate_normal(orbit, cov_i.Sigma[0], size=n_particles, check_valid='raise')
    x, px, y, py, zeta, delta = samples.T
    return line.build_particles(x=x, px=px, y=y, py=py, zeta=zeta, delta=delta)
