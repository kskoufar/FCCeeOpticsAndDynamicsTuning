"""Exercise the constructor's save cell and reload the files it produces."""

from pathlib import Path
from unittest.mock import Mock

import numpy as np
import pytest
import xfields as xf
import xtrack as xt
import yaml

from constructor_cells import run_cells, settings_namespace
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
    ns.update(line=line, line_name='test_ring',
              model_path=tmp_path / 'local.json', circuits_path=root / 'circuits.yaml',
              knobs_path=root / 'fccee_z_knobs.yaml', errors_path=root / 'fccee_z_errors.yaml',
              magnet_bores_path=root / 'bores.yaml',
              magnet_bore_definitions={'BEAM_APERTURES': {}} if bores_loaded else None,
              machine_parameters=beam, matched_beam_parameters=matched,
              beam_beam_dynamic_parameters={'beam_beam_strength': .7} if collisions else None)
    ns['BEAM_BEAM']['collisions'] = collisions
    if collisions:
        ns['OUTPUT_FILE'] = 'study.v2.json'
    run_cells(ns, 19)
    folder = root / 'prepared_lattices' / ns['MODEL'] / ns['MODE']
    parameters_name = 'prepared_machine_parameters_study.v2.yaml' if collisions else 'prepared_machine_parameters.yaml'
    assert ns['lattice_path'] == folder / ns['OUTPUT_FILE']
    assert ns['parameters_path'] == folder / parameters_name
    assert set(folder.iterdir()) == {ns['lattice_path'], ns['parameters_path']}
    info = yaml.safe_load(ns['parameters_path'].read_text())
    assert info['input_files']['lattice'] == str(ns['model_path'])
    assert info['input_files']['knobs'] == 'fccee_z_knobs.yaml'
    assert info['input_files']['machine_parameters_input'] == (
        f"model_definitions/{ns['MODEL']}/{ns['MODE']}/machine_parameters/"
        f"fccee_{ns['MODE']}_machine_parameters_input.yaml")
    if bores_loaded:
        assert info['input_files']['magnet_bores'] == 'bores.yaml'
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
    assert info['beam_beam'] == dict(collisions=collisions, ramp_strength=.7 if collisions else None,
                                    saved_lens_strengths={'bb_ip': 0.} if collisions else {})
    restored = xt.load(ns['lattice_path'])
    if collisions:
        assert restored['bb_ip'].scale_strength == 0.
    assert restored['on_error_field'] == 0. and restored['q'].k1 == line['q'].k1
    restored['trim'] = .1
    assert restored['q'].k1 == .2


def test_save_disabled():
    # Skipping output requires no prepared line and touches no files.
    run_cells({'OUTPUT_FILE': None}, 19)


def test_save_reads_current_lens_strengths_once(tmp_path, monkeypatch):
    monkeypatch.setattr(lattice_io, 'PROJECT_ROOT', tmp_path)
    line = xt.Line(elements={'bb_ipa': beam_beam_lens(.4), 'bb_ipd': beam_beam_lens(0.)})
    read_strengths = Mock(wraps=lattice_io.lens_strengths)
    monkeypatch.setattr(lattice_io, 'lens_strengths', read_strengths)
    beam = dict(rf_cavities=['rf400'], rf_voltage=150e6, rf_frequency=400e6)
    parameters = lattice_io.build_run_parameters(
        line, beam, model='model', mode='z', line_name='ring', input_files={}, collisions=True,
        ramp={'beam_beam_strength': .7}, matched_beam_parameters=beam)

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
