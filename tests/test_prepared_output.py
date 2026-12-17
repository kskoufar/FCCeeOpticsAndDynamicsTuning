"""Exercise the constructor's save cell and reload the files it produces."""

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
    assert set(folder.iterdir()) == {ns['lattice_path'], ns['parameters_path']}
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
    run_cells(ns, 'local circuits', 16, 18)
    for beam, other, charge, own_file, other_file, length in [
            ('p', 'e', 1, 'positron.json', 'electron.json', .012 if collisions else .01),
            ('e', 'p', -1, 'electron.json', 'positron.json', .023 if collisions else .02)]:
        lattice, parameters = ns['saved_paths'][beam]
        assert lattice.name == f'prepared_lattice_{beam}.json.gz'
        assert parameters.name == f'prepared_machine_parameters_{beam}.yaml'
        assert xt.load(lattice).particle_ref.q0 == charge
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


def test_failed_electron_save_restores_both_beams(tmp_path, monkeypatch):
    monkeypatch.setattr(lattice_io, 'PROJECT_ROOT', tmp_path)
    record = dict(model='model', mode='z', beam_parameters={})
    line = xt.Line(elements={'ip': xt.Marker()})
    outputs = {beam: (line, dict(record, line_name=beam)) for beam in ('p', 'e')}
    paths = lattice_io.save_prepared_lattices('study.json', outputs)
    previous = {path: path.read_bytes() for pair in paths.values() for path in pair}
    replace = Path.replace

    def fail_last_file(source, target):
        if target == paths['e'][0]:
            raise OSError('failed to publish electron lattice')
        return replace(source, target)

    line.metadata['revision'] = 2
    for _, params in outputs.values():
        params['revision'] = 2
    monkeypatch.setattr(Path, 'replace', fail_last_file)
    with pytest.raises(OSError, match='electron lattice'):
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

    def failed_write(line, path):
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
        paths = lattice_io.save_prepared_lattice(line, 'study.json', params)
        previous = {path: path.read_bytes() for path in paths}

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
