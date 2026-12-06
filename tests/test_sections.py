"""Section discovery reads actual markers without changing the line."""

import numpy as np
import pytest
import xtrack as xt

from lattice_preparation.circuits_and_families import build_sections


def test_section_discovery_uses_native_pairs_and_explicit_ip_markers():
    names = ['end_ds_start_straight_ipb', 'end_straight_start_ds_ipb',
             'end_ds_start_straight_ipa', 'ipa', 'bpm_ipa',
             'end_straight_start_ds_ipa']
    line = xt.Line(elements=[xt.Marker() for _ in names], element_names=names)
    before = line.to_dict()
    assert build_sections(line) == {
        'STRAIGHT_BOUNDARIES': {
            'ipa': ['end_ds_start_straight_ipa', 'end_straight_start_ds_ipa'],
            'ipb': ['end_ds_start_straight_ipb', 'end_straight_start_ds_ipb']},
        'COLLISION_POINTS': ['ipa']}
    np.testing.assert_equal(line.to_dict(), before)


@pytest.mark.parametrize('names', [
    ['ipa', 'unknown_straight_start'], ['ipa', 'end_ds_start_straight_ipa']])
def test_section_discovery_does_not_guess_missing_boundaries(names):
    line = xt.Line(elements=[xt.Marker() for _ in names], element_names=names)
    with pytest.raises(ValueError, match='paired FCC-ee straight-boundary markers'):
        build_sections(line)
