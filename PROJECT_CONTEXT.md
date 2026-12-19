# FCC-ee optics and dynamics tuning

## Scope and current state

The [constructor](lattice_preparation/000_construct_lattice.py) prepares the `LCC_108.4.0`
Z and T rings for positrons and electrons. The [README](README.md#use-a-prepared-lattice)
shows how to load a line with its matching YAML. Each of the four reference lines has
four inactive lenses. Its YAML retains the bunch sizes from a converged 100% collision ramp.

| Task | Where to look |
| --- | --- |
| Run a cell or find a helper | [Environment](#run-and-environment) · [Cells 1–18](#constructor-workflow) · [Modules](#where-to-edit-the-constructor-helpers) |
| Select the input and identify magnets | [Model files](#model-definitions-and-versioning) · [Circuits and bores](#circuits-magnet-bores-and-magnets-by-family) |
| Install or calibrate knobs | [Knob definitions](#knobs) · [IP calibration](#ip-calibration) · [Dispersion](#ip-dispersion) · [Waists](#ip-waists) · [Coupling](#ip-coupling) |
| Inspect installed errors | [Manufacturing fields](#errors) · [Arc and DS alignment](#arc-and-ds-alignment) · [Survey](#long-range-survey-misalignments) · [Field signs](#field-strengths-references-and-signs) |
| Reproduce the reference beams | [RF and beam parameters](#rf-and-initial-beam-parameters) · [Matching](#tune-and-chromaticity-matching) · [Ramp](#ramp-settings-and-convergence) · [IP results](#collision-results) |
| Use the prepared files | [Save and reload](#save-and-reload) · [Metadata choices](#which-metadata-to-save) · [Error records](#reading-error-records) |
| Start a study | [Injection](#off-momentum-injection) · [Correction and performance](#correction-and-performance-studies) · [Limitations](#verification-and-limitations) |
| Trace assumptions | [Decisions and roadmap](#decisions-and-roadmap) · [Sources and comparisons](PROJECT_HISTORY.md) · [Working rules](AGENTS.md) |

The T coupling calibration remains under review. Nonlinear tuning and booster studies are planned.

## Run and environment

Follow the [installation and run instructions](README.md#python-environment) from the repository root.
Excel conversion uses openpyxl. Plots use Matplotlib and optional amplitude detuning uses nafflib.

Use lowercase names with underscores for project settings, functions, classes and dictionary keys.
Keep the exact spelling of model tags, lattice elements, catalogue families and regions, external API
names and physical units in descriptions. For example, `model = 'LCC_108.4.0'` selects the official
tag, and the `sf` trim calibration matches the catalogue with `family_pattern: '^SF.*$'`.

When updating an existing notebook, restart its kernel and rerun the import and settings cells.
`beam_selection` is the user's choice of `'p'`, `'e'` or `'both'` in the constructor. The working
`beam` is always one of `'p'` and `'e'`. The `beam_beam_settings` dictionary configures the
`beam_beam` module. Use lowercase recipe sections such as `tune` and `field_errors` and saved
parameter names such as `bunch_length_bs`, `energy_spread_sr` and `frequency_hz`.

In VS Code, run cell 1 in the directory containing the numbered script.
In IPython, start at the repository root and use

```python
%cd lattice_preparation
%run 000_construct_lattice.py
```

The constructor and injection study add the project root to Python's import path in cell 1 when
started from their own folders. Use package imports in other scripts too, for example
`from lattice_preparation import beam_beam, knobs` and `from injection_tuning import injection`.
This keeps a single copy of each module when running several workflows in one Python session.
Use `from shared.paths import project_root` to locate project data from any working directory.

The separate optics workflow runs from the repository root with `python -m`.

After running cell 1 (**Imports**), type `errors.sample_errors?` in IPython or the VS Code Interactive
Window for the signature and description. Use `knobs.install_coupling_knobs??` to see the source as well.

### Checks and test outputs

Run `python -m pytest -q` from the repository root with pytest and pytest-mock installed.
Use [the constructor tests](tests/test_construct_lattice.py) to exercise the numbered cells,
[error tests](tests/test_error_prescriptions.py) for selection and installation, and
[save and reload tests](tests/test_prepared_output.py) for the JSON, YAML and HTML outputs.
The [injection tests](tests/test_injection.py) exercise the study independently.
Individual physics components, the catalogue and model downloads have separate tests.

Temporary test outputs are removed after each test. For a manual constructor check, use `output_file = None`.
When testing save/reload itself, write all outputs in a temporary directory and remove them after verification.

## Constructor workflow

Cells 1–7 establish the nominal lattice, 8–10 install knobs and errors, 11–14 calculate and match
the optics with radiation, and 15–18 prepare the beam–beam lenses and save the line. The optional IP
calibration calls are grouped together in a foldable block in cell 8.

| Cell | What it does | What you can inspect |
| --- | --- | --- |
| 1 | Import Xsuite and the preparation modules. | `xt`, `lattice_io`, `circuits`, `knobs`, `errors`, `machine`, `beam_beam`, `lattice_tools` |
| 2 | Select the lattice, operating mode, beam, knob modes and study settings. | `model`, `mode`, `beam_selection`, `local_model`, `error_seed`, `survey_seed`, `tune_type`, `chromaticity_type`, `sideband`, `beam_beam_settings`, `output_file`, `save_metadata` |
| 3 | Load the selected beam and its strengths. Load both real lines for `beam_selection = 'both'`, or the opposing beam when available for a collision study. | `model_path`, `strengths_path`, `line_name`, `line`, `line.env`, `line.particle_ref`, `opposing_beam_line`, `opposing_beam_line_name`, `inputs` |
| 4 | Select the definition files for the model and mode. | `model_definitions_dir`, `circuits_path`, `opposing_beam_circuits_path`, `magnet_bores_path`, `knobs_path`, `errors_path` |
| 5 | Download and read each beam’s circuit catalogue and read the shared magnet bore definitions if available. | `catalogue`, `opposing_beam_catalogue`, `magnet_bore_definitions` |
| 6 | Identify the lattice sections, group magnets by family, circuit, region and error category, and map each beam’s magnet bores. | `sections`, `magnets_by_family`, `magnet_bore_mapping`, `opposing_beam_sections`, `opposing_beam_magnets`, `opposing_beam_bores` |
| 7 (optional) | Inspect each loaded line with radiation off. Matching can run without this cell. | `tw4d`, `opposing_beam_tw4d` |
| 8 | Install or reuse ring, IP and optional `custom` knobs from the knob YAML. This cell can run independently of the error recipe. | `tune_knobs` and `chromaticity_knobs` for matching |
| 9 | Install or reuse the static errors and optional tunnel survey. New error families start switched off. | `sampled_errors`, `line.metadata['tuning_errors']['magnets']` and the optional `survey` record |
| 10 (optional) | Check the skew trim-coil calibration and connect the induced normal dipole (`b1`) and skew octupole (`a4`) fields to the sextupole coupling knobs. | `sextupole_trim_summary` |
| 11 | Enable mean radiation, compensate the energy loss and calculate the 6D optics after tapering. | `tw6d`, `opposing_beam_tw6d` |
| 12 | Calculate the initial beam parameters using the tagged operating point, nominal four-IP optics and lattice RF voltages. | `initial_machine_parameters`, including `rf_by_frequency` |
| 13 | Set each beam’s targets from cell 11, optionally adjust Qx for the sideband, then match the four values and compensate the energy loss again. | `targets`, `tw_matched`, `opposing_beam_targets`, `opposing_beam_tw_matched` |
| 14 | Recalculate the machine parameters with the matched four-IP optics and the same operating point. | `matched_beam_parameters` |
| 15 | With collisions enabled, install one zero-strength beam–beam lens at each IP in `beam_beam_settings['ips']` from cell 2. | `beam_beam_elements` (list of installed names, empty with collisions off) |
| 16 | Ramp toward full lens strength, updating the bunch sizes until the beta functions settle at all collision IPs. Refine the step if a trial fails. | `ramp_strengths`, `beta_history`, `ramp_result`, `machine_parameters`, `opposing_beam_final_parameters` |
| 17 | Set the installed lens strengths to zero and calculate the final 6D optics, including radiation integrals. | `tw_final` |
| 18 | Save each requested line as Xsuite JSON with its own parameters as YAML and one complete HTML report for the run. Set `output_file = None` to skip saving. | `saved_paths` by beam, `records`, `lattice_path`, `parameters_path`, `metadata_path` |

### Restarting from a prepared lattice

Cell 9 checks every entry in
`line.metadata['tuning_errors']['installations']`. It reuses a matching source and seed when
`on_error_alignment`, `on_error_field` and `on_error_bpm` are present in `line.vars` and the
support model agrees. A new source and seed combination adds another contribution.
To replace a realization, start from the nominal line. For an intentional additional draw with
the same recipe and seed, call the individual error installers.

For a local line, choose the error, correction and lens settings before the 6D measurement in cell 11.
To inspect the same settings in 4D, choose them before cell 7. These optional calls disable
the installed errors and correction trims.

```python
errors.disable_error_families(line)
knobs.disable_correction_knobs(line)
```

The second call disables additive switches and keeps their command values.
Switchless additive commands go to zero. Scale commands and their switches go to one, including tune
and chromaticity scales. An additive command sharing a scale switch also goes to zero.
Calibration weights retain their settings. Use the same calls on
`opposing_beam_line` when preparing both beams. If the lattice or tapering changes, rerun cell 11
before matching. Each run of cell 13 performs a fresh match.

Both lines use the configured `error_seed` with their own magnet lists. A study that needs
correlated random errors in the two bores of a physical magnet must specify that correlation
separately. On a fresh lattice, the error families start off for the nominal beam–beam ramp.

Starting from the nominal lattice, skip cell 10 for ideal coupling knobs. A prepared lattice keeps any
coil response already installed. To include the configured coil response on a fresh line, run cell 10 after cells 8–9.
It reads `skew_trim_coil_induced_errors` from the loaded error recipe and checks the calibration during
installation. An omitted calibration gives an empty list. If a calibration fails, correct the YAML and
rerun the constructor from the nominal input so cell 9 samples and installs the static errors once.
With `on_error_field = 0`, the coupling knob still drives the intended skew-quadrupole field.

**Changing the starting point.** `line.cycle('ipg')` chooses IPG as the tracking origin.
Sampling uses a fixed order around the ring so a magnet keeps its draw for the same seed.
Compare 6D chromaticity at the same observation point when checking two preparations.

### Inspect the results of cells 7–10

Run each report when needed. These calls use the results already in memory.

```python
# Cell 7. Tunes, chromaticities and beta functions at the collision IPs.
lattice_tools.print_4d_optics(tw4d, beam_beam_settings['ips'])

# Cell 8. Horizontal and vertical corrector counts.
print(len(line.steering_correctors_x), len(line.steering_correctors_y))

# Cell 9. A reused realization has no new sample.
if sampled_errors is not None:
    errors.print_error_selection_counts(sampled_errors['selection_counts'])

# Cell 9. Build either report on demand, including after reloading the line.
field_error_summary = errors.get_field_error_summary(line)
misalignment_error_summary = errors.get_misalignment_error_summary(line)

# Cell 10. Sextupoles with induced b1 and a4 fields, by calibration family.
errors.print_trim_selection_counts(error_definitions, sextupole_trim_summary)
```

### Where to edit the constructor helpers

| Task | Source file |
| --- | --- |
| Locate the project, model definitions and source repositories, and read or write YAML | [shared/paths.py](shared/paths.py) |
| Fetch a missing lattice, select the lines and save the prepared JSON, YAML and report | [lattice_io.py](lattice_preparation/lattice_io.py) |
| Read the circuit catalogue, locate magnet bores, group magnets by family and obtain their nominal main fields | [circuits_and_families.py](lattice_preparation/circuits_and_families.py) |
| Match tunes and chromaticities, print nominal optics and matching results, or set tracking integrators | [shared/lattice_tools.py](shared/lattice_tools.py) |
| Read the RF and operating-point inputs, fetch missing operating points and configure the CERN generator for the reference and the ramp | [machine_parameters.py](lattice_preparation/machine_parameters.py) |
| Sample and install errors, convert field harmonics, print selection counts and per-beam sign tables | [errors.py](lattice_preparation/errors.py) |
| Install knobs, check existing strength expressions, and calibrate IP dispersion, coupling and waist knobs | [knobs.py](lattice_preparation/knobs.py) |
| Install beam-beam lenses and follow the bunch equilibrium during the ramp | [beam_beam.py](lattice_preparation/beam_beam.py) |
| Build the complete offline metadata report | [metadata_report.py](lattice_preparation/metadata_report.py) · [HTML template](lattice_preparation/metadata_report_template.html) |

Cell 1 imports `circuits_and_families` as `circuits` and `machine_parameters` as `machine`.
Use `circuits.build_sections(line)` to inspect the lattice sections.
Studies run from the project root can use `from shared.lattice_tools import match_tune_chroma`.
The constructor uses the integrators stored in the lattice. To apply the FCCeePerformanceStudies
integrator settings explicitly, import `set_integrators` from the same shared module and call it on the line.

## Model definitions and versioning

In `LCC_108.4.0`, `fccee.json` contains the geometry for `z_p`, `z_e`, `t_p` and `t_e`.
Cell 3 loads this shared geometry, applies the mode strengths and selects the requested line (for example, `z_e`).
The downloader saves the ACC-model file `strengths/optics_<mode>.json` directly as `<mode>/optics_<mode>.json`
under the local tag folder. Both beams use this strengths file. Each beam has its own circuit YAML. For example, the Z
electron settings use these paths. [ACC-model loading example](https://gitlab.cern.ch/acc-models/fcc/acc-models-fcc-ee/-/blob/LCC_108.4.0/README.md)

```text
model_definitions/LCC_108.4.0/
  fccee.json
  z/optics_z.json
  z/circuits/FCC_Magnet_Report_z_beam_2.xlsx
  z/circuits/fccee_z_circuits_beam_2.yaml
  z/circuits/fccee_z_magnet_bores.yaml
  z/knobs/fccee_z_knobs.yaml
  z/errors/fccee_z_errors.yaml
  z/machine_parameters/fccee_z_machine_parameters_input.yaml
```

The complete operating points are Z (45.6 GeV per beam) and T (182.5 GeV per beam).
The W and H directories contain magnet-error prescriptions for future optics.

### Selecting the beam and model

Cell 2 chooses the beams to save with `beam_selection`. The `model` tag always selects the
project definitions. The `mode` selects the operating point. In cell 3, `lattice_io.get_model_paths()`
resolves the input files and `lattice_io.get_line()` checks the selected ring's reference charge.

Paths in these examples are relative to the repository root. In the Interactive Window, use
`../model_definitions/LCC_108.4.0` from `lattice_preparation` or supply an absolute path.

| Example setting in cell 2 | What cell 3 loads |
| --- | --- |
| `local_model = None` | Download missing geometry and strengths from the ACC-model tag and reuse the local copies on subsequent runs. |
| `local_model = 'model_definitions/LCC_108.4.0'` | Load `fccee.json` and the separate mode strengths from the local tag directory. A path to an ACC-model checkout also works. |
| `local_model = 'positron.json'` | Use the strengths stored in the specified JSON file, even for an environment named `fccee.json`. |
| `local_model = {'p': 'positron.json', 'e': 'electron.json'}` | Read separate files. A missing or empty path for the selected beam stops cell 3. |

With `beam_selection = 'both'` the constructor needs two real lines. The positron is `line`
and the electron is `opposing_beam_line`. Their independent Xsuite environments keep knobs and
error variables separate. With collisions off, both beams are prepared independently. With
collisions on, each lens uses the opposing beam's charge distribution and transverse covariance
at that IP, and the two beams share one ramp.

For a single output, `beam` identifies the selected line and `opposing_beam` the other species.
With collisions off, only the selected beam is loaded. With collisions on, cell 3 loads the
other beam when available. If only a positron file is available, set `beam_selection = 'p'`
and use `local_model = 'positron.json'` or `local_model = {'p': 'positron.json'}`.
Cell 15 reports when it uses the reversed-line approximation.

### Circuit catalogues and recipes

- Cell 4 calls `lattice_io.create_model_folders(model, mode)` to create the standard folders.
  `circuits.circuit_catalogue_path(model, mode, beam)` gives the circuit YAML for each beam. In 108,
  `_beam_1.yaml` identifies the positron catalogue and `_beam_2.yaml` the electron catalogue.
  Cells 5 and 18 use the circuit path for each beam being prepared.
  `lattice_io.local_definition_path(model, mode, kind)` gives the knob or error YAML path for `kind='knobs'` or
  `kind='errors'`. When writing a new definition from a notebook, pass that path and
  the dictionary to `shared.paths.write_yaml(path, data)`. It creates the parent folder if needed.
  The knob and error YAMLs come from the current checkout.
  Their filenames stay the same across releases. Each new published revision gets a new Git tag.
  Checking out a toolkit tag restores the pair of definitions published with that release.
- Cell 5 calls `circuits.get_circuits(model, mode, beam)` to download the workbook for that series
  and mode on every run. If it has been removed from the catalogue’s main branch, it reads
  the workbook from the parent of the removal commit.
  The 108 catalogue publishes separate Z and T workbooks for `beam_1` (positrons) and
  `beam_2` (electrons). Each is converted to its own YAML. The `circuits` entry contains the
  primary circuits. The workbook also lists additional tapering circuits. [108 circuit workbooks](https://github.com/skostogl/fcc-ee-magnet-catalogue/tree/31e835852811d62b953bb862dbb01f2de7f25fb0/LCC_108)
  The YAML records the Git reference, workbook path and SHA-256 of the downloaded bytes. When a matching
  catalogue tag is published, use `circuits.get_circuits(model, mode, beam, ref=model)` to select it explicitly.
  To read the existing YAML, run cell 4 and start cell 5 at `catalogue = inputs.read_yaml('circuits', circuits_path, beam=beam)`.
  In VS Code, inspect `catalogue['families']`, `catalogue['circuits']`, `catalogue['regions']`
  or `catalogue['individually_powered']`. Use the same keys on `opposing_beam_catalogue` for the opposing beam.
- In cell 6, `circuits.build_magnet_bore_mapping()` looks up the bore definitions by the line's
  own name first, then by the standard names for its mode and beam. In a single-line run,
  `opposing_beam_catalogue` and `opposing_beam_bores` are both `None`.

Edit the active knob and error YAML files to change weights or tolerances. The comments
identify the input data and sources. Ring-wide knob settings precede the IP dispersion,
coupling and waist weights. The three static error switches (`on_error_alignment`,
`on_error_field` and `on_error_bpm`) start at zero on a fresh line. Both arc quadrupole dipole
harmonics and sextupole trim-coil fields use `on_error_field`.

## Circuits, magnet bores and magnets by family

The circuit YAML provides the original catalogue names and their member elements. The line provides element
types, positions and marker boundaries. Cell 6 combines these **before reading an error recipe**. Each
record in `magnets_by_family[family]` has four keys.

| Key | Meaning |
| --- | --- |
| `circuit` | Primary circuit name, or `None` if no primary circuit is listed |
| `region` | Original catalogue region, including its DS or insertion label |
| `category` | Physical area and magnet type derived from the lattice, e.g. `arc_quadrupole` |
| `elements` | Element names that share the above values within this family |

For individually powered magnets, check membership in `catalogue['individually_powered']`.
For example, `ssxt.0.p` belongs to `catalogue['families']['SSXT']` and has `circuit=None`.

A circuit spanning two catalogue regions produces two rows for that family. In cell 6,
`circuits.group_magnets_by_family()` stores each beam's mapping in `line.metadata['magnets_by_family']`
and returns the same dictionary for cells 9 and 10. Magnets absent from the catalogue use the JSON key
`'uncatalogued'` and remain outside catalogue family patterns. An unidentified design multipole order
gives `category=None`. Exact element selections allow studies of uncatalogued magnets.

The collision markers are `ipa`, `ipd`, `ipg` and `ipj`.
In 108.4, straight-boundary markers carry a beam suffix such as `end_ds_start_straight_ipa.e`.
Set the IP names once in `beam_beam_settings['ips']` in cell 2 for the optics, machine parameters and beam–beam lenses.
Cell 6 reads the lattice markers independently to classify magnets by their physical section.
The collision regions run from IP to
final doublet (`ip_to_fd`), final doublet to crab sextupole (`fd_to_cs`), then crab sextupole to dispersion
suppressor (`cs_to_ds`). The four other insertions are `straight`. The `arc` category includes the
dispersion suppressors through their last dipole. Each area can be combined with `dipole`, `quadrupole`,
`sextupole`, `octupole` or `decapole` when present. The FD search uses names starting with `qd0` or `qf1`
within 20 m of the IP. The CS search uses `scrab` inside the insertion. Inspect a new JSON and its catalogue
before adopting the same boundaries. [Classification code](lattice_preparation/circuits_and_families.py)

## Knobs

A fresh lattice starts with additive trims at **zero** and scale trims and ring group switches at **one**, and IP group switches at **zero**.
Cell 8 installs the correction and optional custom knobs before cells 9 and 10 install the errors.
The correction routines choose observation points and fitting targets.
[Installers](lattice_preparation/knobs.py) ·
[Z definitions](model_definitions/LCC_108.4.0/z/knobs/fccee_z_knobs.yaml) ·
[T definitions](model_definitions/LCC_108.4.0/t/knobs/fccee_t_knobs.yaml)

| Installer | Control and physical effect |
| --- | --- |
| `install_orbit_knobs` | One `orbit_corr_<corrector>_x` or `_y` per selected corrector. With `on_orbit_corr` enabled the kick enters as −horizontal `knl[0]` or +vertical `ksl[0]`. Optional `at_all_quads=True` supplies missing correctors at quadrupoles. |
| `install_optics_knobs` | `dk1_corr_optics_<quad>` adds a local normal quadrupole gradient [m⁻²] under `on_optics_corr`. |
| `install_coupling_knobs` | `dk1sl_coupling_<sextupole>` adds an integrated skew quadrupole strength [m⁻¹] under `on_coupling_corr`. Selection uses the lattice sextupoles. |
| `install_ip_dy_knob` | `ip_dy` changes `dy` [m] at fixed IP `dpy`. Four SDY/SFX pairs target both starting dispersion values at the downstream exit. |
| `install_ip_dpy_knob` | `ip_dpy` changes `dpy` at fixed IP `dy`. It uses the same trims with its own weights and exit targets. |
| `install_ip_f1001_real_knob` | Uses the `real` entry of `ip_f1001` to install the real coupling knob at each selected IP. |
| `install_ip_f1001_imag_knob` | Uses the `imag` entry of `ip_f1001` to install the imaginary coupling knob at each selected IP. |
| `install_ip_f1010_real_knob`, `install_ip_f1010_imag_knob` | Use the `real` and `imag` entries of `ip_f1010` to control the sum-resonance RDT with the same eight skew trims. |
| `install_ip_ax_knob`, `install_ip_ay_knob` | Use the `ax` and `ay` entries of `ip_waist` to move the horizontal and vertical waists with local normal quadrupole trims. |
| `install_tune_knobs` | One trim for each configured quadrupole family variable, e.g. `kqf2_tune_corr`. |
| `install_chromaticity_knobs` | One trim for each configured sextupole family variable, e.g. `ksf1_chromaticity_corr`. |
| `install_second_order_chrom_knobs` | `dko_arc_f` and `dko_arc_d` add an independent octupole gradient to their quadrupole groups. `on_arc_octupole_corr × knob × length` enters `knl[3]`. |

### Targets and strengths

Every group uses the same layout. Its optional `switch` multiplies all its commands. Under
`knobs`, each `knob_name` is a line variable the user sets. Its `targets` specify which strengths
it changes. A target can have a named `weight` with an initial `value`. Leaving it out gives a
coefficient of one. A literal command name controls all its targets together. A name containing
`<element>` creates one command per selected magnet.

For example, this is a complete one-command recipe for the focusing tune family.

```yaml
tune:
  switch: on_tune_corr
  knobs:
    - knob_name: kqf2_tune_corr
      targets:
        - variables: kqf2.{beam}
```

For 108.4, the correction installer reads the beam species from the line's reference particle. Both Z and T
use `kqf2.{beam}` and `kqd1.{beam}` for tune, and `ksf1.{beam}`, `ksf2.{beam}`,
`ksd1.{beam}` and `ksd2.{beam}` for chromaticity. For example, on the electron line
`ksf1_chromaticity_corr` changes `ksf1.e`. For second-order chromaticity,
`elements_controlled_by: kqf2.{beam}` selects the 1,064 quadrupoles that receive `dko_arc_f`,
and `kqd1.{beam}` selects the 1,072 that receive `dko_arc_d`. Both trims start at zero and
add to the quadrupoles’ integrated octupole strength `knl[3]`. Each prepared beam has its own environment.

On the nominal 108.4 Z and T optics, both octupole trims change the quadratic tune coefficient
`Q''/2` in both planes. A 4D Twiss check probed each trim at ±0.01 m⁻⁴ with a relative momentum
step of 0.0002. Using the two measured responses together produced a shift of +10 in either plane
with a maximum target error of 0.0014 and a maximum shift of 0.0007 in the other plane across
the two modes and both beams. The T optics require larger trim strengths for the same correction.

| Selector on a target | What the installer changes |
| --- | --- |
| `variables: kqf2` | Changes the family variable itself. All elements powered by it follow. |
| `elements: 'hcor_*'` | Selects magnets by exact name or literal prefix ending in `*`. A mapping of exact names to +1 or −1 gives their relative signs. |
| `element_type: Quadrupole` | Selects magnets of that Xsuite type on the line. |
| `elements_controlled_by: kqf2` | Selects the magnets powered by this variable so a trim can act on a different field. For example, second-order chromaticity adds an octupole term to the selected quadrupoles. |

Each target uses one selector. Ring selectors can take a name or a YAML list. Each built-in group accepts selectors and fields appropriate to its correction. Local IP bumps specify
the individual magnets and their signs. `match_at` names the IP, `exit` sets the downstream closure
marker, and waist knobs also give an `entrance`. Where a group controls two observables, `component`
selects the observable to calibrate.

`field` names the magnet strength that receives the trim. An ordinary custom element target
defaults to its main strength. The built-in groups supply their physical field. For orbit, a
`corrector_h` or `corrector_v` prototype supplies the orientation. On an untyped steerer, give
`field: knl[0]` for a horizontal kick or `field: ksl[0]` for a vertical kick. The orbit installer
applies the Xsuite kick sign. The YAML takes no separate `plane` entry. With `at_all_quads=True`
the orbit installer uses the prefix to name new correctors.

### Ring knobs

The 108.4 orbit recipes select existing `hcor_*` and `vcor_*` elements on the selected line.
The lattice stores both as generic multipoles, so the recipes specify `knl[0]` and `ksl[0]`
respectively. Each beam has 2,615 correctors per plane at Z and 2,611 per plane at T.
The horizontal command adds a positive kick in the line's tracking coordinates by subtracting
its value from `knl[0]`. In nominal 4D Twiss, a +0.1 µrad kick at `hcor_qf2a.0` gave peak
horizontal BPM orbit changes of 59.2 and 58.3 µm at Z, and 27.1 and 21.6 µm at T
(positron and electron, respectively). Setting `on_orbit_corr` to zero restored the starting orbit.
The vertical command adds to `ksl[0]`. A +0.1 µrad kick at `vcor_qf2a.0` gave a peak vertical
BPM orbit change of 73.9 µm at Z and 44.2 µm at T on both beams. At `vcor_qf2r.0.p` in Z,
halving the vertical kick reduced the peak horizontal displacement from 9.80 to 2.45 µm,
consistent with a quadratic orbit response. The opposing beam kept its nominal orbit.

The 108.4 `optics` group selects every Xsuite `Quadrupole` on the chosen line, giving 2,663
individual trims per beam at Z and 2,659 at T. For example, `dk1_corr_optics_qf2a.0.p` adds
to the `k1` of `qf2a.0.p` while the other quadrupoles powered by `kqf2.p` keep their gradients.
The nominal 4D check verified every local connection and probed `qf2a.0`, `qd1a.0` and
`qd0ar.0` at ±1 × 10⁻⁶ m⁻² on both beams. The tune responses agreed within 0.014% with
the prediction from the beta functions integrated along each magnet. Switching off
`on_optics_corr` removed the local trim and preserved an active family tune trim.

The 108.4 `coupling` group selects all 2,112 Xsuite sextupoles on each Z or T line. Each
trim starts at zero. For example, `dk1sl_coupling_sf1a.0.p` adds an integrated skew-quadrupole
strength [m⁻¹] to `sf1a.0.p` through `ksl[1]`, scaled by `on_coupling_corr`.
In nominal 4D Twiss, reversing the trim at `sf1a.0`, `sd1a.0` or `scrabr.0` reversed the
changes in both complex coupling terms, `f1001` and `f1010`, on all four lines. The test used
±10⁻⁵ m⁻¹. At the crab sextupole, switching off the individual trim preserved an active IP
coupling knob's contribution to the same field.

### Installation and metadata

**Choosing the correction mode.** In cell 2, set `tune_type` and `chromaticity_type` independently
to `'additive'` (default) or `'scale'`. Cell 8 uses these settings for both beams.
For example, setting the first to `'scale'` and the second to `'additive'` scales the quadrupole
families and adds trims to the sextupole families.
Reinstallation preserves the settings of a matching recipe. The tune or chromaticity installer
raises a conflict if the requested mode differs from the one already connected to that family.
Orbit, optics, coupling and second-order chromaticity use additive trims.
With neutral trims and error families off, the 108.4 constructor preserved the nominal integrated
normal and skew fields through dodecapole order at every lattice row on both beams at Z and T.
In `002_correct.py`,
`error_strengths` specifies each selected error family's full value. At a ramp
fraction of 0.5, each family contributes half its requested error at fixed magnet settings.

The installers record these connections under `line.metadata['correction_knobs']`.
For `tunes` and `chromaticity`, the two lists `strength_variables` and `knob_names` pair the
original lattice variables with the correction knobs in installation order. For example, in
the Z positron line the first tune pair is `kqf2.p` and `kqf2_tune_corr`. If a knob controls
several strengths, `knob_names` lists it once and `knob_by_strength_variable` gives the
explicit mapping. Expand either group in the HTML report to see the pairs as a table.
`operation` is `additive` or `scale`. `knob_units` is `m^-2` for additive tune knobs, `m^-3`
for additive chromaticity knobs and `1` for scales. These two groups omit the old `role` field.

`['second_order_chrom']` records the field `knl[3]`, the octupole knobs and the variables
used to select the quadrupoles. Cell 8 registers or reuses the octupole trims first.
Cell 8 reads the YAML once and calls `knobs.install_correction_knobs()` for each loaded line.
The reference particle's charge selects the positron or electron family variables and IP weights. Each ring or IP installer takes its
own YAML section and warns if that section is missing. The tune and chromaticity installers
return the names that cell 13 varies.

On the nominal 108.4 Z and T lines, installation preserved the 4D optics for both charges.
The two tune trims, four chromaticity trims and two octupole trims each gave independent horizontal
and vertical responses within their group. The IP check applied each command separately at both signs
at all four IPs. See the measured residuals for the [waist](PROJECT_HISTORY.md#waist-calibrations)
and [coupling](PROJECT_HISTORY.md#coupling-calibrations) calibrations.

Cell 8 installs `custom` last and skips it silently when absent.
Each installer checks its own inputs. If a call fails, earlier installations stay in place.

For a separate study, the batch installer checks all supplied groups together before connecting
them. It accepts the one-command YAML above or the full recipe.

```python
installed = knobs.install_knobs(line, lattice_io.read_yaml(knobs_path))
```

The result lists the installed correction commands by group, e.g. `installed['tune']`. Cell 13 uses both tune and chromaticity groups.

**Optional study knobs.** Add a `custom` group using the same structure. For example, a command
with `targets: [{elements: qf2a.0.p}]` adds a local trim to that magnet's main strength on the positron line.
For a custom scale, use `knobs.install_knob(line, command, type='scale')`
in Python. The nominal correction workflow leaves custom controls at their study settings.
An additive study knob adds its trim to the selected strength. A scale multiplies the strength to which it is attached.

If a trim needs a variable created during error installation, keep it out of the cell 8 recipe.
After cell 10, call `knobs.install_custom_knobs(line, study_definitions)` with a separate dictionary
containing the study's `custom` group. Repeat for `opposing_beam_line` if needed.

For a Multipole with an ambiguous main order, specify the field explicitly, e.g. `ksl[1]`.
For a prepared Multipole, the installer also connects the saved nominal excitation when the selected
component still carries the clean design field. If that same component already includes errors, or
if the sextupole already has a trim-coil calibration, target the lattice variable supplying its
excitation. To use a new element-level knob in those cases, install it before preparing the errors.

| Type | Strength after installation | Initial knob |
| --- | --- | --- |
| `additive` | `K_existing + group multiplier × trim` | 0 |
| `scale` | `K_existing × group multiplier × trim` | 1 |

These formulas use a unit weight. For a signed target weight `w`, the additive trim is `w × trim` and the scale factor is `1 + w × (trim − 1)`. An omitted group `switch` gives a constant multiplier of one. With a scale trim at one, the group multiplier controls the whole family strength. After the final nominal match, correction resets restore the matched tune and chromaticity knobs
and their group multipliers. Rerunning an installer with the same type keeps the existing knob values.

### IP calibration

Cell 8 installs the nominal IP knobs for IPA, IPD, IPG and IPJ. Each command
requests a change from the starting optics. For example, if the initial IP dispersion is −7 µm,
a +20 µm command aims for +13 µm. A zero command adds zero trim, even with its switch on.

| Quantity to calibrate | Matching function | IPA command |
| --- | --- | --- |
| Vertical dispersion [m] | `match_ip_dy_knob` | `ipa_dy_corr` |
| Dispersion slope [rad per unit relative momentum] | `match_ip_dpy_knob` | `ipa_dpy_corr` |
| Real part of `f1001` | `match_ip_f1001_real_knob` | `ipa_f1001_re_corr` |
| Imaginary part of `f1001` | `match_ip_f1001_imag_knob` | `ipa_f1001_im_corr` |
| Real part of `f1010` | `match_ip_f1010_real_knob` | `ipa_f1010_re_corr` |
| Imaginary part of `f1010` | `match_ip_f1010_imag_knob` | `ipa_f1010_im_corr` |
| Horizontal IP alpha | `match_ip_ax_knob` | `ipa_ax_corr` |
| Vertical IP alpha | `match_ip_ay_knob` | `ipa_ay_corr` |

When an orbit or coupling command drives several magnets, its correction response sums their
signed contributions at their actual positions. Rebuild the optimizer after changing a target
weight or the group switch.

Pass `ip='ipa'` to an individual IP installer to select IPA. For instance,
`knobs.install_ip_f1001_knobs(line, knob_definitions['ip_f1001'], ip='ipa')` installs both coupling
components there. The Z recipe starts each IP group switch at zero. Setting `on_ip_dpy_corr` to
one enables the dispersion-slope commands at all installed IPs. Each command defaults to zero,
so only IPs with a nonzero command receive a trim. The mapping from command to switch is in
`line.metadata['correction_knobs']['switches']`. Reinstalling the same recipe keeps the existing
settings and weights. Start from the source lattice to replace the earlier per-command IP wiring.

**Cell 8 calibration examples.** Set the study errors and lens strengths first. Start with
the selected knobs off. To recalibrate vertical dispersion at IPD and request a +20 µm shift, run

```python
knobs.match_ip_dy_knob(line, knob_definitions, ip='ipd')
line['ipd_dy_corr'] = 20e-6
line['on_ip_dy_corr'] = 1.
```

For another observable, choose the corresponding call below on the intended study optics.

```python
# knobs.match_ip_dpy_knob(line, knob_definitions, ip='ipd')
# knobs.match_ip_f1001_real_knob(line, knob_definitions, ip='ipa')
# knobs.match_ip_f1001_imag_knob(line, knob_definitions, ip='ipa')
# knobs.match_ip_f1010_real_knob(line, knob_definitions, ip='ipd')
# knobs.match_ip_f1010_imag_knob(line, knob_definitions, ip='ipd')
# knobs.match_ip_ax_knob(line, knob_definitions, ip='ipd')
# knobs.match_ip_ay_knob(line, knob_definitions, ip='ipd')

# Joint calibration of dy, dpy, Re(f1001) and Im(f1001).
# knobs.match_ip_knobs(line, knob_definitions, ip='ipd')
```

The installers take the corresponding YAML section. The individual matchers in the table
and `match_ip_knobs` take the full `knob_definitions`. Use `amplitude` to choose the positive
and negative calibration shifts. The joint matcher uses one amplitude for `dy`, `dpy`,
Re(`f1001`) and Im(`f1001`), in each observable's units.
Pass `ip='ipd'` to calibrate IPD only, or omit `ip` to calibrate the selected quantity at every
listed IP. For a common reference, select the study errors and lens strengths and start with
all IP knobs being calibrated off. The fitter works on a copy, stores the new
weights and resets each calibrated command to zero. A shared switch stays at its operating setting if another command on it has a nonzero setting. Otherwise calibration switches the group off. Use the nominal weights while their response and
bump closure meet the study tolerances.

For every IP calibration, an explicit `method='4d'` or `method='6d'` takes priority.
Otherwise the matcher uses `line.twiss_default['method']` if set, then falls back to 6D
with radiation on or 4D with radiation off. Use the same method to read back the shift.

### IP dispersion

`dy = ∂y/∂δ` and `dpy = ∂py/∂δ`, where δ is the fractional momentum offset.
Each side of the IP has one SDY pair and one SFX pair. Equal and opposite skew strengths on two
magnets separated by approximately 180° in both planes suppress their net first-order coupling.
Their horizontal dispersion lets the skew trims steer off-momentum particles vertically.
Each knob combines four pairs to set its IP coordinate, hold the other IP coordinate fixed and
restore both dispersion coordinates at the downstream exit. [SDY pair construction, slides 28–33](https://indico.cern.ch/event/1688956/contributions/7099888/attachments/3281732/5864780/20260526_beam-beam.pdf#page=30)

Cell 8 installs a `dy` and a `dpy` command
at IPA, IPD, IPG and IPJ. Both group switches, `on_ip_dy_corr` and `on_ip_dpy_corr`,
start at zero. Each mode's YAML gives the four signed SDY/SFX pairs and downstream BPM under
`ip_dy` and `ip_dpy`. The two commands use the same pairs with separately fitted weights
([m⁻²] for a `dy` shift in metres, [m⁻¹] for a dimensionless `dpy` shift). Installation and matching
select the list using the reference particle's charge. IPD and IPJ have different magnet
indices on the two beams. For example, the IPD exit is `bpm_qf13r.1.p` for positrons and
`bpm_qf13r.3.e` for electrons.

For example, after cell 8 these settings shift both coordinates at IPD.

```python
line['on_ip_dy_corr'] = 1.
line['ipd_dy_corr'] = 20e-6
line['on_ip_dpy_corr'] = 1.
line['ipd_dpy_corr'] = -5e-5
```

Use the installed weights directly, or recalibrate the two knobs on the same optics. Read back
the change in each quantity relative to the Twiss before applying the commands.

```python
study = line.copy()
knobs.match_ip_dy_knob(study, knob_definitions, ip='ipd', method='6d')
knobs.match_ip_dpy_knob(study, knob_definitions, ip='ipd', method='6d')
reference = study.twiss(method='6d', chrom=False)
study['ipd_dy_corr'] = 20e-6    # Shift in vertical dispersion [m].
study['ipd_dpy_corr'] = -1e-4   # Shift in vertical dispersion slope.
study['on_ip_dy_corr'], study['on_ip_dpy_corr'] = 1., 1.
tw = study.twiss(method='6d', chrom=False)
print(tw['dy', 'ipd'] - reference['dy', 'ipd'], tw['dpy', 'ipd'] - reference['dpy', 'ipd'])
```

For the `dy` knob, let `dy_ref` be the initial IP dispersion. The two default targets on the copy
are `dy_ref − 100 µm` and `dy_ref + 100 µm`. For each trim, its weight is the difference
between the positive- and negative-target strengths divided by 200 µm. Both fits hold the IP
`dpy` and both downstream exit dispersion coordinates at their reference values.
The slope knob uses the same procedure with `dy` and `dpy` exchanged. The contribution to each magnet's `ksl[1]` [m⁻¹] is
`sign × switch × weight × command`. For example, `ipd_dy_weight_sfx_left` is the
IPD dispersion knob's weight for its left SFX pair.

For a ±20 µm `dy` command, the largest IP error across the four nominal lines was
4 × 10⁻¹⁴ m. A closed dispersion bump can still change coupling outside the insertion.
The [dispersion and slope checks](PROJECT_HISTORY.md#dispersion-and-slope) give the full-ring
residuals, including tests with both commands active.

**Correct to absolute IP targets.** To bring both dispersion coordinates to zero on a particular
error seed, enable the two shift knobs and vary their commands together. Xsuite then accounts for
each knob's response in both observables. Use the same Twiss method as for calibration.

```python
study = line.copy()
study['on_ip_dy_corr'], study['on_ip_dpy_corr'] = 1., 1.
study.match(method='6d', chrom=False,
            vary=xt.VaryList(['ipd_dy_corr', 'ipd_dpy_corr'], step=1e-7),
            targets=xt.TargetSet(at='ipd', dy=0., dpy=0., tol=2e-9))
tw = study.twiss(method='6d', chrom=False)
print(tw['dy', 'ipd'], tw['dpy', 'ipd'])
```

The fitted commands stay applied on `study`. Check the downstream exit and any other
observables whose changes matter to the study.

### IP waists

Each knob changes one dimensionless IP alpha. A positive alpha moves the waist downstream
along the beam. In an uncoupled IP drift the minimum beta is `beta_waist = beta_ip / (1 + alpha_ip**2)`,
and its distance downstream from the IP is `alpha_ip * beta_waist`.

Both knobs use QF1A, QF1B, QD0A and QD0B on each side of the selected IP. The four upstream trims set
the two IP alphas and preserve the two minimum beta values. The four downstream trims restore the starting
beta and alpha in both planes at the exit. For a requested horizontal alpha shift `u`, the
integrated trim [m⁻¹] is `switch × (w1 × u + w2 × u²)`. The YAML target supplies `w1`
in `weight.value` and `w2` in `quadratic_weight` (default zero). The corresponding line
variables are `weight.name` and that name with the suffix `_quadratic`.
`match_ip_ax_knob` fits both coefficients from the ±amplitude endpoints and returns their
line-variable names and values under `result[ip]['weights']`. The same command and switch
apply both terms. The vertical waist uses its linear weight.
[Original four-trim waist scheme, slide 20](https://indico.cern.ch/event/1688956/contributions/7099888/attachments/3281732/5864780/20260526_beam-beam.pdf#page=20)

**108.4 waist calibration.** Cell 8 installs `<ip>_ax_corr` and `<ip>_ay_corr` at IPA, IPD,
IPG and IPJ. Both commands use `on_ip_waist_corr` and start at zero. Each beam and mode has
its own 4D calibration at ±0.001 in alpha. The matching segment runs from QF1DL to QF1DR
in the beam's tracking order. For example, the IPD boundaries are `qf1dl.0.p` and
`qf1dr.1.p` for positrons and `qf1dl.2.e` and `qf1dr.3.e` for electrons.

The horizontal quadratic term reduces the vertical response observed in the original
linear fit. When using both waist commands, check closure at the exit and at other IPs.
For example, at T electron IPG two +0.001 commands together gave an exit Δαᵧ of +9.47 × 10⁻⁶.
The [waist calibration tests](PROJECT_HISTORY.md#waist-calibrations) compare the linear and
quadratic fits and give the combined response for each mode.

This example calibrates both waists on the same 6D optics, then requests a +0.001 shift in horizontal alpha.

```python
study = line.copy()
knobs.match_ip_ax_knob(study, knob_definitions, ip='ipd', method='6d')
knobs.match_ip_ay_knob(study, knob_definitions, ip='ipd', method='6d')
reference = study.twiss(method='6d', chrom=False)
study['ipd_ax_corr'] = 0.001
study['on_ip_waist_corr'] = 1.
tw = study.twiss(method='6d', chrom=False)
print(tw['alfx', 'ipd'] - reference['alfx', 'ipd'], tw['alfy', 'ipd'] - reference['alfy', 'ipd'])
```

### IP coupling

Cell 8 installs four coupling commands at each of IPA, IPD, IPG and IPJ
for the selected Z or T beam. For example, `ipd_f1010_im_corr` requests a shift in Im(`f1010`)
at IPD. Enable `on_ip_f1010_corr` for the sum resonance and `on_ip_f1001_corr` for the
difference resonance. Both switches and all 16 commands start at zero.

The four commands use the same eight skew trims at an IP, each with its own set of weights.
The nominal 4D fit requests shifts of ±1 × 10⁻⁴ in one component, holds the other three
components at the IP fixed and restores both complex terms at the downstream BPM. The weights
are specific to the IP, beam and mode. The left trims are SCRABL, QF19L, QD18L and QD16L.
The right trims are QD0AR, QF17R, QF19R and SCRABR. Independent skew powering at the
quadrupoles is a model assumption. The coupling fit leaves vertical dispersion free.
The individual matchers read the magnets and weight names from the selected beam's
`ip_f1001` or `ip_f1010` targets. A rematch updates the weights on the study line.
For a session prepared with the earlier hosts, reload the source lattice and run through
constructor cell 8 to install the new connections.

Use the individual matcher for each coupling component you want to calibrate on the study optics.
Each matcher varies the eight trims for equal positive and negative shifts, holding the other
three components at the IP and all four at the exit at their reference values.

```python
knobs.match_ip_f1010_real_knob(line, knob_definitions, ip='ipd', method='4d')
reference = line.twiss(method='4d', chrom=False, coupling_edw_teng=True)
line['ipd_f1010_re_corr'] = 1e-4
line['on_ip_f1010_corr'] = 1.
tw = line.twiss(method='4d', chrom=False, coupling_edw_teng=True)
print(tw['f1001', 'ipd'] - reference['f1001', 'ipd'], tw['f1010', 'ipd'] - reference['f1010', 'ipd'])
```

The [coupling scans](PROJECT_HISTORY.md#coupling-calibrations) cover both resonances,
the previous trim locations and the downstream dispersion. Across all 768 paired settings,
the integrated trims added linearly. The largest departure in the optics response occurred
when both imaginary components had the same sign. At T electron IPJ, a +0.0001 request in
each imaginary component also shifted Re(`f1001`) by −5.25 × 10⁻⁶.

**Joint dispersion and coupling calibration.** `knobs.match_ip_knobs(line, knob_definitions, ip='ipd')`
calibrates `dy`, `dpy`, Re(`f1001`) and Im(`f1001`) together. The Z fit uses the four SDY/SFX
pairs and eight coupling trims. It holds both components of `f1010` at the IP, restores both
complex RDTs at the coupling exit and restores `dy` and `dpy` at the dispersion exit.
For example, the IPD positron exits are `bpm_qd10m.2.p` for coupling and `bpm_qf13r.1.p` for dispersion.

For each of the four commands, the joint fit requests equal positive and negative shifts from the
same reference while holding the other quantities there. It saves a set of weights for each
command. Enable the group for each shift you want to apply, e.g. set
`on_ip_dy_corr` to 1 and `ipd_dy_corr` to the desired change in metres.
Omit `ip` to calibrate all listed IPs.

## Errors

Each mode's error recipe gives the magnet selections,
error values and their units. Sampling, multipole conversion, sign conventions and
installation are in [errors.py](lattice_preparation/errors.py). Both installers use
`main_field()` from [circuits_and_families.py](lattice_preparation/circuits_and_families.py).
When reusing a saved trim-coil response, `errors.py` calls `_has_additive_knob()` in
[knobs.py](lattice_preparation/knobs.py) to check its connection.

### 108.4 error selection comparison

The [Z](model_definitions/LCC_108.4.0/z/errors/fccee_z_errors.yaml) and
[T](model_definitions/LCC_108.4.0/t/errors/fccee_t_errors.yaml) recipes use 14 magnet
placement prescriptions with a 2.5σ Gaussian cut. Arc quadrupoles and sextupoles include the
dispersion suppressors through the last dipole. The [catalogue comparison](PROJECT_HISTORY.md#magnet-catalogues)
records the workbook revisions, the seed used to check the selections and the changes in region names.

### Manufacturing fields and trim coils

The slides *Predicted manufacturing field error: Quadrupole* and *Predicted manufacturing field error:
Sextupole* supply the 108.4 arc/DS static fields at a reference radius of 10 mm. The quadrupole
groups use their own pair of QF and QD rows for Z(v1), WW, ZH or tt. Each row supplies the normal
dipole `b1`, relative gradient error `b2` (ΔG) and normal sextupole `b3`, including their
systematic means. For example, −249 to −125 for Z(v1) QF gives `systematic: -187` and
`random_sigma: 62`, in units of 10⁻⁴ of the main field. These are the manufacturing values
before the tuning model's assumed magnet-end compensation. The systematic ΔG entry adds a gradient
error to the nominal optics. An input with that manufacturing bias already applied would count it twice.

The remaining quadrupole limits are common to QF and QD. The sextupole slide supplies one table
for SF and SD across the four modes. Symmetric limits have zero mean. Through order 3 the quoted
half-width is one sigma. At orders 4 and 5 it is three sigmas, so the YAML uses one third of the
half-width. The sampling cut stays at 2.5 sigmas. Both slides give ±0.4 units for higher orders
without specifying a last harmonic. The recipes explicitly install orders 1–5. The accompanying
angular field-quality plots show the combined field envelope at the reference radius.

Quadrupole `b1` and `a1` use the existing bore and beam-direction conversion and give dipole kicks.
The BPM reference follows the quadrupole's physical placement. Switching on the field changes the
beam orbit without translating either the quadrupole or the BPM. Start from the nominal model when
using this recipe in place of a saved realization that contains magnetic-centre shifts.

At Z and T, cell 10 connects both `b1` and `a4` to the arc and dispersion-suppressor SF and SD
skew trims (984 SF and 968 SD per beam). Their current-dependent fields add to the static manufacturing
harmonics. The W and ZH recipes also contain their static fields and coil calibrations. The tagged
environment supplies native lines for Z and T. Using W or ZH requires suitable optics, circuits and bore data.

| Error recipe | Figure 2 row | SF reference gradient [T/m²] | SD reference gradient [T/m²] | Fit current limit [A] |
| --- | --- | ---: | ---: | ---: |
| [Z](model_definitions/LCC_108.4.0/z/errors/fccee_z_errors.yaml) | Z-V2 | 23.4 | 13.1 | 3.10 |
| [W](model_definitions/LCC_108.4.0/w/errors/fccee_w_errors.yaml) | W | 60.1 | 21.6 | 5.6 |
| [ZH](model_definitions/LCC_108.4.0/h/errors/fccee_h_errors.yaml) | ZH | 262.3 | 241.9 | 8.0 |
| [tt](model_definitions/LCC_108.4.0/t/errors/fccee_t_errors.yaml) | tt | 417.9 | 370.8 | 12.0 |

The `b1` polynomials fit the blue SF and orange SD curves in Sukara's *Skew Quad Perturbations*
(29 June 2026, Figure 2). Each family uses its reference curve across the installed sextupole
strengths. This is an approximation. At ZH the plotted field at zero current is about −0.05 units.
The recipe models the change from zero current, so an unpowered trim adds no `b1`.

The common `a4 = −3460 I/G − 0.0225` formula uses the bounded current `I` and the magnet's actual
`G = |B″|/2`. At Z the annotated bounds are ±400 units for SF and ±800 for SD. Each unit is 10⁻⁴
of the main sextupole field at 10 mm. Conversion from integrated trim strength to current uses the
lattice length and assumes 0.0430 T/m/A for both coil families, including the 0.48 m SD.
[Analytical fit and operating ranges, slides 22–23](https://indico.cern.ch/event/1748094/contributions/7347488/attachments/3376666/6062233/LCC_tuning06112026.pdf#page=22)

### Magnet counts per beam

Counts below are per beam. Beam 1 (positrons) and beam 2 (electrons) were checked separately
and gave the same counts within each mode. An element can appear in several error groups.

| Field group in the comparison | Z | T |
| --- | ---: | ---: |
| `arc_quadrupole_qf` | 1,126 | 1,126 |
| `arc_quadrupole_qd` | 1,128 | 1,128 |
| `arc_quadrupole` | 2,254 | 2,254 |
| `arc_sextupole` (SF and SD) | 1,952 | 1,952 |
| `arc_dipoles` | 6,720 | 6,720 |
| `arc_octupole` | 16 | 16 |
| `insertion_dipoles` | 498 | 493 |
| `ip_to_fd` | 64 | 64 |
| `fd_to_cs` | 392 | 392 |
| `outer_ir_and_straight` | 113 | 109 |
| **Distinct magnets selected for static field errors** | **12,009** | **12,000** |

With seed 12345, the integrated normal and skew strengths through decapole order agreed
with the sampled manufacturing fields on all 4,206 QF/QD and SF/SD magnets on each native line.
A 1 A trim command on an SF and an SD gave the additional calibrated `b1` and `a4`.
Turning off `on_error_field` restored the original strengths. The opposing beam kept its initial
strengths when the selected beam's field switch was enabled.

| Magnet misalignment category | Z | T |
| --- | ---: | ---: |
| `arc_dipole` | 6,720 | 6,720 |
| `arc_quadrupole` | 2,254 | 2,254 |
| `arc_sextupole` | 2,056 | 2,056 |
| `arc_octupole` | 16 | 16 |
| `ip_to_fd_quadrupole` | 48 | 48 |
| `ip_to_fd_octupole` | 16 | 16 |
| `fd_to_cs_dipole` | 456 | 456 |
| `fd_to_cs_quadrupole` | 248 | 248 |
| `fd_to_cs_sextupole` | 56 | 56 |
| `fd_to_cs_octupole` | 48 | 48 |
| `fd_to_cs_decapole` | 40 | 40 |
| `cs_to_ds_quadrupole` | 24 | 24 |
| `straight_dipole` | 42 | 37 |
| `straight_quadrupole` | 89 | 85 |
| **Distinct magnets selected for alignment** | **12,113** | **12,104** |

### Arc and DS alignment

The December 2026 SSS assembly note defines the tunnel position using the quadrupole magnetic
axes. Each sextupole is aligned to the quadrupole axis for its aperture. For each axis, cell 9
adds the same quadrupole displacement to both magnets, then adds an independent residual to the
sextupole. The two 100 µm per-magnet uncertainty budgets give a relative width of √(100² + 100²)
= 141.4 µm. There is no additional girder draw or individual 100 µm quadrupole shift.

| Quantity | Quadrupole relative to design | Sextupole relative to quadrupole | Sextupole relative to design |
| --- | ---: | ---: | ---: |
| x or y [µm] | 150 | 141.4 | 206.2 |
| s [µm] | 500 | 141.4 | 519.6 |
| Roll [µrad] | 150 | 141.4 | 206.2 |

These are Gaussian widths before truncation, excluding the optional survey. The note specifies
150 µm transverse placement. The previous 500 µm longitudinal and 150 µrad roll budgets carry
over provisionally. The longitudinal residual uses the previous 100 µm budget per magnet.

In the Z positron line, `sf2mr.0.p` follows `qf2a.0.p` in DS1R. The closest quadrupole centre
and a maximum 4.5 m face-to-face gap determine the pairing. Inspect
`sampled_errors['magnets']['sf2mr.0.p']['relative_to']` for the reference and
`['alignment']` on the same record for the residual. With `on_error_alignment = 1`,
`on_error_arc_quadrupole_shift_x` scales the shared horizontal placement and
`on_error_arc_sextupole_shift_x` scales the relative displacement.

With seed 12345 all four native lines passed checks of every translation and roll for 2,254
quadrupoles and 2,056 sextupoles per line. Each sextupole had one reference. Switching alignment
off restored the design placement. Removing the old girder draws changes later draws from the
same random stream, including field errors and BPM residuals. The field and BPM tolerances remain
unchanged. Start from the nominal lattice when switching from the previous alignment model.

Each beam has 2,254 arc/DS BPMs with horizontal and vertical residual widths of 40 and 20 µm.
The straight/IR group has 393 BPMs at Z and 389 at T, with 20 µm in both planes.
Both groups have a roll width of 500 µrad. With `on_error_bpm = 0`, BPM translations
follow the parent quadrupole. Arc and DS BPMs also follow its body roll.
Setting the switch to one adds the fixed residuals sampled for that seed.

- **SSXT sextupoles.** At Z and T, each beam has 104 individually powered SSXT sextupoles,
  13 in each arc. The catalogue previously grouped them into eight shared circuits.
  Every SSXT has nominal `k2 = k2s = 0`.
  Each follows the quadrupole plus the arc sextupole residual. The SF/SD manufacturing fields and skew-coil fits
  apply only to SF and SD. A residual field at zero SSXT excitation needs an absolute field input.
- **Arc octupoles.** Four of the 16 have no catalogue family: `oc1cl`, `oc1cr`, `oc1dl`
  and `oc1dr`, with the beam suffix. The lattice element type and position still select
  them for both the field and alignment groups.
- **Beam and energy differences.** The published family counts are 345/347 at Z and 359/361
  at T (positron/electron). Examples of beam-specific families are `DI0L` and `DI0LB`.
  Each report has 104 primary circuits. The nine-magnet difference in selected totals between Z and T
  comes from the straight sections, which have five fewer dipoles and four fewer quadrupoles at T.

### Select the magnets, then describe the error

Each error installer creates its own family switch. Magnetic-centre and skew trim-coil errors share the field switch.
The constructor and optics correction use the family names from
[`errors.py`](lattice_preparation/errors.py). Calling `errors.disable_error_families(line)`
sets the installed switches to zero so the nominal optics can be calculated. The installed errors and
their sampled values stay on the line. An alignment-only recipe needs no field reference radius.

`magnet_categories`, `families`, `circuits` and `elements` contribute a **union** of names within one
prescription. An optional `family_pattern` filters the result by catalogue family. A prescription can select
exact elements directly. To select individual magnets by name for a custom `field_errors` entry, run

```python
selected_names = errors.select_field_elements(line, r'^qf2a\.\d+\.[pe]$')
```

Use the list as the sole `elements` selector of its own prescription. A slice selects its parent
and repeated placements of the same Xsuite element select it once.

After a new draw in cell 9, `sampled_errors['selection_counts']` gives the count per static
prescription after exclusions. A recognized category can have zero members on a given line.
An unknown category or field setting raises an error before installation. A custom category is valid
when it is supplied by the family mapping or recorded in a previous installation.

```yaml
field_errors:
  - magnet_categories:
      - arc_sextupole
    family_pattern: '^SF.*$'
    units: '1e-4'
    harmonics:
      b3: {systematic: 0, random_sigma: 2}
```

This example draws a relative normal sextupole error for each selected physical magnet. Its input width is
two parts in ten thousand of the main field at the reference radius. An optional `name` identifies the
result when inspecting it. Different magnets receive independent draws. Pieces identified as belonging to
the **same physical magnet** share its draw. Each additional prescription affecting that magnet adds its own
contribution.

| Recipe key | What is installed |
| --- | --- |
| `field_errors` | Normal and skew multipoles. Each prescription can contain several harmonics, or several terms for the same harmonic. |
| `skew_trim_coil_induced_errors` | Cell 10 connects the induced field components to the sextupole coupling trim installed in cell 8. |
| `magnet_misalignment_errors` | Translations `shift_x`, `shift_y`, `shift_s` [m] and roll `rot_s_rad` [rad]. For arc sextupoles, `relative_to: arc_quadrupole` makes these residuals relative to the quadrupole. Overlapping prescriptions add. |
| `girder_misalignment_errors` | Optional independent support motion for the original optics recipe. Mutually exclusive with the SSS prescription. |
| `magnetic_centre_errors` | Equivalent field-centre offsets on quadrupoles, added to the mechanical and girder shifts and controlled with field errors. Adding independent dipole terms for the same displacement would double count it. |
| `bpm_readout_errors` | Post-BBA offsets relative to the parent quadrupole. Arc and DS BPMs add their residual roll to the quadrupole body roll. |
| `element_error_overrides`, `excluded_elements` | Replace selected static parameters for named elements, or exclude named elements from error selection. |

`systematic` gives the deterministic value and `random_sigma` the nonnegative width of a zero-mean Gaussian
**before** truncation. Magnet placement, girder and BPM axes with only `random_sigma` have zero systematic offset.
The Z and T recipes redraw values outside ±2.5 input sigmas and use SI units for misalignments. Custom
recipes can supply numeric shift and roll conversion factors in `alignment_units`.
On a fresh Z or T line, cell 9 creates `on_error_alignment`, `on_error_field` and `on_error_bpm` at zero.
Adding errors later preserves the current switch settings.
Set `line['on_error_field'] = 1.` for a field-only study. The random and systematic controls for
these three families start at one. Set `line['on_error_field_random'] = 0.` to keep only systematic field errors.
Changing a switch preserves the sampled values. The BPM switch controls its own readout residuals.
Its parent quadrupole’s displacement still enters the BPM reading.

### Long-range survey misalignments

One survey seed describes the wall-reference errors around the entire tunnel. Nearby components
are placed using many of the same references, so their displacements are correlated.
`survey_seed = None` skips this installation. Set `survey_seed = 7` to use published seed 7.
Cell 9 reuses `LT50+WIRE180_seed7.coo` beside the error YAML, or retrieves it from CERN GitLab if
it is missing. Alternatively, set `survey_seed` to the path of a local `.coo` file. A cached or
locally supplied file works offline. `error_seed` controls the independent draws from the error YAML.

The `survey_placement` class in `errors.py` fits a rigid transformation using wall references within 50 m
of each placement centre. It expresses three shifts [m] and three rotations [rad] at the element
entrance. Mechanical and survey rolls add to the Xsuite body attribute
`rot_s_rad_no_frame`. The lattice design tilt stays in `rot_s_rad`. The recipe axis and the
BPM readout angle retain the name `rot_s_rad`. At IPA the positron survey starts at half its
crossing angle and the electron survey at π minus half its crossing angle.
For a new geometry, verify the survey origin, direction
and wall-reference coverage. Magnets and BPMs on a shared girder follow one rigid motion,
evaluated at each entrance. Survey shifts and angles add to the existing small local alignment
errors. BPM readout includes the survey motion once, together with its local residual.

On the native 108.4 lines, published seed 7 covered 17,348 placed elements and 2,647
BPMs per beam at Z and 17,334 elements and 2,643 BPMs per beam at T. On all four lines,
the combined mechanical and survey rolls added once at the arc BPMs. Switching both
sources off restored the initial magnet body rolls. Both surveys start at IPA.
Cell 9 reads each line’s crossing angle and uses
`theta_cross.p / 2` for positrons (+0.015 rad) and `π − theta_cross.e / 2` for electrons
(3.126593 rad). The four corresponding IP positions agreed within 41 µm.
Mechanical and survey rolls preserve the design tilt, including the −π/2 vertical bends.

Set `line['on_error_survey'] = 1.` to activate the installed realization.
`line.metadata['tuning_errors']['survey']` records the seed filename, checksum and registration.
Use a fresh line to install a different seed.
`survey_revision` in `errors.py` identifies the placement code and published files used by the
toolkit. In an up-to-date `networkSeeds` checkout, use
`git diff <pinned-revision> origin/master -- tools/simulated_placement.py` to review changes to
that file since the recorded revision.
[CERN placement calculation](https://gitlab.cern.ch/be-gm-fp/networkSeeds/-/blob/57cc8a82d21ba4aed038ea9b6cdb0a2310e1d6fd/tools/simulated_placement.py)

### Field strengths, references and signs

- `bN` and `aN` are normal and skew field harmonics numbered from **1**. Xsuite `kN` and `kNs` start at
  **0**, so `b3` and `k2` describe sextupole order. `main` selects the design harmonic. For a generic
  multipole, a sole nonzero design order can identify the main component. Ambiguous orders require a
  declared `main_order` in Xsuite numbering.
- For a relative `bN/aN` error, `units: '1e-4'` multiplies the coefficient by 0.0001, and `fraction` uses it
  directly. `reference_radius` is in metres and the Z recipe uses 0.01 m. With `reference: live`, the error follows the
  **clean** main excitation as the machine is tuned. With `initial`, its reference is fixed at
  installation. Adding a later contribution uses the clean main field again.
- For absolute `bN/aN`, `b_ref` specifies the external field against which the coefficient was quoted. With
  `integrated: false` it is in T and the magnet length supplies the integral. With `true` it is already in
  T·m. `null` follows the main strength's length treatment. The conversion uses signed beam rigidity. Direct
  absolute `kN/kNs` takes a native normalized strength, e.g. `k2` in m⁻³ before length integration. Units
  can be specified per group or harmonic. With no supplied units, field harmonics use a fraction and native
  strengths use `native`.
- `reference_frame: line` means the input is already expressed in the selected beam's coordinates. In the Z recipe,
  `aperture_2_clockwise` identifies outer-aperture relative coefficients supplied in clockwise axes. For
  aperture 1 the normal coefficient of harmonic *n* gets (−1)^(n+N) and the skew coefficient gets
  (−1)^(n+N+1), where *N* is 1 for a normal dipole and 2 for a normal quadrupole. Aperture 2 has factor +1.
  Converting to counterclockwise axes contributes the same parity factor again. The product acts on the
  systematic value and each signed random draw. The width stays positive. Signed main strength already
  accounts for its polarity.
- Cell 6 builds `magnet_bore_mapping` automatically. The [magnet bore definitions](model_definitions/LCC_108.4.0/z/circuits/fccee_z_magnet_bores.yaml)
  give the beam direction, section boundary markers and bore number per beam and section (1 inner, 2 outer).
  Magnet and marker positions come from the selected lattice JSON. The electrical circuit catalogue supplies no bore numbers.
  Inspect `magnet_bore_mapping['magnets']['mbd.0.p']` for a magnet's region and bore (the `aperture` key).
  The map also holds `beam_name` and `beam_direction`. With no bore definitions for the selected beam,
  the map is `None` and line-frame errors can still run. Cell 9 uses the map for `aperture_2_clockwise` entries.
  The two native beam surveys confirm the outer and inner paths through all eight arcs and their 16 adjoining suppressors at Z and T.
  The arc paths are about 0.35 m apart. The 108 catalogue and bore files now use the same
  geographic arc names for both beams. Positrons traverse `ARC12` from `ipa` towards `ipb`,
  and electrons traverse it from `ipb` towards `ipa`.
  Each bore file lists the markers in beam tracking order, including
  the high-energy IPH boundaries at T. No straight/IR magnet symmetry
  has been established. Legacy `systematic_sign: alternating_arcs` is a separate systematic-only convention
  and cannot be combined with `aperture_2_clockwise`.

### Inspect magnet-bore signs

After cell 5 loads the Z bore definitions, run this in the same Python session to print one table per
beam. Each row shows the arc, its bore, and the sign factors for dipole and quadrupole harmonics.
Set `component='random'` to display the factors applied to random draws.

```python
magnet_bores = magnet_bore_definitions['beam_apertures']
error_sign_mapping = errors.build_error_sign_mapping(
    magnet_bores, magnet_bore_definitions['beam_directions'])
errors.print_error_sign_mapping(
    error_sign_mapping, magnet_bores, arcs=magnet_bore_definitions['arcs'],
    status=magnet_bore_definitions['status'], component='systematic')
```

## RF and initial beam parameters

Cell 11 uses the cavity settings already in the lattice for radiation compensation and the 6D Twiss calculation.

The [cell 11 comparison](PROJECT_HISTORY.md#radiation-and-matching) gives the energy loss,
tunes and four-IP beta functions before matching.

Cells 12 and 14 call `machine.get_machine_parameters()` with the collision points in `beam_beam_settings['ips']`.
For every model tag, the function configures the local `machine_and_beam_parameters_generator` from the
loaded line and its optics. Cell 12 passes `tw6d` and prints the initial parameters. Cell 14 uses
`tw_matched`. To display its results, run `machine.print_machine_parameters(matched_beam_parameters)`.
Both cells calculate a separate result for the opposing beam when present. A local lattice JSON uses
the same `model` selection. [Machine parameters](lattice_preparation/machine_parameters.py)

`prepare_beam_inputs(model, mode)` reads the operating point from
`model_definitions/<model>/<mode>/machine_parameters/fccee_<mode>_machine_parameters_input.yaml`.
An existing file works offline. If it is missing, `machine.get_mode_definitions(model)` reads the
consecutive `mode_dict` declarations from the tagged ACC-model `generate_parameter_table.py` using
GitLab line ranges. Then `prepare_beam_inputs()` saves just the requested mode in that YAML.
For the top-quark lattice, `mode='t'` selects the ACC-model point `tt`.
The local adaptation of CERN's `MachineAndBeamParametersGenerator` lives in [machine_parameters.py](lattice_preparation/machine_parameters.py).
The reference and the ramp use the `nohg_nocw` collision integrals, which omit hourglass and
crab-waist corrections. For `LCC_108.4.0`, both the [Z input](model_definitions/LCC_108.4.0/z/machine_parameters/fccee_z_machine_parameters_input.yaml)
and the [T input](model_definitions/LCC_108.4.0/t/machine_parameters/fccee_t_machine_parameters_input.yaml)
set `bs_lengthening` to 1.0 so cells 12, 14 and 16 use the calculated bunch length directly.
When creating a missing input for these two operating points, `prepare_beam_inputs()` replaces
the upstream factor (1.20 at Z, 1.18 at T) with 1.0. Existing YAML files and explicitly
supplied inputs take precedence.

<details>
<summary>Compare the local generator with the CERN source</summary>

**Check the generator for updates.** The constructor uses the local class offline. To compare
that class with CERN's current `master`, run this from the project root. Expect differences in
identifier spelling because the local class and methods use lowercase. The source record also
gives the checksum of the complete upstream file.
[Version used by the project](PROJECT_HISTORY.md#inspected-software-and-data)

```python
import ast
from difflib import unified_diff
from pathlib import Path
from urllib.request import urlopen

def generator_lines(source, class_name):
    cls = next(c for c in ast.parse(source).body
               if isinstance(c, ast.ClassDef) and c.name == class_name)
    return source.splitlines(keepends=True)[cls.lineno - 1:cls.end_lineno]

local = Path('lattice_preparation/machine_parameters.py').read_text()
url = 'https://gitlab.cern.ch/acc-models/fcc/fcc-ee-beam-beam/-/raw/master/fcceebeambeam/MachineAndBeamParametersGenerator.py'
with urlopen(url, timeout=30) as response:
    upstream = response.read().decode()
local_lines = generator_lines(local, 'machine_and_beam_parameters_generator')
cern_lines = generator_lines(upstream, 'MachineAndBeamParametersGenerator')
print(''.join(unified_diff(local_lines, cern_lines, 'local', 'CERN')), end='')
```

</details>

For an interactive comparison after cell 12, read a fresh copy of the tagged inputs, change one value
in memory and calculate the result with the same optics.

```python
trial_inputs = machine.prepare_beam_inputs(model, mode)
trial_inputs['mode_dict'][mode]['number of bunches'] = 10_000
trial = machine.get_machine_parameters(line, tw6d, model, mode, beam_beam_settings, inputs=trial_inputs)
machine.print_machine_parameters(trial)
```

A supplied dictionary goes directly into the calculation. The lattice still supplies the beam energy
and cavity voltages, and the Twiss table supplies the optics.

### RF inventory and beam parameters

`mode` selects the nominal RF frequency and tagged harmonic number in `mode_dict`. The
project uses that harmonic number for the reported RF settings and momentum acceptance.
Cell 12 reads every cavity on the selected line. It uses the lattice frequency in Hz, or computes
it as `harmonic × β₀c / circumference` when the cavity specifies a harmonic. It groups the signed
voltages by frequency and sums all RF passages for the parameter calculator. A cavity with zero
frequency and zero harmonic appears in the inventory and contributes no RF voltage.

- **108.4.0** has one powered frequency group near 600 MHz on its native lines.
  Each Z beam has one active cavity at 150 MV.
  Each T beam has two active cavities totalling 9.884109466 GV. Both operating points specify
  600 MHz and harmonic 181440. [108.4 parameter-table script](https://gitlab.cern.ch/acc-models/fcc/acc-models-fcc-ee/-/blob/LCC_108.4.0/generate_models/008_generate_parameter_table.py#L78-102)

This single-voltage approximation omits the relative cavity phases. For the small-amplitude synchrotron
tune with the actual RF settings, use `machine_parameters['qs']` from the 6D lattice Twiss calculation.
`qs_generator` is the analytic parameter-table estimate.
The returned `luminosity` is the shared generator's estimate using the four-IP average optics.

The horizontal and vertical β* inputs are the arithmetic means at IPA, IPD, IPG and IPJ. The
horizontal geometric emittance comes from radiation equilibrium. A cavity specified by harmonic
uses its effective lattice frequency. The generator takes the mean lattice
βᵧ* directly, sets the bunch population for 45 MW of synchrotron
radiation per beam, then applies the vertical tune-shift limit. The `nohg_nocw` equilibrium
uses the physical bunch population. The operating point's `bs_lengthening` sets
`bunch_length_factor`, which multiplies the solved length once. The generator's separate
`beamstrahlung_factor` multiplies population inside the integrals and stays at 1. In the
saved project dictionary, the existing key `beamstrahlung_factor` holds the **length multiplier**.
The generator and the lenses share the study crossing angle (15 mrad half angle by default).

Inspect `initial_machine_parameters` before matching and `matched_beam_parameters` after cell 14.
`machine_parameters['rf_by_frequency']` groups all cavity occurrences by their effective lattice
frequency in Hz. Each group lists its `names`, summed `voltage` in V and a `selected` flag indicating
whether its voltage contributes to the calculation. Repeated passages count separately. The selected
names and total voltage are in `rf_cavities` and `rf_voltage`. Both colliding and
synchrotron-radiation-only predictions are available as `bunch_length_bs`, `bunch_length_sr` [m]
and the corresponding fractional energy spreads. The collision setting selects the active pair.
The natural rms energy spread `energy_spread_sr` comes from `sigma_delta_sr()`.
The generator's `generator_damping_time` and the lattice's `longitudinal_damping_time` are
both in turns. The separate beam–beam ramp uses the lattice damping time.

**Cell 12 on LCC_108.4.0.** The table gives geometric emittances and colliding-beam rms values
with errors off and trims neutral, before tune matching or lens installation.

| Line | εx [nm] | εy [pm] | Bunch length [mm] | Relative energy spread [%] |
|---|---:|---:|---:|---:|
| Z positron | 1.16249 | 2.66098 | 14.31106 | 0.152037 |
| Z electron | 1.16243 | 2.66093 | 14.31112 | 0.152041 |
| T positron | 2.25458 | 2.25458 | 3.56972 | 0.196031 |
| T electron | 2.25483 | 2.25483 | 3.56960 | 0.196030 |

A separate numerical solve of the `nohg_nocw` equilibrium reproduced all four bunch lengths directly.
In the earlier check using the original tagged factors, all 45 cell 12 outputs for each
prepared beam matched the results from the corresponding native line.

### Tune and chromaticity matching

Cell 11 compensates the radiation loss and applies tapering before measuring each beam’s 6D optics.
Cell 13 calls `lattice_tools.tune_chroma_targets()` for each beam. It returns a dictionary with
Qx and Qy rounded to four decimals and dQx and dQy to two.

With `sideband = None`, the four targets stay unchanged. For a numeric setting, cell 13 calls
`lattice_tools.horizontal_sideband_target()` using Qx and Qs from that beam’s 6D Twiss.
Only `targets['qx']` changes. Zero selects the lower sideband, and 0.2 places Qx another 0.2 × Qs above it.
The default 0.2 comes from the
`FCCeePerformanceStudies` study settings for Z, W, H and top. [Original settings](https://gitlab.cern.ch/kskoufar/fcceeperformancestudies/-/blob/f10928e552411b316c0b2bfde6b4ed748fe775f7/studies/construct_lattice.py#L32-37)

`knobs.match_tune_and_chroma(line, targets, tune_knobs, chromaticity_knobs)` takes the four
values in `targets` (`qx`, `qy`, `dqx`, `dqy`) and returns the matched 6D Twiss.
For a study, you can supply your own target dictionary directly.

The helper `shared.lattice_tools.match_tune_chroma()` matches Qx and Qy with the QF2 and QD1
quadrupole trims, then dQx and dQy with the SF1, SF2, SD1 and SD2 sextupole trims from
`fccee_xsuite_tuning`. Each family can change both planes. Cell 13 then compensates the energy loss,
calculates the 6D Twiss and prints the achieved values alongside their targets. It saves the final
knob values for subsequent reference calculations. Cell 14 uses `tw_matched` for the machine parameters.
Earlier prepared lines keep their existing strength expressions.

The nominal matching tolerances are 10⁻⁶ in tune and 0.01 in chromaticity.
Compare `targets` with `tw_matched` for the selected beam and `opposing_beam_targets`
with `opposing_beam_tw_matched` for the other beam. The
[matching comparisons](PROJECT_HISTORY.md#radiation-and-matching) include runs with and
without the sideband adjustment and the earlier 4D target studies.

**Cell 14 with the 6D targets.** With `sideband = 0.2` and `bs_lengthening = 1.0`,
the matched beams have the following parameters before lens installation.

| Line | εx [nm] | εy [pm] | Bunch length [mm] | Relative energy spread [%] | Vertical tune shift |
|---|---:|---:|---:|---:|---:|
| Z positron | 1.16330 | 2.66163 | 14.31013 | 0.151990 | 0.08670 |
| Z electron | 1.16330 | 2.66163 | 14.31012 | 0.151990 | 0.08670 |
| T positron | 2.25556 | 2.25556 | 3.56984 | 0.196019 | 0.10405 |
| T electron | 2.25582 | 2.25582 | 3.56972 | 0.196017 | 0.10404 |

The shorter bunch raises the vertical tune shift at fixed emittance. At Z the generator
increases εy from 1.84964 to 2.66163 pm to maintain the limit of 0.08670. At T the shift
stays below the limit of 0.12, so εy remains at 0.001 × εx.

## Beam–beam lenses

With two lines, cell 15 installs one inactive lens at each collision IP on each beam.
A lens takes the matched emittances, bunch population, bunch length and transverse covariance
of the opposing beam at the same IP. Xsuite's `TwissTable.reverse()` expresses that beam's
optics in the tracked beam's frame. On the 108.4 T electron line at IPJ, for example,
the matched positron bunch supplies a horizontal rms size of 44.04 µm. The earlier single-line
estimate was 46.10 µm. For a single local line, the installer estimates the opposing optics by
reversing the selected line with the opposite charge. Lenses saved at these IPs are replaced
with the current settings. The default is 251 slices and zero initial strength.

On the native `LCC_108.4.0` Z and T lines with `sideband = 0.2`, all 16 lenses
were at their IP markers. Each lens reproduced the opposing bunch's charge, population,
longitudinal slice distribution and all ten transverse covariance terms at that IP.
Rerunning cell 15 gave the same slice data and four lenses per line. With the lenses off,
the largest relative change in an IP beta function was 1.74 × 10⁻⁹. The largest change
in the computed synchrotron tune was 5.62 × 10⁻⁷ on the T electron line. Tracking
test particles through each inactive lens preserved their coordinates to numerical precision.

### Ramp settings and convergence

Cell 16 calls `beam_beam.ramp_lenses()` to find the converged beta functions at each collision IP.
It returns `beta_history` and `ramp_result`. The latter holds the final parameters under
`beam_parameters` and, for two lines, `opposing_beam_parameters`. Both matched inputs stay unchanged.
Any per-IP luminosity estimate belongs in a separate performance study.
For a single line, the ramp passes the current optics to the CERN `sigma_z()` used in
cells 12 and 14. For two lines, it solves the two coupled longitudinal equilibrium equations
using the same CERN `nohg_nocw` collision integrals. Each equation uses its own ring damping
and the opposing bunch's population, lengths and IP sizes. The generator's `crossing_angle` is the full angle in radians, twice the
magnitude of `half_xing_angle`.
The longitudinal formulas in cells 12, 14 and 16 assume horizontal crossing for a nonzero angle.
They report an error if `xing_plane` requests a vertical or tilted crossing.

Cell 2 leaves `beam_beam_strengths = None` by default. Cell 16 selects `ramp_strengths`
from the current mode and the lines in memory. With both Z lines loaded it requests
`[0.5, 1.0]`, even when saving just one beam. T and the single-line approximation use
`[1.0]`. Set `beam_beam_strengths` to an increasing list of fractions to override this
choice. For example, `[1.0]` requests full strength first at Z. Failed trials still
trigger smaller steps.

The [Z ramp comparison](PROJECT_HISTORY.md#ramp-sequence) explains the 50% first step.
The [earlier convergence tests](PROJECT_HISTORY.md#earlier-convergence-tests) show why
the constructor verifies the final strength over additional iterations.

#### Opposing bunch population

At fraction `s`, each beam sees the opposing bunch population `s × N` in two calculations.
Xfields applies `scale_strength = s` to the kick and keeps the nominal slice populations.
The longitudinal solver uses `s × N` in the beamstrahlung integrals. The Twiss beta functions
provide beam sizes, so the solver still needs the population. At fixed sizes the integrals
for energy loss and excitation scale as `s²` and `s³` respectively.
[Xfields kick](https://github.com/xsuite/xfields/blob/main/xfields/beam_elements/beambeam_src/beambeam3d.h) ·
[Beamstrahlung integrals, Eqs. 1–2](https://arxiv.org/html/2404.09012v1#S2.SS1)

At each strength the calculation updates the transverse covariance of the opposing bunch at each IP.
The reference uses four-IP mean beta functions. The ramp uses the local beta functions at each IP.
The generator sums the damping and excitation contributions for all collisions before solving.
In the single-line, equal-beam approximation this yields one equilibrium length shared by
both beams. The generator applies the mode's length factor once to this colliding length.
The SR-only length uses the lattice longitudinal inputs directly.

The constructor supplies the bunch length and half crossing angle φ. The slicer calculates
the slice centres and widths from that length. For beamstrahlung, Xfields takes the slicer's
width Δζ at installation and computes Δζ* = Δζ / cos(φ) for the collision frame.
Before each new Twiss the ramp updates the installed slices from the opposing bunch length.
It refreshes Δζ for reloading the lens and Δζ* for quantum beamstrahlung tracking.

A rejected step restores the last accepted centres and widths. The ramp starts at the first
`Cavity` in the line (`rf600.p` or `rf600.e` at Z) and restores the original starting point afterwards.
Its forward 6D Twiss uses ±22.5 nm test-particle
offsets in `x` and `y` at that cavity. All six one-turn matrix steps use the same 2.25% scale
relative to the default Xsuite one-turn-matrix steps.

#### Iteration and convergence tests

At each two-beam iteration, both 6D Twiss tables are calculated at the same strength. At each IP,
the ramp reads each bunch's forward transverse covariance at the entrance to its own
`beambeam_<ip>` lens. It expresses that covariance in the opposing beam's frame and uses it to
update the other lens. Under frame reversal, `x` and `py` change sign, so covariance terms
12, 13, 24 and 34 change sign. Both updates use optics from the same iteration.

**Two-beam equilibrium.** Anderson mixing updates the ten independent transverse
covariances per IP and beam together with both bunch lengths. At four IPs this gives
82 values. The difference between the calculated and installed values is the residual.
Each covariance uses its starting rms product σᵢσⱼ as a scale and each length uses its
starting value. This gives horizontal sizes, vertical sizes and lengths comparable weight.
The solver uses up to 20 successive differences to reduce the residual by least squares
and takes 60% of the remaining correction. This factor only controls the numerical step.
The requested bunch population stays fixed. The single-line approximation continues
to use direct updates.

The bunch-length calculation and beta convergence test use the IP markers. At each strength,
cell 16 checks both bunch lengths and each beam's `betx` and `bety` at every IP. For each
quantity it adds the absolute relative changes over the last five updates. Every sum must
be at most 1%. A 0.6% increase followed by a 0.6% decrease uses about 1.2% of movement.
The default allows 20 updates to find the first quiet window. The ramp advances once
that check passes. It keeps the accepted beam and lens settings in memory and resumes
from them for 20 more updates at the proposed final strength. Every individual beta and bunch length must remain within 1%
of its value at the start of the hold, and the final five updates must also pass the
accumulated-change test. Mixing continues from the first quiet window through confirmation.
Each new strength starts a fresh history. Before accepting a two-beam result, cell 16
recalculates the physical inputs without mixing. The largest scaled residual must be at
most 0.01 by default. It applies these inputs, repeats both Twiss calculations and checks
the window and hold limits again. Both lines roll back together when a step fails.
The paired longitudinal solve
requires both residuals to be within 10⁻⁸ of their respective natural bunch-length squared
after normalization to the ring damping. The single-line
ramp checks the residual of the longitudinal equation at the unscaled length, including when
the CERN solver returns its SR fallback. The tolerated residual is `1e-8` times
`2 * length**2 / damping_time`. Energy spread uses the resulting bunch length, the
synchrotron tune and slip factor from the current ramp Twiss.

In single-line mode, if reverse Twiss fails, the current tracked-beam optics supply the opposing bunch sizes and the
function prints which iteration used that approximation.

#### When a step fails

If a trial gives no usable tracked-beam Twiss, bunch-length equilibrium or converged IP beta functions, cell 16
restores the last successful state and tests halfway between that strength and the failed trial.
After an intermediate success it retries the higher strength from the newly converged optics
and can resume the requested sequence. If the higher strength remains unreachable, the search stops
when the bounds differ by at most `beam_beam_strength_resolution` (2.5 percentage points
in cell 2). The standalone function accepts a finer resolution for dedicated studies.
If a final hold fails, cell 16 steps back through previously accepted strengths and confirms
each candidate before returning it. Below the first ramp point it tries half that strength
down to the same resolution. If no positive step succeeds,
it checks the forward Twiss at zero strength and retains the matched beam parameters.
Invalid ramp settings raise an error.

### Reading the ramp result

The convergence table records each accepted strength, IP, plane, beta function in metres and
iteration count. The count excludes the separate unmixed check. `beta_beating` gives
the largest beta change in the final update.
`window_change` gives the largest sum over the final five updates, including bunch lengths.
`hold_change` gives the largest excursion from the start of the 20-update hold. It is
blank (NaN) for intermediate strengths that received only the short check. All three are fractions.
In two-beam mode the
`beam` column identifies the positron (`p`) or electron (`e`). Both ramp outputs are `None`
when collisions are off. [Ramp and equilibrium calculation](lattice_preparation/beam_beam.py)

On all four 108.4 lines each lens is immediately upstream of its IP marker. For example,
at 30% strength on the Z electron line at IPA, the vertical Twiss alpha was −0.07834 at the
lens entrance and +0.07762 at the marker. Sampling at the entrance gives the incoming
bunch, consistent with Xfields exchanging slice moments before the first kick in
quasi-strong–strong tracking. [Xfields moment exchange](https://raw.githubusercontent.com/xsuite/xfields/main/xfields/beam_elements/beambeam3d.py)

At the end of the ramp, `compute_beam_beam_tune_shift()` estimates the small-amplitude tune shifts
at full bunch population. It uses the first collision IP's beta functions and Gaussian beam sizes, neglecting hourglass.
The crossing-plane size becomes `hypot(sigma, bunch_length_bs * tan(half_xing_angle))`.
This is the horizontal size for `xing_plane = 0` and the vertical size for `np.pi / 2`.
Both angles are in radians. The standalone tune-shift function supports these two planes modulo π.
The constructor's longitudinal calculation requires horizontal crossing at nonzero angle.
[Zhou et al., Eq. 18](https://doi.org/10.1103/PhysRevAccelBeams.26.071001)

After cell 17, `tw_final` describes the lattice with the collision kicks switched off.
For a run with collisions, `ramp_result['beam_beam_strength']` gives the
strength used for the recorded bunch length and energy spread. The `target_reached` flag in
the same dictionary says whether the ramp reached its final requested strength. When a positive
step succeeds, `beta_star_ips` identifies the first IP reported in the scalar `betastar_x` and
`betastar_y` fields. The bunch-length calculation uses all IPs in `beam_beam_settings['ips']`.
With collisions disabled, the lens list is empty and cell 17 calculates the final optics directly.

Use `beta_history` for the collision-on IP beta functions at the retained strength.
The [tracking comparison](PROJECT_HISTORY.md#earlier-tracking) used earlier bunch-length
factors. Tracking with both bunches evolving remains an open check.

### Collision results

**Cell 16 with the same population fraction in both calculations.** On the two native
`LCC_108.4.0` beams, the default ramp with `sideband = 0.2` gave the following results.
A fresh 6D Twiss reproduced the retained beta functions at each IP. Each IP entry gives
βx in metres and βy in millimetres with collisions on.

| Mode | Beam | Strength | Bunch length [mm] | IPA βx / βy | IPD βx / βy | IPG βx / βy | IPJ βx / βy |
|---|---|---:|---:|---:|---:|---:|---:|
| Z | Positron | 100% | 14.1916 | 0.0850 / 0.520 | 0.0850 / 0.519 | 0.0850 / 0.519 | 0.0850 / 0.519 |
| Z | Electron | 100% | 14.6879 | 0.0848 / 0.524 | 0.0848 / 0.525 | 0.0848 / 0.525 | 0.0848 / 0.524 |
| T | Positron | 100% | 3.9068 | 0.4775 / 1.277 | 0.5070 / 1.255 | 0.5241 / 1.270 | 0.4617 / 1.289 |
| T | Electron | 100% | 3.9085 | 0.5069 / 1.256 | 0.4773 / 1.277 | 0.4616 / 1.289 | 0.5241 / 1.271 |

Both modes used the 22.5 nm step and `bs_lengthening = 1.0`. At Z the ramp converged
at 50% after 9 updates and at 100% after 14 updates. T reached 100% on the first
attempt after 8 updates. Both passed 20 further updates and the unmixed check.
Cell 16 used 94 forward Twiss calculations at Z and 62 at T.

The [Z and T rebuild](PROJECT_HISTORY.md#z-and-t-rebuild) records the inputs and the
checks performed after reloading all four reference lines.

## Save and reload

The `development` branch includes the prepared [Z](prepared_lattices/LCC_108.4.0/z/) and
[T](prepared_lattices/LCC_108.4.0/t/) lines for both beams and their machine-parameter YAMLs.
The reload example below works directly after cloning this branch. A default two-beam run
overwrites the local reference files for the selected mode.

### Filenames and beam selection

Cell 16 sets `machine_parameters` and `opposing_beam_final_parameters` after the ramp.
With collisions disabled, both beams keep their matched values and `beta_history` and
`ramp_result` are both `None`. Cell 18 saves only the beams
requested by `beam_selection`, even when the ramp used both lines.

Cell 18 writes to `prepared_lattices/<model>/<mode>/`. The filename in cell 2 determines the
study name. Selecting both beams adds `_p` and `_e` to the lattice and parameter filenames.

| `output_file` | `beam_selection` | Lattice | Machine parameters |
| --- | --- | --- | --- |
| `'prepared_lattice.json.gz'` | `'both'` | `prepared_lattice_p.json.gz` and `prepared_lattice_e.json.gz` | `prepared_machine_parameters_p.yaml` and `prepared_machine_parameters_e.yaml` |
| `'prepared_lattice.json.gz'` | `'p'` or `'e'` | `prepared_lattice.json.gz` | `prepared_machine_parameters.yaml` |
| `'study.json.gz'` | `'both'` | `study_p.json.gz` and `study_e.json.gz` | `prepared_machine_parameters_study_p.yaml` and `prepared_machine_parameters_study_e.yaml` |
| `'study.json.gz'` | `'p'` or `'e'` | `study.json.gz` | `prepared_machine_parameters_study.yaml` |

Each run writes one report for the selected beams. The default name is `fccee_lattice_metadata.html`.
Using `'study.json.gz'` gives `fccee_lattice_metadata_study.html`. A single-beam run with the
default name replaces the shared report. Use distinct study names to keep separate runs.

After the ramp, each YAML contains that beam's matched parameters and its own bunch sizes at the
same retained collision strength. Use a `.json` filename for uncompressed output or set
`output_file = None` to skip saving.

### Which metadata to save

Open the [Z metadata report](prepared_lattices/LCC_108.4.0/z/fccee_lattice_metadata.html)
or the [T metadata report](prepared_lattices/LCC_108.4.0/t/fccee_lattice_metadata.html)
in a recent browser and select the positron or electron beam. Cell 18 fills
[`metadata_report_template.html`](lattice_preparation/metadata_report_template.html) with the
selected beams' data and writes one self-contained `fccee_lattice_metadata.html` per energy.
Search by name, key or value. Open a
record for its full contents and Python lookup. Each dictionary is marked **JSON + HTML** or
**HTML only**. **Download full metadata** exports the selected beam's complete dictionary as JSON.
Under `correction_knobs`, expand `orbit`, `optics`, `coupling` or `second_order_chrom` for
the magnet counts and searchable lists. Cell 18 builds those tables from the line even when
the saved JSON omits `correction_knobs`. The tables are separate from the metadata download.
The report includes SHA-256 checksums of the corresponding lattice and parameter files.

In cell 2, `save_metadata` defaults to `True` for all four dictionaries. Set an entry to `False`
to omit that dictionary from the saved line. For example, after construction you can set
`save_metadata['nominal_fields'] = False` and rerun cell 18. The working lines, HTML report,
installed expressions and YAML parameters keep their full information. Extra user metadata
stays in the JSON. Skipping a construction cell can leave its dictionary absent from both outputs.

| Dictionary | When to keep it on a reloaded line |
|---|---|
| `magnets_by_family` | Look up magnets by family, circuit, region or category in Python. |
| `correction_knobs` | Reuse the installed commands, their ordering and fitted reference values in the correction routines. |
| `tuning_errors` | Inspect or reuse installed errors, reproduce error summaries and read BPM offsets. Orbit correction assumes zero offsets when this mapping is missing. |
| `nominal_fields` | Recover clean integrated strengths after the live strengths change and reuse the original field references. |

Keep all four enabled when saving a line for further preparation. The existing Python routines
read `line.metadata` directly. They do not read the HTML automatically.

### Run parameters and input files

Cell 3 starts a fresh `lattice_io.lattice_inputs` record for the loaded model and strengths.
Cell 4 sets the default paths. Cells 5, 8 and 9 record the YAML files as they read them.
For example, set `knobs_path` before running cell 8 to use a custom recipe. Rerunning cell 4
afterwards leaves the recorded path unchanged. Skipped knob and error cells leave those entries out.
Inspect `inputs.files[beam]` for beam-specific files and `inputs.shared` for the shared YAML files.

In the saved YAML, `input_files.machine_parameters_input` points to the operating-point YAML for
the selected model and mode. `input_files.magnet_bores` is present when cell 5 loaded bore definitions.
For separate beam files, `input_files.partner_lattice` records the opposing beam line's source.

The JSON contains the selected line, its knobs and installed errors. The YAML records the selected
input paths, the first installed error seed (if available), the RF cavities, frequency and voltage,
and the beam quantities under `beam_parameters`. New files identify the calculation with
`beamstrahlung_model: nohg_nocw`. After a ramp, `beam_parameters` holds the final bunch sizes and
`matched_beam_parameters` holds the four-IP result from before the ramp, including its luminosity. With collisions off,
`beam_parameters` holds the matched result. The YAML value `error_seed` comes from the first
installation, even when more errors have been added or `tuning_errors` is omitted from the saved JSON.
In the YAML, `beam_beam.ramp_strength` records the strength actually reached in cell 16 and used
for the final bunch sizes. In the standard workflow, cell 17 then sets each lens to zero.
Cell 18 calls `get_beam_beam_lens_strengths(line)` from [beam_beam.py](lattice_preparation/beam_beam.py)
once when saving the JSON. It writes the same values to `beam_beam.saved_lens_strengths` in the YAML.
Injection cell 3 uses the same helper to check the reloaded line. With collisions disabled from a fresh lattice,
the ramp strength is null and the lens dictionary is empty.

### Loading a line with its parameters

From the repository root, a study can read the prepared line and its final machine parameters.

```python
from pathlib import Path
import xtrack as xt
import yaml
from lattice_preparation import errors

folder = Path('prepared_lattices/LCC_108.4.0/z')
line = xt.load(folder / 'prepared_lattice_p.json.gz')
magnets_by_family = line.metadata['magnets_by_family']
installations = line.metadata['tuning_errors']['installations']
first_seed = installations[0]['seed']
field_errors = errors.get_field_error_summary(line)
misalignments = errors.get_misalignment_error_summary(line)
with (folder / 'prepared_machine_parameters_p.yaml').open() as source:
    run_parameters = yaml.safe_load(source)
machine_parameters = run_parameters['beam_parameters']
```

### Reading error records

Cell 9 assigns the result of `install_static_errors` to `sampled_errors` (`None` on reuse).
Sampling notes and arc indices stay in those samples. In `line.metadata['tuning_errors']`, each
entry in `installations` records the `source`, `seed`, default `reference_radius_m` and
`gaussian_cut` for one set of sampled errors. The first entry is `installations[0]`.
The installers share one entry when they use the same samples. Each new sampling adds its own
entry in order. Older lines with the first recipe at the top level are supported on reuse and
export. The HTML report and JSON download show the same history under `tuning_errors`.

`magnets` is keyed by the physical magnet name. A magnet records its girder only when it has one.
The line and HTML report include `tuning_errors['girders']` only when independent girder
errors have been installed. Read it with `tuning_errors.get('girders', {})` to handle either case.
The current Z and T recipes use the quadrupole as the sextupole's alignment reference.
Their `sampled_errors['girders']` is empty, so the prepared lines omit that section.

#### Switches and counts

The HTML report and its JSON download list the available switches under `tuning_errors['knobs']`.
The prepared line stores the switches and their values in `line.vars`. Read a switch with
`line['on_error_field']` or list them with `errors.error_knob_names(line)`. This function
finds names beginning with `on_error_` and custom switches named in `field_settings`.
Cell 18 builds the list before applying `save_metadata`. If you omit `tuning_errors`, custom
switches still work by name after reload, but the field settings identifying them are absent.

The HTML report and its JSON download include `tuning_errors['counts']`, calculated from the
magnet categories at export. Each magnet counts once, even after several error installations.
The prepared line omits this summary. To calculate it from a reloaded line in Python, use

```python
from collections import Counter

magnets = line.metadata['tuning_errors']['magnets']
counts = Counter(m['category'] for m in magnets.values())
```

Cell 9 also provides `sampled_errors['selection_counts']` after a new draw. These counts are
per prescription, so a magnet selected by two prescriptions contributes to both.

#### Magnet alignment

When one rule supplies all the magnet's random offsets, `magnet['alignment']` stores its
`prescription_index` once. This is the zero-based position in `magnet_misalignment_errors`.
`magnet['alignment']['random']` holds the draws by axis in metres or radians.
Cell 18 also groups older per-axis records when they contain only this same index and the draws.

Different rules, multiple draws, nonzero systematic offsets and custom names keep the detailed
per-axis form. Each contribution has its own `definition` (the same zero-based index).
An omitted `systematic` means zero. An omitted `name` means the contribution's category,
which defaults to the magnet's category. An explicit `None` is preserved.
For arc sextupoles, `relative_to` names the quadrupole and the stored values are residuals.
The Python summary, HTML report and downloaded JSON show each axis with its defaults.
For either storage format, read the full alignment in Python with

```python
name = 'sf2mr.0.p'  # Z positron sextupole in DS1R
magnet = line.metadata['tuning_errors']['magnets'][name]
alignment = errors.expanded_alignment(magnet)
dx = alignment['shift_x']['random']
```

#### Field contributions

Each relative field contribution keeps its `random` draw and a `setting` number. Use this number
to look up the shared record in `line.metadata['tuning_errors']['field_settings']`. The record
gives the `harmonic`, `reference_radius_m` in metres, units, systematic coefficient, reference
convention and any aperture signs. Its `prescription_index` points to the entry in the input YAML
`field_errors` list and `prescription_name` gives the optional label. Both lists start at zero.
Direct inputs can have no YAML index.

For example, in the Z positron report open `tuning_errors`, search for `qd1a.27.p` and open the
magnet. Select setting `41` beside `b2` to see the full record. It refers to `field_errors[1]`,
named `arc_quadrupole_qd`. You can also search for `field_settings[41]` or `field_errors[1]`.
The table rounds the draw to six significant digits. The JSON keeps the full value.

The magnet stores the integrated main strength used for
the first relative error as `field_reference_strength`. A contribution with a different
reference keeps its own `reference_strength`. This works even when `nominal_fields` is omitted.
The Python summary, HTML report and downloaded JSON reconstruct the integrated errors from
these installation values. To expand one magnet, use `errors.expanded_field_errors(tuning_errors, magnet)`
with `tuning_errors = line.metadata['tuning_errors']`. Absolute and external-field contributions
keep their integrated values because the original length or beam rigidity can change.
This also applies if a later contribution uses a different main field order. Skipped terms
retain their status.

#### BPM offsets

In `line.metadata['tuning_errors']['bpm_samples']`, each BPM normally has one prescription.
This is the YAML rule that selects the monitors and sets their readout errors.
`prescription_index` is its zero-based position in `bpm_readout_errors` and `prescription_name`
is its optional label. The monitor's `random` dictionary holds the sampled residuals by axis.
Shifts are in metres and roll is in radians. The `systematic` dictionary contains only nonzero
offsets. If the dictionary or an axis is missing, its systematic offset is zero.

For example, in the Z positron report search `bpm_qd8m.7.p` under `bpm_samples`. It uses
`bpm_readout_errors[1]` (`straight_and_ir_bpms`). Search for `bpm_readout_errors[1]` to find
all monitors using that rule. The JSON download uses the same grouped records as the line.

Different rules across axes, overlapping contributions and additional seeds keep the detailed
per-axis records. Use `errors.expanded_bpm_sample(sample)` for a consistent per-axis view of
either form, including the zero offsets. For the live offsets including parent motion and
switch settings, use `errors.get_bpm_alignment(line)`.

`errors.get_bpm_alignment_variables(line)` returns the variable names used by orbit correction.
For each sampled axis, the name is `err_<bpm_name>_<axis>`. Only BPMs whose connections cannot
be reconstructed from `bpm_samples` keep an explicit entry in `tuning_errors['bpm_alignment_variables']`.
Each such entry gives all axes for that monitor. This covers custom names and survey offsets
on unsampled axes. The HTML report and its JSON download include the complete mapping.
For example, on the Z positron line, read the horizontal offset in metres with

```python
variables = errors.get_bpm_alignment_variables(line)
shift_x = line[variables['bpm_qd8m.7.p']['shift_x']]
```

#### Sextupole trim coils

Each installation in `tuning_errors['sextupole_trim_errors']` stores its `calibration`,
`reference_rigidity_t_m` and `variable_prefix` once. Each sextupole in `elements` keeps
`element_name`, `calibration_family`, `category` and `knob`. Cell 10 uses the prefix and magnet
name to recover the variables for the coil current, host excitation and calibrated harmonics.
It verifies the connections before reusing them. The cell's `sextupole_trim_summary`, HTML
report and JSON download include the full variable names. To read the first coil after reload,
use

```python
model = line.metadata['tuning_errors']['sextupole_trim_errors'][0]
coil = errors.expanded_trim_model(model)['elements'][0]
current_a = line[coil['current_a']]
```

Older installations with explicit names still work. When saving them again, cell 18 shortens
the records only if it can recover the original entries exactly.

### Summaries and nominal strengths

Use `errors.get_field_error_summary(line)` after installation or reload. It reads both shared
settings and older inline records and gives the strengths at installation even if live strengths
have changed. The summary keeps the existing column names `definition`, `name`, `error_type`
and `reference_radius` for compatibility with Python scripts.
`errors.get_misalignment_error_summary(line)` gives each contribution separately,
including the sextupole residual relative to its quadrupole. Neither report changes the line or
draws new errors.

`line.metadata['nominal_fields'][name]['initial_strength']` stores the clean integrated main
strength before field errors. On a bend, quadrupole, sextupole or octupole this is the only
value stored in that record. Use `circuits_and_families.main_field(line, name)` to read the
order, skew flag, live strength and initial strength together. Matching can change the live
strength. Generic `Multipole` elements also keep the design order, skew flag, component variables,
initial component values and installation flag because errors share their `knl` and `ksl` arrays.

### Knob connections and matched settings

For orbit, optics, coupling and second-order chromaticity, the records keep the knob order,
target field and any signed weights. The installers, trim-coil model and correction routines
recover the connected magnets from Xsuite when needed. The same lookup works after reload.

```python
from lattice_preparation import knobs

record = line.metadata['correction_knobs']['coupling']
groups = knobs.knob_magnet_groups(line, record)
magnets_by_knob = dict(zip(record['knobs'], groups, strict=True))
```

Each group follows lattice order and counts a sliced magnet once at its parent. The helper
also reads older saved lists, including the pieces of a split skew coil. IP calibration
associations stay in the line. When the constructor inserts additional correctors,
`added_correctors` identifies which ones it created.

Cell 13 records
`matched_knob_values` and, for groups with a switch, `matched_switch_value` for tunes and
chromaticity on each line. Before matching, the knob values default to zero for additive
knobs and one for scales. `prepare_reference()` restores the recorded values and clears
local trims before computing the 4D reference. The preparation and correction routines
also read the previous key names on older lines. When reading an older record directly,
use `knobs.strength_knob_record(line.metadata['correction_knobs']['tunes'])` to see the
current names without changing the line.

## Off-momentum injection

Run `python injection_tuning/000_injection.py` from the repository root or open the
[eight numbered cells](injection_tuning/000_injection.py) with `injection_tuning` as the working
directory. The [helpers](injection_tuning/injection.py) use Xsuite directly. Cell 3 reads the YAML
with `shared.paths.read_yaml()` and checks the lenses with `beam_beam.get_beam_beam_lens_strengths(line)`.
Loading a prepared beam leaves the machine-parameter generator and circuit catalogue unloaded.
No preparation step is repeated and no files are written.

**Z clearance fails with the reference inputs.** Near the horizontal synchrotron sideband the
local dispersion changes sign. For `z_p` and `z_e`, respectively, the signed estimates are
−24.78 and −18.56 mm, while the actual orbit shifts are +13.68 and +12.60 mm. The trial
orbits also have negative longitudinal damping. The 32-particle, five-turn check measures
survival only. The saved lines have no physical septum aperture. Review the separation
condition before interpreting these launches as injection settings.

- Cells 1–4 select `mode` and `beam_selection`, load the paired JSON and YAML, and start the ring at
  `septum.p` or `septum.e`. Use the final `beam_parameters` with mean radiation and the lenses off.
  At T, supply the injected geometric emittances, rms bunch length and relative momentum spread
  in cell 2 before continuing to cell 5. The reference Z values describe the incoming bunch.
- Cell 5 applies `shift_zeta = -slip_factor * delta_offset * line_length` to a copy for 6D
  optics. Both covariances include dispersion and use `bunch_length * energy_spread` for the
  longitudinal emittance. The separation magnitude is `S = 5*sigma_x_c + thickness + 5*sigma_x_i`.
  The reference update `delta = -abs(S / Dx_i)` jumps across the horizontal integer tune at Z.
  Once two trials bracket the solution, bisect the same equation to relative tolerance 0.001.
  Check the actual difference of the two closed orbits against the signed target separately.
- Cell 6 reports the collimation and septum bump estimate. It leaves the four kickers unchanged.
  Cell 7 samples the full 6D Gaussian at the off-momentum orbit. Adding the target separation
  again would double count the dispersive displacement.
- Cell 8 tracks a copy of the bunch on the original ring at the achieved beam–beam strength
  with quantum synchrotron radiation and beamstrahlung. Inspect `monitor` at the septum and
  `particles` after tracking. The initial bunch has a fixed seed. Quantum tracking is stochastic.
  The cell restores mean radiation and switches the lenses off.

## Correction and performance studies

- The bundled [optics reference JSON](optics_tuning/workflows/fccee_z_lcc.json) and
  [original error recipe](optics_tuning/error_recipe.py) reproduce the source workflow. Its official
  acc-model tag is unknown. Use the model-specific YAML with the official Z lattice.
- In [optics_tuning/workflows](optics_tuning/workflows), `000_install_errors.py` adds legacy errors to the
  bundled reference. `001_install_correction_knobs.py` takes an **already knob-prepared** input, completes
  switch metadata and writes `fccee_z_lcc_correction_knobs.json`. The output of 000 alone lacks those
  controls. `002_correct.py` saves the accepted fraction in `line.metadata['error_ramp_fraction']`
  with the corrected or partial machine. `003_analyze_after_correction.py`
  runs the momentum scan. Run the handoff from the repository root using
  `python -m optics_tuning.workflows.001_install_correction_knobs --input /path/to/prepared_errors.json`.
  `002_correct.py` switches radiation off on the loaded line for its 4D reference and correction.
  Its default `error_strengths` ramps alignment, field and BPM errors to 1. It also ramps
  `on_error_girder` if the input has a separate girder model. For a line prepared
  with a tunnel survey, enable the `on_error_survey` entry to include it in the correction ramp.
  Regenerate older inputs containing `on_errors` from the nominal lattice before using the family-based ramp.
  The correction study owns BPM selection, reference optics, response calculation, ramps and convergence.
  Uninstrumented BPM coordinates use zero offsets. Installed BPM errors remain live during ramps.
- [da_ma_6d.py](performance_observables/da_ma_6d.py) evaluates finite-turn transverse and initial-momentum
  survival and optional amplitude detuning. A Touschek lifetime calculation needs additional physics.
  An actual two-line beam–beam configuration needs separate review.

## Verification and limitations

For the prepared `LCC_108.4.0` lines, `002_correct.py` uses the 4D reference below.
These values come from `prepare_reference()` with radiation, collisions and errors off,
the fitted family knobs restored and `delta_chrom=2e-4`. Cell 13 uses tapered 6D optics.

| Line | Qx | Qy | dQx/dδ | dQy/dδ |
| --- | ---: | ---: | ---: | ---: |
| `z_p` | 170.133338 | 138.199968 | 4.063873 | 5.103131 |
| `z_e` | 170.133335 | 138.199968 | 4.062265 | 5.091213 |
| `t_p` | 338.170582 | 147.240011 | 2.575338 | 6.926244 |
| `t_e` | 338.170572 | 147.240014 | 2.562050 | 6.935156 |

On all four lines, resetting perturbed commands with `prepare_reference()` reproduced the
reference orbit, dispersion, beta functions, tunes and chromaticities. All seven correction
response matrices built successfully. These checks cover the clean starting point of the ramp.

- Cell 18 saved all four native `LCC_108.4.0` lines (`z_p`, `z_e`, `t_p`, `t_e`) after
  both modes reached 100% beam–beam strength with the 22.5 nm Twiss step.
  Each JSON reloaded in a fresh Python process with all four beam–beam lenses off.
  The closed orbit, dispersion and beta functions around the ring, tunes, chromaticities
  and radiation equilibrium matched cell 17 exactly. After restoring 100% strength,
  a 6D Twiss from each beam's first RF cavity reproduced all 32 cell 16 beta values
  exactly (two planes at four IPs on four lines).
  Each line retained its variable values and expressions, knob and error records, and 251
  slices per lens. Each companion YAML retained the matched and colliding beam parameters,
  RF settings, opposing beam name and input paths for that line.
- YAML duplicate harmonic keys retain the last value. Use a list under one harmonic or separate
  contributions to add terms.
- Already sliced sextupoles need a reviewed coupling-parent treatment. A magnetic-centre recipe
  outside arc quadrupoles currently uses the arc harmonic controls.

## Source provenance and adaptations

The correction baseline comes from `fccee_xsuite_tuning`. `FCCeePerformanceStudies` supplied the
constructor sequence, the beam–beam ramp and field-error conventions. The design multipole and its clean
reference are resolved locally. [Optics tuning source](https://github.com/xsuite/fccee_xsuite_tuning) ·
[Source and decision record](PROJECT_HISTORY.md)

Operating points come from the selected lattice tag. The reference calculation and ramp use a local
copy of the CERN beam–beam generator. [FCC-ee ACC-model repository](https://gitlab.cern.ch/acc-models/fcc/acc-models-fcc-ee) ·
[CERN beam–beam project](https://gitlab.cern.ch/acc-models/fcc/fcc-ee-beam-beam)

## Decisions and roadmap

1. Review the entire optics correction strategy,
   including reference optics, responses, reset values, ramps, convergence and rollback. Include measurement
   noise for orbit, tune, phase and RDTs at the observable stage. Agree units, correlations and redraw
   timing. The phase-noise units in the tuning table remain to be confirmed.
2. Confirm the SSS longitudinal and roll budgets, the field harmonics remaining after magnetic-axis
   alignment and the common placement of both apertures in the two beam frames. A shared random seed
   alone does not establish this physical correspondence. Review BPM and beam-based alignment,
   future ground-motion inputs, other modes and two-beam isolation as their studies require.
   Electrical circuit wiring, remote tagged definitions,
   nonlinear tuning and booster studies each need an agreed scope.
3. IP dispersion and slope use SDY/SFX pairs at all four collision IPs. The fit targets independent
   IP values and both original dispersion values at the exit. For large commands, check the full ring.
   The horizontal and vertical waist knobs use independently powered QF1A/B and QD0A/B sections in the same four insertions.
   The eight coupling trims control both RDTs. Confirm the available skew
   windings, independent powering and integrated strength limits at the selected quadrupoles before
   using the knobs on hardware.
4. Compare the unscaled `nohg_nocw` equilibrium at Z and T with
   tracking. A future hourglass treatment should be validated for each operating mode.
   [Collision integrals](https://arxiv.org/html/2404.09012v1#A2.SS1)
5. Decide the acceptable IP coupling error and exterior residual for simultaneous commands.
   The [pair scan](PROJECT_HISTORY.md#coupling-calibrations) quantifies both at Z and T. Same-sign imaginary commands at ±0.0001
   produced the largest residual with the saved weights.
6. Check the full-strength Z candidate with tracking in which both bunches evolve.
   Examine the vertical half-integer and changes in beam sizes at each IP. Compare the
   unequal T dynamic betas with tracking. Use the same fraction of each nominal population
   for the kicks and the longitudinal equilibrium.

## Working rules

[AGENTS.md](AGENTS.md) holds the shared development and approval rules.
Use the [IP calibration procedure](#ip-calibration) when fitting knob weights.
When matching the optics, leave fitted settings applied as in [cell 13](#tune-and-chromaticity-matching).
A future project skill should link to this guide. Installation of Xsuite skills was deferred.
