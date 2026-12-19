"""Locate model inputs, load tagged ACC-model lattices and save the lines, parameters and report."""

import re
from pathlib import Path
from shutil import copyfile, rmtree
from tempfile import TemporaryDirectory
from urllib.parse import quote, urlencode
from urllib.request import urlopen

from shared import paths
from shared.paths import acc_model_api, local_definition_path, machine_parameters_input_path, read_yaml, write_yaml
from . import metadata_report


class lattice_inputs:
    """Keep the files used by one preparation, including interactive changes to the YAML paths."""

    def __init__(self, beam, line_name, lattice, strengths, opposing_name, opposing_files):
        """Both lines share the model unless the opposing beam has its own files."""
        opposing = 'e' if beam == 'p' else 'p'
        self.names = {beam: line_name, opposing: opposing_name}
        self.shared = {}
        self.files = {beam: dict(lattice=lattice, strengths=strengths)}
        if opposing_files is None:
            self.files[opposing] = self.files[beam].copy()
        else:
            path, optics = opposing_files
            self.files[beam]['partner_lattice'] = path
            self.files[opposing] = dict(lattice=path, strengths=optics, partner_lattice=lattice)

    def read_yaml(self, kind, path, *, beam=None, optional=False):
        """Read a shared or beam-specific YAML and remember its path for the saved parameters."""
        files = self.shared if beam is None else self.files[beam]
        path = Path(path).expanduser().resolve()
        data = None if optional and not path.is_file() else read_yaml(path)
        files[kind] = None if optional and data is None else path
        return data


def create_model_folders(model_tag, mode):
    """Create missing input directories and return model_definitions/<model_tag>/<mode>."""
    folder = paths.model_definitions_root / model_tag / mode
    for kind in ('circuits', 'errors', 'knobs', 'machine_parameters'):
        (folder / kind).mkdir(parents=True, exist_ok=True)
    return folder


# Tagged ACC-model lattice


def _get_model_file(model, source, path):
    """Cache one file from the ACC-model tag and return its local path."""
    if path.is_file():
        return path

    query = urlencode({'ref': model, 'lfs': 'true'})
    url = f'{acc_model_api}/files/{quote(source, safe="")}/raw?{query}'
    with urlopen(url, timeout=30) as response:
        contents = response.read()
    # Publish only a complete file so an interrupted download can be retried.
    path.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=path.parent) as temp:
        downloaded = Path(temp) / path.name
        downloaded.write_bytes(contents)
        downloaded.replace(path)
    return path


def get_model_paths(model, mode, local_model=None):
    """Return the shared geometry and the selected mode's strengths. A standalone JSON supplies both."""
    optics = f'optics_{mode}.json'
    acc_optics = f'strengths/{optics}'
    if local_model is None:
        root = paths.model_definitions_root / model
        geometry = _get_model_file(model, 'fccee.json', root / 'fccee.json')
        strengths = _get_model_file(model, acc_optics, root / mode / optics)
        return geometry, strengths

    path = Path(local_model).expanduser().resolve(strict=True)
    if path.is_file():
        return path, None
    strengths = path / acc_optics  # ACC-model checkout
    if not strengths.is_file():
        strengths = path / mode / optics  # Local model_definitions folder
    return (path / 'fccee.json').resolve(strict=True), strengths.resolve(strict=True)


def _beam_line_name(lattice, mode, beam):
    """Use the FCC line name when available, or identify a privately named ring by charge."""
    name = f'{mode}_{beam}'
    if name in lattice.lines:
        return name
    # A line explicitly named for another FCC operating point cannot supply this mode.
    other_names = [name for name in lattice.lines if not re.fullmatch(r'(?:z|w|h|t|tt)_[pe]', name)]
    if len(lattice.lines) == 1 and other_names:
        return other_names[0]
    if len(lattice.lines) == 2:
        charge = {'p': 1, 'e': -1}[beam]
        names = [name for name in other_names
                 if lattice[name].particle_ref is not None and lattice[name].particle_ref.q0 == charge]
        if len(names) == 1:
            return names[0]
    return None


def get_line(loaded_model, mode, beam):
    """Return the requested Xsuite line and its name. Check the reference particle's charge."""
    import xtrack as xt

    name = f'{mode}_{beam}'
    if isinstance(loaded_model, xt.Environment):
        name = _beam_line_name(loaded_model, mode, beam)
        if name is None:
            raise KeyError(f'Cannot identify a unique {mode} line for beam {beam}')
        line = loaded_model[name]
    else:
        line = loaded_model

    if line.particle_ref.q0 != {'p': 1, 'e': -1}[beam]:
        raise ValueError(f'The reference charge of {name} does not match the selected beam {beam!r}')
    return line, name


def load_opposing_beam_model(loaded_model, model, mode, opposing_beam, *, local_model=None,
                             prepare_both=False, collisions=True):
    """Return the opposing beam line, its name and any separate input files.

    Preparing both beams requires two lines. Collisions use the opposing beam line when available.
    """
    import xtrack as xt

    if not (prepare_both or collisions):
        return None, None, None
    if isinstance(local_model, dict) and local_model.get(opposing_beam) is not None:
        path, strengths = get_model_paths(model, mode, local_model[opposing_beam])
        opposing_beam_model = xt.load(path)
        if strengths is not None:
            opposing_beam_model.vars.load(strengths)
        line, name = get_line(opposing_beam_model, mode, opposing_beam)
        return line, name, (path, strengths)

    if isinstance(loaded_model, xt.Environment) and len(loaded_model.lines) > 1:
        name = _beam_line_name(loaded_model, mode, opposing_beam)
        if name is not None:
            line = loaded_model[name]
            if line.particle_ref.q0 != {'p': 1, 'e': -1}[opposing_beam]:
                raise ValueError(f'{name} has the wrong reference charge for opposing beam {opposing_beam}')
            # Keep the opposing beam line's knobs and error variables independent of the first line.
            return line.copy(), name, None
    if prepare_both:
        raise ValueError("beam_selection='both' needs both positron and electron lattices")
    return None, None, None


# Prepared lattice and run parameters

def input_file_names(**files):
    """Record supplied paths relative to the project when possible. Omit unused inputs (None)."""
    names = {}
    for key, path in files.items():
        if path is None:
            continue
        path = Path(path).expanduser().resolve()
        if path.is_relative_to(paths.project_root):
            path = path.relative_to(paths.project_root)
        names[key] = str(path)
    return names


def build_run_parameters(outputs, model, mode, inputs, ramp):
    """Pair each selected line with its input files, RF settings and beam parameters."""
    records = {}
    for beam, (line, matched, final) in outputs.items():
        opposing_beam = 'e' if beam == 'p' else 'p'
        input_paths = input_file_names(**inputs.files[beam], **inputs.shared,
                                       machine_parameters_input=machine_parameters_input_path(model, mode))
        rf = dict(cavities=final['rf_cavities'], frequency_hz=final['rf_frequency'],
                  voltage_v=final['rf_voltage'])
        beam_beam = dict(collisions=ramp is not None, ramp_strength=None)
        errors = line.metadata.get('tuning_errors', {})
        history = errors.get('installations', [])
        first = history[0] if history else errors  # Older lines stored the first seed directly.
        record = dict(model=model, mode=mode, line_name=inputs.names[beam], input_files=input_paths,
                      error_seed=first.get('seed'),
                      rf=rf, beam_beam=beam_beam, beam_parameters=final.copy())
        if ramp is not None:
            beam_beam['ramp_strength'] = float(ramp['beam_beam_strength'])
            beam_beam['opposing_beam'] = inputs.names[opposing_beam] or 'reversed_selected_line'
            # Luminosity belongs to the matched optics before the ramp.
            record['beam_parameters'].pop('luminosity', None)
            record['matched_beam_parameters'] = matched
        records[beam] = line, record
    return records


def save_lattice(line, path, *, omit_metadata=()):
    """Write native Line JSON and return the beam-beam lens strengths written to it.

    The installed Xfields element serializer omits numeric zero while its
    constructor defaults scale_strength to one. Record the actual value
    explicitly so ordinary xt.load() restores the prepared inactive machine.
    """
    import xtrack as xt
    from .beam_beam import get_beam_beam_lens_strengths

    data = line.to_dict(include_version=True)
    if 'metadata' in data:
        kept = {key: value for key, value in data['metadata'].items() if key not in omit_metadata}
        data['metadata'] = metadata_report.current_error_metadata(kept)
    strengths = get_beam_beam_lens_strengths(line)
    for name, strength in strengths.items():
        data['elements'][name]['scale_strength'] = strength
    # Keep the magnet and harmonic order in the reports after a reload.
    xt.json.dump(data, path, sort_keys=False)
    return strengths


def _replace_prepared_files(files):
    """Publish the completed run and restore earlier outputs if a replacement fails."""
    replaced = []
    try:
        for staged, target in files:
            backup = staged.with_name(staged.name + '.previous')
            # Earlier files may need restoring if a later replacement fails.
            if target != files[-1][1] and target.is_file():
                copyfile(target, backup)
            staged.replace(target)
            replaced.append((target, backup))
    except OSError:
        for target, backup in reversed(replaced):
            if backup.exists():
                backup.replace(target)
            else:
                target.unlink()
        raise


def _study_suffix(filename):
    """Use the same study suffix for the parameters and the metadata report."""
    stem = Path(filename).name.removesuffix('.gz').removesuffix('.json')
    return '' if stem == 'prepared_lattice' else '_' + stem


def metadata_report_name(filename):
    """Return the HTML filename shared by the selected beams."""
    return f'fccee_lattice_metadata{_study_suffix(filename)}.html'


def save_prepared_lattices(filename, outputs, *, save_metadata=None):
    """Save the selected JSON metadata, per-beam YAMLs and one complete offline report."""
    import numpy as np

    filename = Path(filename)
    extension = '.json.gz' if filename.name.endswith('.json.gz') else '.json'
    if filename.parent != Path('.') or not filename.name.endswith(extension):
        raise ValueError('output_file must be a .json.gz or .json filename')
    stem = filename.name.removesuffix(extension)
    parameter_stem = 'prepared_machine_parameters' + _study_suffix(filename)
    omit_metadata = metadata_report.omitted_keys(save_metadata)
    folders = {paths.project_root / 'prepared_lattices' / record['model'] / record['mode']
               for _, record in outputs.values()}
    if len(folders) != 1:
        raise ValueError('A preparation requires one model and operating mode')
    folder = folders.pop()
    report = folder / metadata_report_name(filename)
    staging = folder / f'.{stem}.saving'

    saved_paths = {}
    files = []
    beams = []
    staging.mkdir(parents=True)
    try:
        for beam, (line, record) in outputs.items():
            suffix = f'_{beam}' if len(outputs) > 1 else ''
            lattice = folder / f'{stem}{suffix}{extension}'
            parameters = folder / f'{parameter_stem}{suffix}.yaml'
            saved_paths[beam] = lattice, parameters

            strengths = save_lattice(line, staging / lattice.name, omit_metadata=omit_metadata)
            record = dict(record, beam_beam=dict(record.get('beam_beam', {}), saved_lens_strengths=strengths))
            for key in ('beam_parameters', 'matched_beam_parameters'):
                if key in record:
                    record[key] = {k: v.item() if isinstance(v, np.generic) else v for k, v in record[key].items()}
            write_yaml(staging / parameters.name, record)
            files.extend([(staging / parameters.name, parameters), (staging / lattice.name, lattice)])
            beams.append(metadata_report.beam_data(beam, line, record, omit_metadata,
                                                   staging / lattice.name, staging / parameters.name))
        metadata_report.write_report(staging / report.name, beams)
        files.append((staging / report.name, report))
        _replace_prepared_files(files)
    finally:
        rmtree(staging)
    return saved_paths


def save_prepared_lattice(line, filename, parameters, *, save_metadata=None):
    """Save one line, its parameters and the complete metadata report."""
    return save_prepared_lattices(filename, {'': (line, parameters)}, save_metadata=save_metadata)['']
