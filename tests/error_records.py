"""Build test magnet mappings and compare sampled errors with the original recipe."""

from collections import Counter
from copy import deepcopy

from lattice_preparation.circuits_and_families import build_sections, group_magnets_by_family
from lattice_preparation.errors import expanded_alignment, expanded_field_errors
from shared.paths import read_yaml


def mapping_for(line, model_input, **catalogue_changes):
    """Group a test line using its catalogue and any replacement catalogue entries."""
    path = model_input.parent.parent / 'circuits'
    catalogue = read_yaml(path / 'fccee_z_circuits_beam_1.yaml')
    catalogue.update(catalogue_changes)
    sections = build_sections(line)
    return group_magnets_by_family(line, catalogue, sections)


def named_entry(entries, name):
    """Find a labelled test fixture entry; runtime sampling never uses its name."""
    return next(entry for entry in entries if entry.get('name') == name)


original_categories = {
    'arc_quadrupole': 'arc_quad', 'arc_sextupole': 'arc_sext',
    'arc_octupole': 'arc_other', 'arc_decapole': 'arc_other',
    'ip_to_fd_dipole': 'straight_dipole',
    'ip_to_fd_quadrupole': 'ip_to_fd', 'ip_to_fd_octupole': 'ip_to_fd',
    'ip_to_fd_sextupole': 'ip_to_fd', 'ip_to_fd_decapole': 'ip_to_fd',
    'fd_to_cs_dipole': 'straight_dipole',
    'fd_to_cs_quadrupole': 'fd_to_cs', 'fd_to_cs_sextupole': 'fd_to_cs',
    'fd_to_cs_octupole': 'fd_to_cs', 'fd_to_cs_decapole': 'fd_to_cs',
    'cs_to_ds_dipole': 'straight_dipole',
    'cs_to_ds_quadrupole': 'straight_other', 'cs_to_ds_sextupole': 'straight_other',
    'cs_to_ds_octupole': 'straight_other', 'cs_to_ds_decapole': 'straight_other',
    'straight_quadrupole': 'straight_other', 'straight_sextupole': 'straight_other',
    'straight_octupole': 'straight_other', 'straight_decapole': 'straight_other',
}


def original_error_name(name):
    """Translate renamed controls only when comparing with the original recipe."""
    for native, original in [('shift_x', 'dx'), ('shift_y', 'dy'),
                             ('shift_s', 'ds'), ('rot_s_rad', 'roll')]:
        name = name.replace('_' + native, '_' + original)
    for category, original in original_categories.items():
        prefix = f'on_error_{category}_'
        if name.startswith(prefix):
            return f'on_error_{original}_' + name[len(prefix):]
    return name


def original_error_definitions():
    """Build source-comparison test inputs without retaining obsolete YAML files."""
    from optics_tuning import error_recipe as source

    def offsets(sigmas):
        return {source.axes[axis]: dict(systematic=0., random_sigma=value)
                for axis, value in sigmas.items() if axis in source.axes}

    def field(name, categories, harmonics, **selection):
        return dict(name=name, magnet_categories=categories,
                    harmonics=deepcopy(harmonics), **selection)

    categories = ('arc_dipole', 'arc_quadrupole', 'arc_sextupole', 'arc_octupole',
                  'ip_to_fd_quadrupole', 'ip_to_fd_octupole', 'fd_to_cs_dipole',
                  'fd_to_cs_quadrupole', 'fd_to_cs_sextupole', 'fd_to_cs_octupole',
                  'fd_to_cs_decapole', 'cs_to_ds_quadrupole', 'straight_dipole',
                  'straight_quadrupole')
    alignments = [dict(name=category, magnet_categories=[category],
                       axes=offsets(source.sigmas_by_category[original_categories.get(category, category)]))
                  for category in categories]
    dipoles = deepcopy(source.arc_dipole)
    for harmonic in ('a2', 'b3', 'a4'):
        dipoles[harmonic]['systematic_sign'] = 'alternating_arcs'
    fields = [
        field('arc_quadrupole', ['arc_quadrupole'], source.arc_quad),
        field('arc_sext_sf', ['arc_sextupole'],
              dict(b1=dict(systematic=0, random_sigma=20), b3=dict(systematic=0, random_sigma=2)),
              family_pattern='^SF.*$'),
        field('arc_sext_sd', ['arc_sextupole'],
              dict(b1=dict(systematic=0, random_sigma=8), b3=dict(systematic=0, random_sigma=2)),
              family_pattern='^SD.*$'),
        field('arc_dipoles', ['arc_dipole'], dipoles),
        field('arc_octupole', ['arc_octupole'], dict(main=dict(systematic=0, random_sigma=2.))),
        field('insertion_dipoles', ['fd_to_cs_dipole', 'straight_dipole'],
              dict(main=dict(systematic=0, random_sigma=10.))),
        field('ip_to_fd', ['ip_to_fd_quadrupole', 'ip_to_fd_octupole'],
              dict(main=dict(systematic=0, random_sigma=.5))),
        field('fd_to_cs', ['fd_to_cs_quadrupole', 'fd_to_cs_sextupole',
                           'fd_to_cs_octupole', 'fd_to_cs_decapole'],
              dict(main=dict(systematic=0, random_sigma=1.))),
        field('outer_ir_and_straight', ['cs_to_ds_quadrupole', 'straight_quadrupole'],
              dict(main=dict(systematic=0, random_sigma=2.)))]
    return dict(source=source.source, truncation=source.truncation,
        field_error_defaults=dict(reference_radius=source.reference_radius, error_category='relative',
                                  units='1e-4', reference='live', b_ref=None, integrated=None),
        magnet_misalignment_errors=alignments, field_errors=fields,
        girder_misalignment_errors=offsets(source.girder_sigmas),
        bpm_readout_errors=offsets(source.bpm_sigmas),
        magnetic_centre_errors=dict(arc_quadrupole=dict(
            shift_x=dict(systematic=33e-6, random_sigma=61e-6),
            shift_y=dict(systematic=0., random_sigma=22e-6))),
        element_error_overrides={}, excluded_elements=[])


def expanded_field_records(metadata):
    """Compare every installed field parameter independently of shared setting indices."""
    metadata = deepcopy(metadata)
    settings = metadata['field_settings']
    for magnet in metadata['magnets'].values():
        magnet['field_errors'] = expanded_field_errors(metadata, magnet)
        magnet.pop('field_reference_strength', None)
        for terms in magnet['field_errors'].values():
            for term in terms:
                term.update(deepcopy(settings[term.pop('setting')]))
    del metadata['field_settings']
    return metadata


def original_recipe_records(metadata, samples, knob_names):
    """Translate default samples only, checking the original conventions."""
    metadata = expanded_field_records(metadata)
    assert metadata.pop('installations') == [samples['recipe']]
    assert not metadata.keys() & samples['recipe'].keys()
    metadata.update(samples['recipe'])  # The original recipe stored these values at the top level.
    # Compare the unchanged single-magnet fixture while retaining the old source's wording.
    metadata['assumptions'] = [
        'Contiguous pieces of the same family share errors across zero-length inserts.'
        if text == 'Independent magnets have independent errors; Xsuite slices use their parent.' else text
        for text in samples['assumptions']]
    metadata['assumptions'] = [
        'Lattice-frame harmonics; alternate dipole a2/b3/a4 and quad dx signs.'
        if text == 'Field reference_frame is explicit; magnetic-centre shifts retain the inherited arc signs.' else text
        for text in metadata['assumptions']]
    assert 'field_error_summary' not in metadata and 'misalignment_error_summary' not in metadata
    metadata.pop('girder_roll_variables', None)
    metadata['knobs'] = sorted({original_error_name(name) for name in knob_names})
    assert 'counts' not in metadata
    for variables in metadata['bpm_alignment_variables'].values():
        for attr, variable in variables.items():
            variables[attr] = original_error_name(variable)

    def random_values(values):
        assert all(value.get('systematic', 0.) == 0. for value in values.values())
        return [values[axis]['random'] for axis in ('shift_x', 'shift_y', 'shift_s', 'rot_s_rad')]

    def convert(record):
        # Original magnet identity is new descriptive metadata, not an error value.
        record.pop('main_order', None)
        record.pop('main_is_skew', None)
        if 'category' in record:
            record['category'] = original_categories.get(record['category'], record['category'])
        record['alignment'] = random_values(expanded_alignment(record))
        if 'magnetic_centre' in record:
            centre = record['magnetic_centre']
            assert centre['shift_y']['systematic'] == 0.
            record['magnetic_centre'] = [centre['shift_x']['systematic'],
                                         centre['shift_x']['random'], centre['shift_y']['random']]
        record['field_units'] = {}
        for harmonic, terms in record.pop('field_errors').items():
            assert len(terms) == 1
            term = terms[0]
            assert term['error_category'] == 'relative'
            assert term['reference'] == 'live'
            assert term['reference_frame'] == 'line'
            assert term['units'] == '1e-4'
            assert term['b_ref'] is None and term['integrated'] is None
            assert term['reference_radius_m'] == metadata['reference_radius_m']
            assert term['truncation'] == metadata['gaussian_cut']
            assert term['switch'] is None
            record['field_units'][harmonic] = [term['systematic'], term['random']]
        for piece in record.get('element_errors', {}).values():
            convert(piece)

    for name, record in metadata['magnets'].items():
        record['names'] = [name]
        record['arc_index'] = samples['magnets'][name]['arc_index']
        record.setdefault('girder', None)
        convert(record)
    metadata['counts'] = dict(Counter(m['category'] for m in metadata['magnets'].values()))
    for name, values in metadata['girders'].items():
        metadata['girders'][name] = random_values(values)
    for values in metadata['bpm_samples'].values():
        for attr, value in values.items():
            assert value['systematic'] == 0.
            values[attr] = value['random']
    return metadata
