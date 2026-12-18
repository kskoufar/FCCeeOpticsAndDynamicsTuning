# FCC-ee optics and dynamics tuning

## Scope and current state

This project prepares an Xsuite lattice once so collider and booster studies can use the same machine,
controls and error definitions. **Run the numbered constructor cells** to load either beam and its
circuit catalogue at Z or T, group the magnets, report the nominal optics at the four collision
points and install the tune, first-order and second-order chromaticity, orbit, local quadrupole
and coupling trims, plus local vertical-dispersion and slope knobs at each collision IP.
Both modes also have real and imaginary `f1001` and `f1010` commands at each collision IP.
Both have horizontal and vertical waist knobs. The horizontal waist uses the measured quadratic
trim at each magnet. The T-mode coupling calibration remains under review.
Cell 8 also installs any `CUSTOM` knobs in the recipe.
Cell 9 installs magnet placement, static field errors and BPM readout offsets at Z and T.
The three family switches start at zero. Optional cell 10 connects the configured sextupole trim-coil fields.
Cell 11 compensates the radiation loss and calculates the 6D optics for the selected beam.
Cell 12 reads the RF cavities on the selected line and calculates the initial machine parameters.
Cell 13 uses each beam’s tapered 6D optics for its tune, chromaticity and sideband targets.
Cell 14 recalculates the machine parameters from the matched 6D optics
for all four lines. With collisions enabled, cells 15–17 install lenses, ramp both beams
together and switch the lenses off for the final optics. Cell 18 optionally saves one or both beams.

With collisions enabled, cell 16 starts at 50% for two Z lines and tries 100% next.
T and the single-line approximation start at 100%. The ramp retains the strongest converged setting.
For two beams it uses Anderson mixing and verifies the result with an ordinary update.
The saved lines reopen with their lenses off. Nonlinear tuning, injection and booster workflows are planned.

The [constructor](lattice_preparation/000_construct_lattice.py) selects the model and energy, reads the
circuits, installs the knobs and errors, and calculates the machine parameters. Edit the
[knob weights](model_definitions/LCC_108.4.0/z/knobs/fccee_z_knobs.yaml) and
[error tolerances](model_definitions/LCC_108.4.0/z/errors/fccee_z_errors.yaml) in the active YAML files.
Their comments explain the inputs and identify their sources.
The knob YAML starts with ring-wide settings, followed by IP dispersion, coupling and waist weights.
In 108.4 the arc quadrupole dipole harmonics and sextupole trim-coil fields use `on_error_field`.
Mechanical alignment and BPM readout have their own switches.

## Run and environment

Use a Python environment with Xsuite, NumPy, SciPy, mpmath, pandas and PyYAML. Excel catalogue conversion needs
openpyxl. Plots use Matplotlib and optional amplitude detuning uses nafflib. Cell 2 defaults to
`LCC_108.4.0`, Z and both beams. Run from the repository root.

```sh
python lattice_preparation/000_construct_lattice.py
```

For interactive work in VS Code, set the Interactive Window working directory to `lattice_preparation` and
start with cell 1 (**Imports**). For IPython, run these commands from the repository root.

```python
%cd lattice_preparation
%run 000_construct_lattice.py
```

The shared helpers live in the project's `shared/` folder. Cell 1 adds the project root to Python's
import path when needed, so the constructor and studies both import from `shared.lattice_tools`.
The separate optics workflow runs from the repository root with `python -m`. Run the test suite there with
`python -m pytest -q` in an environment with pytest and pytest-mock.
Use `tests/test_construct_lattice.py` for checks that run the numbered cells. Direct checks of
error selection and installation belong in `tests/test_error_prescriptions.py`. Individual
physics components, the catalogue and model downloads have their own test modules.
Temporary test outputs are removed after each test. For a manual constructor check, use `OUTPUT_FILE = None`.
When testing save/reload itself, write all outputs in a temporary directory and remove them after verification.

After running cell 1 (**Imports**), type `errors.sample_errors?` in IPython or the VS Code Interactive
Window for the signature and description. Use `knobs.install_coupling_knobs??` to see the source as well.

## Constructor workflow

Cells 1–7 establish the nominal lattice, 8–10 install knobs and errors, 11–14 calculate and match
the optics with radiation, and 15–18 prepare the beam–beam lenses and save the line. The optional IP
calibration calls are grouped together in a foldable block in cell 8.

| Cell | What it does | What you can inspect |
| --- | --- | --- |
| 1 | Import Xsuite and the preparation modules. | `xt`, `lattice_io`, `circuits`, `knobs`, `errors`, `machine`, `beam_beam`, `lattice_tools` |
| 2 | Select the lattice, operating mode, beam, knob modes and study settings. | `MODEL`, `MODE`, `BEAM`, `LOCAL_MODEL`, `ERROR_SEED`, `SURVEY_SEED`, `tune_type`, `chromaticity_type`, `SIDEBAND`, `BEAM_BEAM`, `OUTPUT_FILE`, `SAVE_METADATA` |
| 3 | Load the selected beam and its strengths. Load both real lines for `BEAM = 'both'`, or the opposing beam when available for a collision study. | `model_path`, `strengths_path`, `line_name`, `line`, `line.env`, `line.particle_ref`, `opposing_beam_line`, `opposing_beam_line_name`, `inputs` |
| 4 | Select the definition files for the model and mode. | `model_definitions_dir`, `circuits_path`, `opposing_beam_circuits_path`, `magnet_bores_path`, `knobs_path`, `errors_path` |
| 5 | Download and read each beam’s circuit catalogue and read the shared magnet bore definitions if available. | `catalogue`, `opposing_beam_catalogue`, `magnet_bore_definitions` |
| 6 | Identify the lattice sections, group magnets by family, circuit, region and error category, and map each beam’s magnet bores. | `sections`, `magnets_by_family`, `magnet_bore_mapping`, `opposing_beam_sections`, `opposing_beam_magnets`, `opposing_beam_bores` |
| 7 (optional) | Inspect each loaded line with radiation off. Matching can run without this cell. | `tw4d`, `opposing_beam_tw4d` |
| 8 | Install or reuse ring, IP and optional `CUSTOM` knobs from the knob YAML. This cell can run independently of the error recipe. | `tune_knobs` and `chromaticity_knobs` for matching |
| 9 | Install or reuse the static errors and optional tunnel survey. New error families start switched off. | `sampled_errors`, `line.metadata['tuning_errors']['magnets']` and the optional `survey` record |
| 10 (optional) | Check the skew trim-coil calibration and connect the induced normal dipole (`b1`) and skew octupole (`a4`) fields to the sextupole coupling knobs. | `sextupole_trim_summary` |
| 11 | Enable mean radiation, compensate the energy loss and calculate the 6D optics after tapering. | `tw6d`, `opposing_beam_tw6d` |
| 12 | Calculate the initial beam parameters using the tagged operating point, nominal four-IP optics and lattice RF voltages. | `initial_machine_parameters`, including `rf_by_frequency` |
| 13 | Set each beam’s targets from cell 11, optionally adjust Qx for the sideband, then match the four values and compensate the energy loss again. | `targets`, `tw_matched`, `opposing_beam_targets`, `opposing_beam_tw_matched` |
| 14 | Recalculate the machine parameters with the matched four-IP optics and the same operating point. | `matched_beam_parameters` |
| 15 | With collisions enabled, install one zero-strength beam–beam lens at each IP in `BEAM_BEAM['ips']` from cell 2. | `beam_beam_elements` (list of installed names, empty with collisions off) |
| 16 | Ramp toward full lens strength, updating the bunch sizes until the beta functions settle at all collision IPs. Refine the step if a trial fails. | `ramp_strengths`, `beta_history`, `ramp_result`, `machine_parameters`, `opposing_beam_final_parameters` |
| 17 | Set the installed lens strengths to zero and calculate the final 6D optics, including radiation integrals. | `tw_final` |
| 18 | Save each requested line as Xsuite JSON with its own parameters as YAML and one complete HTML report for the run. Set `OUTPUT_FILE = None` to skip saving. | `saved_paths` by beam, `records`, `lattice_path`, `parameters_path`, `metadata_path` |

**Restarting from a prepared lattice.** Cell 9 checks every entry in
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

Both lines use the configured `ERROR_SEED` with their own magnet lists. A study that needs
correlated random errors in the two bores of a physical magnet must specify that correlation
separately. On a fresh lattice, the error families start off for the nominal beam–beam ramp.

Starting from the nominal lattice, skip cell 10 for ideal coupling knobs. A prepared lattice keeps any
coil response already installed. To include the configured coil response on a fresh line, run cell 10 after cells 8–9.
It reads `SKEW_TRIM_COIL_INDUCED_ERRORS` from the loaded error recipe and checks the calibration during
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
lattice_tools.print_4d_optics(tw4d, BEAM_BEAM['ips'])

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
| Locate the model definitions, fetch a missing lattice or its operating-point inputs, and save the prepared JSON and YAML | [lattice_io.py](lattice_preparation/lattice_io.py) |
| Read the circuit catalogue, locate magnet bores, group magnets by family and obtain their nominal main fields | [circuits_and_families.py](lattice_preparation/circuits_and_families.py) |
| Match tunes and chromaticities, print nominal optics and matching results, or set tracking integrators | [shared/lattice_tools.py](shared/lattice_tools.py) |
| Read the RF and operating-point inputs and calculate the machine and beam parameters with the CERN generator | [machine_parameters.py](lattice_preparation/machine_parameters.py) |
| Sample and install errors, convert field harmonics, print selection counts and per-beam sign tables | [errors.py](lattice_preparation/errors.py) |
| Install knobs, check existing strength expressions, and calibrate IP dispersion, coupling and waist knobs | [knobs.py](lattice_preparation/knobs.py) |
| Install beam-beam lenses and follow the bunch equilibrium during the ramp | [beam_beam.py](lattice_preparation/beam_beam.py) |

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

- In cell 2, `BEAM` selects which lines to save from **any** source: `'p'` for positrons, `'e'` for electrons, or `'both'`.
  `MODEL` selects the lattice tag and `MODE` selects its operating point.
  Leave `LOCAL_MODEL = None` to download missing files from that ACC-model tag and reuse them on later runs.
  You can also set `LOCAL_MODEL` to an ACC-model checkout or to the toolkit's local tag folder.
  Passing a JSON file directly uses its saved strengths, even for a multi-beam environment named
  `fccee.json`. `lattice_io.get_model_paths()` resolves the model and strengths paths. After loading,
  `lattice_io.get_line()` selects the ring and checks its reference charge.
  In all three cases, `MODEL` selects the corresponding toolkit definitions.
- Cell 3 loads the opposing beam line when both beams are requested or collisions need its optics.
  With one beam requested and collisions off, it prepares only the selected line.
  Its independent Xsuite environment keeps the two sets of correction knobs and error variables separate.
  For separate JSONs, use `LOCAL_MODEL = {'p': 'positron.json', 'e': 'electron.json'}`.
  A missing or empty path for the selected beam stops cell 3. Only `LOCAL_MODEL = None` selects the ACC-model.
  Change only `BEAM` to switch the line being prepared and saved. If you have only the positron line,
  use `BEAM = 'p'` with `LOCAL_MODEL = {'p': 'positron.json'}` or the filename alone.
  With a single line, cell 15 reports the reversed-line approximation when it installs the lenses.
  `BEAM = 'both'` requires both real lines.
  Cell 3 uses `beam` for the species of `line` and `opposing_beam` for the species of `opposing_beam_line`.
  With `BEAM = 'both'`, these are the positron and electron respectively. With collisions off,
  both lines are prepared independently. With collisions on, each lens takes the opposing bunch's charge
  distribution and transverse covariance at that IP, and both lines go through one shared ramp.
- Cell 4 calls `lattice_io.create_model_folders(MODEL, MODE)` to create the standard folders.
  `circuits.circuit_catalogue_path(MODEL, MODE, beam)` gives the circuit YAML for each beam. In 108,
  `_beam_1.yaml` identifies the positron catalogue and `_beam_2.yaml` the electron catalogue.
  Cells 5 and 18 use the circuit path for each beam being prepared.
  `lattice_io.local_definition_path(MODEL, MODE, kind)` gives the knob or error YAML path for `kind='knobs'` or
  `kind='errors'`. When writing a new definition from a notebook, pass that path and
  the dictionary to `write_yaml(path, data)`. It creates the parent folder if needed.
  The knob and error YAMLs come from the current checkout.
  Their filenames stay the same across releases. Each new published revision gets a new Git tag.
  Checking out a toolkit tag restores the pair of definitions published with that release.
- Cell 5 calls `circuits.get_circuits(MODEL, MODE, beam)` to download the workbook for that series
  and mode on every run. If it has been removed from the catalogue’s main branch, it reads
  the workbook from the parent of the removal commit.
  The 108 catalogue publishes separate Z and T workbooks for `beam_1` (positrons) and
  `beam_2` (electrons). Each is converted to its own YAML. The `circuits` entry contains the
  primary circuits. The workbook also lists additional tapering circuits. [108 circuit workbooks](https://github.com/skostogl/fcc-ee-magnet-catalogue/tree/31e835852811d62b953bb862dbb01f2de7f25fb0/LCC_108)
  The YAML records the Git reference, workbook path and SHA-256 of the downloaded bytes. When a matching
  catalogue tag is published, use `circuits.get_circuits(MODEL, MODE, beam, ref=MODEL)` to select it explicitly.
  To read the existing YAML, run cell 4 and start cell 5 at `catalogue = inputs.read_yaml('circuits', circuits_path, beam=beam)`.
  In VS Code, inspect `catalogue['families']`, `catalogue['circuits']`, `catalogue['regions']`
  or `catalogue['individually_powered']`. Use the same keys on `opposing_beam_catalogue` for the opposing beam.
- In cell 6, `circuits.build_magnet_bore_mapping()` looks up the bore definitions by the line's
  own name first, then by the standard names for its mode and beam. In a single-line run,
  `opposing_beam_catalogue` and `opposing_beam_bores` are both `None`.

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
Set the IP names once in `BEAM_BEAM['ips']` in cell 2 for the optics, machine parameters and beam–beam lenses.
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
[Z definitions](model_definitions/LCC_108.4.0/z/knobs/fccee_z_knobs.yaml)

| Installer | Control and physical effect |
| --- | --- |
| `install_orbit_knobs` | One `orbit_corr_<corrector>_x` or `_y` per selected corrector. With `on_orbit_corr` enabled the kick enters as −horizontal `knl[0]` or +vertical `ksl[0]`. Optional `at_all_quads=True` supplies missing correctors at quadrupoles. |
| `install_optics_knobs` | `dk1_corr_optics_<quad>` adds a local normal quadrupole gradient [m⁻²] under `on_optics_corr`. |
| `install_coupling_knobs` | `dk1sl_coupling_<sextupole>` adds an integrated skew quadrupole strength [m⁻¹] under `on_coupling_corr`. Selection uses the lattice sextupoles. |
| `install_ip_dy_knob` | `IP_DY` changes `dy` [m] at fixed IP `dpy`. Four SDY/SFX pairs target both starting dispersion values at the downstream exit. |
| `install_ip_dpy_knob` | `IP_DPY` changes `dpy` at fixed IP `dy`. It uses the same trims with its own weights and exit targets. |
| `install_ip_f1001_real_knob` | Uses the `real` entry of `IP_F1001` to install the real coupling knob at each selected IP. |
| `install_ip_f1001_imag_knob` | Uses the `imag` entry of `IP_F1001` to install the imaginary coupling knob at each selected IP. |
| `install_ip_f1010_real_knob`, `install_ip_f1010_imag_knob` | Use the `real` and `imag` entries of `IP_F1010` to control the sum-resonance RDT with the same eight skew trims. |
| `install_ip_ax_knob`, `install_ip_ay_knob` | Use the `ax` and `ay` entries of `IP_WAIST` to move the horizontal and vertical waists with local normal quadrupole trims. |
| `install_tune_knobs` | One trim for each configured quadrupole family variable, e.g. `kqf2_tune_corr`. |
| `install_chromaticity_knobs` | One trim for each configured sextupole family variable, e.g. `ksf1_chromaticity_corr`. |
| `install_second_order_chrom_knobs` | `dko_arc_f` and `dko_arc_d` add an independent octupole gradient to their quadrupole groups. `on_arc_octupole_corr × knob × length` enters `knl[3]`. |

Every group uses the same layout. Its optional `switch` multiplies all its commands. Under
`knobs`, each `knob_name` is a line variable the user sets. Its `targets` specify which strengths
it changes. A target can have a named `weight` with an initial `value`. Leaving it out gives a
coefficient of one. A literal command name controls all its targets together. A name containing
`<element>` creates one command per selected magnet.

For example, this is a complete one-command recipe for the focusing tune family.

```yaml
TUNE:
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

The 108.4 `OPTICS` group selects every Xsuite `Quadrupole` on the chosen line, giving 2,663
individual trims per beam at Z and 2,659 at T. For example, `dk1_corr_optics_qf2a.0.p` adds
to the `k1` of `qf2a.0.p` while the other quadrupoles powered by `kqf2.p` keep their gradients.
The nominal 4D check verified every local connection and probed `qf2a.0`, `qd1a.0` and
`qd0ar.0` at ±1 × 10⁻⁶ m⁻² on both beams. The tune responses agreed within 0.014% with
the prediction from the beta functions integrated along each magnet. Switching off
`on_optics_corr` removed the local trim and preserved an active family tune trim.

The 108.4 `COUPLING` group selects all 2,112 Xsuite sextupoles on each Z or T line. Each
trim starts at zero. For example, `dk1sl_coupling_sf1a.0.p` adds an integrated skew-quadrupole
strength [m⁻¹] to `sf1a.0.p` through `ksl[1]`, scaled by `on_coupling_corr`.
In nominal 4D Twiss, reversing the trim at `sf1a.0`, `sd1a.0` or `scrabr.0` reversed the
changes in both complex coupling terms, `f1001` and `f1010`, on all four lines. The test used
±10⁻⁵ m⁻¹. At the crab sextupole, switching off the individual trim preserved an active IP
coupling knob's contribution to the same field.

**108.4 IP vertical dispersion and slope.** Cell 8 installs a `dy` and a `dpy` command
at IPA, IPD, IPG and IPJ. Both group switches, `on_ip_dy_corr` and `on_ip_dpy_corr`,
start at zero. Each mode's YAML gives the four signed SDY/SFX pairs and downstream BPM under
`IP_DY` and `IP_DPY`. The two commands use the same pairs with separately fitted weights
([m⁻²] for a `dy` shift in metres, [m⁻¹] for a dimensionless `dpy` shift). Installation and matching
select the list using the reference particle's charge. IPD and IPJ have different magnet
indices on the two beams. For example, the IPD exit is `bpm_qf13r.1.p` for positrons and
`bpm_qf13r.3.e` for electrons.

The nominal 4D fits used ±100 µm around the starting IP `dy`. Independent tests at ±20 µm
on all four IPs of each Z and T beam reproduced the requested shifts within 4 × 10⁻¹⁴ m.
The largest change in IP `dpy` was 2.2 × 10⁻¹¹. At the downstream BPM the largest residuals
were 5.0 × 10⁻¹² m in `dy` and 1.4 × 10⁻¹³ in `dpy`. The opposite beam retained its
starting dispersion.

For the same ±20 µm commands, the largest change in `dy` anywhere outside the QF13 BPMs
bounding the selected insertion was 0.074 nm at Z and 0.16 nm at T. The four dispersion
targets leave a residual coupling response outside the insertion. The largest
|Δf1001| and |Δf1010| were 1.31 × 10⁻⁶ and 1.20 × 10⁻⁷ at Z, and 5.56 × 10⁻⁶ and
5.33 × 10⁻⁷ at T. At ±100 µm the largest exterior `dy` change across both modes was
0.80 nm. Recalibrating IPD alone on each nominal line reproduced the +20 µm command
and preserved the other IP weights.

The slope weights were fitted using shifts of ±1 × 10⁻⁴ in `dpy`. Independent tests requested ±5 × 10⁻⁵,
first with `IP_DY` off and then with a +20 µm `dy` shift at the same IP. Across the 64 settings
on the four lines, the largest IP errors were 8.7 × 10⁻¹⁴ m in `dy` and 3.2 × 10⁻¹¹ in
`dpy`. The downstream residuals stayed below 6.3 × 10⁻¹² m and 3.2 × 10⁻¹³ respectively.
The nominal 4D check also tested ±1 × 10⁻⁴ with the same two `dy` settings. Across both
slope amplitudes, the largest change in `dy` outside the QF13 boundaries was 0.121 nm at Z
and 0.267 nm at T. With the slope knob alone, the largest exterior |Δf1001| was
3.79 × 10⁻⁷ at Z and 1.00 × 10⁻⁶ at T. Recalibrating the IPD slope on each line with
`ipd_dy_corr = 20e-6` active preserved that dispersion shift and the other IP weights.

For example, after cell 8 these settings shift both coordinates at IPD.

```python
line['on_ip_dy_corr'] = 1.
line['ipd_dy_corr'] = 20e-6
line['on_ip_dpy_corr'] = 1.
line['ipd_dpy_corr'] = -5e-5
```

When an orbit or coupling command drives several magnets, its correction response sums their
signed contributions at their actual positions. Rebuild the optimizer after changing a target
weight or the group switch.

Pass `ip='ipa'` to an individual IP installer to select IPA. For instance,
`install_ip_f1001_knobs(line, knob_definitions['IP_F1001'], ip='ipa')` installs both coupling
components there. The Z recipe starts each IP group switch at zero. Setting `on_ip_dpy_corr` to
one enables the dispersion-slope commands at all installed IPs. Each command defaults to zero,
so only IPs with a nonzero command receive a trim. The mapping from command to switch is in
`line.metadata['correction_knobs']['switches']`. Reinstalling the same recipe keeps the existing
settings and weights. Start from the source lattice to replace the earlier per-command IP wiring.

**IP shift knobs.** Cell 8 installs the nominal Z knobs for IPA, IPD, IPG and IPJ. Each command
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

**IP waists.** Each knob changes one dimensionless IP alpha. A positive alpha moves the waist downstream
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

The original linear-only full-ring check used the saved weights at ±0.0005 and ±0.001, one IP at a time.
It tested each plane separately and all four sign combinations together. The table gives
the largest absolute deviations at ±0.001 across the four IPs, both planes and both beams.

| Mode | Error in requested IP α shift | Relative change in minimum β | Change in α at exit | Relative change in β at exit | Largest relative β change outside insertion |
| --- | ---: | ---: | ---: | ---: | ---: |
| Z | 4.81 × 10⁻⁸ | 6.10 × 10⁻⁷ | 1.80 × 10⁻⁵ | 6.10 × 10⁻⁷ | 1.96 × 10⁻⁶ |
| T | 4.02 × 10⁻⁶ | 1.72 × 10⁻⁵ | 2.54 × 10⁻³ | 1.79 × 10⁻⁵ | 2.75 × 10⁻⁴ |

The T closure residual comes mainly from the horizontal command. For example, on the electron line,
`ipg_ax_corr = 0.001` gave Δαₓ = 0.00099995 at IPG. It also gave Δαᵧ = −0.000188 at IPD
and +0.000187 at IPJ. At ±0.001 the vertical command alone changed α at any other IP by
at most 1.03 × 10⁻⁹. Across all 256 settings,
the opposite beam kept its starting optics. Switching the group off restored the selected beam's optics.

**T electron horizontal waist at IPG.** A 4D check with radiation off compared two
calculations using the installed `ipg_ax_corr` weights. The first propagated the nominal
entrance optics from `qf1dl.1.e` to `qf1dr.2.e`. The second solved the periodic optics
around the ring. Each change is relative to the zero command in the same calculation.
Beta changes are relative to the nominal beta at the exit.

| Calculation | Command | Δαₓ at IPG | Exit Δαₓ | Exit Δβₓ/βₓ | Exit Δαᵧ | Exit Δβᵧ/βᵧ |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Fixed entrance | +0.001 | +0.00099084 | −1.813 × 10⁻⁴ | +6.387 × 10⁻⁶ | +3.369 × 10⁻⁴ | −1.337 × 10⁻⁶ |
| Fixed entrance | −0.001 | −0.00100914 | −1.808 × 10⁻⁴ | +6.370 × 10⁻⁶ | +3.367 × 10⁻⁴ | −1.338 × 10⁻⁶ |
| Periodic ring | +0.001 | +0.00099995 | −2.173 × 10⁻⁵ | +1.001 × 10⁻⁶ | −2.529 × 10⁻³ | −1.784 × 10⁻⁵ |
| Periodic ring | −0.001 | −0.00100003 | −2.146 × 10⁻⁵ | +9.920 × 10⁻⁷ | −2.529 × 10⁻³ | −1.784 × 10⁻⁵ |

The bump already leaks with the entrance fixed. In the periodic solution the optics
entering the insertion also change. Propagating those entrance optics through the
insertion reproduced the periodic IP and exit changes to within 10⁻⁹.
For +0.001, the vertical alpha shifts at IPA, IPD and IPJ were −1.57 × 10⁻⁷,
−1.879 × 10⁻⁴ and +1.874 × 10⁻⁴. Vertical beta rose by 0.0274%, 0.0199% and 0.0200%
respectively. The negative command gave essentially the same vertical shifts.
Halving the command reduced the sign-averaged exit Δαᵧ to 25.00% of its former value
with fixed entrance optics and 25.04% in the ring, consistent with a predominantly
quadratic residual at these amplitudes.

**Common trim in the two T electron IPG waist fits.** The existing local 4D matcher
was run separately at both signs of `ipg_ax_corr`. For calibration amplitude
`A = 0.001`, the integrated gradient changes are `K+` and `K−`. The installed knob
uses their half-difference at +A. Their half-sum `C = (K+ + K−)/2` is the extra
trim needed in the same direction at both endpoints. Each magnet has its own C.

| Magnet | Trim for +0.001 | Trim for −0.001 | Common trim C |
| --- | ---: | ---: | ---: |
| `qf1bl.1.e` | −181.1417 | +181.2639 | +0.0611 |
| `qf1al.1.e` | +282.5625 | −282.8912 | −0.1644 |
| `qd0bl.1.e` | −210.4592 | +211.1123 | +0.3265 |
| `qd0al.1.e` | +174.2239 | −174.8256 | −0.3009 |
| `qd0ar.2.e` | −174.4030 | +173.8190 | −0.2920 |
| `qd0br.2.e` | +209.5436 | −208.9099 | +0.3169 |
| `qf1ar.2.e` | −280.8137 | +280.4926 | −0.1606 |
| `qf1br.2.e` | +179.9125 | −179.7932 | +0.0596 |

All three columns are in units of 10⁻⁶ m⁻¹. The fitted half-differences agreed with the
installed integrated trims at +A within 3.1 × 10⁻¹³ m⁻¹. On a study copy, each magnet
received its installed trim plus `C × (command/A)²`. Both terms vanish at zero.
An independent fit at half amplitude gave 24.999–25.002% of C for every magnet.

| Largest absolute change over both signs | Installed at ±0.001 | Trial at ±0.001 | Installed at ±0.0005 | Trial at ±0.0005 |
| --- | ---: | ---: | ---: | ---: |
| IPG horizontal α error relative to request, periodic ring | 4.83 × 10⁻⁸ | 2.49 × 10⁻¹¹ | 1.43 × 10⁻⁸ | 3.57 × 10⁻⁹ |
| Exit Δαᵧ, fixed entrance | 3.37 × 10⁻⁴ | 1.48 × 10⁻¹² | 8.42 × 10⁻⁵ | 3.61 × 10⁻⁸ |
| Exit Δαᵧ, periodic ring | 2.53 × 10⁻³ | 3.83 × 10⁻⁹ | 6.33 × 10⁻⁴ | 2.56 × 10⁻⁸ |
| Δαᵧ at the other three IPs, periodic ring | 1.88 × 10⁻⁴ | 2.62 × 10⁻¹¹ | 4.70 × 10⁻⁵ | 3.21 × 10⁻⁹ |
| Peak relative Δβᵧ outside the insertion | 2.74 × 10⁻⁴ | 2.99 × 10⁻¹¹ | 6.85 × 10⁻⁵ | 4.60 × 10⁻⁹ |

The common trim accounts for the observed vertical leakage in this case. At half
amplitude the trial still produced a vertical α change of up to 2.25 × 10⁻⁷ at IPG.
These tests used the horizontal command alone on the nominal T electron line.

**Horizontal waist test across LCC_108.4.0.** The quadratic coefficients from this test
are now included in the Z and T knob definitions. At IPA, IPD, IPG and IPJ, both beams at Z
and T used their own eight installed trims. For each magnet, the trial added the mean of
the trims fitted at +0.001 and −0.001, multiplied by `(command / 0.001)²`. The same
coefficient predicted both half-amplitude settings. Independent half-amplitude fits were
used only to check that prediction. Full-ring 4D Twiss with radiation off measured each
horizontal command separately. The trial reproduced the nominal optics at zero command
and with the waist switch off.

Each row gives the largest absolute result across four IPs, both beams and both command
signs. The exit is the downstream boundary specified in that beam's waist definition.
“Other IP” covers the other three collision points.

| Mode | Command magnitude | Exit Δαᵧ, installed → trial | Largest other IP Δαᵧ, installed → trial | Error in requested Δαₓ, installed → trial |
| --- | ---: | ---: | ---: | ---: |
| Z | 0.001 | 7.48 × 10⁻⁶ → 1.30 × 10⁻¹⁰ | 1.15 × 10⁻⁶ → 1.04 × 10⁻¹¹ | 2.11 × 10⁻⁹ → 3.54 × 10⁻¹⁰ |
| Z | 0.0005 | 1.87 × 10⁻⁶ → 2.15 × 10⁻¹⁰ | 2.88 × 10⁻⁷ → 1.17 × 10⁻¹¹ | 6.35 × 10⁻¹⁰ → 1.73 × 10⁻¹⁰ |
| T | 0.001 | 2.53 × 10⁻³ → 4.66 × 10⁻⁹ | 1.88 × 10⁻⁴ → 3.04 × 10⁻¹¹ | 4.84 × 10⁻⁸ → 1.84 × 10⁻¹⁰ |
| T | 0.0005 | 6.33 × 10⁻⁴ → 3.16 × 10⁻⁸ | 4.70 × 10⁻⁵ → 3.24 × 10⁻⁹ | 1.45 × 10⁻⁸ → 3.70 × 10⁻⁹ |

Exit leakage, the horizontal target error and the peak relative change in vertical beta
outside the insertion decreased in all 64 signed settings. At T, the independently fitted
half-amplitude term was 24.999–25.002% of the full term at every magnet. At Z, the terms
were much smaller. The ratios ranged from 17.5% to 28.2%, with a maximum absolute
difference of 5.55 × 10⁻¹¹ m⁻¹ from the quarter-term prediction. The largest remaining
vertical alpha change at the driven IP was 2.25 × 10⁻⁷ at T at half amplitude.
The constructor's installer reproduced the trial optics for all 64 signed settings.
Fresh horizontal waist matches were checked at both endpoints for all 16 IP, beam and
mode combinations, including a T electron IPG match with `amplitude=0.0005`.

**Horizontal and vertical waist knobs used together (108.4).** A full-ring 4D Twiss check
with radiation off used the weights installed from the Z and T YAML files. At each IP on
each beam, the check applied each command alone, then both together with all four sign
combinations. The 128 combined settings gave the following largest absolute deviations
from the requested IP shifts and from the initial exit and other-IP optics.

| Mode | Magnitude of each command | IP αₓ error | IP αᵧ error | Exit Δαₓ | Exit Δαᵧ | Exit Δβ/β, either plane | Other IPs Δα, either plane | Other IPs Δβ/β, either plane |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Z | 0.001 | 4.28 × 10⁻¹⁰ | 7.41 × 10⁻¹⁰ | 1.37 × 10⁻⁷ | 9.93 × 10⁻⁹ | 4.21 × 10⁻⁹ | 4.63 × 10⁻⁹ | 8.94 × 10⁻⁹ |
| Z | 0.0005 | 1.97 × 10⁻¹⁰ | 1.91 × 10⁻¹⁰ | 3.57 × 10⁻⁸ | 2.59 × 10⁻⁹ | 1.09 × 10⁻⁹ | 1.22 × 10⁻⁹ | 2.27 × 10⁻⁹ |
| T | 0.001 | 3.07 × 10⁻¹⁰ | 8.06 × 10⁻⁹ | 3.30 × 10⁻⁸ | 9.49 × 10⁻⁶ | 6.69 × 10⁻⁸ | 7.03 × 10⁻⁷ | 1.03 × 10⁻⁶ |
| T | 0.0005 | 3.72 × 10⁻⁹ | 2.27 × 10⁻⁷ | 5.32 × 10⁻⁸ | 2.40 × 10⁻⁶ | 1.69 × 10⁻⁸ | 1.79 × 10⁻⁷ | 2.61 × 10⁻⁷ |

At T electron IPG, a +0.001 command gave exit Δαᵧ of +3.83 × 10⁻⁹ for horizontal
alone and −1.36 × 10⁻⁸ for vertical alone. Applying both gave +9.47 × 10⁻⁶.
Reversing either command reversed the sign of the excess over the sum of the separate
responses. Halving both reduced it by a factor of four, consistent with a response
proportional to the product of the two commands. Switching the group off restored
the starting α and β at the exit and all four IPs in every beam and mode.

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

**IP dispersion.** `dy = ∂y/∂δ` and `dpy = ∂py/∂δ`, where δ is the fractional momentum offset.
Each side of the IP has one SDY pair and one SFX pair. Equal and opposite skew strengths on two
magnets separated by approximately 180° in both planes suppress their net first-order coupling.
Their horizontal dispersion lets the skew trims steer off-momentum particles vertically.
Each knob combines four pairs to set its IP coordinate, hold the other IP coordinate fixed and
restore both dispersion coordinates at the downstream exit. [SDY pair construction, slides 28–33](https://indico.cern.ch/event/1688956/contributions/7099888/attachments/3281732/5864780/20260526_beam-beam.pdf#page=30)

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

**108.4 IP coupling.** Cell 8 installs four coupling commands at each of IPA, IPD, IPG and IPJ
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
`IP_F1001` or `IP_F1010` targets. A rematch updates the weights on the study line.
For a session prepared with the earlier hosts, reload the source lattice and run through
constructor cell 8 to install the new connections.

**Real `f1001` performance with the QF19L/QD16L layout.** The check used the saved weights,
nominal 4D optics with radiation off, both beams and all four collision IPs. At a requested
shift of ±0.0001, the largest IP target error was 7.5 × 10⁻¹⁰. Outside the insertion
(between the downstream QD10M BPM and the upstream QD10M BPM around the rest of the ring),
the largest change in either complex coupling term was 9.2 × 10⁻¹⁰.

| Mode | Peak exterior `ΔDy` with previous hosts → current [µm] | Peak exterior `ΔDpy` with previous hosts → current [µrad] | Peak IP `ΔDy` [nm] | Peak IP `ΔDpy` [µrad] |
| --- | ---: | ---: | ---: | ---: |
| Z | 7.35 → 1.095 | 2.46 → 0.366 | 0.65 | 2.60 |
| T | 8.66 → 0.741 | 2.66 → 0.227 | 0.45 | 0.32 |

With the same weights, a ±0.00005 command was within 0.025% of its target.
At ±0.001 the knob delivered 97.3–97.6% of the requested shift at Z and 97.2% at T.
At ±0.003 it delivered 83.7–84.7% at Z and 79.9% at T. At that amplitude, the peak
exterior coupling residual reached 5.1 × 10⁻⁴ at Z and 6.0 × 10⁻⁴ at T.
Switching the knobs off restored the starting coupling and dispersion on every line.

**Imaginary `f1001` performance with the QF19L/QD16L layout.** The same nominal 4D check
used the stored ±0.0001 calibration for both command amplitudes. Each row gives the worst
absolute result over both signs, four IPs and both beams. The target error is relative to
the requested change in Im(`f1001`). The exterior residual is the larger change in the two
complex coupling terms anywhere outside the selected insertion.

| Mode | Command magnitude | IP target error | IP change in Re(`f1001`) | IP change in complex `f1010` | Exterior coupling residual |
| --- | ---: | ---: | ---: | ---: | ---: |
| Z | 0.00005 | 0.0443% | 2.81 × 10⁻⁷ | 3.10 × 10⁻⁸ | 2.90 × 10⁻⁷ |
| T | 0.00005 | 0.0054% | 3.28 × 10⁻⁷ | 3.61 × 10⁻⁸ | 3.35 × 10⁻⁷ |
| Z | 0.0001 | 0.00029% | 3.28 × 10⁻¹⁰ | 2.35 × 10⁻¹⁰ | 3.66 × 10⁻¹⁰ |
| T | 0.0001 | 0.00049% | 3.77 × 10⁻¹⁰ | 3.20 × 10⁻¹⁰ | 5.06 × 10⁻¹⁰ |

| Mode | Command magnitude | Peak IP ΔDy [nm] | Peak IP ΔDpy [µrad] | Peak exterior ΔDy, previous → current [µm] | Peak exterior ΔDpy [µrad] |
| --- | ---: | ---: | ---: | ---: | ---: |
| Z | 0.00005 | 1.04 | 0.408 | 9.16 → 0.177 | 0.058 |
| T | 0.00005 | 0.26 | 0.139 | 15.96 → 0.147 | 0.043 |
| Z | 0.0001 | 2.08 | 0.813 | 18.32 → 0.355 | 0.116 |
| T | 0.0001 | 0.51 | 0.279 | 31.89 → 0.293 | 0.086 |

At ±0.00005, the previous exterior coupling residual was 4.95 × 10⁻⁸ at Z and 3.16 × 10⁻⁶ at T.
Switching off the group with the command still set restored both coupling terms and both
vertical dispersion coordinates around the ring in every case.

**Real `f1010` performance with the QF19L/QD16L layout.** The nominal 4D scan used the saved
weights at both amplitudes, one IP command at a time. The entries are maxima over both signs,
both beams and all four collision IPs. The target error is relative to the requested real
shift. The exterior residual is the largest change in either complex coupling term outside
the insertion.

| Mode | Command magnitude | IP target error | IP change in Im(`f1010`) | IP change in complex `f1001` | Exterior coupling residual |
| --- | ---: | ---: | ---: | ---: | ---: |
| Z | 0.00005 | 0.00094% | 1.81 × 10⁻⁹ | 1.39 × 10⁻⁸ | 1.41 × 10⁻⁸ |
| T | 0.00005 | 0.00026% | 3.09 × 10⁻¹⁰ | 1.66 × 10⁻⁸ | 1.66 × 10⁻⁸ |
| Z | 0.0001 | 0.00033% | 1.99 × 10⁻¹⁰ | 4.24 × 10⁻¹⁰ | 4.27 × 10⁻¹⁰ |
| T | 0.0001 | 0.000094% | 5.20 × 10⁻¹¹ | 8.90 × 10⁻¹⁰ | 8.86 × 10⁻¹⁰ |

| Mode | Command magnitude | Peak IP ΔDy [nm] | Peak IP ΔDpy [µrad] | Peak exterior ΔDy, previous → current [µm] | Peak exterior ΔDpy, previous → current [µrad] | Peak ΔDy anywhere, current [µm] |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Z | 0.00005 | 0.327 | 1.594 | 3.67 → 0.548 | 1.227 → 0.183 | 4.77 |
| T | 0.00005 | 0.220 | 0.171 | 4.35 → 0.370 | 1.335 → 0.114 | 1.97 |
| Z | 0.0001 | 0.654 | 3.188 | 7.33 → 1.095 | 2.453 → 0.366 | 9.53 |
| T | 0.0001 | 0.439 | 0.342 | 8.71 → 0.741 | 2.669 → 0.227 | 3.94 |

At half amplitude, the change in complex `f1001` at the IP fell from 3.11 × 10⁻⁸ to
1.66 × 10⁻⁸ at T and rose from 9.30 × 10⁻⁹ to 1.39 × 10⁻⁸ at Z. With the command still
set, switching the group off restored both coupling terms, `dy` and `dpy` around the ring.

**Imaginary `f1010` performance with the QF19L/QD16L layout.** Each row gives the worst
absolute result over four IPs, both beams and both command signs in nominal 4D optics.
Each IP was driven independently with its saved weights calibrated at ±0.0001. The
exterior coupling residual is the largest change in either complex term anywhere
outside the selected QD10M boundaries.

| Mode | Command magnitude | IP target error | IP change in Re(`f1010`) | IP change in complex `f1001` | Exterior coupling residual |
| --- | ---: | ---: | ---: | ---: | ---: |
| Z | 0.00005 | 0.0561% | 1.90 × 10⁻⁸ | 2.93 × 10⁻⁷ | 2.87 × 10⁻⁷ |
| T | 0.00005 | 0.0702% | 6.88 × 10⁻⁹ | 3.31 × 10⁻⁷ | 3.29 × 10⁻⁷ |
| Z | 0.0001 | 0.000462% | 4.07 × 10⁻¹⁰ | 3.14 × 10⁻¹⁰ | 6.20 × 10⁻¹⁰ |
| T | 0.0001 | 0.000035% | 2.33 × 10⁻¹¹ | 1.69 × 10⁻¹⁰ | 2.38 × 10⁻¹⁰ |

| Mode | Command magnitude | Peak IP ΔDy [nm] | Peak IP ΔDpy [µrad] | Peak exterior ΔDy, previous → current [µm] | Peak exterior ΔDpy [µrad] | Peak ΔDy anywhere, current [µm] |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Z | 0.00005 | 1.27 | 0.411 | 9.15 → 0.180 | 0.060 | 3.30 |
| T | 0.00005 | 0.274 | 0.137 | 15.96 → 0.147 | 0.043 | 1.69 |
| Z | 0.0001 | 2.55 | 0.819 | 18.29 → 0.354 | 0.116 | 6.59 |
| T | 0.0001 | 0.548 | 0.274 | 31.89 → 0.294 | 0.086 | 3.39 |

At half amplitude, the exterior coupling residual increased from 4.70 × 10⁻⁸ at Z
and decreased from 3.15 × 10⁻⁶ at T. Switching off the group with the command still
set restored both coupling terms and both vertical dispersion coordinates around the ring.

**Two coupling commands at one IP, QF19L/QD16L layout.** The 108.4 nominal 4D scan
used the stored ±0.0001 weights. It tested all six pairs and all four sign combinations
at IPA, IPD, IPG and IPJ on both beams. Each row gives the worst measurement for that
mode and command magnitude. The driven error is the difference from the requested shift
in either active component. The undriven shift is the largest change in either idle
component. Both percentages use the magnitude of one command.

| Mode | Magnitude per command | Driven IP error | Undriven IP shift | Peak exterior coupling residual | Peak exterior ΔDy [µm] | Peak integrated skew trim [m⁻¹] |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Z | 0.00005 | 0.751% | 0.730% | 3.72 × 10⁻⁷ | 1.095 | 4.19 × 10⁻⁴ |
| T | 0.00005 | 0.845% | 0.828% | 4.26 × 10⁻⁷ | 0.741 | 4.47 × 10⁻⁴ |
| Z | 0.0001 | 1.082% | 4.550% | 4.57 × 10⁻⁶ | 2.189 | 8.37 × 10⁻⁴ |
| T | 0.0001 | 1.131% | 5.245% | 5.28 × 10⁻⁶ | 1.482 | 8.94 × 10⁻⁴ |

The eight integrated magnet trims equalled the weighted sum of the two commands in
all 768 settings. The optics response departed most from the sum of the two individual
responses when both imaginary components were driven with the same sign. At electron
IPJ in T, requesting +0.0001 in each gave +0.000099975 in Im(`f1001`) and +0.000100558
in Im(`f1010`). Re(`f1001`) also shifted by −5.25 × 10⁻⁶. The larger of the two
complex coupling shifts was 5.28 × 10⁻⁶ at the downstream QD10M BPM.

**Vertical dispersion at the downstream QD10M BPM.** Each entry is the largest absolute
change from the knob-off optics in the same pair scan.

| Mode | Magnitude per command | Peak ΔDy at exit [µm] | Peak ΔDpy at exit [µrad] | Peak ΔDy anywhere outside [µm] |
| --- | ---: | ---: | ---: | ---: |
| Z | 0.00005 | 0.322 | 0.0124 | 1.095 |
| T | 0.00005 | 0.254 | 0.0132 | 0.741 |
| Z | 0.0001 | 0.644 | 0.0248 | 2.189 |
| T | 0.0001 | 0.508 | 0.0264 | 1.482 |

The largest exit dispersion came from opposite-sign real `f1001` and real `f1010` commands.
A separate test on a lattice copy matched the eight existing skew trims at the requested
pair of settings. It targeted all four coupling components at the IP and restored all four
at the exit. For the worst same-sign imaginary pair on the electron beam at IPJ, the largest
unrequested IP shift fell from 4.55 × 10⁻⁶ to 2.38 × 10⁻¹¹ at Z and from 5.25 × 10⁻⁶ to
1.80 × 10⁻¹⁰ at T. The exit coupling residual fell to 3.03 × 10⁻¹¹ and 1.97 × 10⁻¹⁰,
respectively. Exit ΔDy changed from −0.439 to −0.467 µm at Z and from +0.473 to
+0.476 µm at T. This match is specific to the chosen settings and leaves dispersion free.

**IPG test of reducing dispersion with the existing eight skew trims.** On copies of the
nominal 108.4 Z and T lines, each real knob was active separately at ±0.0001. Probing
the eight trims measured four independent coupling components at the IP and four at the
downstream QD10M BPM. The eight-by-eight response had full rank on both beams in both modes.
The trial weights minimized the larger of the two remaining fractions of exit |ΔDy| and
|ΔDpy| relative to the saved weights. The fit capped the peak single-command trim at its
original value. Two trials allowed absolute errors of 10⁻⁹ (current tolerance) and 10⁻⁷
per coupling component for each knob at both calibration endpoints. Full-ring 4D Twiss
then checked each knob separately and all four sign combinations at ±0.00005 and ±0.0001.

Each entry below is the maximum over both beams and paired command signs at ±0.0001.
The largest component error in the last column is measured with one knob active.

| Mode | Weights | Exit ΔDy [µm] | Exit ΔDpy [µrad] | Peak exterior ΔDy [µm] | Peak paired trim [m⁻¹] | Single-knob IP or exit coupling error |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| Z | Saved | 0.64419 | 0.024769 | 2.18850 | 4.0231 × 10⁻⁴ | 3.93 × 10⁻¹⁰ |
| Z | Trial, 10⁻⁹ | 0.64409 | 0.024765 | 2.18819 | 4.0230 × 10⁻⁴ | 9.51 × 10⁻¹⁰ |
| Z | Trial, 10⁻⁷ | 0.63428 | 0.024384 | 2.16459 | 4.0176 × 10⁻⁴ | 9.49 × 10⁻⁸ |
| T | Saved | 0.50765 | 0.026404 | 1.48198 | 3.3978 × 10⁻⁴ | 3.80 × 10⁻¹⁰ |
| T | Trial, 10⁻⁹ | 0.50762 | 0.026403 | 1.48192 | 3.3977 × 10⁻⁴ | 9.99 × 10⁻¹⁰ |
| T | Trial, 10⁻⁷ | 0.50470 | 0.026250 | 1.47550 | 3.3920 × 10⁻⁴ | 9.95 × 10⁻⁸ |

At the current tolerance the peak exit ΔDy improved by 0.016% at Z and 0.006% at T.
At half amplitude the relaxed trial increased the peak exterior coupling residual for the
pair from 4.69 × 10⁻⁹ to 1.26 × 10⁻⁷ at Z and from 7.10 × 10⁻⁹ to 1.23 × 10⁻⁷ at T.
The scan supports keeping the installed weights. All trial weights were confined to study copies.

<details>
<summary>Measurements with the previous 108.4 layout (QD0AL and QF17L on the left)</summary>

With only the real `f1001` command at ±5 × 10⁻⁵, the largest error in that component
across the four IPs and both beams was 0.020% at Z and 0.063% at T. The largest
|Δf1001| outside the insertion was 9.81 × 10⁻⁹ and 3.13 × 10⁻⁸, respectively.
The coupling fit leaves IP dispersion free. The IP `dpy` changed by up to 2.44 × 10⁻⁶
at Z and 1.06 × 10⁻⁶ at T. With the imaginary command already at +5 × 10⁻⁵,
the largest error in the *additional* real shift rose to 0.072% at Z and 1.4% at T.

With the same weights and only the real command active, a requested +0.001 gave
+0.000975 to +0.000977 at Z and +0.000922 at T. At +0.005 the T response reversed
sign and reached about −0.00097. At +0.05 the transverse one-turn map was unstable
for every IP on both beams. Its largest eigenvalue magnitude was about 19.6 at Z
and 47.4 at T, confirmed with smaller tracking displacements.

A separate nominal 4D check recalibrated each real `f1001` knob at ±0.001.
Across all four IPs and both beams at Z and T, the error in the requested shift
and the residual |Δf1001| at the exit were both below 7 × 10⁻¹⁰ at either endpoint.
At +0.005 these weights gave +0.00285 to +0.00300 at Z and about −0.00080 at T.
The largest exit residuals were 0.00216 and 0.00581, respectively. At +0.0001
the wider calibration overshot the target by 2.3–2.5% at Z and 8.1% at T.
The YAML weights use the original ±0.0001 calibration.

**Vertical dispersion at a real `f1001` shift of +0.003.** Each IP was calibrated separately
at ±0.003 on the nominal 108.4 Z and T lines using 4D Twiss, with radiation off.
Across both beams the largest error in the positive target was 6.2 × 10⁻¹⁰.
The largest change in either complex coupling term outside the insertion was 6.4 × 10⁻¹⁰.
For comparison, commanding +0.003 with the saved weights gave +0.00245 for Z positrons,
+0.00240 for Z electrons and about +0.00126 for both T beams.

Each entry gives **ΔDy [nm] / ΔDpy [µrad per unit relative momentum deviation]** at the
selected IP after recalibration, relative to the same beam with the knob off.

| Selected IP | Z positrons | Z electrons | T positrons | T electrons |
| --- | ---: | ---: | ---: | ---: |
| IPA | −24.6 / +141.6 | +54.2 / −121.1 | −109.1 / +63.9 | +86.2 / −56.1 |
| IPD | −56.4 / +118.0 | +27.7 / −141.1 | −86.3 / +55.3 | +108.6 / −63.0 |
| IPG | −18.6 / +124.5 | +44.0 / −104.9 | −110.5 / +62.4 | +87.8 / −54.4 |
| IPJ | −47.1 / +103.4 | +21.4 / −122.2 | −87.3 / +55.4 | +110.6 / −63.5 |

The fit leaves dispersion free. Outside the insertion, the peak |ΔDy| was 0.205 mm at Z
and 0.263 mm at T. At the other collision points |ΔDy| reached 17 nm at Z and 48 nm at T.

**Dispersion at the coupling trims.** On the nominal 108.4 lines, both coupling resonances
use the same eight hosts per IP. The table gives the largest absolute horizontal dispersion
[mm] at either face, over all four IPs. Vertical dispersion at those faces was below 2 nm
in 4D Twiss. Independent closed orbits at equal positive and negative momentum deviations
confirmed the horizontal values.

| Mode and beam | QD0A | SCRAB | QF17 | QD18L | QF19R |
| --- | ---: | ---: | ---: | ---: | ---: |
| Z positron | 1.67 | 3.66 | 4.01 | 3.31 | 4.93 |
| Z electron | 1.52 | 3.64 | 3.81 | 3.32 | 4.84 |
| T positron | 0.300 | 0.358 | 0.505 | 0.531 | 0.217 |
| T electron | 0.309 | 0.332 | 0.570 | 0.595 | 0.306 |

For the original eight-trim real `f1001` knob at IPD, a separate scan compared fixed
calibration amplitudes for signed commands up to 0.003. The criterion was the largest
absolute deviation among the requested IP shift, unwanted coupling components at the IP
and either coupling term outside the insertion. The best tested amplitudes were ±0.00257
at Z and ±0.00255 at T. On a command grid spaced by 0.0001, the worst deviations across
both beams were 0.000164 at Z and 0.000555 at T (5.5% and 18.5% of the full 0.003 shift).
At a command of +0.0001 the T fit overshot by about 60%. For the single target of ±0.003,
calibrating at that amplitude reproduced the endpoints on all four IPs.

The `f1001` check applied ±5 × 10⁻⁵ to its real and imaginary commands separately and in all
four sign combinations. Each row gives the largest magnitude over those settings and both
beams. The exit residual is the larger of the changes in complex `f1001` and `f1010` at
the downstream BPM, measured from the optics with the switch off.

| IP | Z exit residual | T error in requested `f1001` at IP | T change in `f1010` at IP | T exit residual |
| --- | ---: | ---: | ---: | ---: |
| IPA | 6.22 × 10⁻⁸ | 3.61 × 10⁻⁶ | 3.46 × 10⁻⁷ | 3.64 × 10⁻⁶ |
| IPD | 6.25 × 10⁻⁸ | 3.62 × 10⁻⁶ | 3.48 × 10⁻⁷ | 3.65 × 10⁻⁶ |
| IPG | 6.28 × 10⁻⁸ | 3.62 × 10⁻⁶ | 3.48 × 10⁻⁷ | 3.65 × 10⁻⁶ |
| IPJ | 6.30 × 10⁻⁸ | 3.62 × 10⁻⁶ | 3.48 × 10⁻⁷ | 3.65 × 10⁻⁶ |

At Z the largest error in the requested `f1001` shift was 5.86 × 10⁻⁸ and the largest
unintended change in `f1010` at the IP was 6.84 × 10⁻⁹. In all 128 settings the opposite
beam kept its starting coupling. Switching the knobs off restored the selected beam's
starting coupling around the ring.

The T recipe includes the ±10⁻⁴ calibration provisionally. At IPA, requesting a purely
imaginary shift of +5 × 10⁻⁵ produced an unwanted real shift of magnitude 3.13 × 10⁻⁶
and an exit `f1001` residual of 3.15 × 10⁻⁶ on both beams.
Refitting at ±10⁻⁵ kept IP and closure errors below 1.8 × 10⁻⁸ at the tested settings
of ±5 × 10⁻⁶ and ±10⁻⁵, separately and together. Refitting at ±5 × 10⁻⁵ reproduced
the single-component endpoints, while combined commands left residuals up to 7.3 × 10⁻⁷.

**108.4 `f1010` and simultaneous coupling requests.** The check used constructor cell 8 and
the saved YAML weights on the nominal 4D lattices. Each active real or imaginary component
requested ±5 × 10⁻⁵ at one IP. For `f1010` alone, the scan tested each component separately
and all four sign combinations. With both resonances active, it tested all 16 sign combinations
of the four components. The table gives the largest magnitudes across four IPs and both beams.
An IP error is the measured complex shift minus the requested shift. The exit residual is the
larger of the changes in the two complex terms at the downstream BPM.

| Mode | Active commands | Error in `f1010` at IP | Error in `f1001` at IP | Exit residual |
| --- | --- | ---: | ---: | ---: |
| Z | `f1010` alone | 9.68 × 10⁻⁹ | 6.37 × 10⁻⁸ | 6.00 × 10⁻⁸ |
| Z | Both resonances | 3.94 × 10⁻⁸ | 3.64 × 10⁻⁷ | 3.66 × 10⁻⁷ |
| T | `f1010` alone | 3.53 × 10⁻⁷ | 3.65 × 10⁻⁶ | 3.64 × 10⁻⁶ |
| T | Both resonances | 5.55 × 10⁻⁷ | 5.81 × 10⁻⁶ | 5.81 × 10⁻⁶ |

With the same `f1001` command held active, switching on `f1010` changed the observed `f1001`
at the IP by up to 3.73 × 10⁻⁷ at Z and 8.25 × 10⁻⁶ at T. Switching off `f1010` recovered
the `f1001`-only optics. With both switches off, the starting coupling was restored. Preparing
one beam left the opposite beam's coupling unchanged in all 384 settings.

</details>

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
`ERROR_STRENGTHS` specifies each selected error family's full value. At a ramp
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
at all four IPs. The waist and coupling sections give the measured residuals for each calibration.

Cell 8 installs `CUSTOM` last and skips it silently when absent.
Each installer checks its own inputs. If a call fails, earlier installations stay in place.

For a separate study, the batch installer checks all supplied groups together before connecting
them. It accepts the one-command YAML above or the full recipe.

```python
installed = knobs.install_knobs(line, lattice_io.read_yaml(knobs_path))
```

The result lists the installed correction commands by group, e.g. `installed['tune']`. Cell 13 uses both tune and chromaticity groups.

**Optional study knobs.** Add a `CUSTOM` group using the same structure. For example, a command
with `targets: [{elements: qf2a.0.p}]` adds a local trim to that magnet's main strength on the positron line.
For a custom scale, use `knobs.install_knob(line, command, type='scale')`
in Python. The nominal correction workflow leaves custom controls at their study settings.
An additive study knob adds its trim to the selected strength. A scale multiplies the strength to which it is attached.

If a trim needs a variable created during error installation, keep it out of the cell 8 recipe.
After cell 10, call `knobs.install_custom_knobs(line, study_definitions)` with a separate dictionary
containing the study's `CUSTOM` group. Repeat for `opposing_beam_line` if needed.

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

## Errors

Each mode's error recipe gives the magnet selections,
error values and their units. Sampling, multipole conversion, sign conventions and
installation are in [errors.py](lattice_preparation/errors.py). Both installers use
`main_field()` from [circuits_and_families.py](lattice_preparation/circuits_and_families.py).
When reusing a saved trim-coil response, `errors.py` calls `_has_additive_knob()` in
[knobs.py](lattice_preparation/knobs.py) to check its connection.

### 108.4 error selection comparison

The original comparison used the `LCC_108.4.0` geometry, the Z or T strengths and the corresponding
`LCC_108` circuit workbook for each of the four lines. Each workbook matched the file at
commit `cb2f70c3` and its cover identifies the lattice tag, mode and beam. Cell 6 supplied
the categories and the catalogue supplied the family names. The 108
[Z recipe](model_definitions/LCC_108.4.0/z/errors/fccee_z_errors.yaml) and
[T recipe](model_definitions/LCC_108.4.0/t/errors/fccee_t_errors.yaml) use all 14 magnet
placement prescriptions and a 2.5σ Gaussian cut. The arc quadrupole and sextupole
prescriptions include the dispersion suppressors (DS) through the last dipole.
[Original 108 circuit reports](https://github.com/skostogl/fcc-ee-magnet-catalogue/tree/cb2f70c3011df1abd1f4d3444ce620b5766c7c12/LCC_108)

With the [updated reports](https://github.com/skostogl/fcc-ee-magnet-catalogue/tree/31e835852811d62b953bb862dbb01f2de7f25fb0/LCC_108),
both Z beams kept the same magnet selections, field signs and sampled errors at seed `12345`.
The electron records now use the updated catalogue region names.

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
exact elements directly. To select individual magnets by name for a custom `FIELD_ERRORS` entry, run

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
FIELD_ERRORS:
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
| `FIELD_ERRORS` | Normal and skew multipoles. Each prescription can contain several harmonics, or several terms for the same harmonic. |
| `SKEW_TRIM_COIL_INDUCED_ERRORS` | Cell 10 connects the induced field components to the sextupole coupling trim installed in cell 8. |
| `MAGNET_MISALIGNMENT_ERRORS` | Translations `shift_x`, `shift_y`, `shift_s` [m] and roll `rot_s_rad` [rad]. For arc sextupoles, `relative_to: arc_quadrupole` makes these residuals relative to the quadrupole. Overlapping prescriptions add. |
| `GIRDER_MISALIGNMENT_ERRORS` | Optional independent support motion for the original optics recipe. Mutually exclusive with the SSS prescription. |
| `MAGNETIC_CENTRE_ERRORS` | Equivalent field-centre offsets on quadrupoles, added to the mechanical and girder shifts and controlled with field errors. Adding independent dipole terms for the same displacement would double count it. |
| `BPM_READOUT_ERRORS` | Post-BBA offsets relative to the parent quadrupole. Arc and DS BPMs add their residual roll to the quadrupole body roll. |
| `ELEMENT_ERROR_OVERRIDES`, `EXCLUDED_ELEMENTS` | Replace selected static parameters for named elements, or exclude named elements from error selection. |

`systematic` gives the deterministic value and `random_sigma` the nonnegative width of a zero-mean Gaussian
**before** truncation. Magnet placement, girder and BPM axes with only `random_sigma` have zero systematic offset.
The Z and T recipes redraw values outside ±2.5 input sigmas and use SI units for misalignments. Custom
recipes can supply numeric shift and roll conversion factors in `ALIGNMENT_UNITS`.
On a fresh Z or T line, cell 9 creates `on_error_alignment`, `on_error_field` and `on_error_bpm` at zero.
Adding errors later preserves the current switch settings.
Set `line['on_error_field'] = 1.` for a field-only study. The random and systematic controls for
these three families start at one. Set `line['on_error_field_random'] = 0.` to keep only systematic field errors.
Changing a switch preserves the sampled values. The BPM switch controls its own readout residuals.
Its parent quadrupole’s displacement still enters the BPM reading.

### Long-range survey misalignments

One survey seed describes the wall-reference errors around the entire tunnel. Nearby components
are placed using many of the same references, so their displacements are correlated.
`SURVEY_SEED = None` skips this installation. Set `SURVEY_SEED = 7` to use published seed 7.
Cell 9 reuses `LT50+WIRE180_seed7.coo` beside the error YAML, or retrieves it from CERN GitLab if
it is missing. Alternatively, set `SURVEY_SEED` to the path of a local `.coo` file. A cached or
locally supplied file works offline. `ERROR_SEED` controls the independent draws from the error YAML.

The `Placement` class in `errors.py` fits a rigid transformation using wall references within 50 m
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
`SURVEY_REVISION` in `errors.py` identifies the placement code and published files used by the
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
- For absolute `bN/aN`, `B_ref` specifies the external field against which the coefficient was quoted. With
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
magnet_bores = magnet_bore_definitions['BEAM_APERTURES']
error_sign_mapping = errors.build_error_sign_mapping(
    magnet_bores, magnet_bore_definitions['BEAM_DIRECTIONS'])
errors.print_error_sign_mapping(
    error_sign_mapping, magnet_bores, arcs=magnet_bore_definitions['ARCS'],
    status=magnet_bore_definitions['STATUS'], component='systematic')
```

## RF and initial beam parameters

Cell 11 uses the cavity settings already in the lattice for radiation compensation and the 6D Twiss calculation.
After removal of `on_nonlinear`, cell 11 was checked on each original 108.4 line and on a fresh copy
prepared through cell 10 with all error families off and correction trims neutral. Each prepared
line reproduced its original tunes, energy loss per turn and IP beta functions exactly at full numerical precision.

| 108.4 line | Qx | Qy | Qs | Energy loss per turn [MeV] |
| --- | ---: | ---: | ---: | ---: |
| Z positron | 170.16694632 | 138.20013155 | 0.06058378 | 35.462368 |
| Z electron | 170.16994635 | 138.20013151 | 0.06058249 | 35.462368 |
| T positron | 338.21027290 | 147.24169036 | 0.07764922 | 9103.675443 |
| T electron | 338.21027353 | 147.24168534 | 0.07764767 | 9103.680944 |

Each pair gives the horizontal and vertical beta functions in millimetres before tune matching and beam–beam installation.

| 108.4 line | IPA | IPD | IPG | IPJ |
| --- | ---: | ---: | ---: | ---: |
| Z positron | (90.0648, 0.800030) | (90.0808, 0.800435) | (90.0866, 0.800672) | (90.0272, 0.799555) |
| Z electron | (90.0798, 0.800424) | (90.0643, 0.800024) | (90.0262, 0.799549) | (90.0855, 0.800663) |
| T positron | (885.2162, 1.618208) | (916.2351, 1.606233) | (943.6815, 1.602754) | (858.8016, 1.620693) |
| T electron | (916.2509, 1.606247) | (885.1937, 1.618260) | (858.7801, 1.620691) | (943.6723, 1.602743) |

Cells 12 and 14 call `machine.get_machine_parameters()` with the collision points in `BEAM_BEAM['ips']`.
For every model tag, the function configures the local `MachineAndBeamParametersGenerator` from the
loaded line and its optics. Cell 12 passes `tw6d` and prints the initial parameters. Cell 14 uses
`tw_matched`. To display its results, run `machine.print_machine_parameters(matched_beam_parameters)`.
Both cells calculate a separate result for the opposing beam when present. A local lattice JSON uses
the same `MODEL` selection. [Machine parameters](lattice_preparation/machine_parameters.py)

`prepare_beam_inputs(MODEL, MODE)` reads the operating point from
`model_definitions/<MODEL>/<MODE>/machine_parameters/fccee_<MODE>_machine_parameters_input.yaml`.
An existing file works offline. If it is missing, the function reads the block of consecutive `mode_dict` declarations
from the tagged ACC-model `generate_parameter_table.py` using GitLab line ranges and saves just the
requested mode in that YAML. For the top-quark lattice, `MODE='t'` selects the ACC-model point `tt`.
The CERN class `MachineAndBeamParametersGenerator` lives in [machine_parameters.py](lattice_preparation/machine_parameters.py).
The reference and the ramp use the `nohg_nocw` collision integrals, which omit hourglass and
crab-waist corrections. For `LCC_108.4.0`, both the [Z input](model_definitions/LCC_108.4.0/z/machine_parameters/fccee_z_machine_parameters_input.yaml)
and the [T input](model_definitions/LCC_108.4.0/t/machine_parameters/fccee_t_machine_parameters_input.yaml)
set `bs_lengthening` to 1.0 so cells 12, 14 and 16 use the calculated bunch length directly.
When creating a missing input for these two operating points, `prepare_beam_inputs()` replaces
the upstream factor (1.20 at Z, 1.18 at T) with 1.0. Existing YAML files and explicitly
supplied inputs take precedence.

**Check the generator for updates.** The constructor uses the local class offline. To compare
that class with CERN's current `master`, run this from the project root. An empty diff means the
class matches. The source record also gives the checksum of the complete upstream file.
[Version used by the project](PROJECT_HISTORY.md#inspected-software-and-data)

```python
import ast
from difflib import unified_diff
from pathlib import Path
from urllib.request import urlopen

def generator_lines(source):
    cls = next(c for c in ast.parse(source).body
               if isinstance(c, ast.ClassDef) and c.name == 'MachineAndBeamParametersGenerator')
    return source.splitlines(keepends=True)[cls.lineno - 1:cls.end_lineno]

local = Path('lattice_preparation/machine_parameters.py').read_text()
url = 'https://gitlab.cern.ch/acc-models/fcc/fcc-ee-beam-beam/-/raw/master/fcceebeambeam/MachineAndBeamParametersGenerator.py'
with urlopen(url, timeout=30) as response:
    upstream = response.read().decode()
print(''.join(unified_diff(generator_lines(local), generator_lines(upstream), 'local', 'CERN')), end='')
```

For an interactive comparison after cell 12, read a fresh copy of the tagged inputs, change one value
in memory and calculate the result with the same optics.

```python
trial_inputs = machine.prepare_beam_inputs(MODEL, MODE)
trial_inputs['mode_dict'][MODE]['number of bunches'] = 10_000
trial = machine.get_machine_parameters(line, tw6d, MODEL, MODE, BEAM_BEAM, inputs=trial_inputs)
machine.print_machine_parameters(trial)
```

A supplied dictionary goes directly into the calculation. The lattice still supplies the beam energy
and cavity voltages, and the Twiss table supplies the optics.

`MODE` selects the nominal RF frequency and tagged harmonic number in `mode_dict`. The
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
synchrotron-radiation-only predictions are available as `bunch_length_BS`, `bunch_length_SR` [m]
and the corresponding fractional energy spreads. The collision setting selects the active pair.
The natural rms energy spread `energy_spread_SR` comes from `sigma_delta_SR()`.
The generator's `generator_damping_time` and the lattice's `longitudinal_damping_time` are
both in turns. The separate beam–beam ramp uses the lattice damping time.

Cell 11 compensates the radiation loss and applies tapering before measuring each beam’s 6D optics.
Cell 13 calls `lattice_tools.tune_chroma_targets()` for each beam. It returns a dictionary with
Qx and Qy rounded to four decimals and dQx and dQy to two.

With `SIDEBAND = None`, the four targets stay unchanged. For a numeric setting, cell 13 calls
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

**LCC_108.4.0 matching targets after tapering**

| Line | Qx target, `SIDEBAND = None` | Qx target, `SIDEBAND = 0.2` | Qy target | dQx target | dQy target |
|---|---:|---:|---:|---:|---:|
| Z positron | 170.1669 | 170.1332843 | 138.2001 | 4.06 | 5.10 |
| Z electron | 170.1699 | 170.1332815 | 138.2001 | 4.06 | 5.09 |
| T positron | 338.2103 | 338.1708283 | 147.2417 | 2.53 | 6.75 |
| T electron | 338.2103 | 338.1708249 | 147.2417 | 2.58 | 6.93 |

All four lines met the tune (10⁻⁶) and chromaticity (0.01) tolerances with both settings.
With `SIDEBAND = 0.2`, the largest absolute differences after compensation were
1.35 × 10⁻⁸ in tune and 4.24 × 10⁻⁶ in chromaticity. With `SIDEBAND = None`, they were
2.13 × 10⁻¹⁰ and 0.00457. These checks ran cells 8, 11 and 13 on the native lines.

The numerical studies below used the earlier 4D matching targets. Rerun them with the
tapered 6D targets before using their results as reference values for the current constructor.

**Four-target sextupole study on 108.4.** Starting from the earlier cell 13 working point
with `SIDEBAND = 0.2`, a study varied the four existing SF1, SF2, SD1 and SD2
additive trims together. It retained the original first-order targets and requested
zero for both quadratic tune coefficients (`ddqx/2` and `ddqy/2`). The 6D Twiss
used mean radiation and `delta_chrom=0.0002`. The table gives the observed result
after 12 matching steps and renewed energy-loss compensation. These are settings
reached in the test. A different search can give a different compromise.

| Line | Initial (Q″ₓ/2, Q″ᵧ/2) | Final (Q″ₓ/2, Q″ᵧ/2) | Final (Q′ₓ, Q′ᵧ) | Largest change to a family K₂ [m⁻³] |
| --- | ---: | ---: | ---: | ---: |
| Z positron | (316.1, 583.9) | (21.0, 381.9) | (4.0604, 5.1002) | 0.382 |
| Z electron | (311.7, 587.1) | (192.1, 403.2) | (4.0632, 5.1007) | 0.357 |
| T positron | (392.4, 67.4) | (370.3, 52.5) | (2.5690, 6.9292) | 0.389 |
| T electron | (377.9, 70.4) | (354.6, 55.4) | (2.5589, 6.9392) | 0.378 |

All four lines kept Q′ within 0.004 of each target. Reducing the momentum step
from 0.0002 to 0.00005 changed the reported final quadratic coefficients by less
than 0.3. The radiation-off 4D matches also fell short of zero. On both positron
lines, a separate 6D test requested a shift of −5 in each quadratic coefficient
while retaining the same Q′ targets. The measured shifts were (−4.98, −4.99) at Z
and (−5.05, −5.00) at T. The four sextupole families can therefore make a small
simultaneous correction around these optics.

**Four-target match with sextupole and octupole trims.** The same 108.4 working
points and first-order targets were used with two more variables available to
the fit. The existing `dko_arc_f` and `dko_arc_d` add octupole strength at the
QF2 and QD1 quadrupoles. All six trims varied in one 6D match. Each row reports
the optics after energy-loss compensation at the matching step of Δδ = 0.0002.

| Line | Final (Q′ₓ, Q′ᵧ) | Final (Q″ₓ/2, Q″ᵧ/2) | ΔK₂ for SF1, SF2, SD1, SD2 [m⁻³] | dko_arc_f, dko_arc_d [m⁻⁴] |
| --- | --- | --- | --- | --- |
| Z positron | (4.06000, 5.10000) | (+0.0028, +0.0008) | (−0.09526, +0.09531, −0.01915, +0.01934) | (−0.07902, +0.29128) |
| Z electron | (4.06000, 5.10000) | (+0.0019, +0.0001) | (−0.09515, +0.09519, −0.01969, +0.01989) | (−0.07828, +0.29127) |
| T positron | (2.57000, 6.93000) | (+0.1047, +0.1800) | (−0.41589, +0.40559, −0.10975, +0.10951) | (−1.31868, +0.27831) |
| T electron | (2.56004, 6.94000) | (−0.1493, +0.1046) | (−0.41534, +0.40507, −0.10369, +0.10349) | (−1.26572, +0.24171) |

The fit used Xsuite's default variable weights and no hardware bounds. The
finite-difference trim steps were 0.001 m⁻³ and 0.01 m⁻⁴. First-order targets had
tolerance 0.003 and weight 1. Targets on `ddqx` and `ddqy` had tolerance 0.4
and weight 0.0075 (equivalent tolerance 0.2 on Q″/2). Repeating the final Twiss
at Δδ = 0.0001 and 0.00005 gave a largest absolute Q″/2 of 0.369 and a largest
first-order target error of 0.00228 across the three steps.

These six strengths provide one solution. On both Z beams the SF1 family K₂
changed from +0.070 to about −0.025 m⁻³. At T the on-momentum tunes missed their
cell 13 targets by up to 2.11 × 10⁻⁶ after compensation (cell 13 tolerance
1 × 10⁻⁶). This was a study of chromaticity with the tune trims held fixed.

**Octupole-only match on the four 108.4 cell 13 working points.** Starting from
the same mean-radiation optics as the six-trim test, the fit varied only
`dko_arc_f` and `dko_arc_d` (step 0.01 m⁻⁴) and targeted `ddqx = ddqy = 0`
with tolerance 0.4, or 0.2 on Q″/2. All four fits converged. The four sextupole
family variables, their trim commands and both tune trims retained their cell 13
values. The reported optics include a fresh energy-loss compensation.

| Line | dko_arc_f [m⁻⁴] | dko_arc_d [m⁻⁴] | Q″ₓ/2, Q″ᵧ/2 at fit step (2 × 10⁻⁴) | Q″ₓ/2, Q″ᵧ/2 at constructor step (5 × 10⁻⁵) | Q′ₓ, Q′ᵧ at constructor step |
| --- | ---: | ---: | --- | --- | --- |
| Z positron | −0.11367 | +0.37497 | (+0.00423, +0.00007) | (+0.32239, +0.01163) | (4.06000, 5.10000) |
| Z electron | −0.11301 | +0.37517 | (+0.06076, −0.02345) | (+0.34316, −0.00029) | (4.06000, 5.10000) |
| T positron | −1.29822 | +2.66310 | (−0.00445, +0.00101) | (+0.05616, −0.02263) | (2.56993, 6.92998) |
| T electron | −1.25227 | +2.61284 | (−0.01212, −0.00002) | (+0.09390, +0.00226) | (2.55993, 6.93998) |

At the constructor step the largest tune error was 1.68 × 10⁻⁸ (tolerance 10⁻⁶)
and the largest first-order chromaticity error was 6.78 × 10⁻⁵ (tolerance 0.01).
Both Z horizontal curvatures exceeded the tighter 0.2 fit tolerance when read
at this smaller step. All four lines stayed within the optics-correction
tolerance of 1 on Q″/2 at each of the three momentum steps checked (2 × 10⁻⁴,
10⁻⁴ and 5 × 10⁻⁵). The fit imposed no hardware bounds.

**Cell 14 with the 6D targets.** With `SIDEBAND = 0.2` and `bs_lengthening = 1.0`,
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

**Earlier cell 14 check on LCC_108.4.0 with 4D targets and factors of 1.20 at Z and 1.18 at T.**
With `SIDEBAND = 0.2`, the matched 6D optics give
the following geometric emittances and colliding-beam rms parameters before lens installation.
The last column gives the matched bunch length minus its cell 12 value for the same beam.

| Line | εx [nm] | εy [pm] | Bunch length [mm] | Relative energy spread [%] | Δ bunch length [µm] |
|---|---:|---:|---:|---:|---:|
| Z positron | 1.16330 | 1.84964 | 17.17215 | 0.182388 | −1.11 |
| Z electron | 1.16331 | 1.84964 | 17.17213 | 0.182388 | −1.20 |
| T positron | 2.25556 | 2.25556 | 4.21241 | 0.231302 | +0.15 |
| T electron | 2.25582 | 2.25582 | 4.21227 | 0.231300 | +0.15 |

At Z the generator increases εy to reach the tagged vertical beam–beam tune-shift limit
of 0.08670. At T the calculated shift is about 0.09383, below the limit of 0.12, so εy
retains the tagged ratio of 0.001 × εx. The table uses nm for εx and pm for εy.

The largest change among the four quantities was a 0.07593% increase in the Z electron horizontal
emittance with `SIDEBAND = 0.2`. With `SIDEBAND = None`, the largest increases were 0.00056%
in both T positron emittances. In all eight cases, cell 14 preserved the cell 12 results, RF settings
and fitted trims. A fresh 6D Twiss confirmed the horizontal emittance and the four-IP mean β* for
each beam. A second solver reproduced the colliding bunch length using the same `nohg_nocw`
equilibrium and applying the tagged length factor once.

### Beam–beam lenses

With two lines, cell 15 installs one inactive lens at each collision IP on each beam.
A lens takes the matched emittances, bunch population, bunch length and transverse covariance
of the opposing beam at the same IP. Xsuite's `TwissTable.reverse()` expresses that beam's
optics in the tracked beam's frame. On the 108.4 T electron line at IPJ, for example,
the matched positron bunch supplies a horizontal rms size of 44.04 µm. The earlier single-line
estimate was 46.10 µm. For a single local line, the installer estimates the opposing optics by
reversing the selected line with the opposite charge. Lenses saved at these IPs are replaced
with the current settings. The default is 251 slices and zero initial strength.

On the native `LCC_108.4.0` Z and T lines with `SIDEBAND = 0.2`, all 16 lenses
were at their IP markers. Each lens reproduced the opposing bunch's charge, population,
longitudinal slice distribution and all ten transverse covariance terms at that IP.
Rerunning cell 15 gave the same slice data and four lenses per line. With the lenses off,
the largest relative change in an IP beta function was 1.74 × 10⁻⁹. The largest change
in the computed synchrotron tune was 5.62 × 10⁻⁷ on the T electron line. Tracking
test particles through each inactive lens preserved their coordinates to numerical precision.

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
Cell 2 leaves `BEAM_BEAM_STRENGTHS = None` by default. Cell 16 selects `ramp_strengths`
from the current mode and the lines in memory. With both Z lines loaded it requests
`[0.5, 1.0]`, even when saving just one beam. T and the single-line approximation use
`[1.0]`. Set `BEAM_BEAM_STRENGTHS` to an increasing list of fractions to override this
choice. For example, `[1.0]` requests full strength first at Z. Failed trials still
trigger smaller steps.
At fraction `s`, each beam sees the opposing bunch population `s × N` in two calculations.
Xfields applies `scale_strength = s` to the kick and keeps the nominal slice populations.
The longitudinal solver uses `s × N` in the beamstrahlung integrals. The Twiss beta functions
provide beam sizes, so the solver still needs the population. At fixed sizes the integrals
for energy loss and excitation scale as `s²` and `s³` respectively.
[Xfields kick](https://github.com/xsuite/xfields/blob/main/xfields/beam_elements/beambeam_src/beambeam3d.h) ·
[Beamstrahlung integrals, Eqs. 1–2](https://arxiv.org/html/2404.09012v1#S2.SS1)
At each strength the calculation updates the transverse covariance of the opposing bunch at each IP.
The reference uses four-IP mean beta functions. The ramp uses each IP's local beta functions:
the generator sums the damping and excitation contributions for all collisions before solving.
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

If a trial gives no usable tracked-beam Twiss, bunch-length equilibrium or converged IP beta functions, cell 16
restores the last successful state and tests halfway between that strength and the failed trial.
After an intermediate success it retries the higher strength from the newly converged optics
and can resume the requested sequence. If the higher strength remains unreachable, the search stops
when the bounds differ by at most `BEAM_BEAM_STRENGTH_RESOLUTION` (2.5 percentage points
in cell 2). The standalone function accepts a finer resolution for dedicated studies.
If a final hold fails, cell 16 steps back through previously accepted strengths and confirms
each candidate before returning it. Below the first ramp point it tries half that strength
down to the same resolution. If no positive step succeeds,
it checks the forward Twiss at zero strength and retains the matched beam parameters.
Invalid ramp settings raise an error.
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

**Cell 16 with the same population fraction in both calculations.** On the two native
`LCC_108.4.0` beams, the default ramp with `SIDEBAND = 0.2` gave the following results.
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

The previous Z default tried 100% immediately. The seventh Twiss call failed on the
positron line (`Invalid n2`) and the ramp retried at 50%. Starting at 50% on the same
cell 15 lines avoided those seven calls. The full 32-row `beta_history` and both final
bunch lengths matched exactly. Cell 16 took 103.9 s compared with 111.1 s in this check.

**Earlier step-size check with a Z factor of 1.20.** Repeating the Z equilibrium at 11.25 nm changed βy by
at most 0.047% across both beams and all four IPs. The same comparison between
45 and 11.25 nm gave 0.232%.

**Earlier 500-turn tracking at full strength with factors of 1.20 at Z and 1.18 at T.** Tracking started at the
first cavity after cell 16, with the converged opposing bunches held fixed and the lenses on.
The check used mean synchrotron radiation without quantum excitation or beamstrahlung
photon emission. Each beam had 12 vertical launch amplitudes from 0.005 to 3 σy at
0° and 90° in normalized phase space. A finer Z scan added 12 amplitudes per beam
near the vertical half-integer at both phases. All 96 Z and 48 T particles survived.

At Z the core vertical tunes were 138.5070 for positrons and 138.5240 for electrons.
The average vertical phase advance over 500 turns depended on launch phase.
At 1 σy the electron launched at 0° averaged 0.49990 cycles per turn and its
amplitude stayed between 0.975 and 1.020 σy. The 90° launch averaged 0.50438
and damped to 0.807 σy. The T particles damped rapidly. Long-term stability with
both bunches evolving remains open.

<details>
<summary>Earlier 108.4 checks with full population in the bunch-length calculation at every step</summary>

**Earlier cell 16 on the native 108.4 Z and T lines.** With both beams, `SIDEBAND = 0.2`
and 45 nm transverse Twiss steps, cell 16 confirmed 70% at Z and 55% at T.
Each IP entry gives the collision-on βx in metres and βy in millimetres.

| Mode | Beam | Strength | Bunch length [mm] | IPA βx / βy | IPD βx / βy | IPG βx / βy | IPJ βx / βy |
|---|---|---:|---:|---:|---:|---:|---:|
| Z | Positron | 70% | 17.0039 | 0.0874 / 0.545 | 0.0874 / 0.548 | 0.0875 / 0.546 | 0.0874 / 0.541 |
| Z | Electron | 70% | 17.4547 | 0.0874 / 0.553 | 0.0874 / 0.548 | 0.0874 / 0.545 | 0.0874 / 0.550 |
| T | Positron | 55% | 4.7929 | 0.6388 / 1.981 | 0.6644 / 0.695 | 0.6850 / 1.407 | 0.6192 / 2.885 |
| T | Electron | 55% | 4.8016 | 0.6640 / 0.691 | 0.6384 / 1.986 | 0.6188 / 2.903 | 0.6846 / 1.416 |

At Z, 75% passed the short check. During confirmation the electron βy at IPA drifted
by 1.002%, exceeding the 1% limit. The ramp returned to the previous accepted point,
70%. It did not sample 72.5%. At T, the electron 6D Twiss failed at 57.5%. The 55%
point passed after 16 initial updates and 20 more at fixed strength. Across both beams
and all four IPs, the largest excursions during the successful holds were 0.042% at Z
and 0.338% at T.

At every lens update, the slice distribution and all ten transverse covariance terms
agreed with the incoming opposing bunch at the same IP. A fresh 6D Twiss on each returned
line reproduced every beta in the table. With the two modes running in parallel and these
checks active, cell 16 took 5 min 37 s at Z (282 forward Twiss calls) and 3 min 45 s at T
(165 calls).

**Earlier 108.4 T run with a 50-update hold.** With cached tagged inputs, both native lines,
`SIDEBAND = 0.2` and the 45 nm Twiss step, cell 16 took 5 min 39 s on the development
machine (257 forward 6D Twiss calls, including failed trials). Preparation through
cell 15 took 2 min 49 s. The 57.5% trial failed on the electron Twiss. The single
50-update hold at 55% passed: the largest excursion was 0.611%, and the largest sum
over the final five updates was 0.937%. The positron and electron bunch lengths were
4.7963 and 4.7981 mm. Cell 17 switched off all eight lenses.

At the end of that 50-update hold the collision-on 6D tunes `(Qx, Qy)` were
`(338.23892, 147.45856)` for the positron and `(338.23894, 147.45890)` for the electron.
Both vertical tunes were about 0.041 below 147.5. In the separate fixed-strength
57.109375% trial, the electron vertical tune rose from 147.46600 to 147.49281
before its Twiss failed; a crossing of 147.5 was not observed.

| Collision-on βy at 55% [mm] | IPA | IPD | IPG | IPJ |
|---|---:|---:|---:|---:|
| Positron | 1.986 | 0.695 | 1.404 | 2.887 |
| Electron | 0.691 | 1.980 | 2.901 | 1.419 |

**Why the ramp holds the strength fixed.** A five-update test alone accepted 79.765625%
at Z. In 50 further updates one IP beta moved 10.870% and one bunch length moved 2.367%.
At T it accepted 55.3125%. There, the largest excursion was 0.764% in beta and 0.194% in
bunch length, but the total beta movement in a five-update window reached 1.030%.

**Earlier single-update results.** These 108.4 scans used `SIDEBAND = 0.2` and a 1% beta convergence criterion. All six Twiss
finite-difference steps were scaled together at the first cavity. The entries give the
highest lens strength with a change within 1% in both beta functions at every IP of both beams.

| Transverse Twiss step | Opposing transverse covariance taken at | Z | T |
|---|---|---:|---:|
| 45 nm (default during this scan) | Entrance to the opposing beam's lens | 81.25% | 57.03% |
| 45 nm | IP marker | 82.50% | 56.33% |
| 30 nm | IP marker | 82.50% | 56.33% |
| 15 nm | IP marker | 81.25% | 56.33% |

**Dynamic beta with the earlier criterion.** These cell 16 values use the last accepted
strength, 81.25% at Z and 57.03125% at T. The largest change in beta in the accepted
iteration was 0.939% at Z and 0.982% at T. Cell 17 then switches off the lenses for
`tw_final` and for the saved line.

| Mode | IP | Electron βx [m] | Electron βy [mm] | Positron βx [m] | Positron βy [mm] |
|---|---|---:|---:|---:|---:|
| Z | IPA | 0.087010 | 0.551 | 0.087039 | 0.532 |
| Z | IPD | 0.086996 | 0.535 | 0.087056 | 0.545 |
| Z | IPG | 0.086963 | 0.526 | 0.087065 | 0.536 |
| Z | IPJ | 0.087020 | 0.542 | 0.087007 | 0.523 |
| T | IPA | 0.665451 | 0.578 | 0.647141 | 2.217 |
| T | IPD | 0.639861 | 2.406 | 0.672661 | 0.619 |
| T | IPG | 0.620198 | 3.728 | 0.693441 | 1.512 |
| T | IPJ | 0.686061 | 1.590 | 0.627269 | 3.409 |

**Fourfold symmetry at T.** In the tagged 108.4 lattice, the native 4D optics of both
beams give almost equal collision-point betas: βx is 0.90045–0.90053 m and βy is
1.60128–1.60139 mm. The full ring has no exact fourfold symmetry. Both powered RF
cavities are between IPG and IPJ. In that quarter the vertical phase advances by
37.560 turns, versus about 36.560 in each other quarter. The extra full turn leaves
nearly the same endpoint phase modulo one turn. After radiation compensation and
matching, with the lenses off, βy spans 1.6032–1.6209 mm across both beams. At the
earlier 57.03125% T ramp strength it spans 0.578–3.728 mm.

**T ramp and the 1% stopping rule.** Reopening both prepared T lines and restoring the
accepted strength reproduced the collision-on IP betas to within 6 × 10⁻⁸ relative.
At 57.03125%, continuing the ordinary two-beam update at the same strength took electron
βy at IPG from 3.728 to 6.019 mm in 32 additional updates. The next electron Twiss failed.
The earlier single-update test therefore accepted a transient result.
For comparison, 50 additional updates at fixed 50% strength reduced the last maximum
beta change to 0.00015%. At 55% the betas were bounded through 50 additional updates
but still alternated, with a 0.53% change on the last update.

At 57.03125%, retaining both beams' matched, lens-off sizes throughout the strength scan
gave βy of 1.366–1.479 mm across the eight beam/IP combinations. Updating the opposing
bunches during the ramp produced the larger range above. At 57.109375%, holding the
transverse lens covariances fixed at their last accepted values and updating just the
longitudinal slices was sufficient to lose the electron periodic optics. Near that starting
point a ±0.1% perturbation of either bunch length gave an approximately 1.67-fold
amplification per update along the mode in which the two lengths change in opposite
directions. Halving the probe gave the same factor. This is a local response of the
optics/equilibrium calculation with fixed transverse lens covariances. In the converse
test, fixing each beam's bunch length and updating its transverse optics kept the electron
βy at IPG near 3.91 mm for 40 updates. The largest beta change still oscillated near 1%.
With both updates active, the positron bunch shortened from 4.927 to 4.425 mm while the
electron bunch lengthened from 5.085 to 6.137 mm. The electron vertical tune reached
147.4928 on the last completed update. Physical beam stability requires independent evidence.

**T ramp at 57.109375%.** Starting from the accepted 57.03125% state, a diagnostic
allowed 60 iterations at this trial strength. The smallest maximum beta change was
1.164% at iteration 6 (1% tolerance). Electron `bety` at IPG grew on every completed
iteration, from 3.769 mm at the start of the trial to 12.571 mm after iteration 24.
The electron 6D Twiss failed on iteration 25 with `Invalid n2`. Increasing the
iteration limit did not recover this step.

<details>
<summary>Largest beta change in each completed iteration</summary>

The largest absolute change was vertical in all 24 iterations. The sign below is the
direction of the change in that beam's beta relative to the preceding iteration.

| Iteration | Beam | IP | Change in βy |
|---:|---|---|---:|
| 1 | Positron | IPA | -1.564% |
| 2 | Electron | IPD | +1.404% |
| 3 | Positron | IPA | -1.329% |
| 4 | Electron | IPD | +1.224% |
| 5 | Positron | IPA | -1.227% |
| 6 | Electron | IPD | +1.164% |
| 7 | Positron | IPA | -1.200% |
| 8 | Electron | IPD | +1.164% |
| 9 | Positron | IPA | -1.211% |
| 10 | Electron | IPD | +1.205% |
| 11 | Electron | IPJ | +1.315% |
| 12 | Electron | IPD | +1.282% |
| 13 | Electron | IPJ | +1.492% |
| 14 | Electron | IPD | +1.410% |
| 15 | Electron | IPJ | +1.746% |
| 16 | Electron | IPD | +1.627% |
| 17 | Electron | IPJ | +2.146% |
| 18 | Electron | IPD | +2.034% |
| 19 | Electron | IPG | +3.027% |
| 20 | Electron | IPD | +2.973% |
| 21 | Electron | IPG | +5.304% |
| 22 | Electron | IPD | +6.296% |
| 23 | Electron | IPG | +16.598% |
| 24 | Electron | IPG | +111.917% |

</details>

</details>

At the end of the ramp, `compute_beam_beam_tune_shift()` estimates the small-amplitude tune shifts
at full bunch population. It uses the first collision IP's beta functions and Gaussian beam sizes, neglecting hourglass.
The crossing-plane size becomes `hypot(sigma, bunch_length_BS * tan(half_xing_angle))`.
This is the horizontal size for `xing_plane = 0` and the vertical size for `np.pi / 2`.
Both angles are in radians. The standalone tune-shift function supports these two planes modulo π.
The constructor's longitudinal calculation requires horizontal crossing at nonzero angle.
[Zhou et al., Eq. 18](https://doi.org/10.1103/PhysRevAccelBeams.26.071001)

After cell 17, `tw_final` describes the lattice with the collision kicks switched off.
For a run with collisions, `ramp_result['beam_beam_strength']` gives the
strength used for the recorded bunch length and energy spread. The `target_reached` flag in
the same dictionary says whether the ramp reached its final requested strength. When a positive
step succeeds, `beta_star_ips` identifies the first IP reported in the scalar `betastar_x` and
`betastar_y` fields. The bunch-length calculation uses all IPs in `BEAM_BEAM['ips']`.
With collisions disabled, the lens list is empty and cell 17 calculates the final optics directly.

In the earlier full-population longitudinal tests, cell 17 switched off all four lenses per beam after the 70% Z and 55% T ramps.
The final 6D tunes and chromaticities matched their pre-ramp values measured with the lenses
installed at zero strength. The closed orbit, βx and βy also matched at every original lattice row.
Across both beams and the four IPs, βy returned from 0.5414–0.5527 to 0.7997–0.8008 mm at Z,
and from 0.6908–2.9034 to 1.6032–1.6209 mm at T. The lens slice data, colliding bunch lengths
and energy spreads kept their cell 16 values. The collision-on IP betas remain available in
`beta_history` at the retained strength.

### Save and reload

The `development` branch includes the prepared [Z](prepared_lattices/LCC_108.4.0/z/) and
[T](prepared_lattices/LCC_108.4.0/t/) lines for both beams and their machine-parameter YAMLs.
The reload example below works directly after cloning this branch. A default two-beam run
overwrites the local reference files for the selected mode.

Open the [Z metadata report](prepared_lattices/LCC_108.4.0/z/FCCee_lattice_metadata.html)
or the [T metadata report](prepared_lattices/LCC_108.4.0/t/FCCee_lattice_metadata.html)
in a recent browser and select the positron or electron beam. Cell 18 fills
[`metadata_report_template.html`](lattice_preparation/metadata_report_template.html) with the
selected beams' data and writes one self-contained `FCCee_lattice_metadata.html` per energy.
Search by name, key or value. Open a
record for its full contents and Python lookup. Each dictionary is marked **JSON + HTML** or
**HTML only**. **Download full metadata** exports the selected beam's complete dictionary as JSON.
Under `correction_knobs`, expand `orbit`, `optics`, `coupling` or `second_order_chrom` for
the magnet counts and searchable lists. Cell 18 builds those tables from the line even when
the saved JSON omits `correction_knobs`. The tables are separate from the metadata download.
The report includes SHA-256 checksums of the corresponding lattice and parameter files.

In cell 2, `SAVE_METADATA` defaults to `True` for all four dictionaries. Set an entry to `False`
to omit that dictionary from the saved line. For example, after construction you can set
`SAVE_METADATA['nominal_fields'] = False` and rerun cell 18. The working lines, HTML report,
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

Cell 3 starts a fresh `lattice_io.LatticeInputs` record for the loaded model and strengths.
Cell 4 sets the default paths. Cells 5, 8 and 9 record the YAML files as they read them.
For example, set `knobs_path` before running cell 8 to use a custom recipe. Rerunning cell 4
afterwards leaves the recorded path unchanged. Skipped knob and error cells leave those entries out.
Inspect `inputs.files[beam]` for beam-specific files and `inputs.shared` for the shared YAML files.

Cell 16 sets `machine_parameters` and `opposing_beam_final_parameters` after the ramp.
With collisions disabled, both beams keep their matched values and `beta_history` and
`ramp_result` are both `None`. Cell 18 saves only the beams
requested by `BEAM`, even when the ramp used both lines.

Cell 18 writes `prepared_lattice.json.gz` and `prepared_machine_parameters.yaml` under `prepared_lattices/<MODEL>/<MODE>/`.
To keep a separate study in the same folder, set `OUTPUT_FILE = 'study.json.gz'` in cell 2.
Its parameters and report will be saved in `prepared_machine_parameters_study.yaml` and
`FCCee_lattice_metadata_study.html`.
With `BEAM = 'both'`, the default outputs are `prepared_lattice_p.json.gz`, `prepared_lattice_e.json.gz`,
`prepared_machine_parameters_p.yaml`, `prepared_machine_parameters_e.yaml` and the shared HTML report.
A custom filename uses the same beam suffixes. After the ramp, each YAML contains that beam's
matched parameters and its own bunch sizes at the same retained collision strength.
Use a `.json` filename for uncompressed output or set `OUTPUT_FILE = None` to skip saving.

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
Cell 18 reads the lens strengths once when saving the JSON and writes those same values to
`beam_beam.saved_lens_strengths` in the YAML. With collisions disabled from a fresh lattice,
the ramp strength is null and the lens dictionary is empty.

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

The HTML report and its JSON download list the available switches under `tuning_errors['knobs']`.
The prepared line stores the switches and their values in `line.vars`. Read a switch with
`line['on_error_field']` or list them with `errors.error_knob_names(line)`. This function
finds names beginning with `on_error_` and custom switches named in `field_settings`.
Cell 18 builds the list before applying `SAVE_METADATA`. If you omit `tuning_errors`, custom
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

When one rule supplies all the magnet's random offsets, `magnet['alignment']` stores its
`prescription_index` once. This is the zero-based position in `MAGNET_MISALIGNMENT_ERRORS`.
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
magnet = line.metadata['tuning_errors']['magnets'][name]
alignment = errors.expanded_alignment(magnet)
dx = alignment['shift_x']['random']
```

Each relative field contribution keeps its `random` draw and a `setting` number. Use this number
to look up the shared record in `line.metadata['tuning_errors']['field_settings']`. The record
gives the `harmonic`, `reference_radius_m` in metres, units, systematic coefficient, reference
convention and any aperture signs. Its `prescription_index` points to the entry in the input YAML
`FIELD_ERRORS` list and `prescription_name` gives the optional label. Both lists start at zero.
Direct inputs can have no YAML index.

For example, in the Z positron report open `tuning_errors`, search for `qd1a.27.p` and open the
magnet. Select setting `41` beside `b2` to see the full record. It refers to `FIELD_ERRORS[1]`,
named `arc_quadrupole_qd`. You can also search for `field_settings[41]` or `FIELD_ERRORS[1]`.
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

In `line.metadata['tuning_errors']['bpm_samples']`, each BPM normally has one prescription.
This is the YAML rule that selects the monitors and sets their readout errors.
`prescription_index` is its zero-based position in `BPM_READOUT_ERRORS` and `prescription_name`
is its optional label. The monitor's `random` dictionary holds the sampled residuals by axis.
Shifts are in metres and roll is in radians. The `systematic` dictionary contains only nonzero
offsets. If the dictionary or an axis is missing, its systematic offset is zero.

For example, in the Z positron report search `bpm_qd8m.7.p` under `bpm_samples`. It uses
`BPM_READOUT_ERRORS[1]` (`straight_and_ir_bpms`). Search for `BPM_READOUT_ERRORS[1]` to find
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

Each installation in `tuning_errors['sextupole_trim_errors']` stores its `calibration`,
`reference_rigidity_T_m` and `variable_prefix` once. Each sextupole in `elements` keeps
`element_name`, `calibration_family`, `category` and `knob`. Cell 10 uses the prefix and magnet
name to recover the variables for the coil current, host excitation and calibrated harmonics.
It verifies the connections before reusing them. The cell's `sextupole_trim_summary`, HTML
report and JSON download include the full variable names. To read the first coil after reload,
use

```python
model = line.metadata['tuning_errors']['sextupole_trim_errors'][0]
coil = errors.expanded_trim_model(model)['elements'][0]
current_A = line[coil['current_A']]
```

Older installations with explicit names still work. When saving them again, cell 18 shortens
the records only if it can recover the original entries exactly.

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
  Its default `ERROR_STRENGTHS` ramps alignment, field and BPM errors to 1. It also ramps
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
   nonlinear tuning, injection and booster studies each need an agreed scope.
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
   The pair scan above quantifies both at Z and T. Same-sign imaginary commands at ±0.0001
   produced the largest residual with the saved weights.
6. Check the full-strength Z candidate with tracking in which both bunches evolve.
   Examine the vertical half-integer and changes in beam sizes at each IP. Compare the
   unequal T dynamic betas with tracking. Use the same fraction of each nominal population
   for the kicks and the longitudinal equilibrium.

## Working rules

- Calibrate IP knobs with bipolar shifts around the chosen working optics. Save the weights and reset the calibrated commands to zero. Preserve the shared switch when a sibling command is in use.
  When using existing knobs to match the optics, keep the fitted settings applied. Cell 13 does this for tune and chromaticity.
- For the remaining constructor steps, follow `FCCeePerformanceStudies/studies/construct_lattice.py`
  in order. Bring any difference in physics or magnet selection to the user before implementing it.
- Keep study-specific helper functions in this project. Use the upstream repositories as references
  when adapting and checking their implementations.
- Keep the numbered interactive workflow and ordinary imports. Define functions in the supporting modules. Show a strength formula and its controls
  together. Prefer a few explicit lines when they make the physics easier to follow. Use exact function
  names, filenames and units when explaining a change. Start each helper with a short Python docstring
  stating its purpose and, where useful, its units, return value or effect on the line.
- For new physics, source adaptations or a conflict with an original function, explain the original behavior
  and proposed change and obtain the user's approval. Preserve formulas, defaults, correlations and
  correction order. Continue an already approved batch without repeating the request.
- Explain each proposed change and wait for the user's approval before applying it. This includes
  testing a new corrector layout or matching design on a temporary line. A request to diagnose
  the existing design authorizes checks of that design.
- Inspect the native JSON and actual definitions before making claims about the machine. Check DS limits
  against the last dipole. Use the latest agreed table and identify the source and applicability of any
  supplement.
- Preserve the sibling source repositories and the documented future constructor interfaces. Record durable
  approved changes here. Keep input instructions and source citations in short comments in the active
  knob and error YAML files. A future project-specific skill can point here. Installing Xsuite skills was deferred.
- Commits, pushes, public tags, companion-repository creation and upstream requests require explicit
  authorization.
