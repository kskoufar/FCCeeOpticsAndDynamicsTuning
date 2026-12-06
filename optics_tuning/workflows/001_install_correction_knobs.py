"""Save the optics workflow input using knobs already installed in preparation.

The input must already contain all correction knobs and the nonlinear switch.
This legacy entry only completes the switch record and saves the line for 002.
No knob installation or correction is performed here.
"""

from pathlib import Path
import argparse

import xtrack as xt

HERE = Path(__file__).resolve().parent
INPUT = HERE / 'fccee_z_lcc_errors.json'
OUTPUT = HERE / 'fccee_z_lcc_correction_knobs.json'

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument('--input', type=Path, default=INPUT)
parser.add_argument('--output', type=Path, default=OUTPUT)
args = parser.parse_args()
INPUT, OUTPUT = args.input, args.output

# Load the lattice with its controls already installed.
loaded = xt.load(INPUT)
line = loaded if isinstance(loaded, xt.Line) else loaded.fccee_p_ring

# Complete the workflow switch record using the existing controls.
circuits = line.metadata['correction_knobs']
for group, switch in dict(optics='on_corr_optics', coupling='on_coupling_corr',
                          tunes='on_tune_corr').items():
    if switch in line.vars:
        circuits['switches'].setdefault(group, switch)

line.to_json(OUTPUT)
print('Saved', OUTPUT)
