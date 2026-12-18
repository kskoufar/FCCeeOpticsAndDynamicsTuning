"""Build a self-contained report from each working line before any metadata is discarded."""

import base64
import gzip
import hashlib
import io
import json
from collections import Counter
from pathlib import Path


def omitted_keys(settings):
    """Validate the constructor switches and omit only explicitly disabled dictionaries."""
    if settings is None:
        return set()
    keys = {'magnets_by_family', 'correction_knobs', 'tuning_errors', 'nominal_fields'}
    if not isinstance(settings, dict):
        raise ValueError('SAVE_METADATA must be a dictionary of True or False values')
    for key, enabled in settings.items():
        if key not in keys or not isinstance(enabled, bool):
            raise ValueError(f'Invalid SAVE_METADATA setting {key!r} = {enabled!r}')
    return {key for key, enabled in settings.items() if not enabled}


def _file_info(path):
    """Identify the exact lattice or parameter file represented in the report."""
    digest = hashlib.sha256()
    with path.open('rb') as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b''):
            digest.update(chunk)
    return dict(name=path.name, sha256=digest.hexdigest())


def magnet_connections(line):
    """Build the report's knob-to-magnet rows without adding them to line.metadata."""
    if __package__:
        from .knobs import knob_magnet_groups
    else:
        from knobs import knob_magnet_groups

    records = line.metadata.get('correction_knobs', {})
    rows = {}
    for group in ('orbit', 'optics', 'coupling', 'second_order_chrom'):
        if group not in records:
            continue
        record = records[group]
        sections = [record]
        if group == 'orbit':
            sections = [record[plane] for plane in ('x', 'y') if plane in record]
        rows[group] = []
        for section in sections:
            magnets = knob_magnet_groups(line, section)
            rows[group].extend(zip(section['knobs'], magnets, strict=True))
    return rows


def current_error_metadata(metadata):
    """Update older error records for export without changing the working line."""
    errors = metadata.get('tuning_errors', {})
    if not errors:
        return metadata
    if __package__:
        from .errors import (compact_alignment, compact_bpm_sample, compact_trim_model,
                             field_setting_record, migrate_installations, store_bpm_alignment_variables)
    else:
        from errors import (compact_alignment, compact_bpm_sample, compact_trim_model,
                            field_setting_record, migrate_installations, store_bpm_alignment_variables)

    current = errors.copy()
    migrate_installations(current)
    settings = errors.get('field_settings', [])
    if any('harmonic' not in setting for setting in settings):
        current['field_settings'] = [field_setting_record(setting) for setting in settings]
    if errors.get('magnets'):
        current['magnets'] = errors['magnets'].copy()
        for name, magnet in errors['magnets'].items():
            if 'category' in magnet and magnet.get('alignment'):
                offsets = compact_alignment(magnet['alignment'])
                if offsets is not magnet['alignment']:
                    current['magnets'][name] = dict(magnet, alignment=offsets)
    if errors.get('bpm_samples'):
        current['bpm_samples'] = {name: compact_bpm_sample(sample)
                                  for name, sample in errors['bpm_samples'].items()}
    store_bpm_alignment_variables(current, errors.get('bpm_alignment_variables', {}))
    if errors.get('sextupole_trim_errors'):
        current['sextupole_trim_errors'] = [compact_trim_model(model) for model in errors['sextupole_trim_errors']]
    return dict(metadata, tuning_errors=current)


def _report_metadata(line):
    """List error controls and expand magnet records for the report and its JSON download."""
    if __package__:
        from .errors import (error_knob_names, expanded_alignment, expanded_field_errors,
                             expanded_trim_model, get_bpm_alignment_variables)
    else:
        from errors import (error_knob_names, expanded_alignment, expanded_field_errors,
                            expanded_trim_model, get_bpm_alignment_variables)

    metadata = current_error_metadata(line.metadata)
    if 'tuning_errors' not in metadata:
        return metadata
    errors = metadata['tuning_errors']
    names = error_knob_names(line)
    if names:
        errors = dict(knobs=names, **errors)
    monitors = get_bpm_alignment_variables(line)
    if monitors:
        errors['bpm_alignment_variables'] = monitors
    if errors.get('sextupole_trim_errors'):
        errors['sextupole_trim_errors'] = [expanded_trim_model(model) for model in errors['sextupole_trim_errors']]
    if 'magnets' not in errors:
        return dict(metadata, tuning_errors=errors)
    magnets = {}
    for name, magnet in errors['magnets'].items():
        record = magnet.copy()
        if 'category' in magnet and magnet.get('alignment'):
            record['alignment'] = expanded_alignment(magnet)
        if 'field_reference_strength' in magnet:
            record['field_errors'] = expanded_field_errors(errors, magnet)
            del record['field_reference_strength']
        magnets[name] = record
    counts = Counter(m['category'] for m in magnets.values() if 'category' in m)
    return dict(metadata, tuning_errors=dict(errors, magnets=magnets, counts=dict(counts)))


def beam_data(beam, line, record, omitted, lattice, parameters):
    """Compress the complete metadata with the same JSON encoder as the Xsuite line."""
    import xtrack as xt

    metadata = _report_metadata(line)
    stream = io.StringIO()
    xt.json.dump(metadata, stream, sort_keys=False, indent=None)
    payload = gzip.compress(stream.getvalue().encode(), compresslevel=5, mtime=0)
    return dict(beam=beam, model=record['model'], mode=record['mode'],
                line=record.get('line_name'), energy=record.get('beam_parameters', {}).get('energy'),
                files=[_file_info(lattice), _file_info(parameters)],
                saved=[key for key in metadata if key not in omitted],
                connections=magnet_connections(line),
                metadata=base64.b64encode(payload).decode('ascii'))


def write_report(path, beams):
    """Embed both the data and viewer in a single file that works offline."""
    template = Path(__file__).with_name('metadata_report_template.html').read_text(encoding='utf-8')
    data = json.dumps(beams, separators=(',', ':')).replace('<', r'\u003c')
    path.write_text(template.replace('__BEAM_DATA__', data), encoding='utf-8')
