"""Save the optics workflow input using knobs already installed in preparation.

The input must already contain all correction knobs used by the workflow.
This legacy entry only completes the switch record and saves the line for 002.
No knob installation or correction is performed here.
"""

from pathlib import Path
import argparse

import xtrack as xt

here = Path(__file__).resolve().parent
input_file = here / 'fccee_z_lcc_errors.json'
output_file = here / 'fccee_z_lcc_correction_knobs.json'

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument('--input', type=Path, default=input_file)
parser.add_argument('--output', type=Path, default=output_file)
args = parser.parse_args()
input_file, output_file = args.input, args.output

# Load the lattice with its controls already installed.
loaded = xt.load(input_file)
line = loaded if isinstance(loaded, xt.Line) else loaded.fccee_p_ring

# Complete the workflow switch record using the existing controls.
circuits = line.metadata['correction_knobs']
for group, switch in dict(optics='on_corr_optics', coupling='on_coupling_corr',
                          tunes='on_tune_corr').items():
    if switch in line.vars:
        circuits['switches'].setdefault(group, switch)

line.to_json(output_file)
print('Saved', output_file)
