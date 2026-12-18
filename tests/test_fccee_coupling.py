"""Independent sextupole trims preserve fields and the coupling response interface."""

import importlib
from pathlib import Path
from runpy import run_path

import numpy as np
import pytest
import xtrack as xt

from lattice_preparation.knobs import knob_magnet_groups


@pytest.fixture
def coupling_problem(monkeypatch, temp_context_default_func):
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[1]))
    from lattice_preparation.knobs import install_coupling_knobs as install
    line = xt.Line(elements={
        'sf.0': xt.Sextupole(length=1.),
        'sf.1': xt.Sextupole(length=3.),
        'sd': xt.Sextupole(length=2.),
        'q': xt.Quadrupole(length=1.)})
    line['family'] = .2
    line['existing_skew'] = .1
    for name in ('sf.0', 'sf.1', 'sd'):
        line.ref[name].k2 = line.ref['family']
    line.ref['sf.0'].ksl[1] = line.ref['existing_skew']
    return install, line


def test_coupling_trims_preserve_fields_and_act_independently(coupling_problem, tmp_path):
    install, line = coupling_problem
    knobs = install(line)
    assert knobs == ['dk1sl_coupling_sf.0', 'dk1sl_coupling_sf.1', 'dk1sl_coupling_sd']
    assert 'tuning_errors' not in line.metadata
    record = line.metadata['correction_knobs']['coupling']
    assert 'magnet_groups' not in record
    assert knob_magnet_groups(line, record) == [['sf.0'], ['sf.1'], ['sd']]
    assert line.metadata['correction_knobs']['coupling']['units'] == 'm^-1'
    assert line['on_coupling_corr'] == 1.
    np.testing.assert_array_equal(line.get(knobs), [0., 0., 0.])
    line.set(knobs, [.4, -.2, .3])
    np.testing.assert_allclose([line[name].ksl[1] for name in ('sf.0', 'sf.1', 'sd')],
                               [.5, -.2, .3])
    line['family'] = 0.
    assert line['sf.0'].k2 == 0.
    assert line['sf.0'].ksl[1] == pytest.approx(.5)
    line['family'] = .2
    assert line['sf.0'].k2 == pytest.approx(.2)
    line['existing_skew'] = .3
    assert line['sf.0'].ksl[1] == pytest.approx(.7)
    line['on_coupling_corr'] = 0.
    np.testing.assert_allclose([line[name].ksl[1] for name in ('sf.0', 'sf.1', 'sd')],
                               [.3, 0., 0.])

    path = tmp_path / 'coupling_controls.json'
    line.to_json(path)
    loaded = xt.load(path, with_progress=False)
    assert loaded.metadata == line.metadata
    assert list(loaded.element_names) == list(line.element_names)
    loaded['on_coupling_corr'] = 1.
    loaded['existing_skew'] = .5
    loaded[knobs[0]] = .2
    assert loaded['sf.0'].ksl[1] == pytest.approx(.7)
    assert loaded['sf.1'].ksl[1] == pytest.approx(-.2)
    assert loaded['sf.0'].k2 == pytest.approx(.2)


@pytest.mark.parametrize('round_trip', [False, True])
def test_coupling_installer_recognizes_wiring(coupling_problem, tmp_path, round_trip):
    install, line = coupling_problem
    line['on_coupling_corr'] = 0.
    if round_trip:
        knobs = install(line)
        line.set(knobs, [.4, .2, -.2])
        line['on_coupling_corr'] = 0.
        line.to_json(tmp_path / 'line.json')
        line = xt.load(tmp_path / 'line.json')
    else:
        # A collision on the last knob must not partially install the first one.
        line['dk1sl_coupling_sd'] = -.2
    before = [line[name].ksl[1] for name in ('sf.0', 'sf.1', 'sd')]
    if round_trip:
        install(line)
    else:
        with pytest.raises(ValueError, match='dk1sl_coupling_sd'):
            install(line)
    assert line['on_coupling_corr'] == 0.
    assert line['dk1sl_coupling_sd'] == -.2
    np.testing.assert_array_equal(
        [line[name].ksl[1] for name in ('sf.0', 'sf.1', 'sd')], before)
    if not round_trip:
        assert 'dk1sl_coupling_sf.0' not in line.vars
        assert 'correction_knobs' not in line.metadata


def test_coupling_targets_match_response_in_observation_order(coupling_problem, monkeypatch):
    import xdeps as xd

    install, line = coupling_problem
    module = importlib.import_module('optics_tuning.corr_coupling')
    knobs = install(line)
    # The response has quantity blocks, while observations deliberately reverse table order.
    matrix = np.random.default_rng(42).normal(size=(10, 3))
    monkeypatch.setattr(module, 'skew_quadrupole_response',
                        lambda *args: (matrix.copy(), np.array([.5, 1., 2.])))

    def evaluate(co_guess=None, **kwargs):
        changes = matrix @ np.array(line.get(knobs))
        tw = xd.Table(dict(
            name=np.array(['sf.0', 'unused', 'sd']), particle_on_co=object(),
            completed_init='periodic', periodic=True,
            f1001=np.array([.1 + .2j, 10j, .3 + .4j]),
            f1010=np.array([.5 + .6j, 20j, .7 + .8j]),
            dy=np.array([.01, 30., .02])), col_names=['name', 'f1001', 'f1010', 'dy'])
        tw.f1001[[2, 0]] += changes[:2] + 1j * changes[2:4]
        tw.f1010[[2, 0]] += changes[4:6] + 1j * changes[6:8]
        tw.dy[[2, 0]] += changes[8:]
        return tw

    reference = evaluate()
    monkeypatch.setattr(line, 'twiss', evaluate)
    opt = module.build_coupling_corr_optimizer(
        line, reference, observation_names=['sd', 'sf.0'], ip_names=['sd'],
        log=lambda *args: None)
    assert opt.action_twiss.line is line
    assert all(target.action is opt.action_twiss for target in opt.targets)
    assert opt.action_twiss.kwargs['method'] == '4d'
    assert opt.action_twiss.kwargs['chrom'] is False
    assert not opt.action_twiss.allow_twiss_failure
    expected = matrix[[0, 2, 4, 6, 8, 1, 3, 5, 7, 9]]
    np.testing.assert_array_equal(opt.response.matrix, expected)
    settings = opt.settings
    np.testing.assert_allclose([target.weight for target in opt.targets],
        np.array([settings.coupling_ip_weight] * 4
                 + [settings.dispersion_weight * settings.coupling_ip_weight
                    * settings.dispersion_rms_tol / settings.dispersion_ip_tol]
                 + [1.] * 4 + [settings.dispersion_weight]) / np.sqrt(2))
    errors = np.array([.002, -.001, .003])
    line.set(knobs, errors)
    tw = evaluate()
    status = opt.target_status(ret=True, action_results=[tw])
    np.testing.assert_allclose(status.residue, expected @ errors)
    opt.run_lstsq(action_results=[tw])
    np.testing.assert_allclose(line.get(knobs), 0., atol=1e-14)


def test_weighted_pair_responses_follow_both_magnets(temp_context_default_func):
    """Compare signed, shared skew and orbit commands to bipolar Twiss measurements."""
    from lattice_preparation import knobs
    from optics_tuning.corr_coupling import build_coupling_corr_optimizer
    from optics_tuning.corr_orbit import build_orbit_corr_optimizer

    env = xt.Environment(particle_ref=xt.Particles(p0c=45.6e9))
    names = []
    for cell in range(8):
        for side, strength in [('f', .49), ('d', -.47)]:
            label = f'{side}{cell}'
            names.extend([
                env.new(f'q{label}', xt.Quadrupole, length=.4, k1=strength),
                env.new(f's{label}', xt.Sextupole, length=.1),
                env.new(f'h{label}', xt.Multipole, knl=[0.]),
                env.new(f'b{label}', xt.Bend, length=1., angle=.02),
                env.new(f'd{label}', xt.Drift, length=1.)])
    line = env.new_line(components=names)
    for section, command, elements, field in [
            ('ORBIT', 'steer', {'hf0': 1, 'hd2': -1}, 'knl[0]'),
            ('COUPLING', 'skew', {'sf0': 1, 'sd2': -1}, 'ksl[1]')]:
        target = dict(elements=elements, field=field, weight=dict(name=command + '_weight', value=1.))
        knobs.install_knobs(line, {section: dict(switch='enable_' + command,
            knobs=[dict(knob_name=command, targets=[target])])})
        line[command + '_weight'] = 1.8
        line['enable_' + command] = .7
    reference = line.twiss(method='4d', coupling_edw_teng=True)
    monitors = ['qd0', 'qf5']
    orbit = build_orbit_corr_optimizer(line, reference, plane='x', observation_names=monitors)
    coupling = build_coupling_corr_optimizer(line, reference, observation_names=monitors,
        ip_names=['qd0'], coupling_edw_teng=True, log=lambda *args: None)
    indices = reference.rows.indices[monitors]
    for command, optimizer in [('steer', orbit), ('skew', coupling)]:
        values = []
        for step in (1e-7, -1e-7):
            line[command] = step
            tw = line.twiss(method='4d', coupling_edw_teng=True)
            if command == 'steer':
                values.append(tw.x[indices])
            else:
                values.append(np.column_stack([tw.f1001.real, tw.f1001.imag,
                    tw.f1010.real, tw.f1010.imag, tw.dy])[indices].ravel())
        line[command] = 0.
        np.testing.assert_allclose(optimizer.response.matrix[:, 0], (values[0] - values[1]) / 2e-7,
                                   rtol=2e-3, atol=1e-5)
    line['skew_weight'], line['skew'] = 0., .001
    inactive = build_coupling_corr_optimizer(line, reference, observation_names=monitors,
        ip_names=['qd0'], coupling_edw_teng=True, log=lambda *args: None)
    np.testing.assert_array_equal(inactive.response.matrix, 0.)
    assert line['skew'] == .001
