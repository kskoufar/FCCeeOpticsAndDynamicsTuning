"""Project paths, model sources and shared YAML file access."""

from pathlib import Path

import yaml


project_root = Path(__file__).resolve().parents[1]
model_definitions_root = project_root / 'model_definitions'
acc_model_api = 'https://gitlab.cern.ch/api/v4/projects/acc-models%2Ffcc%2Facc-models-fcc-ee/repository'
circuit_repository = 'https://github.com/skostogl/fcc-ee-magnet-catalogue'


def local_definition_path(model, mode, kind):
    """Build the base YAML path for this model, mode and input kind."""
    return model_definitions_root / model / mode / kind / f'fccee_{mode}_{kind}.yaml'


def machine_parameters_input_path(model, mode):
    """Return the machine-parameter input YAML for this model and operating mode."""
    folder = model_definitions_root / model / mode / 'machine_parameters'
    return folder / f'fccee_{mode}_machine_parameters_input.yaml'


def read_yaml(path):
    """Read editable model definitions as ordinary Python values."""
    return yaml.safe_load(Path(path).read_text())


def write_yaml(path, data):
    """Write YAML in dictionary order and create the parent folder if needed."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(yaml.safe_dump(data, sort_keys=False))
