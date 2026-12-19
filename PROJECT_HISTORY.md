# Decision and source record

Use the [project guide](PROJECT_CONTEXT.md) for the settings in the current constructor.
This record explains the decisions behind them and preserves the measurements made with
earlier settings. The magnet layouts, matching targets and bunch-length factors differ
between studies.

| Question | Record |
| --- | --- |
| What changed and why? | [Decisions](#decisions-that-explain-the-current-design) · [Z and T rebuild](#z-and-t-rebuild) |
| Which files and data were used? | [Software revisions and hashes](#inspected-software-and-data) · [Magnet inputs](#magnet-and-tuning-inputs) |
| How were the IP knobs checked? | [Dispersion](#dispersion-and-slope) · [Waists](#waist-calibrations) · [Coupling](#coupling-calibrations) |
| How did the input data and matching targets change? | [Magnet catalogues](#magnet-catalogues) · [Radiation and matching](#radiation-and-matching) |
| Why does the ramp use these settings? | [Ramp sequence](#ramp-sequence) · [Earlier tracking](#earlier-tracking) · [Earlier convergence tests](#earlier-convergence-tests) |

## Decisions that explain the current design

| Stage | Decision and reason |
| --- | --- |
| Project start | Use the `fccee_xsuite_tuning` skeleton and keep its bundled optics reference runnable. Develop on the personal [GitHub fork](https://github.com/kskoufar/FCCeeOpticsAndDynamicsTuning) for reviewed upstream contributions. Compare selected `FCCeePerformanceStudies` functions individually before adapting them. |
| Constructor and model definitions | Prepare the official lattice, circuit membership, errors and knobs centrally for reuse by studies. Keep numerical prescriptions in editable, model-tag/mode-specific YAML. Keep BPM selection and measurement noise with the tuning strategy. |
| 18–19 Nov 2026 | Adopt the separate CERN beam-parameter generator for the initial Z sequence. Build magnet categories from the lattice and catalogue independently of the error recipe. Preserve the catalogue's original names while grouping magnets by physical area and multipole type. |
| 19–22 Nov 2026 | Introduce additive contributions, separate random/systematic controls, clean main-field references and explicit aperture/beam conventions. Use JSON geometry to assign ARC/DS apertures. Introduce a bounded current-driven SF/SD trim response and retain the original four DS octupole tolerances pending confirmation. |
| 23 Nov 2026 | Use one YAML block per knob group. Tune and chromaticity matching varies the two tune-family and four chromaticity-family controls from fccee_xsuite_tuning, then records their matched settings for future correction resets. |
| 25 Nov 2026 | Use the tagged ACC-model generator in both the beam-parameter calculations and the PerformanceStudies beam–beam ramp. The ramp uses its Lorentz factor and collision integrals. |
| 2 Dec 2026 | Use stable knob and error YAML filenames within each model and mode. Release tags identify published revisions of the local definitions. |
| 4 Dec 2026 | Keep the CERN `MachineAndBeamParametersGenerator` in `machine_parameters.py`. The reference and ramp share its `nohg_nocw` calculation of `sigma_z()`. The lattice tag supplies each mode's operating point. |
| 6 Dec 2026 | Use `switch` for the shared ring or individual IP multiplier, `knob_name` for the adjustable command and `knob_weights` for IP calibration weights. Keep the family names in the tune and chromaticity commands. |
| 6 Dec 2026 | Standardize all knob definitions on a group switch, named commands and targets with optional signed calibration weights. Use one installation entry point for a single command or the complete recipe. The IP switches now operate at group level across IPs. |
| 6 Dec 2026 | Use four knob selectors. Keep family strength changes separate from trims on the magnets powered by that family. Use `elements` for exact names, ring prefixes and signed IP pairs. |
| 15 Dec 2026 | Retired `on_nonlinear`. The optics correction ramps the selected error families while the lattice retains its nominal magnet excitations. |
| 15 Dec 2026 | The active constructor and its examples use the 108.4 geometry, circuits and calibrations. The preceding definitions and constructor are available in the [LCC_107.0.3 release](https://github.com/kskoufar/FCCeeOpticsAndDynamicsTuning/tree/LCC_107.0.3). |
| Arc and DS alignment | The quadrupole defines the common position. A sextupole adds a residual relative to that quadrupole. A separate girder draw would count the common placement twice. See the [uncertainty budgets](PROJECT_CONTEXT.md#arc-and-ds-alignment). |
| Longitudinal equilibrium | Set `bs_lengthening = 1.0` at Z and T to use the unscaled `nohg_nocw` solution. Use the same fraction of the opposing population for the kick and the longitudinal integrals at each step. |
| Ramp at Z | Start the paired ramp at 50% to avoid a failed direct attempt at full strength. Both sequences gave the same final result in the [comparison](#ramp-sequence). |
| 19 Dec 2026 | Standardised project names and saved parameter keys on lowercase with underscores. Shared paths and package imports let the constructor and studies use the same modules. Original catalogue and lattice identifiers retain their spelling. |

## Z and T rebuild

On 19 December 2026 the constructor ran all 18 cells from the native `LCC_108.4.0` geometry
and mode strengths, once per mode with `beam_selection = 'both'`. Cell 5 read the local
catalogues. Converting all four source workbooks separately reproduced the catalogues used.
The run used `error_seed = 12345`, no tunnel survey, `sideband = 0.2` and `bs_lengthening = 1.0`.
The environment included Xsuite 0.71.1, Xtrack 0.121.1 and Xfields 0.28.2.

Both ramps reached 100% and passed the 20 additional updates. Cell 17 switched off the four
251-slice lenses per line. Reloading each line in a fresh process reproduced the final 6D
tunes, synchrotron tune, chromaticities, IP beta functions and IP dispersions exactly.
The largest absolute deviations from the matching targets were 2.49 × 10⁻⁹ in tune and
7.09 × 10⁻⁶ in chromaticity. The [cell 16 results](PROJECT_CONTEXT.md#collision-results)
describe the beams with the lenses on.

Compared with the local files from before the import cleanup, the four parsed lattice JSONs
and parameter YAMLs agreed. Only the lattice file checksums changed in the two HTML reports.
These checks cover preparation and reload. The [injection study](PROJECT_CONTEXT.md#off-momentum-injection)
has a separate septum clearance check.

## Inspected software and data

| Input | Inspected revision or identifier |
| --- | --- |
| [fccee_xsuite_tuning](https://github.com/xsuite/fccee_xsuite_tuning/tree/4a86f2c0cb89c23d1173a34aa1a89a6850b9f459) | `4a86f2c0cb89c23d1173a34aa1a89a6850b9f459` |
| [FCC-ee ACC-model](https://gitlab.cern.ch/acc-models/fcc/acc-models-fcc-ee/-/tree/LCC_108.4.0) | `LCC_108.4.0` geometry and Z/T strengths. |
| [Magnet catalogue](https://github.com/skostogl/fcc-ee-magnet-catalogue/tree/31e835852811d62b953bb862dbb01f2de7f25fb0/LCC_108) | Verified all four Z and T workbooks at `31e83585`. Each YAML records the source branch, workbook path and SHA-256. The [earlier reports](https://github.com/skostogl/fcc-ee-magnet-catalogue/tree/cb2f70c3011df1abd1f4d3444ce620b5766c7c12/LCC_108) grouped the SSXT sextupoles into shared circuits. |
| [CERN beam generator used locally](https://gitlab.cern.ch/acc-models/fcc/fcc-ee-beam-beam/-/blob/51aefebad1c65326f9194d10f7a66f541193be75/fcceebeambeam/MachineAndBeamParametersGenerator.py) | Commit `51aefebad1c65326f9194d10f7a66f541193be75`. File SHA-256 `750ad11d72a02c0c06812332b40a3edf27c1f8652bd6d370956d73250a198167`. The preceding revision reviewed was `3237069a046e2489a072c03505e4ae25419d39ba`. |
| `FCCeePerformanceStudies` | Local checkout at `f10928e552411b316c0b2bfde6b4ed748fe775f7` contained existing edits. The file hashes below identify what was actually reviewed. |

<details>
<summary>SHA-256 of the inspected FCCeePerformanceStudies files</summary>

| PerformanceStudies source file | SHA-256 of inspected content |
| --- | --- |
| studies/construct_lattice.py | 567a78214c08b5a33c765c6b347592ddff8329bcef2aa2d78fdb8c914a435305 |
| src/fccee_performance_studies/configuration.py | 660ad0f24e160a6f6bdf0eca5f72d2a4927ee3f0975a37d845364d02531fa13f |
| src/fccee_performance_studies/lattice.py | f3c5bfe22b57d405f587a0d07aa782ac77e09be015e8550ef61598a4063547d3 |
| src/fccee_performance_studies/rf.py | 3f43cff9b3e8d4cf9588fa5df82181510942c3125d705ec57e9411c8b9aa8cd6 |
| src/fccee_performance_studies/beam_beam.py | 7d32e2a4b5afa6417b3c31ac2ef834122d18db826db15fbdb03d9fd257bbf994 |
| src/fccee_performance_studies/machine_and_beam_parameters_generator.py | 50ef05c577f8c27d2bb4cdee57f9276b592e774c85b0de6cb8177c0dd62b9ee5 |
| src/fccee_performance_studies/errors_and_correction.py | 955d6871782c0b511ed6e4eaa9624e20b258cd3a3cee30ecfc95e8c83e9e2bc8 |
| src/fccee_performance_studies/injection.py | 160d3653bd3caa3b3b42ceb12698c690753e3993b436080fec42130f264396f7 |
| src/fccee_performance_studies/particles.py | d76e4e985069a92379d0a203a031bfa61b285fb6d89f8379e1166c4f6ff5b60c |

The [injection study](injection_tuning/000_injection.py) uses the Z inputs and helpers above.
Its setup follows two files from the separate `FCCee_injection/FCCeePerformanceStudies`
checkout at `17e7b5c`. The interactive script was local to that checkout.

| Injection reference | SHA-256 of inspected content |
| --- | --- |
| studies/construct_lattice.py, section 10 | f79a6b2dc31e475eec4719ca2801d5618d043e5e497c3581d699f0d17ef7ed57 |
| run_interactive.py, sections 4–5 | 6c16a4cd404f4dcc8511cb184422b2cfd1cd215ef7f67b09e09b5446e02adc5b |

</details>

The common field installer reuses the PerformanceStudies harmonic parser and length convention. Design-order
selection, reference policy, sampling and incremental installation are project adaptations. An earlier
comparison fed identical draws to both implementations to isolate normalization. It checked 660
configurations and 2,640 random/systematic control states. Equal seeds in the two different
truncated-Gaussian samplers need not produce equal draws.

## Magnet and tuning inputs

- The December quadrupole and sextupole manufacturing tables at 10 mm supply the arc QF/QD and SF/SD field budgets. The quadrupole entries use the row for the requested operating point. Each mode's error YAML records the adopted values.
- The November Z field and BPM budget is in slides 2–3. Slides 22–23 and Supasin Sukara's *Skew Quad
  Perturbations* (29 June 2026, pp. 1–2, Z-V2) supply the skew-trim calibration and responses. The SF/SD
  curve assignment and use of bounded fits were agreed for this implementation.
  [6 November tuning presentation](https://indico.cern.ch/event/1748094/contributions/7347488/attachments/3376666/6062233/LCC_tuning06112026.pdf)
- Dipole and quadrupole aperture parities and the outer-aperture convention come from the magnet-design
  slides and meeting minutes.
  [August magnet presentation, slides 9–10](https://indico.cern.ch/event/1721388/contributions/7241892/attachments/3332620/5970546/260826_tuning.pdf)
  · [Meeting record](https://indico.cern.ch/event/1721388/note/)
- Additional magnet and simulation assumptions are identified beside the affected error entries.
  [Trim-coil study](https://indico.cern.ch/event/1675106/contributions/7041744/attachments/3257991/5816071/Trim%20Coils%20in%20QDD_SF_SD_1st%20Results.pdf)
  ·
  [July tuning presentation](https://indico.cern.ch/event/1704042/contributions/7166876/attachments/3307462/5918024/LCC_tuning02072026.pdf)
  · [Inherited optics recipe](optics_tuning/error_recipe.py)

## Calibration and validation records

Expand a measurement to see its settings, units, numerical results and limitations.
The [knob guide](PROJECT_CONTEXT.md#knobs) describes how to apply the installed weights.

### Dispersion and slope

The four signed SDY/SFX pairs target vertical dispersion and slope at the IP and at the
downstream BPM. The full-ring tests also measured coupling outside the insertion.

<details>
<summary>Individual and combined shifts on the Z and T lines</summary>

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
first with `ip_dy` off and then with a +20 µm `dy` shift at the same IP. Across the 64 settings
on the four lines, the largest IP errors were 8.7 × 10⁻¹⁴ m in `dy` and 3.2 × 10⁻¹¹ in
`dpy`. The downstream residuals stayed below 6.3 × 10⁻¹² m and 3.2 × 10⁻¹³ respectively.
The nominal 4D check also tested ±1 × 10⁻⁴ with the same two `dy` settings. Across both
slope amplitudes, the largest change in `dy` outside the QF13 boundaries was 0.121 nm at Z
and 0.267 nm at T. With the slope knob alone, the largest exterior |Δf1001| was
3.79 × 10⁻⁷ at Z and 1.00 × 10⁻⁶ at T. Recalibrating the IPD slope on each line with
`ipd_dy_corr = 20e-6` active preserved that dispersion shift and the other IP weights.

</details>

### Waist calibrations

The linear horizontal fit left a measurable vertical response at T. The common part of the
two endpoint trims led to the quadratic horizontal term in the [current waist knobs](PROJECT_CONTEXT.md#ip-waists).
The vertical command remains linear.

<details>
<summary>Linear fit and the T electron IPG comparison</summary>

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

</details>

<details>
<summary>Common trim in the T electron IPG fits</summary>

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

</details>

<details>
<summary>Quadratic horizontal weights at all IPs and the combined waist tests</summary>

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

</details>

### Coupling calibrations

The [installed layout](PROJECT_CONTEXT.md#ip-coupling) uses QF19L and QD16L on the left.
The last comparison uses the previous left-hand hosts. The tables record the response to
each command, the residuals outside the insertion and the effect of applying two commands together.

<details>
<summary>QF19L and QD16L · real and imaginary f1001</summary>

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

</details>

<details>
<summary>QF19L and QD16L · real and imaginary f1010</summary>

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

</details>

<details>
<summary>Pairs of commands, downstream dispersion and the IPG trial</summary>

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

</details>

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

### Magnet catalogues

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

### Radiation and matching

These comparisons use the measurement points and targets specified in each test.
See the [current matching procedure](PROJECT_CONTEXT.md#tune-and-chromaticity-matching)
for how cell 13 calculates its targets from each beam.

<details>
<summary>Cell 11 · native and prepared optics after removing on_nonlinear</summary>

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

</details>

<details>
<summary>Cell 13 · comparison of the two sideband settings using 6D targets</summary>

**LCC_108.4.0 matching targets after tapering**

| Line | Qx target, `sideband = None` | Qx target, `sideband = 0.2` | Qy target | dQx target | dQy target |
|---|---:|---:|---:|---:|---:|
| Z positron | 170.1669 | 170.1332843 | 138.2001 | 4.06 | 5.10 |
| Z electron | 170.1699 | 170.1332815 | 138.2001 | 4.06 | 5.09 |
| T positron | 338.2103 | 338.1708283 | 147.2417 | 2.53 | 6.75 |
| T electron | 338.2103 | 338.1708249 | 147.2417 | 2.58 | 6.93 |

All four lines met the tune (10⁻⁶) and chromaticity (0.01) tolerances with both settings.
With `sideband = 0.2`, the largest absolute differences after compensation were
1.35 × 10⁻⁸ in tune and 4.24 × 10⁻⁶ in chromaticity. With `sideband = None`, they were
2.13 × 10⁻¹⁰ and 0.00457. These checks ran cells 8, 11 and 13 on the native lines.

</details>

<details>
<summary>Earlier 4D targets · sextupole and octupole studies</summary>

The numerical studies below used the earlier 4D matching targets. Rerun them with the
tapered 6D targets before using their results as reference values for the current constructor.

**Four-target sextupole study on 108.4.** Starting from the earlier cell 13 working point
with `sideband = 0.2`, a study varied the four existing SF1, SF2, SD1 and SD2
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

</details>

<details>
<summary>Cell 14 · earlier 4D targets and tagged length factors</summary>

**Earlier cell 14 check on LCC_108.4.0 with 4D targets and factors of 1.20 at Z and 1.18 at T.**
With `sideband = 0.2`, the matched 6D optics give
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
emittance with `sideband = 0.2`. With `sideband = None`, the largest increases were 0.00056%
in both T positron emittances. In all eight cases, cell 14 preserved the cell 12 results, RF settings
and fitted trims. A fresh 6D Twiss confirmed the horizontal emittance and the four-IP mean β* for
each beam. A second solver reproduced the colliding bunch length using the same `nohg_nocw`
equilibrium and applying the tagged length factor once.

</details>

### Ramp sequence

With both Z beams the constructor now requests 50% and then 100%. The
[current ramp](PROJECT_CONTEXT.md#ramp-settings-and-convergence) uses the same opposing
population fraction in the lenses and the longitudinal solver.

The previous Z default tried 100% immediately. The seventh Twiss call failed on the
positron line (`Invalid n2`) and the ramp retried at 50%. Starting at 50% on the same
cell 15 lines avoided those seven calls. The full 32-row `beta_history` and both final
bunch lengths matched exactly. Cell 16 took 103.9 s compared with 111.1 s in this check.

### Earlier tracking

These checks used the original length factors. The reference files now use 1.0 for both modes.

<details>
<summary>Step size and 500-turn tracking with the original factors</summary>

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

</details>

### Earlier convergence tests

Here the longitudinal solver used full population even at partial lens strength. The
70% Z and 55% T results belong to that calculation. The
[current reference runs](PROJECT_CONTEXT.md#collision-results) reached 100% at both energies.

<details>
<summary>Earlier 108.4 checks with full population in the bunch-length calculation at every step</summary>

**Earlier cell 16 on the native 108.4 Z and T lines.** With both beams, `sideband = 0.2`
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
`sideband = 0.2` and the 45 nm Twiss step, cell 16 took 5 min 39 s on the development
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

**Earlier single-update results.** These 108.4 scans used `sideband = 0.2` and a 1% beta convergence criterion. All six Twiss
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

<details>
<summary>Cell 17 · switching the lenses off after the earlier ramps</summary>

In the earlier full-population longitudinal tests, cell 17 switched off all four lenses per beam after the 70% Z and 55% T ramps.
The final 6D tunes and chromaticities matched their pre-ramp values measured with the lenses
installed at zero strength. The closed orbit, βx and βy also matched at every original lattice row.
Across both beams and the four IPs, βy returned from 0.5414–0.5527 to 0.7997–0.8008 mm at Z,
and from 0.6908–2.9034 to 1.6032–1.6209 mm at T. The lens slice data, colliding bunch lengths
and energy spreads kept their cell 16 values. The collision-on IP betas remain available in
`beta_history` at the retained strength.

</details>
