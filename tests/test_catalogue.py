"""The checked catalogue keeps source identities and consistent memberships."""

import json
import re
from copy import deepcopy
from hashlib import sha256
from io import BytesIO
from pathlib import Path
from urllib.error import HTTPError
from urllib.parse import parse_qs, urlsplit
from zipfile import BadZipFile

import numpy as np
from openpyxl import Workbook
import pytest
import xtrack as xt

from shared import paths
from lattice_preparation import circuits_and_families as circuits_preparation
from error_records import mapping_for, named_entry, original_error_definitions
from shared.paths import read_yaml, write_yaml


@pytest.fixture
def catalogue():
    path = (Path(__file__).resolve().parents[1] / 'model_definitions'
            / 'LCC_108.4.0' / 'z' / 'circuits' / 'fccee_z_circuits_beam_1.yaml')
    return read_yaml(path)


def test_catalogue_records_the_checked_source_and_names(catalogue):
    assert catalogue['source']['repository'] == paths.circuit_repository
    assert catalogue['source']['file'] == 'LCC_108/FCC_Magnet_Report_z_beam_1.xlsx'
    assert re.fullmatch('[a-f0-9]{64}', catalogue['source']['sha256'])
    assert 'qf2a.0.p' in catalogue['families']['QF2A']
    assert {'qf2a.0.p', 'qf2a.1.p'} <= set(catalogue['circuits']['CIRCUIT_ipa_ipb_l_qf'])
    assert 'qf2a.0.p' in catalogue['regions']['DS1R']
    assert not {'OCT0L', 'OCT0R'} & catalogue['families'].keys()


@pytest.fixture
def circuits_folder(tmp_path, monkeypatch):
    monkeypatch.setattr(paths, 'model_definitions_root', tmp_path)
    folder = tmp_path / 'LCC_999.1.2' / 'w' / 'circuits'
    folder.mkdir(parents=True)
    return folder


@pytest.fixture
def report_bytes():
    records = {
        'Circuits_Dipoles': [('b.0', 'B', 'CIRCUIT_ipa_ipb_l_b', 'ARC12')],
        'Circuits_Quads': [('qf2a.0', 'QF2A', 'CIRCUIT_ipa_ipb_l_qf', 'DS1R')],
        'Circuits_Sexts': [('sf1a.0', 'SF1A', 'CIRCUIT_ipa_ipb_l_sf1a', 'ARC12')],
        'Indiv_Powered': [('q_ind.0', 'Q_IND', None, 'INS1')],
        'Higher_Multipoles': [('oct.0', 'OCT', None, 'INS1')],
    }
    records['Elements_Flat'] = [row for name, rows in records.items()
                                if name != 'Higher_Multipoles' for row in rows]
    workbook = Workbook()
    workbook.remove(workbook.active)
    for name, rows in records.items():
        sheet = workbook.create_sheet(name)
        sheet.append(['Magnet report'])
        sheet.append(['Old Name', 'Family', 'Circuit', 'Region'])
        sheet.append([None, 'Family summary'])
        for row in rows:
            sheet.append(row)
    contents = BytesIO()
    workbook.save(contents)
    workbook.close()
    return contents.getvalue()


def test_failed_conversion_preserves_local_circuits(circuits_folder, monkeypatch, report_bytes):
    path = circuits_folder / 'fccee_w_circuits_beam_1.yaml'
    write_yaml(path, {'families': {'USER_CHOICE': ['local_quad']}})
    original = path.read_bytes()
    workbook = circuits_folder / 'FCC_Magnet_Report_w_beam_1.xlsx'
    workbook.write_bytes(report_bytes)
    monkeypatch.setattr(circuits_preparation, 'urlopen', lambda *a, **kw: BytesIO(b'invalid workbook'))
    with pytest.raises(BadZipFile):
        circuits_preparation.get_circuits('LCC_999.1.2', 'w')
    assert path.read_bytes() == original
    assert workbook.read_bytes() == report_bytes


@pytest.mark.parametrize('cached_report', ['missing', 'matching', 'other_revision'])
def test_missing_circuits_yaml_converts_the_selected_report(
        circuits_folder, monkeypatch, report_bytes, cached_report):
    report_path = circuits_folder / 'FCC_Magnet_Report_w_beam_1.xlsx'
    if cached_report == 'matching':
        report_path.write_bytes(b'previous local copy')
    elif cached_report == 'other_revision':
        (circuits_folder / 'old-commit_FCC_Magnet_Report_w_beam_1.xlsx').write_bytes(b'old report')
    downloads = []

    def download(url, timeout):
        downloads.append((url, timeout))
        return BytesIO(report_bytes)

    monkeypatch.setattr(circuits_preparation, 'urlopen', download)
    path = circuits_folder / 'fccee_w_circuits_beam_1.yaml'
    assert circuits_preparation.get_circuits('LCC_999.1.2', 'w') == path
    data = read_yaml(path)
    assert data['source'] == dict(repository=paths.circuit_repository, ref='main',
                                  file='LCC_999/FCC_Magnet_Report_w_beam_1.xlsx', sha256=sha256(report_bytes).hexdigest())
    assert data['families'] == {'B': ['b.0'], 'QF2A': ['qf2a.0'], 'SF1A': ['sf1a.0'],
                                'Q_IND': ['q_ind.0'], 'OCT': ['oct.0']}
    assert data['circuits']['CIRCUIT_ipa_ipb_l_qf'] == ['qf2a.0']
    assert re.match(data['location_pattern'], 'CIRCUIT_ipa_ipb_l_qf').group(1) == 'ipa_ipb_l'
    assert data['regions'] == {'ARC12': ['b.0', 'sf1a.0'], 'DS1R': ['qf2a.0'],
                               'INS1': ['q_ind.0', 'oct.0']}
    assert data['individually_powered'] == ['q_ind.0']
    assert report_path.read_bytes() == report_bytes
    expected_url = 'https://raw.githubusercontent.com/skostogl/fcc-ee-magnet-catalogue/main/LCC_999/FCC_Magnet_Report_w_beam_1.xlsx'
    assert downloads == [(expected_url, 30)]


def test_catalogue_memberships_reconcile_without_inventing_circuits(catalogue):
    family_members = [name for members in catalogue['families'].values() for name in members]
    region_members = [name for members in catalogue['regions'].values() for name in members]
    circuit_members = [name for members in catalogue['circuits'].values() for name in members]
    individual = set(catalogue['individually_powered'])
    assert len(catalogue['families']) == 345
    assert len(catalogue['circuits']) == 104
    assert len(family_members) == len(set(family_members)) == 12109
    assert len(region_members) == len(set(region_members)) == 12109
    assert set(region_members) == set(family_members)
    assert len(circuit_members) == len(set(circuit_members)) == 10664
    assert len(catalogue['individually_powered']) == len(individual) == 1329
    assert len(catalogue['families']['SSXT']) == 104
    assert set(catalogue['families']['SSXT']) <= individual
    assert set(circuit_members).isdisjoint(individual)
    remaining = set(family_members) - set(circuit_members) - individual
    assert len(remaining) == 116  # Higher multipoles have no supplied circuit assignment.
    assert all(name.startswith(('oc', 'dec')) for name in remaining)


def test_refresh_replaces_the_old_catalogue(circuits_folder, monkeypatch, report_bytes):
    path = circuits_folder / 'fccee_w_circuits_beam_1.yaml'
    pattern = r'^CIRCUIT_(ip[a-z]+_ip[a-z]+)_'
    write_yaml(path, dict(source={'commit': 'old-revision'}, location_pattern=pattern,
                         families={'OLD': ['old']}))
    downloads = []

    def download(url, timeout):
        downloads.append(url)
        return BytesIO(report_bytes)

    monkeypatch.setattr(circuits_preparation, 'urlopen', download)
    circuits_preparation.get_circuits('LCC_999.1.2', 'w')
    data = read_yaml(path)
    assert data['source']['ref'] == 'main'
    assert data['location_pattern'] == pattern
    assert 'QF2A' in data['families'] and 'OLD' not in data['families']
    circuits_preparation.get_circuits('LCC_999.1.2', 'w')
    assert len(downloads) == 2


def test_explicit_model_tag_and_top_mode(monkeypatch, tmp_path, report_bytes):
    monkeypatch.setattr(paths, 'model_definitions_root', tmp_path)
    model = 'dev_999_1_2'
    urls = []

    def download(url, timeout):
        urls.append(url)
        return BytesIO(report_bytes)

    monkeypatch.setattr(circuits_preparation, 'urlopen', download)
    path = circuits_preparation.get_circuits(model, 'tt', ref=model)
    assert path == tmp_path / model / 'tt' / 'circuits' / 'fccee_tt_circuits_beam_1.yaml'
    assert urls == ['https://raw.githubusercontent.com/skostogl/fcc-ee-magnet-catalogue/'
                    'dev_999_1_2/LCC_999/FCC_Magnet_Report_t_beam_1.xlsx']
    assert read_yaml(path)['source']['ref'] == model


@pytest.mark.parametrize('mode', ['z', 't'])
def test_108_caches_a_separate_workbook_and_yaml_for_each_beam(monkeypatch, tmp_path, report_bytes, mode):
    monkeypatch.setattr(paths, 'model_definitions_root', tmp_path)
    downloads = []

    def download(repository, filename, ref):
        downloads.append((filename, ref))
        return report_bytes

    monkeypatch.setattr(circuits_preparation, '_download_workbook', download)
    model = 'LCC_108.4.0'
    folder = tmp_path / model / mode / 'circuits'
    for beam, number in [('p', 1), ('e', 2)]:
        name = f'FCC_Magnet_Report_{mode}_beam_{number}.xlsx'
        path = circuits_preparation.get_circuits(model, mode, beam)
        assert path == circuits_preparation.circuit_catalogue_path(model, mode, beam)
        assert path == folder / f'fccee_{mode}_circuits_beam_{number}.yaml'
        assert downloads[-1] == (f'LCC_108/{name}', 'main')
        assert read_yaml(path)['source']['file'] == f'LCC_108/{name}'
        assert (folder / name).read_bytes() == report_bytes
    assert len(list(folder.glob('*.yaml'))) == len(list(folder.glob('*.xlsx'))) == 2


def test_circuit_lookup_rejects_an_unknown_beam():
    with pytest.raises(ValueError, match="Select beam"):
        circuits_preparation.circuit_catalogue_path('LCC_108.4.0', 'z', 'beam_3')


def test_removed_workbook_is_downloaded_from_its_last_revision(circuits_folder, monkeypatch, report_bytes):
    filename = 'LCC_999/FCC_Magnet_Report_w_beam_1.xlsx'
    revision = 'a' * 40
    raw = 'https://raw.githubusercontent.com/skostogl/fcc-ee-magnet-catalogue'
    history = 'https://api.github.com/repos/skostogl/fcc-ee-magnet-catalogue/commits'

    def download(url, timeout):
        if url == f'{raw}/main/{filename}':
            raise HTTPError(url, 404, 'Not Found', None, None)
        if url.startswith(history + '?'):
            query = parse_qs(urlsplit(url).query)
            assert query['sha'] == ['main'] and query['path'] == [filename]
            return BytesIO(json.dumps([{'parents': [{'sha': revision}]}]).encode())
        assert url == f'{raw}/{revision}/{filename}'
        return BytesIO(report_bytes)

    monkeypatch.setattr(circuits_preparation, 'urlopen', download)
    path = circuits_preparation.get_circuits('LCC_999.1.2', 'w')
    catalogue = read_yaml(path)
    assert catalogue['source'] == dict(repository=paths.circuit_repository, ref=revision,
                                       file=filename, sha256=sha256(report_bytes).hexdigest())
    assert catalogue['families']['QF2A'] == ['qf2a.0']
    assert (circuits_folder / 'FCC_Magnet_Report_w_beam_1.xlsx').read_bytes() == report_bytes


@pytest.mark.parametrize('ref, code, expected_error', [
    (None, 404, FileNotFoundError),  # The path never existed on main.
    (None, 503, HTTPError),
    ('main', 404, HTTPError),
    ('LCC_999.1.2', 404, HTTPError),
])
def test_failed_download_preserves_cached_files(circuits_folder, monkeypatch, ref, code, expected_error):
    workbook = circuits_folder / 'FCC_Magnet_Report_w_beam_1.xlsx'
    catalogue = circuits_folder / 'fccee_w_circuits_beam_1.yaml'
    workbook.write_bytes(b'previous workbook')
    catalogue.write_bytes(b'previous catalogue')
    requests = []

    def download(url, timeout):
        requests.append(url)
        if url.startswith('https://api.github.com/'):
            return BytesIO(b'[]')
        raise HTTPError(url, code, 'download failed', None, None)

    monkeypatch.setattr(circuits_preparation, 'urlopen', download)
    with pytest.raises(expected_error) as error:
        circuits_preparation.get_circuits('LCC_999.1.2', 'w', ref=ref)
    assert requests[0].endswith(f'/{ref or "main"}/LCC_999/FCC_Magnet_Report_w_beam_1.xlsx')
    if expected_error is FileNotFoundError:
        assert len(requests) == 2 and requests[1].startswith('https://api.github.com/')
        assert 'FCC_Magnet_Report_w_beam_1.xlsx' in str(error.value)
    else:
        assert len(requests) == 1 and error.value.code == code
    assert workbook.read_bytes() == b'previous workbook'
    assert catalogue.read_bytes() == b'previous catalogue'


def test_shared_categories_use_catalogue_groups(catalogue):
    definitions = original_error_definitions()
    members = {name for names in catalogue['families'].values() for name in names}
    misalignment = definitions['magnet_misalignment_errors']
    fields = definitions['field_errors']
    assert not {'MAGNET_CATEGORY_ASSIGNMENTS', 'MAGNET_CATEGORY_RULES'} & definitions.keys()
    assert len(misalignment) == 14
    assert {category for entry in misalignment for category in entry['magnet_categories']} == {category for group in fields
                                 for category in group['magnet_categories']}
    assert set(definitions['magnetic_centre_errors']) == {'arc_quadrupole'}
    assert named_entry(fields, 'arc_sext_sf')['family_pattern'] == '^SF.*$'
    assert named_entry(fields, 'arc_sext_sd')['family_pattern'] == '^SD.*$'
    assert 'UNCATALOGUED_ELEMENTS' not in definitions
    assert members.isdisjoint(f'oct0{side}.{i}' for side in ('l', 'r') for i in range(4))
    assert definitions['excluded_elements'] == []
    assert definitions['element_error_overrides'] == {}


def test_error_component_names_distinguish_random_and_systematic(catalogue):
    definitions = original_error_definitions()
    for parameters in [entry['axes'] for entry in definitions['magnet_misalignment_errors']]:
        assert set(parameters) == {'shift_x', 'shift_y', 'shift_s', 'rot_s_rad'}
        assert all(set(settings) == {'systematic', 'random_sigma'} for settings in parameters.values())
        assert all(settings['systematic'] == 0. for settings in parameters.values())
    for source in ('girder_misalignment_errors', 'bpm_readout_errors'):
        assert all(set(settings) == {'systematic', 'random_sigma'}
                   for settings in definitions[source].values())
        assert all(settings['systematic'] == 0. for settings in definitions[source].values())
    for parameters in definitions['magnetic_centre_errors'].values():
        assert all(set(settings) == {'systematic', 'random_sigma'} for settings in parameters.values())
    for group in definitions['field_errors']:
        for settings in group['harmonics'].values():
            assert {'systematic', 'random_sigma'} <= set(settings)
            assert set(settings) <= {'systematic', 'random_sigma', 'systematic_sign'}
    assert 'additional_misalignments' not in definitions
    assert not {'sigmas_by_category', 'ERROR_MAPPING', 'MAGNET_LAYOUT_CATEGORIES'} & definitions.keys()


def test_zero_multipole_preserves_catalogue_membership_without_a_category(model_input, error_families):
    line = xt.load(model_input, with_progress=False)['z_p']
    line.env.new('idle', xt.Multipole, knl=[0.])
    line = line.env.new_line(components=list(line.element_names) + ['idle'])
    mapping = mapping_for(line, model_input,
                          families=dict(error_families, IDLE=['idle']),
                          circuits={'original_circuit': ['idle']},
                          regions={'original_region': ['idle']})
    assert mapping['IDLE'] == [dict(circuit='original_circuit', region='original_region',
                                   category=None, elements=['idle'])]


def test_mapping_retains_one_family_across_multiple_circuits_and_regions(model_input, error_families):
    line = xt.load(model_input, with_progress=False)['z_p']
    families = deepcopy(error_families)
    families['QF2A'] += families.pop('QD1A')
    circuits = {'CIRCUIT_ipa_ipb_l_qf': ['qf2a.0'],
                'CIRCUIT_ipb_ipd_r_qf': ['qd1a.0']}
    regions = {'DS1R': ['qf2a.0'], 'ARC12': ['qd1a.0']}
    mapping = mapping_for(line, model_input, families=families, circuits=circuits, regions=regions)
    assert mapping.keys() == families.keys()
    assert [row['region'] for row in mapping['QF2A']] == ['DS1R', 'ARC12']
    assert [row['circuit'] for row in mapping['QF2A']] == list(circuits)
    assert [row['elements'] for row in mapping['QF2A']] == [['qf2a.0'], ['qd1a.0']]
    assert all(row['category'] == 'arc_quadrupole' for row in mapping['QF2A'])


def test_mapping_uses_configured_boundaries_and_preserves_catalogue_region(model_input):
    line = xt.load(model_input, with_progress=False)['z_p']
    names = list(line.element_names)
    names.remove('qf2a.0')
    names.insert(names.index('end_ds_start_straight_ipb') + 1, 'qf2a.0')
    moved = line.env.new_line(components=names)
    path = model_input.parent.parent / 'circuits'
    catalogue = read_yaml(path / 'fccee_z_circuits_beam_1.yaml')
    catalogue['regions'] = {'INS2': ['qf2a.0']}
    sections = circuits_preparation.build_sections(moved)
    # A different model may name its straights differently.
    sections['straight_boundaries'] = {
        'custom_straight': ('end_ds_start_straight_ipb', 'end_straight_start_ds_ipb')}
    sections['collision_points'] = []
    mapping = circuits_preparation.group_magnets_by_family(moved, catalogue, sections)
    assert moved.metadata['magnets_by_family'] is mapping
    assert mapping['QF2A'][0] == dict(
        circuit=None, region='INS2', category='straight_quadrupole', elements=['qf2a.0'])
    # Circuit labels describe the supplied grouping; physical boundaries still
    # determine tolerances if a supplied group extends into a straight.
    catalogue['circuits'] = {'CIRCUIT_ipa_ipb_l_qf': ['qf2a.0']}
    mapping = circuits_preparation.group_magnets_by_family(moved, catalogue, sections)
    assert moved.metadata['magnets_by_family'] is mapping
    assert mapping['QF2A'][0]['region'] == 'INS2'
    assert mapping['QF2A'][0]['circuit'] == 'CIRCUIT_ipa_ipb_l_qf'
    assert mapping['QF2A'][0]['category'] == 'straight_quadrupole'


@pytest.mark.parametrize('side', ['left', 'right'])
@pytest.mark.parametrize('gap', [1., 2200.], ids=['near-crab', 'crab-beyond-2000m'])
def test_mapping_distinguishes_ip_fd_and_cs_within_one_catalogue_region(
        model_input, error_families, side, gap):
    line = xt.load(model_input, with_progress=False)['z_p']
    env = line.env
    env.new('ipa', xt.Marker)
    env.new('ir_drift', xt.Drift, length=1.)
    env.new('qd0.test', xt.Quadrupole, length=2., k1=.1)
    env.new('scrab.test', xt.Sextupole, length=.3, k2=.1)
    env.new('ir_gap', xt.Drift, length=gap)
    env.new('scrab.other', xt.Sextupole, length=.3, k2=.1)
    for name in ('b_ip.0', 'b_between.0', 'b_outer.0'):
        env.new(name, xt.Bend, length=.2, k0=.01)
    env.new('long_arc', xt.Drift, length=6000.)
    names = [n for n in line.element_names if n not in ('qf2a.0', 'sf1a.0', 'sd1a.0')]
    half_straight = ['ir_drift', 'b_ip.0', 'qf2a.0', 'qd0.test', 'ir_gap',
                     'b_between.0', 'sf1a.0', 'scrab.test', 'b_outer.0', 'sd1a.0']
    index = names.index('straight_ipa')
    names[index:index + 1] = (['ipa'] + half_straight if side == 'right'
                              else list(reversed(half_straight)) + ['ipa'])
    # Another straight's crab must not extend this straight's error region.
    other_straight = 'straight_ipb' if side == 'right' else 'straight_ipl'
    names.insert(names.index(other_straight), 'scrab.other')
    # Keep either long half-straight shorter than half the ring circumference.
    names[names.index('arc_ipf')] = 'long_arc'
    moved = env.new_line(components=names)
    families = dict(error_families, TEST_FD=['qd0.test'],
                    TEST_CS=['scrab.test', 'scrab.other'],
                    TEST_IP_DIPOLE=['b_ip.0'], TEST_BETWEEN_DIPOLE=['b_between.0'],
                    TEST_OUTER_DIPOLE=['b_outer.0'])
    regions = {'INS1': ['qf2a.0', 'qd0.test', 'sf1a.0', 'scrab.test', 'sd1a.0']}
    mapping = mapping_for(moved, model_input, families=families, regions=regions)
    assert mapping['QF2A'][0]['category'] == 'ip_to_fd_quadrupole'
    assert mapping['SF1A'][0]['category'] == 'fd_to_cs_sextupole'
    assert mapping['SD1A'][0]['category'] == 'cs_to_ds_sextupole'
    assert mapping['TEST_IP_DIPOLE'][0]['category'] == 'ip_to_fd_dipole'
    assert mapping['TEST_BETWEEN_DIPOLE'][0]['category'] == 'fd_to_cs_dipole'
    assert mapping['TEST_OUTER_DIPOLE'][0]['category'] == 'cs_to_ds_dipole'
    assert mapping['TEST_CS'][1]['category'] == 'straight_sextupole'
    for family in ('QF2A', 'SF1A', 'SD1A'):
        assert mapping[family][0]['region'] == 'INS1'
        assert mapping[family][0]['circuit'] is None


@pytest.mark.parametrize('groups', ['families', 'circuits', 'regions'])
def test_mapping_reports_ambiguous_catalogue_memberships(model_input, groups):
    line = xt.load(model_input, with_progress=False)['z_p']
    duplicates = {'group1': ['qf2a.0'], 'group2': ['qf2a.0']}
    with pytest.raises(ValueError, match='Overlapping catalogue membership for qf2a.0'):
        mapping_for(line, model_input, **{groups: duplicates})


def test_grouping_only_updates_family_metadata(model_input):
    line = xt.load(model_input, with_progress=False)['z_p']
    expected = deepcopy(line.to_dict())
    # Model grouping is available even when there is no error recipe.
    for name in ('original_errors.yaml', 'fccee_z_errors.yaml'):
        (model_input.parent.parent / 'errors' / name).unlink()
    mapping = mapping_for(line, model_input, regions={'ARC12': ['qf2a.0']})
    assert all(set(row) == {'circuit', 'region', 'category', 'elements'}
               for rows in mapping.values() for row in rows)
    assert any(row['region'] == 'ARC12' and row['category'] == 'arc_quadrupole'
               and 'qf2a.0' in row['elements'] for row in mapping['QF2A'])
    expected['metadata']['magnets_by_family'] = mapping
    np.testing.assert_equal(line.to_dict(), expected)
