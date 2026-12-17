"""Match tunes and chromaticities, report optics and configure tracking integrators."""

from math import floor

import xobjects as xo
import xtrack as xt


def horizontal_sideband_target(qx, qs, sideband):
    """Return the full horizontal tune a fraction of Qs above the lower sideband."""
    integer_qx = floor(qx)
    fractional_qx = round(qx - integer_qx, 4)  # Match the precision of the nominal tune.
    lower_sideband = fractional_qx - (fractional_qx % qs)
    return integer_qx + lower_sideband + sideband * qs


def tune_chroma_targets(tw6d):
    """Return the four rounded targets from this beam's tapered 6D Twiss."""
    return dict(qx=round(tw6d.qx, 4), qy=round(tw6d.qy, 4),
                dqx=round(tw6d.dqx, 2), dqy=round(tw6d.dqy, 2))


def match_tune_chroma(line, targets, tune_knobs, chromaticity_knobs):
    """Adjust the line's tune knobs, then its chromaticity knobs, using 6D matching."""
    if not tune_knobs or not chromaticity_knobs:
        raise ValueError('Nominal matching needs installed tune and chromaticity knobs')
    line.match(method='6d', vary=xt.VaryList(tune_knobs, step=1e-8),
               targets=xt.TargetSet(qx=targets['qx'], qy=targets['qy'], tol=1e-6))
    line.match(method='6d', vary=xt.VaryList(chromaticity_knobs, step=1e-3),
               targets=xt.TargetSet(dqx=targets['dqx'], dqy=targets['dqy'], tol=1e-2))


def print_match_results(twiss, targets):
    """Show the requested tunes and chromaticities alongside their post-match values."""
    print('Quantity     Requested      Achieved')
    for key, target in targets.items():
        print(f'{key:6}    {target:10.6f}    {twiss[key]:10.6f}')


def radiation_optics(line):
    """Compensate radiation energy loss and return the 6D equilibrium optics."""
    line.configure_radiation(model='mean')
    line.compensate_radiation_energy_loss()
    return line.twiss(method='6d', radiation_analysis=True, radiation_integrals=True)


def print_4d_optics(twiss, ip_names):
    """Show tunes, chromaticities and beta functions at the collision points."""
    print(f'Nominal tunes: Qx = {twiss.qx:.10f}, Qy = {twiss.qy:.10f}')
    print(f'Chromaticities: dQx = {twiss.dqx:.8f}, dQy = {twiss.dqy:.8f}')
    print('Interaction-point beta functions [m]:')
    for ip in ip_names:
        print(f"{ip}: betx = {twiss['betx', ip]:.10g}, "
              f"bety = {twiss['bety', ip]:.10g}")


def set_integrators(line):
    """Apply the FCCeePerformanceStudies integrators and kick counts to this line."""
    table = line.get_table()
    bends = table.rows[
        (table.element_type == 'Bend') | (table.element_type == 'RBend') |
        (table.element_type == 'ThickSliceBend') | (table.element_type == 'ThickSliceRBend')]
    wigglers = table.rows['mw.*']
    quadrupoles = table.rows[
        (table.element_type == 'Quadrupole') | (table.element_type == 'ThickSliceQuadrupole')]
    sextupoles = table.rows[table.element_type == 'Sextupole']

    line.set(bends, integrator=xo.String('uniform'), num_multipole_kicks=3,
             model=xo.String('mat-kick-mat'))
    # A wiggler represented by a bend takes the wiggler settings.
    line.set(wigglers, integrator=xo.String('teapot'), num_multipole_kicks=11,
             model=xo.String('mat-kick-mat'))
    line.set(quadrupoles, integrator=xo.String('uniform'), num_multipole_kicks=3,
             model=xo.String('mat-kick-mat'))
    line.set(sextupoles, integrator=xo.String('yoshida-6'), num_multipole_kicks=1)
