# %% 1. Imports
########################################################################

"""Study off-momentum injection on one prepared FCC-ee line. Run the cells in order."""

import sys
from pathlib import Path

import numpy as np
import xtrack as xt

# Run as a script or start the interactive window in injection_tuning/.
script_dir = Path(__file__).resolve().parent if '__file__' in globals() else Path.cwd()
if script_dir.name == 'injection_tuning' and str(script_dir.parent) not in sys.path:
    sys.path.insert(0, str(script_dir.parent))

from injection_tuning import injection
from lattice_preparation.beam_beam import get_beam_beam_lens_strengths
from shared.paths import project_root, read_yaml


########################################################################
# %% 2. User settings
########################################################################

model = 'LCC_108.4.0'
mode = 'z'  # 'z' or 't'
beam_selection = 'p'  # 'p' for positrons or 'e' for electrons

# Geometric emittances and rms bunch length [m], relative rms momentum spread.
injected_beam = {
    'z': dict(emittance_x=0.119e-9, emittance_y=2.38e-12, bunch_length=2.55e-3, energy_spread=0.376e-3),
    't': None,  # Supply the four injected bunch parameters for T before running cell 5.
}
delta_start = -1.06e-2  # Initial relative momentum offset
septum_thickness = 2.8e-3  # [m]
secondary_half_gap = 11  # In circulating horizontal beam sigmas
momentum_cut = 0.0125  # Relative momentum collimation cut
delta_margin = 0.003

# Short tracking check
n_particles = 32
n_turns = 5
bunch_seed = 107  # Initial 6D distribution


########################################################################
# %% 3. Load the prepared line and its machine parameters
########################################################################

if mode not in ('z', 't') or beam_selection not in ('p', 'e'):
    raise ValueError("Select mode = 'z' or 't' and beam_selection = 'p' or 'e'")

folder = project_root / 'prepared_lattices' / model / mode
machine = read_yaml(folder / f'prepared_machine_parameters_{beam_selection}.yaml')
if (machine['model'], machine['mode'], machine['line_name']) != (model, mode, f'{mode}_{beam_selection}'):
    raise ValueError('The prepared machine parameters do not match the selected model, mode and beam')

circulating = machine['beam_parameters']
line = xt.load(folder / f'prepared_lattice_{beam_selection}.json.gz', with_progress=False)
if (line.particle_ref.q0 != circulating['particle_charge']
        or not np.isclose(line.particle_ref.energy0[0], circulating['energy'])):
    raise ValueError('The prepared line and machine parameters disagree on charge or energy')

septum = f'septum.{beam_selection}'
line.cycle(septum)
lenses = get_beam_beam_lens_strengths(line)
if lenses != machine['beam_beam']['saved_lens_strengths']:
    raise ValueError('The beam-beam lenses disagree with the prepared machine parameters')
line.build_tracker()
print(f"{machine['line_name']} at {septum}, {circulating['energy'] / 1e9:g} GeV")


########################################################################
# %% 4. Circulating beam at the septum
########################################################################

# Keep the saved RF settings and taper. Use the circulating bunch sizes after the ramp.
for name in lenses:
    line[name].scale_strength = 0.
line.configure_radiation(model='mean')
tw_c = line.twiss(method='6d', radiation_analysis=True, radiation_integrals=True)
cov_c = injection.beam_covariance(tw_c.rows[septum], circulating)
sigma_x_c = cov_c['sigma_x', septum]
dx_c = tw_c['dx', septum]
print(f'Circulating beam at {septum}: sigma_x = {sigma_x_c * 1e3:.4f} mm, Dx = {dx_c:.5f} m')


########################################################################
# %% 5. Off-momentum optics and separation at the septum
########################################################################

if injected_beam[mode] is None:
    raise ValueError(f"Set injected_beam['{mode}'] in cell 2 before calculating injection optics")
injected = injected_beam[mode].copy()
for key in ('emittance_x', 'emittance_y', 'bunch_length', 'energy_spread'):
    if key not in injected or not np.isfinite(injected[key]) or injected[key] <= 0:
        raise ValueError(f'Provide a positive injected beam {key} in cell 2')
beta_gamma = circulating['beta_relativistic'] * circulating['gamma_relativistic']
injected['normalized_emittance_x'] = beta_gamma * injected['emittance_x']
injected['normalized_emittance_y'] = beta_gamma * injected['emittance_y']

delta_offset, x_separation, tw_i, cov_i = injection.injection_optics(
    line, tw_c, injected, sigma_x_c, septum_thickness, delta_start)
sigma_x_i = cov_i['sigma_x', septum]
orbit_separation = tw_i['x', septum] - tw_c['x', septum]
orbit_delta = tw_i['delta', septum] - tw_c['delta', septum]
print(f'Injected beam: sigma_x = {sigma_x_i * 1e3:.4f} mm, local delta change = {orbit_delta:.6%}')
print(f'Required separation = {x_separation * 1e3:.4f} mm, orbit separation = {orbit_separation * 1e3:.4f} mm')

# The local slope Dx(delta) can change sign. Check the actual orbit on the requested side.
clearance_ok = np.sign(x_separation) * orbit_separation >= abs(x_separation)
if not clearance_ok:
    print('WARNING: The off-momentum orbit fails the five-sigma septum clearance check.')
if np.any(tw_i.damping_constants_turns <= 0):
    print('WARNING: Non-positive damping in the off-momentum optics. Rates per turn (x, y, z):',
          tw_i.damping_constants_turns)


########################################################################
# %% 6. Estimate the orbit bump without changing the kickers
########################################################################

betatron_clearance = secondary_half_gap * sigma_x_c
momentum_clearance = abs(dx_c) * (momentum_cut + delta_margin)
stay_clear = max(betatron_clearance, momentum_clearance)
bump_height = max(10 * sigma_x_i + septum_thickness, stay_clear - 5 * sigma_x_c)
x_bump = np.sign(x_separation) * bump_height
x_offset = x_bump + x_separation
print(f'Estimated bump = {x_bump * 1e3:.4f} mm, target injected orbit = {x_offset * 1e3:.4f} mm')


########################################################################
# %% 7. Generate the injected bunch at the septum
########################################################################

# The 6D orbit already includes the dispersive displacement. No bump is applied.
bunch = injection.generate_bunch(line, tw_i, cov_i, n_particles, bunch_seed)


########################################################################
# %% 8. Track on the prepared ring and inspect survival at the septum
########################################################################

# These lines have no physical septum aperture. Survival alone cannot establish injection efficiency.
particles = bunch.copy()
try:
    for name in lenses:
        line[name].scale_strength = machine['beam_beam']['ramp_strength']
    line.configure_radiation(model='quantum', model_beamstrahlung='quantum' if lenses else None)
    line.track(particles, num_turns=n_turns, turn_by_turn_monitor=True)
    monitor = line.record_last_track
finally:
    for name in lenses:
        line[name].scale_strength = 0.
    line.configure_radiation(model='mean')

survived = (particles.state > 0) & (particles.at_turn == n_turns)
print(f'Tracking survival after {n_turns} turns: {np.count_nonzero(survived)}/{len(particles.x)}')
if not clearance_ok:
    print('Diagnostic only. The launch does not meet the required septum clearance.')
