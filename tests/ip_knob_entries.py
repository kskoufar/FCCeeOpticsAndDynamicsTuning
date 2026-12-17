"""Read the active Z IP knob definitions and native line for calibration tests."""

from pathlib import Path

import pytest
import xtrack as xt
from lattice_preparation.lattice_io import read_yaml


MODEL = Path(__file__).resolve().parents[1] / 'model_definitions/LCC_108.4.0'


def ip_recipe(beam='p'):
    """Select the actual IP commands for one beam."""
    recipe = read_yaml(MODEL / 'z/knobs/fccee_z_knobs.yaml')
    return {key: {**group, 'knobs': group['knobs'][beam]}
            for key, group in recipe.items() if key.startswith('IP_')}


def native_line():
    """Load the real two-beam geometry with the Z optics, offline."""
    geometry = MODEL / 'fccee.json'
    strengths = MODEL / 'z/optics_z.json'
    if not (geometry.is_file() and strengths.is_file()):
        pytest.skip('Native Z geometry and strengths are required for this optics test')
    env = xt.load(geometry, with_progress=False)
    env.vars.load(strengths)
    return env['z_p']


def entry(section, ip, component=None):
    return next(knob for knob in section['knobs'] if knob['match_at'] == ip
                and (component is None or knob.get('component') == component))


def ips(section):
    return list(dict.fromkeys(knob['match_at'] for knob in section['knobs']))
