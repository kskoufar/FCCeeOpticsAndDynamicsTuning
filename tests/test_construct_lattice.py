"""Exercise the numbered constructor cells and check the line they prepare."""

import io
import json
import subprocess
import sys
import warnings
from copy import deepcopy
from pathlib import Path
from shutil import copyfile

import numpy as np
import pytest
import xtrack as xt

import knobs
import lattice_io
from lattice_io import read_yaml, write_yaml
from errors import ERROR_FAMILY_SWITCHES, STATIC_ERROR_FAMILY_SWITCHES
import errors as error_installation
from circuits_and_families import build_sections
from optics_tuning import error_recipe
from constructor_cells import (
    SCRIPT, cell_source, run_cells, run_loading_cells, run_preparation_cells)


@pytest.fixture
def build_lattice(model_input):
    def build(**settings):
        namespace = run_loading_cells(**settings)
        assert namespace['env'] is namespace['line'].env
        return namespace['line']
    return build


def run_knob_cell(namespace, *, tune_type='additive', chromaticity_type='additive', custom=False):
    """Run cell 8 with the selected family modes, followed by cell 11 when requested."""
    source = cell_source(8)
    for option, mode in [('tune_type', tune_type), ('chromaticity_type', chromaticity_type)]:
        setting = f"{option} = 'additive'"
        assert setting in source
        source = source.replace(setting, f"{option} = {mode!r}")
    exec(source, namespace)
    if custom:
        run_cells(namespace, 11)


# Load the line and locate its model inputs

def test_constructor_cells_are_numbered_in_execution_order():
    headings = [line for line in SCRIPT.read_text().splitlines() if line.startswith('# %%')]
    for number, heading in enumerate(headings, start=1):
        assert heading.startswith(f'# %% {number}. ')


def test_constructor_import_cell_from_its_folder():
    program = '''
from pathlib import Path
import sys
script = Path(sys.argv[1])
project_root = script.parents[1]
working_directory = Path.cwd()
namespace = dict(__name__='interactive_import_test')
sys.path[:] = [entry for entry in sys.path if Path(entry).resolve() != project_root]
previous_path = sys.path.copy()
cell = compile(sys.stdin.read(), str(script), 'exec')
exec(cell, namespace)
assert Path(namespace['errors'].__file__).resolve() == script.parent / 'errors.py'
import lattice_io
from shared import lattice_tools
assert lattice_io.MODEL_DEFINITIONS_ROOT == project_root / 'model_definitions'
assert not (script.parent / 'shared').is_symlink()
assert Path(lattice_tools.__file__) == project_root / 'shared' / 'lattice_tools.py'
assert namespace['match_tune_chroma'] is lattice_tools.match_tune_chroma
assert sys.path.count(str(project_root)) == 1
assert [entry for entry in sys.path if entry != str(project_root)] == previous_path
assert Path.cwd() == working_directory
first_run_path = sys.path.copy()
exec(cell, namespace)
assert sys.path == first_run_path
assert Path.cwd() == working_directory
'''
    result = subprocess.run(
        [sys.executable, '-B', '-E', '-c', program, str(SCRIPT)],
        input=cell_source(1), cwd=SCRIPT.parent, capture_output=True, text=True, timeout=30)
    assert result.returncode == 0, result.stderr


@pytest.mark.parametrize('as_line', [False, True], ids=['environment', 'line'])
def test_modified_local_model_loads_offline_and_survives_reload(
        model_input, tmp_path, monkeypatch, as_line):
    env = xt.load(model_input, with_progress=False)
    env['kqf2'] = .23
    local_path = tmp_path / 'my_model.json'
    (env['fccee_p_ring'] if as_line else env).to_json(local_path)
    monkeypatch.setattr(lattice_io, 'urlopen', lambda *a, **k: pytest.fail('Local mode tried to download'))
    namespace = run_loading_cells(LOCAL_MODEL=str(local_path))
    line = namespace['line']
    assert namespace['model_path'] == local_path.resolve()
    assert line['qf2a.0'].k1 == .23
    output = tmp_path / 'prepared_local.json'
    line.to_json(output)
    reloaded = xt.load(output, with_progress=False)
    assert reloaded.metadata == line.metadata
    assert reloaded['qf2a.0'].k1 == .23


def test_missing_local_model_is_not_downloaded(model_input, tmp_path, monkeypatch):
    monkeypatch.setattr(lattice_io, 'urlopen', lambda *a, **k: pytest.fail('Local mode tried to download'))
    path = tmp_path / 'missing.json'
    with pytest.raises(FileNotFoundError):
        run_loading_cells(LOCAL_MODEL=str(path))
    assert not path.exists()


def test_local_environment_uses_its_only_line(model_input, tmp_path):
    data = json.loads(model_input.read_text())
    data['lines']['private_ring'] = data['lines'].pop('fccee_p_ring')
    path = tmp_path / 'private_model.json'
    path.write_text(json.dumps(data))
    namespace = run_loading_cells(LOCAL_MODEL=str(path))
    assert namespace['line'] is namespace['env'].lines['private_ring']
    assert namespace['line_name'] == 'private_ring'


def test_local_environment_does_not_guess_between_unmatched_lines(model_input, tmp_path):
    data = json.loads(model_input.read_text())
    line_data = data['lines'].pop('fccee_p_ring')
    data['lines'] = dict(ring_a=line_data, ring_b=line_data)
    path = tmp_path / 'two_rings.json'
    path.write_text(json.dumps(data))
    with pytest.raises(KeyError):
        run_loading_cells(LOCAL_MODEL=str(path))


def test_local_model_needs_no_definitions_directory(model_input, tmp_path, monkeypatch):
    monkeypatch.setattr(lattice_io, 'MODEL_DEFINITIONS_ROOT', tmp_path / 'absent')
    monkeypatch.setattr(lattice_io, 'urlopen', lambda *a, **k: pytest.fail('Local mode tried to download'))
    namespace = run_loading_cells(LOCAL_MODEL=str(model_input))
    assert namespace['model_path'] == model_input.resolve()
    assert namespace['line']['qf2a.0'].k1 == .2
    assert not (tmp_path / 'absent').exists()


def test_constructor_downloads_missing_tagged_lattice_and_reuses_it(model_input, tmp_path, monkeypatch):
    calls = []
    def fetch(url, timeout):
        calls.append(url)
        return io.BytesIO(model_input.read_bytes())

    monkeypatch.setattr(lattice_io, 'urlopen', fetch)
    namespace = run_loading_cells(MODEL='test-tag')
    run_cells(namespace, 3)
    assert len(calls) == 1 and 'ref=test-tag' in calls[0]
    assert namespace['model_path'].read_bytes() == model_input.read_bytes()

    # Starting at read_yaml reports a missing local file without contacting the catalogue.
    namespace['circuits_path'] = tmp_path / 'missing_circuits.yaml'
    with pytest.raises(FileNotFoundError, match='missing_circuits.yaml'):
        run_cells(namespace, 'local circuits')


def test_loading_preserves_original_fields_and_variables(model_input, build_lattice):
    original = xt.load(model_input, with_progress=False)['fccee_p_ring']
    reference = original.get_table(attr=True)
    variables = original.vars.get_table()
    line = build_lattice()
    current = line.get_table(attr=True).rows[list(reference.name)]
    fields = (
        's', 'length', 'angle', 'rot_s_rad', 'rot_x_rad', 'rot_y_rad',
        'shift_x', 'shift_y', 'shift_s', 'hkick', 'vkick', 'ks', 'ksoll', 'bs',
        'voltage', 'frequency', 'phase', 'lag', 'lag_taper', 'phase_taper',
        'radiation_flag', 'delta_taper',
    ) + tuple(f'k{order}{skew}l' for order in range(6) for skew in ('', 's'))
    for name in fields:
        np.testing.assert_array_equal(reference[name], current[name], err_msg=name)
    np.testing.assert_array_equal(variables.value, line.get(list(variables.name)))
    assert list(line.element_names) == list(original.element_names)
    assert list(line.vars.get_table().name) == list(variables.name)
    assert line.metadata == original.metadata


@pytest.mark.parametrize('tag', ['LCC_107.0.3', 'other-model'])
def test_local_definition_selection_is_independent_of_future_download_tag(model_input, tag):
    namespace = run_preparation_cells(LOCAL_MODEL=str(model_input), DEFINITIONS_TAG=tag)
    folder = model_input.parent.parent
    assert namespace['model_definitions_dir'] == folder
    assert namespace['errors_path'] == folder / 'errors/fccee_z_errors.yaml'
    assert 'on_error_survey' not in namespace['line'].vars
    assert namespace['knobs_path'] == folder / 'knobs/fccee_z_knobs.yaml'
    assert all(namespace['line'][name] == 0. for name in STATIC_ERROR_FAMILY_SWITCHES)
    assert not (lattice_io.MODEL_DEFINITIONS_ROOT / 'other-model').exists()


def test_constructor_uses_selected_mode_for_local_definition_files(model_input):
    # Supply the other mode's circuits and check its two recipe paths offline.
    folder = model_input.parent.parent.parent / 'w' / 'circuits'
    folder.mkdir(parents=True)
    copyfile(model_input.parent.parent / 'circuits/fccee_z_circuits.yaml',
             folder / 'fccee_w_circuits.yaml')
    ns = run_loading_cells(LOCAL_MODEL=str(model_input), MODE='w')
    run_cells(ns, 4, 'local circuits', 6)
    for cell, kind in [(8, 'knobs'), (9, 'errors')]:
        with pytest.raises(FileNotFoundError) as failure:
            run_cells(ns, cell)
        assert Path(failure.value.filename) == folder.parent / kind / f'fccee_w_{kind}.yaml'


# Read circuits, identify magnet bores and group the magnets

def test_constructor_can_download_circuits_each_time_or_read_local_yaml(model_input, monkeypatch):
    from io import BytesIO
    from openpyxl import Workbook
    import circuits_and_families as circuits_preparation

    folder = model_input.parent.parent / 'circuits'
    path = folder / 'fccee_z_circuits.yaml'
    original = read_yaml(path)
    workbook = Workbook()
    workbook.remove(workbook.active)
    for name in ('Circuits_Dipoles', 'Circuits_Quads', 'Circuits_Sexts',
                 'Indiv_Powered', 'Higher_Multipoles', 'Elements_Flat'):
        sheet = workbook.create_sheet(name)
        sheet.append(['Old Name', 'Family', 'Circuit', 'Region'])
        if name in ('Indiv_Powered', 'Elements_Flat'):
            for family, members in original['families'].items():
                for member in members:
                    sheet.append([member, family, None, 'ARC12'])
    contents = BytesIO()
    workbook.save(contents)
    workbook.close()
    downloads = []

    def download(url, timeout):
        downloads.append(url)
        return BytesIO(contents.getvalue())

    monkeypatch.setattr(circuits_preparation, 'urlopen', download)
    namespace = run_loading_cells(LOCAL_MODEL=str(model_input))
    run_cells(namespace, 4, 'local circuits')
    assert downloads == []
    assert namespace['catalogue'] == original
    run_cells(namespace, 5, 5)
    assert len(downloads) == 2
    assert namespace['circuits_path'] == path
    assert namespace['families'] == original['families']
    assert namespace['catalogue'] == read_yaml(path)


def test_constructor_builds_both_beam_tables_only_when_requested(model_input, capsys):
    path = model_input.parent.parent / 'circuits/fccee_z_magnet_bores.yaml'
    original = path.read_bytes()
    namespace = run_loading_cells(LOCAL_MODEL=str(model_input))
    run_cells(namespace, 4, 'local circuits')
    assert namespace['magnet_bore_mapping']['magnets']['qf2a.0'] == dict(region='ARC12', aperture=2)
    assert 'error_definitions' not in namespace
    run_cells(namespace, 6, 8, 9, 10, 11)
    assert 'magnet_bore_mapping' not in namespace['sampled_errors']
    assert 'magnet_bores' not in namespace
    assert 'error_sign_mapping' not in namespace
    assert 'Beam: fccee_' not in capsys.readouterr().out
    definitions = namespace['magnet_bore_definitions']
    bores = definitions['BEAM_APERTURES']
    mapping = error_installation.build_error_sign_mapping(bores, definitions['BEAM_DIRECTIONS'])
    error_installation.print_error_sign_mapping(mapping, bores, arcs=definitions['ARCS'], status=definitions['STATUS'])
    assert set(mapping) == {'fccee_p_ring', 'fccee_e_ring'}
    assert len(mapping['fccee_p_ring']) == 24
    assert len(mapping['fccee_e_ring']) == 24
    assert mapping['fccee_p_ring']['ARC12']['dipole']['b2']['systematic_factor'] == 1
    assert mapping['fccee_p_ring']['ARC23']['dipole']['b2']['systematic_factor'] == -1
    assert mapping['fccee_e_ring']['ARC12']['dipole']['b2']['systematic_factor'] == 1
    assert mapping['fccee_e_ring']['ARC23']['dipole']['b2']['systematic_factor'] == -1
    assert mapping['fccee_p_ring']['DS1R'] == mapping['fccee_p_ring']['ARC12']
    assert mapping['fccee_p_ring']['DS2L'] == mapping['fccee_p_ring']['ARC12']
    assert namespace['magnet_bores_path'] == path
    assert 'error_sign_mapping' not in namespace['line'].metadata
    assert all(namespace['line'][name] == 0. for name in STATIC_ERROR_FAMILY_SWITCHES)
    assert set(namespace['env'].lines) == {'fccee_p_ring'}
    assert path.read_bytes() == original
    output = capsys.readouterr().out
    assert 'Beam: fccee_p_ring' in output
    assert 'Beam: fccee_e_ring' in output
    assert 'Frozen magnet bore assignments' in output


def test_constructor_requires_frozen_assignments_without_regenerating_them(model_input):
    path = model_input.parent.parent / 'circuits/fccee_z_magnet_bores.yaml'
    path.unlink()
    namespace = run_loading_cells(LOCAL_MODEL=str(model_input))
    run_cells(namespace, 4, 'local circuits', 6)
    assert namespace['magnet_bore_mapping'] is None
    with pytest.raises(ValueError, match='aperture_2_clockwise requires magnet_bore_mapping'):
        run_cells(namespace, 9)
    assert not path.exists()


def test_constructor_generates_sections_from_the_requested_local_model(model_input, tmp_path):
    line = xt.load(model_input, with_progress=False)['fccee_p_ring']
    line.env.new('ipb', xt.Marker)
    names = list(line.element_names)
    names.insert(names.index('straight_ipb'), 'ipb')
    custom = line.env.new_line(components=names)
    custom.particle_ref = line.particle_ref
    local_path = tmp_path / 'custom_model.json'
    custom.to_json(local_path)
    original = local_path.read_bytes()

    namespace = run_preparation_cells(LOCAL_MODEL=str(local_path))

    assert namespace['sections']['COLLISION_POINTS'] == ['ipb']
    assert namespace['sections'] == build_sections(namespace['line'])
    assert not (model_input.parent / 'custom_model_sections.yaml').exists()
    assert local_path.read_bytes() == original


def test_mapping_keeps_source_region_without_parsing_circuit_names(model_input):
    path = model_input.parent.parent / 'circuits' / 'fccee_z_circuits.yaml'
    catalogue = read_yaml(path)
    catalogue['circuits'] = {'PS_section2_quad': ['qf2a.0']}
    catalogue['regions']['ARC12'].remove('qf2a.0')
    catalogue['regions']['DS1R'] = ['qf2a.0']
    catalogue.pop('location_pattern')
    write_yaml(path, catalogue)
    namespace = run_preparation_cells(LOCAL_MODEL=str(model_input))
    mapping = namespace['magnets_by_family']
    assert mapping['QF2A'][0]['region'] == 'DS1R'
    assert mapping['QF2A'][0]['circuit'] == 'PS_section2_quad'
    assert 'location' not in mapping['QF2A'][0]


# Install ring and IP correction knobs

def test_knob_cell_alone_provides_an_ideal_coupling_trim(model_input):
    namespace = run_loading_cells(LOCAL_MODEL=str(model_input))
    run_cells(namespace, 4, 8)
    line = namespace['line']
    trim = 'dk1sl_coupling_sf1a.0'
    assert trim in line.metadata['correction_knobs']['coupling']['knobs']
    sextupole = line['sf1a.0']
    before = (sextupole.knl[0], sextupole.ksl[1], sextupole.ksl[3])
    line[trim] = 3e-4
    assert sextupole.ksl[1] == pytest.approx(before[1] + 3e-4)
    assert (sextupole.knl[0], sextupole.ksl[3]) == (before[0], before[2])
    assert 'tuning_errors' not in line.metadata


def test_constructor_knob_cells_match_the_full_recipe(model_input):
    namespace = run_loading_cells(LOCAL_MODEL=str(model_input))
    other = run_loading_cells(LOCAL_MODEL=str(model_input))['line']
    run_cells(namespace, 4)
    recipe = read_yaml(namespace['knobs_path'])
    recipe['CUSTOM'] = dict(knobs=[
        dict(knob_name='sf_offset', targets=[dict(variables=['ksf1', 'ksf2'])]),
        dict(knob_name='local_qf_trim', targets=[dict(elements='qf2a.0')])])
    write_yaml(namespace['knobs_path'], recipe)
    installed = knobs.install_knobs(other, recipe, chromaticity_type='scale')
    run_knob_cell(namespace, chromaticity_type='scale')
    assert installed['tune'] == namespace['tune_knobs']
    assert installed['chromaticity'] == namespace['chromaticity_knobs']
    line = namespace['line']
    assert 'sf_offset' not in line.vars
    run_knob_cell(namespace, chromaticity_type='scale', custom=True)
    np.testing.assert_equal(other.to_dict(), line.to_dict())
    line['sf_offset'], line['local_qf_trim'] = .025, .01
    line['ksf1_chromaticity_corr'], line['kqf2_tune_corr'] = 1.02, .03
    run_knob_cell(namespace, chromaticity_type='scale', custom=True)
    assert line['sf1a.0'].k2 == pytest.approx(.3 * 1.02 + .025)
    assert line['qf2a.0'].k1 == pytest.approx(.2 + .03 + .01)


@pytest.mark.parametrize('tune_type,chroma_type,existing_scale', [
    ('scale', 'additive', False), ('additive', 'scale', False), ('scale', 'scale', True)])
def test_knob_cell_family_modes_and_matching_survive_a_rerun(model_input, tune_type, chroma_type, existing_scale):
    namespace = run_loading_cells(LOCAL_MODEL=str(model_input))
    run_cells(namespace, 4)
    line = namespace['line']
    if existing_scale:
        knobs.install_tune_knobs(line, families=['kqf2'], type='scale')
        line['kqf2_tune_corr'] = 1.01
    run_knob_cell(namespace, tune_type=tune_type, chromaticity_type=chroma_type)
    assert line.metadata['correction_knobs']['tunes']['type'] == tune_type
    assert line.metadata['correction_knobs']['chromaticity']['type'] == chroma_type
    assert line['kqf2_tune_corr'] == (1.01 if existing_scale else float(tune_type == 'scale'))
    assert line['ksf1_chromaticity_corr'] == float(chroma_type == 'scale')

    assert 'kqf2_match' not in line.vars and 'sf.k2n.chroma.knob' not in line.vars
    line['kqf2_tune_corr'] = 1.02 if tune_type == 'scale' else .02
    line['ksf1_chromaticity_corr'] = 1.04 if chroma_type == 'scale' else .04
    assert line['qf2a.0'].k1 == pytest.approx(.2 * 1.02 if tune_type == 'scale' else .22)
    assert line['sf1a.0'].k2 == pytest.approx(.3 * 1.04 if chroma_type == 'scale' else .34)
    if not existing_scale:
        line['on_tune_corr'] = line['on_chromaticity_corr'] = .5
        assert line['qf2a.0'].k1 == pytest.approx(.2 * .5 * 1.02 if tune_type == 'scale' else .21)
        assert line['sf1a.0'].k2 == pytest.approx(.3 * .5 * 1.04 if chroma_type == 'scale' else .32)
    before = deepcopy(line.to_dict())
    run_knob_cell(namespace, tune_type=tune_type, chromaticity_type=chroma_type)
    np.testing.assert_equal(line.to_dict(), before)


def test_batch_rejects_retired_family_lists_and_constructor_skips_missing_sections(model_input):
    namespace = run_loading_cells(LOCAL_MODEL=str(model_input))
    run_cells(namespace, 4)
    line = namespace['line']
    recipe = dict(tune_variables=['kqf2', 'kqd1'],
                  chromaticity_variables=['ksf1', 'ksf2', 'ksd1', 'ksd2'],
                  matching_sextupoles={'sf_match': 'sf[12]a.*', 'sd_match': 'sd[12]a.*'},
                  second_order_chromaticity=dict(quadrupole_variables=['kqf2', 'kqd1'],
                                                 knobs=['dko_arc_f', 'dko_arc_d'], switch='on_arc_octupole_corr'))
    knobs.install_tune_knobs(line, families=['kqf2'], type='scale')
    line['on_tune_corr'], line['kqf2_tune_corr'] = .5, 1.02
    before = deepcopy(line.to_dict())
    with pytest.raises(ValueError, match='tune_variables'):
        knobs.install_knobs(line, recipe, tune_type='scale')
    np.testing.assert_equal(line.to_dict(), before)
    write_yaml(namespace['knobs_path'], recipe)
    with pytest.warns(UserWarning, match='Skipping missing knob section'):
        run_cells(namespace, 8, 11)
    assert namespace['tune_knobs'] == namespace['chromaticity_knobs'] == []
    np.testing.assert_equal(line.to_dict(), before)


def test_constructor_installs_only_sections_in_the_knob_yaml(model_input):
    ns = run_loading_cells(LOCAL_MODEL=str(model_input))
    run_cells(ns, 4)
    line = ns['line']
    knobs.install_tune_knobs(line, families=['kqf2'])
    line['kqf2_tune_corr'] = .007
    definitions = read_yaml(ns['knobs_path'])
    selected = {'CHROMATICITY': definitions['CHROMATICITY']}
    write_yaml(ns['knobs_path'], selected)
    with pytest.warns(UserWarning) as skipped:
        run_cells(ns, 8, 11)
    assert {str(w.message) for w in skipped} == {
        f'Skipping missing knob section: {name}' for name in definitions.keys() - selected.keys()}
    assert ns['knob_definitions'] == selected
    assert ns['tune_knobs'] == []
    assert ns['chromaticity_knobs'] == [k['knob_name'] for k in selected['CHROMATICITY']['knobs']]
    assert line['kqf2_tune_corr'] == .007
    assert line['qf2a.0'].k1 == pytest.approx(.207)
    assert {'kqd1_tune_corr', 'on_nonlinear', 'on_coupling_corr'}.isdisjoint(line.vars.keys())
    line['ksf1_chromaticity_corr'] = .01
    assert line['sf1a.0'].k2 == pytest.approx(.31)


def test_one_section_recipe_installs_only_supplied_knobs(model_input):
    ns = run_loading_cells(LOCAL_MODEL=str(model_input))
    run_cells(ns, 4)
    line = ns['line']
    full_recipe = read_yaml(ns['knobs_path'])
    recipe = {'TUNE': full_recipe['TUNE']}
    with warnings.catch_warnings():
        warnings.simplefilter('error', UserWarning)
        installed = knobs.install_knobs(line, recipe)
    assert installed == {'tune': [k['knob_name'] for k in recipe['TUNE']['knobs']]}
    line['kqf2_tune_corr'] = .01
    assert line['qf2a.0'].k1 == pytest.approx(.21)
    assert {'on_nonlinear', 'on_coupling_corr', 'on_chromaticity_corr'}.isdisjoint(line.vars.keys())


def test_complete_standard_recipe_runs_without_missing_section_warnings(model_input):
    ns = run_loading_cells(LOCAL_MODEL=str(model_input))
    run_cells(ns, 4)
    definitions = read_yaml(ns['knobs_path'])
    assert 'CUSTOM' not in definitions
    with warnings.catch_warnings():
        warnings.simplefilter('error', UserWarning)
        run_cells(ns, 8, 11)
        knobs.install_knobs(ns['line'], definitions)


def test_present_nonlinear_section_requires_a_master_name(model_input):
    ns = run_loading_cells(LOCAL_MODEL=str(model_input))
    run_cells(ns, 4)
    definitions = read_yaml(ns['knobs_path'])
    definitions['NONLINEAR'] = dict(knobs=[{}])
    write_yaml(ns['knobs_path'], definitions)
    before = deepcopy(ns['line'].to_dict())
    with pytest.raises(ValueError, match='name'):
        knobs.install_knobs(ns['line'], definitions)
    np.testing.assert_equal(ns['line'].to_dict(), before)

    run_cells(ns, 8)
    with pytest.raises(ValueError, match='name'):
        run_cells(ns, 11)
    assert 'on_nonlinear' not in ns['line'].vars


@pytest.mark.parametrize('bad_name,bad_target,batch_error,cell_error', [
    ('on_nonlinear', 'kqf2', 'names used more than once.*on_nonlinear', 'on_nonlinear'),
    ('bad_trim', 'missing_family', 'Unknown lattice variable.*missing_family', 'missing_family')])
def test_cell_keeps_ramp_and_earlier_custom_trim_when_a_later_command_fails(
        model_input, bad_name, bad_target, batch_error, cell_error):
    ns = run_loading_cells(LOCAL_MODEL=str(model_input))
    run_cells(ns, 4)
    line = ns['line']
    definitions = read_yaml(ns['knobs_path'])
    definitions['CUSTOM'] = dict(knobs=[
        dict(knob_name='qd_offset', targets=[dict(variables='kqd1')]),
        dict(knob_name=bad_name, targets=[dict(variables=bad_target)])])
    before = deepcopy(line.to_dict())
    with pytest.raises(ValueError, match=batch_error):
        knobs.install_knobs(line, definitions)
    np.testing.assert_equal(line.to_dict(), before)

    write_yaml(ns['knobs_path'], definitions)
    run_cells(ns, 8)
    with pytest.raises(ValueError, match=cell_error):
        run_cells(ns, 11)
    assert set(line.metadata['correction_knobs']['custom']) == {'qd_offset'}
    line['on_nonlinear'], line['qd_offset'] = .5, .01
    assert line['sf1a.0'].k2 == pytest.approx(.15)
    assert line['qd1a.0'].k1 == pytest.approx(-.19)


def test_empty_yaml_document_skips_all_knob_sections_without_changing_the_line(model_input):
    ns = run_loading_cells(LOCAL_MODEL=str(model_input))
    run_cells(ns, 4)
    ns['knobs_path'].write_text('# No knobs selected for this lattice.\n')
    line = ns['line']
    before = deepcopy(line.to_dict())
    with pytest.warns(UserWarning):
        run_cells(ns, 8, 11)
    assert ns['knob_definitions'] == {}
    assert ns['tune_knobs'] == ns['chromaticity_knobs'] == []
    assert knobs.install_knobs(line, read_yaml(ns['knobs_path'])) == {}
    np.testing.assert_equal(line.to_dict(), before)


def test_yaml_switch_and_knob_names_drive_the_fields_and_reference_reset(model_input, monkeypatch):
    from optics_tuning.workflows.correction_workflow import prepare_reference

    ns = run_loading_cells(LOCAL_MODEL=str(model_input))
    run_cells(ns, 4, 'local circuits', 6, 9)
    line = ns['line']
    defs = read_yaml(ns['knobs_path'])
    defs['NONLINEAR']['knobs'][0]['knob_name'] = 'nonlinear_ramp'
    defs['TUNE'] = dict(switch='tune_gate', knobs=[dict(knob_name='pair', targets=[dict(variables=['kqf2', 'kqd1'])])])
    defs['COUPLING']['switch'] = 'skew_gate'
    defs['COUPLING']['knobs'][0]['knob_name'] = 'skew_<element>'
    write_yaml(ns['knobs_path'], defs)
    run_cells(ns, 8, 10, 11)
    line['nonlinear_ramp'] = .5
    assert line['sf1a.0'].k2 == pytest.approx(.15)
    line['nonlinear_ramp'] = 1.
    line['skew_sf1a.0'] = .002
    assert line['sf1a.0'].ksl[1] == pytest.approx(.002)
    current = next(row['current_A'] for row in ns['sextupole_trim_summary'] if row['element_name'] == 'sf1a.0')
    assert line[current] != 0.
    line['skew_gate'] = 0.
    assert line[current] == 0.
    assert ns['tune_knobs'] == ['pair']
    line['tune_gate'], line['pair'] = .5, .02
    line['ksf1_chromaticity_corr'] = .03
    knobs.record_matched_settings(line)
    line['tune_gate'], line['pair'], line['ksf1_chromaticity_corr'] = 0., 0., 0.
    run_cells(ns, 8, 10, 11)
    monkeypatch.setattr(line, 'twiss', lambda **kwargs: None)
    prepare_reference(line)
    assert line['tune_gate'] == .5
    assert line['qf2a.0'].k1 == pytest.approx(.21)
    assert line['qd1a.0'].k1 == pytest.approx(-.19)
    assert line['sf1a.0'].k2 == pytest.approx(.33)


@pytest.mark.parametrize('installed,requested', [('additive', 'scale'), ('scale', 'additive')])
@pytest.mark.parametrize('section,record,installer', [
    ('TUNE', 'tunes', knobs.install_tune_knobs),
    ('CHROMATICITY', 'chromaticity', knobs.install_chromaticity_knobs)])
def test_knob_cell_reports_conflict_at_the_requested_installer(model_input, section, record, installer,
                                                           installed, requested):
    ns = run_loading_cells(LOCAL_MODEL=str(model_input))
    run_cells(ns, 4)
    line = ns['line']
    definition = read_yaml(ns['knobs_path'])[section]
    first, second = definition['knobs'][:2]
    installer(line, families=[first['targets'][0]['variables']], type=installed)
    line[first['knob_name']] = 1.02 if installed == 'scale' else .02
    before = deepcopy(line.metadata['correction_knobs'][record])

    with pytest.raises(ValueError, match='(?=.*additive)(?=.*scale)'):
        run_knob_cell(ns, **{section.lower() + '_type': requested})

    assert line.metadata['correction_knobs'][record] == before
    assert line[first['knob_name']] == (1.02 if installed == 'scale' else .02)
    assert second['knob_name'] not in line.vars
    line['dk1sl_coupling_sf1a.0'] = 3e-4
    assert line['sf1a.0'].ksl[1] == pytest.approx(3e-4)
    run_knob_cell(ns, **{section.lower() + '_type': installed})
    assert second['knob_name'] in line.vars
    assert line['sf1a.0'].ksl[1] == pytest.approx(3e-4)


def test_knob_mode_in_yaml_fails_at_its_installer(model_input):
    ns = run_loading_cells(LOCAL_MODEL=str(model_input))
    run_cells(ns, 4)
    recipe = read_yaml(ns['knobs_path'])
    recipe['CHROMATICITY']['type'] = 'scale'
    write_yaml(ns['knobs_path'], recipe)
    with pytest.raises(ValueError, match='type.*Python'):
        run_cells(ns, 8)
    line = ns['line']
    line['kqf2_tune_corr'] = .01
    assert line['qf2a.0'].k1 == pytest.approx(.21)
    assert 'ksf1_chromaticity_corr' not in line.vars


def test_batch_rejects_duplicate_name_up_front_and_cell_reports_it_at_tune(model_input):
    namespace = run_loading_cells(LOCAL_MODEL=str(model_input))
    run_cells(namespace, 4)
    line = namespace['line']
    definitions = read_yaml(namespace['knobs_path'])
    definitions['SECOND_ORDER_CHROMATICITY']['knobs'][0]['knob_name'] = 'kqf2_tune_corr'
    before = deepcopy(line.to_dict())
    with pytest.raises(ValueError, match='names used more than once.*kqf2_tune_corr'):
        knobs.install_knobs(line, definitions)
    np.testing.assert_equal(line.to_dict(), before)
    write_yaml(namespace['knobs_path'], definitions)
    with pytest.raises(ValueError, match='kqf2_tune_corr'):
        run_cells(namespace, 8)
    assert 'tunes' not in line.metadata['correction_knobs']
    line['kqf2_tune_corr'] = .01
    assert line['qf2a.0'].knl[3] == pytest.approx(.01)
    assert line['qf2a.0'].k1 == pytest.approx(.2)


def test_knob_cell_completes_partial_saved_line(model_input):
    namespace = run_preparation_cells(LOCAL_MODEL=str(model_input))
    line = namespace['line'] = xt.load(model_input, with_progress=False)['fccee_p_ring']
    namespace['knobs'].install_tune_knobs(line, families=['kqf2'])
    line['on_tune_corr'], line['kqf2_tune_corr'] = .5, .004
    run_cells(namespace, 8)
    assert line['qf2a.0'].k1 == pytest.approx(.202)
    assert line['kqd1_tune_corr'] == 0.
    assert line['dk1sl_coupling_sf1a.0'] == 0.
    before = deepcopy(line.to_dict())
    run_cells(namespace, 8)
    np.testing.assert_equal(line.to_dict(), before)


# Install errors and prepare or reload the complete line

def test_line_frame_errors_prepare_without_magnet_bore_file(model_input):
    folder = model_input.parent.parent / 'errors'
    (folder.parent / 'circuits/fccee_z_magnet_bores.yaml').unlink()
    recipe = dict(TRUNCATION=3., FIELD_ERROR_DEFAULTS=dict(reference_radius=.01),
                  FIELD_ERRORS=[dict(elements=['qf2a.0'], harmonics=dict(b2=dict(systematic=.01)))])
    write_yaml(folder / 'fccee_z_errors.yaml', recipe)
    namespace = run_preparation_cells(LOCAL_MODEL=str(model_input))
    assert namespace['magnet_bore_mapping'] is None
    term, = namespace['sampled_errors']['magnets']['qf2a.0']['field_errors']['b2']
    assert term['reference_frame'] == 'line' and term['systematic'] == .01
    assert not namespace['magnet_bores_path'].exists()


def test_invalid_coil_calibration_stops_only_the_coil_cell_and_can_be_corrected(model_input):
    namespace = run_loading_cells(LOCAL_MODEL=str(model_input))
    run_cells(namespace, 4, 'local circuits', 6)
    path = namespace['errors_path']
    definitions = read_yaml(path)
    calibration = definitions['SKEW_TRIM_COIL_INDUCED_ERRORS']
    gradient = calibration['skew_gradient_per_ampere']
    calibration['skew_gradient_per_ampere'] = 0.
    write_yaml(path, definitions)
    run_cells(namespace, 8, 9)
    line = namespace['line']
    assert 'dk1sl_coupling_sf1a.0' in line.metadata['correction_knobs']['coupling']['knobs']
    before = deepcopy(line.to_dict())
    with pytest.raises(ValueError, match='nonzero gradient per ampere'):
        run_cells(namespace, 10)
    np.testing.assert_equal(line.to_dict(), before)

    calibration['skew_gradient_per_ampere'] = gradient
    write_yaml(path, definitions)
    restarted = run_preparation_cells(LOCAL_MODEL=str(model_input))
    assert {row['element_name'] for row in restarted['sextupole_trim_summary']} == {
        'sf1a.0', 'sf2a.0', 'sd1a.0', 'sd2a.0'}


@pytest.mark.parametrize('survey_seed', [None, 0])
def test_constructor_keeps_errors_off_during_each_installation(model_input, monkeypatch, survey_seed):
    installers = ['install_magnet_misalignment_errors', 'install_girder_misalignment_errors',
                  'install_magnet_field_errors', 'install_magnetic_centre_errors',
                  'install_bpm_readout_errors']
    calls = []

    def checked_installer(name, installer):
        def install(line, sampled_errors):
            assert all(line[switch] == 0. for switch in ERROR_FAMILY_SWITCHES if switch in line.vars)
            calls.append(name)
            installer(line, sampled_errors)
            assert all(line[switch] == 0. for switch in ERROR_FAMILY_SWITCHES if switch in line.vars)
        return install

    for name in installers:
        monkeypatch.setattr(error_installation, name,
                            checked_installer(name, getattr(error_installation, name)))

    def get_seed(folder, seed):
        assert survey_seed is not None and seed == survey_seed
        assert folder == model_input.parent.parent / 'errors'
        return folder / 'LT50+WIRE180_seed0.coo'

    def install_survey(line, seed_file):
        assert seed_file.name == 'LT50+WIRE180_seed0.coo'
        calls.append('install_survey_misalignments')
        line['on_error_survey'] = 0.

    monkeypatch.setattr(error_installation, 'get_survey_seed', get_seed)
    monkeypatch.setattr(error_installation, 'install_survey_misalignments', install_survey)
    if survey_seed is not None:
        installers.insert(-1, 'install_survey_misalignments')
    namespace = run_preparation_cells(LOCAL_MODEL=str(model_input), SURVEY_SEED=survey_seed)
    assert calls == installers
    assert ('on_error_survey' in namespace['line'].vars) == (survey_seed is not None)
    assert all(namespace['line'][name] == 0. for name in STATIC_ERROR_FAMILY_SWITCHES)


def test_errors_follow_the_nonlinear_switch_in_either_installation_order(model_input):
    knobs_first = run_loading_cells(LOCAL_MODEL=str(model_input))
    run_cells(knobs_first, 4, 'local circuits', 6, 8, 9, 10)
    assert 'on_nonlinear' not in knobs_first['line'].vars
    run_cells(knobs_first, 11)
    errors_first = run_loading_cells(LOCAL_MODEL=str(model_input))
    run_cells(errors_first, 4, 'local circuits', 6, 9, 8, 10, 11)
    assert knobs_first['sampled_errors'] == errors_first['sampled_errors']

    for ns in (knobs_first, errors_first):
        line = ns['line']
        line['on_error_field'] = 1.
        dipole = line['b']
        a4, a2 = float(dipole.ksl_rel[3]), float(dipole.ksl_rel[1])
        sextupole = line.get_table(attr=True)['k2l', 'sf1a.0']
        assert a4 != 0. and a2 != 0. and sextupole != 0.

        line['dko_arc_f'] = .02
        octupole_trim = .02 * line['qf2a.0'].length
        for ramp in (.5, 0., 1.):
            line['on_nonlinear'] = ramp
            assert dipole.ksl_rel[3] == pytest.approx(ramp * a4)
            assert dipole.ksl_rel[1] == a2
            assert line.get_table(attr=True)['k2l', 'sf1a.0'] == pytest.approx(ramp * sextupole)
            assert line['qf2a.0'].knl[3] == pytest.approx(octupole_trim)
        line['on_error_field'] = 0.
        assert dipole.ksl_rel[3] == 0.


@pytest.mark.parametrize('as_line', [False, True], ids=['environment', 'line'])
def test_constructor_installs_nominal_controls_and_preserves_expressions(
        model_input, tmp_path, as_line):
    env = xt.load(model_input, with_progress=False)
    original = env['fccee_p_ring']
    original['base_kick'] = 2e-6
    env.new('corrector_h', xt.Multipole, knl=[0.])
    env.new('hcor_qf2a.0', 'corrector_h')
    original.ref['hcor_qf2a.0'].knl[0] = -original.ref['base_kick']
    original.insert('hcor_qf2a.0', at=0.)
    circuits_path = model_input.parent.parent / 'circuits/fccee_z_circuits.yaml'
    catalogue = read_yaml(circuits_path)
    catalogue['regions']['ARC12'].append('hcor_qf2a.0')
    write_yaml(circuits_path, catalogue)
    source = tmp_path / 'constructor_input.json'
    (original if as_line else env).to_json(source)
    reference = original.get_table(attr=True)
    variables = original.vars.get_table()

    namespace = run_preparation_cells(LOCAL_MODEL=str(source))
    line = namespace['line']

    assert namespace['env'] is line.env
    assert line.metadata['tuning_errors']['source'] == namespace['errors_path'].name
    assert namespace['model_definitions_dir'] == model_input.parent.parent
    assert namespace['circuits_path'].parent == namespace['model_definitions_dir'] / 'circuits'
    assert namespace['families'] is namespace['catalogue']['families']
    assert namespace['families']['QF2A'] == ['qf2a.0']
    assert namespace['circuits'] == {}
    assert namespace['regions'] == catalogue['regions']
    assert namespace['individually_powered'] == ['b']
    assert namespace['tune_knobs'] == ['kqf2_tune_corr', 'kqd1_tune_corr']
    assert namespace['error_definitions']['FIELD_ERROR_DEFAULTS']['reference_radius'] == .010
    assert line.metadata['tuning_errors']['seed'] == 12345
    assert all(line[name] == 0. for name in STATIC_ERROR_FAMILY_SWITCHES)
    assert 'on_errors' not in line.vars
    assert list(line.element_names) == list(original.element_names)
    current = line.get_table(attr=True)
    for field in ('s', 'length', 'angle', 'k0l', 'k0sl', 'k1l', 'k1sl',
                  'k2l', 'k2sl', 'k3l', 'k3sl', 'voltage', 'frequency'):
        np.testing.assert_array_equal(current[field], reference[field], err_msg=field)
    np.testing.assert_array_equal(line.get(list(variables.name)), variables.value)
    circuits = line.metadata['correction_knobs']
    trim_names = circuits['orbit']['x']['knobs'] + circuits['orbit']['y']['knobs']
    for task in ('optics', 'coupling', 'tunes', 'chromaticity', 'second_order_chrom'):
        trim_names += circuits[task]['knobs']
    np.testing.assert_array_equal(line.get(trim_names), np.zeros(len(trim_names)))
    switches = ['on_nonlinear', 'on_orbit_corr', 'on_optics_corr', 'on_coupling_corr',
                'on_tune_corr', 'on_chromaticity_corr', 'on_arc_octupole_corr']
    np.testing.assert_array_equal(line.get(switches), np.ones(len(switches)))
    assert circuits['added_correctors'] == []
    assert circuits['tunes']['type'] == circuits['chromaticity']['type'] == 'additive'

    # The independent correction fields remain active at zero nonlinear ramp.
    line['dk1sl_coupling_sf1a.0'] = 3e-4
    line['dko_arc_f'] = .02
    line['on_nonlinear'] = 0.
    assert line['sf1a.0'].k2 == 0.
    assert line['sf1a.0'].ksl[1] == pytest.approx(3e-4)
    assert line['qf2a.0'].knl[3] == pytest.approx(.02)
    line['on_nonlinear'] = 1.
    line['kqf2_tune_corr'] = .001
    line['ksf1_chromaticity_corr'] = .002
    line['orbit_corr_hcor_qf2a.0_x'] = 4e-6
    output = tmp_path / 'constructor_controls.json'
    line.to_json(output)
    loaded = xt.load(output, with_progress=False)
    assert loaded.metadata == line.metadata
    assert loaded['qf2a.0'].k1 == pytest.approx(.201)
    assert loaded['sf1a.0'].k2 == pytest.approx(.302)
    loaded['kqf2_tune_corr'] = .003
    loaded['base_kick'] = 5e-6
    assert loaded['qf2a.0'].k1 == pytest.approx(.203)
    assert -loaded['hcor_qf2a.0'].knl[0] == pytest.approx(9e-6)

    # BPM variables remain live error expressions after native reload.
    loaded['on_error_bpm'] = 1.
    assert error_installation.get_bpm_alignment(loaded) == error_recipe.get_bpm_alignment(loaded)
    assert any(value != 0. for alignment in error_installation.get_bpm_alignment(loaded).values()
               for value in alignment.values())
    loaded['on_error_bpm'] = 0.
    assert all(value == 0. for alignment in error_installation.get_bpm_alignment(loaded).values()
               for value in alignment.values())


@pytest.mark.parametrize('start', ['sf1a.0', 'bpm_qd1a.0'])
def test_preparation_of_a_cycled_ring_preserves_each_magnets_errors_and_knobs(model_input, start):
    original = run_preparation_cells(LOCAL_MODEL=str(model_input))
    env = xt.load(model_input, with_progress=False)
    env['fccee_p_ring'].cycle(start)
    path = model_input.with_name('cycled.json')
    env.to_json(path)
    cycled = run_preparation_cells(LOCAL_MODEL=str(path))

    assert cycled['line'].element_names[0] == start
    for key in ('magnets_by_family', 'magnet_bore_mapping', 'sampled_errors', 'sextupole_trim_summary'):
        assert cycled[key] == original[key]
    for group in ('optics', 'coupling', 'tunes', 'chromaticity', 'second_order_chrom'):
        original_names = original['line'].metadata['correction_knobs'][group]['knobs']
        cycled_names = cycled['line'].metadata['correction_knobs'][group]['knobs']
        assert set(cycled_names) == set(original_names)
    for plane in ('x', 'y'):
        original_orbit = original['line'].metadata['correction_knobs']['orbit'][plane]['knobs']
        cycled_orbit = cycled['line'].metadata['correction_knobs']['orbit'][plane]['knobs']
        assert set(cycled_orbit) == set(original_orbit)

    for line in (original['line'], cycled['line']):
        for switch in STATIC_ERROR_FAMILY_SWITCHES:
            line[switch] = 1.
        line['kqf2_tune_corr'] = 1e-4
        line['dk1sl_coupling_sf1a.0'] = 2e-4
    before = original['line'].get_table(attr=True)
    after = cycled['line'].get_table(attr=True).rows[list(before.name)]
    for key in ('k0l', 'k1l', 'k1sl', 'k2l', 'k3sl', 'shift_x', 'shift_y', 'rot_s_rad'):
        np.testing.assert_array_equal(after[key], before[key])

    rule = dict(elements='Sextupole', error_type='b3', random_sigma=.01)
    expected_fields = error_installation.sample_field_errors(original['line'], [rule])
    assert error_installation.sample_field_errors(cycled['line'], [rule]) == expected_fields


def test_constructor_keeps_an_unclassified_zero_multipole_without_extra_files(model_input):
    line = xt.load(model_input, with_progress=False)['fccee_p_ring']
    line.env.new('idle', xt.Multipole, knl=[0.])
    prepared_input = line.env.new_line(components=list(line.element_names) + ['idle'])
    prepared_input.particle_ref = line.particle_ref.copy()
    path = model_input.parent / 'with_zero_multipole.json'
    prepared_input.to_json(path)
    namespace = run_preparation_cells(LOCAL_MODEL=str(path))
    assert namespace['magnets_by_family'][None] == [dict(circuit=None, region=None,
                                                     category=None, elements=['idle'])]
    assert 'idle' not in namespace['sampled_errors']['magnets']
    assert 'magnet_definitions' not in namespace['line'].metadata


@pytest.mark.parametrize('tune_gate', ['on_tune_corr', 'study_tune_gate'])
def test_repeating_knob_and_coil_cells_preserves_the_ramp_and_installed_trims(model_input, tmp_path, tune_gate):
    knob_file = model_input.parent.parent / 'knobs/fccee_z_knobs.yaml'
    recipe = read_yaml(knob_file)
    recipe['TUNE']['switch'] = tune_gate
    write_yaml(knob_file, recipe)
    namespace = run_preparation_cells(LOCAL_MODEL=str(model_input))
    line = namespace['line']
    line['ksf1_chromaticity_corr'] = .002
    line['kqf2_tune_corr'] = .001
    line[tune_gate] = .5
    line['dk1sl_coupling_sf1a.0'] = 3e-4
    line['on_nonlinear'] = .5
    line['on_error_field'] = .7
    line['dko_arc_f'] = .02
    saved = tmp_path / 'prepared.json'
    line.to_json(saved)
    line = namespace['line'] = xt.load(saved, with_progress=False)
    expected_k2 = .5 * (.3 + .002)
    assert line['sf1a.0'].k2 == pytest.approx(expected_k2)
    assert line['qf2a.0'].k1 == pytest.approx(.2005)
    before = deepcopy(line.to_dict())

    run_cells(namespace, 8, 10, 11)

    assert line[tune_gate] == .5
    assert line['on_nonlinear'] == .5
    assert line['sf1a.0'].k2 == pytest.approx(expected_k2)
    np.testing.assert_equal(line.to_dict(), before)


def test_switchless_correction_recipe_reloads_and_restores_the_matched_reference(model_input, tmp_path, monkeypatch):
    from optics_tuning.workflows.correction_workflow import ideal_knob_settings, prepare_reference

    ns = run_loading_cells(LOCAL_MODEL=str(model_input))
    line = ns['line']
    for name, prototype in [('hcor_q', 'corrector_h'), ('vcor_q', 'corrector_v')]:
        line.env.new(prototype, xt.Multipole, knl=[0.], ksl=[0.])
        line.env.new(name, prototype)
        line.insert(name, at=0.)
    run_cells(ns, 4, 'local circuits', 6, 9)
    recipe = read_yaml(ns['knobs_path'])
    for definition in recipe.values():
        if 'switch' in definition:
            del definition['switch']
    write_yaml(ns['knobs_path'], recipe)
    run_knob_cell(ns, tune_type='scale')
    run_cells(ns, 10, 11)

    line['kqf2_tune_corr'], line['ksf1_chromaticity_corr'] = 1.05, .03
    knobs.record_matched_settings(line)
    study_values = {'orbit_corr_hcor_q_x': 2e-5, 'orbit_corr_vcor_q_y': -4e-5,
                    'dko_arc_f': .004, 'dk1_corr_optics_qf2a.0': .002, 'dk1sl_coupling_sf1a.0': 1e-5}
    line.set(study_values)
    current = next(r['current_A'] for r in ns['sextupole_trim_summary'] if r['element_name'] == 'sf1a.0')
    assert line[current] > 0.
    assert line['qf2a.0'].k1 == pytest.approx(.2 * 1.05 + .002)
    assert line['sf1a.0'].k2 == pytest.approx(.3 + .03)
    assert line['qf2a.0'].knl[3] == pytest.approx(.004)
    assert line['sf1a.0'].ksl[1] == pytest.approx(1e-5)
    assert line['hcor_q'].knl[0] == -2e-5
    assert line['vcor_q'].ksl[0] == -4e-5

    saved = tmp_path / 'switchless_prepared.json'
    line.to_json(saved)
    line = ns['line'] = xt.load(saved, with_progress=False)
    before = deepcopy(line.to_dict())
    run_knob_cell(ns, tune_type='scale')
    run_cells(ns, 10, 11)
    np.testing.assert_equal(line.to_dict(), before)

    def check_reference_fields():
        assert line['qf2a.0'].k1 == pytest.approx(.2 * 1.05)
        assert line['sf1a.0'].k2 == pytest.approx(.3 + .03)
        assert line['qf2a.0'].knl[3] == line['sf1a.0'].ksl[1] == 0.
        assert line['hcor_q'].knl[0] == line['vcor_q'].ksl[0] == line[current] == 0.

    # Analysis and the correction workflow each start from the same matched machine.
    study_values.update(kqf2_tune_corr=.95, ksf1_chromaticity_corr=-.04)
    line.set(study_values)
    line.set(ideal_knob_settings(line))
    check_reference_fields()
    line.set(study_values)
    monkeypatch.setattr(line, 'twiss', lambda **kwargs: None)
    prepare_reference(line)
    check_reference_fields()
