"""Generate one operating-point YAML from the selected ACC-model tag and reuse it offline."""

import pytest

from shared import paths
from lattice_preparation import machine_parameters
from lattice_preparation.machine_parameters import prepare_beam_inputs


z_point = """{'mode':'z', 'energy':45.6, 'coupling':.001, 'number of bunches':11200,
              'rf_freq':400e6, 'h':121200, 'xi_y_max':0.09 * 140 / 143.449594, 'bs_lengthening':1.2}"""
w_point = """{'mode':'w', 'energy':80., 'coupling':.001, 'number of bunches':1600,
              'rf_freq':400e6, 'h':121200, 'xi_y_max':0.1 * 20 / 23.614523, 'bs_lengthening':1.3}"""
tt_point = """{'mode':'tt', 'energy':182.5, 'coupling':.0005, 'number of bunches':60,
               'rf_freq':800e6, 'h':121200*2, 'xi_y_max':0.12*1.4/1.461988, 'bs_lengthening':1.18}"""
modes = f"mode_dict = {{}}\nmode_dict['z'] = {z_point}\nmode_dict['w'] = {w_point}\nmode_dict['tt'] = {tt_point}"


@pytest.fixture
def tagged_source(tmp_path, monkeypatch):
    declarations = {'tag-a': modes}
    monkeypatch.setattr(paths, 'model_definitions_root', tmp_path)
    monkeypatch.setattr(machine_parameters, 'get_mode_definitions', declarations.__getitem__)
    return declarations


@pytest.mark.parametrize('source', [modes, f"mode_dict: dict = {{'z': {z_point}, 'w': {w_point}}}"])
def test_generate_one_mode_from_tagged_inputs(tagged_source, tmp_path, source):
    tagged_source['tag-a'] = source
    inputs = prepare_beam_inputs('tag-a', 'z')
    path = tmp_path / 'tag-a/z/machine_parameters/fccee_z_machine_parameters_input.yaml'
    assert list(tmp_path.rglob('*.yaml')) == [path]
    assert paths.read_yaml(path) == inputs
    assert inputs == {'mode_dict': {'z': {
        'mode': 'z', 'energy': 45.6, 'coupling': .001, 'number of bunches': 11200,
        'rf_freq': 400e6, 'h': 121200, 'xi_y_max': .09 * 140 / 143.449594, 'bs_lengthening': 1.2,
    }}}


@pytest.mark.parametrize('mode', ['z', 't'])
def test_108_bunch_length_is_unscaled_in_local_inputs(mode):
    path = paths.machine_parameters_input_path('LCC_108.4.0', mode)
    assert paths.read_yaml(path)['mode_dict'][mode]['bs_lengthening'] == 1.0


@pytest.mark.parametrize('mode', ['z', 't'])
def test_108_uses_unscaled_length_only_when_creating_the_input(tagged_source, mode):
    tag = 'LCC_108.4.0'
    tagged_source[tag] = modes
    generated = prepare_beam_inputs(tag, mode)
    path = paths.machine_parameters_input_path(tag, mode)
    assert generated['mode_dict'][mode]['bs_lengthening'] == 1.0
    assert paths.read_yaml(path) == generated

    generated['mode_dict'][mode]['bs_lengthening'] = 1.1
    paths.write_yaml(path, generated)
    assert prepare_beam_inputs(tag, mode) == generated


def test_mode_and_tag_select_independent_inputs(tagged_source):
    tagged_source['tag-b'] = modes.replace('11200', '8000')
    first = prepare_beam_inputs('tag-a', 'z')
    second = prepare_beam_inputs('tag-b', 'z')
    w = prepare_beam_inputs('tag-a', 'w')
    assert first['mode_dict']['z']['number of bunches'] == 11200
    assert second['mode_dict']['z']['number of bunches'] == 8000
    assert set(w['mode_dict']) == {'w'}
    assert w['mode_dict']['w']['xi_y_max'] == .1 * 20 / 23.614523
    assert paths.read_yaml(paths.machine_parameters_input_path('tag-a', 'z')) == first


def test_top_lattice_uses_its_tt_operating_point(tagged_source, tmp_path):
    inputs = prepare_beam_inputs('tag-a', 't')
    path = tmp_path / 'tag-a/t/machine_parameters/fccee_t_machine_parameters_input.yaml'
    assert inputs == paths.read_yaml(path)
    assert set(inputs['mode_dict']) == {'t'}
    point = inputs['mode_dict']['t']
    assert point['mode'] == 'tt'
    assert point['energy'] == 182.5
    assert point['h'] == 121200 * 2
    assert point['xi_y_max'] == .12 * 1.4 / 1.461988
    assert point['bs_lengthening'] == 1.18


@pytest.mark.parametrize('invalid', [
    "mode_dict['z'] = make_inputs()",
    "mode_dict['z'] = {'mode': 'z', 'energy': 45.6}",
])
def test_invalid_inputs_never_publish_the_yaml(tagged_source, tmp_path, invalid):
    tagged_source['tag-a'] = invalid
    with pytest.raises(ValueError):
        prepare_beam_inputs('tag-a', 'z')
    assert list(tmp_path.rglob('*.yaml')) == []


def test_input_expressions_are_never_executed(tagged_source, tmp_path):
    marker = tmp_path / 'executed'
    expression = f"__import__('pathlib').Path({str(marker)!r}).touch()"
    tagged_source['tag-a'] = modes.replace('400e6', expression)
    with pytest.raises(ValueError):
        prepare_beam_inputs('tag-a', 'z')
    assert not marker.exists()


def test_local_yaml_is_authoritative_offline(tagged_source):
    original = prepare_beam_inputs('tag-a', 'z')
    path = paths.machine_parameters_input_path('tag-a', 'z')
    original['mode_dict']['z']['number of bunches'] = 9000
    paths.write_yaml(path, original)
    saved = path.read_bytes()
    tagged_source.clear()  # A second lookup would fail.

    assert prepare_beam_inputs('tag-a', 'z') == original
    assert path.read_bytes() == saved
