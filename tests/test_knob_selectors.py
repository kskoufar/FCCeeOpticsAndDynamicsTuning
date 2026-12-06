"""Name prefixes select the same physical magnets for shared and independent trims."""

import pytest
import xtrack as xt

from lattice_preparation import knobs


def test_literal_prefix_for_shared_and_independent_trims():
    env = xt.Environment()
    for name in ('qf.1', 'qf.2', 'qfX3', 'qf.other_line'):
        env.new(name, xt.Quadrupole, length=1., k1=.2)
    line = env.new_line(components=['qf.1', 'qf.2', 'qfX3', 'qf.1'])
    knobs.install_knob(line, dict(knob_name='shared', targets=[dict(elements='qf.*')]))
    controls = knobs.install_optics_knobs(
        line, dict(knobs=[dict(knob_name='<element>_trim', targets=[dict(elements='qf.*')])]))

    assert controls == ['qf.1_trim', 'qf.2_trim']
    line['shared'], line['qf.1_trim'] = .01, .02
    assert line['qf.1'].k1 == pytest.approx(.23)
    assert line['qf.2'].k1 == pytest.approx(.21)
    assert env['qfX3'].k1 == env['qf.other_line'].k1 == .2


@pytest.mark.parametrize('selection', ['q*f', 'q**'])
def test_only_one_trailing_star_is_a_prefix(selection):
    line = xt.Line(elements={'qf': xt.Quadrupole(length=1., k1=.2)})
    with pytest.raises(ValueError, match='prefix'):
        knobs.install_knob(line, dict(knob_name='trim', targets=[dict(elements=selection)]))
    assert 'trim' not in line.vars
