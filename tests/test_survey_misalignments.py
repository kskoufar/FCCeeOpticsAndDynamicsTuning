"""Long-range survey errors preserve the design trajectory and existing local corrections."""

import subprocess

import numpy as np
import pytest
from scipy.spatial.transform import Rotation
import xtrack as xt

from lattice_preparation import errors


def write_seed(path, estimated, true):
    """Write Xsuite lab positions as a CERN punch file, with residuals in millimetres."""
    # CCS has vertical Z, and its horizontal X points opposite Xsuite's X.
    estimated = np.asarray(estimated)[:, [0, 2, 1]] * [-1, 1, 1]
    true = np.asarray(true)[:, [0, 2, 1]] * [-1, 1, 1]
    with path.open('w') as stream:
        for i, (position, delta) in enumerate(zip(estimated, 1000 * (estimated - true))):
            columns = [*position, *([0.] * 6), *delta]
            stream.write(f' FCC.WALL.{i} ' + ' '.join(f'{v:.12f}' for v in columns) + '\n')
    return path


wall_points = np.array([[-3., -2., -5.], [2., 2., -3.], [-3., .5, 6.], [3., -2., 8.]])


def test_published_seed_uses_pinned_version_and_stays_available_offline(tmp_path, monkeypatch):
    repo = tmp_path / 'networkSeeds'
    repo.mkdir()
    prefix = 'LT50+WIRE180'
    filename = f'{prefix}_seed7.coo'
    source = repo / 'data' / '5mmStudy' / prefix / filename
    source.parent.mkdir(parents=True)
    write_seed(source, wall_points, wall_points + [.001, 0., 0.])
    reviewed = source.read_bytes()

    def git(*args):
        return subprocess.check_output(
            ['git', '-c', 'user.name=Test', '-c', 'user.email=test@example.invalid',
             '-c', 'commit.gpgsign=false', *args], cwd=repo, text=True).strip()

    git('init', '-q')
    git('add', '.')
    git('commit', '-qm', 'Published seed')
    pinned = git('rev-parse', 'HEAD')
    write_seed(source, wall_points, wall_points + [.002, 0., 0.])
    git('commit', '-qam', 'Updated seed')
    monkeypatch.setattr(errors, 'survey_repository', repo.as_uri())
    monkeypatch.setattr(errors, 'survey_revision', pinned)

    folder = tmp_path / 'errors'
    cached = errors.get_survey_seed(folder, seed=7)
    assert cached == folder / filename
    assert cached.read_bytes() == reviewed

    monkeypatch.setattr(errors, 'survey_repository', (tmp_path / 'unavailable').as_uri())
    assert errors.get_survey_seed(folder, seed=7) == cached
    assert errors.get_survey_seed(folder, seed=source) == source
    assert cached.read_bytes() == reviewed


@pytest.mark.parametrize('beam, heading', [('unsuffixed', .015), ('p', .015), ('e', np.pi - .010)])
def test_survey_moves_bodies_in_six_dimensions_and_preserves_a_vertical_bend(tmp_path, beam, heading):
    line = xt.Line(elements={'ipa': xt.Marker(), 'q': xt.Quadrupole(length=2., k1=.2),
                             'vsei': xt.RBend(length_straight=1.5, angle=.05, rot_s_rad=-np.pi / 2)})
    if beam == 'unsuffixed':
        line['theta_cross'] = .03
    else:
        line.particle_ref = xt.Particles(p0c=45.6e9, mass0=xt.ELECTRON_MASS_EV,
                                         q0=1 if beam == 'p' else -1)
        line['theta_cross.p'] = .03
        line['theta_cross.e'] = .02  # Distinct angles expose selecting the wrong beam.
    survey_args = dict(element0='ipa', theta0=heading, include_element_frames=True)
    nominal = line.survey(**survey_args)
    rotation = Rotation.from_euler('xyz', [.001, -.003, .002]).as_matrix()
    displacement = np.array([.008, -.003, .002])
    seed = write_seed(tmp_path / 'rigid.coo', wall_points, wall_points @ rotation.T + displacement)
    record = errors.install_survey_misalignments(line, seed)
    assert record['theta0'] == pytest.approx(heading)

    assert line['on_error_survey'] == 0.
    np.testing.assert_array_equal(line.survey(**survey_args).XYZ_elem_start, nominal.XYZ_elem_start)
    line['on_error_survey'] = 1.
    placed = line.survey(**survey_args)
    np.testing.assert_array_equal(placed.XYZ, nominal.XYZ)
    assert line['vsei'].rot_s_rad == -np.pi / 2
    for name in ('q', 'vsei'):
        for end in ('elem_start', 'elem_end'):
            before = nominal.get_frame(name, which=end)
            after = placed.get_frame(name, which=end)
            np.testing.assert_allclose(after.XYZ, rotation @ before.XYZ + displacement, atol=1e-11, rtol=0.)
            np.testing.assert_allclose(after.E_matrix, rotation @ before.E_matrix, atol=1e-11, rtol=0.)

    line = xt.Line.from_dict(line.to_dict())
    errors.install_survey_misalignments(line, seed)
    assert line['on_error_survey'] == 1.
    np.testing.assert_allclose(line.survey(**survey_args).XYZ_elem_end, placed.XYZ_elem_end, atol=1e-12)
    errors.disable_error_families(line)
    assert line['on_error_survey'] == 0.
    np.testing.assert_array_equal(line.survey(**survey_args).XYZ_elem_start, nominal.XYZ_elem_start)


@pytest.mark.parametrize('survey_first', [False, True])
def test_bpm_follows_survey_at_its_own_position_once_and_retains_residuals(tmp_path, survey_first):
    line = xt.Line(elements={'ipa': xt.Marker(), 'q': xt.Quadrupole(length=1., k1=.3),
                             'd': xt.Drift(length=1.), 'bpm_q': xt.Marker()})
    line['theta_cross'] = 0.
    line['local_x'] = 80e-6
    line.ref['q'].shift_x = line.ref['local_x']
    roll = .002
    yaw = .001
    rotation = Rotation.from_euler('YXZ', [yaw, 0., roll]).as_matrix()
    displacement = np.array([.005, -.002, 0.])
    seed = write_seed(tmp_path / 'survey.coo', wall_points, wall_points @ rotation.T + displacement)
    if survey_first:
        errors.install_survey_misalignments(line, seed)
        line = xt.Line.from_dict(line.to_dict())
        assert 'bpm_q' in line.metadata['tuning_errors']['bpm_alignment_variables']
        survey_only = errors.get_bpm_alignment(line)['bpm_q']
        assert survey_only['shift_x'] == 0.
        assert survey_only['rot_s_rad'] == 0.
    definitions = dict(truncation=3., bpm_readout_errors=[dict(
        elements=['bpm_q'], axes=dict(shift_x=dict(systematic=20e-6),
                                      shift_y=dict(systematic=-15e-6), rot_s_rad=dict(systematic=.0001)))])
    samples = errors.sample_errors(line, definitions, {})
    errors.install_bpm_readout_errors(line, samples)
    line['on_error_bpm'] = 1.
    if not survey_first:
        line = xt.Line.from_dict(line.to_dict())
        errors.install_survey_misalignments(line, seed)
    assert 'bpm_alignment_variables' not in line.metadata['tuning_errors']

    point = np.array([0., 0., 2.])  # Marker entrance relative to the parent entrance.
    moved_bpm = rotation @ point + displacement - point
    for switch in (0., 1., .5):
        line['on_error_survey'] = switch
        line['local_x'] = (1. + switch) * 80e-6
        offsets = errors.get_bpm_alignment(line)['bpm_q']
        assert line['q'].shift_x == pytest.approx(line['local_x'] + switch * displacement[0], abs=1e-11)
        assert offsets['shift_x'] == pytest.approx(line['local_x'] + 20e-6 + switch * moved_bpm[0], abs=1e-11)
        assert offsets['shift_y'] == pytest.approx(-15e-6 + switch * moved_bpm[1], abs=1e-11)
        assert offsets['rot_s_rad'] == pytest.approx(.0001 + switch * roll, abs=1e-11)
        assert line['on_error_bpm'] == 1.


@pytest.mark.parametrize('survey_first', [False, True])
def test_sss_survey_adds_one_shared_roll_and_preserves_the_bpm_residual(tmp_path, survey_first):
    line = xt.Line(elements={'ipa': xt.Marker(), 'q': xt.Quadrupole(length=1.),
                             'bpm_q': xt.Marker(), 's': xt.Sextupole(length=.3)})
    line['theta_cross'] = 0.
    mapping = {'Q': [dict(category='arc_quadrupole', elements=['q'])],
               'S': [dict(category='arc_sextupole', elements=['s'])]}
    recipe = dict(truncation=2.5, magnet_misalignment_errors=[
        dict(elements=['q'], axes=dict(rot_s_rad=dict(systematic=80e-6))),
        dict(elements=['s'], relative_to='arc_quadrupole', axes=dict(rot_s_rad=dict(systematic=-30e-6)))],
        bpm_readout_errors=[dict(elements=['q'], axes=dict(rot_s_rad=dict(systematic=15e-6)))])
    samples = errors.sample_errors(line, recipe, mapping)
    errors.install_magnet_misalignment_errors(line, samples)
    rotation = Rotation.from_euler('z', .001).as_matrix()
    seed = write_seed(tmp_path / 'sss.coo', wall_points, wall_points @ rotation.T)
    if survey_first:
        errors.install_survey_misalignments(line, seed)
    errors.install_bpm_readout_errors(line, samples)
    if not survey_first:
        errors.install_survey_misalignments(line, seed)
    line['on_error_alignment'] = line['on_error_bpm'] = 1.
    for strength in (0., .5, 1.):
        line['on_error_survey'] = strength
        roll = 80e-6 + strength * .001
        assert line['q'].rot_s_rad_no_frame == pytest.approx(roll)
        assert line['s'].rot_s_rad_no_frame == pytest.approx(roll - 30e-6)
        assert errors.get_bpm_alignment(line)['bpm_q']['rot_s_rad'] == pytest.approx(roll + 15e-6)


@pytest.mark.parametrize('sss', [True, False])
def test_shared_girder_transfers_one_rigid_placement_to_its_sextupole(tmp_path, sss):
    line = xt.Line(elements={'ipa': xt.Marker(), 'q': xt.Quadrupole(length=1.),
                             'd': xt.Drift(length=3.), 's': xt.Sextupole(length=1.)})
    line['theta_cross'] = 0.
    mapping = {name: [dict(category=category, elements=[name])]
               for name, category in [('q', 'arc_quadrupole'), ('s', 'arc_sextupole')]}
    axes = dict(shift_x=dict(systematic=100e-6))
    if sss:
        recipe = dict(truncation=3., magnet_misalignment_errors=[
            dict(elements=['q'], axes=axes), dict(elements=['s'], relative_to='arc_quadrupole', axes=axes)])
    else:
        recipe = dict(truncation=3., girder_misalignment_errors=axes)
    metadata = errors.install_errors(line, recipe, mapping)
    assert metadata['magnets']['s']['relative_to' if sss else 'girder'] == 'q'
    nominal = line.survey(include_element_frames=True)

    # A distant wall point influences an independent sextupole fit but lies outside the quad's window.
    estimated = np.vstack([wall_points, [0., 0., 53.]])
    true = estimated + [.002, -.001, .0005]
    true[-1, 0] += .2
    seed = write_seed(tmp_path / 'support.coo', estimated, true)
    errors.install_survey_misalignments(line, seed)
    line['on_error_survey'] = 1.
    placed = line.survey(include_element_frames=True)
    old_quad = nominal.get_frame('q', which='elem_start').matrix
    new_quad = placed.get_frame('q', which='elem_start').matrix
    motion = new_quad @ np.linalg.inv(old_quad)
    np.testing.assert_allclose(motion[:3, 3], [.002, -.001, .0005], atol=1e-11, rtol=0.)
    for end in ('elem_start', 'elem_end'):
        expected = motion @ nominal.get_frame('s', which=end).matrix
        np.testing.assert_allclose(placed.get_frame('s', which=end).matrix, expected, atol=1e-11, rtol=0.)


def test_wall_selection_uses_nominal_body_centre_with_a_live_local_shift(tmp_path):
    line = xt.Line(elements={'ipa': xt.Marker(), 'q': xt.Quadrupole(length=1.)})
    line['theta_cross'] = 0.
    line['local_x'] = .01
    line.ref['q'].shift_x = line.ref['local_x']
    # This point would enter the 50 m window if the fit used the displaced quad.
    true = np.vstack([wall_points, [50.005, 0., .5]])
    estimated = true - [.001, 0., 0.]
    estimated[-1, 0] += .02
    seed = write_seed(tmp_path / 'edge.coo', estimated, true)
    errors.install_survey_misalignments(line, seed)
    line['on_error_survey'] = 1.
    assert line['q'].shift_x == pytest.approx(.011, abs=1e-11)
    line['local_x'] = .02
    assert line['q'].shift_x == pytest.approx(.021, abs=1e-11)


@pytest.mark.parametrize('local_x', [0., -.04])
def test_straight_body_bend_fits_points_around_its_nominal_body(tmp_path, local_x):
    line = xt.Line(elements={'ipa': xt.Marker(), 'b': xt.RBend(
        length_straight=2., angle=.1, rbend_model='straight-body', rbend_shift=.01, rbend_angle_diff=.02)})
    line['theta_cross'] = 0.
    survey = line.survey(include_element_frames=True)
    body = (survey.XYZ_elem_start[1] + survey.XYZ_elem_end[1]) / 2
    trajectory = (survey.XYZ_ref_start[1] + survey.XYZ_ref_end[1]) / 2
    towards_body = (body - trajectory) / np.linalg.norm(body - trajectory)
    extra_point = body - 50.005 * towards_body
    assert np.linalg.norm(extra_point - trajectory) < 50. < np.linalg.norm(extra_point - body)

    # This inconsistent point would affect a fit around the chord of the design trajectory.
    true = np.vstack([wall_points, extra_point])
    estimated = true - [.001, -.002, 0.]
    estimated[-1, 0] += .2
    seed = write_seed(tmp_path / 'rbend.coo', estimated, true)
    line['local_x'] = local_x
    line.ref['b'].shift_x = line.ref['local_x']
    errors.install_survey_misalignments(line, seed)
    line['on_error_survey'] = 1.
    assert line['b'].shift_x == pytest.approx(local_x + .001, abs=1e-11)
    assert line['b'].shift_y == pytest.approx(-.002, abs=1e-11)


def test_survey_bpm_keeps_following_an_initially_aligned_parent(tmp_path):
    line = xt.Line(elements={'ipa': xt.Marker(), 'bpm_q': xt.Marker(),
                             'q': xt.Quadrupole(length=1., k1=.3)})
    line['theta_cross'] = 0.
    readout = dict(truncation=3., bpm_readout_errors=[dict(
        elements=['bpm_q'], axes=dict(shift_x=dict(systematic=20e-6)))])
    errors.install_bpm_readout_errors(line, errors.sample_errors(line, readout, {}))
    line['on_error_bpm'] = 1.
    seed = write_seed(tmp_path / 'survey.coo', wall_points, wall_points + [.001, 0., 0.])
    errors.install_survey_misalignments(line, seed)
    # Only x has a readout sample. Keep the survey's y and roll connections too.
    line = xt.Line.from_dict(line.to_dict())
    assert set(errors.get_bpm_alignment_variables(line)['bpm_q']) == {'shift_x', 'shift_y', 'rot_s_rad'}
    line['on_error_survey'] = 1.
    assert errors.get_bpm_alignment(line)['bpm_q']['shift_x'] == pytest.approx(.001020)
    placement = dict(truncation=3., magnet_misalignment_errors=[dict(
        elements=['q'], axes=dict(shift_x=dict(systematic=40e-6)))])
    errors.install_magnet_misalignment_errors(line, errors.sample_errors(line, placement, {}))
    line['on_error_alignment'] = 1.
    assert errors.get_bpm_alignment(line)['bpm_q']['shift_x'] == pytest.approx(.001060)


def test_survey_with_missing_wall_references_keeps_the_line_untouched(tmp_path):
    line = xt.Line(elements={'ipa': xt.Marker(), 'q': xt.Quadrupole(length=1.),
                             'long_drift': xt.Drift(length=200.), 'q_far': xt.Quadrupole(length=1.)})
    line['theta_cross'] = 0.
    seed = write_seed(tmp_path / 'local_region.coo', wall_points, wall_points + [.001, .002, 0.])
    with pytest.raises(ValueError, match='wall references'):
        errors.install_survey_misalignments(line, seed)
    assert 'on_error_survey' not in line.vars
    assert line['q'].shift_x == 0.
