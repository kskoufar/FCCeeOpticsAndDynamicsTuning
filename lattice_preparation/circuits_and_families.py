"""Read the circuit catalogue and group magnets using the selected lattice.

The catalogue supplies family, circuit and region names. The lattice supplies
magnet types and section boundaries. Beam definitions assign bores to sections.
"""

import json
from copy import deepcopy
from hashlib import sha256
from io import BytesIO
from math import isclose
from pathlib import Path
from shutil import copyfile
from tempfile import TemporaryDirectory
from urllib.error import HTTPError
from urllib.parse import quote, urlencode
from urllib.request import urlopen

if __package__:
    from .lattice_io import CIRCUIT_REPOSITORY, local_definition_path, read_yaml, write_yaml
else:
    from lattice_io import CIRCUIT_REPOSITORY, local_definition_path, read_yaml, write_yaml


# Circuit catalogue

def _download_workbook(repository, filename, ref):
    """Read the workbook at this exact GitHub branch, tag or commit."""
    url = f'https://raw.githubusercontent.com/{repository}/{quote(ref, safe="")}/{quote(filename)}'
    with urlopen(url, timeout=30) as response:
        return response.read()


def get_circuits(model, mode, *, ref=None):
    """Download the model's workbook from main or its history. An explicit ref selects only that revision."""
    catalogue_folder = model.split('.')[0]
    if model.startswith('dev_'):
        catalogue_folder = 'LCC_' + model.split('_')[1]  # The catalogue uses one folder per lattice series.
    report_mode = 't' if mode == 'tt' else mode
    filename = f'{catalogue_folder}/FCC_Magnet_Report_{report_mode}.xlsx'
    repository = CIRCUIT_REPOSITORY.removeprefix('https://github.com/')
    selected_ref = ref if ref is not None else 'main'
    try:
        contents = _download_workbook(repository, filename, selected_ref)
    except HTTPError as error:
        if error.code != 404 or ref is not None:
            raise
        # If main removed this workbook, its last copy is in the parent of the removal commit.
        query = urlencode(dict(sha='main', path=filename, per_page=1))
        with urlopen(f'https://api.github.com/repos/{repository}/commits?{query}', timeout=30) as response:
            history = json.load(response)
        if not history or not history[0]['parents']:
            raise FileNotFoundError(f'No catalogue workbook found for {model}, mode {mode}: {filename}') from error
        selected_ref = history[0]['parents'][0]['sha']
        contents = _download_workbook(repository, filename, selected_ref)

    source = dict(repository=CIRCUIT_REPOSITORY, ref=selected_ref, file=filename)
    path = local_definition_path(model, mode, 'circuits')
    folder = path.parent

    # Finish the download and conversion before replacing the local copies.
    folder.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=folder) as tmp:
        report = Path(tmp) / Path(filename).name
        report.write_bytes(contents)
        output = Path(tmp) / path.name
        if path.is_file():
            copyfile(path, output)  # The converter preserves the local location_pattern.
        convert_catalogue(report, output, source)
        report.replace(folder / report.name)
        output.replace(path)
    return path


def _rows(worksheet):
    """Read the element table, skipping its title and family-summary rows."""
    rows = worksheet.iter_rows(values_only=True)
    headers = next(row for row in rows
                   if any(str(value).replace('\n', ' ').strip() == 'Old Name'
                          for value in row))
    headers = [str(value).replace('\n', ' ').strip() for value in headers]
    for values in rows:
        record = dict(zip(headers, values))
        if record['Old Name']:
            yield record


def convert_catalogue(report_path, output_path, source):
    """Write and return catalogue families, circuits, regions, individually powered magnets and source details."""
    from openpyxl import load_workbook

    contents = Path(report_path).read_bytes()
    workbook = load_workbook(BytesIO(contents), read_only=True, data_only=True)
    families, circuits, regions = {}, {}, {}
    individually_powered = []

    for sheet in ('Circuits_Dipoles', 'Circuits_Quads', 'Circuits_Sexts',
                  'Indiv_Powered', 'Higher_Multipoles'):
        for record in _rows(workbook[sheet]):
            name = record['Old Name']
            families.setdefault(record['Family'], []).append(name)
            if sheet.startswith('Circuits_'):
                circuits.setdefault(record['Circuit'], []).append(name)
            elif sheet == 'Indiv_Powered':
                individually_powered.append(name)

    for sheet in ('Elements_Flat', 'Higher_Multipoles'):
        for record in _rows(workbook[sheet]):
            regions.setdefault(record['Region'], []).append(record['Old Name'])
    workbook.close()

    output_path = Path(output_path)
    location_pattern = r'^CIRCUIT_(ip[a-z]+_ip[a-z]+(?:_[lr])?)(?:_|$)'
    if output_path.exists():
        existing = read_yaml(output_path)
        location_pattern = existing.get('location_pattern', location_pattern)

    catalogue = dict(source=dict(source, sha256=sha256(contents).hexdigest()),
                     location_pattern=location_pattern,
                     families=families, circuits=circuits, regions=regions,
                     individually_powered=individually_powered)
    write_yaml(output_path, catalogue)
    return catalogue


# LCC naming conventions; 20 m separates the FD from similarly named quadrupoles.
FINAL_DOUBLET_PREFIXES = ('qd0', 'qf1')
FINAL_DOUBLET_SEARCH_DISTANCE = 20.0
CRAB_SEXTUPOLE_PREFIXES = ('scrab',)
MAGNET_TYPES = ('dipole', 'quadrupole', 'sextupole', 'octupole', 'decapole')
MAGNET_CATEGORIES = {f'{area}_{kind}'
                     for area in ('arc', 'straight', 'ip_to_fd', 'fd_to_cs', 'cs_to_ds')
                     for kind in MAGNET_TYPES}


# Nominal magnet fields

def main_order_error(name):
    """Explain the model declaration and order convention needed for a reference."""
    return ValueError(
        f'Cannot identify the original main field of {name!r}. '
        "Declare the magnet's main_order in model information using Xsuite indexing: "
        '0=dipole, 1=quadrupole, 2=sextupole, 3=octupole, 4=decapole, ...')


def nonlinear_switch_name(line):
    """Name of the nonlinear master on this line, including older saved models."""
    return line.metadata.get('correction_knobs', {}).get('switches', {}).get('nonlinear', 'on_nonlinear')


def main_field(line, name, declared=None, require_order=False):
    """Return the magnet's nominal field as order, strength, integrated and is_skew.

    order uses Xsuite indexing (0 dipole, 1 quadrupole). strength includes the magnet length.
    integrated tells whether the source component already included length. An unidentified
    magnet can return None. With require_order=True, an ambiguous Multipole raises an error.
    """
    element = line.get(name)
    kind = type(element).__name__
    definition = line.metadata.get('magnet_definitions', {}).get(name, {})
    prepared = line.metadata.get('tuning_errors', {}).get('magnets', {}).get(name, {})
    saved = line.metadata.get('nominal_fields', {}).get(name, {})
    orders = {'Bend': 0, 'RBend': 0, 'Quadrupole': 1,
              'Sextupole': 2, 'Octupole': 3}
    order = orders.get(kind)
    if 'main_is_skew' in definition:
        is_skew = definition['main_is_skew']
    elif prepared.get('main_order') is not None:
        is_skew = prepared['main_is_skew']
    elif saved.get('order') is not None:
        is_skew = saved['is_skew']
    else:
        is_skew = getattr(element, 'main_is_skew', False)

    if kind == 'Multipole':
        order = declared if declared is not None else definition.get('main_order')
        if order is None:
            order = prepared.get('main_order')
        if order is None:
            order = saved.get('order')
        if order is None and element.main_order != 0:
            order = int(element.main_order)
        if order is None:
            active = {i for values in (element.knl, element.ksl)
                      for i, value in enumerate(values) if value != 0}
            if not active:
                return None
            # Installed errors are not evidence of the original magnet type.
            if prepared or saved or len(active) != 1:
                if require_order:
                    raise main_order_error(name)
                return None
            order = active.pop()
        # A prepared multipole can have errors in these same arrays. Use its saved clean components.
        if saved:
            normal_name = saved['components'].get(f'knl_{order}')
            skew_name = saved['components'].get(f'ksl_{order}')
            normal = float(line[normal_name]) if normal_name is not None else 0.
            skew = float(line[skew_name]) if skew_name is not None else 0.
        else:
            normal = float(element.knl[order]) if order < len(element.knl) else 0.
            skew = float(element.ksl[order]) if order < len(element.ksl) else 0.
        if ('main_is_skew' not in definition and prepared.get('main_order') is None
                and saved.get('order') is None
                and normal == 0. and skew != 0.):
            is_skew = True
        strength = skew if is_skew else normal
        integrated = True
        if saved:
            key = f'{"ksl" if is_skew else "knl"}_{order}'
            if saved.get('live_component') and key == saved.get('live_component_key'):
                strength = float(line[saved['live_component']])
            elif (order >= 2 and not saved['nonlinear_scaled']
                    and name in line.metadata.get('correction_knobs', {}).get('nonlinear_magnets', [])):
                strength *= float(line[nonlinear_switch_name(line)])
    elif order is not None:
        component = f'k{order}' + ('s' if is_skew else '')
        strength = getattr(element, component)
        if strength == 'from_h':
            strength = element.h
        strength = float(strength) * float(element.length)
        integrated = False
    else:
        return None
    result = dict(order=int(order), strength=strength,
                  integrated=integrated, is_skew=bool(is_skew))
    if saved:
        result['initial_strength'] = (saved['initial_components'].get(key, 0.)
                                      if kind == 'Multipole' else saved['initial_strength'])
    return result


class _ExpressionReferences(list):
    """Collect every Xdeps reference for copying, including repeated references to one variable."""
    add = list.append


def _capture_field_expression(expression, original_fields):
    """Freeze fields being replaced, retaining dependencies on excitation knobs."""
    if not hasattr(expression, '_get_dependencies'):
        return expression
    refs = expression._get_dependencies(_ExpressionReferences())
    if not any(ref in original_fields for ref in refs):
        return expression
    memo = {}
    for ref in refs:
        replacement = ref
        if ref in original_fields:
            replacement = _capture_field_expression(original_fields[ref], original_fields)
        memo[id(ref)] = replacement
    return deepcopy(expression, memo)


def _remember_live_component(line, record, field):
    """Expose the clean nonlinear Multipole excitation that live relative harmonics share."""
    if field is None or field['order'] < 2:
        return
    key = f'{"ksl" if field["is_skew"] else "knl"}_{field["order"]}'
    if key in record['components']:
        nominal = record['components'][key]
        live = f'live_{nominal}'
        line[live] = line.ref[nominal]
        record.update(live_component=live, live_component_key=key)


def remember_main_field(line, name, declared=None):
    """Keep nominal fields before their first error. References survive JSON reload."""
    saved = line.metadata.get('nominal_fields', {})
    if name in saved:
        record = saved[name]
        # Older error-only files have the clean coefficients but lack the shared live excitation.
        if ('components' in record and 'live_component' not in record
                and name not in line.metadata.get('correction_knobs', {}).get('nonlinear_magnets', ())):
            field = main_field(line, name, declared)
            if field and field['order'] >= 2:
                record = record.copy()
                _remember_live_component(line, record, field)
                line.metadata['nominal_fields'] = {**saved, name: record}
        return record
    # Older prepared files cannot supply a lost nominal reference reliably.
    previous = line.metadata.get('tuning_errors', {}).get('field_error_summary', [])
    if any(row['element_name'] == name and row['status'] == 'applied' for row in previous):
        return None
    field = main_field(line, name, declared)
    record = dict(order=field['order'] if field else None,
                  is_skew=field['is_skew'] if field else False,
                  initial_strength=field['strength'] if field else None,
                  fields_installed=False)
    if type(line.get(name)).__name__ == 'Multipole':
        element = line.get(name)
        original = {}
        for array in ('knl', 'ksl', 'knl_rel', 'ksl_rel'):
            for order, value in enumerate(getattr(element, array)):
                ref = getattr(line.ref[name], array)[order]
                original[ref] = ref._expr if ref._expr is not None else float(value)
        record.update(components={}, initial_components={}, nonlinear_scaled=(
            name in line.metadata.get('correction_knobs', {}).get('nonlinear_magnets', [])))
        for array in ('knl', 'ksl'):
            for order, value in enumerate(getattr(element, array)):
                ref = getattr(line.ref[name], array)[order]
                if value == 0. and ref._expr is None:
                    continue
                key = f'{array}_{order}'
                variable = f'nominal_field_{name}_{key}'
                line[variable] = _capture_field_expression(original[ref], original)
                record['components'][key] = variable
                record['initial_components'][key] = float(value)
        _remember_live_component(line, record, field)
    line.metadata.setdefault('nominal_fields', {})[name] = record
    return record


def main_field_expression(line, name):
    """Return the live error-free integrated main excitation."""
    field = main_field(line, name, require_order=True)
    element = line.get(name)
    if type(element).__name__ == 'Multipole':
        saved = line.metadata['nominal_fields'][name]
        key = f'{"ksl" if field["is_skew"] else "knl"}_{field["order"]}'
        if saved.get('live_component') and key == saved.get('live_component_key'):
            return line.ref[saved['live_component']]
        variable = saved['components'].get(key)
        expression = line.ref[variable] if variable is not None else 0.
        if (field['order'] >= 2 and not saved['nonlinear_scaled']
                and name in line.metadata.get('correction_knobs', {}).get('nonlinear_magnets', [])):
            expression = expression * line.ref[nonlinear_switch_name(line)]
        return expression
    component = f'k{field["order"]}' + ('s' if field['is_skew'] else '')
    if getattr(element, component) == 'from_h':
        component = 'h'
    return getattr(line.ref[name], component) * line.ref[name].length


# Magnet inventory and lattice order

def find_consecutive_elements(line, element_type):
    """Return touching runs of the requested type in lattice order.

    Consider positive-length elements, allowing zero-length inserts between
    them. A gap or another finite-length element breaks a run. Returned names
    are adjacency candidates, not a physical-magnet grouping.
    """
    table = line.get_table()
    runs = []
    current = []
    previous_end = 0.
    for name, kind, start, end in zip(
            table.env_name, table.element_type, table.s_start, table.s_end):
        if start == end:
            continue
        selected = kind == element_type and end > start
        if current and (not selected or not isclose(
                start, previous_end, rel_tol=0., abs_tol=1e-8)):
            if len(current) > 1:
                runs.append(current)
            current = []
        if selected:
            current.append(name)
        previous_end = end
    if len(current) > 1:
        runs.append(current)
    return runs


def preparation_table(line):
    """Read FCC rings from a fixed marker. Other lines keep their supplied order."""
    names = list(line.element_names)
    # The first straight alphabetically is IPA on LCC. Its IP is the source recipe's origin.
    entrances = [name for name in names if name.startswith('end_ds_start_straight_')]
    if entrances:
        entrance = min(entrances)
        ip = entrance.removeprefix('end_ds_start_straight_')
        origin = ip if ip in names else entrance
    else:
        # The alternating-arc recipe also accepts rings with only arc-start markers.
        arc_starts = [name for name in names if name.startswith('end_straight_start_ds_')]
        if not arc_starts:
            return line.get_table()
        origin = min(arc_starts)
    start = names.index(origin)
    if start == 0:
        return line.get_table()

    import xtrack as xt

    # This temporary sequence reads the same elements and their native lengths.
    ordered_names = names[start:] + names[:start]
    return xt.Line(env=line.env, element_names=ordered_names).get_table()


def _inventory(line, element_names=None, *, table=None):
    """Return the line table and magnet descriptions without changing the line.

    Each description holds names, kind, main order/orientation and start/end/
    centre positions [m] from the preparation table's origin.
    Actual Xsuite slices share their parent description.
    element_names optionally limits the scan; no magnet names are excluded.
    """
    tt = preparation_table(line) if table is None else table
    parents = dict(zip(tt.env_name, tt.parent_name))
    selected = (None if element_names is None else
                {parents.get(name) or name for name in element_names})
    groups = []
    by_name = {}
    for name, parent, s, end in zip(tt.env_name, tt.parent_name, tt.s_start, tt.s_end):
        name = parent or name
        if selected is not None and name not in selected:
            continue
        if name in by_name:
            group = by_name[name]
            group['s'] = min(group['s'], float(s))
            group['end'] = max(group['end'], float(end))
            continue
        if name == '_end_point':
            continue
        el = line.get(name)
        kind = type(el).__name__
        if kind not in ('Bend', 'RBend', 'Quadrupole', 'Sextupole', 'Octupole', 'Multipole'):
            continue
        field = main_field(line, name)
        group = dict(names=[name], kind=kind,
                     order=field['order'] if field is not None else None,
                     main_is_skew=field['is_skew'] if field is not None else False,
                     s=float(s), end=float(end))
        groups.append(group)
        by_name[name] = group
    for group in groups:
        group['centre'] = (group['s'] + group['end']) / 2
    return tt, groups


# Section boundaries and beam-specific magnet bores

def build_sections(line):
    """Return STRAIGHT_BOUNDARIES and COLLISION_POINTS from the line's markers.

    Each straight runs between end_ds_start_straight_<name> and end_straight_start_ds_<name>.
    A matching IP marker identifies a collision point.
    """
    table = line.get_table()
    markers = {name for name, kind in zip(table.env_name, table.element_type)
               if kind == 'Marker'}
    starts = {name.removeprefix('end_ds_start_straight_'): name for name in markers
              if name.startswith('end_ds_start_straight_')}
    ends = {name.removeprefix('end_straight_start_ds_'): name for name in markers
            if name.startswith('end_straight_start_ds_')}
    if not starts or starts.keys() != ends.keys():
        raise ValueError('Expected paired FCC-ee straight-boundary markers; define sections for this lattice')

    boundaries = {name: [starts[name], ends[name]] for name in sorted(starts)}
    collision_points = [name for name in boundaries if name in markers]
    return dict(STRAIGHT_BOUNDARIES=boundaries, COLLISION_POINTS=collision_points)


def build_magnet_bore_mapping(line, beam_name, magnet_bore_definitions):
    """Return beam_name, beam_direction and magnets indexed by name, or None for an undefined beam."""
    if magnet_bore_definitions is None or beam_name not in magnet_bore_definitions['BEAM_APERTURES']:
        return None
    direction = magnet_bore_definitions['BEAM_DIRECTIONS'][beam_name]
    magnets = build_aperture_mapping(line, beam_name, magnet_bore_definitions)
    return dict(beam_name=beam_name, beam_direction=direction, magnets=magnets)


def build_aperture_mapping(line, beam_name, magnet_bore_definitions):
    """Return the region and bore of each magnet lying entirely between a section's two markers.

    The line supplies marker positions. The bore definitions supply the section boundaries
    and each beam's bore number. The current Z file covers arcs and dispersion suppressors.
    """
    table, magnets = _inventory(line)
    circumference = float(table.s[-1])
    if circumference <= 0:
        raise ValueError('Magnet bore lookup needs a positive line length')
    positions = dict(zip(table.env_name, table.s))
    boundaries = magnet_bore_definitions['REGION_BOUNDARIES'][beam_name]
    bores = magnet_bore_definitions['BEAM_APERTURES'][beam_name]
    intervals = []
    for region, (start, end) in boundaries.items():
        start_s = float(positions[start])
        length = (float(positions[end]) - start_s) % circumference
        intervals.append((region, start_s, length))

    mapping = {}
    for magnet in magnets:
        magnet_length = magnet['end'] - magnet['s']
        for region, start_s, length in intervals:
            offset = (magnet['s'] - start_s) % circumference
            if offset < length and offset + magnet_length <= length + 1e-9:
                for name in magnet['names']:
                    if name in mapping:
                        raise ValueError(f'Overlapping magnet bore sections for {name}')
                    mapping[name] = dict(region=region, aperture=bores[region])
    return mapping


# Catalogue membership and error categories

def _memberships(groups):
    """Invert catalogue member lists, reporting ambiguous membership."""
    result = {}
    for group, names in groups.items():
        for name in names:
            if name in result:
                raise ValueError(f'Overlapping catalogue membership for {name}')
            result[name] = group
    return result


def _distance_from_ip(s, ip_s, circumference):
    """Signed distance along the ring, negative upstream of the IP."""
    return (s - ip_s + circumference / 2) % circumference - circumference / 2


def _ir_edges(groups, ip_s, start, end, circumference):
    """Find the outer faces of the final doublet and crab sextupoles on each side."""
    edges = {-1: {}, 1: {}}
    for magnet in groups:
        name = magnet['names'][0]
        if not name.startswith(FINAL_DOUBLET_PREFIXES + CRAB_SEXTUPOLE_PREFIXES):
            continue
        distance = _distance_from_ip(magnet['centre'], ip_s, circumference)
        side = -1 if distance < 0 else 1
        if name.startswith(FINAL_DOUBLET_PREFIXES):
            kind = 'fd'
            limit = FINAL_DOUBLET_SEARCH_DISTANCE
        else:
            kind = 'cs'
            boundary = start if side < 0 else end
            limit = side * _distance_from_ip(boundary, ip_s, circumference)
        if 0 < abs(distance) < limit:
            outer_face = abs(distance) + (magnet['end'] - magnet['s']) / 2
            edges[side][kind] = max(edges[side].get(kind, 0.), outer_face)
    return edges


def _assign_categories(table, groups, sections):
    """Assign a physical area and magnet type, using the native section markers."""
    circumference = float(table.s[-1])
    positions = dict(zip(table.name, table.s))
    straights = {}
    ir_edges = {}
    for ip, (entrance, exit_marker) in sections['STRAIGHT_BOUNDARIES'].items():
        start, end = positions[entrance], positions[exit_marker]
        straights[ip] = (start, (end - start) % circumference)
        if ip in sections['COLLISION_POINTS']:
            ir_edges[ip] = _ir_edges(groups, positions[ip], start, end, circumference)

    for magnet in groups:
        order = magnet['order']
        if order is None or order >= len(MAGNET_TYPES):
            magnet['category'] = None
            continue
        s = magnet['centre'] % circumference
        area = 'arc'
        for ip, (start, length) in straights.items():
            if (s - start) % circumference >= length:
                continue
            if ip not in ir_edges:
                area = 'straight'
                break
            distance = _distance_from_ip(s, positions[ip], circumference)
            edges = ir_edges[ip][-1 if distance < 0 else 1]
            if 'fd' not in edges or 'cs' not in edges:
                raise ValueError(f'Cannot locate FD/CS boundaries at {ip}')
            if abs(distance) <= edges['fd']:
                area = 'ip_to_fd'
            elif abs(distance) <= edges['cs']:
                area = 'fd_to_cs'
            else:
                area = 'cs_to_ds'
            break
        magnet['category'] = f'{area}_{MAGNET_TYPES[order]}'


def group_magnets_by_family(line, catalogue, sections):
    """Group lattice elements by catalogue family, circuit, region and lattice-derived magnet category.

    Each family maps to rows with circuit, region, category and elements.
    Lattice magnets absent from the catalogue appear under the family key None.
    """
    families = dict(catalogue['families'])
    family_by_element = _memberships(families)
    circuit_by_element = _memberships(catalogue['circuits'])
    region_by_element = _memberships(catalogue['regions'])
    tt, groups = _inventory(line)
    _assign_categories(tt, groups, sections)
    group_by_element = {name: group for group in groups for name in group['names']}
    unlisted = [name for group in groups for name in group['names'] if name not in family_by_element]
    if unlisted:
        families[None] = unlisted

    mapping = {}
    for family, names in families.items():
        rows = {}
        for name in names:
            group = group_by_element[name]
            category = group['category']
            circuit = circuit_by_element.get(name)
            region = region_by_element.get(name)
            key = (circuit, region, category)
            if key not in rows:
                rows[key] = dict(circuit=circuit, region=region, category=category, elements=[])
            rows[key]['elements'].append(name)
        mapping[family] = list(rows.values())
    return mapping


def print_magnets_by_family(magnets_by_family):
    """Print one review row per Family/circuit/region/category combination."""
    print(f'{"Family":<16} {"Circuit":<37} {"Region":<15} {"Error category":<24} '
          f'{"Elements":>8}')
    for family, rows in sorted(magnets_by_family.items(), key=lambda item: item[0] or ''):
        for row in rows:
            print(f'{family or "-":<16} {row["circuit"] or "-":<37} '
                  f'{row["region"] or "-":<15} {row["category"] or "-":<24} '
                  f'{len(row["elements"]):>8}')
