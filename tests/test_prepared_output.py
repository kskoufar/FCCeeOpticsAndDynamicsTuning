"""Exercise the constructor's save cell and reload the files it produces."""

import base64
import gzip
import hashlib
import json
from itertools import product
from pathlib import Path
from unittest.mock import Mock

import numpy as np
import pytest
import xfields as xf
import xtrack as xt
import yaml

from constructor_cells import run_cells, run_loading_cells, settings_namespace
import errors
import lattice_io


def read_report(path):
    """Read the same self-contained JSON data as the offline viewer."""
    html = path.read_text(encoding='utf-8')
    data = html.split('<script type="application/json" id="data">')[1].split('</script>')[0]
    beams = json.loads(data)
    for beam in beams:
        beam['metadata'] = json.loads(gzip.decompress(base64.b64decode(beam['metadata'])))
        for file in beam['files']:
            assert file['sha256'] == hashlib.sha256((path.parent / file['name']).read_bytes()).hexdigest()
    return {beam['beam']: beam for beam in beams}


def beam_beam_lens(strength):
    """Make a single-slice lens for native Xsuite save and reload tests."""
    return xf.BeamBeamBiGaussian3D(
        phi=0., alpha=0., other_beam_q0=-1, slices_other_beam_num_particles=[1.],
        slices_other_beam_zeta_center=[0.], slices_other_beam_Sigma_11=[1e-6],
        slices_other_beam_Sigma_22=[1e-8], slices_other_beam_Sigma_33=[1e-8],
        slices_other_beam_Sigma_44=[1e-9], slices_other_beam_Sigma_12=[0.],
        slices_other_beam_Sigma_13=[0.], slices_other_beam_Sigma_14=[0.],
        slices_other_beam_Sigma_23=[0.], slices_other_beam_Sigma_24=[0.],
        slices_other_beam_Sigma_34=[0.], scale_strength=strength)


@pytest.mark.parametrize('collisions', [False, True])
@pytest.mark.parametrize('bores_loaded', [False, True])
def test_save_and_reload_prepared_line(tmp_path, monkeypatch, collisions, bores_loaded):
    root = tmp_path / 'project'
    monkeypatch.setattr(lattice_io, 'PROJECT_ROOT', root)
    monkeypatch.setattr(lattice_io, 'MODEL_DEFINITIONS_ROOT', root / 'model_definitions')
    line = xt.Line(elements={'q': xt.Quadrupole(length=1.)})
    line['on_error_field'] = 0.
    line['trim'] = .03
    line.ref['q'].k1 = .1 + line.vars['trim']
    line.metadata['tuning_errors'] = {'seed': 17}
    if collisions:
        line.append('bb_ip', beam_beam_lens(0.))
    ns = settings_namespace()
    matched = dict(rf_cavities=['rf400'], rf_voltage=150e6, rf_frequency=400e6,
                   bunch_length=np.float64(.017), luminosity=1.4e36, beta_star_ips=['ipa', 'ipd', 'ipg', 'ipj'])
    beam = dict(matched, bunch_length=np.float64(.02), beta_star_ips=['ipa']) if collisions else matched
    ns.update(line=line, line_name='test_ring', opposing_beam='e',
              model_path=tmp_path / 'local.json', strengths_path=root / 'optics_z.json',
              machine_parameters=beam, matched_beam_parameters=matched,
              ramp_result={'beam_beam_strength': .7} if collisions else None)
    ns['BEAM_BEAM']['collisions'] = collisions
    ns['inputs'] = lattice_io.LatticeInputs(
        'p', 'test_ring', ns['model_path'], ns['strengths_path'], None, None)
    if collisions:
        ns['OUTPUT_FILE'] = 'study.v2.json'
    run_cells(ns, 4)
    lattice_io.write_yaml(ns['circuits_path'], {})
    if bores_loaded:
        lattice_io.write_yaml(ns['magnet_bores_path'], {'BEAM_APERTURES': {}})
    run_cells(ns, 'local circuits', 18)
    folder = root / 'prepared_lattices' / ns['MODEL'] / ns['MODE']
    parameters_name = 'prepared_machine_parameters_study.v2.yaml' if collisions else 'prepared_machine_parameters.yaml'
    assert ns['lattice_path'] == folder / ns['OUTPUT_FILE']
    assert ns['parameters_path'] == folder / parameters_name
    report_name = 'FCCee_lattice_metadata_study.v2.html' if collisions else 'FCCee_lattice_metadata.html'
    assert ns['metadata_path'] == folder / report_name
    assert set(folder.iterdir()) == {ns['lattice_path'], ns['parameters_path'], ns['metadata_path']}
    reported = read_report(ns['metadata_path'])['p']['metadata']
    assert reported['tuning_errors'].pop('knobs') == ['on_error_field']
    assert reported == line.metadata
    info = yaml.safe_load(ns['parameters_path'].read_text())
    assert info['input_files']['lattice'] == str(ns['model_path'])
    assert info['input_files']['strengths'] == 'optics_z.json'
    assert info['input_files']['circuits'] == str(ns['circuits_path'].relative_to(root))
    assert 'knobs' not in info['input_files'] and 'errors' not in info['input_files']
    assert 'partner_lattice' not in info['input_files']
    assert info['input_files']['machine_parameters_input'] == (
        f"model_definitions/{ns['MODEL']}/{ns['MODE']}/machine_parameters/"
        f"fccee_{ns['MODE']}_machine_parameters_input.yaml")
    if bores_loaded:
        assert info['input_files']['magnet_bores'] == str(ns['magnet_bores_path'].relative_to(root))
    else:
        assert 'magnet_bores' not in info['input_files']
    assert info['line_name'] == 'test_ring' and info['error_seed'] == 17
    assert ns['machine_parameters']['luminosity'] == 1.4e36
    if collisions:
        assert info['matched_beam_parameters'] == matched
        assert info['beam_parameters'] == {key: value for key, value in beam.items() if key != 'luminosity'}
    else:
        assert 'matched_beam_parameters' not in info
        assert info['beam_parameters'] == matched
    assert info['rf'] == {'cavities': ['rf400'], 'frequency_Hz': 400e6, 'voltage_V': 150e6}
    expected = dict(collisions=collisions, ramp_strength=.7 if collisions else None,
                    saved_lens_strengths={'bb_ip': 0.} if collisions else {})
    if collisions:
        expected['opposing_beam'] = 'reversed_selected_line'
    assert info['beam_beam'] == expected
    restored = xt.load(ns['lattice_path'])
    if collisions:
        assert restored['bb_ip'].scale_strength == 0.
    assert restored['on_error_field'] == 0. and restored['q'].k1 == line['q'].k1
    restored['trim'] = .1
    assert restored['q'].k1 == .2


def test_save_records_the_yaml_files_actually_read(model_input, tmp_path, monkeypatch):
    monkeypatch.setattr(lattice_io, 'PROJECT_ROOT', tmp_path)
    ns = run_loading_cells(LOCAL_MODEL=model_input)
    run_cells(ns, 4)
    for kind in ('circuits', 'knobs', 'errors'):
        path = tmp_path / f'my_{kind}.yaml'
        path.write_bytes(ns[f'{kind}_path'].read_bytes())
        ns[f'{kind}_path'] = path
    run_cells(ns, 'local circuits', 6, 8, 9)

    # Reset the paths in the editor without reloading any definitions.
    run_cells(ns, 4)
    ns['matched_beam_parameters'] = dict(rf_cavities=['rf'], rf_frequency=400e6, rf_voltage=150e6)
    ns['BEAM_BEAM']['collisions'] = False
    run_cells(ns, 16, 18)
    files = lattice_io.read_yaml(ns['parameters_path'])['input_files']
    for kind in ('circuits', 'knobs', 'errors'):
        assert files[kind] == f'my_{kind}.yaml'


def test_save_disabled():
    # Skipping output requires no prepared line and touches no files.
    run_cells({'OUTPUT_FILE': None}, 18)


@pytest.mark.parametrize('flags', product((False, True), repeat=4))
def test_metadata_switches_only_filter_the_saved_json(tmp_path, monkeypatch, flags):
    monkeypatch.setattr(lattice_io, 'PROJECT_ROOT', tmp_path)
    ns = settings_namespace()
    line = xt.Line(elements={'q': xt.Quadrupole(length=1.)})
    line['trim'] = .03
    line.ref['q'].k1 = .1 + line.vars['trim']
    metadata = {
        'magnets_by_family': {'Q': [{'elements': ['q']}]},
        'correction_knobs': {'tunes': {'strength_variables': ['kq'], 'knob_names': ['trim']}},
        'tuning_errors': {'seed': 12345, 'magnets': {'q': {'alignment': {'shift_x': .0001}}}},
        'nominal_fields': {'q': {'initial_strength': .1}},
    }
    assert ns['SAVE_METADATA'] == dict.fromkeys(metadata, True)
    line.metadata.update(metadata)
    settings = dict(zip(metadata, flags))
    params = dict(rf_cavities=[], rf_frequency=400e6, rf_voltage=150e6)
    inputs = lattice_io.LatticeInputs('p', 'z_p', 'line.json', None, None, None)
    ns.update(line=line, inputs=inputs, machine_parameters=params, matched_beam_parameters=params,
              SAVE_METADATA=settings, ramp_result=None)
    run_cells(ns, 18)
    kept = {key: value for key, value in metadata.items() if settings[key]}
    restored = xt.load(ns['lattice_path'])
    assert restored.metadata == kept
    restored['trim'] = .2
    assert restored['q'].k1 == pytest.approx(.3)
    assert line.metadata == metadata
    assert lattice_io.read_yaml(ns['parameters_path'])['error_seed'] == 12345
    report = read_report(ns['metadata_path'])['p']
    assert report['metadata']['tuning_errors'].pop('counts') == {}  # This fixture has no category.
    assert report['metadata'] == metadata
    assert report['saved'] == list(kept)


@pytest.mark.parametrize('keep_errors', [False, True])
def test_error_knobs_are_rebuilt_from_variables_for_the_report(tmp_path, monkeypatch, keep_errors):
    monkeypatch.setattr(lattice_io, 'PROJECT_ROOT', tmp_path)
    line = xt.Line(elements={'q': xt.Quadrupole(length=1., k1=.3)})
    line['trim'] = .1
    line['relative_part'] = .5
    rules = [dict(elements='q', error_type='k1', reference='live', systematic=.1, switch='relative_part')]
    errors.install_magnet_field_errors(line, errors.sample_field_errors(line, rules))
    data = line.metadata['tuning_errors']
    assert 'knobs' not in data
    expected = sorted([name for name in line.vars.keys() if name.startswith('on_error_')] + ['relative_part'])
    assert 'on_error_field' in expected
    assert errors.error_knob_names(line) == expected

    data['knobs'] = ['stale_name']  # An older line with an outdated list.
    path, _ = lattice_io.save_prepared_lattice(
        line, 'study.json.gz', dict(model='test', mode='z'), save_metadata={'tuning_errors': keep_errors})
    report = read_report(path.parent / 'FCCee_lattice_metadata_study.html')['']
    assert report['metadata']['tuning_errors']['knobs'] == expected
    assert data['knobs'] == ['stale_name']
    loaded = xt.load(path)
    assert ('tuning_errors' in loaded.metadata) == keep_errors
    assert 'knobs' not in loaded.metadata.get('tuning_errors', {})
    if keep_errors:
        assert errors.error_knob_names(loaded) == expected
    assert loaded['relative_part'] == .5
    loaded['on_error_field'] = 1.
    assert loaded.get_table(attr=True)['k1l', 'q'] == pytest.approx(.315)
    loaded['relative_part'] = 0.
    assert loaded.get_table(attr=True)['k1l', 'q'] == pytest.approx(.3)


@pytest.mark.parametrize('legacy', [False, True])
@pytest.mark.parametrize('keep_errors', [False, True])
def test_trim_names_are_expanded_for_the_report_and_reuse(tmp_path, monkeypatch, legacy, keep_errors):
    from test_sextupole_trim_errors import make_model

    monkeypatch.setattr(lattice_io, 'PROJECT_ROOT', tmp_path)
    line, definitions, mapping = make_model(install_static=False)
    rows = errors.install_sextupole_trim_errors(line, definitions, mapping)
    data = line.metadata['tuning_errors']
    compact, = data['sextupole_trim_errors']
    full = dict(calibration=compact['calibration'], reference_rigidity_T_m=compact['reference_rigidity_T_m'],
                elements=rows)
    if legacy:
        data['sextupole_trim_errors'] = [full]
    before = json.dumps(data)
    path, _ = lattice_io.save_prepared_lattice(
        line, 'study.json.gz', dict(model='test', mode='z'), save_metadata={'tuning_errors': keep_errors})
    assert json.dumps(data) == before
    report = read_report(path.parent / 'FCCee_lattice_metadata_study.html')['']
    assert report['metadata']['tuning_errors']['sextupole_trim_errors'] == [full]
    loaded = xt.load(path)
    assert ('tuning_errors' in loaded.metadata) == keep_errors
    for row in rows:
        assert all(row[key] in loaded.vars for key in ('current_A', 'excitation', 'b1', 'a4'))
    if keep_errors:
        assert loaded.metadata['tuning_errors']['sextupole_trim_errors'] == [compact]
        assert errors.install_sextupole_trim_errors(loaded, definitions, mapping) == rows


@pytest.mark.parametrize('keep_errors', [False, True])
def test_magnet_counts_are_rebuilt_for_the_report_only(tmp_path, monkeypatch, keep_errors):
    monkeypatch.setattr(lattice_io, 'PROJECT_ROOT', tmp_path)
    line = xt.Line(elements={name: xt.Quadrupole(length=1.) for name in ('q1', 'q2', 'q3')})
    mapping = {'Q': [dict(category='arc_quadrupole', elements=['q1', 'q2']),
                     dict(category='straight_quadrupole', elements=['q3'])]}
    for seed, names in [(11, ['q1']), (22, ['q1', 'q2', 'q3'])]:
        recipe = dict(TRUNCATION=2.5, MAGNET_MISALIGNMENT_ERRORS=[
            dict(elements=names, axes=dict(shift_x=dict(random_sigma=150e-6)))])
        samples = errors.sample_errors(line, recipe, mapping, seed=seed)
        errors.install_magnet_misalignment_errors(line, samples)
        assert samples['selection_counts']['MAGNET_MISALIGNMENT_ERRORS'][0]['count'] == len(names)
        assert 'counts' not in line.metadata['tuning_errors']

    # A stale count on an older working line must neither be trusted nor changed by export.
    line.metadata['tuning_errors']['counts'] = {'arc_quadrupole': 99}
    path, _ = lattice_io.save_prepared_lattice(
        line, 'study.json.gz', dict(model='test', mode='z'), save_metadata={'tuning_errors': keep_errors})
    assert line.metadata['tuning_errors']['counts'] == {'arc_quadrupole': 99}
    report = read_report(path.parent / 'FCCee_lattice_metadata_study.html')['']
    assert report['metadata']['tuning_errors']['counts'] == {'arc_quadrupole': 2, 'straight_quadrupole': 1}
    restored = xt.load(path)
    assert ('tuning_errors' in restored.metadata) == keep_errors
    if keep_errors:
        saved = restored.metadata['tuning_errors']
        assert 'counts' not in saved
        assert len(saved['magnets']['q1']['alignment']['shift_x']['contributions']) == 2


def test_empty_girders_disappear_on_export_and_can_be_installed_after_reload(tmp_path, monkeypatch):
    monkeypatch.setattr(lattice_io, 'PROJECT_ROOT', tmp_path)
    line = xt.Line(elements={'q': xt.Quadrupole(length=1.), 's': xt.Sextupole(length=.2)})
    mapping = {'Q': [dict(category='arc_quadrupole', elements=['q'])],
               'S': [dict(category='arc_sextupole', elements=['s'])]}
    recipe = dict(TRUNCATION=2.5, MAGNET_MISALIGNMENT_ERRORS=[
        dict(elements=['q'], axes=dict(shift_x=dict(systematic=10e-6)))])
    data = errors.install_errors(line, recipe, mapping, seed=11)
    assert 'girders' not in data
    data['girders'] = {}  # An older prepared line.
    params = dict(model='test', mode='z')
    path, _ = lattice_io.save_prepared_lattice(line, 'study.json.gz', params)
    report = path.parent / 'FCCee_lattice_metadata_study.html'
    assert data['girders'] == {}
    assert 'girders' not in read_report(report)['']['metadata']['tuning_errors']
    loaded = xt.load(path)
    assert 'girders' not in loaded.metadata['tuning_errors']

    support = dict(TRUNCATION=2.5, GIRDER_MISALIGNMENT_ERRORS=dict(shift_x=dict(systematic=20e-6)))
    samples = errors.sample_errors(loaded, support, mapping, seed=22)
    errors.install_girder_misalignment_errors(loaded, samples)
    girders = loaded.metadata['tuning_errors']['girders']
    assert girders['q']['shift_x']['systematic'] == 20e-6
    lattice_io.save_prepared_lattice(loaded, 'study.json.gz', params)
    assert read_report(report)['']['metadata']['tuning_errors']['girders'] == girders
    restored = xt.load(path)
    assert restored.metadata['tuning_errors']['girders'] == girders
    assert restored['q'].shift_x == restored['s'].shift_x == 0.
    restored['on_error_girder'] = 1.
    assert restored['q'].shift_x == restored['s'].shift_x == 20e-6


def test_resave_keeps_custom_metadata_and_escapes_html(tmp_path, monkeypatch):
    monkeypatch.setattr(lattice_io, 'PROJECT_ROOT', tmp_path)
    params = dict(model='model', mode='z', line_name='</script><b>line</b>')
    line = xt.Line(elements={'ip': xt.Marker()})
    line.metadata.update(tuning_errors={'seed': 7}, custom={'name': 'β'})
    lattice, _ = lattice_io.save_prepared_lattice(line, 'study.json', params, save_metadata={'tuning_errors': False})
    report = lattice.parent / 'FCCee_lattice_metadata_study.html'
    assert params['line_name'] not in report.read_text()
    assert xt.load(lattice).metadata == {'custom': {'name': 'β'}}
    assert read_report(report)['']['metadata'] == line.metadata
    lattice_io.save_prepared_lattice(line, 'study.json', params)
    assert xt.load(lattice).metadata == line.metadata
    assert read_report(report)['']['saved'] == list(line.metadata)


@pytest.mark.parametrize('settings', [{'correction_knob': True}, {'tuning_errors': 'False'}, False])
def test_invalid_metadata_settings_fail_before_writing(tmp_path, monkeypatch, settings):
    monkeypatch.setattr(lattice_io, 'PROJECT_ROOT', tmp_path)
    line = xt.Line(elements={'ip': xt.Marker()})
    with pytest.raises(ValueError, match='SAVE_METADATA'):
        lattice_io.save_prepared_lattice(line, 'study.json', dict(model='m', mode='z'), save_metadata=settings)
    assert not list(tmp_path.iterdir())


def test_saved_line_rebuilds_both_reports_from_the_magnets(model_input, tmp_path, monkeypatch):
    monkeypatch.setattr(lattice_io, 'PROJECT_ROOT', tmp_path)
    ns = run_loading_cells(LOCAL_MODEL=model_input)
    run_cells(ns, 4, 'local circuits', 6, 8, 9)
    line = ns['line']
    fields = errors.get_field_error_summary(line)
    shifts = errors.get_misalignment_error_summary(line)
    assert fields and shifts
    assert 'field_error_summary' not in ns

    filename = 'study.v2.json.gz'
    info = dict(model=ns['MODEL'], mode=ns['MODE'])
    lattice, params = lattice_io.save_prepared_lattice(line, filename, info)
    assert lattice.name == filename
    assert params.name == 'prepared_machine_parameters_study.v2.yaml'
    with lattice.open('rb') as source:
        assert source.read(2) == b'\x1f\x8b'
    restored = xt.load(lattice)
    assert restored.metadata['magnets_by_family'] == ns['magnets_by_family']
    assert restored.metadata['nominal_fields'] == line.metadata['nominal_fields']
    assert restored.metadata['correction_knobs'] == line.metadata['correction_knobs']
    restored['kqf2'] *= 1.1
    assert errors.get_field_error_summary(restored) == fields
    assert errors.get_misalignment_error_summary(restored) == shifts
    assert 'field_error_summary' not in restored.metadata['tuning_errors']
    assert 'misalignment_error_summary' not in restored.metadata['tuning_errors']


@pytest.mark.parametrize('layout', ['history', 'both', 'top_level'])
@pytest.mark.parametrize('keep_errors', [False, True])
def test_first_seed_and_installation_history_on_export(tmp_path, monkeypatch, layout, keep_errors):
    monkeypatch.setattr(lattice_io, 'PROJECT_ROOT', tmp_path)
    line = xt.Line(elements={'q': xt.Quadrupole(length=1.)})
    first = dict(source='first.yaml', seed=11, reference_radius_m=.01, gaussian_cut=2.5)
    second = dict(source='extra.yaml', seed=22, reference_radius_m=None, gaussian_cut=3.)
    history = [first] if layout == 'top_level' else [first, second]
    metadata = {'installations': history} if layout != 'top_level' else {}
    if layout != 'history':
        metadata.update(first)
    if layout == 'both':
        metadata['seed'] = 99  # A stale duplicate must not override the recorded installation.
    line.metadata['tuning_errors'] = metadata
    before = json.dumps(metadata)
    inputs = lattice_io.LatticeInputs('p', 'z_p', 'line.json', None, None, None)
    params = dict(rf_cavities=[], rf_frequency=400e6, rf_voltage=150e6)
    records = lattice_io.build_run_parameters({'p': (line, params, params)}, 'test', 'z', inputs, None)
    paths = lattice_io.save_prepared_lattices('study.json.gz', records, save_metadata={'tuning_errors': keep_errors})
    path, yaml_path = paths['p']
    assert lattice_io.read_yaml(yaml_path)['error_seed'] == 11
    assert json.dumps(metadata) == before
    report = read_report(path.parent / 'FCCee_lattice_metadata_study.html')['p']
    assert report['metadata']['tuning_errors'] == {'installations': history}
    restored = xt.load(path)
    assert ('tuning_errors' in restored.metadata) == keep_errors
    if keep_errors:
        assert restored.metadata['tuning_errors'] == {'installations': history}


@pytest.mark.parametrize('keep_errors', [False, True])
def test_old_field_settings_keep_their_indices_on_export(tmp_path, monkeypatch, keep_errors):
    monkeypatch.setattr(lattice_io, 'PROJECT_ROOT', tmp_path)
    line = xt.Line(elements={'q': xt.Quadrupole(length=1., k1=.25)})
    recipe = dict(TRUNCATION=2.5, FIELD_ERROR_DEFAULTS=dict(reference_radius=.01), FIELD_ERRORS=[
        dict(name='arc_quad', elements=['q'], harmonics=dict(b2=dict(random_sigma=.01),
                                                             a3=dict(systematic=.001)))])
    errors.install_errors(line, recipe, {}, seed=7)
    data = line.metadata['tuning_errors']
    settings = data['field_settings']
    draw, = data['magnets']['q']['field_errors']['a3']
    assert draw['setting'] == 1
    assert settings[1]['prescription_index'] == 0 and settings[1]['prescription_name'] == 'arc_quad'
    assert settings[1]['harmonic'] == 'a3' and settings[1]['reference_radius_m'] == .01
    rows = errors.get_field_error_summary(line)
    assert rows[1]['definition'] == 0 and rows[1]['name'] == 'arc_quad'

    old = dict(harmonic='error_type', prescription_name='name',
               prescription_index='definition', reference_radius_m='reference_radius')
    legacy = [{old.get(k, k): v for k, v in setting.items()} for setting in settings]
    data['field_settings'] = legacy
    assert errors.get_field_error_summary(line) == rows
    path, _ = lattice_io.save_prepared_lattice(
        line, 'study.json.gz', dict(model='test', mode='z'), save_metadata={'tuning_errors': keep_errors})
    report = read_report(path.parent / 'FCCee_lattice_metadata_study.html')['']
    reported = report['metadata']['tuning_errors']
    assert reported['field_settings'] == settings
    assert reported['magnets']['q']['field_errors']['a3'][0]['setting'] == 1
    assert 'error_type' in data['field_settings'][1]
    loaded = xt.load(path)
    assert ('tuning_errors' in loaded.metadata) == keep_errors
    if keep_errors:
        assert loaded.metadata['tuning_errors']['field_settings'] == settings
        assert errors.get_field_error_summary(loaded) == rows


@pytest.mark.parametrize('keep_errors', [False, True])
def test_field_references_survive_changes_in_excitation(tmp_path, monkeypatch, keep_errors):
    monkeypatch.setattr(lattice_io, 'PROJECT_ROOT', tmp_path)
    line = xt.Line(elements={'q': xt.Quadrupole(length=1., k1=.25)})
    rule = dict(elements='q', error_type='b3', reference='live', units='1e-4', systematic=2.)
    for strength, draw in [(.25, -1.), (.5, 3.)]:
        line['q'].k1 = strength
        samples = errors.sample_field_errors(line, [rule], reference_radius=.01)
        samples['magnets']['q']['field_errors']['b3'][0]['random'] = draw
        errors.install_magnet_field_errors(line, samples)
    line['q'].k1 = .75
    magnet = line.metadata['tuning_errors']['magnets']['q']
    first, second = magnet['field_errors']['b3']
    assert magnet['field_reference_strength'] == .25
    assert set(first) == {'setting', 'random'}
    assert set(second) == {'setting', 'random', 'reference_strength'}
    assert second['reference_strength'] == .5

    path, _ = lattice_io.save_prepared_lattice(
        line, 'study.json.gz', dict(model='test', mode='z'),
        save_metadata={'tuning_errors': keep_errors, 'nominal_fields': False})
    report = read_report(path.parent / 'FCCee_lattice_metadata_study.html')['']
    reported = report['metadata']['tuning_errors']['magnets']['q']
    assert 'field_reference_strength' not in reported
    rows = reported['field_errors']['b3']
    assert [r['reference_strength'] for r in rows] == [.25, .5]
    assert [r['systematic_integrated'] for r in rows] == pytest.approx([.01, .02])
    assert [r['random_integrated'] for r in rows] == pytest.approx([-.005, .03])
    assert 'systematic_integrated' not in first and 'random_integrated' not in second
    restored = xt.load(path)
    assert 'nominal_fields' not in restored.metadata
    assert ('tuning_errors' in restored.metadata) == keep_errors
    if keep_errors:
        assert restored.metadata['tuning_errors']['magnets']['q'] == magnet
        summary = errors.get_field_error_summary(restored)
        assert [row['reference_strength'] for row in summary] == [.25, .5]
        assert [row['random_integrated'] for row in summary] == pytest.approx([-.005, .03])
    restored['on_error_field'] = 1.
    assert restored.get_table(attr=True)['k2l', 'q'] == pytest.approx(.09)


@pytest.mark.parametrize('legacy', [False, True])
@pytest.mark.parametrize('keep_errors', [False, True])
def test_magnet_alignment_shares_one_prescription_on_export(tmp_path, monkeypatch, legacy, keep_errors):
    monkeypatch.setattr(lattice_io, 'PROJECT_ROOT', tmp_path)
    line = xt.Line(elements={'q': xt.Quadrupole(length=1.)})
    mapping = {'Q': [dict(category='arc_quadrupole', elements=['q'])]}
    recipe = dict(TRUNCATION=2.5, MAGNET_MISALIGNMENT_ERRORS=[dict(
        name='arc_quadrupole', elements=['q'],
        axes=dict(shift_x=dict(random_sigma=150e-6), rot_s_rad=dict(random_sigma=100e-6)))])
    samples = errors.sample_errors(line, recipe, mapping)
    errors.install_magnet_misalignment_errors(line, samples)
    full = samples['magnets']['q']['alignment']
    draws = {axis: term['random'] for axis, term in full.items()}
    compact = dict(prescription_index=0, random=draws)
    magnet = line.metadata['tuning_errors']['magnets']['q']
    assert magnet['alignment'] == compact
    if legacy:
        magnet['alignment'] = {axis: dict(definition=0, random=draw) for axis, draw in draws.items()}
    before = json.dumps(line.metadata)
    assert errors.expanded_alignment(magnet) == full
    path, _ = lattice_io.save_prepared_lattice(
        line, 'study.json.gz', dict(model='test', mode='z'), save_metadata={'tuning_errors': keep_errors})
    assert json.dumps(line.metadata) == before
    report = read_report(path.parent / 'FCCee_lattice_metadata_study.html')['']
    assert report['metadata']['tuning_errors']['magnets']['q']['alignment'] == full
    restored = xt.load(path)
    assert ('tuning_errors' in restored.metadata) == keep_errors
    if keep_errors:
        saved = restored.metadata['tuning_errors']['magnets']['q']
        assert saved['alignment'] == compact
        assert errors.expanded_alignment(saved) == full
    restored['on_error_alignment'] = 1.
    assert restored['q'].shift_x == draws['shift_x']
    assert restored['q'].rot_s_rad_no_frame == draws['rot_s_rad']


@pytest.mark.parametrize('keep_errors', [False, True])
def test_alignment_defaults_are_explicit_in_the_report_only(tmp_path, monkeypatch, keep_errors):
    monkeypatch.setattr(lattice_io, 'PROJECT_ROOT', tmp_path)
    line = xt.Line(elements={'q': xt.Quadrupole(length=1.)})
    mapping = {'Q': [dict(category='arc_quadrupole', elements=['q'])]}
    recipe = dict(TRUNCATION=2.5, MAGNET_MISALIGNMENT_ERRORS=[
        dict(name='arc_quadrupole', elements=['q'], axes=dict(shift_x=dict(random_sigma=150e-6))),
        dict(name='survey_offset', elements=['q'], axes=dict(shift_y=dict(systematic=-20e-6)))])
    samples = errors.sample_errors(line, recipe, mapping)
    errors.install_magnet_misalignment_errors(line, samples)
    expected = samples['magnets']['q']['alignment']
    compact = line.metadata['tuning_errors']['magnets']['q']['alignment']
    assert compact['shift_x'] == dict(definition=0, random=expected['shift_x']['random'])
    assert compact['shift_y'] == expected['shift_y']
    assert expected['shift_x']['name'] == 'arc_quadrupole' and expected['shift_x']['systematic'] == 0.

    path, _ = lattice_io.save_prepared_lattice(
        line, 'study.json.gz', dict(model='test', mode='z'), save_metadata={'tuning_errors': keep_errors})
    report = read_report(path.parent / 'FCCee_lattice_metadata_study.html')['']
    reported = report['metadata']['tuning_errors']['magnets']['q']['alignment']
    assert reported == expected
    assert list(reported['shift_x']) == list(expected['shift_x'])
    restored = xt.load(path)
    assert ('tuning_errors' in restored.metadata) == keep_errors
    if keep_errors:
        assert restored.metadata['tuning_errors']['magnets']['q']['alignment'] == compact
        assert errors.get_misalignment_error_summary(restored) == [
            dict(element_name='q', axis=axis, **term) for axis, term in expected.items()]
    assert set(compact['shift_x']) == {'definition', 'random'}
    restored['on_error_alignment'] = 1.
    assert restored['q'].shift_x == expected['shift_x']['random']
    assert restored['q'].shift_y == -20e-6


@pytest.mark.parametrize('keep_errors', [False, True])
@pytest.mark.parametrize('legacy', [False, True])
def test_bpm_prescription_is_shared_on_export(tmp_path, monkeypatch, keep_errors, legacy):
    monkeypatch.setattr(lattice_io, 'PROJECT_ROOT', tmp_path)
    line = xt.Line(elements={'q': xt.Quadrupole(length=1.), 'bpm_q': xt.Marker()})
    recipe = dict(TRUNCATION=2.5, BPM_READOUT_ERRORS=[
        dict(name='arc', elements=['q'], axes=dict(shift_x=dict(random_sigma=40e-6),
             shift_y=dict(random_sigma=20e-6, systematic=-2e-6), rot_s_rad=dict(random_sigma=500e-6)))])
    draws = errors.sample_errors(line, recipe, {}, seed=42)
    errors.install_bpm_readout_errors(line, draws)
    samples = line.metadata['tuning_errors']['bpm_samples']
    expected = dict(prescription_index=0, prescription_name='arc',
                    random={axis: term['random'] for axis, term in draws['bpm_samples']['bpm_q'].items()},
                    systematic={'shift_y': -2e-6})
    assert samples['bpm_q'] == expected
    full = errors.expanded_bpm_sample(expected)
    for axis, value in full.items():
        assert value == dict(definition=0, name='arc', systematic=-2e-6 if axis == 'shift_y' else 0.,
                             random=expected['random'][axis])
    variables = {'bpm_q': {axis: 'err_bpm_q_' + axis for axis in full}}
    assert 'bpm_alignment_variables' not in line.metadata['tuning_errors']
    if legacy:
        samples['bpm_q'] = full
        line.metadata['tuning_errors']['bpm_alignment_variables'] = variables
    before = json.dumps(line.metadata)
    path, _ = lattice_io.save_prepared_lattice(
        line, 'study.json.gz', dict(model='test', mode='z'), save_metadata={'tuning_errors': keep_errors})
    assert samples['bpm_q'] == (full if legacy else expected)
    assert json.dumps(line.metadata) == before
    report = read_report(path.parent / 'FCCee_lattice_metadata_study.html')['']
    assert report['metadata']['tuning_errors']['bpm_samples']['bpm_q'] == expected
    assert report['metadata']['tuning_errors']['bpm_alignment_variables'] == variables
    loaded = xt.load(path)
    assert ('tuning_errors' in loaded.metadata) == keep_errors
    assert 'bpm_alignment_variables' not in loaded.metadata.get('tuning_errors', {})
    assert errors.get_bpm_alignment_variables(loaded) == (variables if keep_errors else {})
    loaded['on_error_bpm'] = 1.
    for axis, value in full.items():
        assert loaded['err_bpm_q_' + axis] == value['systematic'] + value['random']
    if keep_errors:
        stored = loaded.metadata['tuning_errors']['bpm_samples']
        assert stored['bpm_q'] == expected
        errors.install_errors(loaded, recipe, {}, seed=43)
        assert errors.get_bpm_alignment_variables(loaded) == variables
        assert 'bpm_alignment_variables' not in loaded.metadata['tuning_errors']
        for axis, value in full.items():
            first, second = stored['bpm_q'][axis]['contributions']
            assert first == value and second['seed'] == 43


def test_bpm_export_keeps_custom_and_survey_only_connections(tmp_path, monkeypatch):
    monkeypatch.setattr(lattice_io, 'PROJECT_ROOT', tmp_path)
    line = xt.Line(elements={'q': xt.Quadrupole(length=1.), 'bpm_q': xt.Marker(),
                             'r': xt.Quadrupole(length=1.), 'bpm_r': xt.Marker(), 'bpm_s': xt.Marker()})
    recipe = dict(TRUNCATION=2.5, BPM_READOUT_ERRORS=[
        dict(elements=['q', 'r'], axes=dict(shift_x=dict(systematic=5e-6)))])
    errors.install_errors(line, recipe, {})
    line['custom_x'] = 7e-6
    line['err_bpm_s_shift_y'] = 9e-6
    extra = {'bpm_r': {'shift_x': 'custom_x'}, 'bpm_s': {'shift_y': 'err_bpm_s_shift_y'}}
    full = {'bpm_q': {'shift_x': 'err_bpm_q_shift_x'}, **extra}
    line.metadata['tuning_errors']['bpm_alignment_variables'] = full
    path, _ = lattice_io.save_prepared_lattice(line, 'study.json.gz', dict(model='test', mode='z'))
    report = read_report(path.parent / 'FCCee_lattice_metadata_study.html')['']
    assert report['metadata']['tuning_errors']['bpm_alignment_variables'] == full
    assert line.metadata['tuning_errors']['bpm_alignment_variables'] == full
    loaded = xt.load(path)
    assert loaded.metadata['tuning_errors']['bpm_alignment_variables'] == extra
    assert errors.get_bpm_alignment_variables(loaded) == full
    loaded['on_error_bpm'] = 1.
    assert errors.get_bpm_alignment(loaded) == {
        'bpm_q': {'shift_x': 5e-6}, 'bpm_r': {'shift_x': 7e-6}, 'bpm_s': {'shift_y': 9e-6}}
    errors.install_errors(loaded, recipe, {}, seed=93)
    assert loaded['err_bpm_q_shift_x'] == pytest.approx(10e-6)
    assert loaded['custom_x'] == pytest.approx(12e-6)
    assert errors.get_bpm_alignment_variables(loaded) == full


@pytest.mark.parametrize('keep_knobs', [False, True])
def test_magnet_lists_are_only_in_the_report(model_input, tmp_path, monkeypatch, keep_knobs):
    monkeypatch.setattr(lattice_io, 'PROJECT_ROOT', tmp_path)
    ns = run_loading_cells(LOCAL_MODEL=model_input)
    run_cells(ns, 4, 'local circuits', 6)
    line = ns['line']
    line.append('hcor_qf2a.0', xt.Multipole(knl=[0.]))
    run_cells(ns, 8)
    records = line.metadata['correction_knobs']
    for group in [records['orbit']['x'], records['orbit']['y'], records['optics'],
                  records['coupling'], records['second_order_chrom']]:
        assert not {'correctors', 'quadrupoles', 'magnet_groups',
                    'element_groups', 'quadrupole_groups'}.intersection(group)
    path, _ = lattice_io.save_prepared_lattice(
        line, 'study.json.gz', dict(model=ns['MODEL'], mode=ns['MODE']),
        save_metadata={'correction_knobs': keep_knobs})
    loaded = xt.load(path, with_progress=False)
    assert ('correction_knobs' in loaded.metadata) == keep_knobs
    report = read_report(path.parent / 'FCCee_lattice_metadata_study.html')['']
    assert report['metadata'] == line.metadata
    rows = report['connections']
    assert dict(rows['orbit'])['orbit_corr_hcor_qf2a.0_x'] == ['hcor_qf2a.0']
    assert dict(rows['optics'])['dk1_corr_optics_qf2a.0'] == ['qf2a.0']
    assert dict(rows['coupling'])['dk1sl_coupling_sf1a.0'] == ['sf1a.0']
    assert 'qf2a.0' in dict(rows['second_order_chrom'])['dko_arc_f']
    if keep_knobs:
        assert loaded.metadata['correction_knobs'] == records
        assert lattice_io.metadata_report.magnet_connections(loaded) == lattice_io.metadata_report.magnet_connections(line)


@pytest.mark.parametrize('collisions', [False, True])
@pytest.mark.parametrize('separate_files', [False, True])
def test_save_both_beams_with_their_own_parameters(tmp_path, monkeypatch, collisions, separate_files):
    monkeypatch.setattr(lattice_io, 'PROJECT_ROOT', tmp_path)
    monkeypatch.setattr(lattice_io, 'MODEL_DEFINITIONS_ROOT', tmp_path / 'definitions')
    ns = settings_namespace()
    matched = dict(rf_cavities=['rf'], rf_frequency=400e6, rf_voltage=150e6, bunch_length=.01)
    electron = dict(matched, bunch_length=.02)
    electron_file = tmp_path / 'electron.json'
    ns.update(BEAM='both', BEAM_BEAM=dict(collisions=collisions), line_name='z_p', opposing_beam_line_name='z_e',
              opposing_beam='e', model_path=tmp_path / ('positron.json' if separate_files else 'fccee.json'),
              opposing_beam_input_files=(electron_file, None) if separate_files else None,
              strengths_path=None if separate_files else tmp_path / 'optics_z.json',
              matched_beam_parameters=matched, opposing_beam_parameters=electron)
    for key, charge in [('line', 1), ('opposing_beam_line', -1)]:
        ring = xt.Line(elements={'ip': xt.Marker()})
        ring.metadata['tuning_errors'] = {'seed': 10 + charge}
        ring.particle_ref = xt.Particles(q0=charge, mass0=xt.ELECTRON_MASS_EV, p0c=45.6e9)
        if collisions:
            ring.append('beambeam_ip', beam_beam_lens(0.))
        ns[key] = ring

    def ramp(line, parameters, settings, **kwargs):
        return None, dict(beam_beam_strength=.7, beam_parameters=dict(parameters, bunch_length=.012),
                          opposing_beam_parameters=dict(electron, bunch_length=.023))

    monkeypatch.setattr(ns['beam_beam'], 'ramp_lenses', ramp)
    ns['inputs'] = lattice_io.LatticeInputs(
        'p', 'z_p', ns['model_path'], ns['strengths_path'], 'z_e', ns['opposing_beam_input_files'])
    run_cells(ns, 4)
    lattice_io.write_yaml(ns['circuits_path'], {})
    lattice_io.write_yaml(ns['opposing_beam_circuits_path'], {})
    ns['SAVE_METADATA']['tuning_errors'] = False
    run_cells(ns, 'local circuits', 16, 18)
    report = read_report(ns['metadata_path'])
    assert set(report) == {'p', 'e'}
    for beam, other, charge, own_file, other_file, length in [
            ('p', 'e', 1, 'positron.json', 'electron.json', .012 if collisions else .01),
            ('e', 'p', -1, 'electron.json', 'positron.json', .023 if collisions else .02)]:
        lattice, parameters = ns['saved_paths'][beam]
        assert lattice.name == f'prepared_lattice_{beam}.json.gz'
        assert parameters.name == f'prepared_machine_parameters_{beam}.yaml'
        restored = xt.load(lattice)
        assert restored.particle_ref.q0 == charge
        assert 'tuning_errors' not in restored.metadata
        assert report[beam]['metadata']['tuning_errors'] == {'seed': 10 + charge}
        info = lattice_io.read_yaml(parameters)
        assert info['line_name'] == f'z_{beam}'
        if separate_files:
            assert info['input_files']['lattice'] == own_file and info['input_files']['partner_lattice'] == other_file
            assert 'strengths' not in info['input_files']
        else:
            assert info['input_files']['lattice'] == 'fccee.json'
            assert info['input_files']['strengths'] == 'optics_z.json'
            assert 'partner_lattice' not in info['input_files']
        catalogue = ns['circuits'].circuit_catalogue_path(ns['MODEL'], 'z', beam)
        assert info['input_files']['circuits'].endswith(catalogue.name)
        assert info['beam_parameters']['bunch_length'] == length
        if collisions:
            assert info['matched_beam_parameters']['bunch_length'] == {'p': .01, 'e': .02}[beam]
            assert info['beam_beam']['opposing_beam'] == f'z_{other}'
            assert info['beam_beam']['saved_lens_strengths'] == {'beambeam_ip': 0.}
        else:
            assert info['beam_beam']['collisions'] is False


@pytest.mark.parametrize('failed_file', ['study_e.json', 'FCCee_lattice_metadata_study.html'])
def test_failed_save_restores_both_beams_and_report(tmp_path, monkeypatch, failed_file):
    monkeypatch.setattr(lattice_io, 'PROJECT_ROOT', tmp_path)
    record = dict(model='model', mode='z', beam_parameters={})
    line = xt.Line(elements={'ip': xt.Marker()})
    outputs = {beam: (line, dict(record, line_name=beam)) for beam in ('p', 'e')}
    paths = lattice_io.save_prepared_lattices('study.json', outputs)
    previous = {path: path.read_bytes() for path in paths['p'][0].parent.iterdir()}
    replace = Path.replace

    def fail_last_file(source, target):
        if target.name == failed_file:
            raise OSError('failed to publish output')
        return replace(source, target)

    line.metadata['revision'] = 2
    for _, params in outputs.values():
        params['revision'] = 2
    monkeypatch.setattr(Path, 'replace', fail_last_file)
    with pytest.raises(OSError, match='failed to publish output'):
        lattice_io.save_prepared_lattices('study.json', outputs)
    assert {path: path.read_bytes() for path in paths['p'][0].parent.iterdir()} == previous


def test_save_reads_current_lens_strengths_once(tmp_path, monkeypatch):
    monkeypatch.setattr(lattice_io, 'PROJECT_ROOT', tmp_path)
    line = xt.Line(elements={'bb_ipa': beam_beam_lens(.4), 'bb_ipd': beam_beam_lens(0.)})
    read_strengths = Mock(wraps=lattice_io.lens_strengths)
    monkeypatch.setattr(lattice_io, 'lens_strengths', read_strengths)
    parameters = dict(model='model', mode='z', beam_beam=dict(collisions=True, ramp_strength=.7))

    # An interactive caller may reuse a summary and change the lenses before saving again.
    parameters['beam_beam']['saved_lens_strengths'] = {'bb_ipa': .4, 'bb_ipd': 0.}
    line['bb_ipa'].scale_strength = 0.
    line['bb_ipd'].scale_strength = .25
    lattice, info = lattice_io.save_prepared_lattice(line, 'study.json', parameters)

    read_strengths.assert_called_once_with(line)
    expected = {'bb_ipa': 0., 'bb_ipd': .25}
    restored = xt.load(lattice)
    assert {name: restored[name].scale_strength for name in expected} == expected
    assert lattice_io.read_yaml(info)['beam_beam'] == dict(
        collisions=True, ramp_strength=.7, saved_lens_strengths=expected)
    assert parameters['beam_beam']['saved_lens_strengths'] == {'bb_ipa': .4, 'bb_ipd': 0.}


def test_separate_studies_keep_their_machine_parameters(tmp_path, monkeypatch):
    monkeypatch.setattr(lattice_io, 'PROJECT_ROOT', tmp_path)
    line = xt.Line(elements={'ip': xt.Marker()})
    studies = [
        ('prepared_lattice.json', 'prepared_machine_parameters.yaml', .01),
        ('study.v1.json', 'prepared_machine_parameters_study.v1.yaml', .02),
        ('study.v2.json', 'prepared_machine_parameters_study.v2.yaml', .03),
    ]
    folder = tmp_path / 'prepared_lattices' / 'model' / 'z'
    for filename, _, length in studies:
        params = dict(model='model', mode='z', beam_parameters={'bunch_length': length})
        lattice_io.save_prepared_lattice(line, filename, params)
    for filename, parameters_name, length in studies:
        assert (folder / filename).is_file()
        assert lattice_io.read_yaml(folder / parameters_name)['beam_parameters']['bunch_length'] == length


def test_failed_resave_preserves_previous_pair(tmp_path, monkeypatch):
    monkeypatch.setattr(lattice_io, 'PROJECT_ROOT', tmp_path)
    params = dict(model='model', mode='z', beam_parameters={'bunch_length': .01})
    line = xt.Line(elements={'ip': xt.Marker()})
    lattice, info = lattice_io.save_prepared_lattice(line, 'study.json', params)
    saved = lattice.read_bytes(), info.read_bytes()

    def failed_write(line, path, **kwargs):
        path.write_text('{')
        raise OSError('interrupted write')

    params['beam_parameters']['bunch_length'] = .02
    with monkeypatch.context() as patch:
        patch.setattr(lattice_io, 'save_lattice', failed_write)
        with pytest.raises(OSError, match='interrupted write'):
            lattice_io.save_prepared_lattice(line, 'study.json', params)
    assert (lattice.read_bytes(), info.read_bytes()) == saved
    lattice_io.save_prepared_lattice(line, 'study.json', params)
    assert yaml.safe_load(info.read_text())['beam_parameters']['bunch_length'] == .02


@pytest.mark.parametrize('existing_pair', [False, True])
def test_failed_json_replacement_keeps_outputs_consistent(tmp_path, monkeypatch, existing_pair):
    monkeypatch.setattr(lattice_io, 'PROJECT_ROOT', tmp_path)
    line = xt.Line(elements={'q': xt.Quadrupole(length=1., k1=.1)})
    params = dict(model='model', mode='z', beam_parameters={'bunch_length': .01})
    folder = tmp_path / 'prepared_lattices/model/z'
    previous = {}
    if existing_pair:
        lattice_io.save_prepared_lattice(line, 'study.json', params)
        previous = {path: path.read_bytes() for path in folder.iterdir()}

    replace = Path.replace

    def fail_json_replace(source, target):
        if target == folder / 'study.json':
            raise OSError('JSON replacement failed')
        return replace(source, target)

    line['q'].k1 = .2
    params['beam_parameters']['bunch_length'] = .02
    with monkeypatch.context() as patch:
        patch.setattr(Path, 'replace', fail_json_replace)
        with pytest.raises(OSError, match='JSON replacement failed'):
            lattice_io.save_prepared_lattice(line, 'study.json', params)

    assert {path: path.read_bytes() for path in folder.iterdir()} == previous
    lattice, info = lattice_io.save_prepared_lattice(line, 'study.json', params)
    assert xt.load(lattice)['q'].k1 == .2
    assert lattice_io.read_yaml(info)['beam_parameters']['bunch_length'] == .02
