"""Exercise the interim optics workflow and performance-observable paths."""

import ast
import importlib
from pathlib import Path
from runpy import run_module
import subprocess
import sys

import numpy as np
import pytest
import xtrack as xt


ROOT = Path(__file__).resolve().parents[1]


def test_correction_workflow_imports_from_project_root():
    command = [sys.executable, '-E', '-c', 'from optics_tuning.workflows.correction_workflow import FCCeeCorrection']
    result = subprocess.run(command, cwd=ROOT, capture_output=True, text=True, timeout=30)
    assert result.returncode == 0, result.stderr


def test_prepared_knob_handoff_help_without_loading_a_machine():
    command = [sys.executable, '-m', 'optics_tuning.workflows.001_install_correction_knobs', '--help']
    result = subprocess.run(command, cwd=ROOT, capture_output=True, text=True, timeout=30)
    assert result.returncode == 0, result.stderr
    assert '--input' in result.stdout and '--output' in result.stdout


def test_001_preserves_already_installed_controls(temp_context_default_func, tmp_path):
    line = xt.Line(elements=[xt.Multipole(knl=[0.])], element_names=['hcor_q'])
    values = dict(base_kick=2e-6, orbit_corr_hcor_q_x=3e-6,
                  on_orbit_corr=1., on_nonlinear=.7, on_error_bpm=.2,
                  on_corr_optics=.3, on_coupling_corr=.4, on_tune_corr=.5)
    line.vars.update(values)
    line.ref['hcor_q'].knl[0] = (
        -line.ref['base_kick'] - line.ref['on_orbit_corr'] * line.ref['orbit_corr_hcor_q_x'])
    line.metadata['correction_knobs'] = dict(
        orbit=dict(x=dict(knobs=['orbit_corr_hcor_q_x'], correctors=['hcor_q'], units='rad'),
                   y=dict(knobs=[], correctors=[], units='rad')),
        switches=dict(orbit='on_orbit_corr', nonlinear='on_nonlinear',
                      optics='on_corr_optics', coupling='on_coupling_corr',
                      tunes='on_tune_corr'))
    path = tmp_path / 'prepared_input.json'
    output = tmp_path / 'workflow_input.json'
    line.to_json(path)
    table = line.vars.get_table()
    before = dict(zip(table.name, table.value))

    command = [sys.executable, '-m', 'optics_tuning.workflows.001_install_correction_knobs',
               '--input', str(path), '--output', str(output)]
    result = subprocess.run(command, cwd=ROOT, capture_output=True, text=True, timeout=30)

    assert result.returncode == 0, result.stderr
    loaded = xt.load(output, with_progress=False)
    assert list(loaded.element_names) == list(line.element_names)
    table = loaded.vars.get_table()
    assert dict(zip(table.name, table.value)) == before
    assert loaded.metadata == line.metadata
    assert loaded['hcor_q'].knl[0] == pytest.approx(-5e-6)
    loaded['base_kick'] = 4e-6
    assert loaded['hcor_q'].knl[0] == pytest.approx(-7e-6)


def test_002_switches_off_radiation_before_reference(temp_context_default_func, monkeypatch, tmp_path):
    path = tmp_path / 'optics_tuning' / 'workflows' / 'fccee_z_lcc_correction_knobs.json'
    path.parent.mkdir(parents=True)
    line = xt.Line(elements={'bend': xt.Bend(length=1., angle=.02)})
    line.configure_radiation(model='mean')
    line.to_json(path)
    saved = path.read_bytes()

    def check_reference_line(line, **kwargs):
        assert line._radiation_model is None
        assert line['bend'].radiation_flag == 0
        raise StopIteration('Reference checked')

    monkeypatch.setattr('shared.paths.PROJECT_ROOT', tmp_path)
    monkeypatch.setattr('optics_tuning.workflows.correction_workflow.prepare_reference',
                        check_reference_line)
    with pytest.raises(StopIteration, match='Reference checked'):
        run_module('optics_tuning.workflows.002_correct')
    assert path.read_bytes() == saved


@pytest.mark.parametrize('name', [
    'optics_tuning.workflows.003_analyze_after_correction',
    'performance_observables.da_ma_6d',
])
def test_analysis_uses_the_existing_saved_machine_location(name, monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    analysis = importlib.import_module(name)
    assert analysis.INPUT == ROOT / 'response_api_class' / 'machine.json'
    assert analysis.OUTPUT_DIR.parent == ROOT / 'analysis'


@pytest.mark.parametrize('tune_mode,chroma_mode', [
    ('additive', 'additive'), ('scale', 'scale'),
    ('additive', 'scale'), ('scale', 'additive')])
@pytest.mark.parametrize('scan_fails', [False, True], ids=['success', 'scan_failure'])
def test_analysis_temporarily_restores_initial_controls_then_corrected_values(
        temp_context_default_func, monkeypatch, tune_mode, chroma_mode, scan_fails):
    env = xt.Environment()
    names = []
    for name, family, strength in [('qf', 'kqf2', .2), ('qd', 'kqd1', -.2)]:
        env[family] = strength
        env.new(name, xt.Quadrupole, length=1., k1=family)
        names.append(name)
    for family, strength in [('ksf1', .3), ('ksf2', .2), ('ksd1', -.3), ('ksd2', -.2)]:
        env[family] = strength
        name = family[1:]
        env.new(name, xt.Sextupole, length=.3, k2=family)
        names.append(name)
    line = env.new_line(components=names)
    from lattice_preparation import knobs
    knobs.install_nonlinear_switch(line)
    tune_knobs = knobs.install_tune_knobs(line, type=tune_mode)
    chroma_knobs = knobs.install_chromaticity_knobs(line, type=chroma_mode)
    line['on_error_bpm'] = 0.
    nominal_table = line.get_table(attr=True)
    nominal_fields = {key: nominal_table[key].copy() for key in ('k1l', 'k2l')}
    tune_initial = 1. if tune_mode == 'scale' else 0.
    chroma_initial = 1. if chroma_mode == 'scale' else 0.
    line.set(tune_knobs, [tune_initial + .006, tune_initial - .003])
    line.set(chroma_knobs, np.array([.02, -.01, .03, -.02]) + chroma_initial)
    line['on_error_bpm'], line['on_nonlinear'] = .8, .7
    for switch in ('on_tune_corr', 'on_chromaticity_corr'):
        if switch in line.vars:
            line[switch] = .4
    variables = line.vars.get_table()
    saved_values = dict(zip(variables.name, variables.value))
    corrected_table = line.get_table(attr=True)
    corrected_fields = {key: corrected_table[key].copy() for key in nominal_fields}
    calls = []

    def check_reference_state():
        assert line['on_error_bpm'] == 0. and line['on_nonlinear'] == 1.
        np.testing.assert_array_equal(line.get(tune_knobs), [tune_initial] * 2)
        np.testing.assert_array_equal(line.get(chroma_knobs), [chroma_initial] * 4)
        table = line.get_table(attr=True)
        for key, expected in nominal_fields.items():
            np.testing.assert_array_equal(table[key], expected)

    def twiss(**kwargs):
        check_reference_state()
        calls.append('twiss')
        return object()

    def scan(*args):
        check_reference_state()
        calls.append('scan')
        if scan_fails:
            raise RuntimeError('Reference scan failed')
        return None, None, None, None

    monkeypatch.setattr(line, 'twiss', twiss)
    analysis = importlib.import_module('optics_tuning.workflows.003_analyze_after_correction')
    source_path = Path(analysis.__file__)
    main = next(node for node in ast.parse(source_path.read_text()).body
                if isinstance(node, ast.FunctionDef) and node.name == 'main')

    def assignment_index(name):
        return next(i for i, node in enumerate(main.body)
                    if isinstance(node, ast.Assign) and isinstance(node.targets[0], ast.Name)
                    and node.targets[0].id == name)

    start, end = assignment_index('ideal_values'), assignment_index('bpm_names')
    saved = main.body[assignment_index('before')]
    reference_scan = next(node for node in main.body[start:] if isinstance(node, ast.Try))
    # Execute the actual settings/try/finally block, without unrelated momentum
    # scans, plots or output files. Assertions inspect physical family fields.
    block = ast.Module(body=main.body[start:end] + [saved, reference_scan], type_ignores=[])
    code = compile(block, str(source_path), 'exec')
    namespace = dict(line=line, settings={}, ideal_knob_settings=analysis.ideal_knob_settings,
                     CO_SEARCH_AT=analysis.CO_SEARCH_AT,
                     deltas=np.array([0.]), indices=np.array([0]), scan_momentum=scan)
    if scan_fails:
        with pytest.raises(RuntimeError, match='Reference scan failed'):
            exec(code, namespace)
    else:
        exec(code, namespace)
    assert calls == ['twiss', 'scan']
    variables = line.vars.get_table()
    assert dict(zip(variables.name, variables.value)) == saved_values
    table = line.get_table(attr=True)
    for key, expected in corrected_fields.items():
        np.testing.assert_array_equal(table[key], expected)
