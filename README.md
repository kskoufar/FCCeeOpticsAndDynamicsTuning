# FCCeeOpticsAndDynamicsTuning

Prepare the FCC-ee collider for optics and performance studies in Xsuite. The constructor supports the Z and top operating points of `LCC_108.4.0` for positrons, electrons or both beams.

## Use a prepared lattice

The [Z](prepared_lattices/LCC_108.4.0/z/) and [T](prepared_lattices/LCC_108.4.0/t/) folders each contain a lattice and a machine-parameter YAML for positrons (`p`) and electrons (`e`). From the repository root, load a line directly with Xtrack.

```python
import xtrack as xt

line = xt.load('prepared_lattices/LCC_108.4.0/z/prepared_lattice_p.json.gz')
```

## Run the constructor

Open [000_construct_lattice.py](lattice_preparation/000_construct_lattice.py) in VS Code and run its numbered cells in order. Use `lattice_preparation` as the Interactive Window working directory. To run the same file from the repository root with an Xsuite environment active, use

```sh
python lattice_preparation/000_construct_lattice.py
```

In cell 2, choose `MODE = 'z'` or `'t'` and `BEAM = 'p'`, `'e'` or `'both'`. The default prepares both beams at Z. The constructor downloads missing ACC-model geometry and strengths. To use a local checkout or a saved line, set `LOCAL_MODEL` to its path.

| Cells | What they prepare |
| --- | --- |
| 1–7 | Load each beam and its circuit catalogue. Group the magnets. Cell 7 is an optional 4D optics check. |
| 8–10 | Install ring, IP and optional custom knobs, then magnet misalignments, BPM offsets and magnetic field errors. Arc sextupoles follow their quadrupoles with a relative alignment error. The survey and trim-coil response are optional. |
| 11–14 | Compensate radiation losses and apply tapering. Use each beam’s 6D optics for its tune, chromaticity and sideband targets. Calculate machine parameters before and after matching. |
| 15–18 | Install and ramp the beam–beam lenses when collisions are enabled. Switch the lenses off for the final optics and save each requested beam. |

## Model definitions

| Mode | Installation recipes |
| --- | --- |
| Z | [Knobs](model_definitions/LCC_108.4.0/z/knobs/fccee_z_knobs.yaml) · [Errors](model_definitions/LCC_108.4.0/z/errors/fccee_z_errors.yaml) |
| T | [Knobs](model_definitions/LCC_108.4.0/t/knobs/fccee_t_knobs.yaml) · [Errors](model_definitions/LCC_108.4.0/t/errors/fccee_t_errors.yaml) |

The default two-beam run replaces the local reference files for the selected mode. In cell 2, set `OUTPUT_FILE = 'study.json.gz'` to save a separate study or `OUTPUT_FILE = None` to work in memory.

The [project guide](PROJECT_CONTEXT.md) describes the physics conventions, knob calibrations, error coverage and open questions. The [source record](PROJECT_HISTORY.md) identifies the inputs used for this implementation.
