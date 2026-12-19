"""FCC-ee correction with inspectable state and module-defined optimizers.

Inspect correction.optimizers, each optimizer.settings, and correction.last_accepted_twiss.
Each correction module computes its own metrics and checks its stopping goals;
correction.compute_metrics(tw) combines diagnostics from all modules.
Twiss is evaluated by correction and supplied to the optimizers explicitly.
Edit fccee_correction.correct_at_fixed_strengths to change the correction sequence.
The corrected line is saved to response_api_class/machine.json.
"""

from copy import copy
import xtrack as xt
from optics_tuning.workflows.correction_workflow import fccee_correction, prepare_reference, default_steps_r_matrix
from optics_tuning.corr_optics import default_optics_corr_settings
from optics_tuning.corr_orbit import default_orbit_corr_settings
from optics_tuning.corr_coupling import default_coupling_corr_settings
from optics_tuning.corr_tune import default_tune_corr_settings
from optics_tuning.corr_chromaticity import default_chromaticity_corr_settings
from optics_tuning.corr_second_order_chrom import default_second_order_chrom_settings
from shared.paths import project_root

# Settings
here = project_root
input_file = here / 'optics_tuning' / 'workflows' / 'fccee_z_lcc_correction_knobs.json'
output_dir = here / 'response_api_class'
# Full-ramp amplitude per error family. Set a family to zero to leave it off.
error_strengths = {
    'on_error_alignment': 1.,
    'on_error_field': 1.,
    'on_error_bpm': 1.,
    # 'on_error_survey': 1.,  # Enable for a prepared line with a tunnel survey.
}
target_error_fraction = 1.0
initial_increment = 0.0125
min_increment = 1e-5
max_increment = 0.10
steps_r_matrix = default_steps_r_matrix.copy()

# Independently configured correction modules.
optimizer_settings = dict(
    orbit=copy(default_orbit_corr_settings),
    optics=copy(default_optics_corr_settings),
    coupling=copy(default_coupling_corr_settings),
    tunes=copy(default_tune_corr_settings),
    chromaticity=copy(default_chromaticity_corr_settings),
    second_order_chrom=copy(default_second_order_chrom_settings),
)

# The reference and correction both use 4D optics with radiation off.
output_dir.mkdir(parents=True, exist_ok=True)
line = xt.load(input_file)
if 'on_error_girder' in line.vars:  # The original optics recipe has a separate support error.
    error_strengths['on_error_girder'] = 1.
line.configure_radiation(model=None)
reference_twiss = prepare_reference(
    line, delta_chrom=optimizer_settings['second_order_chrom'].delta_chrom,
    steps_r_matrix=steps_r_matrix)

# Build the optimizers from the shared reference.
correction = fccee_correction(
    line=line, reference_twiss=reference_twiss, error_strengths=error_strengths,
    intermediate_max_iterations=5, final_max_iterations=40,
    optimizer_settings=optimizer_settings, steps_r_matrix=steps_r_matrix)

# Increase errors and correct, then refine at the requested fraction
success = correction.run(
    target_error_fraction=target_error_fraction,
    initial_increment=initial_increment,
    min_increment=min_increment,
    max_increment=max_increment,
)

# Save the accepted machine, including a partial result after failure
full_correction = success and abs(correction.error_fraction - 1.) < 1e-12
output = output_dir / ('machine.json' if full_correction else 'partial.json')
line.metadata['error_ramp_fraction'] = correction.error_fraction
line.to_json(output, indent=None)
correction.log(f'Saved {output}')
correction.log('Finished')
if correction.correction_failed:
    raise RuntimeError(
        f'{correction.failure_reason}; stopped at {correction.error_fraction:g}. '
        f'Accepted machine saved in {output}'
    )
