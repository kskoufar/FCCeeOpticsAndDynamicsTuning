# Decision and source record

[PROJECT_CONTEXT.md](PROJECT_CONTEXT.md) describes current behavior, examples, limitations and open
decisions. This record identifies the source material behind that behavior.

## Decisions that explain the current design

| Stage | Decision and reason |
| --- | --- |
| Project start | Use the `fccee_xsuite_tuning` skeleton and keep its bundled optics reference runnable. Develop on the personal [GitHub fork](https://github.com/kskoufar/FCCeeOpticsAndDynamicsTuning) for reviewed upstream contributions. Compare selected `FCCeePerformanceStudies` functions individually before adapting them. |
| Constructor and model definitions | Prepare the official lattice, circuit membership, errors and knobs centrally for reuse by studies. Keep numerical prescriptions in editable, model-tag/mode-specific YAML. Put error installation before the nonlinear ramp to include relevant higher-order dipole fields. Keep BPM selection and measurement noise with the tuning strategy. |
| 18–19 Nov 2026 | Adopt the separate CERN beam-parameter generator for the initial Z sequence. Build magnet categories from the lattice and catalogue independently of the error recipe. Preserve the catalogue's original names while grouping magnets by physical area and multipole type. |
| 19–22 Nov 2026 | Introduce additive contributions, separate random/systematic controls, clean main-field references and explicit aperture/beam conventions. Use JSON geometry to assign ARC/DS apertures. Introduce a bounded current-driven SF/SD trim response and retain the original four DS octupole tolerances pending confirmation. |
| 22 Nov 2026 | Consolidate the reviewed, unpublished development error recipe formerly called d8 as `fccee_z_errors_d1.yaml`. Earlier d-number references describe intermediate development states. Published companion definitions remain future work. |
| 23 Nov 2026 | Use one YAML block per knob group. Tune and chromaticity matching varies the two tune-family and four chromaticity-family controls from fccee_xsuite_tuning, then records their matched settings for future correction resets. |
| 25 Nov 2026 | Use the tagged ACC-model generator in both the beam-parameter calculations and the PerformanceStudies beam–beam ramp. The ramp uses its Lorentz factor and collision integrals. |
| 2 Dec 2026 | Use stable knob and error YAML filenames within each model and mode. Release tags identify published revisions of the local definitions. |
| 4 Dec 2026 | Keep the CERN `MachineAndBeamParametersGenerator` in `machine_parameters.py`. The reference and ramp share its `nohg_nocw` calculation of `sigma_z()`. The lattice tag supplies each mode's operating point. The 107 Z ramp reached full strength with 45 nm forward Twiss position steps at the first RF cavity. |
| 6 Dec 2026 | Use `switch` for the shared ring or individual IP multiplier, `knob_name` for the adjustable command and `knob_weights` for IP calibration weights. Keep the family names in the tune and chromaticity commands. |
| 6 Dec 2026 | Standardize all knob definitions on a group switch, named commands and targets with optional signed calibration weights. Use one installation entry point for a single command or the complete recipe. The IP switches now operate at group level across IPs. |
| 6 Dec 2026 | Use four knob selectors. Keep family strength changes separate from trims on the magnets powered by that family. Use `elements` for exact names, ring prefixes and signed IP pairs. |

## Inspected software and data

| Input | Inspected revision or identifier |
| --- | --- |
| [fccee_xsuite_tuning](https://github.com/xsuite/fccee_xsuite_tuning/tree/4a86f2c0cb89c23d1173a34aa1a89a6850b9f459) | `4a86f2c0cb89c23d1173a34aa1a89a6850b9f459` |
| [FCC-ee acc-model](https://gitlab.cern.ch/acc-models/fcc/acc-models-fcc-ee/-/tree/LCC_107.0.3) | `LCC_107.0.3`, originally inspected at `400d09ab057ebadbb6963397dc6832e7d2881ef2` |
| [Magnet catalogue](https://github.com/skostogl/fcc-ee-magnet-catalogue/tree/a3929cdd617da2e60a216f7673e51967c17acd6b) | `LCC_107/FCC_Magnet_Report_z.xlsx` at `a3929cdd617da2e60a216f7673e51967c17acd6b`. Workbook SHA-256 `9a7c838cf066ef2e3fb5c7e934a11c1a74e39f2c7cb29c6958f5709c83a6fe11`. |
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

</details>

Before the migration, the tagged ACC-model weak-hourglass calculation gave a matched
107 Z bunch length of 15.08465 mm. At the same saved optics and fixed emittances, an
independent solution of the no-hourglass equation gave 19.01571 mm after the Z factor
of 1.2. CERN commit `51aefeba` reproduces this value after correcting the power of the
longitudinal beta in the excitation coefficient. [Equilibrium equations (9)–(11)](https://arxiv.org/html/2404.09012v1#S2.SS1)

The common field installer reuses the PerformanceStudies harmonic parser and length convention. Design-order
selection, reference policy, sampling and incremental installation are project adaptations. An earlier
comparison fed identical draws to both implementations to isolate normalization. It checked 660
configurations and 2,640 random/systematic control states. Equal seeds in the two different
truncated-Gaussian samplers need not produce equal draws.

## Magnet and tuning inputs

- The adopted Z field and BPM budget is in slides 2–3. Slides 22–23 and Supasin Sukara's *Skew Quad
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
