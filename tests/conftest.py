import gc
from pathlib import Path
from shutil import copyfile
from tempfile import TemporaryDirectory

import pytest
import xobjects as xo
import xpart as xp
import xtrack as xt

import lattice_io
from error_records import mapping_for, original_error_definitions
from lattice_io import read_yaml, write_yaml


@pytest.fixture
def tmp_path(tmp_path_factory):
    """Remove this project's temporary test lattices and outputs after each test."""
    with TemporaryDirectory(dir=tmp_path_factory.getbasetemp()) as directory:
        yield Path(directory)


def assert_context_empty(context):
    """Assert that there are no active buffers in the given context.

    An active buffer is a buffer that has not been freed yet.
    """
    gc.collect()
    alive_buffer_count = len(context._buffers)
    if alive_buffer_count > 0:
        pytest.fail(f"There were {alive_buffer_count} active buffers after a "
                    f"test run, which points to a memory leak during the test "
                    f"session.")


@pytest.fixture(scope="function", autouse=True)
def cleanup(request):
    """Assert that there are no active buffers after each test run. If the test
    fails, then don't bother though.
    """
    tests_failed_before = request.session.testsfailed
    yield
    tests_failed_after = request.session.testsfailed
    test_did_fail = tests_failed_after > tests_failed_before
    if not test_did_fail:
        assert_context_empty(xo.context_default)


@pytest.fixture(scope="function")
def temp_context_default_func(mocker):
    """Temporarily set the default context to a new context in function scope.

    This is useful if a test uses a fixture that allocates buffers in the
    default context, and as a result the buffers are not freed after the test
    run. This context manager can be used to temporarily set the default
    context to a new context, which will have the effect of bypassing the
    default `cleanup` fixture.

    Unfortunately, due to the fact that pytest keeps the value yielded by a
    fixture in a cache longer than the duration of the test, we cannot
    assert_context_empty on the new temporary context here, as it will not
    yet be empty.
    """
    temp_context = xo.ContextCpu()
    mocker.patch.object(xo.typeutils, "context_default", temp_context)
    mocker.patch.object(xo, "context_default", temp_context)
    yield


@pytest.fixture
def model_input(tmp_path, monkeypatch, temp_context_default_func):
    """Create a small FCC-ee ring with its catalogue and recipes, and return the lattice path."""
    env = xt.Environment()
    elements = []
    for name, family, strength in [('qf2a.0', 'kqf2', .2), ('qd1a.0', 'kqd1', -.2)]:
        env[family] = strength
        env.new(name, xt.Quadrupole, length=1., k1=family)
        env.new('bpm_' + name, xt.Marker)
        elements.extend([name, 'bpm_' + name])
    for family, strength in [('ksf1', .3), ('ksf2', .2), ('ksd1', -.3), ('ksd2', -.2)]:
        env[family] = strength
        name = family[1:] + 'a.0'
        env.new(name, xt.Sextupole, length=.3, k2=family)
        elements.append(name)
    env.new('b', xt.Bend, length=1., k0=.01)
    elements.append('b')
    # Magnets lie in the arc; eight empty straights exercise the LCC classifier.
    for ip in ('ipa', 'ipb', 'ipd', 'ipf', 'ipg', 'iph', 'ipj', 'ipl'):
        for name, kind, settings in (
                ('end_ds_start_straight_' + ip, xt.Marker, {}),
                ('straight_' + ip, xt.Drift, {'length': 1.}),
                ('end_straight_start_ds_' + ip, xt.Marker, {}),
                ('arc_' + ip, xt.Drift, {'length': 1.})):
            env.new(name, kind, **settings)
            elements.append(name)
    line = env.new_line(components=elements, name='z_p')
    line.particle_ref = xp.Particles(p0c=45.6e9, mass0=xp.ELECTRON_MASS_EV, q0=1.)
    path = (tmp_path / 'model_definitions' / 'LCC_108.4.0'
            / 'z' / 'local_input' / 'test_ring.json')
    path.parent.mkdir(parents=True)
    env.to_json(path)

    # A temporary definition tree accompanies this synthetic lattice.
    definitions = (Path(__file__).resolve().parents[1] / 'model_definitions'
                   / 'LCC_108.4.0' / 'z')
    catalogue = dict(
        location_pattern=read_yaml(definitions / 'circuits/fccee_z_circuits_beam_1.yaml')['location_pattern'],
        families={'QF2A': ['qf2a.0'], 'QD1A': ['qd1a.0'],
                  'SF1A': ['sf1a.0'], 'SF2A': ['sf2a.0'],
                  'SD1A': ['sd1a.0'], 'SD2A': ['sd2a.0'], 'B': ['b']},
        circuits={}, regions={'ARC12': ['qf2a.0', 'qd1a.0', 'sf1a.0', 'sf2a.0',
                                       'sd1a.0', 'sd2a.0', 'b']}, individually_powered=['b'],
        source=dict(repository=lattice_io.CIRCUIT_REPOSITORY, ref='main',
                    file='LCC_108/FCC_Magnet_Report_z_beam_1.xlsx'))
    circuits_path = path.parent.parent / 'circuits' / 'fccee_z_circuits_beam_1.yaml'
    circuits_path.parent.mkdir()
    write_yaml(circuits_path, catalogue)
    for kind in ('knobs', 'errors'):
        source = definitions / kind / f'fccee_z_{kind}.yaml'
        target = path.parent.parent / kind / source.name
        target.parent.mkdir(parents=True)
        if kind == 'knobs':
            recipe = read_yaml(source)
            # The synthetic ring has no SDY or SFX magnets for the IP dispersion knobs.
            for section in ('IP_DY', 'IP_DPY', 'IP_F1001', 'IP_F1010', 'IP_WAIST'):
                recipe[section]['knobs'] = []
            # This single-line fixture has plain family variable names.
            for group in ('TUNE', 'CHROMATICITY', 'SECOND_ORDER_CHROMATICITY'):
                for command in recipe[group]['knobs']:
                    for selector in command['targets']:
                        for key, value in selector.items():
                            selector[key] = value.removesuffix('.{beam}')
            write_yaml(target, recipe)
        else:
            copyfile(source, target)
    source = definitions / 'circuits/fccee_z_magnet_bores.yaml'
    magnet_bore_definitions = read_yaml(source)
    # This synthetic ring puts its magnets in one wrapping interval.
    start, end = 'end_straight_start_ds_ipl', 'end_ds_start_straight_ipa'
    magnet_bore_definitions['REGION_BOUNDARIES'] = {
        'z_p': {'ARC12': [start, end]},
        'z_e': {'ARC12': [end, start]}}
    write_yaml(circuits_path.parent / source.name, magnet_bore_definitions)
    # Source-comparison cases use independent test data, not old model revisions.
    write_yaml(path.parent.parent / 'errors/original_errors.yaml', original_error_definitions())

    monkeypatch.setattr(lattice_io, 'MODEL_DEFINITIONS_ROOT', tmp_path / 'model_definitions')
    return path


@pytest.fixture
def error_families(model_input):
    """Read the catalogue families of the test ring."""
    path = model_input.parent.parent / 'circuits' / 'fccee_z_circuits_beam_1.yaml'
    return read_yaml(path)['families']


@pytest.fixture
def magnets_by_family(model_input):
    """Group magnets on the test ring using its catalogue and lattice sections."""
    line = xt.load(model_input, with_progress=False)['z_p']
    return mapping_for(line, model_input)
