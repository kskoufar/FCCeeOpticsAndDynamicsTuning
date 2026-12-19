"""Install the static errors of K. Andre et al., 2 July 2026, slide 7.

Run with Xsuite installed (pip install xsuite). Output includes deferred expressions,
the seed, sampled errors, and BPM alignment variable names.
"""
from pathlib import Path

import xtrack as xt

from optics_tuning.error_recipe import install_errors, get_bpm_alignment


here = Path(__file__).resolve().parent
input_file = here / 'fccee_z_lcc.json'
output_file = here / 'fccee_z_lcc_errors.json'
seed = 12345

env = xt.load(input_file)
line = env.fccee_p_ring
# Keep the input lattice's tracking models and integration settings.
line.configure_radiation(model=None)
install_errors(line, seed=seed)
env.to_json(output_file)
print(f'Saved {output_file}')
print(line.metadata['tuning_errors']['counts'])

# Each error family starts off. Enable the families needed for the study.
# env['on_error_alignment'] = 1              # mechanical magnet alignment
# env['on_error_girder'] = 1                 # common support offsets
# env['on_error_field'] = 1                  # includes magnetic-centre errors
# env['on_error_bpm'] = 1                    # residual post-BBA offsets/roll
#
# Within an enabled family, individual contributions can be disabled.
# env['on_error_field_k1s'] = 0              # all skew quadrupole field errors
# env['on_error_arc_quad_b2'] = 0            # arc quadrupole gradient errors
# env['on_error_random'] = 0                 # retain only systematic errors
#
# BPMs are markers, so their alignment is supplied to the correction algorithm:
# alignment = get_bpm_alignment(line)         # evaluate after changing knobs
# correction = line.correct_trajectory(
#     twiss_table=twiss_reference, monitor_alignment=alignment, run=False)
