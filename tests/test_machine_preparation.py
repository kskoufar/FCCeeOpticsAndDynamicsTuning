"""Native RF, tagged beam parameters and beam-beam lens installation."""

import numpy as np
import pytest
import yaml
from scipy.constants import c, e
import xpart as xp
import xtrack as xt

from shared import paths
from lattice_preparation import machine_parameters
from lattice_preparation.machine_parameters import get_machine_parameters, get_rf_cavities, get_selected_rf
from shared.paths import machine_parameters_input_path, read_yaml
from constructor_cells import run_beam_cells, run_cells, settings_namespace


model = 'LCC_108.4.0'

beam_beam_settings = dict(
    ips=['ipa', 'ipd', 'ipg', 'ipj'],
    half_xing_angle=15e-3,
    xing_plane=0,
    num_slices=251,
    beamstrahlung_on=True,
    binning_mode='unicharge',
    final_strength=0.,
)


def test_rf_frequency_from_harmonic_and_voltage_sum(temp_context_default_func):
    line = xt.Line(elements={
        'drift': xt.Drift(length=100.),
        'rf_a': xt.Cavity(harmonic=200., voltage=3e6),
        'rf_b': xt.Cavity(harmonic=200., voltage=4e6),
        'rf_2': xt.Cavity(harmonic=400., voltage=9e6),
    })
    line.particle_ref = xp.Particles(p0c=45.6e9, mass0=xp.ELECTRON_MASS_EV, q0=1.)
    frequency = 200 * float(line.particle_ref.beta0[0]) * c / 100.
    systems = dict(fundamental=dict(frequency=frequency, tolerance=1.),
                   harmonic=dict(frequency=2 * frequency, tolerance=1.))
    rf = get_rf_cavities(line, line.get_length(), systems)
    assert rf['fundamental']['names'] == ['rf_a', 'rf_b']
    assert rf['fundamental']['voltage'] == 7e6
    assert rf['harmonic']['voltage'] == 9e6
    # Two cavities at the same frequency can specify it in Hz or by harmonic number.
    line['rf_b'].harmonic = 0.
    line['rf_b'].frequency = frequency
    assert get_selected_rf(line, ['rf_a', 'rf_b'], 100.) == dict(frequency=frequency, voltage=7e6)
    with pytest.raises(ValueError, match='rf_a.*rf_2'):
        get_selected_rf(line, ['rf_a', 'rf_2'], 100.)
    with pytest.raises(ValueError, match='at least one cavity'):
        get_selected_rf(line, [], 100.)


class generator_twiss:
    ip_names = ('ipa', 'ipd', 'ipg', 'ipj')
    eq_gemitt_x = 7e-10
    energy_loss = 35e6
    momentum_compaction_factor = 1.5e-5
    line_length = 90658.728
    s = np.array([0., line_length])
    qs = .03
    qx, qy, dqx, dqy = 398.16, 398.20, 6.5, 8.
    damping_constants_turns = np.array([1e-4, 1e-4, 2e-4])
    rad_int_i2, rad_int_i4 = 1., .001
    betx = (.10, .12, .14, .16)
    bety = (.001, .002, .003, .004)

    def __getitem__(self, key):
        column, name = key
        ip = self.ip_names.index(name)
        return getattr(self, column)[ip]


@pytest.mark.parametrize('collisions', [True, False])
def test_beam_generator_energy_emittance_and_power_conventions(temp_context_default_func, collisions):
    line = xt.Line(elements={'rf': xt.Cavity(voltage=150e6, frequency=600e6)})
    line.particle_ref = xp.Particles(energy0=45.6e9, mass0=xp.ELECTRON_MASS_EV, q0=1.)
    reference = get_machine_parameters(line, generator_twiss(), model, 'z', dict(beam_beam_settings, collisions=collisions),
                                      collision_ips=generator_twiss.ip_names)
    assert reference['energy'] == pytest.approx(45.6e9)
    assert reference['energy_loss_per_turn'] == pytest.approx(35e6)
    assert reference['normalized_emittance_x'] == pytest.approx(
        reference['emittance_x'] * line.particle_ref.gamma0[0] * line.particle_ref.beta0[0])
    power = (reference['bunches_per_beam'] * reference['bunch_population']
             * 35e6 * c / 90658.728 * e)
    assert power == pytest.approx(45e6)
    assert reference['beambeam_tuneshift_y'] <= .09 * (1 + 1e-10)
    assert reference['beamstrahlung_model'] == 'nohg_nocw'
    # A bracketed equilibrium solve for these optics with no extra Z lengthening.
    assert reference['bunch_length_bs'] == pytest.approx(.01216304986, rel=1e-7)
    assert reference['energy_spread_bs'] == pytest.approx(.00209186688, rel=1e-7)
    assert reference['bunch_length_bs'] > reference['bunch_length_sr'] > 0
    state = 'bs' if collisions else 'sr'
    assert reference['bunch_length'] == reference[f'bunch_length_{state}']
    assert reference['energy_spread'] == reference[f'energy_spread_{state}']


def test_rf_sum_uses_all_lattice_frequencies_and_counts_each_passage(temp_context_default_func):
    twiss = generator_twiss()
    line = xt.Line(elements={'rf': xt.Cavity(frequency=400.7e6, voltage=75e6),
                             'high': xt.Cavity(frequency=800e6, voltage=60e6),
                             'nearby': xt.Cavity(frequency=800e6 - .25, voltage=-10e6),
                             'other': xt.Cavity(frequency=1.3e9, voltage=30e6),
                             'unused': xt.Cavity()},
                   element_names=['other', 'rf', 'high', 'nearby', 'unused', 'rf'])
    line.particle_ref = xp.Particles(energy0=45.6e9, mass0=xp.ELECTRON_MASS_EV, q0=1.)
    beam = get_machine_parameters(line, twiss, model, 'z', beam_beam_settings, collision_ips=twiss.ip_names)
    assert beam['rf_cavities'] == ['other', 'rf', 'high', 'nearby', 'rf']
    assert beam['rf_voltage'] == 30e6 + 75e6 + 60e6 - 10e6 + 75e6
    assert beam['rf_frequency'] == 600e6 and beam['rf_harmonic'] == 181440
    groups = beam['rf_by_frequency']
    assert {f for f, group in groups.items() if group['selected']} == {400.7e6, 800e6, 800e6 - .25, 1.3e9}
    assert groups[400.7e6] == dict(names=['rf', 'rf'], voltage=150e6, selected=True)
    assert groups[0.] == dict(names=['unused'], voltage=0., selected=False)


def test_108_operating_point_does_not_limit_lattice_frequencies(temp_context_default_func):
    twiss = generator_twiss()
    line = xt.Line(elements={'rf400': xt.Cavity(frequency=400e6, voltage=80e6),
                             'rf600': xt.Cavity(harmonic=181440, voltage=75e6),
                             'trim': xt.Cavity(frequency=600e6, voltage=-5e6),
                             'rf800': xt.Cavity(frequency=800e6, voltage=60e6)},
                   element_names=['rf400', 'rf600', 'trim', 'rf800', 'rf600'])
    line.particle_ref = xp.Particles(energy0=45.6e9, mass0=xp.ELECTRON_MASS_EV, q0=1.)
    beam = get_machine_parameters(line, twiss, 'LCC_108.4.0', 'z', beam_beam_settings, collision_ips=twiss.ip_names)
    assert beam['rf_cavities'] == ['rf400', 'rf600', 'trim', 'rf800', 'rf600']
    assert beam['rf_voltage'] == 285e6
    assert beam['rf_frequency'] == 600e6 and beam['rf_harmonic'] == 181440


@pytest.mark.parametrize('use_harmonic', [True, False])
def test_constructor_beam_cells_use_selected_rf_and_four_ip_means_without_changing_the_line(
        temp_context_default_func, capsys, use_harmonic):
    twiss = generator_twiss()
    twiss.ip_names = ['collision_a', 'collision_b', 'collision_c', 'collision_d']
    line = xt.Line(elements={
        'drift': xt.Drift(length=twiss.line_length),
        'rf_a': xt.Cavity(harmonic=121200., voltage=70e6),
        'rf_b': xt.Cavity(harmonic=121200., voltage=80e6),
        'rf_harmonic': xt.Cavity(harmonic=242400., voltage=20e6),
        'rf_second_cavity': xt.Cavity(harmonic=242400., voltage=40e6),
        'rf_other': xt.Cavity(frequency=600e6, voltage=900e6),
    })
    for ip in twiss.ip_names:
        for marker in ('end_ds_start_straight_' + ip, ip, 'end_straight_start_ds_' + ip):
            line.append(marker, xt.Marker())
    line.particle_ref = xp.Particles(energy0=45.6e9, mass0=xp.ELECTRON_MASS_EV, q0=1.)
    if not use_harmonic:
        frequency = 242400 * c * line.particle_ref.beta0[0] / twiss.line_length
        line['rf_second_cavity'].harmonic = 0.
        line['rf_second_cavity'].frequency = np.nextafter(frequency, np.inf)
    line['on_error_field'] = 0.
    line.configure_radiation(model='mean')
    expected = line.to_dict()
    # Cell 6 saves the family mapping. This test ring has no magnets.
    expected['metadata']['magnets_by_family'] = {}

    namespace = run_beam_cells(line, twiss, model=model, beam_beam_settings=dict(beam_beam_settings, ips=twiss.ip_names),
                               catalogue=dict(families={}, circuits={}, regions={}))
    reference = namespace['machine_parameters']
    assert reference['beta_star_ips'] == twiss.ip_names
    assert reference['rf_voltage'] == 1110e6
    assert reference['rf_frequency'] == 600e6
    assert reference['rf_harmonic'] == 181440
    assert reference['rf_cavities'] == ['rf_a', 'rf_b', 'rf_harmonic', 'rf_second_cavity', 'rf_other']
    groups = reference['rf_by_frequency']
    assert yaml.safe_load(yaml.safe_dump(groups)) == groups
    fundamental = next(group for group in groups.values() if 'rf_a' in group['names'])
    assert fundamental == dict(names=['rf_a', 'rf_b'], voltage=150e6, selected=True)
    second_harmonic = next(group for group in groups.values() if 'rf_harmonic' in group['names'])
    assert second_harmonic == dict(names=['rf_harmonic', 'rf_second_cavity'], voltage=60e6, selected=True)
    assert groups[600e6] == dict(names=['rf_other'], voltage=900e6, selected=True)
    assert reference['sr_power_per_beam'] == pytest.approx(45e6)
    assert reference['betastar_x'] == pytest.approx(.13)
    assert reference['betastar_y'] == pytest.approx(.0025)
    assert reference['emittance_x'] == twiss.eq_gemitt_x
    assert reference['beamstrahlung_factor'] == 1.0
    assert reference['beambeam_tuneshift_y'] <= .09 * 140 / 143.449594 * (1 + 1e-10)
    matched = generator_twiss()
    matched.ip_names = twiss.ip_names
    matched.eq_gemitt_x = 8e-10
    matched.bety = (.001, .002, .003, .008)
    namespace['tw_matched'] = matched
    run_cells(namespace, 14)
    assert namespace['initial_machine_parameters']['emittance_x'] == twiss.eq_gemitt_x
    assert namespace['machine_parameters']['emittance_x'] == matched.eq_gemitt_x
    for key in ('rf_voltage', 'rf_frequency', 'rf_harmonic', 'rf_cavities'):
        assert namespace['matched_beam_parameters'][key] == reference[key]
    assert namespace['machine_parameters']['betastar_y'] == pytest.approx(.0035)
    assert namespace['matched_beam_parameters']['beta_star_ips'] == twiss.ip_names
    assert np.isfinite(reference['bunch_length']) and reference['bunch_length'] > 0
    np.testing.assert_equal(line.to_dict(), expected)
    assert line._radiation_model == 'mean'
    output = capsys.readouterr().out
    assert 'Initial machine parameters' in output
    assert 'Matched machine parameters' not in output


def test_inconsistent_lattice_energy_and_number_of_ips(temp_context_default_func):
    line = xt.Line(elements=[])
    line.particle_ref = xp.Particles(energy0=80e9, mass0=xp.ELECTRON_MASS_EV, q0=1.)
    with pytest.raises(ValueError, match='Mode z expects'):
        get_machine_parameters(line, generator_twiss(), model, 'z', beam_beam_settings, collision_ips=generator_twiss.ip_names)
    line.particle_ref = xp.Particles(energy0=45.6e9, mass0=xp.ELECTRON_MASS_EV, q0=1.)
    with pytest.raises(ValueError, match='four collision IPs'):
        get_machine_parameters(line, generator_twiss(), model, 'z', dict(beam_beam_settings, ips=generator_twiss.ip_names[:3]))


def test_machine_parameters_reject_vertical_crossing(temp_context_default_func):
    line = xt.Line(elements={'rf': xt.Cavity(voltage=150e6, frequency=400e6)})
    line.particle_ref = xp.Particles(energy0=45.6e9, mass0=xp.ELECTRON_MASS_EV, q0=1.)
    with pytest.raises(ValueError, match='require horizontal crossing'):
        get_machine_parameters(line, generator_twiss(), model, 'z', dict(beam_beam_settings, xing_plane=np.pi/2),
                               collision_ips=generator_twiss.ip_names)


def test_get_machine_parameters_uses_custom_inputs_directly(monkeypatch):
    twiss = generator_twiss()
    line = xt.Line(elements={'rf': xt.Cavity(voltage=150e6, frequency=400e6)})
    line.particle_ref = xp.Particles(energy0=45.6e9, mass0=xp.ELECTRON_MASS_EV, q0=1.)
    inputs = read_yaml(machine_parameters_input_path(model, 'z'))
    inputs['mode_dict']['z']['number of bunches'] = 10_000

    def no_yaml(*args):
        pytest.fail('A supplied operating point should be used directly')

    monkeypatch.setattr(machine_parameters, 'prepare_beam_inputs', no_yaml)
    trial = get_machine_parameters(line, twiss, model, 'z', beam_beam_settings,
                                   collision_ips=twiss.ip_names, inputs=inputs)
    assert trial['bunches_per_beam'] == 10_000


def test_get_machine_parameters_reads_existing_yaml_once_per_call(tmp_path, monkeypatch, mocker):
    twiss = generator_twiss()
    line = xt.Line(elements={'rf': xt.Cavity(voltage=150e6, frequency=400e6)})
    line.particle_ref = xp.Particles(energy0=45.6e9, mass0=xp.ELECTRON_MASS_EV, q0=1.)
    inputs = read_yaml(machine_parameters_input_path(model, 'z'))
    monkeypatch.setattr(paths, 'model_definitions_root', tmp_path)
    path = machine_parameters_input_path(model, 'z')
    reads = mocker.spy(machine_parameters, 'read_yaml')

    for bunches in (10_000, 11_000):
        inputs['mode_dict']['z']['number of bunches'] = bunches
        paths.write_yaml(path, inputs)
        beam = get_machine_parameters(line, twiss, model, 'z', beam_beam_settings, collision_ips=twiss.ip_names)
        reads.assert_called_once_with(path)
        assert beam['bunches_per_beam'] == bunches
        reads.reset_mock()


@pytest.mark.parametrize('tag, nominal_frequency, harmonic', [
    ('model-a', 400e6, 121200),
    ('model-b', 800e6, 242400),
])
def test_rf_frequency_and_harmonic_come_from_operating_point(temp_context_default_func, tag, nominal_frequency, harmonic):
    twiss = generator_twiss()
    line = xt.Line(elements={'rf_a': xt.Cavity(frequency=400e6, voltage=50e6),
                             'rf_b': xt.Cavity(frequency=800e6, voltage=90e6)},
                   element_names=['rf_a', 'rf_b', 'rf_a'])
    line.particle_ref = xp.Particles(energy0=120e9, mass0=xp.ELECTRON_MASS_EV, q0=1.)
    # Supply the H operating point in memory so testing another tag never installs its files.
    point = {'mode': 'h', 'energy': 120., 'coupling': .0006, 'number of bunches': 376,
             'rf_freq': nominal_frequency, 'h': harmonic, 'xi_y_max': .11 * 8 / 7.6669, 'bs_lengthening': 1.}
    beam = get_machine_parameters(line, twiss, tag, 'h', beam_beam_settings, collision_ips=twiss.ip_names,
                                 inputs={'mode_dict': {'h': point}})
    assert beam['rf_cavities'] == ['rf_a', 'rf_b', 'rf_a']
    assert beam['rf_voltage'] == 190e6
    assert beam['rf_by_frequency'] == {
        400e6: dict(names=['rf_a', 'rf_a'], voltage=100e6, selected=True),
        800e6: dict(names=['rf_b'], voltage=90e6, selected=True),
    }
    assert beam['rf_frequency'] == nominal_frequency
    assert beam['rf_harmonic'] == harmonic
    assert beam['beam_parameter_source'] == tag


@pytest.mark.parametrize('collisions', [False, True])
def test_constructor_installs_zero_strength_lenses_at_selected_ips(collisions, capsys):
    ips = ['collision_a', 'collision_b']
    elements = {}
    for ip in ips:
        elements['end_ds_start_straight_' + ip] = xt.Marker()
        elements[ip] = xt.Marker()
        elements['end_straight_start_ds_' + ip] = xt.Marker()
        elements['arc_' + ip] = xt.LineSegmentMap(length=50., qx=.15, qy=.16, betx=2., bety=3.,
                                                   longitudinal_mode='linear_fixed_qs', qs=.02, bets=1.)
    line = xt.Line(elements=elements)
    line.particle_ref = xp.Particles(p0c=45.6e9, mass0=xp.ELECTRON_MASS_EV, q0=1.)
    before = line.twiss(method='6d')
    beam = dict(normalized_emittance_x=2e-5, normalized_emittance_y=1e-7,
                bunch_length=.015, bunch_population=2e11)
    ns = settings_namespace()
    ns.update(line=line, matched_beam_parameters=beam, catalogue=dict(families={}, circuits={}, regions={}))
    ns['beam_beam_settings'].update(collisions=collisions, ips=ips[::-1])
    run_cells(ns, 6, 15)
    output = capsys.readouterr().out
    assert ('reversed-line approximation' in output) == collisions
    assert 'Beam-beam elements installed' not in output
    names = ns['beam_beam_elements']
    assert names == (['beambeam_collision_b', 'beambeam_collision_a'] if collisions else [])
    if not collisions:
        assert list(line.element_names) == list(elements)
    table = line.get_table()
    assert set(table.env_name[table.element_type == 'BeamBeamBiGaussian3D']) == set(names)
    for ip, name in zip(ns['beam_beam_settings']['ips'], names):
        assert table['s', name] == pytest.approx(table['s', ip], abs=1e-10)
        lens = line[name]
        assert lens.scale_strength == 0. and lens.other_beam_q0 == -1.
        assert lens.num_slices_other_beam == ns['beam_beam_settings']['num_slices']
        assert sum(lens.slices_other_beam_num_particles) == pytest.approx(beam['bunch_population'])
    after = line.twiss(method='6d')
    for tune in ('qx', 'qy', 'qs'):
        assert after[tune] == pytest.approx(before[tune], rel=0., abs=1e-8)
