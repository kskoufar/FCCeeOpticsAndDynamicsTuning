"""Exercise the numbered constructor cells and check the line they prepare."""

import io
import json
import subprocess
import sys
import warnings
from copy import deepcopy
from pathlib import Path
from shutil import copyfile
from urllib.error import HTTPError

import numpy as np
import pytest
import xtrack as xt

from shared import paths
from lattice_preparation import knobs, lattice_io
from shared.paths import read_yaml, write_yaml
from lattice_preparation.errors import error_family_switches, static_error_family_switches
from lattice_preparation import errors as error_installation
from lattice_preparation.circuits_and_families import build_sections
from optics_tuning import error_recipe
from constructor_cells import (
    script, cell_source, run_cells, run_loading_cells, run_preparation_cells)


def run_knob_cell(namespace, *, tune_type='additive', chromaticity_type='additive'):
    """Run cell 8 with the selected tune and chromaticity modes."""
    namespace.update(tune_type=tune_type, chromaticity_type=chromaticity_type)
    run_cells(namespace, 8)


# Load the line and locate its model inputs

def test_constructor_cells_are_numbered_in_execution_order():
    headings = [line for line in script.read_text().splitlines() if line.startswith('# %%')]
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
from shared import lattice_tools, paths
assert paths.model_definitions_root == project_root / 'model_definitions'
assert not (script.parent / 'shared').is_symlink()
assert Path(lattice_tools.__file__) == project_root / 'shared' / 'lattice_tools.py'
assert namespace['lattice_tools'] is lattice_tools
for name, module in [('circuits', 'circuits_and_families'), ('machine', 'machine_parameters'),
                     ('beam_beam', 'beam_beam'), ('errors', 'errors'), ('knobs', 'knobs'),
                     ('lattice_io', 'lattice_io')]:
    assert namespace[name] is sys.modules['lattice_preparation.' + module]
    assert module not in sys.modules
assert sys.path.count(str(project_root)) == 1
assert [entry for entry in sys.path if entry != str(project_root)] == previous_path
assert Path.cwd() == working_directory
first_run_path = sys.path.copy()
exec(cell, namespace)
assert sys.path == first_run_path
assert Path.cwd() == working_directory
'''
    result = subprocess.run(
        [sys.executable, '-B', '-E', '-c', program, str(script)],
        input=cell_source(1), cwd=script.parent, capture_output=True, text=True, timeout=30)
    assert result.returncode == 0, result.stderr


@pytest.mark.parametrize('as_line', [False, True], ids=['environment', 'line'])
def test_modified_local_model_loads_offline_and_survives_reload(
        model_input, tmp_path, monkeypatch, as_line):
    env = xt.load(model_input, with_progress=False)
    env['kqf2'] = .23
    local_path = tmp_path / 'my_model.json'
    (env['z_p'] if as_line else env).to_json(local_path)
    monkeypatch.setattr(lattice_io, 'urlopen', lambda *a, **k: pytest.fail('Local mode tried to download'))
    namespace = run_loading_cells(local_model=str(local_path))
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
        run_loading_cells(local_model=str(path))
    assert not path.exists()


def test_local_environment_uses_its_only_line(model_input, tmp_path):
    data = json.loads(model_input.read_text())
    data['lines']['private_ring'] = data['lines'].pop('z_p')
    path = tmp_path / 'private_model.json'
    path.write_text(json.dumps(data))
    namespace = run_loading_cells(local_model=str(path))
    assert namespace['line'] is namespace['loaded_model'].lines['private_ring']
    assert namespace['line_name'] == 'private_ring'
    # A previous two-beam run can leave these values in the interactive namespace.
    namespace.update(opposing_beam_catalogue={'families': {}}, opposing_beam_bores={'beam_name': 'z_e'})
    run_cells(namespace, 4, 'local circuits')
    assert namespace['opposing_beam_catalogue'] is None
    run_cells(namespace, 6)
    assert namespace['opposing_beam_bores'] is None
    bores = namespace['magnet_bore_mapping']
    assert bores['beam_name'] == 'z_p'
    assert bores['magnets']['qf2a.0'] == dict(region='ARC12', aperture=2)


@pytest.mark.parametrize('source', ['tag', 'checkout', 'local_tag_folder'])
@pytest.mark.parametrize('mode,selection', [('z', 'e'), ('t', 'p'), ('z', 'both')])
def test_combined_model_applies_mode_strengths_and_selects_beam(
        tmp_path, monkeypatch, temp_context_default_func, mode, selection, source):
    env = xt.Environment()
    env['strength'] = 0.
    for species, charge in [('p', 1), ('e', -1)]:
        magnet = f'q.{species}'
        env.new(magnet, xt.Quadrupole, length=1., k1='strength')
        for energy, momentum in [('z', 45.6e9), ('t', 182.5e9)]:
            line = env.new_line(components=[magnet], name=f'{energy}_{species}')
            line.particle_ref = xt.Particles(q0=charge, mass0=xt.ELECTRON_MASS_EV, p0c=momentum)
    model = 'LCC_108.4.0'
    folder = tmp_path / model
    folder.mkdir()
    geometry = folder / 'fccee.json'
    env.to_json(geometry)
    strengths = folder / ('strengths' if source == 'checkout' else mode)
    strengths.mkdir()
    value = {'z': .2, 't': .4}[mode]
    (strengths / f'optics_{mode}.json').write_text(json.dumps({'strength': value}))
    monkeypatch.setattr(paths, 'model_definitions_root', tmp_path)
    monkeypatch.setattr(lattice_io, 'urlopen', lambda *a, **k: pytest.fail('Model is available on disk'))

    settings = dict(model=model, mode=mode, beam_selection=selection)
    ns = run_loading_cells(**settings, local_model=None if source == 'tag' else folder)
    beam = 'p' if selection == 'both' else selection
    line = ns['line']
    assert ns['line_name'] == f'{mode}_{beam}'
    assert ns['strengths_path'] == strengths / f'optics_{mode}.json'
    assert list(line.element_names) == [f'q.{beam}']
    assert line[f'q.{beam}'].k1 == value
    opposing_beam_line = ns['opposing_beam_line']
    other = {'p': 'e', 'e': 'p'}[beam]
    assert (ns['beam'], ns['opposing_beam']) == (beam, other)
    assert ns['opposing_beam_line_name'] == f'{mode}_{other}'
    assert opposing_beam_line.env is not line.env
    assert opposing_beam_line.particle_ref.q0 == -line.particle_ref.q0

    # Opening the saved JSON keeps the edited quadrupole strength even beside the official optics.
    line['strength'] = .7
    assert opposing_beam_line['strength'] == value
    saved = line.env if mode == 'z' else line
    saved.to_json(geometry)
    ns = run_loading_cells(**settings, local_model=geometry)
    assert ns['strengths_path'] is None
    assert ns['line'][f'q.{beam}'].k1 == .7


def test_charge_lookup_cannot_select_a_different_operating_mode(tmp_path, monkeypatch):
    folder = tmp_path / 'LCC_108.4.0'
    (folder / 'z').mkdir(parents=True)
    env = xt.Environment()
    env.new('ip', xt.Marker)
    for beam, charge in [('p', 1), ('e', -1)]:
        line = env.new_line(components=['ip'], name=f't_{beam}')
        line.particle_ref = xt.Particles(q0=charge, mass0=xt.ELECTRON_MASS_EV, p0c=182.5e9)
    path = folder / 'fccee.json'
    env.to_json(path)
    (folder / 'z/optics_z.json').write_text('{}')
    monkeypatch.setattr(paths, 'model_definitions_root', tmp_path)
    for local_model in (None, folder, path):
        with pytest.raises(KeyError, match='z line for beam p'):
            run_loading_cells(model=folder.name, mode='z', beam_selection='both', local_model=local_model)


@pytest.mark.parametrize('beam,other,charge', [('p', 'e', 1), ('e', 'p', -1)])
def test_standalone_local_lattice_with_optional_other_line(tmp_path, monkeypatch, beam, other, charge):
    files = {}
    for species, q0 in [('p', 1), ('e', -1)]:
        ring = xt.Line(elements={'ip': xt.Marker()})
        ring.particle_ref = xt.Particles(q0=q0, mass0=xt.ELECTRON_MASS_EV, p0c=45.6e9)
        files[species] = tmp_path / f'{species}.json'
        ring.to_json(files[species])
    monkeypatch.setattr(lattice_io, 'urlopen', lambda *a, **k: pytest.fail('Local mode tried to download'))
    settings = dict(model='LCC_108.4.0', beam_selection=beam)
    single = {beam: files[beam]}
    ns = run_loading_cells(**settings, local_model=single)
    assert ns['line'].particle_ref.q0 == charge
    assert ns['opposing_beam_line'] is None
    ns = run_loading_cells(**settings, local_model=files)
    assert ns['model_path'] == files[beam]
    assert ns['opposing_beam_input_files'] == (files[other], None)
    assert ns['line'].particle_ref.q0 == charge
    assert ns['opposing_beam_line'].particle_ref.q0 == -charge
    assert ns['opposing_beam_line'].env is not ns['line'].env
    for incomplete in ({other: files[other]}, {beam: None}, {beam: ''}):
        with pytest.raises(ValueError, match='selected beam'):
            run_loading_cells(**settings, local_model=incomplete)
    with pytest.raises(ValueError, match='reference charge'):
        run_loading_cells(**settings, local_model={beam: files[beam], other: files[beam]})
    ns = run_loading_cells(**settings, local_model={beam: files[beam], other: tmp_path/'missing.json'},
                           beam_beam_settings=dict(collisions=False))
    assert ns['opposing_beam_line'] is None and ns['opposing_beam_input_files'] is None


@pytest.mark.parametrize('collisions', [False, True])
def test_both_requires_two_real_lines(tmp_path, collisions):
    files = {}
    for species, charge in [('p', 1), ('e', -1)]:
        line = xt.Line(elements={'ip': xt.Marker()})
        line.particle_ref = xt.Particles(q0=charge, mass0=xt.ELECTRON_MASS_EV, p0c=45.6e9)
        files[species] = tmp_path / f'{species}.json'
        line.to_json(files[species])
    settings = dict(model='LCC_108.4.0', beam_selection='both', beam_beam_settings=dict(collisions=collisions))
    ns = run_loading_cells(**settings, local_model=files)
    assert ns['line_name'] == 'z_p' and ns['opposing_beam_line_name'] == 'z_e'
    assert ns['line'].env is not ns['opposing_beam_line'].env
    with pytest.raises(ValueError, match='needs both'):
        run_loading_cells(**settings, local_model={'p': files['p']})


@pytest.mark.parametrize('layout', ['history', 'both', 'top_level'])
def test_saved_static_realization_is_reused_and_a_new_seed_can_be_added(model_input, tmp_path, layout):
    ns = run_preparation_cells(local_model=model_input)
    metadata = ns['line'].metadata['tuning_errors']
    first, = metadata['installations']
    assert not metadata.keys() & first.keys()
    assert not metadata.keys() & {'knobs', 'counts', 'girders'}
    if layout in ('both', 'top_level'):
        metadata.update(first)
        metadata['knobs'] = ns['errors'].error_knob_names(ns['line'])
        metadata['counts'] = {'old_category': 99}
        metadata['girders'] = {}
    if layout == 'top_level':
        del metadata['installations']
    path = tmp_path / 'already_prepared.json'
    ns['line'].to_json(path)
    ns = run_preparation_cells(local_model=path)
    metadata = ns['line'].metadata['tuning_errors']
    assert ns['sampled_errors'] is None
    assert metadata['installations'] == [first]
    assert not metadata.keys() & {'knobs', 'counts', 'girders'}
    assert not metadata.keys() & first.keys()
    ns['error_seed'] += 1
    run_cells(ns, 9)
    expected = [first, dict(first, seed=ns['error_seed'])]
    assert metadata['installations'] == expected
    assert not metadata.keys() & {'knobs', 'counts', 'girders'}
    ns['error_seed'] = first['seed']
    run_cells(ns, 9)
    assert ns['sampled_errors'] is None and metadata['installations'] == expected


def test_local_environment_does_not_guess_between_unmatched_lines(model_input, tmp_path):
    data = json.loads(model_input.read_text())
    line_data = data['lines'].pop('z_p')
    data['lines'] = dict(ring_a=line_data, ring_b=line_data)
    path = tmp_path / 'two_rings.json'
    path.write_text(json.dumps(data))
    with pytest.raises(KeyError):
        run_loading_cells(local_model=str(path))


def test_local_model_needs_no_definitions_directory(model_input, tmp_path, monkeypatch):
    monkeypatch.setattr(paths, 'model_definitions_root', tmp_path / 'absent')
    monkeypatch.setattr(lattice_io, 'urlopen', lambda *a, **k: pytest.fail('Local mode tried to download'))
    namespace = run_loading_cells(local_model=str(model_input))
    assert namespace['model_path'] == model_input.resolve()
    assert namespace['line']['qf2a.0'].k1 == .2
    assert not (tmp_path / 'absent').exists()


def test_constructor_downloads_missing_tagged_lattice_and_reuses_it(model_input, tmp_path, monkeypatch):
    calls = []
    def fetch(url, timeout):
        calls.append(url)
        if 'strengths%2Foptics_z.json' in url:
            return io.BytesIO(b'{}')
        return io.BytesIO(model_input.read_bytes())

    monkeypatch.setattr(lattice_io, 'urlopen', fetch)
    namespace = run_loading_cells(model='test-tag')
    run_cells(namespace, 3)
    assert len(calls) == 2 and all('ref=test-tag' in url for url in calls)
    assert namespace['model_path'].read_bytes() == model_input.read_bytes()

    # Starting at read_yaml reports a missing local file without contacting the catalogue.
    namespace['circuits_path'] = tmp_path / 'missing_circuits.yaml'
    with pytest.raises(FileNotFoundError, match='missing_circuits.yaml'):
        run_cells(namespace, 'local circuits')


def test_loading_preserves_original_fields_and_variables(model_input):
    original = xt.load(model_input, with_progress=False)['z_p']
    reference = original.get_table(attr=True)
    variables = original.vars.get_table()
    line = run_loading_cells(local_model=model_input)['line']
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


def test_local_definitions_belong_to_selected_model(model_input):
    namespace = run_preparation_cells(local_model=str(model_input))
    folder = model_input.parent.parent
    assert namespace['model_definitions_dir'] == folder
    assert namespace['errors_path'] == folder / 'errors/fccee_z_errors.yaml'
    assert 'on_error_survey' not in namespace['line'].vars
    assert namespace['knobs_path'] == folder / 'knobs/fccee_z_knobs.yaml'
    assert all(namespace['line'][name] == 0. for name in static_error_family_switches)


def test_single_positron_line_cannot_use_electron_circuits(model_input, tmp_path):
    standalone = tmp_path / 'positron.json'
    xt.load(model_input)['z_p'].to_json(standalone)
    with pytest.raises(ValueError, match='reference charge'):
        run_loading_cells(local_model=standalone, beam_selection='e')


def test_constructor_uses_selected_mode_for_local_definition_files(model_input):
    # Supply the other mode's circuits and check its two recipe paths offline.
    folder = model_input.parent.parent.parent / 'w' / 'circuits'
    folder.mkdir(parents=True)
    copyfile(model_input.parent.parent / 'circuits/fccee_z_circuits_beam_1.yaml',
             folder / 'fccee_w_circuits_beam_1.yaml')
    standalone = model_input.with_name('local.json')
    xt.load(model_input)['z_p'].to_json(standalone)
    ns = run_loading_cells(local_model=standalone, mode='w')
    run_cells(ns, 4, 'local circuits', 6)
    for cell, kind in [(8, 'knobs'), (9, 'errors')]:
        with pytest.raises(FileNotFoundError) as failure:
            run_cells(ns, cell)
        assert Path(failure.value.filename) == folder.parent / kind / f'fccee_w_{kind}.yaml'


# Read circuits, identify magnet bores and group the magnets

def test_constructor_can_download_circuits_each_time_or_read_local_yaml(model_input, monkeypatch):
    from io import BytesIO
    from openpyxl import Workbook
    from lattice_preparation import circuits_and_families as circuits_preparation

    folder = model_input.parent.parent / 'circuits'
    path = folder / 'fccee_z_circuits_beam_1.yaml'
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
    namespace = run_loading_cells(local_model=str(model_input))
    run_cells(namespace, 4, 'local circuits')
    assert downloads == []
    assert namespace['catalogue'] == original
    run_cells(namespace, 5, 5)
    assert len(downloads) == 2
    assert namespace['circuits_path'] == path
    assert namespace['catalogue']['families'] == original['families']
    assert namespace['catalogue'] == read_yaml(path)


def test_installation_reports_are_available_on_request(model_input, capsys):
    ns = run_loading_cells(local_model=model_input)
    assert ns['tune_type'] == ns['chromaticity_type'] == 'additive'
    run_cells(ns, 4, 'local circuits', 6, 8, 9, 10)
    output = capsys.readouterr().out
    assert 'H/V correctors:' not in output
    assert 'Error prescription' not in output
    assert 'skew_trim_coil_induced_errors.' not in output

    error_installation.print_error_selection_counts(ns['sampled_errors']['selection_counts'])
    error_installation.print_trim_selection_counts(ns['error_definitions'], ns['sextupole_trim_summary'])
    output = capsys.readouterr().out
    assert 'Error prescription' in output
    assert 'skew_trim_coil_induced_errors.sf' in output


def test_constructor_builds_both_beam_tables_only_when_requested(model_input, capsys):
    path = model_input.parent.parent / 'circuits/fccee_z_magnet_bores.yaml'
    original = path.read_bytes()
    namespace = run_loading_cells(local_model=str(model_input))
    run_cells(namespace, 4, 'local circuits')
    assert namespace['magnet_bore_definitions'] == read_yaml(path)
    assert 'magnet_bore_mapping' not in namespace
    run_cells(namespace, 6)
    assert namespace['magnet_bore_mapping']['magnets']['qf2a.0'] == dict(region='ARC12', aperture=2)
    assert 'error_definitions' not in namespace
    run_cells(namespace, 8, 9, 10)
    assert 'magnet_bore_mapping' not in namespace['sampled_errors']
    assert 'magnet_bores' not in namespace
    assert 'error_sign_mapping' not in namespace
    assert 'Beam: z_' not in capsys.readouterr().out
    definitions = namespace['magnet_bore_definitions']
    bores = definitions['beam_apertures']
    mapping = error_installation.build_error_sign_mapping(bores, definitions['beam_directions'])
    error_installation.print_error_sign_mapping(mapping, bores, arcs=definitions['arcs'], status=definitions['status'])
    assert set(mapping) == {'z_p', 'z_e'}
    assert len(mapping['z_p']) == 24
    assert len(mapping['z_e']) == 24
    assert mapping['z_p']['ARC12']['dipole']['b2']['systematic_factor'] == 1
    assert mapping['z_p']['ARC23']['dipole']['b2']['systematic_factor'] == -1
    assert mapping['z_e']['ARC12']['dipole']['b2']['systematic_factor'] == 1
    assert mapping['z_e']['ARC23']['dipole']['b2']['systematic_factor'] == -1
    assert mapping['z_p']['DS1R'] == mapping['z_p']['ARC12']
    assert mapping['z_p']['DS2L'] == mapping['z_p']['ARC12']
    assert namespace['magnet_bores_path'] == path
    assert 'error_sign_mapping' not in namespace['line'].metadata
    assert all(namespace['line'][name] == 0. for name in static_error_family_switches)
    assert set(namespace['line'].env.lines) == {'z_p'}
    assert path.read_bytes() == original
    output = capsys.readouterr().out
    assert 'Beam: z_p' in output
    assert 'Beam: z_e' in output
    assert definitions['status'] in output


def test_constructor_requires_frozen_assignments_without_regenerating_them(model_input):
    path = model_input.parent.parent / 'circuits/fccee_z_magnet_bores.yaml'
    path.unlink()
    namespace = run_loading_cells(local_model=str(model_input))
    run_cells(namespace, 4, 'local circuits', 6)
    assert namespace['magnet_bore_mapping'] is None
    with pytest.raises(ValueError, match='aperture_2_clockwise requires magnet_bore_mapping'):
        run_cells(namespace, 9)
    assert not path.exists()


def test_constructor_generates_sections_from_the_requested_local_model(model_input, tmp_path):
    line = xt.load(model_input, with_progress=False)['z_p']
    line.env.new('ipb', xt.Marker)
    names = list(line.element_names)
    names.insert(names.index('straight_ipb'), 'ipb')
    custom = line.env.new_line(components=names)
    custom.particle_ref = line.particle_ref
    local_path = tmp_path / 'custom_model.json'
    custom.to_json(local_path)
    original = local_path.read_bytes()

    namespace = run_preparation_cells(local_model=str(local_path))

    assert namespace['sections']['collision_points'] == ['ipb']
    assert namespace['sections'] == build_sections(namespace['line'])
    assert not (model_input.parent / 'custom_model_sections.yaml').exists()
    assert local_path.read_bytes() == original


def test_mapping_keeps_source_region_without_parsing_circuit_names(model_input):
    path = model_input.parent.parent / 'circuits' / 'fccee_z_circuits_beam_1.yaml'
    catalogue = read_yaml(path)
    catalogue['circuits'] = {'PS_section2_quad': ['qf2a.0']}
    catalogue['regions']['ARC12'].remove('qf2a.0')
    catalogue['regions']['DS1R'] = ['qf2a.0']
    catalogue.pop('location_pattern')
    write_yaml(path, catalogue)
    namespace = run_preparation_cells(local_model=str(model_input))
    mapping = namespace['magnets_by_family']
    assert mapping['QF2A'][0]['region'] == 'DS1R'
    assert mapping['QF2A'][0]['circuit'] == 'PS_section2_quad'
    assert 'location' not in mapping['QF2A'][0]


# Install ring and IP correction knobs

def test_knob_cell_alone_provides_an_ideal_coupling_trim(model_input):
    namespace = run_loading_cells(local_model=str(model_input))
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


def test_constructor_knob_cell_matches_the_full_recipe(model_input):
    namespace = run_loading_cells(local_model=str(model_input))
    other = run_loading_cells(local_model=str(model_input))['line']
    run_cells(namespace, 4)
    recipe = read_yaml(namespace['knobs_path'])
    recipe['custom'] = dict(knobs=[
        dict(knob_name='sf_offset', targets=[dict(variables=['ksf1', 'ksf2'])]),
        dict(knob_name='local_qf_trim', targets=[dict(elements='qf2a.0')])])
    write_yaml(namespace['knobs_path'], recipe)
    installed = knobs.install_knobs(other, recipe, chromaticity_type='scale')
    run_knob_cell(namespace, chromaticity_type='scale')
    assert installed['tune'] == namespace['tune_knobs']
    assert installed['chromaticity'] == namespace['chromaticity_knobs']
    line = namespace['line']
    assert set(line.metadata['correction_knobs']['custom']) == {'sf_offset', 'local_qf_trim'}
    np.testing.assert_equal(other.to_dict(), line.to_dict())
    line['sf_offset'], line['local_qf_trim'] = .025, .01
    line['ksf1_chromaticity_corr'], line['kqf2_tune_corr'] = 1.02, .03
    run_knob_cell(namespace, chromaticity_type='scale')
    assert line['sf1a.0'].k2 == pytest.approx(.3 * 1.02 + .025)
    assert line['qf2a.0'].k1 == pytest.approx(.2 + .03 + .01)


@pytest.mark.parametrize('tune_type,chroma_type,existing_scale', [
    ('scale', 'additive', False), ('additive', 'scale', False), ('scale', 'scale', True)])
def test_knob_cell_family_modes_and_matching_survive_a_rerun(model_input, tune_type, chroma_type, existing_scale):
    namespace = run_loading_cells(local_model=str(model_input))
    run_cells(namespace, 4)
    line = namespace['line']
    if existing_scale:
        knobs.install_tune_knobs(line, families=['kqf2'], type='scale')
        line['kqf2_tune_corr'] = 1.01
    run_knob_cell(namespace, tune_type=tune_type, chromaticity_type=chroma_type)
    assert line.metadata['correction_knobs']['tunes']['operation'] == tune_type
    assert line.metadata['correction_knobs']['chromaticity']['operation'] == chroma_type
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


def test_disable_correction_knobs_uses_installed_gates_and_neutral_scales(model_input):
    ns = run_loading_cells(local_model=str(model_input))
    run_cells(ns, 4)
    line = ns['line']
    knobs.disable_correction_knobs(line)
    assert 'correction_knobs' not in line.metadata
    recipe = read_yaml(ns['knobs_path'])
    recipe['tune']['switch'] = 'family_gate'
    recipe['chromaticity']['switch'] = 'family_gate'
    del recipe['optics']['switch']
    write_yaml(ns['knobs_path'], recipe)
    run_knob_cell(ns, tune_type='scale')
    knobs.install_knob(line, dict(knob_name='my_scale', targets=[dict(variables='ksf1')]), type='scale')
    line['kqf2_tune_corr'], line['family_gate'] = 1.1, .5
    line['ksf1_chromaticity_corr'], line['my_scale'] = .02, 1.2
    line['dk1_corr_optics_qf2a.0'] = .005
    line['dk1sl_coupling_sf1a.0'] = .001
    line['on_error_field'] = 1.

    knobs.disable_correction_knobs(line)

    assert line['kqf2_tune_corr'] == line['family_gate'] == line['my_scale'] == 1.
    assert line['ksf1_chromaticity_corr'] == line['dk1_corr_optics_qf2a.0'] == 0.
    assert line['qf2a.0'].k1 == pytest.approx(.2)
    assert line['sf1a.0'].k2 == pytest.approx(.3)
    assert line['on_coupling_corr'] == line['sf1a.0'].ksl[1] == 0.
    assert line['dk1sl_coupling_sf1a.0'] == .001
    assert line['on_error_field'] == 1.


def test_batch_rejects_retired_family_lists_and_constructor_skips_missing_sections(model_input):
    namespace = run_loading_cells(local_model=str(model_input))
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
        run_cells(namespace, 8)
    assert namespace['tune_knobs'] == namespace['chromaticity_knobs'] == []
    np.testing.assert_equal(line.to_dict(), before)


def test_constructor_installs_only_sections_in_the_knob_yaml(model_input):
    ns = run_loading_cells(local_model=str(model_input))
    run_cells(ns, 4)
    line = ns['line']
    knobs.install_tune_knobs(line, families=['kqf2'])
    line['kqf2_tune_corr'] = .007
    definitions = read_yaml(ns['knobs_path'])
    selected = {'chromaticity': definitions['chromaticity']}
    write_yaml(ns['knobs_path'], selected)
    with pytest.warns(UserWarning) as skipped:
        run_cells(ns, 8)
    assert {str(w.message) for w in skipped} == {
        f'Skipping missing knob section: {name}' for name in definitions.keys() - selected.keys()}
    assert ns['knob_definitions'] == selected
    assert ns['tune_knobs'] == []
    assert ns['chromaticity_knobs'] == [k['knob_name'] for k in selected['chromaticity']['knobs']]
    assert line['kqf2_tune_corr'] == .007
    assert line['qf2a.0'].k1 == pytest.approx(.207)
    assert {'kqd1_tune_corr', 'on_nonlinear', 'on_coupling_corr'}.isdisjoint(line.vars.keys())
    line['ksf1_chromaticity_corr'] = .01
    assert line['sf1a.0'].k2 == pytest.approx(.31)


def test_one_section_recipe_installs_only_supplied_knobs(model_input):
    ns = run_loading_cells(local_model=str(model_input))
    run_cells(ns, 4)
    line = ns['line']
    full_recipe = read_yaml(ns['knobs_path'])
    recipe = {'tune': full_recipe['tune']}
    with warnings.catch_warnings():
        warnings.simplefilter('error', UserWarning)
        installed = knobs.install_knobs(line, recipe)
    assert installed == {'tune': [k['knob_name'] for k in recipe['tune']['knobs']]}
    line['kqf2_tune_corr'] = .01
    assert line['qf2a.0'].k1 == pytest.approx(.21)
    assert {'on_nonlinear', 'on_coupling_corr', 'on_chromaticity_corr'}.isdisjoint(line.vars.keys())


def test_complete_standard_recipe_runs_without_missing_section_warnings(model_input):
    ns = run_loading_cells(local_model=str(model_input))
    run_cells(ns, 4)
    definitions = read_yaml(ns['knobs_path'])
    assert 'custom' not in definitions
    with warnings.catch_warnings():
        warnings.simplefilter('error', UserWarning)
        run_cells(ns, 8)
        knobs.install_knobs(ns['line'], definitions)


@pytest.mark.parametrize('bad_name,bad_target,batch_error,cell_error', [
    ('on_coupling_corr', 'kqf2', 'names used more than once.*on_coupling_corr', 'on_coupling_corr'),
    ('bad_trim', 'missing_family', 'Unknown lattice variable.*missing_family', 'missing_family')])
def test_cell_keeps_earlier_custom_trim_when_a_later_command_fails(
        model_input, bad_name, bad_target, batch_error, cell_error):
    ns = run_loading_cells(local_model=str(model_input))
    run_cells(ns, 4)
    line = ns['line']
    definitions = read_yaml(ns['knobs_path'])
    definitions['custom'] = dict(knobs=[
        dict(knob_name='qd_offset', targets=[dict(variables='kqd1')]),
        dict(knob_name=bad_name, targets=[dict(variables=bad_target)])])
    before = deepcopy(line.to_dict())
    with pytest.raises(ValueError, match=batch_error):
        knobs.install_knobs(line, definitions)
    np.testing.assert_equal(line.to_dict(), before)

    write_yaml(ns['knobs_path'], definitions)
    with pytest.raises(ValueError, match=cell_error):
        run_cells(ns, 8)
    assert set(line.metadata['correction_knobs']['custom']) == {'qd_offset'}
    line['qd_offset'] = .01
    assert line['sf1a.0'].k2 == pytest.approx(.3)
    assert line['qd1a.0'].k1 == pytest.approx(-.19)


def test_empty_yaml_document_skips_all_knob_sections_without_changing_the_line(model_input):
    ns = run_loading_cells(local_model=str(model_input))
    run_cells(ns, 4)
    ns['knobs_path'].write_text('# No knobs selected for this lattice.\n')
    line = ns['line']
    before = deepcopy(line.to_dict())
    with pytest.warns(UserWarning):
        run_cells(ns, 8)
    assert ns['knob_definitions'] == {}
    assert ns['tune_knobs'] == ns['chromaticity_knobs'] == []
    assert knobs.install_knobs(line, read_yaml(ns['knobs_path'])) == {}
    np.testing.assert_equal(line.to_dict(), before)


def test_yaml_switch_and_knob_names_drive_the_fields_and_reference_reset(model_input, monkeypatch):
    from optics_tuning.workflows.correction_workflow import prepare_reference

    ns = run_loading_cells(local_model=str(model_input))
    run_cells(ns, 4, 'local circuits', 6, 9)
    line = ns['line']
    defs = read_yaml(ns['knobs_path'])
    defs['tune'] = dict(switch='tune_gate', knobs=[dict(knob_name='pair', targets=[dict(variables=['kqf2', 'kqd1'])])])
    defs['coupling']['switch'] = 'skew_gate'
    defs['coupling']['knobs'][0]['knob_name'] = 'skew_<element>'
    write_yaml(ns['knobs_path'], defs)
    run_cells(ns, 8, 10)
    line['skew_sf1a.0'] = .002
    assert line['sf1a.0'].ksl[1] == pytest.approx(.002)
    current = next(row['current_a'] for row in ns['sextupole_trim_summary'] if row['element_name'] == 'sf1a.0')
    assert line[current] != 0.
    line['skew_gate'] = 0.
    assert line[current] == 0.
    assert ns['tune_knobs'] == ['pair']
    line['tune_gate'], line['pair'] = .5, .02
    line['ksf1_chromaticity_corr'] = .03
    knobs.record_matched_settings(line)
    assert line.metadata['correction_knobs']['tunes'] == dict(
        strength_variables=['kqf2', 'kqd1'], knob_names=['pair'],
        knob_by_strength_variable={'kqf2': 'pair', 'kqd1': 'pair'},
        operation='additive', knob_units='m^-2',
        matched_knob_values={'pair': .02}, matched_switch_value=.5)
    line['tune_gate'], line['pair'], line['ksf1_chromaticity_corr'] = 0., 0., 0.
    run_cells(ns, 8, 10)
    monkeypatch.setattr(line, 'twiss', lambda **kwargs: None)
    prepare_reference(line)
    assert line['tune_gate'] == .5
    assert line['qf2a.0'].k1 == pytest.approx(.21)
    assert line['qd1a.0'].k1 == pytest.approx(-.19)
    assert line['sf1a.0'].k2 == pytest.approx(.33)


@pytest.mark.parametrize('installed,requested', [('additive', 'scale'), ('scale', 'additive')])
@pytest.mark.parametrize('section,record,installer', [
    ('tune', 'tunes', knobs.install_tune_knobs),
    ('chromaticity', 'chromaticity', knobs.install_chromaticity_knobs)])
def test_knob_cell_reports_conflict_at_the_requested_installer(model_input, section, record, installer,
                                                           installed, requested):
    ns = run_loading_cells(local_model=str(model_input))
    run_cells(ns, 4)
    line = ns['line']
    definition = read_yaml(ns['knobs_path'])[section]
    first, second = definition['knobs'][:2]
    installer(line, families=[first['targets'][0]['variables']], type=installed)
    line[first['knob_name']] = 1.02 if installed == 'scale' else .02
    before = deepcopy(line.metadata['correction_knobs'][record])

    with pytest.raises(ValueError, match='(?=.*additive)(?=.*scale)'):
        run_knob_cell(ns, **{section + '_type': requested})

    assert line.metadata['correction_knobs'][record] == before
    assert line[first['knob_name']] == (1.02 if installed == 'scale' else .02)
    assert second['knob_name'] not in line.vars
    line['dk1sl_coupling_sf1a.0'] = 3e-4
    assert line['sf1a.0'].ksl[1] == pytest.approx(3e-4)
    run_knob_cell(ns, **{section + '_type': installed})
    assert second['knob_name'] in line.vars
    assert line['sf1a.0'].ksl[1] == pytest.approx(3e-4)


def test_knob_mode_in_yaml_fails_at_its_installer(model_input):
    ns = run_loading_cells(local_model=str(model_input))
    run_cells(ns, 4)
    recipe = read_yaml(ns['knobs_path'])
    recipe['chromaticity']['type'] = 'scale'
    write_yaml(ns['knobs_path'], recipe)
    with pytest.raises(ValueError, match='type.*Python'):
        run_cells(ns, 8)
    line = ns['line']
    line['kqf2_tune_corr'] = .01
    assert line['qf2a.0'].k1 == pytest.approx(.21)
    assert 'ksf1_chromaticity_corr' not in line.vars


def test_batch_rejects_duplicate_name_up_front_and_cell_reports_it_at_tune(model_input):
    namespace = run_loading_cells(local_model=str(model_input))
    run_cells(namespace, 4)
    line = namespace['line']
    definitions = read_yaml(namespace['knobs_path'])
    definitions['second_order_chromaticity']['knobs'][0]['knob_name'] = 'kqf2_tune_corr'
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
    namespace = run_preparation_cells(local_model=str(model_input))
    line = namespace['line'] = xt.load(model_input, with_progress=False)['z_p']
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
    recipe = dict(truncation=3., field_error_defaults=dict(reference_radius=.01),
                  field_errors=[dict(elements=['qf2a.0'], harmonics=dict(b2=dict(systematic=.01)))])
    write_yaml(folder / 'fccee_z_errors.yaml', recipe)
    namespace = run_preparation_cells(local_model=str(model_input))
    assert namespace['magnet_bore_mapping'] is None
    term, = namespace['sampled_errors']['magnets']['qf2a.0']['field_errors']['b2']
    assert term['reference_frame'] == 'line' and term['systematic'] == .01
    assert not namespace['magnet_bores_path'].exists()


def test_invalid_coil_calibration_stops_only_the_coil_cell_and_can_be_corrected(model_input):
    namespace = run_loading_cells(local_model=str(model_input))
    run_cells(namespace, 4, 'local circuits', 6)
    path = namespace['errors_path']
    definitions = read_yaml(path)
    calibration = definitions['skew_trim_coil_induced_errors']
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
    restarted = run_preparation_cells(local_model=str(model_input))
    assert {row['element_name'] for row in restarted['sextupole_trim_summary']} == {
        'sf1a.0', 'sf2a.0', 'sd1a.0', 'sd2a.0'}


@pytest.mark.parametrize('survey_seed', [None, 0])
def test_constructor_keeps_errors_off_during_each_installation(model_input, monkeypatch, survey_seed):
    installers = ['install_magnet_misalignment_errors', 'install_magnet_field_errors',
                  'install_magnetic_centre_errors', 'install_bpm_readout_errors']
    calls = []

    def checked_installer(name, installer):
        def install(line, sampled_errors):
            assert all(line[switch] == 0. for switch in error_family_switches if switch in line.vars)
            calls.append(name)
            installer(line, sampled_errors)
            assert all(line[switch] == 0. for switch in error_family_switches if switch in line.vars)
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
    namespace = run_preparation_cells(local_model=str(model_input), survey_seed=survey_seed)
    assert calls == installers
    assert 'on_error_girder' not in namespace['line'].vars
    assert ('on_error_survey' in namespace['line'].vars) == (survey_seed is not None)
    assert all(namespace['line'][name] == 0. for name in static_error_family_switches)


def test_field_switch_and_octupole_trim_are_independent_in_either_installation_order(model_input):
    knobs_first = run_loading_cells(local_model=str(model_input))
    run_cells(knobs_first, 4, 'local circuits', 6, 8, 9, 10)
    assert 'on_nonlinear' not in knobs_first['line'].vars
    errors_first = run_loading_cells(local_model=str(model_input))
    run_cells(errors_first, 4, 'local circuits', 6, 9, 8, 10)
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
        line['on_error_field'] = 0.
        table = line.get_table(attr=True)
        nominal_sextupole = table['k2l', 'sf1a.0']
        nominal_octupole = table['k3l', 'qf2a.0']
        assert nominal_octupole == pytest.approx(octupole_trim)
        for fraction in (.5, 0., 1.):
            line['on_error_field'] = fraction
            assert dipole.ksl_rel[3] == pytest.approx(fraction * a4)
            assert dipole.ksl_rel[1] == pytest.approx(fraction * a2)
            table = line.get_table(attr=True)
            assert table['k2l', 'sf1a.0'] == pytest.approx(nominal_sextupole + fraction * (sextupole - nominal_sextupole))
            line['dko_arc_f'] = 0.
            assert table['k3l', 'qf2a.0'] - line.get_table(attr=True)['k3l', 'qf2a.0'] == pytest.approx(octupole_trim)
            line['dko_arc_f'] = .02


@pytest.mark.parametrize('as_line', [False, True], ids=['environment', 'line'])
def test_constructor_installs_nominal_controls_and_preserves_expressions(
        model_input, tmp_path, as_line):
    env = xt.load(model_input, with_progress=False)
    original = env['z_p']
    original['base_kick'] = 2e-6
    env.new('corrector_h', xt.Multipole, knl=[0.])
    env.new('hcor_qf2a.0', 'corrector_h')
    original.ref['hcor_qf2a.0'].knl[0] = -original.ref['base_kick']
    original.insert('hcor_qf2a.0', at=0.)
    circuits_path = model_input.parent.parent / 'circuits/fccee_z_circuits_beam_1.yaml'
    catalogue = read_yaml(circuits_path)
    catalogue['regions']['ARC12'].append('hcor_qf2a.0')
    write_yaml(circuits_path, catalogue)
    source = tmp_path / 'constructor_input.json'
    (original if as_line else env).to_json(source)
    reference = original.get_table(attr=True)
    variables = original.vars.get_table()

    namespace = run_preparation_cells(local_model=str(source))
    line = namespace['line']

    assert namespace['loaded_model'] is (line if as_line else line.env)
    first = line.metadata['tuning_errors']['installations'][0]
    assert first['source'] == namespace['errors_path'].name
    assert namespace['model_definitions_dir'] == model_input.parent.parent
    assert namespace['circuits_path'].parent == namespace['model_definitions_dir'] / 'circuits'
    assert namespace['catalogue'] == catalogue
    assert namespace['tune_knobs'] == ['kqf2_tune_corr', 'kqd1_tune_corr']
    assert namespace['error_definitions']['field_error_defaults']['reference_radius'] == .010
    assert first['seed'] == 12345
    assert all(line[name] == 0. for name in static_error_family_switches)
    assert 'on_errors' not in line.vars
    assert list(line.element_names) == list(original.element_names)
    current = line.get_table(attr=True)
    for field in ('s', 'length', 'angle', 'k0l', 'k0sl', 'k1l', 'k1sl',
                  'k2l', 'k2sl', 'k3l', 'k3sl', 'voltage', 'frequency'):
        np.testing.assert_array_equal(current[field], reference[field], err_msg=field)
    np.testing.assert_array_equal(line.get(list(variables.name)), variables.value)
    circuits = line.metadata['correction_knobs']
    trim_names = circuits['orbit']['x']['knobs'] + circuits['orbit']['y']['knobs']
    for task in ('optics', 'coupling', 'second_order_chrom'):
        trim_names += circuits[task]['knobs']
    for task in ('tunes', 'chromaticity'):
        trim_names += circuits[task]['knob_names']
    np.testing.assert_array_equal(line.get(trim_names), np.zeros(len(trim_names)))
    assert 'on_nonlinear' not in line.vars
    switches = ['on_orbit_corr', 'on_optics_corr', 'on_coupling_corr',
                'on_tune_corr', 'on_chromaticity_corr', 'on_arc_octupole_corr']
    np.testing.assert_array_equal(line.get(switches), np.ones(len(switches)))
    assert 'added_correctors' not in circuits
    assert circuits['tunes']['operation'] == circuits['chromaticity']['operation'] == 'additive'

    # Coupling and octupole trims leave the nominal sextupole strength intact.
    line['dk1sl_coupling_sf1a.0'] = 3e-4
    line['dko_arc_f'] = .02
    assert line['sf1a.0'].k2 == pytest.approx(.3)
    assert line['sf1a.0'].ksl[1] == pytest.approx(3e-4)
    assert line['qf2a.0'].knl[3] == pytest.approx(.02)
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
    original = run_preparation_cells(local_model=str(model_input))
    env = xt.load(model_input, with_progress=False)
    env['z_p'].cycle(start)
    path = model_input.with_name('cycled.json')
    env.to_json(path)
    cycled = run_preparation_cells(local_model=str(path))

    assert cycled['line'].element_names[0] == start
    for key in ('magnets_by_family', 'magnet_bore_mapping', 'sampled_errors', 'sextupole_trim_summary'):
        assert cycled[key] == original[key]
    for group in ('optics', 'coupling', 'tunes', 'chromaticity', 'second_order_chrom'):
        key = 'knob_names' if group in ('tunes', 'chromaticity') else 'knobs'
        original_names = original['line'].metadata['correction_knobs'][group][key]
        cycled_names = cycled['line'].metadata['correction_knobs'][group][key]
        assert set(cycled_names) == set(original_names)
    for plane in ('x', 'y'):
        original_orbit = original['line'].metadata['correction_knobs']['orbit'][plane]['knobs']
        cycled_orbit = cycled['line'].metadata['correction_knobs']['orbit'][plane]['knobs']
        assert set(cycled_orbit) == set(original_orbit)

    for line in (original['line'], cycled['line']):
        for switch in static_error_family_switches:
            line[switch] = 1.
        line['kqf2_tune_corr'] = 1e-4
        line['dk1sl_coupling_sf1a.0'] = 2e-4
    before = original['line'].get_table(attr=True)
    after = cycled['line'].get_table(attr=True).rows[list(before.name)]
    for key in ('k0l', 'k1l', 'k1sl', 'k2l', 'k3sl', 'shift_x', 'shift_y', 'rot_s_rad_no_frame'):
        np.testing.assert_array_equal(after[key], before[key])

    rule = dict(elements='Sextupole', error_type='b3', random_sigma=.01)
    expected_fields = error_installation.sample_field_errors(original['line'], [rule])
    assert error_installation.sample_field_errors(cycled['line'], [rule]) == expected_fields


def test_constructor_keeps_an_unclassified_zero_multipole_without_extra_files(model_input):
    line = xt.load(model_input, with_progress=False)['z_p']
    line.env.new('idle', xt.Multipole, knl=[0.])
    prepared_input = line.env.new_line(components=list(line.element_names) + ['idle'])
    prepared_input.particle_ref = line.particle_ref.copy()
    path = model_input.parent / 'with_zero_multipole.json'
    prepared_input.to_json(path)
    namespace = run_preparation_cells(local_model=str(path))
    assert namespace['magnets_by_family']['uncatalogued'] == [dict(circuit=None, region=None,
                                                     category=None, elements=['idle'])]
    assert 'idle' not in namespace['sampled_errors']['magnets']
    assert 'magnet_definitions' not in namespace['line'].metadata


@pytest.mark.parametrize('tune_gate', ['on_tune_corr', 'study_tune_gate'])
def test_repeating_knob_and_coil_cells_preserves_installed_trims(model_input, tmp_path, tune_gate):
    knob_file = model_input.parent.parent / 'knobs/fccee_z_knobs.yaml'
    recipe = read_yaml(knob_file)
    recipe['tune']['switch'] = tune_gate
    write_yaml(knob_file, recipe)
    namespace = run_preparation_cells(local_model=str(model_input))
    line = namespace['line']
    line['ksf1_chromaticity_corr'] = .002
    line['kqf2_tune_corr'] = .001
    line[tune_gate] = .5
    line['dk1sl_coupling_sf1a.0'] = 3e-4
    line['on_error_field'] = .7
    line['dko_arc_f'] = .02
    saved = tmp_path / 'prepared.json'
    line.to_json(saved)
    line = namespace['line'] = xt.load(saved, with_progress=False)
    expected_k2 = .3 + .002
    assert line['sf1a.0'].k2 == pytest.approx(expected_k2)
    assert line['qf2a.0'].k1 == pytest.approx(.2005)
    before = deepcopy(line.to_dict())

    run_cells(namespace, 8, 10)

    assert line[tune_gate] == .5
    assert line['sf1a.0'].k2 == pytest.approx(expected_k2)
    np.testing.assert_equal(line.to_dict(), before)


def test_switchless_correction_recipe_reloads_and_restores_the_matched_reference(model_input, tmp_path, monkeypatch):
    from optics_tuning.workflows.correction_workflow import ideal_knob_settings, prepare_reference

    ns = run_loading_cells(local_model=str(model_input))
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
    assert line.steering_correctors_x == ['hcor_q']
    assert line.steering_correctors_y == ['vcor_q']
    run_cells(ns, 10)

    line['kqf2_tune_corr'], line['ksf1_chromaticity_corr'] = 1.05, .03
    knobs.record_matched_settings(line)
    study_values = {'orbit_corr_hcor_q_x': 2e-5, 'orbit_corr_vcor_q_y': -4e-5,
                    'dko_arc_f': .004, 'dk1_corr_optics_qf2a.0': .002, 'dk1sl_coupling_sf1a.0': 1e-5}
    line.set(study_values)
    current = next(r['current_a'] for r in ns['sextupole_trim_summary'] if r['element_name'] == 'sf1a.0')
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
    run_cells(ns, 10)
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
