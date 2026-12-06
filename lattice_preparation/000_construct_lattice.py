# %% 1. Imports
########################################################################

"""Prepare an FCC-ee line for tuning studies. Run the numbered cells in order.

1–7    Select the model and measure its nominal 4D optics.
8–11   Install correction knobs, errors and the nonlinear switch.
12–15  Calculate the optics with radiation and match the working point.
16–19  Prepare the beam–beam lenses and save the line with the lenses off.
"""

from pathlib import Path
import sys

import numpy as np
import xtrack as xt

import errors
import knobs
from beam_beam import install_beam_beam_elements, update_beam_beam_following_dynamic_betas
from circuits_and_families import (
    build_magnet_bore_mapping, build_sections, get_circuits, group_magnets_by_family,
    print_magnets_by_family)
from lattice_io import (
    PROJECT_ROOT, build_run_parameters, create_model_folders, get_model_path, input_file_names,
    local_definition_path, machine_parameters_input_path, read_yaml, save_prepared_lattice)
from machine_parameters import get_machine_parameters, print_machine_parameters

# VS Code runs these cells inside lattice_preparation. The shared helpers live at the project root.
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))
from shared.lattice_tools import (
    horizontal_sideband_target, match_tune_chroma, print_4d_optics, print_match_results)


########################################################################
# %% 2. User settings
########################################################################

# Lattice and local definitions
MODEL = 'LCC_107.0.3'
MODE = 'z'
LINE_NAME = 'fccee_p_ring'  # Beam to prepare in a two-line model.
LOCAL_MODEL = None  # Set a JSON path to use a local lattice with the same MODEL and MODE.
DEFINITIONS_TAG = MODEL  # Reserved for future downloads of the knob and error YAMLs.

# Error realizations (cell 9)
ERROR_SEED = 12345  # Seed for the random errors in the YAML recipe.
SURVEY_SEED = None  # Tunnel survey: None, a published seed (0–49) or a local .coo path.

# Tune matching (cell 14)
SIDEBAND = 0.2  # Horizontal tune offset above the lower synchrotron sideband, in units of Qs.

# Beam-beam lenses and strength ramp
BEAM_BEAM = dict(
    collisions=True,        # Use the colliding bunch parameters and install the lenses.
    half_xing_angle=15e-3,  # Half crossing angle [rad].
    xing_plane=0,           # The longitudinal model assumes horizontal crossing (0 modulo pi).
    num_slices=251,
    binning_mode='unicharge',  # Equal bunch charge per longitudinal slice.
    beamstrahlung_on=True,     # Supply the slice sizes used for beamstrahlung.
)
BEAM_BEAM_STRENGTHS = np.linspace(0.3, 1.0, 8)  # Try 30%, 40%, ... up to full lens strength.

# Output
OUTPUT_FILE = 'prepared_lattice.json'  # Choose a study filename, or None to skip saving.


########################################################################
# %% 3. Load the Xsuite line
########################################################################

if LOCAL_MODEL:
    model_path = Path(LOCAL_MODEL).expanduser().resolve()
else:
    model_path = get_model_path(MODEL, MODE)

line = xt.load(model_path, with_progress=True)
line_name = LINE_NAME
if isinstance(line, xt.Environment):
    # A single-line environment supplies the beam name. For two beams, use LINE_NAME.
    if len(line.lines) == 1:
        line_name = next(iter(line.lines))
    line = line[line_name]

env = line.env
particle_ref = line.particle_ref


########################################################################
# %% 4. Locate the model definition files
########################################################################

# Each input lives under model_definitions/<MODEL>/<MODE>/.
model_definitions_dir = create_model_folders(MODEL, MODE)
circuits_path = local_definition_path(MODEL, MODE, 'circuits')
magnet_bores_path = model_definitions_dir / f'circuits/fccee_{MODE}_magnet_bores.yaml'
knobs_path = local_definition_path(MODEL, MODE, 'knobs')
errors_path = local_definition_path(MODEL, MODE, 'errors')


########################################################################
# %% 5. Read circuits and identify the beam's magnet bores
########################################################################

# To reuse the local catalogue, start at the read_yaml line.
get_circuits(MODEL, MODE)
catalogue = read_yaml(circuits_path)

# Catalogue entries available for interactive inspection.
families = catalogue['families']
circuits = catalogue['circuits']
regions = catalogue['regions']
individually_powered = catalogue['individually_powered']

# The bore map gives the aperture used by this beam in each mapped section.
magnet_bore_definitions = read_yaml(magnet_bores_path) if magnet_bores_path.is_file() else None
magnet_bore_mapping = build_magnet_bore_mapping(line, line_name, magnet_bore_definitions)


########################################################################
# %% 6. Locate the collision points and group the magnets
########################################################################

sections = build_sections(line)
collision_ips = sections['COLLISION_POINTS']
BEAM_BEAM['num_IPs'] = len(collision_ips)

# Error selection combines the catalogue memberships with each magnet's type and position.
magnets_by_family = group_magnets_by_family(line, catalogue, sections)
print_magnets_by_family(magnets_by_family)


########################################################################
# %% 7. Measure the nominal tunes and chromaticities
########################################################################

errors.disable_error_families(line)
line.configure_radiation(model=None)
tw4d = line.twiss(method='4d')
print_4d_optics(tw4d, collision_ips)

nominal_targets = dict(
    qx=round(tw4d.qx, 4),
    qy=round(tw4d.qy, 4),
    dqx=round(tw4d.dqx, 2),
    dqy=round(tw4d.dqy, 2),
)


########################################################################
# %% 8. Install ring and IP correction knobs
########################################################################

knob_definitions = read_yaml(knobs_path) or {}

# Ring correction
knobs.install_second_order_chrom_knobs(line, knob_definitions.get('SECOND_ORDER_CHROMATICITY'))
knobs.install_orbit_knobs(line, knob_definitions.get('ORBIT'))
knobs.install_optics_knobs(line, knob_definitions.get('OPTICS'))
knobs.install_coupling_knobs(line, knob_definitions.get('COUPLING'))

# IP dispersion and slope. Pass ip='ipd' to any IP installer to select only IPD.
knobs.install_ip_dy_knob(line, knob_definitions.get('IP_DY'))
knobs.install_ip_dpy_knob(line, knob_definitions.get('IP_DPY'))

# IP coupling. Each YAML group defines both the real and imaginary knobs.
f1001_definition = knob_definitions.get('IP_F1001')
knobs.install_ip_f1001_real_knob(line, f1001_definition)
knobs.install_ip_f1001_imag_knob(line, f1001_definition)

f1010_definition = knob_definitions.get('IP_F1010')
knobs.install_ip_f1010_real_knob(line, f1010_definition)
knobs.install_ip_f1010_imag_knob(line, f1010_definition)

# Horizontal and vertical waists
waist_definition = knob_definitions.get('IP_WAIST')
knobs.install_ip_ax_knob(line, waist_definition)
knobs.install_ip_ay_knob(line, waist_definition)

# Tune and chromaticity. Choose 'additive' or 'scale' for each family.
tune_type = 'additive'
chromaticity_type = 'additive'
tune_knobs = knobs.install_tune_knobs(line, knob_definitions.get('TUNE'), type=tune_type)
chromaticity_knobs = knobs.install_chromaticity_knobs(
    line, knob_definitions.get('CHROMATICITY'), type=chromaticity_type)

# region Optional IP calibration examples (run on the study optics)
# Set the study errors and lens strengths first. Start with the selected knobs off.
# knobs.match_ip_dy_knob(line, knob_definitions, ip='ipd')
# knobs.match_ip_dpy_knob(line, knob_definitions, ip='ipd')
# knobs.match_ip_f1001_real_knob(line, knob_definitions, ip='ipd')
# knobs.match_ip_f1001_imag_knob(line, knob_definitions, ip='ipd')
# knobs.match_ip_f1010_real_knob(line, knob_definitions, ip='ipd')
# knobs.match_ip_f1010_imag_knob(line, knob_definitions, ip='ipd')
# knobs.match_ip_ax_knob(line, knob_definitions, ip='ipd')
# knobs.match_ip_ay_knob(line, knob_definitions, ip='ipd')

# Joint fits: both coupling terms, or dispersion and f1001 at fixed f1010.
# knobs.match_ip_coupling_knobs(line, knob_definitions, ip='ipd')
# knobs.match_ip_knobs(line, knob_definitions, ip='ipd')

# Optional 107 Z slope knob using SDM trims. Enable one dpy knob at a time.
# knobs.match_ip_dpy_knob_v2(line, ip='ipd')

# After calibration, request a +20 µm change in IPD vertical dispersion.
# line['ipd_dy_corr'] = 20e-6
# line['on_ip_dy_corr'] = 1.
# endregion


########################################################################
# %% 9. Install static errors and the optional tunnel survey
########################################################################

error_definitions = read_yaml(errors_path)

# Select individual elements by name pattern for a custom FIELD_ERRORS entry.
# selected_names = errors.select_field_elements(line, r'^qf2a\.\d+$')

# The static errors share one realization. Rerunning their installers adds the errors again.
sampled_errors = errors.sample_errors(
    line, error_definitions, magnets_by_family, seed=ERROR_SEED,
    magnet_bore_mapping=magnet_bore_mapping, recipe_name=errors_path.name)
errors.print_error_selection_counts(sampled_errors['selection_counts'])

# Magnet and girder placement. New error-family switches start at zero.
errors.install_magnet_misalignment_errors(line, sampled_errors)
errors.install_girder_misalignment_errors(line, sampled_errors)

# Field harmonics and magnetic-centre offsets.
field_error_summary = errors.install_magnet_field_errors(line, sampled_errors)
errors.install_magnetic_centre_errors(line, sampled_errors)

# Optional correlated placement from the survey. Activate with on_error_survey.
if SURVEY_SEED is not None:
    survey_file = errors.get_survey_seed(errors_path.parent, seed=SURVEY_SEED)
    errors.install_survey_misalignments(line, survey_file)

# Install BPM readout last to include the quadrupole and support offsets.
errors.install_bpm_readout_errors(line, sampled_errors)


########################################################################
# %% 10. Install optional fields induced by skew trim coils
########################################################################

# The sextupole coupling trim drives the induced b1 and a4 fields.
sextupole_trim_summary = errors.install_sextupole_trim_errors(
    line, error_definitions, magnets_by_family)
errors.print_trim_selection_counts(error_definitions, sextupole_trim_summary)


########################################################################
# %% 11. Connect the nonlinear ramp and install custom study trims
########################################################################

# Connect the ramp after the field errors and before the independent custom trims.
knobs.install_nonlinear_switch(line, knob_definitions.get('NONLINEAR'))
if knob_definitions.get('CUSTOM') is not None:
    knobs.install_custom_knobs(line, knob_definitions)


########################################################################
# %% 12. Enable radiation and calculate the 6D optics
########################################################################

line.configure_radiation(model='mean')
line.compensate_radiation_energy_loss()
tw6d = line.twiss(method='6d', radiation_analysis=True, radiation_integrals=True)


########################################################################
# %% 13. Calculate the initial machine parameters
########################################################################

initial_machine_parameters = get_machine_parameters(
    line, tw6d, MODEL, MODE, BEAM_BEAM, collision_ips=collision_ips)
machine_parameters = initial_machine_parameters

print('Initial machine parameters for', MODEL)
print_machine_parameters(initial_machine_parameters)


########################################################################
# %% 14. Set the sideband target and match tunes and chromaticities
########################################################################

errors.disable_error_families(line)

# Only the horizontal tune target moves. The other three targets come from the nominal 4D optics.
targets = nominal_targets.copy()
targets['qx'] = horizontal_sideband_target(nominal_targets['qx'], tw6d.qs, SIDEBAND)

match_tune_chroma(line, targets, tune_knobs, chromaticity_knobs)
line.compensate_radiation_energy_loss()

tw_matched = line.twiss(method='6d', radiation_analysis=True, radiation_integrals=True)
print_match_results(tw_matched, targets)
knobs.record_matched_settings(line)


########################################################################
# %% 15. Calculate the matched machine parameters
########################################################################

matched_beam_parameters = get_machine_parameters(
    line, tw_matched, MODEL, MODE, BEAM_BEAM, collision_ips=collision_ips)
machine_parameters = matched_beam_parameters

print('Matched machine parameters for', MODEL)
print_machine_parameters(matched_beam_parameters)


########################################################################
# %% 16. Install beam-beam lenses at the collision points
########################################################################

# Run once on a line without lenses. Installed lenses start at zero strength.
beam_beam_elements = []
if BEAM_BEAM['collisions']:
    beam_beam_elements = install_beam_beam_elements(
        line, matched_beam_parameters, BEAM_BEAM, ip_list=collision_ips)
    print('Beam-beam elements installed at zero strength:', *beam_beam_elements)


########################################################################
# %% 17. Ramp the beam-beam lenses and update bunch sizes
########################################################################

if BEAM_BEAM['collisions']:
    # The ramp updates bunch sizes on a copy of the matched parameters.
    ramp_beam_parameters = matched_beam_parameters.copy()
    beam_beam_beta_evolution, beam_beam_dynamic_parameters = update_beam_beam_following_dynamic_betas(
        line, ramp_beam_parameters, BEAM_BEAM, ip_list=collision_ips,
        beam_beam_strengths=BEAM_BEAM_STRENGTHS,
    )
    machine_parameters = ramp_beam_parameters
else:
    machine_parameters = matched_beam_parameters
    beam_beam_beta_evolution = None
    beam_beam_dynamic_parameters = None


########################################################################
# %% 18. Switch off the lenses and calculate the final optics
########################################################################

for name in beam_beam_elements:
    line[name].scale_strength = 0.

tw_final = line.twiss(method='6d', radiation_analysis=True, radiation_integrals=True)


########################################################################
# %% 19. Save the prepared lattice and machine parameters
########################################################################

if OUTPUT_FILE is not None:
    input_files = input_file_names(
        lattice=model_path,
        circuits=circuits_path,
        knobs=knobs_path,
        errors=errors_path,
        machine_parameters_input=machine_parameters_input_path(MODEL, MODE),
        magnet_bores=magnet_bores_path if magnet_bore_definitions is not None else None,
    )

    run_parameters = build_run_parameters(
        line, machine_parameters,
        model=MODEL, mode=MODE, line_name=line_name,
        input_files=input_files,
        collisions=BEAM_BEAM['collisions'],
        ramp=beam_beam_dynamic_parameters,
        matched_beam_parameters=matched_beam_parameters,
    )

    lattice_path, parameters_path = save_prepared_lattice(line, OUTPUT_FILE, run_parameters)
    print('Saved lattice:', lattice_path)
    print('Saved machine parameters:', parameters_path)
