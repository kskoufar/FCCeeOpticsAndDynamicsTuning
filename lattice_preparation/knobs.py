"""Install FCC-ee lattice knobs from a YAML recipe.

Use install_knobs(line, definitions) for one or more commands in a grouped recipe. Additive knobs
start at zero. Scale knobs start at one. IP group switches start off.

The correction conventions originate in fccee_xsuite_tuning at revision 4a86f2c.
"""

from collections import Counter
from copy import deepcopy
from functools import reduce
from graphlib import TopologicalSorter
from math import isclose, isfinite
from numbers import Integral, Real
from operator import mul
from warnings import warn

import xtrack as xt
from xdeps.refs import AddExpr, BaseRef, MulExpr, NegExpr, SubExpr, TruedivExpr

if __package__:
    from .circuits_and_families import _capture_field_expression, main_field, remember_main_field
else:
    from circuits_and_families import _capture_field_expression, main_field, remember_main_field


SEXTUPOLE_FAMILY_KNOBS = ('ksf1', 'ksf2', 'ksd1', 'ksd2')
ARC_QUADRUPOLE_KNOBS = ('kqf2', 'kqd1')
KNOBS = ('dko_arc_f', 'dko_arc_d')
SWITCH = 'on_arc_octupole_corr'

# An omitted argument uses the installer's built-in settings. A missing YAML section is None.
_DEFAULT_DEFINITION = object()


def _skip_section(section):
    """Report a missing recipe section and return an empty list of installed names."""
    warn(f'Skipping missing knob section: {section}', stacklevel=2)
    return []


def install_knob(line, definition, *, switch=None, type='additive', check_only=False):
    """Connect one command to its targets and return the installed line variable names.

    An additive target receives switch × signed weight × command. A scale target
    multiplies the original strength by switch × (1 + signed weight × (command − 1)).
    A missing switch or weight is one. An <element> template creates a command per magnet.
    """
    _reject_recipe_type(definition)
    if definition.keys() != {'knob_name', 'targets'} or not definition['targets']:
        raise ValueError('A custom knob needs knob_name and targets. Set its switch on the group.')
    name = definition['knob_name']
    saved = line.metadata.get('correction_knobs', {})
    targets, roles, coefficients, weights = [], {}, {}, {}
    for specification in definition['targets']:
        weight = _weight_name(specification)
        if weight is not None:
            value = specification['weight']['value']
            if weights.setdefault(weight, value) != value:
                raise ValueError(f'{weight} has conflicting initial values')
        if 'variables' in specification:
            role = 'family_strength'
        elif type == 'scale':
            role = 'strength_scale'
        elif 'nonlinear' in saved.get('switches', {}):
            role = 'independent_field'
        else:
            role = 'lattice_field'
        for target, command, sign in _custom_knob_targets(line, specification, name):
            if target in roles:
                raise ValueError(f'{command}: target {target} occurs more than once')
            targets.append((target, command))
            roles[target] = role
            if weight is not None or sign != 1:
                coefficients[target] = (sign, weight)

    extensions = set()
    for target, command in targets:
        record = saved.get('custom', {}).get(command)
        if record is None:
            continue
        if (record['type'], record['switch']) != (type, switch):
            raise ValueError(f'{command} already uses a different type or switch')
        if str(target) not in record['targets']:
            extensions.add(target)
        else:
            previous = tuple(record.get('coefficients', {}).get(str(target), (1, None)))
            if previous != coefficients.get(target, (1, None)):
                raise ValueError(f'{command} already uses a different sign or weight on {target}')
    names = _connect_strengths(line, targets, type, switch, coefficients=coefficients, weights=weights,
                               check_only=check_only, extensions=extensions)
    if check_only:
        return names
    records = _knob_records(line).setdefault('custom', {})
    for target, command in targets:
        record = records.setdefault(command, dict(type=type, switch=switch, targets={}))
        if isinstance(record['targets'], list):  # Old files recorded only the target names.
            record['targets'] = dict.fromkeys(record['targets'])
        record['targets'].setdefault(str(target), roles[target])
        if target in coefficients:
            record.setdefault('coefficients', {})[str(target)] = list(coefficients[target])
    return names


def install_custom_knobs(line, groups, *, check_only=False):
    """Install the CUSTOM group, including its shared switch and target weights."""
    group = None if groups is None else groups.get('CUSTOM')
    if group is None:
        return _skip_section('CUSTOM')
    names = []
    for definition in _group_entries(group, 'targets'):
        names.extend(install_knob(line, definition, switch=group.get('switch'), check_only=check_only))
    return names


def install_knobs(line, definitions, *, tune_type='additive', chromaticity_type='additive'):
    """Install the supplied groups: a one-command recipe and a full recipe use the same format.

    Return installed command names by group. Only the groups present in definitions are run.
    In additive mode tune and chromaticity commands start at zero; in scale mode they start at one.
    """
    groups = check_lattice_knobs(line, definitions, tune_type=tune_type, chromaticity_type=chromaticity_type)
    return _run_lattice_installers(line, groups, tune_type, chromaticity_type, check_only=False)


install_lattice_knobs = install_knobs


def _apply_strength_knob(line, target, name, mode, switch, coefficient):
    """Attach the new command to the existing strength, keeping its excitation live."""
    strength = target._expr if target._expr is not None else target._value
    if isinstance(strength, str) and strength == 'from_h':
        strength = target._owner.h
    term = _command_term(line, name, mode, switch, coefficient)
    target._set_to_expr(strength + term if mode == 'additive' else strength * term)


def _run_lattice_installers(line, groups, tune_type, chromaticity_type, *, check_only):
    """Run only the requested sections, in lattice preparation order."""
    installers = {
        'SECOND_ORDER_CHROMATICITY': (install_second_order_chrom_knobs,),
        'ORBIT': (install_orbit_knobs,),
        'OPTICS': (install_optics_knobs,),
        'COUPLING': (install_coupling_knobs,),
        'IP_DY': (install_ip_dy_knob,),
        'IP_DPY': (install_ip_dpy_knob,),
        'IP_F1001': (install_ip_f1001_knobs,),
        'IP_F1010': (install_ip_f1010_knobs,),
        'IP_WAIST': (install_ip_ax_knob, install_ip_ay_knob),
        'TUNE': (install_tune_knobs,),
        'CHROMATICITY': (install_chromaticity_knobs,),
        'NONLINEAR': (install_nonlinear_switch,),
    }
    if check_only:
        unknown = groups.keys() - installers.keys() - {'CUSTOM'}
        if unknown:
            raise ValueError(f'Unknown knob group: {", ".join(sorted(unknown))}')

    installed = {}
    modes = {'TUNE': tune_type, 'CHROMATICITY': chromaticity_type}
    for section, functions in installers.items():
        definition = groups.get(section)
        if definition is None:
            continue
        options = {'type': modes[section]} if section in modes else {}
        for install in functions:
            names = install(line, definition, check_only=check_only, **options)
            if section != 'NONLINEAR':  # The ramp returns magnet names, not knob names.
                installed.setdefault(section.lower(), []).extend(names)
    if groups.get('CUSTOM') is not None:
        installed['custom'] = install_custom_knobs(line, groups, check_only=check_only)
    return installed


def check_lattice_knobs(line, definitions, *, tune_type='additive', chromaticity_type='additive'):
    """Check all supplied groups before batch installation and return the selected groups."""
    definitions = definitions or {}
    requested = _run_lattice_installers(line, definitions, tune_type, chromaticity_type, check_only=True)
    groups = {name: block for name, block in definitions.items() if block is not None}
    names = [name for group in requested.values() for name in group]
    # A group switch can serve many commands. Weight names belong to their command.
    saved = line.metadata.get('correction_knobs', {}).get('switches', {})
    switches = {switch for role, switch in saved.items() if role != 'nonlinear' or 'NONLINEAR' not in groups}
    for section, group in groups.items():
        switches.add(group.get('switch'))
        for command in group['knobs']:
            if section == 'NONLINEAR':
                names.append(command['knob_name'])
            weights = {target['weight']['name'] for target in command.get('targets', ())
                       if 'weight' in target}
            names.extend(weights)
    duplicates = [name for name, count in Counter(names).items() if count > 1 or name in switches]
    if duplicates:
        raise ValueError(f'Knob, weight or switch names used more than once: {duplicates}')
    return groups


def record_matched_settings(line):
    """Make the current tune and chromaticity controls the reference for subsequent corrections."""
    records = _knob_records(line)
    for group in ('tunes', 'chromaticity'):
        entry = records[group]
        entry['nominal_values'] = {name: float(line[name]) for name in entry['knobs']}
        switch = records.get('switches', {}).get(group)
        if switch is not None and switch in line.vars:
            entry['nominal_switch_value'] = float(line[switch])


def _dependencies(expr):
    """Follow references too, so a family variable cannot hide a second connection."""
    if not isinstance(expr, BaseRef):
        return
    pending = list(expr._get_dependencies())
    visited = set()
    while pending:
        ref = pending.pop()
        if ref not in visited:
            visited.add(ref)
            yield ref
            if ref._expr is not None:
                pending.extend(ref._expr._get_dependencies())


def _depends_on(expr, knob):
    """Return whether the expression reads this knob, directly or through another variable."""
    return any(ref == knob for ref in _dependencies(expr))


def _terms(expr, sign=1):
    """Yield the signed terms of a sum, keeping each product intact."""
    if isinstance(expr, (AddExpr, SubExpr)):
        yield from _terms(expr._lhs, sign)
        yield from _terms(expr._rhs, -sign if isinstance(expr, SubExpr) else sign)
    elif isinstance(expr, NegExpr):
        yield from _terms(expr._arg, -sign)
    else:
        yield sign, expr


def _factors(expr):
    """Yield the factors of an Xsuite product, including its sign and any numeric divisor."""
    if isinstance(expr, MulExpr):
        yield from _factors(expr._lhs)
        yield from _factors(expr._rhs)
    elif isinstance(expr, TruedivExpr) and isinstance(expr._rhs, Real) and expr._rhs != 0:
        yield from _factors(expr._lhs)
        yield 1. / expr._rhs
    elif isinstance(expr, NegExpr):
        yield -1
        yield from _factors(expr._arg)
    else:
        yield expr


def _product(factors):
    """Separate the numeric coefficient from the unordered variable factors."""
    coefficient = 1.
    variables = Counter()
    for expr in factors:
        for factor in _factors(expr):
            if isinstance(factor, Real):
                coefficient *= factor
            else:
                variables[factor] += 1
    return coefficient, variables


def _other_factor(expression, factor):
    """Return the other side of a multiplication by this factor, or None."""
    if isinstance(expression, MulExpr):
        if expression._rhs == factor:
            return expression._lhs
        if expression._lhs == factor:
            return expression._rhs
    return None


def _is_study_scale(line, target, term):
    """Recognize a later tune, chromaticity or nonlinear multiplier on this same strength."""
    records = line.metadata['correction_knobs']
    switches = records.get('switches', {})
    family = target._key
    if isinstance(family, str) and family in line.vars and target == line.ref[family]:
        for group in ('tunes', 'chromaticity'):
            entry = records.get(group, {})
            if entry.get('type') == 'scale' and family in entry['family_knobs']:
                names = entry.get('knob_by_family') or dict(zip(entry['family_knobs'], entry['knobs'], strict=True))
                coefficient = entry.get('coefficients', {}).get(str(target), (1, None))
                return term == _command_term(line, names[family], 'scale', switches.get(group), coefficient)
    master = switches.get('nonlinear')
    if master is not None and term == line.ref[master]:
        owner = target._owner._owner if isinstance(target._key, Integral) else target._owner
        magnet = owner._key
        if magnet in records.get('nonlinear_magnets', ()):
            return any(ref == target for _, _, ref in _nonlinear_fields(line, magnet, line.get(magnet)))
    return False


def _command_term(line, name, mode, switch, coefficient=(1, None)):
    """Return the signed, weighted command. A scale command is neutral at one."""
    sign, weight_name = coefficient
    command = line.ref[name]
    if weight_name is not None or sign != 1:
        weight = _weight_factor(line, weight_name)
        if sign != 1:
            weight = sign * weight
        if mode == 'scale':
            command = 1 + weight * (command - 1)
        else:
            command = weight * command
    return command if switch is None else line.ref[switch] * command


def _custom_layers(line, target, keep=None, *, for_ramp=False):
    """Read the original expression under verified custom trims on this exact strength."""
    expr = target._expr
    records = line.metadata.get('correction_knobs', {}).get('custom', {})
    layers = []
    while records and isinstance(expr, (AddExpr, MulExpr)):
        term = expr._rhs
        # A later local trim or family scale can sit outside the requested custom layer.
        if keep in records and str(target) in records[keep]['targets'] and not _depends_on(term, line.ref[keep]):
            if isinstance(expr, AddExpr) or _is_study_scale(line, target, term):
                expr = expr._lhs
                continue
        variables = term._get_dependencies() if isinstance(term, BaseRef) else ()
        for knob in variables:
            name = getattr(knob, '_key', None)
            record = records.get(name)
            if record is None or str(target) not in record['targets']:
                continue
            coefficient = record.get('coefficients', {}).get(str(target), (1, None))
            expected = _command_term(line, name, record['type'], record['switch'], coefficient)
            if term == expected:
                break
        else:
            break
        if name == keep:
            break
        if for_ramp and record['type'] == 'additive':
            targets = record['targets']
            role = targets.get(str(target)) if isinstance(targets, dict) else None
            if role == 'lattice_field' or (role is None and
                    'nonlinear' not in line.metadata['correction_knobs'].get('switches', {})):
                break  # This study offset belongs to the lattice strength inside the ramp.
        operation = type(expr)
        if operation != (AddExpr if record['type'] == 'additive' else MulExpr):
            break
        if _depends_on(expr._lhs, knob):
            break
        layers.append((operation, term))
        expr = expr._lhs
    return expr, layers


def _with_custom_layers(strength, layers):
    """Reapply later study controls in their installed order after changing an inner strength."""
    for operation, term in reversed(layers):
        strength = strength + term if operation == AddExpr else strength * term
    return strength


def _has_additive_knob(target, knob, *factors, common_ramp=None, expression=None):
    """Recognize one independent additive trim, including its sign and switch."""
    if expression is None:
        expression = target._expr
    # A source lattice can store ramp * (base + knob) or ramp * base + ramp * knob.
    if common_ramp is not None:
        base = _other_factor(expression, common_ramp)
        if base is None:
            factors = (*factors, common_ramp)
        else:
            expression = base
    if _depends_on(common_ramp, knob) or any(_depends_on(factor, knob) for factor in factors):
        raise ValueError(f'{knob} also controls a multiplier of its own trim on {target}')
    scale, variables = _product((knob, *factors))
    found = False
    for sign, term in _terms(expression):
        if _depends_on(term, knob):
            actual_scale, actual_variables = _product((sign, term))
            if found or actual_variables != variables or not isclose(actual_scale, scale, rel_tol=1e-14):
                raise ValueError(f'Incompatible connection between {knob} and {target}')
            found = True
    return found


def _check_variable_names(line, names):
    """Reject a proposed knob name if a lattice element already uses it."""
    for name in names:
        if name is None:
            continue
        if name in line.element_dict:
            raise ValueError(f'{name} is a lattice element and cannot be used as a knob variable')


def _install_switch(line, switch):
    """Enable a new group switch and preserve the setting of an existing one."""
    if switch is not None and switch not in line.vars:
        line[switch] = 1.


def _switch_factor(line, switch):
    """Return the shared multiplier, or one when the knob acts directly."""
    return 1. if switch is None else line.ref[switch]


def _record_switch(records, group, switch):
    """Record the group's gate. An explicit None identifies a switchless installation."""
    records.setdefault('switches', {})[group] = switch


def _reject_recipe_type(definition):
    """Catch a mode left in an earlier YAML file before it can change the requested physics."""
    if 'type' in definition:
        raise ValueError("Remove 'type' from the knob recipe. Select the mode in Python for installers that support it.")


def _group_entries(definition, *keys):
    """Read the adjustable knobs and keep the shared switch at group level."""
    _reject_recipe_type(definition)
    unknown = definition.keys() - {'switch', 'knobs'}
    if unknown:
        raise ValueError(f'Unknown knob group entries: {sorted(unknown)}')
    if 'knobs' not in definition:
        raise ValueError('A knob group needs a knobs list of named commands')
    entries = definition['knobs']
    for entry in entries:
        _reject_recipe_type(entry)
        if 'switch' in entry:
            raise ValueError(f"{entry['knob_name']}: set the shared switch on the group")
        unknown = entry.keys() - {'knob_name', *keys}
        if unknown:
            raise ValueError(f"{entry['knob_name']}: unknown knob entries {sorted(unknown)}")
    return entries


def _selection_list(value):
    """Read one name or a list of names, keeping the first occurrence of each."""
    names = [value] if isinstance(value, str) else value
    if not isinstance(names, list) or not names or not all(isinstance(n, str) and n for n in names):
        raise ValueError('A selector needs one name or a nonempty list of names')
    return list(dict.fromkeys(names))


def _weight_name(target):
    """Return the optional line variable holding this target's weight."""
    if 'weight' not in target:
        return None
    weight = target['weight']
    if (not isinstance(weight, dict) or set(weight) != {'name', 'value'}
            or not isinstance(weight['name'], str) or not weight['name']
            or not isinstance(weight['value'], Real) or not isfinite(weight['value'])):
        raise ValueError('A target weight needs a name and a finite initial value')
    return weight['name']


def _weight_factor(line, weight_name):
    """Return a live target weight or the implicit unit weight."""
    return 1. if weight_name is None else line.ref[weight_name]


def _install_weights(line, weights):
    """Initialize new weight variables and retain existing calibrations."""
    for name, value in weights.items():
        if name not in line.vars:
            line[name] = value


def _ring_targets(definition, *selectors, fields=True):
    """Read named commands and their targets for a built-in ring group."""
    entries = []
    weights = {}
    for knob in _group_entries(definition, 'targets'):
        command = knob['knob_name']
        if not knob.get('targets'):
            raise ValueError(f'{command} needs at least one target')
        for target in knob['targets']:
            unknown = target.keys() - set(selectors) - {'weight'} - ({'field'} if fields else set())
            chosen = target.keys() & set(selectors)
            if unknown or len(chosen) != 1:
                raise ValueError(f'{command}: choose one of {selectors}; unexpected keys {sorted(unknown)}')
            weight = _weight_name(target)
            if weight is not None:
                value = target['weight']['value']
                if weights.setdefault(weight, value) != value:
                    raise ValueError(f'{weight} has conflicting initial values')
            entries.append((command, target, weight))
    return entries, weights


def _element_prefix(selection):
    """Return the literal prefix of 'name*', or None for an exact name."""
    prefix, star, rest = selection.partition('*')
    if not prefix or rest:
        raise ValueError(f"Invalid elements selection {selection!r}: use a name or a prefix ending in '*'")
    return prefix if star else None


def _select_elements(selection, candidates):
    """Select the union of exact names and literal prefixes in lattice order."""
    exact, prefixes = set(), []
    for pattern in _selection_list(selection):
        prefix = _element_prefix(pattern)
        if prefix is not None:
            prefixes.append(prefix)
        elif pattern in candidates:
            exact.add(pattern)
        else:
            raise ValueError(f'Unknown element {pattern!r} in the selected magnets')
    if len(exact) == 1 and not prefixes:
        return list(exact)
    return [name for name in candidates if name in exact or name.startswith(tuple(prefixes))]


def _knob_records(line):
    """Copy the knob records before editing them because Xtrack line copies can share metadata."""
    records = deepcopy(line.metadata.get('correction_knobs', {}))
    line.metadata['correction_knobs'] = records
    return records


def _element_strength_refs(line, name, knob, field, fitted_sextupoles):
    """Locate a strength and any separate nominal copy used by the error model."""
    element = line.get(name)
    saved = line.metadata.get('nominal_fields', {}).get(name, {})
    custom = line.metadata.get('correction_knobs', {}).get('custom', {})
    previous = custom.get(knob, {}).get('targets', ())
    if field == 'main':
        main = main_field(line, name, require_order=True)
        if main is None:
            # An installed scale can put an otherwise identifiable Multipole at zero.
            known = [f'{attr}[{i}]' for attr in ('knl', 'ksl')
                     for i in range(len(getattr(element, attr, ())))
                     if str(getattr(line.ref[name], attr)[i]) in previous]
            if len(known) != 1:
                raise ValueError(f'{name}: no identifiable main strength; specify field')
            field = known[0]
        elif isinstance(element, xt.Multipole):
            field = f'{"ksl" if main["is_skew"] else "knl"}[{main["order"]}]'
        else:
            field = f'k{main["order"]}' + ('s' if main['is_skew'] else '')

    attr, bracket, subscript = field.partition('[')
    if attr not in element._xofields:
        raise ValueError(f'{name} has no field {field!r}')
    target = getattr(line.ref[name], attr)
    value = getattr(element, attr)
    if field == 'k2' and name in fitted_sextupoles and str(target) not in previous:
        raise ValueError(f'{name}.k2 supplies an installed trim-coil calibration; '
                         'target its lattice variable or install the knob before the coil errors')
    if bracket:
        if not subscript.endswith(']') or not subscript[:-1].isdecimal():
            raise ValueError(f'{name}: invalid field index in {field!r}')
        order = int(subscript[:-1])
        if not hasattr(value, '__len__') or order >= len(value):
            raise ValueError(f'{name}: {field} is outside the allocated field array')
        target, value = target[order], value[order]
        if isinstance(element, xt.Multipole) and saved.get('order') == order:
            main_array = 'ksl' if saved['is_skew'] else 'knl'
            if attr == main_array:
                # Installed errors may read a separate copy of the nominal excitation.
                nominal = saved['components'].get(f'{attr}_{order}')
                if nominal:
                    clean = line.ref[nominal]
                    if target._expr == clean:
                        return [clean]
                    if target._expr == clean._expr and value == clean._value:
                        return [target, clean]  # Apply the same knob to the field and its saved copy.
                    if (str(target) in previous and knob in line.vars and _depends_on(target._expr, line.ref[knob])
                            and _depends_on(clean._expr, line.ref[knob])):
                        return [clean]  # Reuse a connection installed before the errors.
                raise ValueError(f'{name} has a saved main field; target its lattice variable '
                                 'or install this knob before preparing errors and the nonlinear ramp')
    if attr == 'k0' and isinstance(value, str) and value == 'from_h':
        return [target]  # The connector writes k0 using the live curvature as its original field.
    if not isinstance(value, Real) or isinstance(value, Integral):
        raise ValueError(f'{name}.{field} must be a continuous numeric field or an indexed strength')
    return [target]


def _custom_knob_targets(line, specification, command):
    """Resolve one selector to (strength reference, command name, sign) for this line."""
    target_keys = {'variables', 'elements', 'element_type', 'elements_controlled_by'}
    keys = specification.keys() & target_keys
    unknown = specification.keys() - target_keys - {'weight', 'field'}
    if unknown or len(keys) != 1:
        raise ValueError(f'{command}: choose one selector per target; got {list(specification)}')
    selector = keys.pop()
    selection = specification[selector]
    if selector == 'variables':
        if 'field' in specification or '<element>' in command:
            raise ValueError('A lattice variable already names a strength; give its knob a literal name')
        names = _selection_list(selection)
        for name in names:
            if name not in line.vars:
                raise ValueError(f'Unknown lattice variable {name!r}')
        return [(line.ref[name], command, 1) for name in names]

    # Repeated placements and slices point to the same physical magnet.
    table = line.get_table()
    parents = dict(zip(table.env_name, table.parent_name))
    magnets = dict.fromkeys(parents[name] or name for name in line.element_names)
    signs = {}
    if selector == 'elements':
        signs = _selected_elements(selection, magnets)
        names = list(signs)
    elif selector == 'element_type':
        kinds = set(_selection_list(selection))
        names = [name for name in magnets if type(line.get(name)).__name__ in kinds]
    else:
        powered = set()
        for family in _selection_list(selection):
            if family not in line.vars:
                raise ValueError(f'Unknown lattice variable {family!r}')
            powered.update(line.ref[family].xdeps.controlled_targets)
        names = [name for name in magnets if line.ref[name] in powered]
    if not names:
        raise ValueError(f'{command}: {selector}={selection!r} selected no magnets on this line')

    metadata = line.metadata.get('tuning_errors', {})
    fitted = {row['element_name'] for key in ('sextupole_trim_errors', 'corrector_induced_fields')
              for model in metadata.get(key, []) for row in model['elements']}
    field = specification.get('field', 'main')
    targets = []
    for name in names:
        knob = command.replace('<element>', name)
        for target in _element_strength_refs(line, name, knob, field, fitted):
            targets.append((target, knob, signs.get(name, 1)))
    return targets


def _family_definition(families, suffix):
    """Name each command after its lattice family and correction group."""
    return dict(switch=f'on_{suffix}_corr', knobs=[
        dict(knob_name=f'{family}_{suffix}_corr', targets=[dict(variables=family)]) for family in families])


def _nonlinear_fields(line, name, element):
    """Yield the normal and skew nonlinear strength fields eligible for the ramp on this magnet."""
    ref = line.ref[name]
    for field in ('k2', 'k2s', 'k3', 'k3s'):
        if field in element._xofields:
            yield field, None, getattr(ref, field)
    fields = ['knl', 'ksl']
    # Relative errors already follow a sextupole or higher main excitation.
    nonlinear_main = isinstance(element, (xt.Sextupole, xt.Octupole))
    if isinstance(element, xt.Multipole):
        nonlinear_main = element.main_order >= 2
    if not nonlinear_main:
        fields += ['knl_rel', 'ksl_rel']
    for field in fields:
        values = getattr(element, field, ())
        for order in range(2, len(values)):
            target = getattr(ref, field)[order]
            if values[order] != 0 or target._expr is not None:
                yield field, order, target


def _ramp_strength(target, expression, switch, sources, independent, family=None):
    """Ramp independent lattice terms once. A term reading a ramped strength follows it."""
    if expression is None:
        return target._value * switch, True
    to_ramp, keep = [], []
    uses_ramp = False
    changed = False
    for sign, term in _terms(expression):
        deps = set(_dependencies(term))
        if deps.intersection(independent):
            keep.append((sign, term))
            continue
        # Some imported errors read the raw family directly instead of the host's k2 or k3.
        if family and not deps.isdisjoint(family):
            connected = _capture_field_expression(term, family)
            if connected is not term:
                term = connected
                deps = set(_dependencies(term))
                changed = True
        follows_strength = not deps.isdisjoint(sources)
        if switch in deps:
            factors = list(_factors(term))
            direct = factors.count(switch)
            if direct == 1 and follows_strength:
                # An earlier installer put an extra master on a live field.
                factors.remove(switch)
                original = reduce(mul, factors) if factors else 1.
                replacement, _ = _ramp_strength(target, original, switch, sources, independent)
                term = original if replacement is None else replacement
                changed = True
            elif direct or not follows_strength:
                has_one_factor = direct == 1 and all(f == switch or not _depends_on(f, switch) for f in factors)
                if not has_one_factor:
                    raise ValueError(f'Cannot verify a single {switch._key} factor in {target}')
        elif not follows_strength:
            to_ramp.append((sign, term))
            continue
        uses_ramp = True
        keep.append((sign, term))

    if not keep:
        return expression * switch, True
    if not any(term != 0 for _, term in to_ramp) and not changed:
        return None, uses_ramp
    if len(keep) == 1:
        sign, term = keep[0]
        strength = term if sign == 1 else -term
    else:
        strength = sum(sign * term for sign, term in keep)
    if to_ramp:
        strength = strength + sum(sign * term for sign, term in to_ramp) * switch
    return strength, True


def _shared_family_excitations(line, fields, main_targets, switch):
    """Share an effective excitation between a family's magnets and their field expressions."""
    families, by_magnet = {}, {}
    for target in main_targets:
        name, source, _, _ = fields[target]
        if getattr(source, '_owner', None) != line.env._xdeps_vref:
            continue
        base = _other_factor(source._expr, switch)
        if getattr(base, '_owner', None) == line.env._xdeps_vref and source._key == f'{base._key}_{switch._key}':
            by_magnet.setdefault(name, {})[base] = source
            continue
        if any(ref in fields or ref == switch for ref in _dependencies(source)):
            continue  # This family already follows an excitation in the plan.
        effective = f'{source._key}_{switch._key}'
        _check_variable_names(line, [effective])
        if effective in line.vars and line.ref[effective]._expr != source * switch:
            raise ValueError(f'{effective} already exists with a different excitation')
        families[source] = line.env._xdeps_vref[effective]
        by_magnet.setdefault(name, {})[source] = families[source]
    return families, by_magnet


def _recorded_field_trims(line, records):
    """Look up independent additive trims by their exact Xsuite field reference."""
    trims = {}
    switches = records.get('switches', {})
    for group, record in records.items():
        if not isinstance(record, dict):
            continue
        # Older prepared lines already record each octupole knob's quadrupoles.
        if group == 'second_order_chrom' and 'role' not in record:
            record = dict(record, role='independent_field', field='knl[3]', per_length=True)
        if record.get('role') != 'independent_field':
            continue
        members = record.get('element_groups', record.get('quadrupole_groups'))
        if members is None:
            continue
        gate = switches.get(group, SWITCH if group == 'second_order_chrom' else None)
        for knob, magnets in zip(record['knobs'], members, strict=True):
            for magnet in magnets:
                target = f"{line.ref[magnet]}.{record['field']}"
                sign, weight = record.get('coefficients', {}).get(target, (1, None))
                trims.setdefault(target, []).append((knob, gate, record.get('per_length', False), sign, weight))
    for knob, record in records.get('custom', {}).items():
        if isinstance(record['targets'], dict):
            for target, role in record['targets'].items():
                if role == 'independent_field':
                    sign, weight = record.get('coefficients', {}).get(target, (1, None))
                    trims.setdefault(target, []).append((knob, record['switch'], False, sign, weight))
    return trims


def _only_orbit_kicks(line, name, controls):
    """Recognize a zero-design multipole whose only fields are registered steering kicks."""
    for field in ('knl', 'ksl'):
        strengths = getattr(line[name], field)
        refs = getattr(line.ref[name], field)
        for order, value in enumerate(strengths):
            expr = refs[order]._expr
            if expr is None and value == 0.:
                continue
            knob = controls.get(field)
            if order != 0 or knob is None or knob not in line.vars or expr is None:
                return False
            kick = line.ref[knob]
            if any(term != 0. and not _depends_on(term, kick) for _, term in _terms(expr)):
                return False
    return True


def _nonlinear_inputs(line, records, switch):
    """Find eligible magnet strengths and the independent correction terms on each one."""
    field_trims = _recorded_field_trims(line, records)
    # Installed coil fits capture the sextupole's main excitation when connected.
    coil = {}
    for key in ('sextupole_trim_errors', 'corrector_induced_fields'):
        for model in line.metadata.get('tuning_errors', {}).get(key, []):
            for row in model['elements']:
                coil[row['element_name']] = row

    table = line.get_table()
    parents = dict(zip(table.env_name, table.parent_name))
    names = dict.fromkeys(parents[name] or name for name in line.element_names
                          if not isinstance(line.element_dict[name], xt.Replica))
    strength_fields = {'k2', 'k2s', 'k3', 'k3s', 'knl', 'ksl'}
    saved_fields = line.metadata.get('nominal_fields', {})
    # A lost nominal-field record cannot be recovered from a partially ramped magnet.
    nominal_variables = {key for key in line.vars.keys() if key.startswith('nominal_field_')}
    fields = {}
    nominal = []
    main_targets = set()
    for name in names:
        element = line.element_dict[name]
        if strength_fields.isdisjoint(element._xofields):
            continue
        if nominal_variables and isinstance(element, xt.Multipole) and name not in saved_fields:
            for field in ('knl', 'ksl'):
                for order in range(len(getattr(element, field))):
                    variable = f'nominal_field_{name}_{field}_{order}'
                    if variable in nominal_variables:
                        raise ValueError(f'{name}: {variable} exists without its saved nominal-field record')
        nominal.append(name)
        multipole_main = None
        if isinstance(element, xt.Multipole):
            main = main_field(line, name)
            if main and main['order'] >= 2:
                multipole_main = ('ksl' if main['is_skew'] else 'knl', main['order'])
        for field, order, target in _nonlinear_fields(line, name, element):
            if _depends_on(switch._expr, target):
                raise ValueError(f'{switch._key} depends on the strength it would control: {target}')
            expression, layers = _custom_layers(line, target, for_ramp=True)
            if layers and expression == 0:
                continue  # Only independent study controls drive this field.
            independent = []
            for knob_name, gate, per_length, sign, weight in field_trims.get(str(target), ()):
                knob = line.ref[knob_name]
                if any(_depends_on(term, knob) for _, term in layers):
                    continue  # This outer study trim is reapplied after the ramp.
                factor = element.length if per_length else 1.
                if not _has_additive_knob(target, knob, _switch_factor(line, gate), factor * sign,
                                          _weight_factor(line, weight), expression=expression):
                    raise ValueError(f'{target}: missing recorded trim {knob_name}')
                independent.append(knob)
            if field == 'ksl' and order == 3 and 'a4' in coil.get(name, {}):
                variable = coil[name]['a4']
                if variable not in line.vars:
                    raise ValueError(f'{name}: missing saved coil coefficient {variable}')
                independent.append(line.ref[variable])
            fields[target] = (name, expression, layers, independent)
            if field in ('k2', 'k2s', 'k3', 'k3s') or (field, order) == multipole_main:
                main_targets.add(target)
        # Older coil models used their excitation variable to drive the host itself.
        if 'excitation' in coil.get(name, {}):
            source = line.ref[coil[name]['excitation']]
            if _depends_on(line.ref[name].k2._expr, source):
                fields[source] = (name, source._expr, [], [])
                main_targets.add(source)

    # A generic Multipole keeps its clean main separately because errors share its knl/ksl arrays.
    live_sources = {}
    for name in nominal:
        saved = saved_fields.get(name, {})
        if saved.get('live_component'):
            live = line.ref[saved['live_component']]
            clean = line.ref[saved['components'][saved['live_component_key']]]
            expr = live._expr
            if expr == clean and clean._expr is not None:
                expr = clean._expr
            fields[live] = (name, expr, [], [])
            live_sources[live] = clean

    return fields, main_targets, live_sources, nominal, coil


def _clean_ramp_input(clean, switch, ramped):
    """Keep a nominal variable editable, expanding its formula if it already reads a ramped field."""
    deps = set(_dependencies(clean._expr))
    if switch in deps or not deps.isdisjoint(ramped):
        return clean._expr
    return clean


def _plan_nonlinear_fields(line, fields, main_targets, live_sources, coil, switch):
    """Plan upstream excitations first, so dependent harmonics inherit their ramp."""
    families, by_magnet = _shared_family_excitations(line, fields, main_targets, switch)
    # Plan in dependency order so a field can follow another magnet anywhere in the ring.
    graph = TopologicalSorter()
    for target, (_, expr, _, _) in fields.items():
        graph.add(target, *(ref for ref in _dependencies(expr) if ref in fields))
    # A prepared family can already supply its ramp through an intermediate variable.
    ramped = set(families.values())
    # Added errors can turn a bare family reference into a sum on a prepared magnet.
    suffix = '_' + switch._key
    for key in line.vars.keys():
        if key.endswith(suffix):
            source = _other_factor(line.ref[key]._expr, switch)
            if getattr(source, '_key', None) == key.removesuffix(suffix):
                ramped.add(line.ref[key])
    for target in main_targets:
        source = fields[target][1]
        if getattr(source, '_owner', None) == line.env._xdeps_vref:
            base = _other_factor(source._expr, switch)
            if base is not None and not _depends_on(base, switch):
                ramped.add(source)
    controlled_names = set()
    pending = {}
    for target in graph.static_order():
        name, expression, layers, independent = fields[target]
        if target in live_sources:
            clean = live_sources[target]
            if target._expr == clean:
                expression = _clean_ramp_input(clean, switch, ramped)
        if target in main_targets and expression in families:
            strength, uses_ramp = families[expression], True
        else:
            family = by_magnet.get(name) if target not in main_targets else None
            strength, uses_ramp = _ramp_strength(target, expression, switch, ramped, independent, family)
        if strength is not None:
            if (name in coil and 'excitation' not in coil[name] and target == line.ref[name].k2):
                raise ValueError(f'{name}: existing skew-trim coil fit was installed before '
                                 'the full nonlinear ramp; its excitation must be reviewed')
            pending[target] = _with_custom_layers(strength, layers)
        if uses_ramp:
            ramped.add(target)
            controlled_names.add(name)
    # A calibrated coil uses exactly the new host excitation, including its local trims.
    for name, row in coil.items():
        k2 = line.ref[name].k2
        if 'excitation' in row and k2 in pending:
            source = line.ref[row['excitation']]
            if source not in fields:
                pending[source] = pending[k2]

    # Dipole and quadrupole terms only change if the lattice explicitly ties them to the host family.
    for name, family in by_magnet.items():
        for field in ('knl', 'ksl'):
            array = getattr(line.ref[name], field)
            for order in range(min(2, len(getattr(line.get(name), field, ())))):
                expr = array[order]._expr
                if expr is not None and not _depends_on(expr, switch):
                    connected = _capture_field_expression(expr, family)
                    if connected is not expr:
                        pending[array[order]] = connected
    return families, pending, ramped, controlled_names


def _save_nonlinear_main_fields(line, records, nominal, switch, pending, ramped):
    """Keep clean reference strengths for relative errors before connecting any new fields."""
    saved_fields = line.metadata.get('nominal_fields', {})
    if saved_fields and any(name not in saved_fields for name in nominal):
        line.metadata['nominal_fields'] = saved_fields.copy()
    orbit_fields = {}
    for plane, field in (('x', 'knl'), ('y', 'ksl')):
        steering = records.get('orbit', {}).get(plane, {})
        for name, knob in _local_members(steering, 'correctors').items():
            orbit_fields.setdefault(name, {})[field] = knob
    for name in nominal:
        if name not in saved_fields and main_field(line, name) is not None:
            if name in orbit_fields and isinstance(line.element_dict[name], xt.Multipole):
                if _only_orbit_kicks(line, name, orbit_fields[name]):
                    continue
            record = remember_main_field(line, name)
            if record and record.get('live_component'):
                live = line.ref[record['live_component']]
                clean = live._expr
                expr = _clean_ramp_input(clean, switch, ramped)
                strength, _ = _ramp_strength(live, expr, switch, ramped, ())
                pending[live] = expr if strength is None else strength


def install_nonlinear_switch(line, definition=_DEFAULT_DEFINITION, *, check_only=False):
    """Ramp lattice fields of sextupole order and higher. Return the controlled magnets.

    The master starts at one. Direct family settings stay editable. A field tied to
    a ramped excitation follows its own formula. Independent correction trims keep
    their own controls. Run this after installing errors, and again after adding new
    nonlinear fields. Existing connections and the current setting are preserved.
    """
    if definition is None:
        return _skip_section('NONLINEAR')
    if definition is _DEFAULT_DEFINITION:
        definition = dict(knobs=[dict(knob_name='on_nonlinear')])
    records = line.metadata.get('correction_knobs', {})
    entries = _group_entries(definition)
    if len(entries) != 1 or not entries[0].get('knob_name') or 'switch' in definition:
        raise ValueError('NONLINEAR needs one knob_name for the ramp')
    name_of_switch = entries[0]['knob_name']
    _check_variable_names(line, [name_of_switch])
    # Xdeps can describe a connection before the new variable is installed.
    switch = line.env._xdeps_vref[name_of_switch]
    if records.get('switches', {}).get('nonlinear', name_of_switch) != name_of_switch:
        raise ValueError('The saved nonlinear master uses a different switch')
    # Older prepared files can have a separate ramp name recorded by the error installer.
    error_ramp = line.metadata.get('tuning_errors', {}).get('nonlinear_switch')
    link_error_ramp = error_ramp is not None and error_ramp != name_of_switch
    if link_error_ramp and line.ref[error_ramp]._expr not in (None, switch):
        raise ValueError(f'Installed errors already use a separately controlled ramp: {error_ramp}')
    fields, main_targets, live_sources, nominal, coil = _nonlinear_inputs(line, records, switch)
    families, pending, ramped, controlled_names = _plan_nonlinear_fields(
        line, fields, main_targets, live_sources, coil, switch)
    controlled = [name for name in nominal if name in controlled_names]
    if check_only:
        return controlled
    if name_of_switch not in line.vars:
        line[name_of_switch] = float(line[error_ramp]) if link_error_ramp else 1.
    if link_error_ramp and line.ref[error_ramp]._expr is None:
        line.ref[error_ramp] = switch
    _save_nonlinear_main_fields(line, records, nominal, switch, pending, ramped)
    for source, effective in families.items():
        if effective._key not in line.vars:
            line[effective._key] = source * switch
    for target, strength in pending.items():
        target._set_to_expr(strength)
    records = _knob_records(line)
    records['nonlinear_magnets'] = list(dict.fromkeys(records.get('nonlinear_magnets', []) + controlled))
    records.setdefault('switches', {})['nonlinear'] = name_of_switch
    return controlled


def _needs_magnet_trim(line, name, knob, target, switch, recorded, prefix, sign=1, weight=None):
    """Recognize the installed term before adding a trim to this magnet."""
    has_switch = switch is not None and switch in line.vars
    if target is not None and has_switch and _depends_on(line.ref[switch]._expr, target):
        raise ValueError(f'{switch} depends on the strength it would control: {target}')
    previous = recorded.get(name, knob)
    if previous != knob:
        raise ValueError(f'{name} already has {previous}; requested {knob}')
    if target is not None:
        expression, _ = _custom_layers(line, target, keep=knob)
        for ref in _dependencies(expression):
            key = getattr(ref, '_key', None)
            if isinstance(key, str) and key.startswith(prefix) and key != knob:
                raise ValueError(f'{target} already uses {key}; requested {knob}')
    if knob not in line.vars:
        return True
    if name not in recorded and knob in recorded.values() and (
            target is None or not _depends_on(expression, line.ref[knob])):
        return True  # Extend an already installed shared knob to another magnet.
    if target is not None and (switch is None or has_switch) and (weight is None or weight in line.vars):
        if _has_additive_knob(target, line.ref[knob], _switch_factor(line, switch),
                              sign, _weight_factor(line, weight), expression=expression):
            return False
    raise ValueError(f'{knob} exists without the expected connection to {name}. '
                     'Start from the source lattice to install the requested control.')


def _local_members(record, member_key):
    """Read the command that drives each recorded magnet, including shared commands."""
    groups = record.get('element_groups', record.get(member_key, []))
    result = {}
    for knob, members in zip(record.get('knobs', []), groups, strict=True):
        for name in [members] if isinstance(members, str) else members:
            result[name] = knob
    return result


def _record_trims(line, record, member_key, selected, units, field):
    """Record each command's physical hosts and any signed calibration weights."""
    commands = {name: values[0] for name, values in selected.items()}
    for name, knob in _local_members(record, member_key).items():
        commands.setdefault(name, knob)
    by_knob = {}
    for name, knob in commands.items():
        by_knob.setdefault(knob, []).append(name)
    groups = list(by_knob.values())
    record.update(knobs=list(by_knob), units=units, role='independent_field', field=field)
    record[member_key] = groups if member_key == 'magnet_groups' else list(commands)
    if any(len(group) > 1 for group in groups):
        record['element_groups'] = groups
    for name, (_, sign, weight) in selected.items():
        if sign != 1 or weight is not None:
            record.setdefault('coefficients', {})[f'{line.ref[name]}.{field}'] = [sign, weight]


def _selected_elements(selection, candidates):
    """Return each selected element and its optional signed coefficient."""
    if not isinstance(selection, dict):
        return dict.fromkeys(_select_elements(selection, candidates), 1)
    if not selection or any(name not in candidates or sign not in (-1, 1)
                            for name, sign in selection.items()):
        raise ValueError('Signed elements need exact magnet names and signs +1 or -1')
    return selection


def _add_local_names(selected, members, command, weight):
    """Expand a command template for each magnet or use one shared command."""
    for name, sign in members.items():
        if name in selected:
            raise ValueError(f'Multiple local trims requested on {name}')
        selected[name] = (command.replace('<element>', name), sign, weight)


def _check_local_names(line, names, switch, weights):
    """Keep calibration weights, command names and the group switch independent."""
    if switch in names or switch in weights or set(names).intersection(weights):
        raise ValueError('Use distinct names for knobs, weights and their switch')
    _check_variable_names(line, [switch, *names, *weights])
    for name in weights:
        if name in line.vars and line.ref[name]._expr is not None:
            raise ValueError(f'{name} must be an independent calibration weight')


def _missing_orbit_correctors(line, layout, entries):
    """Return the names and host quadrupoles for correctors to insert at quad entrances."""
    active = set(line.element_names)
    new_correctors = {}
    prefixes = set()
    for _, target, _ in entries:
        if not isinstance(target['elements'], dict):
            for pattern in _selection_list(target['elements']):
                prefix = _element_prefix(pattern)
                if prefix:
                    prefixes.add(prefix)
    for quad in dict.fromkeys(layout.rows.match(element_type='Quadrupole').env_name):
        for prefix in sorted(prefixes):
            name = prefix + quad
            if name in active:
                continue
            if name in line.element_dict:
                raise ValueError(f'{name} already exists outside the selected line')
            new_correctors[name] = quad
    return new_correctors


def _orbit_planes(line, layout):
    """Read corrector directions from the lattice and from earlier quadrupole insertions."""
    prototype_plane = {'corrector_h': 'x', 'corrector_v': 'y'}
    planes = {name: prototype_plane.get(getattr(line.get(name), 'prototype', None))
              for name in line.element_names}
    # Xsuite also reports the original prototype for cloned correctors when available.
    for name, base in zip(line.element_names, getattr(layout, 'base_prototype', ())):
        if planes[name] is None:
            planes[name] = prototype_plane.get(base)
    # Ideal correctors added at quadrupoles have their plane in the installation record.
    records = line.metadata.get('correction_knobs', {})
    added = set(records.get('added_correctors', []))
    if added:
        orbit = records.get('orbit', {})
        horizontal = set(orbit.get('x', {}).get('correctors', []))
        vertical = set(orbit.get('y', {}).get('correctors', []))
        for name in added.intersection(planes):
            if planes[name] is None and (name in horizontal) != (name in vertical):
                planes[name] = 'x' if name in horizontal else 'y'
    return planes


def _orbit_knobs_by_plane(planes, entries, new_correctors):
    """Infer the kick plane from the prototype. Untyped magnets need an explicit field."""
    correctors = {'x': {}, 'y': {}}
    active = dict.fromkeys([*planes, *new_correctors])
    for command, target, weight in entries:
        field = target.get('field')
        if field not in (None, 'knl[0]', 'ksl[0]'):
            raise ValueError('Orbit correctors use knl[0] or ksl[0]')
        fallback = {'knl[0]': 'x', 'ksl[0]': 'y'}.get(field)
        selection = target['elements']
        members = _selected_elements(selection, active)
        inferred = {}
        # A new corrector inherits the direction of the family whose prefix it extends.
        if not fallback and any(n in new_correctors for n in members):
            for pattern in _selection_list(selection):
                prefix = _element_prefix(pattern)
                if prefix:
                    directions = {p for n, p in planes.items() if n.startswith(prefix)}
                    if len(directions) != 1 or None in directions:
                        raise ValueError(f'{command}: specify field to create correctors at quadrupoles')
                    inferred.update(dict.fromkeys((n for n in new_correctors if n.startswith(prefix)), directions.pop()))
        for name, sign in members.items():
            plane = planes.get(name) or inferred.get(name) or fallback
            if plane is None:
                raise ValueError(f'{name}: unknown corrector direction. Set field to knl[0] or ksl[0].')
            if fallback is not None and plane != fallback:
                raise ValueError(f'{name}: lattice plane is {plane}, field {field} requests {fallback}')
            _add_local_names(correctors[plane], {name: sign}, command, weight)
    return correctors


def install_orbit_knobs(line, definition=_DEFAULT_DEFINITION, *, at_all_quads=False, check_only=False):
    """Install zero-valued orbit trims and record correctors by plane.

    The corrector_h and corrector_v prototypes identify the kick plane.
    For a generic corrector, select knl[0] or ksl[0] in the target. With at_all_quads=True, add missing
    horizontal/vertical correctors at quadrupole entrances. Preserve existing
    correctors and their expressions in both cases.
    The trims represent kicks in radians: -knl[0] for x and +ksl[0] for y.
    """
    if definition is None:
        return _skip_section('ORBIT')
    if definition is _DEFAULT_DEFINITION:
        definition = dict(switch='on_orbit_corr', knobs=[
            dict(knob_name='orbit_corr_<element>_x', targets=[dict(elements='hcor_*', field='knl[0]')]),
            dict(knob_name='orbit_corr_<element>_y', targets=[dict(elements='vcor_*', field='ksl[0]')])])
    circuits = line.metadata.get('correction_knobs', {})
    switch = definition.get('switch')
    entries, weights = _ring_targets(definition, 'elements')
    previous_switch = circuits.get('switches', {}).get('orbit', switch)
    if previous_switch != switch:
        raise ValueError(f'Orbit correction uses {previous_switch}; requested {switch}. '
                         'Start from the source lattice to rename it.')
    # Plan missing magnets first; a knob conflict must leave the layout intact.
    layout = line.get_table()
    new_correctors = _missing_orbit_correctors(line, layout, entries) if at_all_quads else {}
    planes = _orbit_planes(line, layout)
    correctors = _orbit_knobs_by_plane(planes, entries, new_correctors)
    orbit_knobs = list(dict.fromkeys(knob for plane in correctors.values() for knob, _, _ in plane.values()))
    _check_local_names(line, orbit_knobs, switch, weights)
    missing = []
    for plane, field, sign in [('x', 'knl', -1), ('y', 'ksl', 1)]:
        record = circuits.get('orbit', {}).get(plane, {})
        recorded = _local_members(record, 'correctors')
        for name, (knob, coefficient, weight) in correctors[plane].items():
            target = None
            if name not in new_correctors:
                if len(getattr(line[name], field)) == 0:
                    raise ValueError(f'{name} has no {field}[0] for orbit correction')
                target = getattr(line.ref[name], field)[0]
            if _needs_magnet_trim(line, name, knob, target, switch, recorded, 'orbit_corr_', sign * coefficient, weight):
                missing.append((name, knob, field, sign * coefficient, weight))
    if check_only:
        return orbit_knobs

    if new_correctors:
        line.insert([line.env.new(name, xt.Multipole, knl=[0], ksl=[0], at=quad + '@start')
                     for name, quad in new_correctors.items()])
        # Insertion determines the final order of the newly placed correctors.
        for plane, members in correctors.items():
            correctors[plane] = {name: members[name] for name in line.element_names if name in members}
        orbit_knobs = list(dict.fromkeys(knob for plane in correctors.values() for knob, _, _ in plane.values()))
    _install_switch(line, switch)
    gate = _switch_factor(line, switch)
    _install_weights(line, weights)
    for name, knob, field, sign, weight in missing:
        if knob not in line.vars:
            line[knob] = 0.
        term = sign * gate * line.ref[knob]
        if weight is not None:
            term *= line.ref[weight]
        getattr(line.ref[name], field)[0] += term

    circuits = _knob_records(line)
    orbit = circuits.setdefault('orbit', {})
    for plane, members in correctors.items():
        field = 'knl[0]' if plane == 'x' else 'ksl[0]'
        _record_trims(line, orbit.setdefault(plane, {}), 'correctors', members, 'rad', field)
        setattr(line, f'steering_correctors_{plane}', orbit[plane]['correctors'])
    _record_switch(circuits, 'orbit', switch)
    added = circuits.setdefault('added_correctors', [])
    added.extend(name for name in new_correctors if name not in added)
    print('H/V correctors:', [len(orbit[p]['correctors']) for p in 'xy'])
    return orbit_knobs


def _install_magnet_knobs(line, definition, group, check_only):
    """Install one local k1 trim per selected quadrupole or one ksl[1] trim per selected sextupole."""
    if definition is None:
        return _skip_section(group.upper())
    if group == 'optics':
        kind, field, units = 'Quadrupole', 'k1', 'm^-2'
        member_key, prefix = 'quadrupoles', ('dk1_corr_optics_', 'dk1_corr_optimics_')
    else:
        kind, field, units = 'Sextupole', 'ksl[1]', 'm^-1'
        member_key, prefix = 'magnet_groups', 'dk1sl_coupling_'
    records = line.metadata.get('correction_knobs', {})
    switch = definition.get('switch')
    previous_switch = records.get('switches', {}).get(group, switch)
    if previous_switch != switch:
        raise ValueError(f'{group} already uses {previous_switch}; requested {switch}. '
                         'Start from the source lattice to rename it.')
    record = records.get(group, {})
    if group == 'coupling' and 'element_groups' not in record:
        for pieces in record.get('magnet_groups', []):
            if len(pieces) > 1:
                raise ValueError(f'Cannot reinterpret a split-magnet coupling knob as independent trims: {pieces}')
    recorded = _local_members(record, member_key)
    table = line.get_table()
    magnets = dict.fromkeys(table.env_name[table.element_type == kind])
    selected = {}
    entries, weights = _ring_targets(definition, 'elements', 'element_type')
    for command, target, weight in entries:
        if target.get('field', field) != field:
            raise ValueError(f'{group} trims use {field}')
        if 'elements' in target:
            members = _selected_elements(target['elements'], magnets)
            if not members:
                raise ValueError(f"No {kind} magnets match {target['elements']!r} on this line")
        else:
            if _selection_list(target['element_type']) != [kind]:
                raise ValueError(f'{group} trims require {kind} hosts')
            members = dict.fromkeys(magnets, 1)
        _add_local_names(selected, members, command, weight)

    names = list(dict.fromkeys(knob for knob, _, _ in selected.values()))
    _check_local_names(line, names, switch, weights)
    missing = []
    for name, (knob, sign, weight) in selected.items():
        if group == 'optics':
            target = line.ref[name].k1
        else:
            if len(line[name].ksl) < 2:
                raise ValueError(f'{name} has no ksl[1] for its coupling trim')
            target = line.ref[name].ksl[1]
        if _needs_magnet_trim(line, name, knob, target, switch, recorded, prefix, sign, weight):
            missing.append((target, knob, sign, weight))
    if check_only:
        return names

    _install_switch(line, switch)
    _install_weights(line, weights)
    for target, knob, sign, weight in missing:
        if knob not in line.vars:
            line[knob] = 0.
        _apply_strength_knob(line, target, knob, 'additive', switch, (sign, weight))

    records = _knob_records(line)
    _record_switch(records, group, switch)
    _record_trims(line, records.setdefault(group, {}), member_key, selected, units, field)
    return names


def install_optics_knobs(line, definition=_DEFAULT_DEFINITION, *, check_only=False):
    """Add a local quadrupole gradient [m^-2] to k1 for each selected quadrupole."""
    if definition is _DEFAULT_DEFINITION:
        definition = dict(switch='on_optics_corr', knobs=[
            dict(knob_name='dk1_corr_optics_<element>', targets=[dict(element_type='Quadrupole')])])
    return _install_magnet_knobs(line, definition, 'optics', check_only)


def install_coupling_knobs(line, definition=_DEFAULT_DEFINITION, *, check_only=False):
    """Add an integrated skew-quadrupole strength [m^-1] to ksl[1] on each selected sextupole."""
    if definition is _DEFAULT_DEFINITION:
        definition = dict(switch='on_coupling_corr', knobs=[
            dict(knob_name='dk1sl_coupling_<element>', targets=[dict(element_type='Sextupole')])])
    return _install_magnet_knobs(line, definition, 'coupling', check_only)


# Shared IP switches and calibration state

def _ip_entries(section, ip=None, components=()):
    """Select the requested IP and observable from a knob group's commands."""
    # Dispersion has one observable per group. Coupling and waist groups have two.
    keys = ['targets', 'match_at', 'exit']
    allowed = ()
    if components:
        keys.append('component')
        if components[0] in ('ax', 'ay'):
            allowed = ('ax', 'ay')
            keys.append('entrance')
        else:
            allowed = ('real', 'imag')
    entries = _group_entries(section, *keys)
    seen = set()
    for knob in entries:
        command = knob['knob_name']
        missing = [key for key in keys if key not in knob]
        if missing:
            raise ValueError(f"{command}: missing IP knob entries {', '.join(missing)}")
        ip_component = knob.get('component')
        if allowed and ip_component not in allowed:
            raise ValueError(f"{command}: choose component {' or '.join(allowed)}")
        role = (knob['match_at'], ip_component)
        if role in seen:
            raise ValueError(f'{command}: duplicate IP knob for {role[0]} and this observable')
        seen.add(role)
    if ip is not None and not any(k['match_at'] == ip for k in entries):
        raise ValueError(f'No IP knob is defined at {ip}')
    return [k for k in entries if (ip is None or k['match_at'] == ip)
            and (not components or k.get('component') in components)]


def _ip_by_location(section, ip=None, component=None):
    """Select one command per location for the requested calibration."""
    entries = _ip_entries(section, ip, (component,) if component else ())
    if not entries and ip is not None:
        raise ValueError(f'{ip}: no {component or "dispersion"} command is defined for this calibration')
    return {k['match_at']: k for k in entries}


def _reset_ip_shift(line, ip, command, weights):
    """Zero the fitted shift, keeping its group enabled while another command is in use."""
    records = line.metadata['correction_knobs']
    line[command] = 0.
    switches = records['switches']
    switch = switches[command]
    if switch is not None and not any(name != command and gate == switch and name in line.vars
                                      and line[name] != 0. for name, gate in switches.items()):
        line[switch] = 0.
    joint = records.get('ip_setpoints', {}).get(ip, {})
    offsets = list(joint.get('individual_offsets', {}).get(command, ()))
    offsets.extend(weight + '_offset' for weight in weights)
    for name in offsets:
        if name in line.vars:
            line[name] = 0.
    for trim in joint.get('trims', {}).values():
        name = trim['weights'].get(command)
        if name and name not in weights:
            line[name] = 0.


def _signed_ip_elements(target):
    """Expand an exact name, a list, or an explicitly signed group of magnets."""
    elements = target['elements']
    if isinstance(elements, dict):
        if not elements or any(sign not in (-1, 1) for sign in elements.values()):
            raise ValueError('A signed IP magnet group needs +1 or -1 for each element')
        return elements
    return dict.fromkeys(_selection_list(elements), 1)


def _fit_weights(knob):
    """Return each adjustable weight and its magnets, in the order used by Xsuite match."""
    weights = {}
    for target in knob['targets']:
        name = _weight_name(target)
        if name is None:
            raise ValueError(f"{knob['knob_name']}: calibration needs a named weight on each target")
        weights[name] = _signed_ip_elements(target)
    return weights


def _check_ip_names(line, names, switch=None):
    """IP calibration varies each named weight independently from all other commands."""
    if len(set(names)) != len(names) or switch in names:
        raise ValueError('IP commands, weights and their group switch need distinct names')
    _check_variable_names(line, [switch, *names])


def _check_waist_hosts(line, knob, magnets, positions):
    """The eight integrated normal trims must span the IP, four on each side."""
    ip, end = knob['match_at'], knob['exit']
    start = knob['entrance']
    if start not in positions or len(magnets) != 8:
        raise ValueError(f'{ip}: waist calibration requires an entrance and eight quadrupoles')
    # Measure from the entrance so an insertion can cross the ring origin.
    size = len(line.element_names)
    ip_index, end_index = ((positions[n] - positions[start]) % size for n in (ip, end))
    indices = [(positions[n] - positions[start]) % size for n in magnets]
    if sum(i < ip_index for i in indices) != 4 or sum(ip_index < i < end_index for i in indices) != 4:
        raise ValueError(f'{ip} requires four trims on each side inside its boundaries')
    if any(not isinstance(line.get(n), xt.Quadrupole) or line.get(n).length <= 0 for n in magnets):
        raise ValueError(f'{ip}: each waist trim needs a thick quadrupole')


def _ip_layout(line, group, knob, positions):
    """Check that the requested trim hosts can produce the specified local bump."""
    ip, end = knob['match_at'], knob['exit']
    if ip not in positions or end not in positions or ip == end:
        raise ValueError(f'{ip}: choose an IP and a separate downstream exit on this line')
    targets = knob['targets']
    if not targets or any('elements' not in t or set(t) - {'elements', 'weight'} for t in targets):
        raise ValueError(f"{knob['knob_name']}: IP targets use elements and an optional weight")
    hosts = [_signed_ip_elements(t) for t in targets]
    magnets = [magnet for host in hosts for magnet in host]
    named = {t['weight']['name']: h for t, h in zip(targets, hosts) if 'weight' in t}
    if group.startswith('ip_vertical_dispersion'):
        expected = [(-1, 1)] * 4
        if group == _SDM_SLOPE_GROUP:
            expected = [(-1, 1), (-1, 1), (1,), (1,)]
        if sorted(tuple(sorted(h.values())) for h in hosts) != expected:
            raise ValueError(f'{ip}: expected four skew-trim groups with signs {expected}')
        if len(set(magnets)) != len(magnets) or any(
                n not in positions or not isinstance(line.get(n), xt.Sextupole) for n in magnets):
            raise ValueError(f'{ip}: use distinct sextupoles on the selected line')
        record = dict(ip=ip, exit=end, weight_elements=named)
    else:
        if any(len(h) != 1 or next(iter(h.values())) != 1 for h in hosts) or any(
                '*' in n or n not in positions for n in magnets):
            raise ValueError(f'{ip}: each coupling or waist target needs one exact magnet name on the line')
        if len(set(magnets)) != len(magnets):
            raise ValueError(f'{ip}: use one independent trim per magnet')
        named = {weight: next(iter(host)) for weight, host in named.items()}
        if group == 'ip_waist':
            _check_waist_hosts(line, knob, magnets, positions)
            record = dict(ip=ip, entrance=knob['entrance'], exit=end, plane=knob['component'][-1], weight_elements=named)
        else:
            if group == 'ip_f1010' and len(magnets) != 8:
                raise ValueError(f'{ip}: give eight trims for the four-component coupling bump')
            for n in magnets:
                _ip_skew_field(line, n)
            record = dict(ip=ip, exit=end, component=knob['component'], weights=named)
    fixed = [h for t, h in zip(targets, hosts) if 'weight' not in t]
    if fixed:
        record['fixed_targets'] = fixed
    return record


def _check_ip_rdt_connections(line, knob, switch, records):
    """Check that the recorded RDT weights still drive their integrated skew trims."""
    command = knob['knob_name']
    gate = _switch_factor(line, switch)
    joint = records.get('ip_setpoints', {}).get(knob['match_at'], {})
    if ('individual_offsets' in joint or 'absolute_targets' in joint) and command in joint['commands'].values():
        gate = gate * line.ref['ip_corr']
    if line.ref[command]._expr is not None:
        raise ValueError(f'{command} must be an independent RDT command')
    for target in knob['targets']:
        magnet = next(iter(_signed_ip_elements(target)))
        field, scale = _ip_skew_field(line, magnet)
        weight = _weight_name(target)
        if weight is not None and line.ref[weight]._expr is not None:
            raise ValueError(f'{weight} must be an independent RDT weight')
        if not _has_additive_knob(field, line.ref[command], _weight_factor(line, weight), scale, gate):
            raise ValueError(f'{command} is missing its expected skew trim on {magnet}')


def _install_ip_controls(line, section, group, ip, components, check_only):
    """Connect named IP commands to the specified integrated fields through one group switch."""
    entries = _ip_entries(section, ip, components)
    switch = section.get('switch')
    records = line.metadata.get('correction_knobs', {})
    switches = records.get('switches', {})
    installed = records.get(group, {}).get('knobs', {})
    positions = {name: i for i, name in enumerate(line.element_names)}
    if (switch is not None and switch in line.vars
            and (switch not in switches.values() or line.ref[switch]._expr is not None)):
        raise ValueError(f'{switch} already exists outside the installed IP switches')
    names, additions = [], []
    for knob in entries:
        command = knob['knob_name']
        controls = [command, *(_weight_name(t) for t in knob['targets'] if 'weight' in t)]
        layout = _ip_layout(line, group, knob, positions)
        names.extend(controls)
        if command in installed:
            if (layout != installed[command] or switches.get(command) != switch
                    or any(name not in line.vars for name in controls)
                    or (switch is not None and switch not in line.vars)):
                raise ValueError(f'{command} already has different trim connections or controls. '
                                 'Install the current recipe on the source lattice.')
            if group in ('ip_f1001', 'ip_f1010'):
                _check_ip_rdt_connections(line, knob, switch, records)
            continue
        if group.startswith('ip_vertical_dispersion'):
            old = 'ip_vertical_dispersion_slope_v2' if group == _SDM_SLOPE_GROUP else group + '_v2'
            old_knobs = records.get(old, {}).get('knobs', {})
            if any(v['ip'] == knob['match_at'] for v in (*installed.values(), *old_knobs.values())):
                raise ValueError(f'{command}: a dispersion knob is already installed. Use the source lattice.')
        if any(name in line.vars for name in controls):
            raise ValueError(f'{command} would reuse a control already present on this line. Use the source lattice.')
        additions.append((knob, layout))

    _check_ip_names(line, names, switch)
    if additions and not check_only:
        records = _knob_records(line)
        if switch is not None and switch not in line.vars:
            line[switch] = 0.
        for knob, layout in additions:
            command = knob['knob_name']
            line[command] = 0.
            correction = _switch_factor(line, switch) * line.ref[command]
            for target in knob['targets']:
                weight = _weight_name(target)
                if weight is not None:
                    line[weight] = target['weight']['value']
                coefficient = _weight_factor(line, weight)
                for magnet, sign in _signed_ip_elements(target).items():
                    if group == 'ip_waist':
                        line.ref[magnet].k1 += (correction * coefficient) / line.ref[magnet].length
                    elif group.startswith('ip_vertical_dispersion'):
                        line.ref[magnet].ksl[1] += sign * (correction * coefficient)
                    else:
                        field, scale = _ip_skew_field(line, magnet)
                        base = field._expr if field._expr is not None else field._value
                        field._set_to_expr(base + scale * coefficient * correction)
            _record_switch(records, command, switch)
            records.setdefault(group, {}).setdefault('knobs', {})[command] = layout
    return [knob['knob_name'] for knob in entries]


def _connect_skew_probe(model, name, elements):
    """Use a weight as an independent integrated skew trim on the calibration copy."""
    model[name] = 0.
    for magnet, sign in elements.items():
        field, scale = _ip_skew_field(model, magnet)
        field._set_to_expr(field._expr + sign * scale * model.ref[name])


# IP dispersion (dy and dpy)

_SDM_SLOPE_GROUP = 'ip_vertical_dispersion_slope_sdm'


def _sdm_slope_definitions():
    """Return the earlier 107 Z slope calibration: two SDM trims and two signed SDY pairs per IP."""
    # IP, exit, SDM indices (L/R), SDY indices (L/R), weights (SDM L/R then SDY L/R).
    layouts = [
        ('ipa', 'bpm_qd7r.0', (6, 0), (12, 0),
         (-0.0860099902212, 0.0929484431664, -2.8640803934e-5, -8.87244181893e-6)),
        ('ipd', 'bpm_qd7r.1', (0, 2), (0, 4),
         (-0.0860123006112, 0.0929453006709, -2.86408395203e-5, -8.87239781093e-6)),
        ('ipg', 'bpm_qd7r.2', (2, 4), (4, 8),
         (-0.0860123325882, 0.0929487618488, -2.86407299193e-5, -8.87243705119e-6)),
        ('ipj', 'bpm_qd7r.3', (4, 6), (8, 12),
         (-0.0860148266712, 0.092945379957, -2.86407048612e-5, -8.87238661326e-6)),
    ]
    knobs = []
    for ip, exit_name, (sdm_left, sdm_right), (sdy_left, sdy_right), weights in layouts:
        hosts = [('sdm_left', f'sdm1l.{sdm_left}'), ('sdm_right', f'sdm1r.{sdm_right}'),
                 ('sdy_left', {f'sdy2l.{sdy_left}': 1, f'sdy1l.{sdy_left}': -1}),
                 ('sdy_right', {f'sdy1r.{sdy_right}': 1, f'sdy2r.{sdy_right}': -1})]
        targets = [dict(elements=elements, weight=dict(name=f'{ip}_dpy_v2_weight_{side}', value=value))
                   for (side, elements), value in zip(hosts, weights)]
        knobs.append(dict(knob_name=f'{ip}_dpy_v2_corr', match_at=ip, exit=exit_name, targets=targets))
    return dict(switch='on_ip_dpy_v2_corr', knobs=knobs)


def install_ip_dy_knob(line, definitions, *, ip=None, check_only=False):
    """Install the paired SDY/SFX dy knob from IP_DY, switched off. Omit ip for all listed IPs."""
    if definitions is None:
        return _skip_section('IP_DY')
    return _install_ip_controls(line, definitions, 'ip_vertical_dispersion', ip, (), check_only)


def install_ip_dpy_knob(line, definitions, *, ip=None, check_only=False):
    """Install the paired SDY/SFX slope knob from IP_DPY, switched off. Omit ip for all listed IPs."""
    if definitions is None:
        return _skip_section('IP_DPY')
    return _install_ip_controls(line, definitions, 'ip_vertical_dispersion_slope', ip, (), check_only)


def install_ip_dpy_knob_v2(line, *, ip=None, check_only=False):
    """Install the optional 107 Z SDM/SDY slope knob, initially off. Omit ip for all four IPs.

    At IPD use ipd_dpy_v2_corr and on_ip_dpy_v2_corr. The dispersion exit target is bpm_qd7r.1.
    """
    return _install_ip_controls(line, _sdm_slope_definitions(), _SDM_SLOPE_GROUP, ip, (), check_only)


def _dispersion_targets(reference, ip, exit_name, quantity, value):
    """Change one IP dispersion coordinate and hold the other and both exit coordinates fixed."""
    targets = {q: reference[q, ip] for q in ('dy', 'dpy')}
    targets[quantity] = value
    return [xt.TargetSet(at=ip, tol=1e-10, **targets),
            xt.TargetSet(at=exit_name, tol=1e-10, dy=reference['dy', exit_name],
                         dpy=reference['dpy', exit_name])]


def _bipolar_weights(model, names, minus_targets, plus_targets, amplitude, step, optics):
    """Fit integrated trim shifts from zero at each endpoint and take their central difference."""
    zero = dict.fromkeys(names, 0.)
    endpoints = []
    for targets in (minus_targets, plus_targets):
        model.set(zero)
        model.match(**optics, vary=xt.VaryList(list(names), step=step), targets=targets, verbose=False)
        endpoints.append({name: float(model[name]) for name in names})
    model.set(zero)
    minus, plus = endpoints
    return {name: (plus[name] - minus[name]) / (2 * amplitude) for name in names}


def _ip_twiss_method(line, method):
    """Use the requested method, then the line's default, then its radiation setting."""
    if method is not None:
        return method
    return line.twiss_default.get('method') or ('4d' if line._radiation_model is None else '6d')


def _match_ip_dispersion(line, definitions, quantity, group, ip, amplitude, step, method):
    """Calibrate dispersion shifts on the operating optics with the selected commands off."""
    if not all(isfinite(v) and v > 0 for v in (amplitude, step)):
        raise ValueError('step and amplitude must be finite and positive')
    selected = _ip_by_location(definitions, ip)
    probes = {location: _fit_weights(entry) for location, entry in selected.items()}
    if not selected:
        return {}
    model = line.copy()
    if method == '4d':
        model.configure_radiation(model=None)
    method = _ip_twiss_method(model, method)
    _install_ip_controls(model, definitions, group, ip, (), check_only=False)
    for entry in selected.values():
        model[entry['knob_name']] = 0.
    optics = dict(method=method, chrom=False)
    reference = model.twiss(**optics)

    fitted = {}
    for location, entry in selected.items():
        # On the copy, vary the integrated strengths directly, leaving all operating switches alone.
        names = probes[location]
        for name, hosts in names.items():
            _connect_skew_probe(model, name, hosts)
        center = reference[quantity, location]
        minus = _dispersion_targets(reference, location, entry['exit'], quantity, center - amplitude)
        plus = _dispersion_targets(reference, location, entry['exit'], quantity, center + amplitude)
        weights = _bipolar_weights(model, names, minus, plus, amplitude, step, optics)
        fitted[location] = dict(weights=weights)

    # Publish only after all selected IPs have converged on the copy.
    _install_ip_controls(line, definitions, group, ip, (), check_only=False)
    for location, values in fitted.items():
        command = selected[location]['knob_name']
        _reset_ip_shift(line, location, command, values['weights'])
        line.set(values['weights'])
    return fitted


def match_ip_dy_knob(line, definitions, *, ip=None, amplitude=1e-4, step=1e-7, method=None):
    """Calibrate a local shift in IP dy [m], holding IP dpy and exit dispersion fixed.

    Fit equal positive and negative changes from the current IP dy.
    The fitted knob is left off. By default use the study's Twiss method, or 6D with
    radiation on and 4D with radiation off.
    """
    return _match_ip_dispersion(line, definitions['IP_DY'], 'dy', 'ip_vertical_dispersion',
                                ip, amplitude, step, method)


def match_ip_dpy_knob(line, definitions, *, ip=None, amplitude=1e-4, step=1e-7, method=None):
    """Calibrate a local shift in IP dpy, holding IP dy and exit dispersion fixed.

    Fit equal positive and negative changes from the current IP dpy.
    The fitted knob is left off. By default use the study's Twiss method, or 6D with
    radiation on and 4D with radiation off.
    """
    return _match_ip_dispersion(line, definitions['IP_DPY'], 'dpy', 'ip_vertical_dispersion_slope',
                                ip, amplitude, step, method)


def match_ip_dpy_knob_v2(line, *, ip=None, amplitude=1e-4, step=1e-7, method=None):
    """Fit the optional SDM/SDY knob for a shift in IP dpy, holding IP dy and exit dy/dpy fixed.

    Fit the ±amplitude response around the operating optics, then leave the knob off.
    Omit ip for all four 107 Z locations.
    """
    return _match_ip_dispersion(line, _sdm_slope_definitions(), 'dpy', _SDM_SLOPE_GROUP,
                                ip, amplitude, step, method)


# IP coupling (f1001 and f1010)

RDT_COMPONENTS = ('f1001.real', 'f1001.imag', 'f1010.real', 'f1010.imag')


def _ip_skew_field(line, magnet):
    """Return the skew field and its conversion from integrated strength [m^-1]."""
    element = line.get(magnet)
    ref = line.ref[magnet]
    if isinstance(element, xt.Quadrupole) and element.length > 0:
        return ref.k1s, 1. / ref.length
    if isinstance(element, xt.Sextupole) and len(element.ksl) >= 2:
        return ref.ksl[1], 1.
    raise ValueError(f'{magnet}: expected a finite-length quadrupole or a sextupole with ksl[1]')


def _install_ip_rdt(line, definitions, resonance, components, *, ip, check_only):
    """Add the requested RDT commands to the integrated skew strengths [m^-1]."""
    if definitions is None:
        return _skip_section('IP_' + resonance.upper())
    return _install_ip_controls(line, definitions, 'ip_' + resonance, ip, components, check_only)


def install_ip_f1001_real_knob(line, definitions, *, ip=None, check_only=False):
    """Install the real f1001 knob at the selected IP or at every IP in IP_F1001."""
    return _install_ip_rdt(line, definitions, 'f1001', ('real',), ip=ip, check_only=check_only)


def install_ip_f1001_imag_knob(line, definitions, *, ip=None, check_only=False):
    """Install the imaginary f1001 knob at the selected IP or at every IP in IP_F1001."""
    return _install_ip_rdt(line, definitions, 'f1001', ('imag',), ip=ip, check_only=check_only)


def install_ip_f1001_knobs(line, definitions, *, ip=None, check_only=False):
    """Install both f1001 knobs at the selected IPs, preserving existing settings and weights."""
    return _install_ip_rdt(line, definitions, 'f1001', ('real', 'imag'), ip=ip, check_only=check_only)


def install_ip_f1010_real_knob(line, definitions, *, ip=None, check_only=False):
    """Install the real sum-resonance knob at one or all IPs, initially switched off."""
    return _install_ip_rdt(line, definitions, 'f1010', ('real',), ip=ip, check_only=check_only)


def install_ip_f1010_imag_knob(line, definitions, *, ip=None, check_only=False):
    """Install the imaginary sum-resonance knob at one or all IPs, initially switched off."""
    return _install_ip_rdt(line, definitions, 'f1010', ('imag',), ip=ip, check_only=check_only)


def install_ip_f1010_knobs(line, definitions, *, ip=None, check_only=False):
    """Install both sum-resonance knobs from IP_F1010."""
    return _install_ip_rdt(line, definitions, 'f1010', ('real', 'imag'), ip=ip, check_only=check_only)


def _f1001_targets(at, value):
    """Match both components of the complex f1001 at one location."""
    return [xt.Target('f1001.real', at=at, value=value.real, tol=1e-9),
            xt.Target('f1001.imag', at=at, value=value.imag, tol=1e-9)]


def match_ip_f1001_knobs(line, definitions, *, ip=None, step=1e-7, method=None):
    """Fit closed real and imaginary f1001 knobs at the selected IPs using Xsuite match.

    Fit the slopes at ±1e-4 about the current optics, closing the bump at the exit.
    By default use the line's Twiss method, or 6D with radiation and 4D without it.
    Return weights by IP. Fitted commands finish at zero; a shared switch stays on for active siblings.
    """
    fits = _match_rdt_knobs(line, {'IP_F1001': definitions}, RDT_COMPONENTS[:2],
                            ip=ip, amplitude=1e-4, step=step, method=method)
    return {location: fit['weights'] for location, fit in fits.items()}


def _coupling_shift_targets(reference, ip, end, components, quantity, shift):
    """Change one RDT component at the IP and hold all selected components at the exit."""
    targets = []
    for part in components:
        value = reference[part, ip] + (shift if part == quantity else 0.)
        targets.append(xt.Target(part, at=ip, value=value, tol=1e-9))
        targets.append(xt.Target(part, at=end, value=reference[part, end], tol=1e-9))
    return targets


def _match_rdt_knobs(line, definitions, quantities, *, ip, amplitude, step, method):
    """Fit each requested RDT shift about the same optics, keeping the bump closed."""
    if not all(isfinite(v) and v > 0 for v in (amplitude, step)):
        raise ValueError('amplitude and step must be finite and positive')
    model = line.copy()
    method = _ip_twiss_method(model, method)
    if method == '4d':
        model.configure_radiation(model=None)
    optics = dict(method=method, chrom=False, coupling_edw_teng=True)
    selected = []
    exits = None
    for quantity in quantities:
        resonance, component = quantity.split('.')
        section = definitions['IP_' + resonance.upper()]
        entries = _ip_by_location(section, ip, component)
        component_exits = {location: k['exit'] for location, k in entries.items()}
        if exits is not None and component_exits != exits:
            raise ValueError('The requested coupling knobs need the same IPs and bump exits')
        exits = component_exits
        _install_ip_rdt(model, section, resonance, (component,), ip=ip, check_only=False)
        for location, knob in entries.items():
            magnets = {name: next(iter(hosts)) for name, hosts in _fit_weights(knob).items()}
            _reset_ip_shift(model, location, knob['knob_name'], magnets)
            for name, magnet in magnets.items():
                _connect_skew_probe(model, name, {magnet: 1})
            selected.append((location, knob['exit'], quantity, knob['knob_name'], magnets))
    if not selected:
        return {}
    reference = model.twiss(**optics)
    fitted = {}
    for location, end, quantity, command, magnets in selected:
        # The earlier QD0A/SCRAB layout controls f1001 alone.
        components = RDT_COMPONENTS if len(magnets) == 8 else RDT_COMPONENTS[:2]
        minus = _coupling_shift_targets(reference, location, end, components, quantity, -amplitude)
        plus = _coupling_shift_targets(reference, location, end, components, quantity, amplitude)
        weights = _bipolar_weights(model, magnets, minus, plus, amplitude, step, optics)
        fitted.setdefault(location, {'weights': {}})['weights'].update(weights)

    # Publish only after both endpoints of every selected command have converged.
    for location, _, quantity, command, magnets in selected:
        resonance, component = quantity.split('.')
        _install_ip_rdt(line, definitions['IP_' + resonance.upper()], resonance, (component,),
                        ip=location, check_only=False)
        _reset_ip_shift(line, location, command, magnets)
    for fit in fitted.values():
        line.set(fit['weights'])
    return fitted


def match_ip_coupling_knobs(line, definitions, *, ip=None, amplitude=1e-4, step=5e-7, method=None):
    """Calibrate Re/Im of f1001 and f1010 at one IP or at every IP in the recipe.

    Match equal positive and negative shifts about the current study optics.
    Both complex RDTs retain their reference values at each bump exit. The fitted
    commands finish at zero. A shared switch stays on for active siblings. Return the named weights by IP.
    """
    return _match_rdt_knobs(line, definitions, RDT_COMPONENTS, ip=ip, amplitude=amplitude, step=step, method=method)


def _match_f1001_component(line, definitions, q, ip, amplitude, step, method):
    """Use the eight coupling trims, or the joint dispersion fit for earlier four-trim recipes."""
    entries = definitions['IP_F1001']
    selected = _ip_entries(entries, ip, (q.split('.')[1],))
    if (all(len(entry['targets']) == 8 for entry in selected)
            or not {'IP_DY', 'IP_DPY'} <= definitions.keys()):
        return _match_rdt_knobs(line, definitions, (q,), ip=ip, amplitude=amplitude, step=step, method=method)
    return _match_ip_setpoints(line, definitions, q, ip=ip, amplitude=amplitude, step=step, method=method)


def match_ip_f1001_real_knob(line, definitions, *, ip=None, amplitude=1e-4, step=1e-7, method=None):
    """Calibrate shifts in Re(f1001), preserving the other coupling components on the eight-trim layout."""
    return _match_f1001_component(line, definitions, 'f1001.real', ip, amplitude, step, method)


def match_ip_f1001_imag_knob(line, definitions, *, ip=None, amplitude=1e-4, step=1e-7, method=None):
    """Calibrate shifts in Im(f1001), preserving the other coupling components on the eight-trim layout."""
    return _match_f1001_component(line, definitions, 'f1001.imag', ip, amplitude, step, method)


def match_ip_f1010_real_knob(line, definitions, *, ip=None, amplitude=1e-4, step=5e-7, method=None):
    """Calibrate shifts in Re(f1010), preserving Im(f1010), complex f1001 and both exit RDTs."""
    return _match_rdt_knobs(line, definitions, ('f1010.real',), ip=ip, amplitude=amplitude, step=step, method=method)


def match_ip_f1010_imag_knob(line, definitions, *, ip=None, amplitude=1e-4, step=5e-7, method=None):
    """Calibrate shifts in Im(f1010), preserving Re(f1010), complex f1001 and both exit RDTs."""
    return _match_rdt_knobs(line, definitions, ('f1010.imag',), ip=ip, amplitude=amplitude, step=step, method=method)


# Joint dispersion and coupling matching

def _ip_trim_layout(line, definitions, ip):
    """Collect the physical trim groups, keeping the YAML weight names for each command."""
    dy = _ip_by_location(definitions['IP_DY'], ip)[ip]
    dpy = _ip_by_location(definitions['IP_DPY'], ip)[ip]
    coupling = {part: _ip_by_location(definitions['IP_F1001'], ip, part)[ip] for part in ('real', 'imag')}
    if dy['exit'] != dpy['exit'] or coupling['real']['exit'] != coupling['imag']['exit']:
        raise ValueError(f'{ip}: both commands need a common exit for their respective bump')
    entries = {'dy': dy, 'dpy': dpy, 'f1001.real': coupling['real'], 'f1001.imag': coupling['imag']}
    commands = {quantity: entry['knob_name'] for quantity, entry in entries.items()}
    groups = {}
    for quantity, entry in entries.items():
        for weight, elements in _fit_weights(entry).items():
            group = tuple(sorted(elements.items()))
            groups.setdefault(group, {})[commands[quantity]] = weight

    trims = {}
    members = set()
    installed = ip in line.metadata.get('correction_knobs', {}).get('ip_setpoints', {})
    for group, weights in groups.items():
        elements = dict(group)
        if members.intersection(elements):
            raise ValueError(f'{ip}: use the same signed trim grouping wherever a magnet appears')
        members.update(elements)
        magnet = group[0][0]
        # A joint match can need every physical trim for each of the four observables.
        for command in commands.values():
            if command not in weights:
                name = f'{command}_weight_{magnet}'
                if not installed and name in line.vars:
                    raise ValueError(f'{name} already exists outside the IP calibration')
                weights[command] = name
        trims[f'{ip}_offset_{magnet}'] = dict(elements=elements, weights=weights)
    layout = dict(commands=commands, trims=trims, dispersion_exit=dy['exit'], coupling_exit=coupling['real']['exit'])
    if len(coupling['real']['targets']) == 8:
        layout['hold_f1010'] = True
    return layout


def _connect_ip_setpoints(line, definitions, layouts):
    """Connect any extra weights needed for each command to use all local trims."""
    for ip, layout in layouts.items():
        install_ip_dy_knob(line, definitions['IP_DY'], ip=ip)
        install_ip_dpy_knob(line, definitions['IP_DPY'], ip=ip)
        install_ip_f1001_knobs(line, definitions['IP_F1001'], ip=ip)
        records = _knob_records(line)
        saved = records.setdefault('ip_setpoints', {})
        if ip in saved:
            if any(saved[ip].get(key) != value for key, value in layout.items()):
                raise ValueError(f'{ip}: the installed IP trim layout differs from the requested recipe')
            continue
        for trim in layout['trims'].values():
            for command, weight in trim['weights'].items():
                if weight in line.vars:  # Already connected by the individual installer.
                    continue
                line[weight] = 0.
                switch = records['switches'][command]
                correction = _switch_factor(line, switch) * line.ref[command] * line.ref[weight]
                for magnet, sign in trim['elements'].items():
                    field, scale = _ip_skew_field(line, magnet)
                    field._set_to_expr(field._expr + sign * scale * correction)
        saved[ip] = layout


def _ip_setpoint_targets(ip, layout, reference, requested):
    """Set the four IP observables and preserve the reference optics at both exits."""
    targets = []
    for quantity in layout['commands']:
        tol = 1e-10 if quantity in ('dy', 'dpy') else 1e-9
        targets.append(xt.Target(quantity, at=ip, value=requested[quantity], tol=tol))
    end = layout['dispersion_exit']
    targets.extend(xt.Target(q, at=end, value=reference[q, end], tol=1e-10) for q in ('dy', 'dpy'))
    end = layout['coupling_exit']
    targets.extend(_f1001_targets(end, reference['f1001', end]))
    # The eight-host coupling layout supplies four extra trims to hold the sum RDT.
    if layout.get('hold_f1010'):
        for at in (ip, end):
            for q in ('f1010.real', 'f1010.imag'):
                targets.append(xt.Target(q, at=at, value=reference[q, at], tol=1e-9))
    return targets


def _reset_joint_shifts(line, ip, layout, quantities):
    """Switch off the commands being fitted and retire their previous absolute corrections."""
    for quantity in quantities:
        command = layout['commands'][quantity]
        weights = [trim['weights'][command] for trim in layout['trims'].values()]
        _reset_ip_shift(line, ip, command, weights)
    if len(quantities) == len(layout['commands']):
        # Older jointly calibrated lines also carried one common zero correction.
        saved = line.metadata['correction_knobs']['ip_setpoints'][ip]
        if 'individual_offsets' in saved or 'absolute_targets' in saved:
            for name in layout['trims']:
                if name in line.vars:
                    line[name] = 0.
            switch = f'on_{ip}_joint_corr'
            if switch in line.vars:
                line[switch] = 0.


def _match_ip_setpoints(line, definitions, observable, *, ip, amplitude, step, method):
    """Fit one or all four independent IP shifts, preserving both bump exits."""
    if not all(isfinite(v) and v > 0 for v in (step, amplitude)):
        raise ValueError('step and amplitude must be finite and positive')
    ips = [ip] if ip is not None else list(_ip_by_location(definitions['IP_DY']))
    if ip is None and any({k['match_at'] for k in definitions[g]['knobs']} != set(ips) for g in ('IP_DPY', 'IP_F1001')):
        raise ValueError('The joint IP match needs IP_DY, IP_DPY and IP_F1001 at each requested IP')
    layouts = {location: _ip_trim_layout(line, definitions, location) for location in ips}
    if not layouts:
        return {}
    names = []
    for layout in layouts.values():
        names.extend(layout['commands'].values())
        for trim in layout['trims'].values():
            names.extend(trim['weights'].values())
    _check_ip_names(line, names)

    quantities = ('dy', 'dpy', 'f1001.real', 'f1001.imag') if observable is None else (observable,)
    model = line.copy()
    method = _ip_twiss_method(model, method)
    if method == '4d':
        model.configure_radiation(model=None)
    _connect_ip_setpoints(model, definitions, layouts)
    probes = {}
    for location, layout in layouts.items():
        _reset_joint_shifts(model, location, layout, quantities)
        # On the copy each physical trim needs just one independently varied strength.
        command = layout['commands'][quantities[0]]
        probes[location] = {}
        for group, trim in layout['trims'].items():
            name = trim['weights'][command]
            _connect_skew_probe(model, name, trim['elements'])
            probes[location][group] = name
    optics = dict(method=method, chrom=False, coupling_edw_teng=True)
    reference = model.twiss(**optics)
    fitted = {}
    for location, layout in layouts.items():
        weights = {}
        readings = {q: reference[q, location] for q in layout['commands']}
        for quantity in quantities:
            minus = {**readings, quantity: readings[quantity] - amplitude}
            plus = {**readings, quantity: readings[quantity] + amplitude}
            slopes = _bipolar_weights(model, probes[location].values(),
                                      _ip_setpoint_targets(location, layout, reference, minus),
                                      _ip_setpoint_targets(location, layout, reference, plus),
                                      amplitude, step, optics)
            command = layout['commands'][quantity]
            for group, trim in layout['trims'].items():
                weights[trim['weights'][command]] = slopes[probes[location][group]]
        fitted[location] = dict(weights=weights)

    _connect_ip_setpoints(line, definitions, layouts)
    for location, layout in layouts.items():
        _reset_joint_shifts(line, location, layout, quantities)
        line.set(fitted[location]['weights'])
    return fitted


def match_ip_knobs(line, definitions, *, ip=None, amplitude=1e-4, step=1e-7, method=None):
    """Calibrate shifts in dy, dpy, Re(f1001) and Im(f1001) about the same reference optics.

    Use the full knob recipe. Omit ip to calibrate every listed IP. The positive and negative
    calibration shifts are ±amplitude in each observable's units. Xsuite varies the integrated
    trim strengths with step in m^-1. Return the named weights by IP and zero the fitted commands.
    Keep a shared switch at its prior setting if another command is active. By default use the line's Twiss method, or 6D with
    radiation and 4D without it.
    """
    return _match_ip_setpoints(line, definitions, None, ip=ip, amplitude=amplitude, step=step, method=method)


# IP waist (alfx and alfy)

def _install_waist(line, definitions, plane, ip, check_only):
    """Connect eight independent integrated normal trims for one waist coordinate."""
    if definitions is None:
        return _skip_section('IP_WAIST')
    return _install_ip_controls(line, definitions, 'ip_waist', ip, ('a' + plane,), check_only)


def install_ip_ax_knob(line, definitions, *, ip=None, check_only=False):
    """Install the horizontal waist knob for one or all IPs in IP_WAIST, switched off."""
    return _install_waist(line, definitions, 'x', ip, check_only)


def install_ip_ay_knob(line, definitions, *, ip=None, check_only=False):
    """Install the vertical waist knob for one or all IPs in IP_WAIST, switched off."""
    return _install_waist(line, definitions, 'y', ip, check_only)


def _waist_targets(reference, ip, exit_name, plane, alpha):
    """Translate the selected waist at fixed minimum beta and restore both exit envelopes."""
    targets = []
    for p in 'xy':
        beta_key, alpha_key = 'bet' + p, 'alf' + p
        alpha_ip, beta_ip = reference[alpha_key, ip], reference[beta_key, ip]
        if p == plane:
            # In the collision-point drift, beta_waist = beta_IP / (1 + alpha_IP**2).
            beta_ip *= (1 + alpha**2) / (1 + alpha_ip**2)
            alpha_ip = alpha
        for at, a, b in [(ip, alpha_ip, beta_ip),
                         (exit_name, reference[alpha_key, exit_name], reference[beta_key, exit_name])]:
            targets.append(xt.Target(alpha_key, at=at, value=a, tol=2e-9, weight=1.))
            targets.append(xt.Target(beta_key, at=at, value=b, tol=2e-9 * b, weight=1. / b))
    return targets


def _match_waist(line, definitions, plane, ip, amplitude, step, method):
    """Fit bipolar alpha shifts on a copy with the entrance optics fixed."""
    if not all(isfinite(v) and v > 0 for v in (amplitude, step)):
        raise ValueError('amplitude and step must be finite and positive')
    selected = _ip_by_location(definitions, ip, 'a' + plane)
    probes = {location: _fit_weights(entry) for location, entry in selected.items()}
    if not selected:
        return {}
    model = line.copy()
    if method == '4d':
        model.configure_radiation(model=None)
    method = _ip_twiss_method(model, method)
    _install_waist(model, definitions, plane, ip, False)
    for entry in selected.values():
        model[entry['knob_name']] = 0.
    fitted = {}
    for location, entry in selected.items():
        start, end = entry['entrance'], entry['exit']
        if model.element_names.index(start) > model.element_names.index(end):
            model.cycle(start)
        incoming = model.twiss(method=method, chrom=False).get_twiss_init(at_element=start)
        optics = dict(start=start, end=end, init=incoming, method=method, chrom=False)
        reference = model.twiss(**optics)
        names = probes[location]
        for name, hosts in names.items():
            magnet = next(iter(hosts))
            model[name] = 0.
            model.ref[magnet].k1 += model.ref[name] / model.ref[magnet].length
        center = reference['alf' + plane, location]
        minus = _waist_targets(reference, location, end, plane, center - amplitude)
        plus = _waist_targets(reference, location, end, plane, center + amplitude)
        weights = _bipolar_weights(model, names, minus, plus, amplitude, step, optics)
        fitted[location] = dict(weights=weights)

    # Publish only after every requested fit converges, retaining the other knob settings.
    _install_waist(line, definitions, plane, ip, False)
    for location, values in fitted.items():
        command = selected[location]['knob_name']
        _reset_ip_shift(line, location, command, values['weights'])
        line.set(values['weights'])
    return fitted


def match_ip_ax_knob(line, definitions, *, ip=None, amplitude=1e-3, step=2e-8, method=None):
    """Calibrate shifts in IP alfx with symmetric ±amplitude fits and leave the knob off.

    Hold IP alfy, both waist sizes and both exit envelopes on the active study optics.
    Each weight is a change in integrated normal strength [m^-1] per unit alpha.
    """
    return _match_waist(line, definitions['IP_WAIST'], 'x', ip, amplitude, step, method)


def match_ip_ay_knob(line, definitions, *, ip=None, amplitude=1e-3, step=2e-8, method=None):
    """Calibrate shifts in IP alfy with symmetric ±amplitude fits and leave the knob off.

    Hold IP alfx, both waist sizes and both exit envelopes on the active study optics.
    Each weight is a change in integrated normal strength [m^-1] per unit alpha.
    """
    return _match_waist(line, definitions['IP_WAIST'], 'y', ip, amplitude, step, method)


# Tune and chromaticity knobs

def _family_scale(expression, knob, switch):
    """Separate the original strength from a family multiplier, including older knob-only scales."""
    factors = list(_factors(expression))
    if knob not in factors:
        return None
    factors.remove(knob)
    multiplier = knob
    if switch is not None and switch in factors:
        factors.remove(switch)
        multiplier = switch * knob
    # A bare switch * knob is the upstream additive trim on a zero base.
    if not factors or any(_depends_on(f, knob) or (switch is not None and _depends_on(f, switch))
                          for f in factors):
        return None
    return reduce(mul, factors), multiplier


def _connect_strengths(line, targets, mode, switch, *, coefficients=None, weights=None,
                       check_only=False, extensions=(), upgrade_scale=False):
    """Connect the selected strengths, keeping existing command and weight settings."""
    if mode not in ('additive', 'scale'):
        raise ValueError("type must be 'additive' or 'scale'")
    coefficients = coefficients or {}
    weights = weights or {}
    names = list(dict.fromkeys(name for target, name in targets))
    _check_variable_names(line, [*names, *weights, switch])
    if switch in names or switch in weights or set(names).intersection(weights):
        raise ValueError('Knob, weight and switch names must be distinct')
    for weight in weights:
        if weight in line.vars and line.ref[weight]._expr is not None:
            raise ValueError(f'{weight} must be an independent calibration weight')
    gate = line.ref[switch] if switch is not None and switch in line.vars else None
    missing, missing_gates = [], []
    for target, name in targets:
        sign, weight = coefficients.get(target, (1, None))
        if target._owner == line.env._xdeps_vref and target._key in weights:
            raise ValueError(f'{target} cannot also be a calibration weight')
        knob = line.ref[name] if name in line.vars else None
        if knob == target or gate == target:
            raise ValueError(f'{target} cannot be its own knob or switch')
        if knob is not None and _depends_on(knob, target):
            raise ValueError(f'{name} already depends on the strength it would control: {target}')
        if gate is not None and (_depends_on(gate, target) or (knob is not None and _depends_on(gate, knob))):
            raise ValueError(f'{switch} must be independent of {target._key} and {name}')
        if knob is None or (target in extensions and not _depends_on(target._expr, knob)):
            if mode == 'scale' and gate is not None and _depends_on(target._expr, gate):
                raise ValueError(f'{target} already uses the switch {switch}')
            missing.append((target, name))
            continue
        expression, layers = _custom_layers(line, target, keep=name)
        if weight is not None or sign != 1:
            if (weight and weight not in line.vars) or (switch and gate is None):
                raise ValueError(f'{name}: missing weight or switch on {target}')
            if mode == 'scale':
                term = _command_term(line, name, mode, switch, (sign, weight))
                base = _other_factor(expression, term)
                connected = base is not None and not _depends_on(base, knob)
            else:
                connected = _has_additive_knob(target, knob, gate if gate is not None else 1.,
                                               sign, _weight_factor(line, weight), expression=expression)
            if not connected:
                raise ValueError(f'{name}: cannot verify the weighted {mode} connection to {target}')
            continue
        scale = _family_scale(expression, knob, gate)
        if scale is not None:
            installed = 'scale'
            if switch is not None and scale[1] == knob:
                if not upgrade_scale:
                    raise ValueError(f'{name} already scales {target} without {switch}')
                missing_gates.append((target, expression, layers))
        elif (switch is None or gate is not None) and _has_additive_knob(
                target, knob, gate if gate is not None else 1., expression=expression):
            installed = 'additive'
        else:
            raise ValueError(f'{name}: cannot verify the connection to {target}')
        if installed != mode:
            raise ValueError(f'{name} for {target} is {installed}, but the requested mode is {mode}')
    if check_only or not targets:
        return names

    _install_weights(line, weights)
    _install_switch(line, switch)
    for target, expression, layers in missing_gates:  # Earlier family scales already contain the knob.
        target._set_to_expr(_with_custom_layers(expression * line.ref[switch], layers))
    for target, name in missing:
        if name not in line.vars:
            line[name] = 0. if mode == 'additive' else 1.
        _apply_strength_knob(line, target, name, mode, switch, coefficients.get(target, (1, None)))
    return names


def _install_family_knobs(line, definition, mode, check_only, *, group, units):
    """Connect family variables and save the names and nominal settings used by the correction workflow."""
    records = line.metadata.get('correction_knobs', {})
    switch = definition.get('switch')
    targets = []
    names = set()
    coefficients = {}
    entries, weights = _ring_targets(definition, 'variables', fields=False)
    for name, target, weight in entries:
        names.add(name)
        for family in _selection_list(target['variables']):
            if family not in line.vars:
                raise ValueError(f'Unknown lattice variable {family!r}')
            ref = line.ref[family]
            targets.append((ref, name))
            if weight is not None:
                coefficients[ref] = (1, weight)
    families = {target._key: name for target, name in targets}
    if len(families) != len(targets):
        raise ValueError(f'A family variable is assigned twice in {group}')
    if not targets:
        return []
    if (names | {switch}).intersection(families):
        raise ValueError(f'{group} needs distinct knob, switch and family variable names')

    saved = records.get(group, {})
    registered = saved.get('knob_by_family')
    if registered is None:
        registered = dict(zip(saved.get('family_knobs', ()), saved.get('knobs', ()), strict=True))
    old_switch = records.get('switches', {}).get(group, switch)
    if registered and old_switch != switch:
        raise ValueError(f'{group} already uses {old_switch}; requested {switch}. '
                         'Start from the source lattice to rename it.')
    installed_mode = saved.get('type', 'additive')  # Upstream additive knobs have no recorded type.
    if registered and installed_mode != mode:
        raise ValueError(f"Knobs in {group!r} are {installed_mode}, but the requested mode is {mode}. "
                         f"Use type='{installed_mode}' to reuse them.")
    extensions = set()
    for target, name in targets:
        family = target._key
        previous = registered.get(family)
        if previous is None:
            # Older upstream lines can carry a family trim without an installation record.
            suffix = 'tune' if group == 'tunes' else 'chromaticity'
            old_name = f'd{family}_{suffix}'
            if old_name in line.vars and _depends_on(target._expr, line.ref[old_name]):
                previous = old_name
        if previous is not None and (previous != name or name not in line.vars):
            raise ValueError(f'{family}: saved control {previous} conflicts with {name}. '
                             'Start from the source lattice to install the new control.')
        if family not in registered and name in registered.values():
            extensions.add(target)
    names = _connect_strengths(line, targets, mode, switch, check_only=check_only,
                               extensions=extensions, upgrade_scale=True, coefficients=coefficients, weights=weights)
    if check_only:
        return names

    records = _knob_records(line)
    _record_switch(records, group, switch)
    registered = {**registered, **families}
    record = records.setdefault(group, {})
    record.update(family_knobs=list(registered), knobs=list(dict.fromkeys(registered.values())),
                  role='family_strength', type=mode, units=units if mode == 'additive' else '1')
    if len(record['knobs']) != len(registered):
        record['knob_by_family'] = registered
    if coefficients:
        record.setdefault('coefficients', {}).update({str(ref): list(pair) for ref, pair in coefficients.items()})
    if mode == 'scale' and switch is not None:
        record.setdefault('nominal_switch_value', 1.)
    nominal = record.setdefault('nominal_values', {})
    for name in names:
        nominal.setdefault(name, 0. if mode == 'additive' else 1.)
    return names


def install_tune_knobs(line, definition=_DEFAULT_DEFINITION, *, families=('kqf2', 'kqd1'),
                       type='additive', check_only=False):
    """Install the tune family controls with type='additive' (default) or type='scale'."""
    if definition is None:
        return _skip_section('TUNE')
    if definition is _DEFAULT_DEFINITION:
        definition = _family_definition(families, 'tune')
    return _install_family_knobs(line, definition, type, check_only, group='tunes', units='m^-2')


def install_chromaticity_knobs(line, definition=_DEFAULT_DEFINITION, *, families=SEXTUPOLE_FAMILY_KNOBS,
                               type='additive', check_only=False):
    """Install additive or scale chromaticity knobs on the sextupole families, retaining their nonlinear ramp."""
    if definition is None:
        return _skip_section('CHROMATICITY')
    if definition is _DEFAULT_DEFINITION:
        definition = _family_definition(families, 'chromaticity')
    return _install_family_knobs(line, definition, type, check_only, group='chromaticity', units='m^-3')


def install_matching_knobs(line, tune_families, sextupole_patterns, *, check_only=False):
    """Install the separate nominal trims requested by the earlier family-list recipes."""
    if not sextupole_patterns:
        return [], []  # Older recipes support preparation without nominal matching.
    tune = {f'{family}_match': family for family in tune_families}
    sextupoles = line.get_table().rows.match(element_type='Sextupole')
    chroma = {}
    for knob, pattern in sextupole_patterns.items():
        names = sextupoles.rows[pattern].env_name
        chroma[knob] = list(dict.fromkeys(name for name in names if '_aper' not in name))
        if not chroma[knob]:
            raise ValueError(f'{knob}: no sextupoles match {pattern!r} on this line')

    _check_variable_names(line, [*tune, *chroma])
    # A study tune scale multiplies the whole family, including its nominal matching offset.
    scaled_tunes = {}
    for knob, family in tune.items():
        target = line.ref[family]
        scale_name = f'd{family}_tune'
        base, layers = _custom_layers(line, target)
        if scale_name in line.vars:
            gate = line.ref['on_tune_corr'] if 'on_tune_corr' in line.vars else None
            scale = _family_scale(base, line.ref[scale_name], gate)
            if scale is not None:
                scaled_tunes[knob] = (*scale, layers)
                base = scale[0]
        if knob in line.vars and not _has_additive_knob(target, line.ref[knob], expression=base):
            raise ValueError(f'{knob} already exists without the expected connection to {family}')

    # Installed coil fits depend on the host excitation present when they were built.
    errors = line.metadata.get('tuning_errors', {})
    fitted = {row['element_name'] for key in ('sextupole_trim_errors', 'corrector_induced_fields')
              for model in errors.get(key, []) for row in model['elements']}
    nonlinear = line.ref['on_nonlinear'] if 'on_nonlinear' in line.vars else None
    for knob, names in chroma.items():
        if knob in line.vars:
            control = line.ref[knob]
            for name in names:
                target = line.ref[name].k2
                # The source knob can already be on the element before the nonlinear ramp is installed.
                ramp = nonlinear if nonlinear is not None and _depends_on(target._expr, nonlinear) else None
                expression, _ = _custom_layers(line, target)
                if not _has_additive_knob(target, control, common_ramp=ramp, expression=expression):
                    raise ValueError(f'{knob}: incompatible matching connection on {name}')
            for name in set(sextupoles.env_name).difference(names):
                if _depends_on(line.ref[name].k2._expr, control):
                    raise ValueError(f'{knob} also changes {name} outside its matching selection')
        elif fitted.intersection(names):
            raise ValueError(f'{knob}: prepare the original lattice with the matching knobs before '
                             'installing its sextupole trim-coil response')

    if not check_only:
        for knob, family in tune.items():
            if knob not in line.vars:
                line[knob] = 0.
                if knob in scaled_tunes:
                    base, scale, layers = scaled_tunes[knob]
                    line.ref[family] = _with_custom_layers((base + line.ref[knob]) * scale, layers)
                else:
                    line.ref[family] += line.ref[knob]
        for knob, names in chroma.items():
            if knob not in line.vars:
                line[knob] = 0.
                for name in names:
                    trim = line.ref[knob]
                    if nonlinear is not None:
                        trim = nonlinear * trim
                    line.ref[name].k2 += trim
        matching = _knob_records(line).setdefault('matching', {})
        for knob, family in tune.items():
            matching[knob] = dict(role='family_strength', variable=family)
        for knob, names in chroma.items():
            matching[knob] = dict(role='lattice_field', field='k2', elements=names)
    return list(tune), list(chroma)


def install_second_order_chrom_knobs(line, definition=_DEFAULT_DEFINITION, *, families=ARC_QUADRUPOLE_KNOBS,
                                     knobs=KNOBS, switch=SWITCH, check_only=False):
    """Add missing independent k3 trims to quadrupoles controlled by the selected families.

    Each trim [m^-4] adds trim × quadrupole length to knl[3].
    An optional group switch multiplies this contribution.
    """
    if definition is None:
        return _skip_section('SECOND_ORDER_CHROMATICITY')
    circuits = line.metadata.get('correction_knobs', {})
    if definition is _DEFAULT_DEFINITION:
        definition = dict(switch=switch, knobs=[
            dict(knob_name=knob, targets=[dict(elements_controlled_by=family)])
            for family, knob in zip(families, knobs, strict=True)])
    switch = definition.get('switch')
    entries, weights = _ring_targets(definition, 'elements_controlled_by')
    assignments = {}
    for knob, target, weight in entries:
        if target.get('field', 'knl[3]') != 'knl[3]':
            raise ValueError('Second-order chromaticity trims use knl[3]')
        for family in _selection_list(target['elements_controlled_by']):
            if family in assignments:
                raise ValueError(f'Second-order chromaticity assigns {family} twice')
            assignments[family] = (knob, weight)
    names = list(dict.fromkeys(knob for knob, _ in assignments.values()))
    if not names:
        return []
    _check_local_names(line, names, switch, weights)
    if set(assignments).intersection([*names, *weights, switch]):
        raise ValueError('Second-order chromaticity needs separate family, knob, weight and switch names')
    saved = circuits.get('second_order_chrom', {})
    saved_switch = circuits.get('switches', {}).get('second_order_chrom', switch)
    if saved and saved_switch != switch:
        raise ValueError(f'Second-order chromaticity uses {saved_switch}, requested {switch}. '
                         'Start from the source lattice to rename it.')
    registered = saved.get('knob_by_family')
    if registered is None:
        registered = dict(zip(saved.get('family_knobs', []), saved.get('knobs', []), strict=True))
    else:
        registered = dict(registered)
    groups = {knob: list(hosts) for knob, hosts in zip(saved.get('knobs', []), saved.get('quadrupole_groups', []), strict=True)}
    table = line.get_table()
    quad_refs = {line.ref[n]: n for n in table.rows.match(element_type='Quadrupole').env_name}
    missing, selected, coefficients = [], set(), {}
    for family, (knob, weight) in assignments.items():
        if family not in line.vars:
            raise ValueError(f'Unknown second-order chromaticity family variable {family}')
        if registered.get(family, knob) != knob:
            raise ValueError(f'{family}: conflicting second-order chromaticity knob {knob}')
        members = [quad_refs[ref] for ref in line.ref[family].xdeps.controlled_targets if ref in quad_refs]
        if not members:
            raise ValueError(f'No quadrupoles controlled by {family}')
        existing = knob in line.vars
        if existing and switch is not None and switch not in line.vars:
            raise ValueError(f'{knob}: missing second-order chromaticity switch {switch}')
        if existing and switch is not None and _depends_on(line.ref[switch], line.ref[knob]):
            raise ValueError(f'{switch} must be independent of {knob}')
        if knob in saved.get('knobs', ()) and not existing:
            raise ValueError(f'{family}: saved second-order control {knob} is missing')
        connected = False
        for name in members:
            if name in selected:
                raise ValueError(f'Second-order chromaticity selects {name} twice')
            selected.add(name)
            quad = line[name]
            if quad.length <= 0 or len(quad.knl) < 4 or quad.order < 3:
                raise ValueError(f'{name} must be a positive-length quadrupole with order >= 3')
            target = line.ref[name].knl[3]
            if weight is not None:
                coefficients[str(target)] = [1, weight]
            if existing and (weight is None or weight in line.vars):
                expression, _ = _custom_layers(line, target)
                if _has_additive_knob(target, line.ref[knob], _switch_factor(line, switch),
                                      quad.length, _weight_factor(line, weight), expression=expression):
                    connected = True
                    continue
            if existing and _depends_on(target._expr, line.ref[knob]):
                raise ValueError(f'{name}: incompatible octupole connection to {knob}')
            missing.append((name, knob, weight))
        if existing and not connected and (knob not in groups or family in registered):
            raise ValueError(f'{knob}: cannot verify the octupole connection to quadrupoles in {family}')
        registered[family] = knob
        groups[knob] = list(dict.fromkeys([*groups.get(knob, []), *members]))
    if check_only:
        return names

    _install_switch(line, switch)
    _install_weights(line, weights)
    for name, knob, weight in missing:
        if knob not in line.vars:
            line[knob] = 0.
        term = _command_term(line, knob, 'additive', switch, (1, weight))
        line.ref[name].knl[3] += term * line[name].length
    circuits = _knob_records(line)
    record = circuits.setdefault('second_order_chrom', {})
    record.update(knobs=list(groups), family_knobs=list(registered),
                  quadrupole_groups=list(groups.values()), units='m^-4',
                  role='independent_field', field='knl[3]', per_length=True)
    if len(groups) != len(registered):
        record['knob_by_family'] = registered
    if coefficients:
        record.setdefault('coefficients', {}).update(coefficients)
    _record_switch(circuits, 'second_order_chrom', switch)
    return names
