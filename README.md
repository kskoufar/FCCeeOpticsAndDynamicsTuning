# FCCeeOpticsAndDynamicsTuning

An Xsuite toolkit for preparing FCC-ee lattices and studying optics and performance tuning. The current
worked example uses the LCC_107.0.3 Z positron lattice.

Run the constructor from the repository root with an Xsuite environment active.

```sh
python lattice_preparation/000_construct_lattice.py
```

For VS Code use the numbered cells with `lattice_preparation` as the Interactive Window working directory.
The constructor reads knob and error definitions from the local checkout. Each release tag records
the definitions at the same filenames. The default run saves the prepared line and run parameters
under `prepared_lattices/LCC_107.0.3/z/`.
See the [project guide](PROJECT_CONTEXT.md) for inputs, dependencies, error and knob conventions, study
workflows and known limitations.

- [Z error definitions and tolerances](model_definitions/LCC_107.0.3/z/errors/fccee_z_errors.yaml)
- [Z knob definitions and weights](model_definitions/LCC_107.0.3/z/knobs/fccee_z_knobs.yaml)
- [Source and decision record](PROJECT_HISTORY.md) · [Agent instructions](AGENTS.md)
