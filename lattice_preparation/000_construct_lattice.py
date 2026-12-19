# %% 1. Imports
########################################################################

"""Prepare one or both FCC-ee beams for tuning studies. Run the cells in order."""

import sys
from pathlib import Path

import xtrack as xt

# Run as a script or start the interactive window in lattice_preparation/.
script_dir = Path(__file__).resolve().parent if '__file__' in globals() else Path.cwd()
if script_dir.name == 'lattice_preparation' and str(script_dir.parent) not in sys.path:
    sys.path.insert(0, str(script_dir.parent))

from lattice_preparation import beam_beam, errors, knobs, lattice_io
from lattice_preparation import circuits_and_families as circuits
from lattice_preparation import machine_parameters as machine
from shared import lattice_tools


########################################################################
# %% 2. User settings
########################################################################

model = 'LCC_108.4.0'
mode = 'z'  # 'z' or 't'
beam_selection = 'both'  # 'p' for clockwise positrons, 'e' for anticlockwise electrons, or 'both'.
local_model = None  # None uses the ACC-model tag. A local checkout or saved JSON also works.
# Separate beam files: local_model = {'p': 'positron.json', 'e': 'electron.json'}.
output_file = 'prepared_lattice.json.gz'  # .json also works. None skips saving.

# Select the dictionaries to keep in the saved JSON. The working line and HTML keep all of them.
save_metadata = {
    'magnets_by_family': True,
    'correction_knobs': True,
    'tuning_errors': True,
    'nominal_fields': True,
}

# Errors
error_seed = 12345
survey_seed = None  # Optional survey seed (0–49) or local .coo file

# Tune and chromaticity knobs can each use 'additive' or 'scale'.
tune_type = 'additive'
chromaticity_type = 'additive'
sideband = 0.2  # Fraction of Qs above the lower sideband. None keeps the rounded 6D Qx.

# Beam–beam
beam_beam_settings = dict(
    collisions=True,
    ips=['ipa', 'ipd', 'ipg', 'ipj'],
    half_xing_angle=15e-3,  # Half crossing angle [rad].
    xing_plane=0,  # Crossing plane [rad], 0 for horizontal.
    num_slices=251,
    binning_mode='unicharge',
    beamstrahlung_on=True,
)
# None selects 50% then 100% for two Z lines, 100% otherwise. Set a list to override.
beam_beam_strengths = None
beam_beam_strength_resolution = 0.025  # Stop refining a failed step within 2.5 percentage points.


########################################################################
# %% 3. Load the lattice and select the beam lines
########################################################################

if beam_selection not in ('p', 'e', 'both'):
    raise ValueError("beam_selection must be 'p', 'e' or 'both'")
beam, opposing_beam = ('e', 'p') if beam_selection == 'e' else ('p', 'e')

local_path = local_model.get(beam) if isinstance(local_model, dict) else local_model
if local_model is not None and not local_path:
    raise ValueError(f'local_model needs a lattice for the selected beam {beam!r}')

model_path, strengths_path = lattice_io.get_model_paths(model, mode, local_path)
loaded_model = xt.load(model_path)
if strengths_path is not None:
    loaded_model.vars.load(strengths_path)

line, line_name = lattice_io.get_line(loaded_model, mode, beam)
opposing_beam_line, opposing_beam_line_name, opposing_beam_input_files = lattice_io.load_opposing_beam_model(
    loaded_model, model, mode, opposing_beam, local_model=local_model,
    prepare_both=(beam_selection == 'both'), collisions=beam_beam_settings['collisions'])

inputs = lattice_io.lattice_inputs(
    beam, line_name, model_path, strengths_path, opposing_beam_line_name, opposing_beam_input_files)


########################################################################
# %% 4. Locate the model definition files
########################################################################

model_definitions_dir = lattice_io.create_model_folders(model, mode)

circuits_path = circuits.circuit_catalogue_path(model, mode, beam)
opposing_beam_circuits_path = circuits.circuit_catalogue_path(model, mode, opposing_beam)

magnet_bores_path = model_definitions_dir / f'circuits/fccee_{mode}_magnet_bores.yaml'
knobs_path = lattice_io.local_definition_path(model, mode, 'knobs')
errors_path = lattice_io.local_definition_path(model, mode, 'errors')


########################################################################
# %% 5. Download and read the circuit definitions
########################################################################

# Skip the downloads to use the local catalogues.
circuits.get_circuits(model, mode, beam)
if opposing_beam_line is not None:
    circuits.get_circuits(model, mode, opposing_beam)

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
    line, line_name, magnet_bore_definitions, mode=mode, beam=beam)

opposing_beam_bores = None
if opposing_beam_line is not None:
    opposing_beam_sections = circuits.build_sections(opposing_beam_line)
    if set(opposing_beam_sections['collision_points']) != set(sections['collision_points']):
        raise ValueError('The two lines must contain the same collision IPs')
    opposing_beam_magnets = circuits.group_magnets_by_family(
        opposing_beam_line, opposing_beam_catalogue, opposing_beam_sections)
    opposing_beam_bores = circuits.build_magnet_bore_mapping(
        opposing_beam_line, opposing_beam_line_name, magnet_bore_definitions,
        mode=mode, beam=opposing_beam)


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
    errors_path=errors_path, seed=error_seed, survey_seed=survey_seed)
if opposing_beam_line is not None:
    errors.install_static_errors(
        opposing_beam_line, error_definitions, opposing_beam_magnets, opposing_beam_bores,
        errors_path=errors_path, seed=error_seed, survey_seed=survey_seed)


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
    line, tw6d, model, mode, beam_beam_settings)
machine_parameters = initial_machine_parameters

print('Initial machine parameters for', line_name)
machine.print_machine_parameters(initial_machine_parameters)
if opposing_beam_line is not None:
    opposing_beam_initial_parameters = machine.get_machine_parameters(
        opposing_beam_line, opposing_beam_tw6d, model, mode, beam_beam_settings)


########################################################################
# %% 13. Match tunes and chromaticities using the tapered 6D optics
########################################################################

targets = lattice_tools.tune_chroma_targets(tw6d)
if sideband is not None:
    targets['qx'] = lattice_tools.horizontal_sideband_target(tw6d.qx, tw6d.qs, sideband)

tw_matched = knobs.match_tune_and_chroma(
    line, targets, tune_knobs, chromaticity_knobs)

if opposing_beam_line is not None:
    opposing_beam_targets = lattice_tools.tune_chroma_targets(opposing_beam_tw6d)
    if sideband is not None:
        opposing_beam_targets['qx'] = lattice_tools.horizontal_sideband_target(
            opposing_beam_tw6d.qx, opposing_beam_tw6d.qs, sideband)

    opposing_beam_tw_matched = knobs.match_tune_and_chroma(
        opposing_beam_line, opposing_beam_targets, opposing_beam_tune_knobs,
        opposing_beam_chroma_knobs)


########################################################################
# %% 14. Calculate the matched machine parameters
########################################################################

matched_beam_parameters = machine.get_machine_parameters(
    line, tw_matched, model, mode, beam_beam_settings)
machine_parameters = matched_beam_parameters

opposing_beam_parameters = None
if opposing_beam_line is not None:
    opposing_beam_parameters = machine.get_machine_parameters(
        opposing_beam_line, opposing_beam_tw_matched, model, mode, beam_beam_settings)


########################################################################
# %% 15. Install beam-beam lenses at zero strength
########################################################################

beam_beam_elements = []

if beam_beam_settings['collisions']:
    if opposing_beam_line is None:
        print('Single-beam input: using the reversed-line approximation for collisions.')
        beam_beam_elements = beam_beam.install_beam_beam_elements(
            line, matched_beam_parameters, beam_beam_settings)

    else:
        # Express the opposing bunch in the tracked beam's frame.
        beam_beam_elements = beam_beam.install_beam_beam_elements(
            line, opposing_beam_parameters, beam_beam_settings,
            strong_beam_twiss=opposing_beam_tw_matched.reverse())

        beam_beam.install_beam_beam_elements(
            opposing_beam_line, matched_beam_parameters, beam_beam_settings,
            strong_beam_twiss=tw_matched.reverse())


########################################################################
# %% 16. Ramp the beam-beam lenses
########################################################################

if beam_beam_settings['collisions']:
    ramp_strengths = beam_beam_strengths
    if ramp_strengths is None:
        ramp_strengths = [0.5, 1.0] if mode == 'z' and opposing_beam_line is not None else [1.0]

    beta_history, ramp_result = beam_beam.ramp_lenses(
        line, matched_beam_parameters, beam_beam_settings,
        opposing_beam_line=opposing_beam_line,
        opposing_beam_parameters=opposing_beam_parameters,
        beam_beam_strengths=ramp_strengths,
        strength_resolution=beam_beam_strength_resolution,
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
if beam_selection == 'both':
    opposing_beam_tw_final = opposing_beam_line.twiss(
        method='6d', radiation_analysis=True, radiation_integrals=True)


########################################################################
# %% 18. Save the prepared lattice, machine parameters and metadata report
########################################################################

if output_file is not None:
    outputs = {beam: (line, matched_beam_parameters, machine_parameters)}
    if beam_selection == 'both':
        outputs[opposing_beam] = (
            opposing_beam_line, opposing_beam_parameters, opposing_beam_final_parameters)

    records = lattice_io.build_run_parameters(outputs, model, mode, inputs, ramp_result)
    saved_paths = lattice_io.save_prepared_lattices(output_file, records, save_metadata=save_metadata)
    lattice_path, parameters_path = saved_paths[beam]
    metadata_path = lattice_path.with_name(lattice_io.metadata_report_name(output_file))
    for lattice_file, parameter_file in saved_paths.values():
        print('Saved lattice:', lattice_file)
        print('Saved machine parameters:', parameter_file)
    print('Saved full metadata report:', metadata_path)
