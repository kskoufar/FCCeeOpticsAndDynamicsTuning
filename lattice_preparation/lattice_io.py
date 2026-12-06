"""Locate model inputs, read tagged ACC-model data and save the prepared line and parameters."""

import json
import re
from pathlib import Path
from shutil import rmtree
from tempfile import TemporaryDirectory
from urllib.parse import quote, urlencode
from urllib.request import urlopen

import yaml

PROJECT_ROOT = Path(__file__).resolve().parents[1]
MODEL_DEFINITIONS_ROOT = PROJECT_ROOT / 'model_definitions'
ACC_MODEL_API = 'https://gitlab.cern.ch/api/v4/projects/acc-models%2Ffcc%2Facc-models-fcc-ee/repository'
CIRCUIT_REPOSITORY = 'https://github.com/skostogl/fcc-ee-magnet-catalogue'


# Local model definitions

def local_definition_path(model, mode, kind):
    """Return the local YAML path for a definition such as circuits, knobs or errors."""
    return MODEL_DEFINITIONS_ROOT / model / mode / kind / f'fccee_{mode}_{kind}.yaml'


def machine_parameters_input_path(model, mode):
    """Return the machine-parameter input YAML for this model and operating mode."""
    folder = MODEL_DEFINITIONS_ROOT / model / mode / 'machine_parameters'
    return folder / f'fccee_{mode}_machine_parameters_input.yaml'


def read_yaml(path):
    """Read editable model definitions as ordinary Python values."""
    return yaml.safe_load(Path(path).read_text())


def write_yaml(path, data):
    """Write YAML in dictionary order and create the parent folder if needed."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(yaml.safe_dump(data, sort_keys=False))


def create_model_folders(model_tag, mode):
    """Create missing input directories and return model_definitions/<model_tag>/<mode>."""
    folder = MODEL_DEFINITIONS_ROOT / model_tag / mode
    for kind in ('lattices', 'circuits', 'errors', 'knobs', 'machine_parameters'):
        (folder / kind).mkdir(parents=True, exist_ok=True)
    return folder


# Tagged ACC-model lattice and operating points


def get_model_path(model, mode):
    """Return the local lattice JSON, downloading it from the selected ACC-model tag if missing."""
    path = MODEL_DEFINITIONS_ROOT / model / mode / 'lattices' / f'fccee_{mode}.json'
    if path.is_file():
        return path

    source = quote(f'lattices/{mode}/{path.name}', safe='')
    query = urlencode({'ref': model, 'lfs': 'true'})
    url = f'{ACC_MODEL_API}/files/{source}/raw?{query}'
    with urlopen(url, timeout=30) as response:
        contents = response.read()
    # Publish only a complete file so an interrupted download can be retried.
    path.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=path.parent) as temp:
        downloaded = Path(temp) / path.name
        downloaded.write_bytes(contents)
        downloaded.replace(path)
    return path


def find_parameter_script(tag):
    """Find generate_parameter_table.py in generate_models at this tag, with or without a step number."""
    script_name = re.compile(r'(?:[0-9]+[a-z]?_)?generate_parameter_table\.py')
    matches = []
    page = 1
    while True:
        query = urlencode({'path': 'generate_models', 'ref': tag, 'per_page': 100, 'page': page})
        url = f'{ACC_MODEL_API}/tree?{query}'
        with urlopen(url, timeout=30) as response:
            entries = json.load(response)
        for entry in entries:
            if entry['type'] == 'blob' and script_name.fullmatch(entry['name']):
                matches.append(entry['path'])
        if len(entries) < 100:
            break
        page += 1
    if len(matches) != 1:
        raise ValueError(f'{tag}: expected one generate_parameter_table.py in generate_models, found {matches}')
    return matches[0]


def _tagged_source_lines(tag, filename):
    """Yield lines in small batches using GitLab's line-range endpoint."""
    url = f'{ACC_MODEL_API}/files/{quote(filename, safe="")}/blame'
    start = 1
    batch_size = 24
    while True:
        query = urlencode({'ref': tag, 'range[start]': start, 'range[end]': start + batch_size - 1})
        with urlopen(f'{url}?{query}', timeout=30) as response:
            groups = json.load(response)
        lines = [line for group in groups for line in group['lines']]
        yield from lines
        if len(lines) < batch_size:
            return
        start += batch_size


def get_mode_definitions(tag):
    """Read the tagged mode_dict declarations and stop when the calculation resumes."""
    source = find_parameter_script(tag)
    block = []
    for line in _tagged_source_lines(tag, source):
        if line.startswith('mode_dict'):
            block.append(line)
        elif block:
            # A dictionary can span several lines, with comments between operating points.
            if line.strip() and not line.startswith((' ', '\t', '#', '}', ']', ')')):
                break
            block.append(line)
    if not block:
        raise ValueError(f'{tag}: no mode_dict operating points in the parameter-table source')
    return '\n'.join(block)


# Prepared lattice and run parameters

def input_file_names(**files):
    """Record supplied paths relative to the project when possible. Omit unused inputs (None)."""
    names = {}
    for key, path in files.items():
        if path is None:
            continue
        path = Path(path).resolve()
        if path.is_relative_to(PROJECT_ROOT):
            path = path.relative_to(PROJECT_ROOT)
        names[key] = str(path)
    return names


def lens_strengths(line):
    """Read the strength of every beam-beam lens on the selected line."""
    names = line.get_table().rows.match(element_type='BeamBeamBiGaussian3D').env_name
    return {name: float(line[name].scale_strength) for name in names}


def build_run_parameters(line, beam_parameters, *, model, mode, line_name, input_files,
                         collisions, ramp, matched_beam_parameters):
    """Collect the inputs, RF settings and beam results saved alongside the prepared line."""
    rf = dict(cavities=beam_parameters['rf_cavities'], frequency_Hz=beam_parameters['rf_frequency'],
              voltage_V=beam_parameters['rf_voltage'])
    beam_beam = dict(collisions=collisions, ramp_strength=None)
    parameters = dict(model=model, mode=mode, line_name=line_name, input_files=input_files,
                      error_seed=line.metadata.get('tuning_errors', {}).get('seed'),
                      rf=rf, beam_beam=beam_beam, beam_parameters=beam_parameters.copy())
    if ramp is not None:
        # The final bunch sizes refer to this ramp strength. The saved lenses can already be off.
        beam_beam['ramp_strength'] = float(ramp['beam_beam_strength'])
        # Luminosity was calculated for the matched optics before the ramp.
        parameters['beam_parameters'].pop('luminosity', None)
        parameters['matched_beam_parameters'] = matched_beam_parameters
    return parameters


def save_lattice(line, path):
    """Write native Line JSON and return the beam-beam lens strengths written to it.

    The installed Xfields element serializer omits numeric zero while its
    constructor defaults scale_strength to one. Record the actual value
    explicitly so ordinary xt.load() restores the prepared inactive machine.
    """
    import xtrack as xt

    data = line.to_dict(include_version=True)
    strengths = lens_strengths(line)
    for name, strength in strengths.items():
        data['elements'][name]['scale_strength'] = strength
    xt.json.dump(data, path)
    return strengths


def _replace_prepared_files(staging, lattice_path, parameters_path):
    """Publish the YAML and JSON. Restore the previous YAML if replacing the JSON fails."""
    new_yaml = staging / parameters_path.name
    new_json = staging / lattice_path.name
    previous_yaml = parameters_path.read_bytes() if parameters_path.exists() else None
    new_yaml.replace(parameters_path)
    try:
        new_json.replace(lattice_path)
    except OSError:
        if previous_yaml is None:
            parameters_path.unlink()
        else:
            new_yaml.write_bytes(previous_yaml)
            new_yaml.replace(parameters_path)
        raise


def save_prepared_lattice(line, filename, parameters):
    """Save the line and run parameters under prepared_lattices/<model>/<mode>/ and return both paths."""
    import numpy as np

    filename = Path(filename)
    if filename.parent != Path('.') or filename.suffix.lower() != '.json':
        raise ValueError('OUTPUT_FILE must be a JSON filename, for example prepared_lattice.json')
    folder = PROJECT_ROOT / 'prepared_lattices' / parameters['model'] / parameters['mode']
    lattice_path = folder / filename
    parameters_path = folder / 'prepared_machine_parameters.yaml'
    if filename.stem != 'prepared_lattice':
        parameters_path = folder / f'prepared_machine_parameters_{filename.stem}.yaml'
    folder.mkdir(parents=True, exist_ok=True)

    # PyYAML reads and writes ordinary Python scalars. The ramp also returns NumPy scalars.
    parameters = parameters.copy()
    for stage in ('beam_parameters', 'matched_beam_parameters'):
        if stage in parameters:
            parameters[stage] = {key: value.item() if isinstance(value, np.generic) else value
                                 for key, value in parameters[stage].items()}
    # A single writer owns this output pair until both files are ready.
    staging = folder / f'.{parameters_path.stem}.saving'
    staging.mkdir()
    try:
        strengths = save_lattice(line, staging / lattice_path.name)
        parameters['beam_beam'] = dict(parameters.get('beam_beam', {}), saved_lens_strengths=strengths)
        write_yaml(staging / parameters_path.name, parameters)
        _replace_prepared_files(staging, lattice_path, parameters_path)
    finally:
        rmtree(staging)
    return lattice_path, parameters_path
