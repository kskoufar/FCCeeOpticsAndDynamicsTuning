# FCC-ee optics and dynamics tuning

## Scope and current state

This project prepares an Xsuite lattice once so collider and booster studies can use the same machine,
controls and error definitions. The working example is the **LCC_107.0.3 Z positron line** (`fccee_p_ring`).
Its constructor matches the nominal optics and recalculates the Z beam parameters. With collisions
selected, it installs the beam–beam lenses and ramps toward 100% strength. If the optics
limit the ramp, it keeps the beam parameters from the highest converged strength.
It then switches off the lenses, calculates the final 6D optics with mean radiation and optionally saves
the prepared line and its beam parameters for subsequent studies.
Nonlinear tuning, injection and booster workflows are planned.

The [constructor](lattice_preparation/000_construct_lattice.py) selects the model and energy, reads the
circuits, installs the knobs and errors, and calculates the machine parameters. Edit the
[knob weights](model_definitions/LCC_107.0.3/z/knobs/fccee_z_knobs.yaml) and
[error tolerances](model_definitions/LCC_107.0.3/z/errors/fccee_z_errors.yaml) in the active YAML files.
Their comments explain the inputs and identify their sources.
The knob YAML starts with ring-wide settings, followed by IP dispersion, coupling and waist weights.
In the error YAML, magnetic-centre shifts and trim-coil fields are grouped with field errors because
they share `on_error_field`. Mechanical alignment, BPM readout and individual exceptions follow.

## Run and environment

Use a Python environment with Xsuite, NumPy, SciPy, mpmath, pandas and PyYAML. Excel catalogue conversion needs
openpyxl. Plots use Matplotlib and optional amplitude detuning uses nafflib. From the repository root, run
the constructor with the following command.

```sh
python lattice_preparation/000_construct_lattice.py
```

For interactive work in VS Code, set the Interactive Window working directory to `lattice_preparation` and
start with cell 1 (**Imports**). In IPython, run these commands from the repository root.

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
When testing save/reload itself, write both outputs in a temporary directory and remove them after verification.

After running cell 1 (**Imports**), type `errors.sample_errors?` in IPython or the VS Code Interactive
Window for the signature and description. Use `knobs.install_coupling_knobs??` to see the source as well.

## Constructor workflow

Cells 1–7 establish the nominal lattice, 8–11 install knobs and errors, 12–15 calculate and match
the optics with radiation, and 16–19 prepare the beam–beam lenses and save the line. The optional IP
calibration calls are grouped together in a foldable block in cell 8.

| Cell | What it does | What you can inspect |
| --- | --- | --- |
| 1 | Import Xsuite and the preparation helpers. | `xt`, `knobs`, `errors` |
| 2 | Select the lattice, operating mode and study settings. | `MODEL`, `MODE`, `LINE_NAME`, `ERROR_SEED`, `SURVEY_SEED`, `BEAM_BEAM`, `OUTPUT_FILE` |
| 3 | Load `LOCAL_MODEL` if supplied. Otherwise use the lattice for `MODEL` and `MODE`, downloading the JSON if missing. Select the only line or, in a multi-line environment, `LINE_NAME`. | `model_path`, `line`, `env`, `particle_ref` |
| 4 | Select the definition files for the model and mode. | `model_definitions_dir`, `circuits_path`, `magnet_bores_path`, `knobs_path`, `errors_path` |
| 5 | Download and convert the circuit workbook, read the YAML and build the beam's bore map. | `catalogue`, `families`, `circuits`, `regions`, `individually_powered`, `magnet_bore_mapping` |
| 6 | Identify sections and collision IPs from lattice markers. Group magnets by family, circuit, region and error category. | `sections`, `collision_ips`, `magnets_by_family` and its printed table |
| 7 | Switch off radiation and all installed error families. Calculate the nominal 4D optics, report the IP optics and round the full tunes to four decimal places and chromaticities to two. | `tw4d`, `nominal_targets` |
| 8 | Install or reuse the correction knobs from the knob YAML. This cell can run independently of the error recipe. | `tune_knobs` and `chromaticity_knobs` for matching |
| 9 | Install the static errors from the YAML and the optional tunnel survey from a `.coo` file. New error families start switched off. | `sampled_errors`, `field_error_summary`, `survey_file` when requested |
| 10 (optional) | Check the skew trim-coil calibration and connect the induced normal dipole (`b1`) and skew octupole (`a4`) fields to the sextupole coupling knobs. | `sextupole_trim_summary` |
| 11 | Connect the nonlinear ramp to the installed fields and install any custom study trims. Rerun after adding higher-order errors. | `on_nonlinear` |
| 12 | Enable mean radiation, compensate the energy loss and calculate the 6D optics and radiation equilibrium. | `tw6d` |
| 13 | Calculate the initial beam parameters using the tagged operating point, nominal four-IP optics and lattice RF voltages. | `initial_machine_parameters`, including `rf_by_frequency` |
| 14 | Use `horizontal_sideband_target` with the nominal horizontal tune and `tw6d.qs`. Match all four targets, compensate radiation loss and calculate the matched optics. | `targets`, `tw_matched` |
| 15 | Recalculate the machine parameters with the matched four-IP optics and the same operating point. | `matched_beam_parameters` |
| 16 | With collisions enabled, install one zero-strength beam–beam lens at each collision IP from cell 6. | `beam_beam_elements` (list of installed names, empty with collisions off) |
| 17 | Ramp toward full lens strength, updating the bunch sizes until the beta functions settle at all collision IPs. Refine the step if a trial fails. | `beam_beam_beta_evolution`, `beam_beam_dynamic_parameters`, updated `machine_parameters` |
| 18 | Set the installed lens strengths to zero and calculate the final 6D optics, including radiation integrals. | `tw_final` |
| 19 | Save the prepared line as Xsuite JSON and its final machine parameters and run settings as YAML. Set `OUTPUT_FILE = None` to skip both. | `run_parameters`, `lattice_path`, `parameters_path` |

**Restarting from a prepared lattice.** The static YAML installers in cell 9 add contributions on every run. To check or
complete knobs on a saved lattice, run cells 1–4, 8 and 11. Existing
recognized knob connections and settings are retained. To add more errors, point `errors_path` to a
recipe containing the new contributions before rerunning cell 9. Reusing the same group order and
seed repeats the draws. Use a different seed for independent new draws. After installing the new
fields, rerun cell 11. To replace a realization, start again from the nominal line.
On a saved line, cells 7 and 14 switch off the installed error families before measuring the targets and matching.

Starting from the nominal lattice, skip cell 10 for ideal coupling knobs. A prepared lattice keeps any
coil response already installed. To include the configured coil response on a fresh line, run cell 10 after cells 8–9.
It reads `SKEW_TRIM_COIL_INDUCED_ERRORS` from the loaded error recipe and checks the calibration during
installation. An omitted calibration gives an empty list. If a calibration fails, correct the YAML and
rerun the constructor from the nominal input so cell 9 samples and installs the static errors once.
With `on_error_field = 0`, the coupling knob still drives the intended skew-quadrupole field.

**Changing the starting point.** After cell 3, `line.cycle('sf3mr.0')` selects a new tracking origin.
Preparation uses a fixed order around a ring with the recognized markers (starting at `ipa` for
LCC_107.0.3). Cycling the tracking line leaves each physical magnet's seeded draw reproducible. See
[verification](#verification-and-limitations) for a separate 6D optics observation.

### Where to edit the constructor helpers

| Task | Source file | Former modules for notebook imports |
| --- | --- | --- |
| Locate the model definitions, fetch a missing lattice or its operating-point inputs, and save the prepared JSON and YAML | [lattice_io.py](lattice_preparation/lattice_io.py) | `model_files`, `model_source`, `persistence` |
| Read the circuit catalogue, locate magnet bores, group magnets by family and obtain their nominal main fields | [circuits_and_families.py](lattice_preparation/circuits_and_families.py) | `circuits`, `family_mapping`, `convert_catalogue`, `lattice_inspection`, `sections`, nominal-field functions from `field_errors` |
| Match tunes and chromaticities, print nominal optics and matching results, or set tracking integrators | [shared/lattice_tools.py](shared/lattice_tools.py) | `matching`, `optics`, `tracking`, `reporting` |
| Read the RF and operating-point inputs and calculate the machine and beam parameters with the CERN generator | [machine_parameters.py](lattice_preparation/machine_parameters.py) | `optics` and `rf` (cavity reading), `beam_parameters`, `prepare_beam_inputs`, `reporting` |
| Sample and install errors, convert field harmonics, print selection counts and per-beam sign tables | [errors.py](lattice_preparation/errors.py) | `field_errors` (field-error functions), `reporting` |
| Install knobs, check existing strength expressions, and calibrate IP dispersion, coupling and waist knobs | [knobs.py](lattice_preparation/knobs.py) | `knob_connections`, `ip_coupling`, `ip_waist` |
| Install beam-beam lenses and follow the bunch equilibrium during the ramp | [beam_beam.py](lattice_preparation/beam_beam.py) | `beam_beam_equilibrium` |

In an existing notebook, use the module in the middle column with the same function name, for example
`from circuits_and_families import build_sections` when working in `lattice_preparation/`.
Studies run from the project root can use `from shared.lattice_tools import match_tune_chroma`.
The constructor uses the integrators stored in the lattice. To apply the FCCeePerformanceStudies
integrator settings explicitly, import `set_integrators` from the same shared module and call it on the line.

## Model definitions and versioning

```text
model_definitions/LCC_107.0.3/z/
  lattices/fccee_z.json
  circuits/fccee_z_circuits.yaml
  circuits/fccee_z_magnet_bores.yaml
  knobs/fccee_z_knobs.yaml
  errors/fccee_z_errors.yaml
  machine_parameters/fccee_z_machine_parameters_input.yaml
```

For `LCC_107.0.3`, machine-parameter input YAMLs are available for `z` (45.6 GeV per beam),
`w` (80 GeV), `h` (120 GeV) and `t` (182.5 GeV). Each mode uses the folder layout shown above.
The knob and error recipes currently supplied are for `z`.

- Set the lattice tag with `MODEL` and the operating point with `MODE` in cell 2 (**User settings**).
  Cell 3 uses `get_model_path(MODEL, MODE)` for the tagged lattice and downloads it if missing.
  Set `LOCAL_MODEL` to load your own JSON directly. `MODEL` still selects its definitions and operating point.
- Cell 4 calls `create_model_folders(MODEL, MODE)` to create the standard folders.
  `local_definition_path(MODEL, MODE, kind)` gives the YAML filename for a kind such as `'circuits'`,
  `'knobs'` or `'errors'`. When writing a new definition from a notebook, pass that path and
  the dictionary to `write_yaml(path, data)`. It creates the parent folder if needed.
  The knob and error YAMLs come from the current checkout.
  Their filenames stay the same across releases. Each new published revision gets a new Git tag.
  Checking out a toolkit tag restores the pair of definitions published with that release.
  `DEFINITIONS_TAG` defaults to `MODEL` and is reserved for a future remote download.
- Cell 5 calls `get_circuits(MODEL, MODE)` to download the workbook for that series
  and mode on every run. It looks on the catalogue's `main` branch first. If the workbook was
  removed, it downloads the same path at the revision immediately before removal. The 107 Z
  workbook is [LCC_107/FCC_Magnet_Report_z.xlsx](https://github.com/skostogl/fcc-ee-magnet-catalogue/blob/bb5f2d37722ed01bf52ae01757dd80059268a4ca/LCC_107/FCC_Magnet_Report_z.xlsx).
  The workbook for mode `tt` uses the suffix `t`.
  The YAML records the Git reference, workbook path and SHA-256 of the downloaded bytes. When a matching
  catalogue tag is published, use `get_circuits(MODEL, MODE, ref=MODEL)` to select it explicitly.
  To read the existing YAML, run cell 4 and start cell 5 at `catalogue = read_yaml(circuits_path)`.

## Circuits, magnet bores and magnets by family

The circuit YAML provides the original catalogue names and their member elements. The line provides element
types, positions and marker boundaries. Cell 6 combines these **before reading an error recipe**. Each
record in `magnets_by_family[family]` has four keys.

| Key | Meaning |
| --- | --- |
| `circuit` | Original catalogue circuit name |
| `region` | Original catalogue region, including its DS or insertion label |
| `category` | Physical area and magnet type derived from the lattice, e.g. `arc_quadrupole` |
| `elements` | Element names that share the above values within this family |

A circuit spanning two catalogue regions produces two rows for that family. A lattice magnet absent from the
catalogue appears under the family key `None`. An unidentified design multipole order gives `category=None`. Exact element selections allow studies of uncatalogued magnets.

For LCC_107.0.3 the strong-focusing insertion markers are IPA, IPD, IPG and IPJ. Their areas run from IP to
final doublet (`ip_to_fd`), final doublet to crab sextupole (`fd_to_cs`), then crab sextupole to dispersion
suppressor (`cs_to_ds`). The four other insertions are `straight`. The `arc` category includes the
dispersion suppressors through their last dipole. Each area can be combined with `dipole`, `quadrupole`,
`sextupole`, `octupole` or `decapole` when present. The FD search uses names starting with `qd0` or `qf1`
within 20 m of the IP. The CS search uses `scrab` inside the insertion. Inspect a new JSON and its catalogue
before adopting the same boundaries. [Classification code](lattice_preparation/circuits_and_families.py)

## Knobs

A fresh lattice starts with additive trims at **zero** and scale trims and ring group switches at **one**, and IP group switches at **zero**. Cell 8 installs the correction knobs. Cells 9 and 10 install the errors.
Cell 11 connects the nonlinear ramp to the resulting fields. The correction routines choose observation points and fitting targets.
[Installers](lattice_preparation/knobs.py) ·
[Z definitions](model_definitions/LCC_107.0.3/z/knobs/fccee_z_knobs.yaml)

| Installer | Control and physical effect |
| --- | --- |
| `install_nonlinear_switch` | `on_nonlinear` ramps the selected lattice nonlinear strengths. Independent correction trims remain usable. |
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
        - variables: kqf2
```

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

The installers take the corresponding YAML section. The individual matchers and the joint
dispersion–coupling matcher take the full `knob_definitions`. To calibrate just the two
`f1001` components together, use `match_ip_f1001_knobs(line, knob_definitions['IP_F1001'], ip='ipd')`.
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
and its distance downstream from the IP is `alpha_ip * beta_waist`. On the nominal 107 Z lattice,
a horizontal alpha of 0.001 corresponds to about 90 µm downstream and a vertical alpha of 0.001 to 0.8 µm.

Both knobs use QF1A, QF1B, QD0A and QD0B on each side of the selected IP. The four upstream trims set
the two IP alphas and preserve the two minimum beta values. The four downstream trims restore the starting
beta and alpha in both planes at the exit. Each named YAML weight gives the change in integrated normal
strength [m⁻¹] per unit alpha. The individual left and right weights allow closure on asymmetric optics.
[Original four-trim waist scheme, slide 20](https://indico.cern.ch/event/1688956/contributions/7099888/attachments/3281732/5864780/20260526_beam-beam.pdf#page=20)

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

With the nominal 107 Z weights, scans of both signs and both knobs together at each IP gave a peak
relative beta change outside the selected insertion of 2.1 parts per million at `|alpha| = 0.001`
and 208 parts per million at `|alpha| = 0.01`. These figures are for one IP at a time in 4D.

**IP dispersion.** `dy = ∂y/∂δ` and `dpy = ∂py/∂δ`, where δ is the fractional momentum offset.
Each side of the IP has one SDY pair and one SFX pair. Equal and opposite skew strengths on two
magnets separated by approximately 180° in both planes suppress their net first-order coupling.
Their horizontal dispersion lets the skew trims steer off-momentum particles vertically.
Each knob combines four pairs to set its IP coordinate, hold the other IP coordinate fixed and
restore both dispersion coordinates at the downstream exit. [SDY pair construction, slides 28–33](https://indico.cern.ch/event/1688956/contributions/7099888/attachments/3281732/5864780/20260526_beam-beam.pdf#page=30)

| IP | Left SDY (+, −) | Right SDY (+, −) | Left SFX (+, −) | Right SFX (+, −) | Exit |
| --- | --- | --- | --- | --- | --- |
| IPA | `sdy2l.12`, `sdy1l.12` | `sdy1r.0`, `sdy2r.0` | `sfx1l.12`, `sfx2l.12` | `sfx1r.0`, `sfx2r.0` | `bpm_qf13r.0` |
| IPD | `sdy2l.0`, `sdy1l.0` | `sdy1r.4`, `sdy2r.4` | `sfx1l.0`, `sfx2l.0` | `sfx1r.4`, `sfx2r.4` | `bpm_qf13r.1` |
| IPG | `sdy2l.4`, `sdy1l.4` | `sdy1r.8`, `sdy2r.8` | `sfx1l.4`, `sfx2l.4` | `sfx1r.8`, `sfx2r.8` | `bpm_qf13r.2` |
| IPJ | `sdy2l.8`, `sdy1l.8` | `sdy1r.12`, `sdy2r.12` | `sfx1l.8`, `sfx2l.8` | `sfx1r.12`, `sfx2r.12` | `bpm_qf13r.3` |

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

**Optional SDM slope knob (v2).** Call `knobs.install_ip_dpy_knob_v2(line, ip='ipd')` to install
the earlier 107 Z slope weights in Python. At IPD it uses `sdm1l.0`, `sdm1r.2` and the left and
right SDY pairs to close the dispersion at `bpm_qd7r.1`. Its switch is `on_ip_dpy_v2_corr`.
To refit on the study optics, call `knobs.match_ip_dpy_knob_v2(line, ip='ipd')`. Activate it with
`line['on_ip_dpy_v2_corr'] = 1.`. Select one slope switch at a time when comparing the two designs.
Omitting `ip` installs or matches the four listed IPs.

The weights describe the response near the calibration point. With the installed weights on the
nominal 107 Z lattice in 4D, commanding 0.1 mm and −0.1 mrad at IPD changed `dy` outside the
insertion by at most 1.6 nm. At 2 mm and −20 mrad the change reached 105 µm outside and
−6.21 µm at `bpm_qf13r.1`. The largest coupling changes outside were `|Δf1001| = 1.46e-4`
and `|Δf1010| = 1.84e-5`.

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
At IPD the exits are `bpm_qd10m.2` for coupling and `bpm_qf13r.1` for dispersion.

For each of the four commands, the joint fit requests equal positive and negative shifts from the
same reference while holding the other quantities there. It saves a set of weights for each
command. Enable the group for each shift you want to apply, e.g. set
`on_ip_dy_corr` to 1 and `ipd_dy_corr` to the desired change in metres.
Omit `ip` to calibrate all listed IPs.

**Independent IP coupling knobs.** Cell 8 installs four commands per IP. Each command uses different
weights on the same eight skew trims. At IPD the magnets are:

| | Quadrupoles (integrated skew trim divided by length enters `k1s`) | Sextupole (integrated skew trim enters `ksl[1]`) |
| --- | --- | --- |
| Left | `qd0al.0`, `qf17l.0`, `qd18l.0` | `scrabl.0` |
| Right | `qd0ar.1`, `qf17r.1`, `qf19r.1` | `scrabr.4` |

The nominal 107 Z fit used a target of ±1e-4 for each component. QD18L and QF19R keep the largest
integrated trim at about 1.81e-4 m⁻¹. At IPD, using QF19R reduces the peak on the right by 3.8% compared
with QD18R. Independent skew powering and available strengths at these quadrupoles are model assumptions.
Each YAML weight is the integrated skew strength [m⁻¹] per unit command. With the nominal weights
and switches enabled, each command requests a change relative to the starting optics.

Use `match_ip_coupling_knobs` to calibrate the four coupling commands on the study optics.
For each component it varies the eight trims, aiming for equal positive and negative shifts,
while holding the other three components at the IP and all four at the exit at their reference
values. Use an individual matcher to calibrate only the named component.

```python
knobs.match_ip_f1010_real_knob(line, knob_definitions, ip='ipd', method='4d')
reference = line.twiss(method='4d', chrom=False, coupling_edw_teng=True)
line['ipd_f1010_re_corr'] = 1e-4
line['on_ip_f1010_corr'] = 1.
tw = line.twiss(method='4d', chrom=False, coupling_edw_teng=True)
print(tw['f1001', 'ipd'] - reference['f1001', 'ipd'], tw['f1010', 'ipd'] - reference['f1010', 'ipd'])
```

These are linear knobs around the calibration point. On the native 107 Z positron line, each of the
32 signed single-component scans reached its nominal shift within 5e-12.
Check the response over the range used for a study. On the native 4D line, requesting ΔRe(f1010) = 1e-3
at IPD also changed Re(f1001) by −1.50e-5 and left a change of 1.54e-5 in the larger of the two
complex RDTs at the exit. In the same test, matching the eight trims directly at the requested
setpoint gave an IP error below 8e-11 and a maximum RDT change outside the bump below 1.1e-10.
Both RDTs can be large between the trims even when the bump closes.
For a file already prepared with the earlier QD0A/SCRAB connections, install the new layout
on a copy of the lattice from before IP coupling knob installation.

**Choosing the correction mode.** In the tune and chromaticity block of cell 8, `tune_type` sets the mode for
`install_tune_knobs`, and `chromaticity_type` sets the mode for `install_chromaticity_knobs`.
For example, setting the first to `'scale'` and the second to `'additive'` scales the quadrupole
families and adds trims to the sextupole families.
Reinstallation preserves the settings of a matching recipe. The tune or chromaticity installer
raises a conflict if the requested mode differs from the one already connected to that family.
Orbit, optics, coupling and second-order chromaticity use additive trims. The nonlinear master
always multiplies its selected strengths.

**Scope of `on_nonlinear`.** A setting of 1 gives the nominal sextupole and higher
excitations, 0.5 gives half and 0 turns them off. When a family such as `ksf1` directly
sets a sextupole main strength, the installer connects it through
`ksf1_on_nonlinear = ksf1 × on_nonlinear`. The user still sets `ksf1` or its chromaticity
knob. A quadrupole using the same input keeps its original focusing strength.

| Field contribution | Response to the nonlinear ramp |
| --- | --- |
| Live error proportional to a sextupole or higher main field | Follows the main excitation once, including a lower-order error on that magnet. |
| Fixed sextupole or higher error, or a higher-order error proportional to a dipole or quadrupole main field | Receives one direct factor of `on_nonlinear`. |
| Calibrated `b1` and `a4` from a sextupole skew trim | The existing fits use the actual sextupole excitation and trim current. The current keeps its independent setting. |
| Independent octupole correction in a quadrupole | Adds `on_arc_octupole_corr × dko_arc_f × length` at any nonlinear setting. |

The installer treats additive contributions separately. For example, an imported octupole
field `0.04 + 0.1 × k2` becomes `0.04 × on_nonlinear + 0.1 × k2` when `k2` already
follows the ramp. `install_magnet_field_errors` adds the requested strengths and their error controls.
If a fixed higher-order error is added later, it enters at its full error setting. Run
`knobs.install_nonlinear_switch(line, knob_definitions['NONLINEAR'])` again to connect it to
the current ramp. This reuses the sampled errors and the existing knob connections.
The optional coil fit needs the coupling knobs. Its installer creates or reuses the field-error controls. For an older JSON containing
a coil fit frozen before the ramp, rebuild the fit from its original lattice and the corresponding error recipe if the
installer reports that its excitation needs review.

The constructor starts a fresh line at nominal magnet strengths (`on_nonlinear = 1`) with all installed error families off.
In `002_correct.py`, `ERROR_STRENGTHS` gives each family's strength at the end of the ramp. An omitted family stays off.
At ramp fraction 0.5, `set_error_fraction` sets `on_nonlinear` to 0.5 and each family to half its requested strength.
For a field target of 1, an added octupole error in a dipole then has one quarter of its full strength (0.5 × 0.5).

The installers record these connections under `line.metadata['correction_knobs']`. For example,
`['chromaticity']` records the role `family_strength`, its family variables and knob names.
`['second_order_chrom']` records the role `independent_field`, the field `knl[3]`,
and the magnets driven by each knob. Cell 8 registers or reuses the octupole trims first.
The nonlinear installer reads the installed connections directly, including after a JSON reload.
For an imported line with undocumented trims, run their installer with the actual knob names and
targets before applying the ramp. An expression alone cannot identify its intended role.

Cell 8 reads the YAML and calls each ring and IP installer explicitly. Each installer takes its
own YAML section and warns if that section is missing. The tune and chromaticity installers
return the names that cell 14 varies.
Cell 11 connects the nonlinear ramp after the errors exist, then installs any `CUSTOM` trims.
Each installer checks its own inputs. If a call fails, earlier installations stay in place.

For a separate study, the batch installer checks all supplied groups together before connecting
them. It accepts the one-command YAML above or the full recipe.

```python
installed = knobs.install_knobs(line, read_yaml(knobs_path))
```

The result lists the installed correction commands by group, e.g. `installed['tune']`. The nonlinear
ramp determines its fields from the lattice and the installed corrections, so its recipe supplies
only its command name. Cell 14 uses both tune and chromaticity groups.

**Optional study knobs.** Add a `CUSTOM` group using the same structure. For example, a command
with `targets: [{elements: qf2a.0}]` adds a local trim to that magnet's main strength. Cell 11
installs it automatically. For a custom scale, use `knobs.install_knob(line, command, type='scale')`
in Python. The nominal correction workflow leaves custom controls at their study settings.
For a direct additive study knob, installation before the master makes its offset part of the
lattice field. Installing it afterward makes it an independent trim. The custom record maps each
target to its role. A scale multiplies the strength to which it is attached.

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

The [active Z recipe](model_definitions/LCC_107.0.3/z/errors/fccee_z_errors.yaml) gives the magnet selections,
error values and their units. Sampling, multipole conversion, sign conventions and
installation are in [errors.py](lattice_preparation/errors.py). Both installers use
`main_field()` from [circuits_and_families.py](lattice_preparation/circuits_and_families.py).
When reusing a saved trim-coil response, `errors.py` calls `_has_additive_knob()` in
[knobs.py](lattice_preparation/knobs.py) to check its connection.

### Select the magnets, then describe the error

Each error installer creates its own family switch. Magnetic-centre and skew trim-coil errors share the field switch.
The constructor and optics correction use the family names from
[`errors.py`](lattice_preparation/errors.py). Calling `errors.disable_error_families(line)`
sets the installed switches to zero so the nominal optics can be calculated. The installed errors and
their sampled values stay on the line. An alignment-only recipe needs no field reference radius.

`magnet_categories`, `families`, `circuits` and `elements` contribute a **union** of names within one
prescription. An optional `family_pattern` filters the result by catalogue family. A prescription can select
exact elements directly. To select a regex from the interactive constructor, inspect
`errors.select_field_elements(line, r'^qf2a\.\d+$')` and use that list as the sole `elements` selector of its own
prescription. The selector uses elements on the selected line. A slice selects its parent and repeated
placements of the same Xsuite element select it once.

Cell 9 prints one count per static prescription after exclusions. The same counts are available in
`sampled_errors['selection_counts']`. A recognized category can have zero members on a given line.
An unknown category or field setting raises an error before installation. A custom category is valid
when it is supplied by the family mapping or recorded in a previous installation. For example, the
alignment recipe on the downloaded 107 Z line selects four `arc_octupole` elements and zero
`ip_to_fd_octupole` elements.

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
| `MAGNET_MISALIGNMENT_ERRORS` | Individual translations `shift_x`, `shift_y`, `shift_s` [m] and roll `rot_s_rad` [rad]. Overlapping prescriptions add, including an extra displacement on a named magnet. |
| `GIRDER_MISALIGNMENT_ERRORS` | A shared support translation and roll. The source associates neighbouring arc sextupoles with a quadrupole support using the closest centre and a maximum face-to-face gap of 4.5 m. |
| `MAGNETIC_CENTRE_ERRORS` | Equivalent field-centre offsets on quadrupoles, added to the mechanical and girder shifts and controlled with field errors. Adding independent dipole terms for the same displacement would double count it. |
| `BPM_READOUT_ERRORS` | Residual BPM x/y offsets relative to the parent quadrupole centre. BPM roll combines girder roll and its own residual. This implements the assumed post-BBA readout. |
| `ELEMENT_ERROR_OVERRIDES`, `EXCLUDED_ELEMENTS` | Replace selected static parameters for named elements, or exclude named elements from error selection. |

`systematic` gives the deterministic value and `random_sigma` the nonnegative width of a zero-mean Gaussian
**before** truncation. Magnet placement, girder and BPM axes with only `random_sigma` have zero systematic offset.
The Z recipe redraws values outside ±2.5 input sigmas and uses SI units for misalignments. Custom
recipes can supply numeric shift and roll conversion factors in `ALIGNMENT_UNITS`.
On a fresh line, cell 9 creates `on_error_alignment`, `on_error_girder`, `on_error_field` and `on_error_bpm` at zero.
Adding errors later preserves the current switch settings.
Set `line['on_error_field'] = 1.` for a field-only study. The random and systematic controls for
these four families start at one. Set `line['on_error_field_random'] = 0.` to keep only systematic field errors.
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
entrance. The survey roll uses `rot_s_rad_no_frame`, preserving design rolls such as those of the
vertical bends. The 107 Z positron line uses IPA as the survey origin and half its horizontal
crossing angle as the initial direction. For a new geometry, verify the survey origin, direction
and wall-reference coverage. Magnets and BPMs on a shared girder follow one rigid motion,
evaluated at each entrance. Survey shifts and angles add to the existing small local alignment
errors. BPM readout includes the survey motion once, together with its local residual.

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
- Cell 5 builds `magnet_bore_mapping` automatically. The [magnet bore definitions](model_definitions/LCC_107.0.3/z/circuits/fccee_z_magnet_bores.yaml)
  give the beam direction, section boundary markers and bore number per beam and section (1 inner, 2 outer).
  Magnet and marker positions come from the selected lattice JSON. The electrical circuit catalogue supplies no bore numbers.
  Inspect `magnet_bore_mapping['magnets']['mbd.0']` for a magnet's region and bore (the `aperture` key).
  The map also holds `beam_name` and `beam_direction`. With no bore definitions for the selected beam,
  the map is `None` and line-frame errors can still run. Cell 9 uses the map for `aperture_2_clockwise` entries.
  The electron bore assignments are extrapolated pending a native second-line check. No straight/IR magnet symmetry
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

### How the current Z data are interpreted

- The November Z table supplies the arc and DS error budget. The QF and QD main quadrupole widths differ.
  Their systematic `b2` is zero in this prescription. The native lattice alone cannot establish whether the
  magnet-design correction is already included. The shared quadrupole `b3` mean assumes magnet-end
  compensation. Numerical values and units are beside each harmonic in the Z recipe.
- The Z recipe expresses the equivalent quadrupole magnetic centre directly as a shift. In the reference aperture QF
  has horizontal systematic/width −56/62 µm and QD −35/61 µm. Both have vertical 0/23 µm.
  Both QF and QD groups use the aperture-2 clockwise convention. The horizontal shift follows the
  quadrupole `b1` sign and the vertical shift follows the `a1` sign. BPM residual widths are 40/20 µm (x/y) in arcs and DS,
  20/20 µm in straights/IRs and 500 µrad in roll. A future BBA study must define its measurement procedure.
- For arc/DS SF and SD, `skew_gradient_per_ampere = 0.0430` means that 1 A produces a skew-quadrupole
  gradient of 0.0430 T/m. On a powered sextupole, the relative `b1` follows coil current. The relative
  `a4` also depends on the main sextupole strength. Both coefficients are quoted in parts per ten thousand
  of the main sextupole field at the reference radius. The response is bounded at ±3.10 A and at each family's fitted extrema. The
  requested corrector strength itself is unrestricted by this response cap. The Z-V2 `b1` fits use SF blue
  and SD orange. At zero current `b1=0` and the published `a4` fit retains its intercept. Static
  manufacturing `b3` is a separate contribution.
  [Calibration and limits](model_definitions/LCC_107.0.3/z/errors/fccee_z_errors.yaml)
- Four arc/DS octupoles retain the original `arc_other` assumptions pending confirmation, including 100 µm
  translations, 100 µrad roll and a relative main-field width of 2 × 10⁻⁴. These values come from the
  inherited recipe. [Original error recipe](optics_tuning/error_recipe.py)

## RF and initial beam parameters

Cell 12 uses the cavity settings already in the lattice for radiation compensation and the 6D Twiss calculation.
Cells 13 and 15 call `get_machine_parameters()` with the collision points from cell 6.
For every model tag, the function configures the local `MachineAndBeamParametersGenerator` from the
loaded line and its optics. Cell 13 passes `tw6d` and cell 15 passes `tw_matched`. Both cells call
`print_machine_parameters()` to report the beam quantities. A local lattice
JSON uses the same `MODEL` selection. [Machine parameters](lattice_preparation/machine_parameters.py)

`prepare_beam_inputs(MODEL, MODE)` reads the operating point from
`model_definitions/<MODEL>/<MODE>/machine_parameters/fccee_<MODE>_machine_parameters_input.yaml`.
An existing file works offline. If it is missing, the function reads the block of consecutive `mode_dict` declarations
from the tagged ACC-model `generate_parameter_table.py` using GitLab line ranges and saves just the
requested mode in that YAML. For the top-quark lattice, `MODE='t'` selects the ACC-model point `tt`.
The CERN class `MachineAndBeamParametersGenerator` lives in [machine_parameters.py](lattice_preparation/machine_parameters.py).
Both the reference and the ramp call its `sigma_z()` with `beamstrahlung_model = 'nohg_nocw'`,
which calculates the colliding bunch length without hourglass or crab-waist corrections.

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

For an interactive comparison after cell 13, read a fresh copy of the tagged inputs, change one value
in memory and calculate the result with the same optics.

```python
from machine_parameters import prepare_beam_inputs

trial_inputs = prepare_beam_inputs(MODEL, MODE)
trial_inputs['mode_dict'][MODE]['number of bunches'] = 10_000
trial = get_machine_parameters(line, tw6d, MODEL, MODE, BEAM_BEAM, inputs=trial_inputs)
print_machine_parameters(trial)
```

A supplied dictionary goes directly into the calculation. The lattice still supplies the beam energy
and cavity voltages, and the Twiss table supplies the optics.

`MODE` selects the nominal RF frequency and tagged harmonic number in `mode_dict`. The
project uses that harmonic number for the reported RF settings and momentum acceptance.
Cells 13 and 15 follow the RF prescription in the
[LCC_107.0.3 ACC-model parameter-table script](https://gitlab.cern.ch/acc-models/fcc/acc-models-fcc-ee/-/blob/LCC_107.0.3/generate_models/008_generate_parameter_table.py#L78-107).
They sum the signed cavity voltages within 10 MHz of 400 or 800 MHz (strict bounds), counting each passage.
For example, 150 MV at 400 MHz and 60 MV at 800 MHz give the Z generator 210 MV, 400 MHz and harmonic 121200.
This single-voltage approximation omits the relative cavity phases. For the small-amplitude synchrotron
tune with the actual RF settings, use `machine_parameters['qs']` from the 6D lattice Twiss calculation.
`qs_generator` is the analytic parameter-table estimate.
The returned `luminosity` is the shared generator's estimate using the four-IP average optics.

The horizontal and vertical β* inputs are the arithmetic means at IPA, IPD, IPG and IPJ. The
horizontal geometric emittance comes from radiation equilibrium. A cavity specified by harmonic
uses its effective lattice frequency. For 107 Z the nominal frequency is 400 MHz, the tagged
harmonic is 121200 and there are 11,200 bunches per beam. The generator takes the mean lattice
βᵧ* directly, sets the bunch population for 45 MW of synchrotron
radiation per beam, then applies the vertical tune-shift limit. The `nohg_nocw` equilibrium
uses the physical bunch population. The tag's `bs_lengthening` (1.2 at Z) sets
`bunch_length_factor`, which multiplies the solved length once. The generator's separate
`beamstrahlung_factor` multiplies population inside the integrals and stays at 1. In the
saved project dictionary, the existing key `beamstrahlung_factor` holds the **length multiplier**.
The generator and the lenses share the study crossing angle (15 mrad half angle by default).

Inspect `initial_machine_parameters` before matching and `matched_beam_parameters` after cell 15.
`machine_parameters['rf_by_frequency']` groups all cavity occurrences by their effective lattice
frequency in Hz. Each group lists its `names`, summed `voltage` in V and a `selected` flag indicating
whether its voltage contributes to the calculation. Repeated passages count separately. For the 107 Z positron line the single group is
`rf400` at 400.780313 MHz and 150 MV. The selected names and total voltage are in
`rf_cavities` and `rf_voltage`. The generator uses 400 MHz and harmonic 121200 for this line. Both colliding and
synchrotron-radiation-only predictions are available as `bunch_length_BS`, `bunch_length_SR` [m]
and the corresponding fractional energy spreads. The collision setting selects the active pair.
The natural rms energy spread `energy_spread_SR` comes from `sigma_delta_SR()`
(0.03902% for `LCC_107.0.3` Z).
The generator's `generator_damping_time` and the lattice's `longitudinal_damping_time` are
both in turns. The separate beam–beam ramp uses the lattice damping time.

At the **saved 107 Z matched optics with emittances held fixed**, the CERN `nohg_nocw` model
gives 15.84642 mm before the length factor and 19.01571 mm afterwards, with 0.160511% rms
relative energy spread. Calling `get_machine_parameters()` on the prepared matched 107 Z optics
also recalculates the vertical emittance with the tune-shift limit. It gives 19.015714 mm and
0.160512% for the colliding beam.

Cell 14 varies the two installed tune-family knobs and the four installed chromaticity-family knobs
from fccee_xsuite_tuning. Each family can change both planes. On the downloaded Z lattice the
four sextupole families control 1,728 elements, including 64 dispersion-suppressor sextupoles
outside the earlier 1,664-element nominal match. The original 4D optics give Qx = 166.1600,
Qy = 162.2000, dQx = 6.48 and dQy = 7.81. Cell 12 measures Qs with mean radiation and energy-loss
compensation. Cell 14 uses that Qs to place the horizontal tune `SIDEBAND` × Qs above the lower
synchrotron sideband and takes the other three targets directly from the 4D optics.
For the default 107 Z run, Qs = 0.05084001 and `SIDEBAND = 0.2` give a horizontal tune target of 166.162688.
`match_tune_chroma()` adjusts the knobs in place. Cell 14 then compensates the energy loss,
calculates the 6D Twiss and prints the achieved values alongside their targets. It saves the final
knob values for subsequent reference calculations. Cell 15 uses `tw_matched` for the machine parameters.
Earlier prepared lines keep their existing strength expressions.

### Beam–beam lenses

Run cell 16 once on a line without existing beam–beam lenses. It passes `matched_beam_parameters`
and `collision_ips` from cell 6 to the [local installer](lattice_preparation/beam_beam.py).
This file contains `install_beam_beam_elements()` and its helpers, adapted from `FCCeePerformanceStudies`.
Cell 6 sets `BEAM_BEAM['num_IPs'] = len(collision_ips)` for the beam calculations. The reference
machine-parameter calculation currently requires four collision points.
On the single-line model, the installer estimates the opposing beam's optics by reversing the line
with the opposite reference charge. Each lens represents the opposing bunch with 251 equal-charge longitudinal slices and starts
at `scale_strength = 0`. For example, inspect `line['beambeam_ipa'].scale_strength` after installation.

Cell 17 prepares the beam–beam lenses for tracking by finding the converged beta functions at each collision IP.
Any per-IP luminosity estimate belongs in a separate performance study.
The ramp passes the current optics to the same CERN `sigma_z()` used for the reference in
cells 13 and 15. The generator's `crossing_angle` is the full angle in radians, twice the
magnitude of `half_xing_angle`.
The longitudinal formulas in cells 13, 15 and 17 assume horizontal crossing for a nonzero angle.
They report an error if `xing_plane` requests a vertical or tilted crossing.
By default, `BEAM_BEAM_STRENGTHS` starts at 0.3 and increases by 0.1 to 1.0 (full strength).
At each strength the calculation updates the transverse covariance of the opposing bunch at each IP.
The reference uses four-IP mean beta functions. The ramp uses each IP's local beta functions:
the generator sums the damping and excitation contributions for all collisions before solving.
In the present single-line, equal-beam model this yields one equilibrium length shared by
both beams. The generator applies the mode's length factor once to this colliding length.
The SR-only length uses the lattice longitudinal inputs directly.
Before each new Twiss, the opposing bunch length sets the slice centres at all IPs and,
when beamstrahlung is enabled, their beamstrahlung widths. A rejected step restores the last accepted
centres and widths. The ramp starts at the first `Cavity` in the line (`rf400` for Z) and
restores the original starting point afterwards. Its forward 6D Twiss uses ±45 nm test-particle
offsets in `x` and `y` at that cavity. All six one-turn matrix steps use the same 4.5% scale
relative to the Xsuite defaults used in the 107 Z scan.

The convergence criterion is a maximum 1% relative change between successive iterations in both
`betx` and `bety` over all collision IPs, with up to 20 iterations per strength. The
ramp checks the residual of the longitudinal equation at the unscaled length, including when
the CERN solver returns its SR fallback. The tolerated residual is `1e-8` times
`2 * length**2 / damping_time`. Energy spread uses the resulting bunch length, the
synchrotron tune and slip factor from the current ramp Twiss.
If reverse Twiss fails, the current tracked-beam optics supply the opposing bunch sizes and the
function prints which iteration used that approximation.

If a trial gives no usable tracked-beam Twiss, bunch-length equilibrium or converged IP beta functions, cell 17
restores the last successful state and tests halfway between that strength and the failed trial.
After an intermediate success it retries the higher strength from the newly converged optics
and can resume the requested sequence. If the higher strength remains unreachable, the search stops
when the bounds differ by at most 0.001 in strength (0.1 percentage point). Cell 17 leaves the
lenses and beam parameters at the highest converged strength. If no positive step succeeds,
it checks the forward Twiss at zero strength and retains the matched beam parameters.
Invalid ramp settings raise an error.
The convergence table records each accepted strength, IP, plane,
beta function in metres, iteration count and maximum relative change. Both ramp outputs are `None`
when collisions are off. [Ramp and equilibrium calculation](lattice_preparation/beam_beam.py)

On the 107 Z lattice, the matched reference gives an rms bunch length of 19.01571 mm.
With 45 nm transverse steps, cell 17 reached 100% strength with a bunch length of 19.08315 mm
and a relative energy spread of 0.161504%. At full strength it used the tracked-beam optics
for the opposing lenses when the reverse Twiss failed. Cell 18 then calculated the final
optics with all four lenses off.

At the end of the ramp, `compute_beam_beam_tune_shift()` estimates the small-amplitude tune shifts
at full bunch population. It uses the first collision IP's beta functions and Gaussian beam sizes, neglecting hourglass.
The crossing-plane size becomes `hypot(sigma, bunch_length_BS * tan(half_xing_angle))`.
This is the horizontal size for `xing_plane = 0` and the vertical size for `np.pi / 2`.
Both angles are in radians. The standalone tune-shift function supports these two planes modulo π.
The constructor's longitudinal calculation requires horizontal crossing at nonzero angle.
[Zhou et al., Eq. 18](https://doi.org/10.1103/PhysRevAccelBeams.26.071001)

After cell 18, `tw_final` describes the lattice with the collision kicks switched off.
For a run with collisions, `beam_beam_dynamic_parameters['beam_beam_strength']` gives the
strength used for the recorded bunch length and energy spread. The `target_reached` flag in
the same dictionary says whether the ramp reached its final requested strength. When a positive
step succeeds, `beta_star_ips` identifies the first IP reported in the scalar `betastar_x` and
`betastar_y` fields. The bunch-length calculation uses the full `collision_ips` list.
With collisions disabled, the lens list is empty and cell 18 calculates the final optics directly.

### Save and reload

Cell 19 writes `prepared_lattice.json` and `prepared_machine_parameters.yaml` under `prepared_lattices/<MODEL>/<MODE>/`.
To keep a separate study in the same folder, set `OUTPUT_FILE = 'study.json'` in cell 2.
Its parameters will be saved in `prepared_machine_parameters_study.yaml`.
Set `OUTPUT_FILE = None` to skip saving.

In the saved YAML, `input_files.machine_parameters_input` points to the operating-point YAML for
the selected model and mode. `input_files.magnet_bores` is present when cell 5 loaded bore definitions.

The JSON contains the selected line, its knobs and installed errors. The YAML records the selected
input paths, the first installed error seed (if available), the RF cavities, frequency and voltage,
and the beam quantities under `beam_parameters`. New files identify the calculation with
`beamstrahlung_model: nohg_nocw`. After a ramp, `beam_parameters` holds the final bunch sizes and
`matched_beam_parameters` holds the four-IP result from before the ramp, including its luminosity. With collisions off,
`beam_parameters` holds the matched result. The JSON metadata holds the history of additional error installations.
In the YAML, `beam_beam.ramp_strength` records the strength actually reached in cell 17 and used
for the final bunch sizes. In the standard workflow, cell 18 then sets each lens to zero.
Cell 19 reads the lens strengths once when saving the JSON and writes those same values to
`beam_beam.saved_lens_strengths` in the YAML. With collisions disabled from a fresh lattice,
the ramp strength is null and the lens dictionary is empty.

From the repository root, a study can read the prepared line and its final machine parameters.

```python
from pathlib import Path
import xtrack as xt
import yaml

folder = Path('prepared_lattices/LCC_107.0.3/z')
line = xt.load(folder / 'prepared_lattice.json')
with (folder / 'prepared_machine_parameters.yaml').open() as source:
    run_parameters = yaml.safe_load(source)
machine_parameters = run_parameters['beam_parameters']
```

## Correction and performance studies

- The bundled [optics reference JSON](optics_tuning/workflows/fccee_z_lcc.json) and
  [original error recipe](optics_tuning/error_recipe.py) reproduce the source workflow. Its official
  acc-model tag is unknown. Use the model-specific YAML with the official Z lattice.
- In [optics_tuning/workflows](optics_tuning/workflows), `000_install_errors.py` adds legacy errors to the
  bundled reference. `001_install_correction_knobs.py` takes an **already knob-prepared** input, completes
  switch metadata and writes `fccee_z_lcc_correction_knobs.json`. The output of 000 alone lacks those
  controls. `002_correct.py` writes the corrected or partial machine and `003_analyze_after_correction.py`
  runs the momentum scan. Run the handoff from the repository root using
  `python -m optics_tuning.workflows.001_install_correction_knobs --input /path/to/prepared_errors.json`.
  `002_correct.py` switches radiation off on the loaded line for its 4D reference and correction.
  Its default `ERROR_STRENGTHS` ramps the four static YAML families to 1. For a line prepared
  with a tunnel survey, enable the `on_error_survey` entry to include it in the correction ramp.
  Regenerate older inputs containing `on_errors` from the nominal lattice before using the family-based ramp.
  The correction study owns BPM selection, reference optics, response calculation, ramps and convergence.
  Uninstrumented BPM coordinates use zero offsets. Installed BPM errors remain live during ramps.
- [da_ma_6d.py](performance_observables/da_ma_6d.py) evaluates finite-turn transverse and initial-momentum
  survival and optional amplitude detuning. A Touschek lifetime calculation needs additional physics.
  An actual two-line beam–beam configuration needs separate review.

## Verification and limitations

- All 16 combinations of the four error families were checked on the LCC_107.0.3 Z lattice.
  At `qd6m.0` and `bpm_qd6m.0`, the magnet and BPM displacements agreed with the sum of the enabled contributions.
- On the downloaded Z positron line, reloading the cell 19 JSON preserved all 27,828 numeric variable
  values, mean radiation, disabled errors and all four zero-strength lenses. The three tunes,
  both chromaticities, energy loss per turn, radiation integrals I2 and I4 and three equilibrium
  emittances matched cell 18 exactly. The reloaded quadrupole alignment and tune trim responded to their controls.
  The error and knob module merges reproduced the prepared JSON and run-parameter YAML byte for byte.
  Earlier helper moves also reproduced the report text.
  The default constructor preserved the native integrator settings on all 16,012 named elements that expose them.
- In an earlier run with the former ramp solver, updating the slice centres and widths together took the four-IP ramp on the saved LCC_107.0.3 Z
  line to full strength. All 251 slice centres and widths at each IP matched the opposing bunch length
  at every accepted step. With beamstrahlung summed over all four IPs, the full-strength rms bunch length
  was 19.08364 mm (0.24 µm shorter than using IPA for every collision) and the rms energy spread was
  0.161508%. Across 31 equilibrium solves, an independent sum of the four collision contributions gave a
  maximum relative imbalance of 8.6 × 10⁻¹⁶ before the Z length factor was applied.
  The ramp used the tracked-beam fallback when reverse Twiss failed. Cell 18 switched off
  all four lenses and completed the final optics calculation. With centres fixed at installation,
  the earlier run stopped at 83.9844%.
- A fixed-optics check of the former weak-hourglass calculation used equal Z bunches, the nominal population, a 30 mrad full crossing
  angle and no crab waist. At the matched optics (15.085 mm bunch length) and the earlier IPA ramp
  optics with population scaling (17.703 mm), direct integration of the paper's flat-beam field recovered `I_0` for both
  radiation moments. Both beams widen by the same factor, which cancels when averaging the field
  over particle height. For the same inputs, `I_hg/I_0` gave (0.4634, 0.2953) and (−0.1620, −0.5261)
  for orders (2, 3). Integrating the finite-aspect-ratio Gaussian field gave hourglass-on/off ratios of
  (0.9989, 0.9981) and (0.9982, 0.9969). These ratios describe a single collision at fixed bunch length.
  [Collision integral and weak-hourglass expansion](https://arxiv.org/html/2404.09012v1#A2.SS1) ·
  [Gaussian transverse field, Eq. 8](https://doi.org/10.1140/epjp/s13360-021-01485-x)
- The same check on the nominal Z, W, H and top lattices used unrounded four-IP mean beta functions
  from the tagged 6D optics and the corresponding ACC-model colliding bunch lengths. At those fixed
  lengths, `I_hg/I_0` for orders (2, 3) was (0.463, 0.295), (0.393, 0.202), (0.597, 0.470) and
  (0.032, −0.296), respectively. The top excitation moment was also negative at the bunch length used
  inside the equilibrium solver. Direct Gaussian-field integration with equal beams and no crab waist
  gave hourglass-on/off ratios between 0.9978 and 0.9995 across all four modes. A general
  hourglass model remains open.
  [ACC-model driver and tagged lattice inputs](https://gitlab.cern.ch/acc-models/fcc/acc-models-fcc-ee/-/blob/LCC_107.0.3/generate_models/008_generate_parameter_table.py)
- In the earlier PerformanceStudies beam-parameter comparison, cell 17 and PerformanceStudies used the tracked-beam fallback
  for all six updates. Both converged in 2, 1, 1, 1 and 1 iterations. All 40 beta rows
  and the lens covariance and beamstrahlung width arrays agreed. At 70%, the bunch length was
  18.5322 mm and the relative energy spread was 0.00156760.
- In an earlier comparison on LCC_107.0.3 Z, the previous and ACC-model ramp generators gave identical
  beam parameters and lens slice fields at all five strengths from 30% to 70%. At 70% the bunch length was
  17.68168 mm and the relative energy spread was 0.001495976.
- In that 70% ramp study on the downloaded Z line, cell 16 installed lenses at `ipa`, `ipd`, `ipg`
  and `ipj` with collisions enabled and skipped installation with collisions disabled. The saved
  `betastar_y` was 0.80086 mm for the four-IP matched average and 0.54778 mm at `ipa` at 70%
  lens strength. At zero strength, the reported transverse
  tunes changed by at most 2 × 10⁻¹¹. The 6D Twiss value of Qs changed by 9.2 × 10⁻⁸. Replacing the
  lenses with markers restored the original value. An independent comparison of the one-turn matrices
  about the same closed orbit gave |ΔQs| below 3 × 10⁻¹¹ at three finite-difference step sizes.
  Cell 18 reproduced the same zero-strength tunes after the ramp. With collisions disabled, its
  tunes, chromaticities and energy loss per turn matched `tw_matched` exactly.
- On the downloaded Z line, saving with errors enabled, reloading, skipping cell 9 and rerunning
  the knobs and nominal optics cells reproduced the fresh line’s nominal 4D tunes and chromaticities. The full constructor also
  reproduced the matched Z optics and beam parameters recorded above.
- Connecting the ramp in cell 11 after the static and coil-induced fields reproduced the previous
  Z preparation's seeded samples (11,477 magnets, 1,760 calibrated coils). At nonlinear ramp
  settings of 0, 0.5 and 1, both preparations gave the
  same integrated normal and skew strengths from dipole through dodecapole on all 30,081 Xsuite
  table rows. The checked quadrupole shift and independent correction trims also agreed.
  At fixed skew-trim command on `sf1a.0`, the change in integrated octupole field relative to zero command
  also matched the `a4` fit at each ramp setting.
- The readability changes were checked against the previous constructor at three starts on the downloaded
  Z line (`ipa`, `ipg`, `sf3mr.0`). At each start the sampled errors, knob lists, coil responses, tested
  magnet strengths and shifts, 6D optics and initial beam parameters matched their pre-cleanup values.
- On the downloaded Z model, the family mapping contains 1,072 rows covering 16,011 element names.
  Merging the circuit and family helpers reproduced every row and its printed table exactly.
  Previous error checks covered 11,477 classified magnets, 2,254 girders and 2,639 BPMs.
  Independent calculations checked 144 field increments and the SF/SD response at −10, −1, 0, +1 and +10 A.
  The model also contains 4,534 zero-strength generic multipoles with undetermined main order. Category
  selections omit these. These counts apply to this model and recipe.
- In a controlled 6D check on the bare model, energy loss was compensated once at IPA. After cycling IPA →
  IPG → IPA, the tunes were stable in practice and vertical chromaticity was 7.805998 → 7.811968 → 7.805998.
  The numerical origin is unresolved. Compare 6D chromaticity at the same observation point when assessing
  preparation changes.
- YAML duplicate harmonic keys retain the last value. Use a list under one harmonic or separate
  contributions to add terms.
- Already sliced sextupoles need a reviewed coupling-parent treatment. A magnetic-centre recipe
  outside arc quadrupoles currently uses the arc harmonic controls. Shared elements or variables
  in a two-line Xsuite environment need an explicit
  isolation policy before preparing both beams independently.
- The catalogue and native geometry disagree on DS/insertion labels for `mbd.1680` and `mbd.2520`. Original
  catalogue region labels remain visible. The JSON marker positions determine which region supplies the magnet bore. Maintain the
  distinction pending correction of the source catalogue.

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
2. Review girder/BPM and beam-based alignment assumptions, future ground-motion inputs, other modes and
   two-beam isolation as their studies require. Electrical circuit wiring, remote tagged definitions,
   nonlinear tuning, injection and booster studies each need an agreed scope.
3. IP dispersion and slope use SDY/SFX pairs at all four collision IPs. The fit targets independent
   IP values and both original dispersion values at the exit. For large commands, check the full ring.
   The horizontal and vertical waist knobs use independently powered QF1A/B and QD0A/B sections in the same four insertions.
   The earlier four-trim QD0A/SCRAB bump closed `f1001` and gave `Δf1010 ≈ −Δf1001` at IPA.
   The eight-trim layout described above controls both RDTs independently. Confirm the available skew
   windings, independent powering and integrated strength limits at the selected quadrupoles before
   using the knobs on hardware.
4. Compare the common `nohg_nocw` equilibrium and the mode-dependent length factors with
   tracking. A future hourglass treatment should be validated for each operating mode.

## Working rules

- Calibrate IP knobs with bipolar shifts around the chosen working optics. Save the weights and reset the calibrated commands to zero. Preserve the shared switch when a sibling command is in use.
  When using existing knobs to match the optics, keep the fitted settings applied. Cell 14 does this for tune and chromaticity.
- For the remaining constructor steps, follow `FCCeePerformanceStudies/studies/construct_lattice.py`
  in order. Bring any difference in physics or magnet selection to the user before implementing it.
- Keep study-specific helper functions in this project. Use the upstream repositories as references
  when adapting and checking their implementations.
- Keep the numbered interactive workflow and ordinary imports. Show a strength formula and its controls
  together. Prefer a few explicit lines when they make the physics easier to follow. Use exact function
  names, filenames and units when explaining a change. Start each helper with a short Python docstring
  stating its purpose and, where useful, its units, return value or effect on the line.
- For new physics, source adaptations or a conflict with an original function, explain the original behavior
  and proposed change and obtain the user's approval. Preserve formulas, defaults, correlations and
  correction order. Continue an already approved batch without repeating the request.
- Inspect the native JSON and actual definitions before making claims about the machine. Check DS limits
  against the last dipole. Use the latest agreed table and identify the source and applicability of any
  supplement.
- Preserve the sibling source repositories and the documented future constructor interfaces. Record durable
  approved changes here. Keep input instructions and source citations in short comments in the active
  knob and error YAML files. A future project-specific skill can point here. Installing Xsuite skills was deferred.
- Commits, pushes, public tags, companion-repository creation and upstream requests require explicit
  authorization.
