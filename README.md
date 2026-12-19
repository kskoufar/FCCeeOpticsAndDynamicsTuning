# FCCeeOpticsAndDynamicsTuning

Use a prepared FCC-ee lattice in Xsuite or build one from the `LCC_108.4.0` model.
Each operating point includes a positron ring (`p`), an electron ring (`e`) and a
machine-parameter file for each beam.

## Model definitions

| Operating point | Energy per beam | Prepared lines and parameters | Offline metadata | Model definitions |
| --- | ---: | --- | --- | --- |
| Z | 45.6 GeV | [Z files](prepared_lattices/LCC_108.4.0/z/) | [Z report](prepared_lattices/LCC_108.4.0/z/fccee_lattice_metadata.html) | [Knobs](model_definitions/LCC_108.4.0/z/knobs/fccee_z_knobs.yaml) · [Errors](model_definitions/LCC_108.4.0/z/errors/fccee_z_errors.yaml) |
| T | 182.5 GeV | [T files](prepared_lattices/LCC_108.4.0/t/) | [T report](prepared_lattices/LCC_108.4.0/t/fccee_lattice_metadata.html) | [Knobs](model_definitions/LCC_108.4.0/t/knobs/fccee_t_knobs.yaml) · [Errors](model_definitions/LCC_108.4.0/t/errors/fccee_t_errors.yaml) |

Open the local HTML report in a browser and select the beam to inspect magnets, knobs and errors.

## Python environment

In an active Python environment, install the packages used by the constructor and study examples.

```sh
python -m pip install xsuite numpy scipy mpmath pandas pyyaml openpyxl
```

Run the examples from the repository root. See the [environment notes](PROJECT_CONTEXT.md#run-and-environment)
for optional packages, interactive use and tests.

## Use a prepared lattice

Select the same mode and beam for both files. This example loads the Z positron line.

```python
from pathlib import Path

import xtrack as xt
import yaml

mode, beam = 'z', 'p'  # 'z' or 't', 'p' or 'e'
folder = Path('prepared_lattices/LCC_108.4.0') / mode
line = xt.load(folder / f'prepared_lattice_{beam}.json.gz')
parameters = yaml.safe_load((folder / f'prepared_machine_parameters_{beam}.yaml').read_text())
assert parameters['line_name'] == f'{mode}_{beam}'

print(parameters['line_name'], parameters['beam_parameters']['bunch_length'] * 1e3, 'mm')
```

**The saved lenses are off.** The four reference YAML files give the colliding bunch parameters
at 100% beam–beam strength in `beam_parameters`. Use `matched_beam_parameters` for the state
before the ramp. The [save and reload guide](PROJECT_CONTEXT.md#save-and-reload) explains the
metadata and how to inspect the installed settings.

## Run the constructor

**The default run replaces both beams’ reference files and the HTML report for the selected mode.**
The default mode is Z. To keep the reference files, open
[000_construct_lattice.py](lattice_preparation/000_construct_lattice.py) and set the output in cell 2.
Use `output_file = 'study.json.gz'` for separate files or `output_file = None` to work in memory.

In the same cell, select `mode = 'z'` or `'t'` and `beam_selection = 'p'`, `'e'` or `'both'`.
In VS Code, start the Interactive Window in `lattice_preparation` and run the numbered cells in order.
To run the whole script with its saved settings, use

```sh
python lattice_preparation/000_construct_lattice.py
```

The constructor downloads missing ACC-model inputs and refreshes the circuit catalogues.
Set `local_model` to the path of a local checkout or a saved line. See the
[input guide](PROJECT_CONTEXT.md#model-definitions-and-versioning) for separate beam files and local catalogues.

<details>
<summary>Constructor steps by cell number</summary>

| Cells | What they prepare |
| --- | --- |
| 1–7 | Load each beam and its circuit catalogue. Group the magnets. Cell 7 is an optional 4D optics check. |
| 8–10 | Install ring, IP and optional custom knobs, then magnet misalignments, BPM offsets and magnetic field errors. Arc sextupoles follow their quadrupoles with a relative alignment error. The survey and trim-coil response are optional. |
| 11–14 | Compensate radiation losses and apply tapering. Use each beam’s 6D optics for its tune, chromaticity and sideband targets. Calculate machine parameters before and after matching. |
| 15–18 | Install and ramp the beam–beam lenses when collisions are enabled. Switch the lenses off for the final optics and save each requested beam. |

</details>

## Studies and references

- [Constructor workflow](PROJECT_CONTEXT.md#constructor-workflow) lists the 18 cells and the quantities to inspect.
- Run the experimental [off-momentum injection](injection_tuning/000_injection.py) cells from
  `injection_tuning`. The reference Z orbit fails the septum clearance check in cell 5.
  For T, supply the incoming bunch parameters in cell 2.
  Read the [study limitations](PROJECT_CONTEXT.md#off-momentum-injection) before interpreting tracking.
- See [correction and performance studies](PROJECT_CONTEXT.md#correction-and-performance-studies) for the separate workflows.
- The [project guide](PROJECT_CONTEXT.md) covers current physics conventions and validation.
  The [decision and source record](PROJECT_HISTORY.md) contains the inputs and detailed comparisons.
