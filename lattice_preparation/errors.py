"""Install static, survey-network and skew trim-coil errors on the selected lattice.

Adapted from fccee_xsuite_tuning/error_recipe.py, revision
4a86f2c0cb89c23d1173a34aa1a89a6850b9f459. Numerical parameters and explicit
exclusions come from the tagged definitions passed to install_errors.
The field parser and element length helper come from FCCeePerformanceStudies
errors_and_correction.py at f10928e552411b316c0b2bfde6b4ed748fe775f7.

Catalogue Family/circuit/region rows are generated before installing errors.
Explicit element overrides patch category defaults without modifying them.
Typed category labels select the original tolerances and support rules.
Reference frames are selected in the definitions; older centre dictionaries
retain their LCC arc signs. In an SSS the quadrupole sets the placement,
and each sextupole adds a residual relative to its quadrupole.
Actual Xsuite slices use their common parent.
Magnet alignment, field errors and BPM residuals each start
switched off. Turning on a family uses its installed random and systematic terms.

sample_errors reads and samples the recipe without changing the line.
Each installer creates its family switches and records the samples it applies.
disable_error_families turns off the installed families for nominal optics.
install_survey_misalignments uses one .coo realization and an independent survey switch.
Coil-induced sextupole fields are installed separately after the coupling knobs.
install_errors retains the original static all-categories interface for callers.
"""
from collections import Counter
from collections.abc import Mapping
from copy import deepcopy
from hashlib import sha256
from math import factorial, isfinite
from numbers import Integral, Real
from pathlib import Path
from tempfile import TemporaryDirectory
import json
import re
import subprocess

import numpy as np
import xtrack as xt
from scipy.constants import c

# The correction workflow imports this package; VS Code cells import from this folder.
if __package__:
    from .circuits_and_families import (
        MAGNET_CATEGORIES, UNCATALOGUED, _inventory, preparation_table, has_installed_field_errors,
        main_field, main_order_error, remember_main_field, main_field_expression,
        nominal_component_name, _capture_field_expression)
    from .knobs import _custom_layers, _has_additive_knob, knob_magnet_groups
else:
    from circuits_and_families import (
        MAGNET_CATEGORIES, UNCATALOGUED, _inventory, preparation_table, has_installed_field_errors,
        main_field, main_order_error, remember_main_field, main_field_expression,
        nominal_component_name, _capture_field_expression)
    from knobs import _custom_layers, _has_additive_knob, knob_magnet_groups


def truncated_normal(rng, truncation):
    """Draw a standard normal deviate, redrawing values beyond the cut in sigma units."""
    check_truncation(truncation, 'truncation')
    while True:
        value = float(rng.normal())
        if abs(value) <= truncation:
            return value


def _classify(tt, groups, assignments, need_arc_signs=False):
    """Attach categories and arc indices where arc geometry is available."""
    circumference = float(tt.s[-1])
    positions = dict(zip(tt.name, tt.s))
    arc_starts = sorted(float(s) for n, s in positions.items()
                        if n.startswith('end_straight_start_ds_'))
    if need_arc_signs and len(arc_starts) != 8:
        raise ValueError('Expected eight arc starts for the LCC sign convention')
    if need_arc_signs and circumference <= 0:
        raise ValueError('A positive line length is required for the LCC arc sign convention')
    for group in groups:
        group['arc_index'] = 0
        if arc_starts and circumference > 0:
            s = group['centre'] % circumference
            # Arc numbering starts downstream of IPA; DS belongs to the arc.
            group['arc_index'] = int(np.searchsorted(arc_starts, s, side='right') - 1) % len(arc_starts)
        group['category'] = assignments.get(group['names'][0], {}).get('category') or 'selected'


def _by_element(magnets_by_family):
    """Index family-mapping rows by element name and reject overlapping assignments."""
    result = {}
    for rows in magnets_by_family.values():
        for row in rows:
            for name in row['elements']:
                if name in result:
                    raise ValueError(f'Overlapping error definitions for {name}')
                result[name] = row
    return result


def _field_parameters(parameters, order, is_skew=False):
    """Resolve the shared 'main' strength entry to the actual main harmonic."""
    result = {}
    for harmonic, values in parameters.items():
        if harmonic == 'main':
            prefix = 'a' if is_skew else 'b'
            harmonic = f'{prefix}{order + 1}'
        if harmonic in result:
            raise ValueError(f'Duplicate main-strength field definition: {harmonic}')
        result[harmonic] = values
    return result


def _alignment_scales(shift=1., roll=1.):
    """Return metres per shift input unit and radians per roll input unit."""
    scales = {}
    for key, value, old_units in [('shift', shift, {'m': 1., 'um': 1e-6}),
                                  ('roll', roll, {'rad': 1., 'urad': 1e-6})]:
        if isinstance(value, str):
            value = old_units.get(value, value)  # Some YAML readers also return '1e-6' as text.
        message = f'ALIGNMENT_UNITS.{key} must be a positive finite conversion factor'
        try:
            scale = float(value)
        except (TypeError, ValueError, OverflowError):
            raise ValueError(message) from None
        if isinstance(value, (bool, np.bool_)) or not 0 < scale < float('inf'):
            raise ValueError(message)
        scales[key] = scale
    return dict(shift_x=scales['shift'], shift_y=scales['shift'],
                shift_s=scales['shift'], rot_s_rad=scales['roll'])


def _convert_alignment_to_si(axis, values, alignment_scales):
    """Convert a resolved axis's fixed value and Gaussian width before sampling."""
    if axis not in alignment_scales:
        raise ValueError(f"Unknown alignment axis {axis!r}. Use one of {', '.join(alignment_scales)}.")
    scale = alignment_scales[axis]
    if scale == 1e-6:
        # Keep the exact rounding of the original micrometre and microradian recipes.
        values['systematic'] /= 1_000_000
        values['random_sigma'] /= 1_000_000
    elif scale != 1:
        values['systematic'] *= scale
        values['random_sigma'] *= scale


def _check_keys(settings, allowed, location):
    """Report the recipe location of an unrecognized setting."""
    for key in settings:
        if key not in allowed:
            raise ValueError(f'{location} has unknown key {key!r}')


def _check_error_settings(settings, location, *, field):
    """Check supplied settings before defaults or overrides take effect."""
    if field:
        _check_keys(settings, FIELD_SETTINGS, location)
    for key, value in settings.items():
        if key == 'random_sigma':
            check_random_sigma(value, f'{location}.random_sigma')
        elif field and key == 'reference_radius':
            check_reference_radius(value, f'{location}.reference_radius')
        elif field and key == 'integrated':
            check_integrated(value, f'{location}.integrated')
        elif not field and key != 'systematic':
            raise ValueError(f"{location} has unknown key {key!r}. Use 'systematic' or 'random_sigma'.")


def _check_component_settings(components, location, *, field=False):
    """Check the settings supplied for each alignment axis or field harmonic."""
    for component, settings in components.items():
        # An element override can supply one patch per overlapping contribution.
        terms = settings if isinstance(settings, list) else [settings]
        for index, term in enumerate(terms):
            path = f'{location}.{component}'
            if isinstance(settings, list):
                path += f'[{index}]'
            if not isinstance(term, Mapping):
                raise TypeError(f'{path} expects a dictionary of error settings')
            _check_error_settings(term, path, field=field)


def _statistical_parameters(defaults, overrides, alignment_scales):
    """Resolve one contribution per axis for a girder or an older recipe."""
    parameters = {name: {'systematic': 0., 'random_sigma': 0., **values}
                  for name, values in defaults.items()}
    for axis, patch in overrides.items():
        for key, value in patch.items():
            if key not in parameters[axis]:
                raise KeyError(key)
            parameters[axis][key] = value
    for axis, values in parameters.items():
        _convert_alignment_to_si(axis, values, alignment_scales)
    return parameters


_SELECTION_KEYS = {'elements', 'families', 'circuits', 'magnet_categories', 'family_pattern', 'name'}


def _check_categories(categories, magnets_by_family, assignments):
    """Check category names against the lattice mapping, known categories and earlier installations."""
    unknown = set(categories) - MAGNET_CATEGORIES
    unknown.discard('selected')  # Directly selected magnets without a mapped category.
    if unknown:
        # A user mapping or an earlier installation may define additional categories.
        unknown.difference_update(row['category'] for rows in magnets_by_family.values() for row in rows)
        unknown.difference_update(row['category'] for row in assignments.values())
    if unknown:
        raise ValueError(f'Unknown magnet_categories: {", ".join(sorted(unknown))}')


def select_error_elements(definition, magnets_by_family, assignments):
    """Union the selections, then optionally filter by catalogue family name."""
    if 'field_variant' in definition:
        raise ValueError('field_variant was replaced by family_pattern; update the error definition')
    names = list(definition.get('elements', []))
    for family in definition.get('families', []):
        for row in magnets_by_family[family]:
            names.extend(row['elements'])
    circuits = definition.get('circuits', [])
    categories = definition.get('magnet_categories', [])
    _check_categories(categories, magnets_by_family, assignments)
    if circuits or categories:
        for name, settings in assignments.items():
            if settings.get('circuit') in circuits or settings['category'] in categories:
                names.append(name)
    names = list(dict.fromkeys(names))
    if 'family_pattern' in definition:
        pattern = re.compile(definition['family_pattern'])
        matching_elements = set()
        for family, rows in magnets_by_family.items():
            if family not in (None, UNCATALOGUED) and pattern.fullmatch(family):
                for row in rows:
                    matching_elements.update(row['elements'])
        names = [name for name in names if name in matching_elements]
    return names


def select_field_elements(line, selectors, *, table=None):
    """Resolve exact names, regex patterns or types; apply each parent once.

    Selection follows add_field_errors in PerformanceStudies. Overlapping
    selectors within one rule form a union; separate rules remain additive.
    """
    if isinstance(selectors, str):
        selectors = [selectors]
    if table is None:
        table = line.get_table()
    parents = list(dict.fromkeys(name for name in table.parent_name if name is not None))
    # A slice and its parent address the same magnet. Repeated placements use its env_name.
    targets = {}
    for placement, name, parent in zip(table.name, table.env_name, table.parent_name):
        if name != '_end_point':
            targets[placement] = targets[name] = parent or name
    targets.update({name: name for name in parents})
    if all(name in targets for name in selectors):
        return list(dict.fromkeys(targets[name] for name in selectors))
    independent = table.rows[(table.parent_name == None) & (table.element_type != 'Marker')
                             & (table.env_name != '_end_point')]
    parent_types = [type(line.get(name)).__name__ for name in parents]
    element_types = set(table.element_type) | set(parent_types)
    selected = []
    for selector in selectors:
        if selector in targets:
            selected.append(targets[selector])
        elif selector in line.element_dict:
            raise ValueError(f'{selector!r} belongs to the environment but is absent from the selected line')
        elif selector in element_types:
            selected.extend(independent.env_name[independent.element_type == selector])
            selected.extend(name for name, kind in zip(parents, parent_types) if kind == selector)
        else:
            selected.extend(independent.rows.match(env_name=selector).env_name)
            selected.extend(name for name in parents if re.match(selector, name))
    return list(dict.fromkeys(selected))


def check_truncation(value, setting):
    """Require a positive Gaussian cut in sigmas. Positive infinity keeps every draw."""
    if isinstance(value, bool) or not isinstance(value, Real) or not value > 0:
        raise ValueError(f'{setting} must be a positive number of sigmas, got {value!r}')


def check_random_sigma(value, setting):
    """A Gaussian width must be finite and can be zero."""
    if isinstance(value, bool) or not isinstance(value, Real) or not 0 <= value < float('inf'):
        raise ValueError(f'{setting} must be a finite nonnegative number, got {value!r}')


def check_reference_radius(value, setting):
    """The field reference radius is a positive finite distance in metres."""
    if isinstance(value, bool) or not isinstance(value, Real) or not 0 < value < float('inf'):
        raise ValueError(f'{setting} must be a finite positive number in metres, got {value!r}')


def check_integrated(value, setting):
    """A boolean selects the length convention. None follows the lattice."""
    if value is not None and not isinstance(value, bool):
        raise ValueError(f'{setting} must be true, false or null (unquoted), got {value!r}')


FIELD_SETTINGS = dict(error_category='relative', reference='initial', units=None,
                      reference_radius=None, B_ref=None, integrated=None, truncation=None,
                      systematic=0., random_sigma=0., switch=None,
                      systematic_sign='constant', reference_frame='line')


def field_terms(description, error_type, reference_radius, truncation, defaults=None):
    """Normalize one description, or a list of contributions to one harmonic.

    bN/aN default to fractional field-quality values, kN/kNs to native gradient
    units/ratios. A model recipe can explicitly override these defaults.
    """
    kind, _, _, _ = _parse_field_error_type(error_type)
    base = dict(FIELD_SETTINGS, error_type=error_type, definition=None, name=None,
                units='fraction' if kind in ('a', 'b') else 'native',
                reference_radius=reference_radius, truncation=truncation)
    if defaults and defaults.keys() - FIELD_SETTINGS.keys():
        raise KeyError(f'Unknown field defaults: {defaults.keys() - FIELD_SETTINGS.keys()}')
    base.update(defaults or {})
    descriptions = description if isinstance(description, list) else [description]
    terms = []
    for values in descriptions:
        unknown = values.keys() - base.keys()
        if unknown:
            raise KeyError(f'Unknown field settings for {error_type}: {unknown}')
        term = dict(base, **values)
        if term['error_type'] != error_type:
            raise ValueError('The harmonic key defines error_type')
        if term['error_category'] not in ('relative', 'absolute'):
            raise ValueError("error_category must be 'relative' or 'absolute'")
        if term['reference'] not in ('live', 'initial'):
            raise ValueError("reference must be 'live' or 'initial'")
        if term['units'] not in ('fraction', '1e-4', 'native'):
            raise ValueError("units must be 'fraction', '1e-4' or 'native'")
        if kind == 'k' and term['error_category'] == 'absolute' and term['units'] != 'native':
            raise ValueError(f"Absolute {error_type} requires native Xsuite units, got {term['units']!r}")
        if term['reference_radius'] is not None:
            check_reference_radius(term['reference_radius'], f'{error_type}.reference_radius')
        check_truncation(term['truncation'], f'{error_type}.truncation')
        check_random_sigma(term['random_sigma'], f'{error_type}.random_sigma')
        check_integrated(term['integrated'], f'{error_type}.integrated')
        if term['systematic_sign'] not in ('constant', 'alternating_arcs'):
            raise ValueError("systematic_sign must be 'constant' or 'alternating_arcs'")
        if term['reference_frame'] not in ('line', 'aperture_2_clockwise'):
            raise ValueError("reference_frame must be 'line' or 'aperture_2_clockwise'")
        if term['reference_frame'] == 'aperture_2_clockwise':
            if kind not in ('b', 'a') or term['error_category'] != 'relative' or term['B_ref'] is not None:
                raise ValueError('aperture_2_clockwise requires relative bN/aN without B_ref')
            if term['systematic_sign'] != 'constant':
                raise ValueError('Do not combine aperture_2_clockwise with alternating_arcs')
        if term['error_category'] == 'absolute' and kind in ('a', 'b') and term['B_ref'] is None:
            raise ValueError('Absolute bN/aN errors need B_ref')
        terms.append(term)
    return terms


def patch_field_terms(defaults, overrides):
    """Patch named settings without changing category defaults or term counts."""
    if not overrides:
        return defaults
    result = deepcopy(defaults)
    for harmonic, patch in overrides.items():
        terms = result[harmonic]  # Unknown harmonics fail explicitly.
        patches = patch if isinstance(patch, list) else [patch]
        if len(patches) != len(terms):
            raise ValueError('A field override must describe the same number of contributions')
        for term, values in zip(terms, patches):
            if values.keys() - term.keys():
                raise KeyError(f'Unknown field override settings for {harmonic}')
            term.update(values)
            field_terms(term, harmonic, term['reference_radius'], term['truncation'])
    return result


def _resolve_field_groups(selections, magnets, field_settings, truncation):
    """Build each magnet's harmonic terms, using the recipe entry index to distinguish contributions."""
    fields = {name: {} for name in magnets}
    for index, (definition, names) in enumerate(selections):
        location = f'FIELD_ERRORS[{index}]'
        settings = {key: value for key, value in definition.items()
                    if key not in _SELECTION_KEYS and key != 'harmonics'}
        _check_error_settings(settings, location, field=True)
        _check_component_settings(definition['harmonics'], f'{location}.harmonics', field=True)
        common = {**field_settings, **settings}
        # Older recipes set bN/aN units file-wide. Direct k strengths use locally declared units.
        k_settings = dict(common, units=definition.get('units', 'native'))
        for name in names:
            order = magnets[name]['order']
            for harmonic, description in definition['harmonics'].items():
                if harmonic == 'main':
                    if order is None:
                        raise main_order_error(name)
                    prefix = 'a' if magnets[name]['main_is_skew'] else 'b'
                    harmonic = f'{prefix}{order + 1}'
                settings = k_settings if harmonic.startswith('k') else common
                terms = field_terms(description, harmonic, field_settings.get('reference_radius'),
                                    truncation, settings)
                for term in terms:
                    term.update(definition=index, name=definition.get('name'))
                fields[name].setdefault(harmonic, []).extend(terms)
    return fields


def _resolve_misalignment_groups(selections, magnet_names, source='MAGNET_MISALIGNMENT_ERRORS'):
    """Expand the same list/selection format to per-element displacement terms."""
    alignments = {name: {} for name in magnet_names}
    for index, (definition, names) in enumerate(selections):
        allowed = _SELECTION_KEYS | {'axes'}
        if source == 'MAGNET_MISALIGNMENT_ERRORS':
            allowed.add('relative_to')
        if source == 'MAGNETIC_CENTRE_ERRORS':
            allowed.add('reference_frame')
        _check_keys(definition, allowed, f'{source}[{index}]')
        axes = definition['axes']
        _check_component_settings(axes, f'{source}[{index}].axes')
        if source == 'MAGNETIC_CENTRE_ERRORS':
            # Keep the two transverse draw slots, including an omitted zero axis.
            axes = {'shift_x': {}, 'shift_y': {}, **axes}
        for name in names:
            for axis, values in axes.items():
                term = {'systematic': 0., 'random_sigma': 0., **values,
                        'definition': index, 'name': definition.get('name')}
                if source == 'MAGNETIC_CENTRE_ERRORS':
                    term['reference_frame'] = definition.get('reference_frame', 'line')
                alignments[name].setdefault(axis, []).append(term)
    return alignments


def _misalignment_parameters(defaults, overrides, alignment_scales):
    """Patch existing terms; a list distinguishes overlapping contributions."""
    parameters = {axis: [dict(term) for term in terms] for axis, terms in defaults.items()}
    for axis, patch in overrides.items():
        terms = parameters[axis]
        patches = patch if isinstance(patch, list) else [patch]
        if len(patches) != len(terms):
            raise ValueError('A misalignment override needs one patch per contribution')
        for term, values in zip(terms, patches):
            term.update(values)
    for axis, terms in parameters.items():
        for term in terms:
            _convert_alignment_to_si(axis, term, alignment_scales)
    return parameters


def _sample_misalignments(rng, parameters, truncation, *, bpm=None):
    """Draw each displacement once. Keep separate terms when several add on one axis."""
    alignment = {}
    for axis, terms in parameters.items():
        contributions = []
        for term in terms:
            # Keep the original draw order, including zero-width terms.
            draw = truncated_normal(rng, truncation)
            entry = dict(definition=term['definition'], name=term['name'],
                         systematic=term['systematic'], random=term['random_sigma'] * draw)
            if bpm is not None:
                entry.update(element_name=bpm, axis=axis)
            contributions.append(entry)
        if len(contributions) == 1 and bpm is None:
            alignment[axis] = contributions[0]
        else:
            alignment[axis] = dict(systematic=sum(t['systematic'] for t in contributions),
                                   random=sum(t['random'] for t in contributions),
                                   contributions=contributions)
    return alignment


# Multipole signs in the source aperture and the selected beam frame.

def _parse_field_error_type(error_type):
    """Return the notation, normal/skew flag, one-based harmonic and zero-based Xsuite order."""
    match = re.fullmatch(r'([ba])(\d+)', str(error_type))
    if match is not None:
        kind = match.group(1)
        field_order = int(match.group(2))
        if field_order < 1:
            raise ValueError("b/a field order must be >= 1.")
        normal_skew = 'n' if kind == 'b' else 's'
        return kind, normal_skew, field_order, field_order - 1

    match = re.fullmatch(r'k(\d+)(s?)', str(error_type))
    if match is not None:
        k_index = int(match.group(1))
        if k_index < 0:
            raise ValueError("k index must be >= 0.")
        normal_skew = 's' if match.group(2) == 's' else 'n'
        return 'k', normal_skew, k_index + 1, k_index

    raise ValueError("error_type must match bN, aN, kN, or kNs, e.g. 'b3', 'a3', 'k2', 'k2s'.")


def aperture_sign(aperture, harmonic, main_order):
    """Return the sign for transferring a relative bN or aN from aperture 2 to the selected aperture.

    main_order is 0 for a normal dipole or 1 for a normal quadrupole. Harmonics start at b1/a1.
    """
    kind, _, n, _ = _parse_field_error_type(harmonic)
    if kind not in ('b', 'a'):
        raise ValueError('Aperture factors apply to relative bN/aN coefficients')
    if aperture not in (1, 2):
        raise ValueError('aperture must be 1 or 2')
    if main_order not in (0, 1):
        raise ValueError('This symmetry uses main_order 0 (normal dipole) or 1 (normal quadrupole)')
    if aperture == 2:
        return 1  # The magnet table is already in the aperture-2 convention.
    main_harmonic = main_order + 1
    exponent = n + main_harmonic
    if kind == 'a':
        exponent += 1
    return (-1) ** exponent


def field_error_signs(aperture, harmonic, main_order, beam_direction):
    """Return aperture and beam-direction signs for a relative bN or aN quoted in clockwise aperture 2.

    Their product multiplies the systematic value and each signed random draw.
    The installer uses the lattice's signed main strength for the magnet polarity.
    """
    if beam_direction not in ('clockwise', 'counterclockwise'):
        raise ValueError('beam_direction must be clockwise or counterclockwise')
    aperture_factor = aperture_sign(aperture, harmonic, main_order)
    # After normalizing to the transformed normal main field, reversing the
    # beam axes has the same coefficient parity as exchanging apertures.
    frame_factor = (aperture_sign(1, harmonic, main_order)
                    if beam_direction == 'counterclockwise' else 1)
    return dict(aperture_factor=aperture_factor, frame_factor=frame_factor,
                systematic_factor=aperture_factor * frame_factor,
                random_factor=aperture_factor * frame_factor)


def build_error_sign_mapping(beam_apertures, beam_directions, max_order=5):
    """Return component factors by beam/region/carrier/harmonic.

    Reads explicit aperture assignments; does not infer a second beam, inspect
    strengths, or change the line. max_order is the largest bN/aN index.
    """
    if max_order < 1:
        raise ValueError('max_order must be at least 1')
    harmonics = [f'{kind}{n}' for kind in ('b', 'a')
                 for n in range(1, max_order + 1)]
    mapping = {}
    for beam, regions in beam_apertures.items():
        mapping[beam] = {}
        for region, aperture in regions.items():
            mapping[beam][region] = {}
            for magnet_type, main_order in (('dipole', 0), ('quadrupole', 1)):
                mapping[beam][region][magnet_type] = {
                    harmonic: field_error_signs(
                        aperture, harmonic, main_order, beam_directions[beam])
                    for harmonic in harmonics}
    return mapping


def print_error_sign_mapping(error_sign_mapping, beam_apertures, arcs=None, status=None,
                             component='systematic'):
    """Print systematic or random factors, with harmonic names above their values.

    arcs selects displayed arc rows. With None, show all mapped regions. The mapping
    may also contain their dispersion suppressors. Factors are read unchanged.
    """
    if component not in ('systematic', 'random'):
        raise ValueError("component must be 'systematic' or 'random'")
    factor_key = f'{component}_factor'
    for beam, region_mapping in error_sign_mapping.items():
        if not region_mapping:
            continue
        first = next(iter(region_mapping.values()))
        normal = [name for name in first['dipole'] if name.startswith('b')]
        skew = [name for name in first['dipole'] if name.startswith('a')]
        harmonic_width = max(len(name) for name in normal + skew)
        normal_header = ' '.join(f'{name:>{harmonic_width}}' for name in normal)
        skew_header = ' '.join(f'{name:>{harmonic_width}}' for name in skew)
        width = max(18, len(normal_header), len(skew_header))
        row_format = ('{:<10} {:<8} {:>8}  '
                      + '  '.join([f'{{:<{width}}}'] * 4))
        print(f'\nBeam: {beam}')
        reference = 'aperture-2 means' if component == 'systematic' else 'aperture-2 independent draws'
        print(f'{component.capitalize()} factors: {reference}, clockwise axes -> beam axes.')
        if status:
            print(status)
        print(row_format.format('Arc' if arcs is not None else 'Region', 'Position', 'Bore',
                                'Dipole normal', 'Dipole skew',
                                'Quadrupole normal', 'Quadrupole skew'))
        print(row_format.format('', '', '', normal_header, skew_header,
                                normal_header, skew_header))
        display_regions = region_mapping if arcs is None else arcs
        for region in display_regions:
            aperture = beam_apertures[beam][region]
            position = 'Outer' if aperture == 2 else 'Inner'
            factors = region_mapping[region]
            columns = []
            for carrier, harmonics in (('dipole', normal), ('dipole', skew),
                                       ('quadrupole', normal), ('quadrupole', skew)):
                columns.append(' '.join(f'{factors[carrier][name][factor_key]:+{harmonic_width}d}'
                                        for name in harmonics))
            print(row_format.format(region, position, str(aperture), *columns))


def _convert_reference_frame(values, harmonic, group, region, magnet_bore_mapping):
    """Apply the same aperture/beam factors to a mean and its signed random draw."""
    if values['reference_frame'] == 'line':
        return values
    if values['reference_frame'] != 'aperture_2_clockwise':
        raise ValueError('reference_frame must be line or aperture_2_clockwise')
    if group['main_is_skew']:
        raise ValueError('aperture_2_clockwise requires a normal dipole or quadrupole main')
    if magnet_bore_mapping is None:
        raise ValueError('aperture_2_clockwise requires magnet_bore_mapping for the selected beam')
    beam_name = magnet_bore_mapping['beam_name']
    direction = magnet_bore_mapping['beam_direction']
    name = group['names'][0]
    location = magnet_bore_mapping['magnets'].get(name)
    if location is None:
        raise ValueError(f'No magnet bore for {name} on {beam_name}; check the section boundaries')
    aperture = location['aperture']
    signs = field_error_signs(aperture, harmonic, group['order'], direction)
    values['source_systematic'] = values['systematic']
    values['source_random'] = values['random']
    values['systematic'] *= signs['systematic_factor']
    values['random'] *= signs['random_factor']
    values['signs'] = dict(signs, beam=beam_name, region=region,
                          aperture_region=location['region'],
                          aperture=aperture, beam_direction=direction)
    return values


def _sample_magnetic_centres(rng, parameters, group, region, truncation, magnet_bore_mapping):
    """Sample physical centre offsets in metres; no field-to-offset conversion."""
    centre = {}
    for axis, terms in parameters.items():
        if axis not in ('shift_x', 'shift_y'):
            raise ValueError('Magnetic-centre offsets use shift_x or shift_y')
        for term in terms:
            if term['reference_frame'] == 'aperture_2_clockwise' and group['order'] != 1:
                raise ValueError('aperture_2_clockwise centre offsets require a normal quadrupole')
            draw = truncated_normal(rng, truncation)
            values = dict(term, random=term['random_sigma'] * draw)
            harmonic = 'b1' if axis == 'shift_x' else 'a1'
            _convert_reference_frame(values, harmonic, group, region, magnet_bore_mapping)
            total = centre.setdefault(axis, dict(systematic=0., random=0., contributions=[]))
            total['systematic'] += values['systematic']
            total['random'] += values['random']
            total['contributions'].append(values)
    return centre


def _sample_fields(rng, parameters, group, region, magnet_bore_mapping):
    """Draw independently, then convert both components from the same reference."""
    fields = {}
    for harmonic, terms in parameters.items():
        fields[harmonic] = []
        for term in terms:
            draw = truncated_normal(rng, term['truncation']) if term['random_sigma'] else 0.
            values = dict(term, random=term['random_sigma'] * draw)
            if term['systematic_sign'] == 'alternating_arcs':
                values['systematic'] *= (-1)**group['arc_index']
            _convert_reference_frame(values, harmonic, group, region, magnet_bore_mapping)
            fields[harmonic].append(values)
    return fields


def _arc_alignment_references(groups, quads, circumference):
    """Identify the quadrupole of each arc assembly using the nearest magnet centres."""
    references = {}
    centres = np.array([quad['centre'] for quad in quads])
    for magnet in groups:
        name = magnet['names'][0]
        if magnet['category'] == 'arc_quadrupole':
            references[name] = name
        if magnet['category'] != 'arc_sextupole':
            continue
        if not quads:
            raise ValueError(f'No neighbouring quadrupole for {name}')
        # The two magnets can be neighbours across the ring origin.
        distance = np.abs(centres - magnet['centre'])
        distance = np.minimum(distance, circumference - distance)
        nearest = int(np.argmin(distance))
        quad = quads[nearest]
        half_lengths = ((quad['end'] - quad['s']) + (magnet['end'] - magnet['s'])) / 2
        if distance[nearest] - half_lengths > 4.5:
            raise ValueError(f'No neighbouring quadrupole for {name}')
        references[name] = quad['names'][0]
    return references


def _sample_offsets(rng, parameters, truncation):
    """Draw one displacement or roll per axis, including zero-width entries."""
    offsets = {}
    for axis, settings in parameters.items():
        draw = truncated_normal(rng, truncation)
        offsets[axis] = dict(systematic=settings['systematic'], random=settings['random_sigma'] * draw)
    return offsets


def _selection_counts(selections):
    """One row per recipe entry, including entries that selected no devices."""
    return [dict(name=entry.get('name'), count=len(members)) for entry, members in selections]


def print_error_selection_counts(selection_counts):
    """Show the number of selected magnets, girders or BPMs for each prescription."""
    if not selection_counts:
        return
    print('Error prescription                                      Selected')
    for source, entries in selection_counts.items():
        for index, entry in enumerate(entries):
            label = f'{source}[{index}]'
            if entry['name'] is not None:
                label += f" {entry['name']}"
            print(f'{label:<55} {entry["count"]:>8}')


def _select_bpms(entries, table, parents, excluded, magnets_by_family, assignments):
    """Return BPMs in sampling order, per-quadrupole settings and selected BPM counts."""
    if not entries:
        return [], {}, []

    bpms = []
    for name in table.env_name:
        if not name.startswith('bpm_'):
            continue
        if name not in excluded and name.removeprefix('bpm_') not in excluded:
            bpms.append(name)
    if not isinstance(entries, list):
        # Older recipes give the same readout widths to every BPM.
        _check_component_settings(entries, 'BPM_READOUT_ERRORS')
        return bpms, {}, [dict(name=None, count=len(bpms))]

    # Entries may select a BPM, its parent quadrupole, or a quadrupole family.
    bpm_quads = {name.removeprefix('bpm_') for name in bpms}
    selections = []
    selected_quads = set()
    for entry in entries:
        quads = []
        for name in select_error_elements(entry, magnets_by_family, assignments):
            name = name.removeprefix('bpm_')
            quad = parents.get(name, name)
            if quad in bpm_quads:
                quads.append(quad)
        quads = list(dict.fromkeys(quads))
        selections.append((entry, quads))
        selected_quads.update(quads)
    bpms = [name for name in bpms if name.removeprefix('bpm_') in selected_quads]
    parameters = _resolve_misalignment_groups(selections, selected_quads, source='BPM_READOUT_ERRORS')
    return bpms, parameters, _selection_counts(selections)


def _select_magnet_prescriptions(entries, source, magnets_by_family, assignments, parents, excluded):
    """Pair each recipe entry with its selected parent magnets in YAML order, applying exclusions."""
    if not isinstance(entries, list):
        raise TypeError(f'{source} must be a list of entries with selectors and axes/harmonics')
    selections = []
    for entry in entries:
        names = select_error_elements(entry, magnets_by_family, assignments)
        physical_magnets = dict.fromkeys(parents.get(name, name) for name in names)
        members = [name for name in physical_magnets if name not in excluded]
        selections.append((entry, members))
    return selections


def _check_element_overrides(overrides, parents):
    """Check the element name, error source and component settings of each individual override."""
    known_names = set(parents) | set(parents.values())
    sources = {'misalignment', 'field', 'magnetic_centre', 'girder_misalignment', 'bpm_readout'}
    for name, settings in overrides.items():
        if name not in known_names:
            raise KeyError(f'Unknown override element: {name}')
        unknown = settings.keys() - sources
        if unknown:
            raise KeyError(f'Unknown error source for {name}: {unknown}')
        for source, components in settings.items():
            location = f'ELEMENT_ERROR_OVERRIDES[{name!r}].{source}'
            _check_component_settings(components, location, field=(source == 'field'))


def sample_errors(line, error_definitions, magnets_by_family, seed=12345, *,
                  magnet_bore_mapping=None, recipe_name='User error definitions'):
    """Draw the recipe's errors for the selected magnets and BPMs, leaving the line untouched.

    One seeded stream draws any explicitly requested girders, then magnets and BPMs.
    For an SSS the sextupole sample is its residual relative to the quadrupole.
    Alignment-only recipes need no field settings or reference radius.
    For aperture_2_clockwise entries, pass the magnet_bore_mapping prepared for this line.
    recipe_name labels the samples in the prepared line when the recipe has no SOURCE entry.
    """
    if error_definitions.get('ADDITIONAL_MISALIGNMENTS'):
        raise ValueError('Move ADDITIONAL_MISALIGNMENTS entries to MAGNET_MISALIGNMENT_ERRORS')
    _check_keys(error_definitions, {
        'SOURCE', 'TRUNCATION', 'ALIGNMENT_UNITS', 'FIELD_ERROR_DEFAULTS', 'FIELD_ERRORS',
        'MAGNET_MISALIGNMENT_ERRORS', 'GIRDER_MISALIGNMENT_ERRORS', 'MAGNETIC_CENTRE_ERRORS',
        'BPM_READOUT_ERRORS', 'ELEMENT_ERROR_OVERRIDES', 'EXCLUDED_ELEMENTS',
        'SKEW_TRIM_COIL_INDUCED_ERRORS', 'SEXTUPOLE_TRIM_RESPONSE',
        'ADDITIONAL_MISALIGNMENTS', 'CORRECTOR_INDUCED_FIELDS'}, 'Error recipe')
    field_settings = error_definitions.get('FIELD_ERROR_DEFAULTS') or {}
    _check_error_settings(field_settings, 'FIELD_ERROR_DEFAULTS', field=True)
    truncation = error_definitions['TRUNCATION']
    check_truncation(truncation, 'TRUNCATION')
    alignment_scales = _alignment_scales(**error_definitions.get('ALIGNMENT_UNITS', {}))
    table = preparation_table(line)
    parents = {name: parent or name for name, parent in zip(table.env_name, table.parent_name)}
    excluded = {parents.get(name, name) for name in error_definitions.get('EXCLUDED_ELEMENTS', [])}
    assignments = _by_element(magnets_by_family)
    previous = line.metadata.get('tuning_errors', {})
    for name, record in previous.get('magnets', {}).items():
        assignments.setdefault(name, dict(category=record['category']))
    # Keep each recipe entry with its selected magnets, in YAML order.
    selected = set()
    # Legacy category dictionaries retain their inherited horizontal arc signs.
    centre_definitions = error_definitions.get('MAGNETIC_CENTRE_ERRORS', {})
    legacy_centres = isinstance(centre_definitions, dict)
    selection_sources = ['MAGNET_MISALIGNMENT_ERRORS', 'FIELD_ERRORS']
    if not legacy_centres:
        selection_sources.append('MAGNETIC_CENTRE_ERRORS')
    selections = {}
    for key in selection_sources:
        selections[key] = _select_magnet_prescriptions(
            error_definitions.get(key, []), key, magnets_by_family, assignments, parents, excluded)
        for _, members in selections[key]:
            selected.update(members)

    girder_defaults = error_definitions.get('GIRDER_MISALIGNMENT_ERRORS', {})
    relative_sextupoles = set()
    for entry, names in selections['MAGNET_MISALIGNMENT_ERRORS']:
        if 'relative_to' not in entry:
            continue
        if entry['relative_to'] != 'arc_quadrupole' or any(
                assignments.get(name, {}).get('category') != 'arc_sextupole' for name in names):
            raise ValueError('Only arc_sextupole can use relative_to: arc_quadrupole')
        if girder_defaults:
            raise ValueError('SSS alignment already includes the support motion. Remove GIRDER_MISALIGNMENT_ERRORS.')
        relative_sextupoles.update(names)
    bpm_defaults = error_definitions.get('BPM_READOUT_ERRORS', {})
    centre_defaults = centre_definitions if legacy_centres else {}
    overrides = error_definitions.get('ELEMENT_ERROR_OVERRIDES', {})

    if girder_defaults:
        _check_component_settings(girder_defaults, 'GIRDER_MISALIGNMENT_ERRORS')
    _check_categories(centre_defaults, magnets_by_family, assignments)
    for category, axes in centre_defaults.items():
        _check_component_settings(axes, f'MAGNETIC_CENTRE_ERRORS.{category}')

    if girder_defaults:
        selected.update(name for name, row in assignments.items()
                        if row['category'] in ('arc_quadrupole', 'arc_sextupole'))
    selected.update(name for name, row in assignments.items()
                    if centre_defaults.get(row['category']))

    bpm_names, bpm_parameters, bpm_counts = _select_bpms(
        bpm_defaults, table, parents, excluded, magnets_by_family, assignments)
    selected.update(name.removeprefix('bpm_') for name in bpm_names)
    selected.difference_update(excluded)

    rng = np.random.default_rng(seed)
    _, groups = _inventory(line, element_names=selected, table=table)
    _check_element_overrides(overrides, parents)
    group_by_name = {}
    for group in groups:
        for name in group['names']:
            group_by_name[name] = group
    field_defaults = _resolve_field_groups(
        selections['FIELD_ERRORS'], group_by_name, field_settings, truncation)
    misalignment_defaults = _resolve_misalignment_groups(
        selections['MAGNET_MISALIGNMENT_ERRORS'], group_by_name)
    centre_parameters = {}
    if not legacy_centres:
        centre_parameters = _resolve_misalignment_groups(
            selections['MAGNETIC_CENTRE_ERRORS'], group_by_name, source='MAGNETIC_CENTRE_ERRORS')

    # An individual override can request alternating systematic signs between arcs.
    need_arc_signs = False
    for group in groups:
        name = group['names'][0]
        patch = overrides.get(name, {})
        field_patch = _field_parameters(patch.get('field', {}), group['order'], group['main_is_skew'])
        field_defaults[name] = patch_field_terms(field_defaults[name], field_patch)
        for terms in field_defaults[name].values():
            for term in terms:
                _field_conversion_radius(term, group['order'])
                if term['systematic_sign'] == 'alternating_arcs' and term['systematic']:
                    need_arc_signs = True
        if legacy_centres:
            category = assignments.get(name, {}).get('category') or 'selected'
            centre_default = centre_defaults.get(category, {})
            if centre_default:
                centre_default = {'shift_x': {}, 'shift_y': {}, **centre_default}
            centre_parameters[name] = _statistical_parameters(
                centre_default, patch.get('magnetic_centre', {}), alignment_scales)
            if centre_parameters[name].get('shift_x', {}).get('systematic'):
                need_arc_signs = True
        else:
            centre_parameters[name] = _misalignment_parameters(
                centre_parameters[name], patch.get('magnetic_centre', {}), alignment_scales)

    _classify(table, groups, assignments, need_arc_signs=need_arc_signs)
    # Keep the physical association for survey placement even without independent girder errors.
    previous_magnets = previous.get('magnets', {})
    for group in groups:
        group['girder'] = previous_magnets.get(group['names'][0], {}).get('girder')
    references = {}
    if relative_sextupoles or girder_defaults:
        # Excluded quadrupoles remain geometric references, without receiving errors.
        quad_names = [name for name, row in assignments.items() if row['category'] == 'arc_quadrupole']
        _, arc_quads = _inventory(line, element_names=quad_names, table=table)
        members = groups if girder_defaults else [group_by_name[name] for name in relative_sextupoles]
        references = _arc_alignment_references(members, arc_quads, float(table.s[-1]))

    # Only recipes with an explicitly independent girder draw use this source.
    girder_records = {}
    if girder_defaults:
        for group in groups:
            support = group['girder'] = references.get(group['names'][0])
            if support is None or support in girder_records:
                continue
            patch = overrides.get(support, {}).get('girder_misalignment', {})
            parameters = _statistical_parameters(girder_defaults, patch, alignment_scales)
            girder_records[support] = _sample_offsets(rng, parameters, truncation)

    # Sample each magnet's placement, magnetic centre and field harmonics, in that order.
    records = {}
    for group in groups:
        name = group['names'][0]
        category = group['category']
        patch = overrides.get(name, {})
        alignment_parameters = _misalignment_parameters(
            misalignment_defaults[name], patch.get('misalignment', {}), alignment_scales)
        centre = centre_parameters[name]
        alignment = _sample_misalignments(rng, alignment_parameters, truncation)
        record = dict(category=category, names=[name], girder=group['girder'],
                      arc_index=group['arc_index'], alignment=alignment, field_errors={},
                      main_order=group['order'], main_is_skew=group['main_is_skew'])
        if name in relative_sextupoles:
            record['relative_to'] = references[name]
        records[name] = record

        region = assignments.get(name, {}).get('region')
        # A magnetic-centre displacement supplies the equivalent dipole effect.
        if centre and legacy_centres:
            centre_random = [truncated_normal(rng, truncation) for _ in range(2)]
            sign = (-1)**group['arc_index']
            record['magnetic_centre'] = dict(
                shift_x=dict(systematic=sign * centre['shift_x']['systematic'],
                             random=centre['shift_x']['random_sigma'] * centre_random[0]),
                shift_y=dict(systematic=centre['shift_y']['systematic'],
                             random=centre['shift_y']['random_sigma'] * centre_random[1]))
        elif centre:
            record['magnetic_centre'] = _sample_magnetic_centres(
                rng, centre, group, region, truncation, magnet_bore_mapping)

        record['field_errors'] = _sample_fields(
            rng, field_defaults[name], group, region, magnet_bore_mapping)

    # Sample the BPM readout after the support and magnet draws.
    bpm_samples = {}
    for name in bpm_names:
        parent = name.removeprefix('bpm_')
        if parent not in group_by_name or group_by_name[parent]['order'] != 1:
            raise ValueError(f'Cannot identify BPM parent: {name}')
        patch = overrides.get(name, {}).get('bpm_readout', {})
        if isinstance(bpm_defaults, list):
            parameters = _misalignment_parameters(bpm_parameters[parent], patch, alignment_scales)
            bpm_samples[name] = _sample_misalignments(rng, parameters, truncation, bpm=name)
            continue
        # Retain the original global dictionary and draw order for older recipes.
        parameters = _statistical_parameters(bpm_defaults, patch, alignment_scales)
        bpm_samples[name] = _sample_offsets(rng, parameters, truncation)

    selection_counts = {source: _selection_counts(entries) for source, entries in selections.items() if entries}
    if centre_defaults:
        centres_by_category = Counter(record['category'] for record in records.values()
                                      if 'magnetic_centre' in record)
        selection_counts['MAGNETIC_CENTRE_ERRORS'] = [
            dict(name=category, count=centres_by_category[category]) for category in centre_defaults]
    if girder_defaults:
        selection_counts['GIRDER_MISALIGNMENT_ERRORS'] = [dict(name=None, count=len(girder_records))]
    if bpm_counts:
        selection_counts['BPM_READOUT_ERRORS'] = bpm_counts

    recipe = dict(source=error_definitions.get('SOURCE', recipe_name), seed=seed,
                  reference_radius_m=field_settings.get('reference_radius'), gaussian_cut=truncation)
    return dict(
        **recipe, recipe=recipe,
        assumptions=[
            'Static errors from supplied definitions; coil fields installed separately.',
            ('Field reference_frame is explicit; magnetic-centre shifts retain the inherited arc signs.'
             if centre_defaults else 'Field coefficients use the reference frame of their prescription.'),
            'Independent magnets have independent errors; Xsuite slices use their parent.',
            ('SSS sextupoles follow the quadrupole placement plus their own relative errors.'
             if relative_sextupoles else 'Arc quad and nearest sextupole share girder translations and roll.'),
            'Auxiliary arc/DS octupoles and decapoles use Other elt. tolerances.',
            ('BPM offsets are post-BBA relative to quadrupole magnetic centres.' if centre_definitions
             else 'BPM offsets are relative to quadrupole placement. Dipole field errors do not move the BPM.'),
            'No radiation/tapering, correction, or measurement noise applied.',
        ],
        selection_counts=selection_counts,
        groups=groups,
        magnets=records, girders=girder_records, bpm_samples=bpm_samples)


def sample_field_errors(line, definitions, seed=12345, reference_radius=.01, truncation=3.):
    """Prepare field-only rules selected by names, regex patterns or element types.

    Each rule supplies elements, error_type and systematic/random settings.
    This path needs no LCC inventory or family mapping. Both components are
    prepared together; selectors within a rule are deduplicated. Main-field
    identity comes from the input magnet/model, not an individual error rule.
    """
    check_reference_radius(reference_radius, 'reference_radius')
    check_truncation(truncation, 'truncation')
    table = preparation_table(line)
    field_rules = []
    for rule in definitions:
        if 'main_order' in rule:
            raise ValueError('main_order belongs to the magnet/model definition, '
                             'not an individual error rule; use Xsuite indexing '
                             '(0=dipole, 1=quadrupole, 2=sextupole, ...).')
        names = select_field_elements(line, rule['elements'], table=table)
        harmonic = rule['error_type']
        description = {key: value for key, value in rule.items()
                       if key not in ('elements', 'error_type')}
        if 'reference_radius' in description:
            check_reference_radius(description['reference_radius'], f'{harmonic}.reference_radius')
        terms = field_terms(description, harmonic, reference_radius, truncation)
        if any(term['systematic_sign'] != 'constant' for term in terms):
            raise ValueError('Alternating arc signs require sample_errors and its arc mapping')
        if any(term['reference_frame'] != 'line' for term in terms):
            raise ValueError('Non-local coefficients require sample_errors with beam and region mapping')
        field_rules.append((names, harmonic, terms))

    rng = np.random.default_rng(seed)
    groups = {}
    magnets = {}
    for names, harmonic, terms in field_rules:
        needs_reference = any(field_reference(term) in ('live', 'initial')
                              for term in terms)
        for name in names:
            field = main_field(line, name, require_order=needs_reference)
            order = field['order'] if field is not None else None
            groups[name] = dict(names=[name], kind=type(line.get(name)).__name__,
                                order=order, category='selected',
                                main_is_skew=field['is_skew'] if field is not None else False)
            if name not in magnets:
                previous = line.metadata.get('tuning_errors', {}).get('magnets', {}).get(name, {})
                groups[name]['category'] = previous.get('category', 'selected')
                magnets[name] = dict(category=groups[name]['category'], names=[name],
                                     girder=previous.get('girder'),
                                     arc_index=0, alignment={}, field_errors={},
                                     main_order=order, main_is_skew=groups[name]['main_is_skew'])
            output = magnets[name]['field_errors'].setdefault(harmonic, [])
            for term in terms:
                draw = truncated_normal(rng, term['truncation']) if term['random_sigma'] else 0.
                output.append(dict(term, random=term['random_sigma'] * draw))
    recipe = dict(source='Explicit field-error definitions', seed=seed,
                  reference_radius_m=reference_radius, gaussian_cut=truncation)
    return dict(**recipe, recipe=recipe,
                assumptions=['Static field-only definitions; no mechanical or BPM recipe.'],
                groups=list(groups.values()),
                magnets=magnets, girders={}, bpm_samples={})


def _magnets_with_field_errors(sampled_errors):
    """Yield the field terms for each element, including grouped records from older files."""
    for group in sampled_errors['groups']:
        record = sampled_errors['magnets'][group['names'][0]]
        per_element = record.get('element_errors', {})
        for name in group['names']:
            fields = per_element.get(name, record)['field_errors']
            if fields:
                yield name, group, fields


def _check_field_references(line, sampled_errors):
    """Check external rigidity and the saved nominal strength before adding field errors."""
    nominal_fields = line.metadata.get('nominal_fields', {})
    checked_rigidity = False
    for name, _, fields in _magnets_with_field_errors(sampled_errors):
        references = {field_reference(term) for terms in fields.values() for term in terms}
        if 'external' in references and not checked_rigidity:
            external_field_rigidity(line)
            checked_rigidity = True
        if (name not in nominal_fields and references & {'initial', 'live'}
                and has_installed_field_errors(line, name)):
            raise ValueError(f'No saved nominal field for {name!r}; reload the nominal model before adding relative errors')


STATIC_ERROR_FAMILY_SWITCHES = ('on_error_alignment', 'on_error_field', 'on_error_bpm')
ERROR_FAMILY_SWITCHES = (*STATIC_ERROR_FAMILY_SWITCHES, 'on_error_girder', 'on_error_survey')


def error_knob_names(line):
    """List the line's error switches, including custom names from field settings."""
    settings = line.metadata.get('tuning_errors', {}).get('field_settings', [])
    custom = {setting.get('switch') for setting in settings}
    return sorted(name for name in line.vars.keys()
                  if name.startswith('on_error_') or name in custom or name == 'on_errors')


def disable_error_families(line):
    """Set the installed family switches to zero for nominal optics, preserving the sampled errors."""
    for switch in ERROR_FAMILY_SWITCHES:
        if switch in line.vars:
            line[switch] = 0.


def _ensure_error_family(line, switch):
    """Create this family's switch at zero and its two component switches at one."""
    metadata = line.metadata.setdefault('tuning_errors', {})
    _error_knob(line, switch, initial=0.)
    _error_knob(line, f'{switch}_random')
    _error_knob(line, f'{switch}_systematic')
    return metadata


def migrate_installations(metadata):
    """Keep the installation history and remove redundant entries from older lines."""
    metadata.pop('knobs', None)
    metadata.pop('counts', None)
    if metadata.get('girders') == {}:
        del metadata['girders']
    keys = ('source', 'seed', 'reference_radius_m', 'gaussian_cut')
    if not metadata.get('installations'):
        if 'source' not in metadata or 'seed' not in metadata:
            return
        metadata['installations'] = [{key: metadata[key] for key in keys if key in metadata}]
    for key in keys:
        metadata.pop(key, None)


def _start_error_family(line, samples, switch):
    """Open this family's installation and record the recipe once for all its installers."""
    metadata = _ensure_error_family(line, switch)
    recipe = samples['recipe']
    migrate_installations(metadata)
    history = metadata.setdefault('installations', [])
    # The installers receive the same sampled recipe. A fresh draw can use the same seed.
    if any(entry is recipe for entry in history):
        return metadata
    history.append(recipe)
    for key in ('magnets', 'bpm_samples'):
        metadata.setdefault(key, {})

    # Keep one description per magnet. Each installer fills in only its own contributions.
    magnets = metadata['magnets']
    for record in samples['magnets'].values():
        for name in record['names']:
            if name not in magnets:
                magnets[name] = dict(category=record['category'], main_order=record['main_order'],
                                     main_is_skew=record['main_is_skew'], alignment={}, field_errors={})
            magnet = magnets[name]
            if magnet.get('girder') is None and record['girder'] is not None:
                magnet['girder'] = record['girder']
            if magnet['main_order'] is None and record['main_order'] is not None:
                magnet.update(main_order=record['main_order'], main_is_skew=record['main_is_skew'])
    return metadata


def _record_offsets(existing, additions, metadata, recipe, *, category=None, bpm=False):
    """Keep the total for each axis and the individual contributions to repeated offsets."""
    for axis, value in deepcopy(additions).items():
        terms = value.get('contributions', [value])
        # The BPM name and axis already index this sample. A single draw is also its total.
        if bpm and 'contributions' in value:
            for term in terms:
                term.pop('element_name', None)
                term.pop('axis', None)
            if len(terms) == 1:
                value = terms[0]
        if recipe is not metadata['installations'][0]:
            for term in terms:
                term.update(source=recipe['source'], seed=recipe['seed'])
                if category is not None:
                    term['category'] = category
        if axis in existing:
            previous = existing[axis]
            value = dict(systematic=previous.get('systematic', 0.) + value['systematic'],
                         random=previous['random'] + value['random'],
                         contributions=previous.get('contributions', [previous]) + terms)
        existing[axis] = value


def compact_alignment(offsets):
    """Store one prescription index when all magnet axes have only a draw from that rule."""
    if not offsets or 'prescription_index' in offsets:
        return offsets
    first = next(iter(offsets.values()))
    for term in offsets.values():
        if not isinstance(term, dict) or term.keys() != {'definition', 'random'}:
            return offsets
        if term['definition'] != first['definition']:
            return offsets
    return dict(prescription_index=first['definition'],
                random={axis: term['random'] for axis, term in offsets.items()})


def expanded_alignment(magnet):
    """Return the full alignment for Python and HTML without changing the line."""
    def expand(term):
        """Fill defaults in sample order, keeping any explicit name or offset."""
        if 'definition' not in term:
            return term.copy()
        category = term.get('category', magnet.get('category'))
        return {'definition': term['definition'], 'name': category, 'systematic': 0., **term}

    offsets = magnet['alignment']
    if 'prescription_index' in offsets:
        return {axis: expand(dict(definition=offsets['prescription_index'], random=draw))
                for axis, draw in offsets['random'].items()}

    alignment = {}
    for axis, value in offsets.items():
        if 'contributions' in value:
            terms = [expand(term) for term in value['contributions']]
            alignment[axis] = {'systematic': 0., **value, 'contributions': terms}
        else:
            alignment[axis] = expand(value)
    return alignment


def _record_alignment(magnet, additions, metadata, recipe, category):
    """Add offsets per axis, then omit zero offsets and names implied by the category."""
    offsets = expanded_alignment(magnet)
    _record_offsets(offsets, additions, metadata, recipe, category=category)
    for value in offsets.values():
        for term in (value, *value.get('contributions', ())):
            if term.get('systematic') == 0.:
                del term['systematic']
            if 'name' in term and term['name'] == term.get('category', magnet['category']):
                del term['name']
    magnet['alignment'] = compact_alignment(offsets)


def _error_knob(line, name, initial=1.):
    """Create a missing error control and preserve an existing control's value."""
    if name not in line.vars:
        line[name] = initial
    return line.env.ref[name]


def _add_alignment(line, name, attr, expression):
    """Add a placement error to the magnet body, preserving the design frame."""
    if attr == 'rot_s_rad':
        attr = 'rot_s_rad_no_frame'
    old = getattr(line.env.ref[name], attr)
    baseline = old._expr if old._expr is not None else old._get_value()
    setattr(line.env.ref[name], attr, baseline + expression)


def install_magnet_misalignment_errors(line, sampled_errors):
    """Install magnet placement. Each SSS sextupole receives its quadrupole motion plus its residual."""
    metadata = _start_error_family(line, sampled_errors, 'on_error_alignment')
    recipe = sampled_errors['recipe']

    env = line.env
    alignment_switch = env.ref['on_error_alignment']
    alignment_factor = alignment_switch * env.ref['on_error_alignment_random']
    systematic_factor = alignment_switch * env.ref['on_error_alignment_systematic']

    # A sextupole may precede its quadrupole in the line. Identify the pairs first.
    sextupoles = {}
    for name, record in sampled_errors['magnets'].items():
        if 'relative_to' in record:
            quad = record['relative_to']
            metadata['magnets'][name]['relative_to'] = quad
            sextupoles.setdefault(quad, []).append(name)

    for record in sampled_errors['magnets'].values():
        category = record['category']
        element_samples = record.get('element_errors', {})
        for name in record['names']:
            sample = element_samples.get(name, record)
            magnet = metadata['magnets'][name]
            _record_alignment(magnet, sample['alignment'], metadata, recipe, category)
            for attr, value in sample['alignment'].items():
                category_switch = _error_knob(line, f'on_error_{category}_{attr}')
                expression = value['random'] * alignment_factor * category_switch
                if value['systematic']:
                    expression += value['systematic'] * systematic_factor * category_switch
                _add_alignment(line, name, attr, expression)
                # Share only this placement term. The survey places the assembly separately.
                for sextupole in sextupoles.get(name, ()):
                    _add_alignment(line, sextupole, attr, expression)


def get_misalignment_error_summary(line):
    """List each installed magnet displacement or roll, including separate draws on the same axis."""
    metadata = line.metadata.get('tuning_errors', {})
    rows = deepcopy(metadata.get('misalignment_error_summary', []))  # Earlier prepared lines
    for name, magnet in metadata.get('magnets', {}).items():
        for axis, value in expanded_alignment(magnet).items():
            for term in value.get('contributions', [value]):
                if 'definition' in term:
                    rows.append(dict(element_name=name, axis=axis, **term))
    return rows


def install_girder_misalignment_errors(line, sampled_errors):
    """Apply a separate girder motion only when explicitly sampled for a non-SSS recipe."""
    if not sampled_errors['girders']:
        return
    metadata = _start_error_family(line, sampled_errors, 'on_error_girder')
    env = line.env
    girder_switch = env.ref['on_error_girder']
    girder_factor = girder_switch * env.ref['on_error_girder_random']
    systematic_factor = girder_switch * env.ref['on_error_girder_systematic']

    # BPM rolls follow this shared motion reference, including later additions.
    girders = metadata.setdefault('girders', {})
    roll_variables = metadata.setdefault('girder_roll_variables', {})
    for support, draws in sampled_errors['girders'].items():
        _record_offsets(girders.setdefault(support, {}), draws, metadata, sampled_errors['recipe'])
        if 'rot_s_rad' not in draws:
            continue
        value = draws['rot_s_rad']
        switch = _error_knob(line, 'on_error_girder_rot_s_rad')
        expression = value['random'] * girder_factor * switch
        if value['systematic']:
            expression += value['systematic'] * systematic_factor * switch
        variable = roll_variables.setdefault(support, f'err_girder_{support}_rot_s_rad')
        if variable in env.vars:
            old = env.ref[variable]
            expression = (old._expr if old._expr is not None else old._get_value()) + expression
        env[variable] = expression

    bpm_variables = get_bpm_alignment_variables(line)
    for record in sampled_errors['magnets'].values():
        support = record['girder']
        if support is None:
            continue
        draws = sampled_errors['girders'].get(support, {})
        for name in record['names']:
            for attr, value in draws.items():
                axis_switch = _error_knob(line, f'on_error_girder_{attr}')
                expression = value['random'] * girder_factor * axis_switch
                if value['systematic']:
                    expression += value['systematic'] * systematic_factor * axis_switch
                _add_alignment(line, name, attr, expression)
        bpm = 'bpm_' + record['names'][0]
        if support in roll_variables and 'rot_s_rad' in bpm_variables.get(bpm, {}):
            env[f'err_{bpm}_girder_roll'] = env.ref[roll_variables[support]]


# Convert field errors to Xsuite strengths and attach them to the magnet.

def relative_coefficient(units, n, main_order, reference_radius):
    """Convert a harmonic in 10⁻⁴ units at the reference radius [m] to a factor on the main strength.

    Both n and main_order use Xsuite indexing (0 for dipole, 1 for quadrupole).
    """
    return (1e-4 * units * reference_radius**(main_order - n)
            * factorial(n) / factorial(main_order))


def _element_length(line, name):
    """Return the element length [m], using the inherited factor of one when length is absent."""
    elem_tt = line[name].get_table()
    if 'length' not in elem_tt.name:
        return 1.0
    return float(elem_tt.rows['length'].value[0])


def field_reference(term):
    """Choose the reference; external B_ref applies only to bN/aN inputs."""
    if term['error_type'].startswith(('b', 'a')) and term['B_ref'] is not None:
        return 'external'
    if term['error_category'] == 'absolute':
        return 'absolute'
    return term['reference']


def _field_conversion_radius(term, main_order):
    """Require a radius only when converting a field harmonic between different orders."""
    radius = term['reference_radius']
    if radius is not None or term['error_type'].startswith('k'):
        return radius
    _, _, _, order = _parse_field_error_type(term['error_type'])
    reference_order = 0 if term['B_ref'] is not None else main_order
    if order == reference_order:
        return 1.  # The radius is raised to the zeroth power in this conversion.
    raise ValueError(f"{term['error_type']} needs reference_radius in metres "
                     "in the field defaults, group, harmonic or element override")


def external_field_rigidity(line):
    """Signed beam rigidity [T m] used to convert an external B_ref."""
    particle = line.particle_ref
    if particle is not None and particle.q0 != 0 and particle.p0c[0] > 0:
        rigidity = float(particle.p0c[0]) / c / float(particle.q0)
        if rigidity != 0 and isfinite(rigidity):
            return rigidity
    raise ValueError('B_ref field errors require a reference particle with positive momentum '
                     'and nonzero charge giving a finite, nonzero magnetic rigidity')


def _relative_coefficients(setting, random, order, main_order, radius):
    """Convert the systematic value and one draw to ratios of the main strength."""
    systematic = setting['systematic']
    if setting['error_type'].startswith('k'):
        scale = 1e-4 if setting['units'] == '1e-4' else 1.
        return scale * systematic, scale * random
    if setting['units'] == '1e-4':
        return (relative_coefficient(systematic, order, main_order, radius),
                relative_coefficient(random, order, main_order, radius))
    factor = factorial(order) / factorial(main_order) * radius**(main_order - order)
    return systematic * factor, random * factor


def field_error_coefficients(line, name, term, main_order, initial):
    """Convert a prepared term to relative-array or integrated-array coefficients.

    Live and initial references use the same design component. Live references
    follow the nominal main excitation. Absolute terms and external B_ref
    do not require nonzero nominal excitation.
    """
    kind, normal_skew, _, order = _parse_field_error_type(term['error_type'])
    reference = field_reference(term)
    radius = _field_conversion_radius(term, main_order)
    relative_array = reference == 'live'

    if reference in ('live', 'initial'):
        if relative_array:
            if main_order is None:
                raise main_order_error(name)
            reference_order = main_order
            reference_strength = initial['strength']
        elif initial is not None and initial.get('initial_strength', initial['strength']) != 0.:
            reference_order = initial['order']
            reference_strength = initial.get('initial_strength', initial['strength'])
        else:
            return dict(status='skipped_no_main_field', order=order, skew=normal_skew == 's')
        fixed, drawn = _relative_coefficients(term, term['random'], order, reference_order, radius)
        if not relative_array:
            fixed *= reference_strength
            drawn *= reference_strength
    else:
        scale = 1e-4 if term['units'] == '1e-4' else 1.
        integrated = term['integrated']
        if integrated is None:
            integrated = initial['integrated'] if initial is not None else type(line.get(name)).__name__ == 'Multipole'
        length = 1. if integrated else _element_length(line, name)
        if kind in ('a', 'b'):
            brho = external_field_rigidity(line)
            factor = term['B_ref'] * factorial(order) / (brho * radius**order)
        else:
            factor = 1.
        fixed = scale * term['systematic'] * factor * length
        drawn = scale * term['random'] * factor * length
        reference_order = initial['order'] if initial is not None else main_order
        reference_strength = None

    return dict(status='applied', order=order, skew=normal_skew == 's',
                relative_array=relative_array, systematic=fixed, random=drawn,
                reference_order=reference_order, reference_strength=reference_strength,
                reference=reference)


def _existing_relative_fields(line, name):
    """Capture equivalent integrated fields, preserving native quality expressions."""
    element = line.get(name)
    original = {}
    relative_fields = set()
    for array_name in ('knl', 'ksl', 'knl_rel', 'ksl_rel'):
        for order, value in enumerate(getattr(element, array_name)):
            ref = getattr(line.ref[name], array_name)[order]
            original[ref] = ref._expr if ref._expr is not None else float(value)
            if array_name.endswith('_rel') and (value != 0. or ref._expr is not None):
                relative_fields.add(ref)
    if not relative_fields:
        return []

    # Preserve the input's actual native reference, including its normal/skew choice.
    array = line.ref[name].ksl if element.main_is_skew else line.ref[name].knl
    main_order = int(element.main_order)
    saved = line.metadata['nominal_fields'].get(name, {})
    key = f'{"ksl" if element.main_is_skew else "knl"}_{main_order}'
    variable = nominal_component_name(saved, key)
    nominal = line.ref[variable] if variable is not None else _capture_field_expression(array[main_order], original)
    contributions = []
    for absolute, relative in (('knl', 'knl_rel'), ('ksl', 'ksl_rel')):
        for order in range(max(len(getattr(element, absolute)), len(getattr(element, relative)))):
            field = getattr(line.ref[name], absolute)[order]
            quality = getattr(line.ref[name], relative)[order]
            if field not in original and quality not in relative_fields:
                continue
            expression = _capture_field_expression(original.get(field, 0.), original)
            if quality in relative_fields:
                coefficient = _capture_field_expression(original[quality], original)
                contribution = nominal * coefficient
                # Plain + retains a bare variable reference; its += would freeze the value.
                expression = expression + contribution
            contributions.append((absolute, order, expression))
    return contributions


def _prepare_main_fields(line, magnets):
    """Capture the clean excitation of every magnet before any new field is attached."""
    env = line.env
    main_fields = {}
    live_multipole_fields = {}
    existing_relative = {}
    relative_elements = []

    for name, group, fields in magnets:
        order = group['order']
        element = line.get(name)
        saved = remember_main_field(line, name, order)
        references = {field_reference(term) for terms in fields.values() for term in terms}
        needs_main = 'live' in references or 'initial' in references
        if needs_main and saved is None:
            raise ValueError(f'No saved nominal field for {name!r}; reload the nominal model before adding relative errors')

        if group['kind'] == 'Multipole':
            if 'live' in references and order is None:
                raise main_order_error(name)
            if saved is None or not saved['fields_installed']:
                contributions = _existing_relative_fields(line, name)
                if contributions:
                    existing_relative[name] = contributions
            if order is not None:
                env[name].main_order = order
        elif hasattr(element, 'knl_rel'):
            relative_elements.append(name)

        if hasattr(element, 'main_is_skew'):
            env[name].main_is_skew = group['main_is_skew']
        main_fields[name] = main_field(line, name, order, require_order=needs_main)
        if group['kind'] == 'Multipole' and 'live' in references:
            # A Multipole stores the main field and added errors in the same arrays.
            live_multipole_fields[name] = main_field_expression(line, name)

    # Move existing Multipole quality terms to integrated arrays using their original excitation.
    for name, contributions in existing_relative.items():
        highest_order = max(order for array_name, order, expression in contributions)
        if len(line[name].knl) <= highest_order:
            line.extend_knl_ksl(order=highest_order, element_names=[name])
        for array_name in ('knl_rel', 'ksl_rel'):
            for order in range(len(getattr(line.get(name), array_name))):
                getattr(env.ref[name], array_name)[order] = 0.
        for array_name, order, expression in contributions:
            getattr(env.ref[name], array_name)[order] = expression

    # Keep the original allocation for newly sampled live-relative terms.
    if relative_elements:
        line.extend_knl_rel_ksl_rel(order=4, element_names=relative_elements)

    return main_fields, live_multipole_fields


_FIELD_SETTING_NAMES = {
    'definition': 'prescription_index',
    'name': 'prescription_name',
    'error_type': 'harmonic',
    'reference_radius': 'reference_radius_m',
}
_FIELD_INPUT_NAMES = {new: old for old, new in _FIELD_SETTING_NAMES.items()}


def field_setting_record(setting):
    """Use the current metadata names for a sampled term or an older saved setting."""
    return {_FIELD_SETTING_NAMES.get(key, key): value for key, value in setting.items()}


def _field_input(setting):
    """Keep the existing field calculation and Python summary names."""
    if 'harmonic' not in setting:
        return setting
    return {_FIELD_INPUT_NAMES.get(key, key): value for key, value in setting.items()}


def _field_setting_key(setting):
    """Match identical field settings, including the beam and aperture signs, across installations."""
    return json.dumps(setting, sort_keys=True, default=float)


def _store_field_term(entry, settings, indices):
    """Separate an individual draw and any exceptions from the shared harmonic settings."""
    setting = entry.copy()
    draw = dict(random=setting.pop('random'))
    if 'signs' in setting:
        # The frame conversion is a sign. Keep a separate source value only for a modified draw.
        source = setting.pop('source_random')
        if source != draw['random'] * setting['signs']['random_factor']:
            draw['source_random'] = source
    status = setting.pop('status')
    if status == 'applied':
        for key in ('reference_strength', 'systematic_integrated', 'random_integrated'):
            if key in setting:
                draw[key] = setting.pop(key)
    else:
        draw['status'] = status

    key = _field_setting_key(setting)
    if key not in indices:
        indices[key] = len(settings)
        settings.append(field_setting_record(deepcopy(setting)))
    return dict(setting=indices[key], **draw)


def expanded_field_errors(metadata, magnet):
    """Restore integrated strengths at installation for the Python and HTML reports."""
    def expand(draw):
        """Keep skipped terms, explicit strengths and older inline records intact."""
        if 'setting' not in draw or 'systematic_integrated' in draw or 'status' in draw:
            return draw.copy()
        setting = _field_input(metadata['field_settings'][draw['setting']])
        strength = draw.get('reference_strength', magnet['field_reference_strength'])
        main_order = magnet['main_order']
        _, _, _, order = _parse_field_error_type(setting['error_type'])
        radius = _field_conversion_radius(setting, main_order)
        fixed, random = _relative_coefficients(setting, draw['random'], order, main_order, radius)
        return dict(draw, reference_strength=strength, systematic_integrated=fixed * strength,
                    random_integrated=random * strength)

    return {harmonic: [expand(draw) for draw in draws]
            for harmonic, draws in magnet['field_errors'].items()}


def _field_term(metadata, record):
    """Read one contribution from a compact line or an earlier line with inline settings."""
    if 'setting' not in record:
        return _field_input(record)
    term = dict(_field_input(metadata['field_settings'][record['setting']]), **record)
    del term['setting']
    term.setdefault('status', 'applied')
    if 'signs' in term:
        term.setdefault('source_random', term['random'] * term['signs']['random_factor'])
    return term


def install_magnet_field_errors(line, sampled_errors):
    """Add sampled harmonics and record their installed strengths on each magnet.

    The recipe selects a live or initial main strength, an external B_ref, or an absolute normalized strength.
    Call get_field_error_summary(line) to inspect the installed contributions.
    """
    _check_field_references(line, sampled_errors)
    error_metadata = _start_error_family(line, sampled_errors, 'on_error_field')
    recipe = sampled_errors['recipe']
    env = line.env
    field_factor = env.ref['on_error_field']
    random_switch = env.ref['on_error_field_random']
    systematic_switch = env.ref['on_error_field_systematic']
    magnets = list(_magnets_with_field_errors(sampled_errors))
    if not magnets:
        return
    main_fields, live_multipole_fields = _prepare_main_fields(line, magnets)
    settings = error_metadata.setdefault('field_settings', [])
    indices = {_field_setting_key(_field_input(setting)): i for i, setting in enumerate(settings)}

    for name, group, fields in magnets:
        category = sampled_errors['magnets'][group['names'][0]]['category']
        main_order = group['order']
        magnet = error_metadata['magnets'][name]

        origin = {}
        if recipe is not error_metadata['installations'][0]:
            origin = dict(source=recipe['source'], seed=recipe['seed'], category=category)
        for harmonic, harmonic_terms in fields.items():
            stored = magnet['field_errors'].setdefault(harmonic, [])
            for term in harmonic_terms:
                coefficients = field_error_coefficients(
                    line, name, term, main_order, main_fields[name])
                entry = dict(term, status=coefficients['status'], **origin)
                if main_order is None:
                    # A later model declaration must not relabel an earlier absolute error.
                    entry.update(main_order=None, main_harmonic=None)
                if coefficients['status'] != 'applied':
                    stored.append(_store_field_term(entry, settings, indices))
                    continue

                # Store live relative terms in knl_rel/ksl_rel where available.
                # A generic Multipole uses its saved main expression in knl/ksl.
                array_index = coefficients['order']
                is_skew = coefficients['skew']
                array_name = 'ksl' if is_skew else 'knl'
                relative = coefficients['relative_array']
                live_multipole = relative and name in live_multipole_fields
                if relative and not live_multipole:
                    array_name += '_rel'
                    if len(line[name].knl_rel) <= array_index:
                        line.extend_knl_rel_ksl_rel(order=array_index, element_names=[name])
                elif len(line[name].knl) <= array_index:
                    line.extend_knl_ksl(order=array_index, element_names=[name])
                strength_array = getattr(env.ref[name], array_name)

                # Independent random/systematic switches multiply the two sampled coefficients.
                systematic_coefficient = coefficients['systematic']
                random_coefficient = coefficients['random']
                error_expression = (systematic_coefficient * systematic_switch
                                    + random_coefficient * random_switch)
                if live_multipole:
                    error_expression = live_multipole_fields[name] * error_expression
                harmonic_switch = _error_knob(line, f'on_error_{category}_{harmonic}')
                suffix = 's' if is_skew else ''
                order_switch = _error_knob(line, f'on_error_field_k{array_index}{suffix}')
                error_expression *= field_factor * harmonic_switch
                error_expression *= order_switch
                if term.get('switch'):
                    error_expression *= _error_knob(line, term['switch'])
                strength_array[array_index] += error_expression

                entry['target_array'] = array_name
                strength = coefficients['reference_strength']
                if strength is None or coefficients['reference_order'] != magnet['main_order']:
                    # The shared reference cannot recover a different order, length or rigidity.
                    factor = strength if relative else 1.
                    entry.update(reference_strength=strength,
                                 systematic_integrated=systematic_coefficient * factor,
                                 random_integrated=random_coefficient * factor)
                else:
                    shared = magnet.setdefault('field_reference_strength', strength)
                    if strength != shared:
                        entry['reference_strength'] = strength
                stored.append(_store_field_term(entry, settings, indices))

        saved = line.metadata.get('nominal_fields', {}).get(name)
        if saved is not None and group['kind'] == 'Multipole':
            saved['fields_installed'] = True


def get_field_error_summary(line):
    """List each applied or skipped harmonic with its reference and strength at installation."""
    metadata = line.metadata.get('tuning_errors', {})
    rows = deepcopy(metadata.get('field_error_summary', []))  # Earlier prepared lines
    for name, magnet in metadata.get('magnets', {}).items():
        order = magnet['main_order']
        prefix = 'a' if magnet['main_is_skew'] else 'b'
        main = f'{prefix}{order + 1}' if order is not None else None
        for terms in expanded_field_errors(metadata, magnet).values():
            for record in terms:
                term = _field_term(metadata, record)
                if 'status' not in term:
                    continue  # Already included in the earlier summary.
                row = dict(element_name=name, main_order=order, main_harmonic=main)
                for key, value in term.items():
                    if key not in ('random_sigma', 'switch', 'systematic_sign', 'truncation'):
                        row[key] = deepcopy(value)
                row['reference'] = field_reference(term)
                rows.append(row)
    return rows


def _sextupole_trim_selection(line, response, magnets_by_family, exclusions, check_only):
    """Match physical sextupoles to a calibration family and an installed coupling knob."""
    table = line.get_table()
    parents = dict(zip(table.env_name, table.parent_name))
    excluded = {parents.get(name) or name for name in exclusions}
    assignments = _by_element(magnets_by_family)
    selected = {}
    for family, calibration in response['families'].items():
        if not calibration.get('harmonics'):
            continue
        selection = dict(magnet_categories=response['magnet_categories'],
                         family_pattern=calibration['family_pattern'])
        for member in select_error_elements(selection, magnets_by_family, assignments):
            name = parents.get(member) or member
            if name in excluded:
                continue
            if name in selected and selected[name][0] != family:
                raise ValueError(f'Two trim calibrations select {name}')
            selected[name] = (family, assignments[member]['category'])
    if not selected:
        return []

    coupling = line.metadata.get('correction_knobs', {}).get('coupling', {})
    if coupling and coupling['units'] != 'm^-1':
        raise ValueError('Trim fields require integrated coupling knobs in m^-1')
    if not check_only:
        if not coupling:
            raise ValueError('Install integrated skew-quadrupole coupling knobs before their trim fields')
        _coupling_switch_factor(line)
    knobs = {}
    legacy_coils = 'magnet_groups' in coupling and 'element_groups' not in coupling
    for group, knob in zip(knob_magnet_groups(line, coupling), coupling.get('knobs', []), strict=True):
        for name in group:
            if name in selected:
                if name in knobs or (legacy_coils and len(group) != 1):
                    raise ValueError(f'Expected an unambiguous coupling trim for {name}')
                knobs[name] = knob

    nominal_fields = line.metadata.get('nominal_fields', {})
    pending_sextupoles = set(table.rows.match(element_type='Sextupole').env_name) if check_only else set()
    magnets = []
    for name, (family, category) in selected.items():
        field = main_field(line, name, require_order=True)
        if not isinstance(line.get(name), xt.Sextupole) or field['is_skew'] or line[name].length <= 0:
            raise ValueError(f'Trim calibration requires a normal sextupole with positive length: {name}')
        knob = knobs.get(name)
        if knob is None and name in pending_sextupoles:
            # The constructor can check the recipe before installing this sextupole's trim.
            knob = f'dk1sl_coupling_{name}'
        elif knob is None or knob not in line.vars:
            raise ValueError(f'Missing installed coupling knob for {name}')
        if name not in nominal_fields and has_installed_field_errors(line, name):
            raise ValueError(f'No saved nominal field for {name!r}; reload the nominal lattice')
        magnets.append((name, family, category, knob))
    return magnets


def _coupling_switch_factor(line):
    """A coil follows its coupling knob directly or through the same named switch."""
    switches = line.metadata.get('correction_knobs', {}).get('switches', {})
    name = switches.get('coupling', 'on_coupling_corr')  # Earlier saved lattices used this switch.
    if name is None:
        return 1.
    if name not in line.vars:
        raise ValueError(f'Missing coupling switch {name} for the skew-trim coil')
    return line.ref[name]


def _coupling_trim(line, name, knob):
    """Return the signed, weighted integrated skew trim applied to this sextupole."""
    record = line.metadata['correction_knobs']['coupling']
    sign, weight = record.get('coefficients', {}).get(str(line.ref[name].ksl[1]), (1, None))
    strength = line.ref[knob]
    if sign != 1:
        strength = sign * strength
    if weight is not None:
        strength = strength * line.ref[weight]
    return strength


def _trim_output_limit(limits, intercept):
    """Native serializable clamp, with an exact value at zero current."""
    low, high = limits
    if low >= high:
        raise ValueError('Trim limits must be in increasing order')
    points = [low, intercept, high] if low < intercept < high else [low, high]
    return xt.FunctionPieceWiseLinear(x=points, y=points)


def _trim_excitation(line, name, excitation=None):
    """Capture the clean sextupole excitation and length without a dependency cycle."""
    original = {}
    for attr in ('k2', 'length'):
        ref = getattr(line.ref[name], attr)
        original[ref] = ref._expr if ref._expr is not None else float(getattr(line[name], attr))
    if excitation is not None:
        k2 = line.ref[name].k2
        source = line.ref[excitation]
        # Older prepared lines drive k2 directly from this calibration variable.
        stored = source._expr if source._expr is not None else source._value
        if original[k2] != source and original[k2] != stored:
            raise ValueError(f'{name}: skew-trim excitation differs from the host k2')
        original[k2] = source
    main = _capture_field_expression(main_field_expression(line, name), original)
    length = _capture_field_expression(line.ref[name].length, original)
    return main, length


_TRIM_TARGETS = {'b1': ('knl', 0, 'on_error_field_k0'),
                 'a4': ('ksl', 3, 'on_error_field_k3s')}


def _trim_coefficients(line, prefix, family, fits, current, main, length, rigidity, limit):
    """Evaluate the bounded relative coefficients for this magnet's trim current."""
    u = line.functions[prefix + '_current'](line.ref[current])
    G = line.functions.abs(rigidity * main / (2 * length))
    # ceil(G) distinguishes exactly zero from every positive field.
    zero_main = line.functions[prefix + '_zero'](1 - line.functions.ceil(G))
    for harmonic, fit in fits.items():
        if harmonic == 'b1':
            coefficient = sum(value * u**power for power, value in fit.items())
        else:  # a4
            coefficient = fit['slope'] * (limit * u) / (G + zero_main) + fit['offset']
        yield harmonic, (1 - zero_main) * line.functions[f'{prefix}_{family}_{harmonic}'](coefficient)


def _prepare_trim_fits(response, families):
    """Read each selected family's b1 and a4 calibration and build its bounded Xsuite response functions."""
    limit = response['response_current_limit_A']
    fits = {}
    clamps = {'current': xt.FunctionPieceWiseLinear(x=[-limit, 0., limit], y=[-1., 0., 1.]),
              'zero': xt.FunctionPieceWiseLinear(x=[0., 1.], y=[0., 1.])}
    for family in families:
        fits[family] = {}
        for harmonic, settings in response['families'][family]['harmonics'].items():
            coefficients = settings['coefficients']
            if harmonic == 'b1':
                if any(not str(power).isdecimal() for power in coefficients):
                    raise ValueError('b1 polynomial powers must be nonnegative integers')
                fit = {int(power): float(value) for power, value in coefficients.items()}
                intercept = fit.get(0, 0.)
            elif harmonic == 'a4':
                fit = {key: float(coefficients[key]) for key in ('slope', 'offset')}
                intercept = fit['offset']
            else:
                raise ValueError(f'Sextupole trim calibration supports b1 and a4, got {harmonic!r}')
            fits[family][harmonic] = fit
            clamps[f'{family}_{harmonic}'] = _trim_output_limit(settings['limits'], intercept)
    return fits, clamps


def _trim_calibration(calibration):
    """Read the gradient in older recipes and saved lines under its current name."""
    if 'skew_gradient_per_amp' in calibration and 'skew_gradient_per_ampere' not in calibration:
        calibration = calibration.copy()
        calibration['skew_gradient_per_ampere'] = calibration.pop('skew_gradient_per_amp')
    return calibration


def _trim_variable_names(prefix, name, harmonics):
    """Name the current, host excitation and calibrated harmonics for one sextupole."""
    variables = dict(current_A=f'{prefix}_current_{name}', excitation=f'{prefix}_k2_{name}')
    for harmonic in harmonics:
        variables[harmonic] = f'{prefix}_{harmonic}_{name}'
    return variables


def expanded_trim_model(model):
    """Restore the variable names for cell 10 and the report. Older records already include them."""
    if 'variable_prefix' not in model:
        return model
    expanded = model.copy()
    prefix = expanded.pop('variable_prefix')
    families = model['calibration']['families']
    elements = []
    for row in model['elements']:
        harmonics = families[row['calibration_family']]['harmonics']
        variables = _trim_variable_names(prefix, row['element_name'], harmonics)
        elements.append(dict(row, **variables))
    expanded['elements'] = elements
    return expanded


def compact_trim_model(model):
    """Convert an older installation only when its full records can be recovered exactly."""
    if 'variable_prefix' in model or not model.get('elements'):
        return model
    first = model['elements'][0]
    prefix, separator, _ = first.get('current_A', '').partition('_current_')
    if not separator:
        return model
    compact = model.copy()
    rows = compact.pop('elements')
    compact['variable_prefix'] = prefix
    keys = ('element_name', 'calibration_family', 'category', 'knob')
    try:
        compact['elements'] = [{key: row[key] for key in keys} for row in rows]
        return compact if expanded_trim_model(compact) == model else model
    except KeyError:
        return model  # An older layout may lack the category or the family calibration.


def _installed_trim_responses(line, magnets, response, rigidity, fits, clamps):
    """Verify the saved calibration and live connections before reusing a coil."""
    metadata = line.metadata.get('tuning_errors', {})
    selected = {name for name, _, _, _ in magnets}
    installed = {}
    for key in ('sextupole_trim_errors', 'corrector_induced_fields'):
        for model in metadata.get(key, []):
            for row in expanded_trim_model(model)['elements']:
                name = row['element_name']
                if name not in selected:
                    continue
                if name in installed:
                    raise ValueError(f'Multiple recorded skew-trim responses for {name}')
                installed[name] = model, row

    # A saved expression without its calibration record cannot be safely duplicated.
    for key in line.vars.keys():
        match = re.fullmatch(r'trim_error_\d+_(current|b1|a4)_(.+)', key)
        if match and match[2] in selected:
            component, name = match.groups()
            field = 'current_A' if component == 'current' else component
            if name not in installed or installed[name][1].get(field) != key:
                raise ValueError(f'Skew-trim variable {key} has no matching calibration record for {name}')
    saved = {}
    checked_clamps = set()
    for name, family, category, knob in magnets:
        if name not in installed:
            continue
        model, row = installed[name]
        calibration = _trim_calibration(model.get('calibration', {}))
        settings = calibration.get('families', {}).get(family, {})
        harmonics = response['families'][family]['harmonics']
        common = ('reference_radius', 'skew_gradient_per_ampere', 'response_current_limit_A')
        if (row.get('calibration_family') != family or row.get('knob') != knob or
                row.get('category') != category or model.get('reference_rigidity_T_m') != rigidity or
                any(calibration.get(key) != response[key] for key in common) or
                settings.get('harmonics') != harmonics):
            raise ValueError(f'Skew-trim calibration or coupling knob conflicts with the saved response for {name}')
        current = row['current_A']
        main, length = _trim_excitation(line, name, row.get('excitation'))
        if current not in line.vars or knob not in line.vars:
            raise ValueError(f'Skew-trim current or coupling knob is missing for {name}')
        expected_current = (rigidity * _coupling_switch_factor(line) * _coupling_trim(line, name, knob)
                            / (response['skew_gradient_per_ampere'] * length))
        if line.ref[current]._expr != expected_current:
            raise ValueError(f'Skew-trim current {current} conflicts with the calibration for {name}')
        prefix = current.removesuffix('_current_' + name)
        for suffix in ['current', 'zero', *(f'{family}_{harmonic}' for harmonic in harmonics)]:
            key = f'{prefix}_{suffix}'
            if key in checked_clamps:
                continue
            actual = line.functions._value._funcs.get(key)
            expected = clamps[suffix]
            if (not isinstance(actual, xt.FunctionPieceWiseLinear) or
                    not np.array_equal(actual.x, expected.x) or not np.array_equal(actual.y, expected.y)):
                raise ValueError(f'Skew-trim response function {key} conflicts with the calibration for {name}')
            checked_clamps.add(key)
        # The saved polynomial may use a different term order from the requested YAML.
        saved_fits = fits[family].copy()
        if 'b1' in saved_fits:
            powers = settings['harmonics']['b1']['coefficients']
            saved_fits['b1'] = {int(power): float(value) for power, value in powers.items()}
        coefficients = _trim_coefficients(line, prefix, family, saved_fits, current,
                                          main, length, rigidity, response['response_current_limit_A'])
        for harmonic, expected in coefficients:
            variable = row.get(harmonic)
            field, order, switch = _TRIM_TARGETS[harmonic]
            controls = ('on_error_field', 'on_error_field_systematic',
                        f'on_error_{category}_{harmonic}', switch)
            factor = relative_coefficient(1., order, 2, response['reference_radius'])
            if (variable not in line.vars or len(getattr(line[name], field)) <= order
                    or line.ref[variable]._expr != expected):
                raise ValueError(f'Skew-trim {harmonic} is disconnected from {name}')
            target = getattr(line.ref[name], field)[order]
            expression, _ = _custom_layers(line, target)
            if not _has_additive_knob(target, line.ref[variable], factor, main,
                                      *(line.ref[control] for control in controls), expression=expression):
                raise ValueError(f'Skew-trim {harmonic} is disconnected from {name}')
        saved[name] = row
    return saved


def install_sextupole_trim_errors(line, error_definitions, magnets_by_family, *, check_only=False):
    """Connect the calibrated b1 and a4 field errors to sextupole coupling knobs and return their records.

    A read-only check can include a planned coupling knob. Installation uses the
    existing individual coupling knobs and creates the field-error switches it needs.
    """
    if error_definitions.get('CORRECTOR_INDUCED_FIELDS'):
        raise ValueError('Use SKEW_TRIM_COIL_INDUCED_ERRORS for the sextupole skew-trim calibration')
    section = 'SKEW_TRIM_COIL_INDUCED_ERRORS'
    if section not in error_definitions:
        section = 'SEXTUPOLE_TRIM_RESPONSE'  # Earlier name for the same calibration.
    response = error_definitions.get(section)
    if not response:
        return []
    response = _trim_calibration(response)
    magnets = _sextupole_trim_selection(line, response, magnets_by_family,
                                        error_definitions.get('EXCLUDED_ELEMENTS', []), check_only)
    if not magnets:
        return []

    limit = response['response_current_limit_A']
    gradient_per_ampere = response['skew_gradient_per_ampere']
    radius = response['reference_radius']
    check_reference_radius(radius, f'{section}.reference_radius')
    if not (limit > 0 and gradient_per_ampere != 0):
        raise ValueError('Trim calibration needs a positive current limit and nonzero gradient per ampere')

    if line.particle_ref is None:
        raise ValueError('Skew-trim calibration requires a reference particle to calculate magnetic rigidity')
    rigidity = float(line.particle_ref.p0c[0] / c / line.particle_ref.q0)
    # Normalize integer coefficient keys for comparison with saved JSON.
    calibration = json.loads(json.dumps(response))
    families = {family for _, family, _, _ in magnets}
    fits, clamps = _prepare_trim_fits(response, families)

    records = _installed_trim_responses(line, magnets, calibration, rigidity, fits, clamps)
    selection_order = [name for name, _, _, _ in magnets]
    magnets = [magnet for magnet in magnets if magnet[0] not in records]
    if not magnets or check_only:
        return [records[name] for name in selection_order if name in records]

    # Xsuite line.copy() shares nested metadata. Keep each line's new connections local.
    metadata = line.metadata.get('tuning_errors', {}).copy()
    migrate_installations(metadata)
    metadata['sextupole_trim_errors'] = list(metadata.get('sextupole_trim_errors', []))
    line.metadata['tuning_errors'] = metadata
    _ensure_error_family(line, 'on_error_field')
    line.metadata['nominal_fields'] = line.metadata.get('nominal_fields', {}).copy()
    # Functions belong to the environment and may also be in use on another line.
    prefixes = [int(match[1]) for key in line.functions._value._funcs
                if (match := re.fullmatch(r'trim_error_(\d+)_current', key))]
    prefix = f'trim_error_{max(prefixes, default=-1) + 1}'
    env = line.env
    switched_rigidity = rigidity * _coupling_switch_factor(line)
    field_factor = env.ref['on_error_field'] * env.ref['on_error_field_systematic']
    needed = {'current', 'zero'}
    for _, family, _, _ in magnets:
        needed.update(f'{family}_{harmonic}' for harmonic in fits[family])
    for suffix in needed:
        line.functions[f'{prefix}_{suffix}'] = clamps[suffix]
    extend = [name for name, family, _, _ in magnets if 'a4' in fits[family] and len(line[name].ksl) <= 3]
    if extend:
        line.extend_knl_ksl(order=3, element_names=extend)

    elements = []
    for name, family, category, knob in magnets:
        remember_main_field(line, name)
        element = dict(element_name=name, calibration_family=family, category=category, knob=knob)
        elements.append(element)
        record = dict(element, **_trim_variable_names(prefix, name, fits[family]))
        current_name = record['current_A']
        # Capture the host excitation for the fit. Reading k2 through the fitted field would create a cycle.
        excitation = record['excitation']
        k2 = env.ref[name].k2
        env[excitation] = k2._expr if k2._expr is not None else k2._value
        main, length = _trim_excitation(line, name, excitation)
        env[current_name] = switched_rigidity * _coupling_trim(line, name, knob) / (gradient_per_ampere * length)
        for harmonic, coefficient in _trim_coefficients(line, prefix, family, fits[family], current_name,
                                                        main, length, rigidity, limit):
            field, order, order_switch = _TRIM_TARGETS[harmonic]
            variable = record[harmonic]
            env[variable] = coefficient
            strength = relative_coefficient(1., order, 2, radius) * env.ref[variable] * main
            strength *= field_factor * _error_knob(line, f'on_error_{category}_{harmonic}')
            getattr(env.ref[name], field)[order] += strength * _error_knob(line, order_switch)
        records[name] = record

    # Save calibration powers as JSON keys so metadata survives a round trip exactly.
    metadata['sextupole_trim_errors'].append(dict(
        calibration=calibration, reference_rigidity_T_m=rigidity,
        variable_prefix=prefix, elements=elements))
    return [records[name] for name in selection_order]


def print_trim_selection_counts(error_definitions, trim_summary):
    """Include calibration families with zero connected sextupoles."""
    for section in ('SKEW_TRIM_COIL_INDUCED_ERRORS', 'SEXTUPOLE_TRIM_RESPONSE'):
        if section in error_definitions:
            counts = Counter(row['calibration_family'] for row in trim_summary)
            for family in (error_definitions[section] or {}).get('families', {}):
                print(f'{section}.{family}: {counts[family]} sextupoles')
            return


def install_magnetic_centre_errors(line, sampled_errors):
    """Install equivalent arc-quadrupole b1/a1 centre shifts, without duplicate kicks."""
    metadata = _start_error_family(line, sampled_errors, 'on_error_field')
    env = line.env
    field_factor = env.ref['on_error_field']
    random_switch = env.ref['on_error_field_random']
    systematic_switch = env.ref['on_error_field_systematic']

    for record in sampled_errors['magnets'].values():
        if 'magnetic_centre' not in record:
            continue
        element_samples = record.get('element_errors', {})
        for name in record['names']:
            sample = element_samples.get(name, record)
            centre = sample['magnetic_centre']
            stored = metadata['magnets'][name].setdefault('magnetic_centre', {})
            _record_offsets(stored, centre, metadata, sampled_errors['recipe'])

            b1_switch = _error_knob(line, 'on_error_arc_quadrupole_b1')
            k0_switch = _error_knob(line, 'on_error_field_k0')
            horizontal_offset = (centre['shift_x']['systematic'] * systematic_switch
                                 + centre['shift_x']['random'] * random_switch)
            dx = field_factor * b1_switch * k0_switch * horizontal_offset

            a1_switch = _error_knob(line, 'on_error_arc_quadrupole_a1')
            k0s_switch = _error_knob(line, 'on_error_field_k0s')
            dy = field_factor * a1_switch * k0s_switch * centre['shift_y']['random'] * random_switch
            if centre['shift_y']['systematic']:
                dy += field_factor * a1_switch * k0s_switch * centre['shift_y']['systematic'] * systematic_switch

            _add_alignment(line, name, 'shift_x', dx)
            _add_alignment(line, name, 'shift_y', dy)


def compact_bpm_sample(offsets):
    """Store one YAML prescription per BPM when all axes share a single source."""
    if not offsets or 'random' in offsets:
        return offsets
    first = next(iter(offsets.values()))
    for term in offsets.values():
        # Keep overlapping contributions, later seeds and older unlabelled samples intact.
        if not isinstance(term, dict) or term.keys() != {'definition', 'name', 'systematic', 'random'}:
            return offsets
        if term['definition'] != first['definition'] or term['name'] != first['name']:
            return offsets

    sample = dict(prescription_index=first['definition'], prescription_name=first['name'],
                  random={axis: term['random'] for axis, term in offsets.items()})
    systematic = {axis: term['systematic'] for axis, term in offsets.items() if term['systematic']}
    if systematic:
        sample['systematic'] = systematic
    return sample


def expanded_bpm_sample(sample):
    """Return each axis with its prescription and full residual in metres or radians."""
    if 'prescription_index' not in sample:
        return deepcopy(sample)
    systematic = sample.get('systematic', {})
    return {axis: dict(definition=sample['prescription_index'], name=sample['prescription_name'],
                       systematic=systematic.get(axis, 0.), random=draw)
            for axis, draw in sample['random'].items()}


def _bpm_variable_names(name, sample):
    """Build the standard variable names for the sampled axes of one BPM."""
    axes = sample['random'] if 'prescription_index' in sample else sample
    return {axis: f'err_{name}_{axis}' for axis in axes}


def get_bpm_alignment_variables(line):
    """Return the live readout variable names by BPM and axis, including explicit mappings."""
    metadata = line.metadata.get('tuning_errors', {})
    monitors = {name: _bpm_variable_names(name, sample)
                for name, sample in metadata.get('bpm_samples', {}).items()}
    for name, variables in metadata.get('bpm_alignment_variables', {}).items():
        monitors[name] = variables.copy()
    return monitors


def store_bpm_alignment_variables(metadata, monitors):
    """Keep a BPM's explicit mapping only when its samples cannot reproduce it."""
    samples = metadata.get('bpm_samples', {})
    extra = {name: variables for name, variables in monitors.items()
             if name not in samples or variables != _bpm_variable_names(name, samples[name])}
    if extra:
        metadata['bpm_alignment_variables'] = extra
    else:
        metadata.pop('bpm_alignment_variables', None)


def _bpm_follows_quad_roll(metadata, parent):
    """An arc BPM follows the quadrupole body roll unless a separate girder sets its roll."""
    magnet = metadata.get('magnets', {}).get(parent, {})
    alignment = magnet.get('alignment', {})
    axes = alignment.get('random', alignment)
    return (magnet.get('category') == 'arc_quadrupole' and 'rot_s_rad' in axes
            and not magnet.get('girder'))


def install_bpm_readout_errors(line, sampled_errors):
    """Build BPM readout variables from the parent quadrupole's shifts and the sampled BPM residuals.

    Install the magnet offsets first. Arc BPMs follow the quadrupole's placement and roll.
    get_bpm_alignment() evaluates the resulting readout offsets.
    """
    metadata = _start_error_family(line, sampled_errors, 'on_error_bpm')
    env = line.env
    bpm_switch = env.ref['on_error_bpm']
    bpm_factor = bpm_switch * env.ref['on_error_bpm_random']
    bpm_systematic = bpm_switch * env.ref['on_error_bpm_systematic']
    bpm_variables = get_bpm_alignment_variables(line)
    survey_offsets = metadata.get('survey_bpm_relative_to_parent', {})

    samples = metadata['bpm_samples']
    for name, offsets in sampled_errors['bpm_samples'].items():
        stored = expanded_bpm_sample(samples[name]) if name in samples else {}
        _record_offsets(stored, offsets, metadata, sampled_errors['recipe'], bpm=True)
        samples[name] = compact_bpm_sample(stored)
        parent = name.removeprefix('bpm_')
        variables = bpm_variables.setdefault(name, {})
        for attr, offset in offsets.items():
            variable = variables.get(attr, f'err_{name}_{attr}')
            if attr == 'rot_s_rad' and _bpm_follows_quad_roll(metadata, parent):
                base = env.ref[parent].rot_s_rad_no_frame
            elif attr == 'rot_s_rad':
                support = metadata['magnets'][parent].get('girder')
                motion = f'err_{name}_girder_roll'
                if motion not in env.vars:
                    env[motion] = 0.
                roll_variable = metadata.get('girder_roll_variables', {}).get(support)
                if roll_variable is not None:
                    env[motion] = env.ref[roll_variable]
                base = env.ref[motion]
            else:
                base = getattr(env.ref[parent], attr)
            if variable in survey_offsets:
                # The readout now inherits its parent; keep only the survey motion beyond it.
                base = base + survey_offsets.pop(variable) * env.ref['on_error_survey']
            elif attr in variables:
                old = env.ref[variable]
                base = old._expr if old._expr is not None else old._get_value()
            axis_switch = _error_knob(line, f'on_error_bpm_{attr}')
            expression = base + offset['random'] * bpm_factor * axis_switch
            if offset['systematic']:
                expression += offset['systematic'] * bpm_systematic * axis_switch
            env[variable] = expression
            variables[attr] = variable
    store_bpm_alignment_variables(metadata, bpm_variables)


def install_static_errors(line, error_definitions, magnets_by_family, magnet_bore_mapping, *,
                          errors_path, seed, survey_seed=None):
    """Install static errors and optional survey. Return new samples or None for a reused seed."""
    saved = line.metadata.get('tuning_errors', {})
    migrate_installations(saved)
    source = error_definitions.get('SOURCE', errors_path.name)
    same_recipe = any(r['source'] == source and r['seed'] == seed
                      for r in saved.get('installations', []))
    if same_recipe and all(switch in line.vars for switch in STATIC_ERROR_FAMILY_SWITCHES):
        if bool(saved.get('girders')) != bool(error_definitions.get('GIRDER_MISALIGNMENT_ERRORS')):
            raise ValueError('The saved line uses a different support model. Reload the nominal lattice.')
        print('Reusing the static errors saved with this line.')
        if survey_seed is not None:
            install_survey_misalignments(line, get_survey_seed(errors_path.parent, survey_seed))
        return None
    sampled_errors = sample_errors(
        line, error_definitions, magnets_by_family, seed=seed,
        magnet_bore_mapping=magnet_bore_mapping, recipe_name=errors_path.name)

    # The SSS placement uses only the magnet alignment switch.
    install_magnet_misalignment_errors(line, sampled_errors)
    if sampled_errors['girders']:
        install_girder_misalignment_errors(line, sampled_errors)

    # Field harmonics and magnetic-centre offsets.
    install_magnet_field_errors(line, sampled_errors)
    install_magnetic_centre_errors(line, sampled_errors)

    # Optional correlated placement from the survey. Activate with on_error_survey.
    if survey_seed is not None:
        survey_file = get_survey_seed(errors_path.parent, seed=survey_seed)
        install_survey_misalignments(line, survey_file)

    # Install BPM readout last to include the quadrupole and support offsets.
    install_bpm_readout_errors(line, sampled_errors)
    return sampled_errors


def install_errors(line, errors, magnets_by_family, seed=12345, *, magnet_bore_mapping=None):
    """Sample and add the static errors to the line and return its tuning_errors metadata.

    Calling this again adds another contribution and keeps the current family switch settings.
    Trim-coil fields are connected separately after coupling knobs exist.
    """
    sampled_errors = sample_errors(line, errors, magnets_by_family, seed=seed,
                                  magnet_bore_mapping=magnet_bore_mapping)
    # Check the nominal field references before attaching any mechanical offsets.
    install_magnet_field_errors(line, sampled_errors)
    install_magnet_misalignment_errors(line, sampled_errors)
    install_girder_misalignment_errors(line, sampled_errors)
    install_magnetic_centre_errors(line, sampled_errors)
    install_bpm_readout_errors(line, sampled_errors)
    return line.metadata['tuning_errors']


def get_bpm_alignment(line):
    """Evaluate current knobs for correct_trajectory(monitor_alignment=...).

    Re-evaluate this mapping (and recreate the correction object) after changing
    alignment knobs. Marker transforms do not model a BPM readout offset.
    """
    monitors = get_bpm_alignment_variables(line)
    return {name: {attr: float(line[vname]) for attr, vname in variables.items()}
            for name, variables in monitors.items()}


# Survey-network misalignments

SURVEY_REPOSITORY = 'https://gitlab.cern.ch/be-gm-fp/networkSeeds.git'
SURVEY_REVISION = '57cc8a82d21ba4aed038ea9b6cdb0a2310e1d6fd'


def get_survey_seed(errors_dir, seed):
    """Return a local .coo path, or download a missing CERN seed (0–49) beside the error YAML.

    A path is used directly. A published seed number uses Git and its configured CERN
    credentials on the first download. Cached files can be used offline.
    """
    if isinstance(seed, (str, Path)):
        path = Path(seed).expanduser()
        if not path.is_file():
            raise FileNotFoundError(path)
        return path
    if not isinstance(seed, Integral) or isinstance(seed, bool) or not 0 <= seed < 50:
        raise ValueError('Choose a published survey seed from 0 to 49, or supply a local .coo path')

    folder = Path(errors_dir)
    filename = f'LT50+WIRE180_seed{seed}.coo'
    path = folder / filename
    if path.is_file():
        return path

    folder.mkdir(parents=True, exist_ok=True)
    source = f'{SURVEY_REVISION}:data/5mmStudy/LT50+WIRE180/{filename}'
    with TemporaryDirectory(dir=folder) as temp:
        # A partial clone downloads the file contents only when git show requests this seed.
        subprocess.run(['git', 'clone', '--quiet', '--filter=blob:none', '--no-checkout',
                        SURVEY_REPOSITORY, temp], check=True)
        downloaded = Path(temp) / filename
        with downloaded.open('wb') as output:
            subprocess.run(['git', '-C', temp, 'show', source], stdout=output, check=True)
        try:
            path.hardlink_to(downloaded)
        except FileExistsError:
            pass  # Another process already supplied the local file.
    return path


# Source: CERN networkSeeds, tools/simulated_placement.py at SURVEY_REVISION.
# Keep the matrix and Placement class together for comparison with the upstream file.
M = np.array([[-1.0, 0, 0], [0, 0, 1], [0, 1, 0]])                      # ccs = M @ survey; det +1


class Placement:
    """Simulated placement with one seed of the survey network. true, est: true and estimated positions of the wall
    references, (N, 3) each [m, CCS]. radius: the fitting radius [m]."""

    def __init__(self, true, est, radius=50.0):
        self.true, self.est, self.radius = np.asarray(true, float), np.asarray(est, float), radius

    @classmethod
    def read_coo(cls, path, radius=50.0):
        """The seed of a .coo file. The file holds X Y Z = estimated and DX DY DZ [mm] = estimated - true. Stations
        are left out."""
        fields = [('name', 'U64')] + [(f'v{k}', 'f8') for k in range(12)]
        a = np.fromregex(path, r'(?m)^ (\S+)' + r'\s*([-+]?\d+\.\d+)' * 12, fields)        # the columns can touch
        v = np.column_stack([a[f'v{k}'] for k in range(12)])[np.char.find(a['name'], 'STATION') < 0]
        return cls(v[:, :3] - v[:, 9:] * 1e-3, v[:, :3], radius)

    @staticmethod
    def pose(X, Y, Z, theta, phi, psi):
        """P of a survey row (the element entrance): P = [[M E, M v], [0, 1]], v = (X, Y, Z), E = Ry(theta) Rx(-phi)
        Rz(psi) (the survey orientation; in xsuite E_matrix, with the columns ex, ey, ez)."""
        (ct, cp, cs), (st, sp, ss) = np.cos([theta, phi, psi]), np.sin([theta, phi, psi])
        E = (np.array([[ct, 0, st], [0, 1, 0], [-st, 0, ct]]) @ [[1, 0, 0], [0, cp, sp], [0, -sp, cp]]
             @ [[cs, -ss, 0], [ss, cs, 0], [0, 0, 1]])
        return np.block([[M @ E, M @ [[X], [Y], [Z]]], [np.zeros((1, 3)), 1]])

    def shift(self, P, centre):
        """S_element of the element with pose P: rigid least-squares fit (Kabsch) estimated -> true of the wall
        references whose true position lies within the fitting radius of the element centre [m, CCS]. The fit is done
        in the element frame."""
        i = np.linalg.norm(self.true - centre, axis=1) <= self.radius
        if i.sum() < 3:
            raise ValueError(f'{i.sum()} wall references within {self.radius} m of {centre}')
        e, t = ((x[i] - P[:3, 3]) @ P[:3, :3] for x in (self.est, self.true))              # element coordinates
        U, _, Vt = np.linalg.svd((e - e.mean(0)).T @ (t - t.mean(0)))
        R = Vt.T @ np.diag([1, 1, np.sign(np.linalg.det(Vt.T @ U.T))]) @ U.T               # a rotation, no mirror
        return np.block([[R, (t.mean(0) - R @ e.mean(0))[:, None]], [np.zeros((1, 3)), 1]])

    @staticmethod
    def to_xsuite(S):
        """The six xsuite attributes that stand for the 4x4 matrix S_element = [[R, t], [0, 1]]: the shifts are its
        translation column, t = (shift_x, shift_y, shift_s), and the angles come from its rotation block,
        R = Ry(rot_y_rad) Rx(-rot_x_rad) Rz(rot_s_rad_no_frame). They describe the rigid shift of the element with
        its origin at the entrance."""
        return dict(shift_x=S[0, 3], shift_y=S[1, 3], shift_s=S[2, 3],                    # the formulas of xtrack
                    rot_x_rad=np.arctan2(S[1, 2], np.hypot(S[1, 0], S[1, 1])),
                    rot_y_rad=np.arctan2(S[0, 2], S[2, 2]), rot_s_rad_no_frame=np.arctan2(S[1, 0], S[1, 1]))


def _nominal_survey_geometry(line, elements, element0, theta0):
    """Return design survey frames and body chord centres, excluding existing alignment errors."""
    # A local bend roll can steer the reference trajectory.
    active_errors = {key: 0. for key in ERROR_FAMILY_SWITCHES
                     if key in line.vars and line[key] != 0.}
    with xt._temp_knobs(line, active_errors):
        survey = line.survey(element0=element0, theta0=theta0, include_element_frames=True)
        centres = (survey.XYZ_elem_start + survey.XYZ_elem_end) / 2
        for name, i in elements.items():
            element = line.element_dict[name]
            shifts = (element.shift_x, element.shift_y, element.shift_s)
            angles = (element.rot_y_rad, element.rot_x_rad, element.rot_s_rad_no_frame)
            if any(shifts) or any(angles):
                # Undo the existing displacement in the entrance frame. The design tilt stays.
                origin, axes = survey.XYZ_ref_start[i], survey.E_ref_start[i]
                local_centre = axes.T @ (centres[i] - origin)
                rotation = xt.Frame.E_matrix_from_angles(*angles)
                centres[i] = origin + axes @ (rotation.T @ (local_centre - shifts))
    return survey, centres


def _survey_placements(line, placement, element0, theta0):
    """Fit each known support once and express its motion at each mounted element entrance."""
    magnets = line.metadata.get('tuning_errors', {}).get('magnets', {})
    elements = {}
    bpms = {}
    for i, name in enumerate(line.element_names):
        element = line.element_dict[name]
        if isinstance(element, xt.Marker):
            if name.startswith('bpm_'):
                if name in bpms:
                    raise ValueError(f'{name}: each survey BPM needs its own readout')
                bpms[name] = i
            continue
        if isinstance(element, xt.Drift):
            continue
        if (name in elements or not getattr(element, 'allow_rot_and_shift', False)
                or getattr(element, 'rot_and_shift_from_parent', False)):
            raise ValueError(f'{name}: install the survey on independently placed elements before slicing')
        if element.rot_shift_anchor != 0:
            raise ValueError(f'{name}: survey and existing alignment must use the element entrance as anchor')
        elements[name] = i

    # Nominal entrance frames and chord midpoints in the CERN survey coordinate system.
    survey, centres = _nominal_survey_geometry(line, elements, element0, theta0)
    indices = {**elements, **bpms}
    to_ccs = np.eye(4)
    to_ccs[:3, :3] = M
    poses = {name: to_ccs @ survey.get_frame(i, which='ref_start').matrix
             for name, i in indices.items()}
    supports = {}
    values = {}
    for name in indices:
        parent = name.removeprefix('bpm_') if name in bpms else name
        magnet = magnets.get(parent, {})
        support = magnet.get('relative_to') or magnet.get('girder') or parent
        if support not in elements:
            support = name
        if support not in supports:
            centre = M @ centres[indices[support]]
            try:
                supports[support] = placement.shift(poses[support], centre)
            except ValueError as exc:
                raise ValueError(f'{support}: {exc}') from exc
        motion = supports[support]
        if name != support:
            # One rigid body: express its rotation and translation at this member's entrance.
            member_frame = np.linalg.solve(poses[support], poses[name])
            motion = np.linalg.solve(member_frame, motion @ member_frame)
        values[name] = placement.to_xsuite(motion)
    return {name: values[name] for name in elements}, {name: values[name] for name in bpms}


def _connect_survey_bpms(line, elements, bpms, switch, metadata):
    """Connect the BPM survey motion once, whether its local readout model exists yet or is added later."""
    monitors = get_bpm_alignment_variables(line)
    relative_to_parent = metadata.setdefault('survey_bpm_relative_to_parent', {})
    for name, values in bpms.items():
        quad = name.removeprefix('bpm_')
        parent = elements.get(quad, {})
        variables = monitors.setdefault(name, {})
        for axis in ('shift_x', 'shift_y', 'rot_s_rad'):
            variable = variables.get(axis, f'err_{name}_{axis}')
            attr = 'rot_s_rad_no_frame' if axis == 'rot_s_rad' else axis
            full = values[attr]
            # Subtract any survey motion already inherited through the quadrupole.
            follows_parent = axis != 'rot_s_rad' or _bpm_follows_quad_roll(metadata, quad)
            relative = full - parent.get(attr, 0.) if follows_parent else full
            if axis in variables:
                old = line.ref[variable]
                base = old._expr if old._expr is not None else old._get_value()
                line[variable] = base + relative * switch
            else:
                line[variable] = full * switch
                relative_to_parent[variable] = float(relative)
            variables[axis] = variable
    store_bpm_alignment_variables(metadata, monitors)


def install_survey_misalignments(line, seed_file, *, element0='ipa', theta0=None):
    """Install one tunnel survey with on_error_survey initially zero. Return its installation record.

    At IPA the positron heading is half its crossing angle. The electron heading is
    pi minus half its crossing angle.
    For another registration, supply the origin element and horizontal angle [rad].
    Install on the unsliced line after defining the shared supports. The six survey
    coordinates add to the existing small alignment errors. A new seed needs a fresh line.
    """
    if theta0 is None:
        if 'theta_cross.p' in line.vars or 'theta_cross.e' in line.vars:
            if line.particle_ref.q0 > 0:
                theta0 = line['theta_cross.p'] / 2
            else:
                theta0 = np.pi - line['theta_cross.e'] / 2
        else:
            theta0 = line['theta_cross'] / 2
    seed_file = Path(seed_file)
    digest = sha256(seed_file.read_bytes()).hexdigest()
    metadata = line.metadata.get('tuning_errors', {})
    previous = metadata.get('survey')
    if previous is not None:
        if (previous['sha256'], previous['element0'], previous['theta0']) == (digest, element0, theta0):
            return previous
        raise ValueError('This line already has a survey placement. Use a fresh line for another seed or registration.')

    placement = Placement.read_coo(seed_file)
    elements, bpms = _survey_placements(line, placement, element0, theta0)

    # Xsuite copies share nested metadata. Keep BPM connections local to this line.
    metadata = metadata.copy()
    migrate_installations(metadata)
    line.metadata['tuning_errors'] = metadata
    switch = _error_knob(line, 'on_error_survey', initial=0.)
    for name, values in elements.items():
        for axis, coefficient in values.items():
            _add_alignment(line, name, axis, float(coefficient) * switch)
    _connect_survey_bpms(line, elements, bpms, switch, metadata)
    metadata['survey'] = dict(file=seed_file.name, sha256=digest, placement_revision=SURVEY_REVISION,
                              element0=element0, theta0=theta0, radius_m=placement.radius,
                              elements=len(elements), bpms=len(bpms))
    return metadata['survey']
