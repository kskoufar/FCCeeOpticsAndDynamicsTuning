# %% 1. Imports
########################################################################

"""Prepare one or both FCC-ee beams for tuning studies. Run the cells in order."""

import sys

import xtrack as xt

import lattice_io
import circuits_and_families as circuits
import knobs
import errors
import machine_parameters as machine
import beam_beam

# Make shared/ importable when running cells from lattice_preparation/.
if str(lattice_io.PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(lattice_io.PROJECT_ROOT))
from shared import lattice_tools


########################################################################
# %% 2. User settings
########################################################################

MODEL = 'LCC_108.4.0'
MODE = 'z'  # 'z' or 't'
BEAM = 'both'  # 'p' for clockwise positrons, 'e' for anticlockwise electrons, or 'both'.
LOCAL_MODEL = None  # None uses the ACC-model tag. A local checkout or saved JSON also works.
# Separate beam files: LOCAL_MODEL = {'p': 'positron.json', 'e': 'electron.json'}.
OUTPUT_FILE = 'prepared_lattice.json.gz'  # .json also works. None skips saving.

# Select the dictionaries to keep in the saved JSON. The working line and HTML keep all of them.
SAVE_METADATA = {
    'magnets_by_family': True,
    'correction_knobs': True,
    'tuning_errors': True,
    'nominal_fields': True,
}

# Errors
ERROR_SEED = 12345
SURVEY_SEED = None  # Optional survey seed (0–49) or local .coo file

# Tune and chromaticity knobs can each use 'additive' or 'scale'.
tune_type = 'additive'
chromaticity_type = 'additive'
SIDEBAND = 0.2  # Fraction of Qs above the lower sideband. None keeps the rounded 6D Qx.

# Beam–beam
BEAM_BEAM = dict(
    collisions=True,
    ips=['ipa', 'ipd', 'ipg', 'ipj'],
    half_xing_angle=15e-3,  # Half crossing angle [rad].
    xing_plane=0,  # Crossing plane [rad], 0 for horizontal.
    num_slices=251,
    binning_mode='unicharge',
    beamstrahlung_on=True,
)
# None selects 50% then 100% for two Z lines, 100% otherwise. Set a list to override.
BEAM_BEAM_STRENGTHS = None
BEAM_BEAM_STRENGTH_RESOLUTION = 0.025  # Stop refining a failed step within 2.5 percentage points.


########################################################################
# %% 3. Load the lattice and select the beam lines
########################################################################

if BEAM not in ('p', 'e', 'both'):
    raise ValueError("BEAM must be 'p', 'e' or 'both'")
beam, opposing_beam = ('e', 'p') if BEAM == 'e' else ('p', 'e')

local_path = LOCAL_MODEL.get(beam) if isinstance(LOCAL_MODEL, dict) else LOCAL_MODEL
if LOCAL_MODEL is not None and not local_path:
    raise ValueError(f'LOCAL_MODEL needs a lattice for the selected beam {beam!r}')

model_path, strengths_path = lattice_io.get_model_paths(MODEL, MODE, local_path)
loaded_model = xt.load(model_path)
if strengths_path is not None:
    loaded_model.vars.load(strengths_path)

line, line_name = lattice_io.get_line(loaded_model, MODE, beam)
opposing_beam_line, opposing_beam_line_name, opposing_beam_input_files = lattice_io.load_opposing_beam_model(
    loaded_model, MODEL, MODE, opposing_beam, local_model=LOCAL_MODEL,
    prepare_both=(BEAM == 'both'), collisions=BEAM_BEAM['collisions'])

inputs = lattice_io.LatticeInputs(
    beam, line_name, model_path, strengths_path, opposing_beam_line_name, opposing_beam_input_files)


########################################################################
# %% 4. Locate the model definition files
########################################################################

model_definitions_dir = lattice_io.create_model_folders(MODEL, MODE)

circuits_path = circuits.circuit_catalogue_path(MODEL, MODE, beam)
opposing_beam_circuits_path = circuits.circuit_catalogue_path(MODEL, MODE, opposing_beam)

magnet_bores_path = model_definitions_dir / f'circuits/fccee_{MODE}_magnet_bores.yaml'
knobs_path = lattice_io.local_definition_path(MODEL, MODE, 'knobs')
errors_path = lattice_io.local_definition_path(MODEL, MODE, 'errors')


########################################################################
# %% 5. Download and read the circuit definitions
########################################################################

# Skip the downloads to use the local catalogues.
circuits.get_circuits(MODEL, MODE, beam)
if opposing_beam_line is not None:
    circuits.get_circuits(MODEL, MODE, opposing_beam)

catalogue = inputs.read_yaml('circuits', circuits_path, beam=beam)
opposing_beam_catalogue = None
if opposing_beam_line is not None:
    opposing_beam_catalogue = inputs.read_yaml(
        'circuits', opposing_beam_circuits_path, beam=opposing_beam)

magnet_bore_definitions = inputs.read_yaml('magnet_bores', magnet_bores_path, optional=True)


########################################################################
# %% 6. Identify sections, group magnets and map magnet bores
########################################################################

sections = circuits.build_sections(line)
magnets_by_family = circuits.group_magnets_by_family(line, catalogue, sections)
magnet_bore_mapping = circuits.build_magnet_bore_mapping(
    line, line_name, magnet_bore_definitions, mode=MODE, beam=beam)

opposing_beam_bores = None
if opposing_beam_line is not None:
    opposing_beam_sections = circuits.build_sections(opposing_beam_line)
    if set(opposing_beam_sections['COLLISION_POINTS']) != set(sections['COLLISION_POINTS']):
        raise ValueError('The two lines must contain the same collision IPs')
    opposing_beam_magnets = circuits.group_magnets_by_family(
        opposing_beam_line, opposing_beam_catalogue, opposing_beam_sections)
    opposing_beam_bores = circuits.build_magnet_bore_mapping(
        opposing_beam_line, opposing_beam_line_name, magnet_bore_definitions,
        mode=MODE, beam=opposing_beam)


########################################################################
# %% 7. Inspect the 4D optics before tapering (optional)
########################################################################

# For a local line, choose its error, correction and lens settings before this measurement.
# errors.disable_error_families(line)
# knobs.disable_correction_knobs(line)
line.configure_radiation(model=None)
tw4d = line.twiss(method='4d')

if opposing_beam_line is not None:
    opposing_beam_line.configure_radiation(model=None)
    opposing_beam_tw4d = opposing_beam_line.twiss(method='4d')


########################################################################
# %% 8. Install ring, IP and optional custom knobs
########################################################################

knob_definitions = inputs.read_yaml('knobs', knobs_path) or {}

tune_knobs, chromaticity_knobs = knobs.install_correction_knobs(
    line, knob_definitions, tune_type=tune_type, chromaticity_type=chromaticity_type)
if opposing_beam_line is not None:
    opposing_beam_tune_knobs, opposing_beam_chroma_knobs = knobs.install_correction_knobs(
        opposing_beam_line, knob_definitions,
        tune_type=tune_type, chromaticity_type=chromaticity_type)


# region Optional IP calibration examples (run on the study optics)
# Set the study errors and lens strengths first. Start with the selected knobs off.
# knobs.match_ip_dy_knob(line, knob_definitions, ip='ipd')
# knobs.match_ip_dpy_knob(line, knob_definitions, ip='ipd')
# knobs.match_ip_f1001_real_knob(line, knob_definitions, ip='ipa')
# knobs.match_ip_f1001_imag_knob(line, knob_definitions, ip='ipa')
# knobs.match_ip_f1010_real_knob(line, knob_definitions, ip='ipd')
# knobs.match_ip_f1010_imag_knob(line, knob_definitions, ip='ipd')
# knobs.match_ip_ax_knob(line, knob_definitions, ip='ipd')
# knobs.match_ip_ay_knob(line, knob_definitions, ip='ipd')

# Joint calibration of dy, dpy, Re(f1001) and Im(f1001).
# knobs.match_ip_knobs(line, knob_definitions, ip='ipd')

# After calibration, request a +20 µm change in IPD vertical dispersion.
# line['ipd_dy_corr'] = 20e-6
# line['on_ip_dy_corr'] = 1.
# endregion


########################################################################
# %% 9. Install static errors and the optional tunnel survey
########################################################################

error_definitions = inputs.read_yaml('errors', errors_path)

# Reuse a complete saved realization. The underlying installers can also add new contributions.
sampled_errors = errors.install_static_errors(
    line, error_definitions, magnets_by_family, magnet_bore_mapping,
    errors_path=errors_path, seed=ERROR_SEED, survey_seed=SURVEY_SEED)
if opposing_beam_line is not None:
    errors.install_static_errors(
        opposing_beam_line, error_definitions, opposing_beam_magnets, opposing_beam_bores,
        errors_path=errors_path, seed=ERROR_SEED, survey_seed=SURVEY_SEED)


########################################################################
# %% 10. Install optional fields induced by skew trim coils
########################################################################

# The sextupole coupling trim drives the induced b1 and a4 fields.
sextupole_trim_summary = errors.install_sextupole_trim_errors(
    line, error_definitions, magnets_by_family)
if opposing_beam_line is not None:
    errors.install_sextupole_trim_errors(
        opposing_beam_line, error_definitions, opposing_beam_magnets)


########################################################################
# %% 11. Enable radiation and calculate the 6D optics
########################################################################

tw6d = lattice_tools.radiation_optics(line)
if opposing_beam_line is not None:
    opposing_beam_tw6d = lattice_tools.radiation_optics(opposing_beam_line)


########################################################################
# %% 12. Calculate the initial machine parameters
########################################################################

initial_machine_parameters = machine.get_machine_parameters(
    line, tw6d, MODEL, MODE, BEAM_BEAM)
machine_parameters = initial_machine_parameters

print('Initial machine parameters for', line_name)
machine.print_machine_parameters(initial_machine_parameters)
if opposing_beam_line is not None:
    opposing_beam_initial_parameters = machine.get_machine_parameters(
        opposing_beam_line, opposing_beam_tw6d, MODEL, MODE, BEAM_BEAM)


########################################################################
# %% 13. Match tunes and chromaticities using the tapered 6D optics
########################################################################

targets = lattice_tools.tune_chroma_targets(tw6d)
if SIDEBAND is not None:
    targets['qx'] = lattice_tools.horizontal_sideband_target(tw6d.qx, tw6d.qs, SIDEBAND)

tw_matched = knobs.match_tune_and_chroma(
    line, targets, tune_knobs, chromaticity_knobs)

if opposing_beam_line is not None:
    opposing_beam_targets = lattice_tools.tune_chroma_targets(opposing_beam_tw6d)
    if SIDEBAND is not None:
        opposing_beam_targets['qx'] = lattice_tools.horizontal_sideband_target(
            opposing_beam_tw6d.qx, opposing_beam_tw6d.qs, SIDEBAND)

    opposing_beam_tw_matched = knobs.match_tune_and_chroma(
        opposing_beam_line, opposing_beam_targets, opposing_beam_tune_knobs,
        opposing_beam_chroma_knobs)


########################################################################
# %% 14. Calculate the matched machine parameters
########################################################################

matched_beam_parameters = machine.get_machine_parameters(
    line, tw_matched, MODEL, MODE, BEAM_BEAM)
machine_parameters = matched_beam_parameters

opposing_beam_parameters = None
if opposing_beam_line is not None:
    opposing_beam_parameters = machine.get_machine_parameters(
        opposing_beam_line, opposing_beam_tw_matched, MODEL, MODE, BEAM_BEAM)


########################################################################
# %% 15. Install beam-beam lenses at zero strength
########################################################################

beam_beam_elements = []

if BEAM_BEAM['collisions']:
    if opposing_beam_line is None:
        print('Single-beam input: using the reversed-line approximation for collisions.')
        beam_beam_elements = beam_beam.install_beam_beam_elements(
            line, matched_beam_parameters, BEAM_BEAM)

    else:
        # Express the opposing bunch in the tracked beam's frame.
        beam_beam_elements = beam_beam.install_beam_beam_elements(
            line, opposing_beam_parameters, BEAM_BEAM,
            strong_beam_twiss=opposing_beam_tw_matched.reverse())

        beam_beam.install_beam_beam_elements(
            opposing_beam_line, matched_beam_parameters, BEAM_BEAM,
            strong_beam_twiss=tw_matched.reverse())


########################################################################
# %% 16. Ramp the beam-beam lenses
########################################################################

if BEAM_BEAM['collisions']:
    ramp_strengths = BEAM_BEAM_STRENGTHS
    if ramp_strengths is None:
        ramp_strengths = [0.5, 1.0] if MODE == 'z' and opposing_beam_line is not None else [1.0]

    beta_history, ramp_result = beam_beam.ramp_lenses(
        line, matched_beam_parameters, BEAM_BEAM,
        opposing_beam_line=opposing_beam_line,
        opposing_beam_parameters=opposing_beam_parameters,
        beam_beam_strengths=ramp_strengths,
        strength_resolution=BEAM_BEAM_STRENGTH_RESOLUTION,
    )

    machine_parameters = ramp_result['beam_parameters']
    opposing_beam_final_parameters = ramp_result.get('opposing_beam_parameters')

else:
    machine_parameters = matched_beam_parameters
    opposing_beam_final_parameters = opposing_beam_parameters
    ramp_strengths = None
    beta_history = None
    ramp_result = None


########################################################################
# %% 17. Switch off the lenses and calculate the final optics
########################################################################

for name in beam_beam_elements:
    line[name].scale_strength = 0.
    if opposing_beam_line is not None:
        opposing_beam_line[name].scale_strength = 0.

tw_final = line.twiss(method='6d', radiation_analysis=True, radiation_integrals=True)
if BEAM == 'both':
    opposing_beam_tw_final = opposing_beam_line.twiss(
        method='6d', radiation_analysis=True, radiation_integrals=True)


########################################################################
# %% 18. Save the prepared lattice, machine parameters and metadata report
########################################################################

if OUTPUT_FILE is not None:
    outputs = {beam: (line, matched_beam_parameters, machine_parameters)}
    if BEAM == 'both':
        outputs[opposing_beam] = (
            opposing_beam_line, opposing_beam_parameters, opposing_beam_final_parameters)

    records = lattice_io.build_run_parameters(outputs, MODEL, MODE, inputs, ramp_result)
    saved_paths = lattice_io.save_prepared_lattices(OUTPUT_FILE, records, save_metadata=SAVE_METADATA)
    lattice_path, parameters_path = saved_paths[beam]
    metadata_path = lattice_path.with_name(lattice_io.metadata_report_name(OUTPUT_FILE))
    for lattice_file, parameter_file in saved_paths.values():
        print('Saved lattice:', lattice_file)
        print('Saved machine parameters:', parameter_file)
    print('Saved full metadata report:', metadata_path)
