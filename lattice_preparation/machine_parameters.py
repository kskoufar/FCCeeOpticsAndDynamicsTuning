"""Prepare tagged FCC-ee operating points and calculate machine and beam parameters."""

import ast
import json
import operator
import re
from math import isclose
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any
from urllib.parse import quote, urlencode
from urllib.request import urlopen

import mpmath as mp
import numpy as np
import scipy.special as sp
import yaml
from scipy import constants as cst
from scipy.optimize import minimize, root

from shared.paths import acc_model_api, machine_parameters_input_path, read_yaml
from .circuits_and_families import build_sections


def find_parameter_script(tag):
    """Find generate_parameter_table.py in generate_models at this tag, with or without a step number."""
    script_name = re.compile(r'(?:[0-9]+[a-z]?_)?generate_parameter_table\.py')
    matches = []
    page = 1
    while True:
        query = urlencode({'path': 'generate_models', 'ref': tag, 'per_page': 100, 'page': page})
        url = f'{acc_model_api}/tree?{query}'
        with urlopen(url, timeout=30) as response:
            entries = json.load(response)
        for entry in entries:
            if entry['type'] == 'blob' and script_name.fullmatch(entry['name']):
                matches.append(entry['path'])
        if len(entries) < 100:
            break
        page += 1
    if len(matches) != 1:
        raise ValueError(f'{tag}: expected one generate_parameter_table.py in generate_models, found {matches}')
    return matches[0]


def _tagged_source_lines(tag, filename):
    """Yield lines in small batches using GitLab's line-range endpoint."""
    url = f'{acc_model_api}/files/{quote(filename, safe="")}/blame'
    start = 1
    batch_size = 24
    while True:
        query = urlencode({'ref': tag, 'range[start]': start, 'range[end]': start + batch_size - 1})
        with urlopen(f'{url}?{query}', timeout=30) as response:
            groups = json.load(response)
        lines = [line for group in groups for line in group['lines']]
        yield from lines
        if len(lines) < batch_size:
            return
        start += batch_size


def get_mode_definitions(tag):
    """Read the tagged mode_dict declarations and stop when the calculation resumes."""
    source = find_parameter_script(tag)
    block = []
    for line in _tagged_source_lines(tag, source):
        if line.startswith('mode_dict'):
            block.append(line)
        elif block:
            # A dictionary can span several lines, with comments between operating points.
            if line.strip() and not line.startswith((' ', '\t', '#', '}', ']', ')')):
                break
            block.append(line)
    if not block:
        raise ValueError(f'{tag}: no mode_dict operating points in the parameter-table source')
    return '\n'.join(block)


def prepare_beam_inputs(tag, mode):
    """Read the local operating point or create it from the tag with the project's length factor."""
    path = machine_parameters_input_path(tag, mode)
    if path.is_file():
        return read_yaml(path)

    definitions = get_mode_definitions(tag)
    point = _read_operating_point(definitions, mode, tag)
    header = f'# Generated from ACC-models at {tag}. Energy in GeV, RF frequency in Hz.\n'
    if tag == 'LCC_108.4.0' and mode in ('z', 't'):
        header += (f'# Use the unscaled nohg_nocw equilibrium at {mode.upper()}. '
                   f"The ACC-model tag uses {point['bs_lengthening']}.\n")
        point['bs_lengthening'] = 1.0
    inputs = {'mode_dict': {mode: point}}

    path.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=path.parent) as staging:
        temp = Path(staging) / path.name
        with temp.open('w') as output:
            output.write(header)
            yaml.safe_dump(inputs, output, sort_keys=False)
        temp.replace(path)
    return inputs


def get_machine_parameters(line, twiss, model, mode, beam_beam, *, collision_ips=None, inputs=None):
    """Return machine and beam parameters from the selected operating point, line and four-IP optics.

    With inputs=None, read the model's machine-parameter YAML, generating it if missing.
    To try custom settings in memory, pass inputs={'mode_dict': {mode: point}}, where point
    contains the full operating point for that mode. The beam energy comes from the line.
    Use beam_beam['ips'] for the collision markers. An explicit collision_ips overrides this setting.
    If neither is supplied, read the collision markers from the line.
    Cavity voltages and their frequencies come from the selected line.
    """
    if inputs is None:
        inputs = prepare_beam_inputs(model, mode)
    if collision_ips is None:
        collision_ips = beam_beam.get('ips')
    if collision_ips is None:
        collision_ips = build_sections(line)['collision_points']
    point = inputs['mode_dict'][mode]
    gen = _reference_generator()
    rf = _machine_rf(line, twiss.s[-1])
    _configure_generator(gen, line, twiss, point, rf, beam_beam, collision_ips)

    gamma = float(line.particle_ref.gamma0[0])
    beta = float(line.particle_ref.beta0[0])
    reference = dict(
        beam_parameter_source=model, beta_star_ips=list(collision_ips),
        energy=gen.energy * 1e9,
        particle_mass=float(line.particle_ref.mass0),
        particle_charge=float(line.particle_ref.q0),
        gamma_relativistic=gamma, beta_relativistic=beta,
        circumference=gen.circumference, momentum_compaction=gen.momentum_compaction,
        energy_loss_per_turn=gen.energy_loss_per_turn * 1e9,
        emittance_x=float(gen.emittance_x()), emittance_y=float(gen.emittance_y()),
        normalized_emittance_x=float(gen.emittance_x() * gamma * beta),
        normalized_emittance_y=float(gen.emittance_y() * gamma * beta),
        bunch_population=float(gen.bunch_intensity), bunches_per_beam=float(gen.n_bunch),
        energy_spread_bs=float(gen.sigma_delta()), bunch_length_bs=float(gen.sigma_z()),
        energy_spread_sr=float(gen.sigma_delta_sr()), bunch_length_sr=float(gen.sigma_z_sr()),
        rf_cavities=rf['cavities'], rf_by_frequency=rf['by_frequency'], rf_voltage=float(gen.voltage),
        rf_frequency=float(gen.rf_frequency), rf_harmonic=gen.harmonic_number(),
        qs=float(twiss.qs), qs_generator=float(gen.q_s()),
        betastar_x=float(gen.beta_x), betastar_y=float(gen.beta_y()),
        beambeam_tuneshift_x=float(gen.xi_x()), beambeam_tuneshift_y=float(gen.xi_y()),
        beamstrahlung_model=gen.beamstrahlung_model,
        beamstrahlung_factor=float(gen.bunch_length_factor),  # Length multiplier in saved parameter files.
        momentum_acceptance=float(gen.momentum_acceptance()),
        sr_power_per_beam=float(gen.tot_sr_power()), luminosity=float(gen.luminosity()),
        generator_damping_time=float(gen.tau_z()),  # turns; the beam-beam ramp uses the lattice value below.
        longitudinal_damping_time=float(1 / twiss.damping_constants_turns[2]),
        i4i2=float(twiss.rad_int_i4 / twiss.rad_int_i2),
        qx=float(twiss.qx), qy=float(twiss.qy), dqx=float(twiss.dqx), dqy=float(twiss.dqy),
    )
    # The generic values describe the chosen operating condition. Keep both predictions.
    state = 'bs' if beam_beam.get('collisions', True) else 'sr'
    reference['energy_spread'] = reference[f'energy_spread_{state}']
    reference['bunch_length'] = reference[f'bunch_length_{state}']
    return reference


def print_machine_parameters(beam):
    """Show the same beam quantities before and after matching."""
    print('Bunches per beam:', beam['bunches_per_beam'])
    print('Particles per bunch:', beam['bunch_population'])
    print('Geometric emittances [m] (x, y):', beam['emittance_x'], beam['emittance_y'])
    print('Bunch length [m]:', beam['bunch_length'])
    print('Relative energy spread:', beam['energy_spread'])
    print('Beam-beam tune shifts (x, y):', beam['beambeam_tuneshift_x'], beam['beambeam_tuneshift_y'])


# RF inputs from the lattice

def _scalar(value: Any) -> float:
    """Read a single RF value from a scalar or one-entry array and return it as a float."""
    array = np.asarray(value)
    if array.size != 1:
        raise ValueError(f"Expected one RF value, received shape {array.shape}.")
    return float(array.flat[0])


def effective_cavity_frequency(line, cavity_name: str, circumference: float) -> float:
    """Return a cavity frequency in Hz from frequency or harmonic."""
    cavity = line[cavity_name]
    frequency = _scalar(getattr(cavity, "frequency", 0.0))
    if frequency != 0.0:
        return frequency

    harmonic = _scalar(getattr(cavity, "harmonic", 0.0))
    if harmonic == 0.0:
        raise ValueError(
            f"Cavity {cavity_name!r} has neither frequency nor harmonic."
        )
    particle_ref = getattr(line, "particle_ref", None)
    if particle_ref is None or not hasattr(particle_ref, "beta0"):
        raise ValueError(
            f"Cavity {cavity_name!r} uses harmonic, but the line has no "
            "reference-particle beta0."
        )
    beta0 = _scalar(particle_ref.beta0)
    return float(harmonic * beta0 * cst.c / circumference)


def get_selected_rf(line, cavity_names, circumference):
    """Read the common operating frequency [Hz] and sum the selected cavity voltages [V]."""
    if not cavity_names:
        raise ValueError('Select at least one cavity in BEAM_RF_CAVITIES')
    first = cavity_names[0]
    frequency = effective_cavity_frequency(line, first, circumference)
    voltage = float(line[first].voltage)
    for name in cavity_names[1:]:
        other = effective_cavity_frequency(line, name, circumference)
        if not isclose(other, frequency):
            raise ValueError(f'BEAM_RF_CAVITIES must use one RF frequency: '
                             f'{first} is at {frequency:.12g} Hz and {name} is at {other:.12g} Hz')
        voltage += float(line[name].voltage)
    return dict(frequency=frequency, voltage=voltage)


def _selected_rf_band(frequency, rf_systems):
    """Find the first prescribed band containing this frequency."""
    if rf_systems == 'all':
        return 'all' if frequency > 0 else None
    for label, window in rf_systems.items():
        if abs(frequency - window['frequency']) < window['tolerance']:
            return label
    return None


def group_rf_cavities(line, circumference, rf_systems='all'):
    """Group every cavity occurrence by effective frequency [Hz] and sum signed voltages [V].

    The second dictionary contains the selected frequency bands in prescription order.
    Within each group, names follow lattice order, including repeated passages.
    """
    by_frequency = {}
    labels = ['all'] if rf_systems == 'all' else rf_systems
    by_band = {label: dict(names=[], frequency=None, voltage=0.) for label in labels}
    table = line.get_table()
    for name in table.env_name[table.element_type == 'Cavity']:
        name = str(name)
        cavity = line[name]
        frequency = 0.
        if cavity.frequency or cavity.harmonic:
            frequency = effective_cavity_frequency(line, name, circumference)
        voltage = float(cavity.voltage)
        band = _selected_rf_band(frequency, rf_systems)

        # A frequency computed from a harmonic can differ from the same value in Hz by roundoff.
        key = frequency
        if key not in by_frequency:
            key = next((f for f in by_frequency if isclose(f, frequency, rel_tol=1e-14)), frequency)
        group = by_frequency.setdefault(key, dict(names=[], voltage=0., selected=band is not None))
        group['names'].append(name)
        group['voltage'] += voltage
        if band is not None:
            selected = by_band[band]
            selected['names'].append(name)
            selected['frequency'] = frequency
            selected['voltage'] += voltage
    return by_frequency, by_band


def get_rf_cavities(line, circumference, rf_systems):
    """Return the selected RF bands for inspecting or setting their cavity voltages."""
    _, bands = group_rf_cavities(line, circumference, rf_systems)
    return bands


def print_rf_settings(line, cavity_names):
    """Show the supplied voltage, frequency and harmonic for each cavity."""
    print('RF settings from the lattice:')
    for name in cavity_names:
        cavity = line.get(name)
        print(f'{name}: voltage = {cavity.voltage / 1e6:.9g} MV, '
              f'frequency = {cavity.frequency / 1e6:.12g} MHz, '
              f'harmonic = {cavity.harmonic:g}')


def _machine_rf(line, circumference):
    """Sum signed cavity voltages in lattice order and report the total at each RF frequency."""
    by_frequency, bands = group_rf_cavities(line, circumference)
    rf = bands['all']
    return dict(voltage=rf['voltage'], cavities=rf['names'], by_frequency=by_frequency)


def horizontal_crossing_angle(beam_beam):
    """Return the full crossing angle [rad] supported by the flat-beam longitudinal formulas."""
    angle = 2 * abs(beam_beam['half_xing_angle'])
    plane = beam_beam.get('xing_plane', 0.)
    if angle and not np.isclose(np.sin(plane), 0., atol=1e-12):
        raise ValueError('The longitudinal beamstrahlung formulas require horizontal crossing '
                         '(xing_plane = 0 modulo pi) for a nonzero crossing angle.')
    return angle


def _configure_generator(gen, line, twiss, point, rf, beam_beam, collision_ips):
    """Set the four-IP optics and RF inputs, then apply the power and vertical tune-shift limits."""
    gen.energy = round(line.particle_ref.energy[0] / 1e9, 3)
    if abs(gen.energy - point['energy']) >= 1.:
        raise ValueError(f"Mode {point['mode']} expects a beam near {point['energy']} GeV, got {gen.energy} GeV")
    gen.n_ip = len(collision_ips)
    if gen.n_ip != 4 or len(set(collision_ips)) != 4:
        raise ValueError('The ACC-model beam calculation requires four collision IPs with distinct names')
    gen.crossing_angle = horizontal_crossing_angle(beam_beam)
    gen.circumference = twiss.s[-1]
    gen.energy_loss_per_turn = twiss.energy_loss / 1e9
    gen.momentum_compaction = twiss.momentum_compaction_factor
    gen._emittance_x = twiss.eq_gemitt_x
    gen.bending_radius = 10021.
    gen.arc_cell_length = 104.

    gen.voltage = rf['voltage']
    if gen.voltage <= 0:
        raise ValueError('The selected RF cavities must supply a positive total voltage')
    gen.rf_frequency = point['rf_freq']
    gen.rf_harmonic = point['h']

    gen.beta_x = sum(twiss['betx', ip] for ip in collision_ips) / gen.n_ip
    gen.betastar_y = sum(twiss['bety', ip] for ip in collision_ips) / gen.n_ip
    gen.beamstrahlung_model = 'nohg_nocw'
    gen.beamstrahlung_factor = 1.  # Use the physical bunch population in the collision integral.
    gen.bunch_length_factor = point['bs_lengthening']  # Scales the equilibrium length once, after the solve.
    gen.n_bunch = point['number of bunches']
    power_per_particle = gen.f_rev() * gen.energy_loss_per_turn * 1.6022e-10  # W, energy loss in GeV
    gen.bunch_intensity = 45e6 / (power_per_particle * gen.n_bunch)
    gen.adjust_bunch_intensity_to_max_sr_power(max_sr_power=45e6)
    gen.xy_emittance_ratio = 1 / point['coupling']
    gen.adjust_vertical_emittance_to_xi_y_max(xi_y_max=point['xi_y_max'])


# Operating points from the tagged parameter-table script.

def _input_value(node):
    """Read a mode value or simple arithmetic expression without executing the source file."""
    if isinstance(node, ast.Constant) and type(node.value) in (str, int, float):
        return node.value
    if isinstance(node, ast.Dict):
        return {_input_value(k): _input_value(v) for k, v in zip(node.keys, node.values)}
    if isinstance(node, ast.UnaryOp) and isinstance(node.op, (ast.UAdd, ast.USub)):
        value = _input_value(node.operand)
        return -value if isinstance(node.op, ast.USub) else value
    operations = {ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul,
                  ast.Div: operator.truediv}
    if isinstance(node, ast.BinOp) and type(node.op) in operations:
        return operations[type(node.op)](_input_value(node.left), _input_value(node.right))
    raise ValueError(f'Review the upstream input expression: {ast.unparse(node)}')


def _read_operating_point(definitions, mode, tag):
    """Extract one operating point from the tagged declarations, including their numerical factors."""
    modes = {}
    for stmt in ast.parse(definitions).body:
        if isinstance(stmt, ast.Assign) and len(stmt.targets) == 1:
            target = stmt.targets[0]
        elif isinstance(stmt, ast.AnnAssign):
            target = stmt.target
        else:
            raise ValueError(f'{tag}: expected mode_dict declarations, found {ast.unparse(stmt)}')
        if isinstance(target, ast.Name) and target.id == 'mode_dict':
            modes = _input_value(stmt.value)
        elif isinstance(target, ast.Subscript) and ast.unparse(target.value) == 'mode_dict':
            modes[_input_value(target.slice)] = _input_value(stmt.value)
        else:
            raise ValueError(f'{tag}: unsupported operating-point assignment {ast.unparse(target)}')

    # ACC-models uses the lattice directory "t" for the operating point named "tt".
    key = 'tt' if mode == 't' and 't' not in modes else mode
    point = modes.get(key)
    required = {'mode', 'energy', 'coupling', 'number of bunches', 'rf_freq', 'h', 'xi_y_max', 'bs_lengthening'}
    if not isinstance(point, dict) or not required <= point.keys() or point['mode'] != key:
        raise ValueError(f'{tag}: missing or incomplete operating point mode_dict[{key!r}]')
    return point


# CERN fcc-ee-beam-beam generator. The source revision is recorded in PROJECT_HISTORY.md.
class machine_and_beam_parameters_generator:

    def __init__(self):
        self.bunch_intensity   = None 
        self.momentum_compaction   = None 
        self.voltage               = None
        self.energy                = None # GeV
        self.energy_loss_per_turn  = None # GeV
        self.beta_x                = None
        self.n_bunch               = None
        self.xi_y_max              = None 
        self.hourglass_factor      = None # beta*_y / interaction length 
        self.bending_radius        = None
        self.xy_emittance_ratio    = None # emittance_x / emittance_y
        self._emittance_x          = None
        
        # Some default values convenient for FCC-ee
        self.circumference         = 90658.728
        self.rf_frequency          = 181800*cst.c/self.circumference
        self.crossing_angle        = 30E-3 # full angle in rad
        self.n_ip                  = 4
        self.bending_radius        = 10021.0
        self.arc_cell_length       = 104  #FODO cell length
        self.i4i2                  = 0.0  # raditaion integral 4 over 2 (determines partition numbers)
        self.arc_prop              = 0.8  # proportion of arc FODO cells wrt to total length
        self.c_q                   = 55/(32*np.sqrt(3))*cst.hbar/(cst.m_e*cst.c)
        self.beamstrahlung_factor  = 1.0
        self.bunch_length_factor   = 1.0
        self.chromaticity          = 0.0
        self.lattice_momentum_acceptance = 0.02 # Used for beamstrahlung lifetime in case the RF momentum acceptance is higher
        self.beamstrahlung_model   = 'weakhg_nocw'
        self._beamstrahlung_models = {'weakhg_nocw':self.eqm_bunch_lengths_weak_hg_no_cw,'nohg_nocw':self.eqm_bunch_lengths_no_hg_no_cw}

    def __setattr__(self, name, value):
        try:
            original_value = getattr(self, name) 
            if original_value != value:
                super().__setattr__('_sigma_z',None)
                #print(f"Value {name} has changed from {original_value} to {value}")
        except AttributeError: 
            #print(f"Initializing Value {name} with {value}")
            super().__setattr__('_sigma_z',None)
        super().__setattr__(name, value)
        
    def gamma(self):
        return self.energy*1e3/cst.value('electron mass energy equivalent in MeV')
        
    def f_rev(self):
        return cst.c/self.circumference
    
    def tau_z(self):
        return 2.0*self.energy/self.energy_loss_per_turn/(2+self.i4i2)

    def tau_x(self):
        return self.tau_z()*(2+self.i4i2)/(1-self.i4i2)
        
    def q_s(self):
        cosphis = np.cos(self.phi_s())
        return np.sqrt(self.voltage*2.0*np.pi*self.rf_frequency*self.circumference*np.abs(self.eta())/(self.energy*1E9*cst.c)*cosphis)/(2.0*np.pi)
    
    def natural_spin_tune_spread(self):
        return self.gamma()*cst.value('electron mag. mom. anomaly')*self.sigma_delta_sr()
            
    def eta(self):
        return self.momentum_compaction - 1/self.gamma()**2
        
    def sigma_x(self):
        return np.sqrt(self.emittance_x()*self.beta_x)

    def sigma_y(self):
        return np.sqrt(self.emittance_y()*self.beta_y())

    def sigma_delta_sr(self):
        return np.sqrt(self.c_q*self.gamma()**2/self.bending_radius/(2+self.i4i2))

    def piwinski(self):
        return self.sigma_z()*np.tan(self.crossing_angle/2)/self.sigma_x()

    def xi_x(self):
        return self.bunch_intensity*cst.value('classical electron radius')/(2*np.pi*self.gamma())*self.beta_x/(self.sigma_x()**2*(1+self.piwinski()**2))

    def xi_y(self):
        return self.bunch_intensity*cst.value('classical electron radius')/(2*np.pi*self.gamma())*self.beta_y()/(self.sigma_x()*self.sigma_y()*np.sqrt(1+self.piwinski()**2))
    
    def emittance_x(self):
        if self._emittance_x is not None:
            return self._emittance_x
        else:
            bending_angle_per_cell = self.arc_cell_length/self.bending_radius
            arc_momentum_compaction = self.momentum_compaction/self.arc_prop
            f = np.sqrt(arc_momentum_compaction*(2/bending_angle_per_cell)**2+1/12)*self.arc_cell_length/4
            return self.c_q*self.gamma()**2*(4*f/self.arc_cell_length)**3*(bending_angle_per_cell/2)**3/(1-self.i4i2)
    
    def emittance_y(self):
        return self.emittance_x()/self.xy_emittance_ratio
    
    def luminosity(self):
        return np.float32(1e-4)*self.bunch_intensity**2*self.f_rev()*self.n_bunch/(4.0*np.pi*self.sigma_x()*self.sigma_y()*np.sqrt(1+self.piwinski()**2))

    def interaction_length(self):
        return 2*np.sqrt(self.beta_x*self.emittance_x())/self.crossing_angle
        
    def error_on_interaction_length(self):
        real_interaction_length = self.sigma_z()/np.sqrt(1+self.piwinski()**2)
        return (self.interaction_length()-real_interaction_length)/real_interaction_length
    
    def beta_y(self):
        return self.interaction_length()*self.hourglass_factor

    def phi_s(self):
        return  np.arcsin((self.energy_loss_per_turn*1E9/self.voltage)%np.pi)
    
    def harmonic_number(self):
        return self.rf_frequency*self.circumference/cst.c
    
    def momentum_acceptance(self):
        return 2*self.q_s()/(self.harmonic_number()*self.momentum_compaction)*np.sqrt(1+(self.phi_s()-np.pi/2)*np.tan(self.phi_s()))
    
    def sigma_delta(self):
        sig_d =self.sigma_z()/self.beta_s()
        return sig_d
        
    def sigma_z_sr(self):
        return self.sigma_delta_sr()*self.beta_s()
    
    def headtail_phase(self):
        return 2*np.pi*self.chromaticity*self.sigma_z()/(np.abs(self.eta())*self.circumference)
    
    #################################################################################
    ### Khoi's integral formula
    ### https://gitlab.cern.ch/xbuffat/khoi/-/blob/master/bs_1D_flipflop_hgcw_correction.py?ref_type=heads

    def b(self, x):
        b = self.crossing_angle/x**2
        return(b)

    def d(self, n,a,b):
        d = n/(2*a**2) + 1/(2*b**2)
        return (d)
        
    def g(self, n,a,b,c):
        g = self.crossing_angle**2/(2*a**2)+(2*n)/(n*b**2+c**2)
        return (g)

    def l(self, n,a,b,c,d):
        l = a/np.sqrt(self.crossing_angle**2*(n*b**2+c**2)+4*n*d**2)
        return (l)

    def m(self, n,a,b,c,d):
        m = n/2+2*n*self.l(n,a,b,c,d)**2
        return (m)

    def y_ratio(self, a,b):
        y_ratio = a/b
        return(y_ratio)

    def p(self, n,a,b,c,d,e,f):
        p = 1 - self.y_ratio(e,f)**2/(2*self.m(n,a,b,c,d))
        return (p)

    def q(self, n,a,b,c):
        q = (2*np.pi)**(-1/2)*a**(1-n)*((2*cst.value('classical electron radius')*b)/(self.gamma()*c)*np.sqrt(2/np.pi))**n
        return (q)

    def r(self, n,a,b,c,d,e,f,g):
        r = np.pi*sp.gamma(n/2+1)*self.l(n,a,b,c,d)*self.y_ratio(e,f)*self.q(n,c,g,a)
        return (r)
    
    def i_0(self, n,a,b,c,d,e,f,g):
        i_0 = self.r(n,a,b,c,d,e,f,g)*self.m(n,a,b,c,d)**(-(n/2+1))*sp.hyp2f1(n/2+1,1/2,1,self.p(n,a,b,c,d,e,f))
        return (i_0)
    
    def i_hg(self,n,a,b,c,d,e,f,g):
        i_hg = self.i_0(n,a,b,c,d,e,f,g)-(self.r(n,a,b,c,d,e,f,g))/(2*self.g(n,a,b,c)*self.beta_y()**2*self.m(n,a,b,c,d)**(n/2+1))*(mp.appellf1(1/2,-1,n/2+1,1,self.y_ratio(e,f)**2-n,self.p(n,a,b,c,d,e,f))+(self.b(d)**2*a**2)/(4*self.g(n,d,b,c)*self.m(n,a,b,c,d))*(n/2+1)*mp.appellf1(1/2,-1,n/2+2,2,self.y_ratio(e,f)**2-n,self.p(n,a,b,c,d,e,f)))
        return i_hg

    def eqm_bunch_lengths_weak_hg_no_cw(self, p):
        a_2 = 55/(24*np.sqrt(3))*self.beta_s()**2*(self.n_ip*self.tau_z())/4*cst.value('classical electron radius')**2*self.gamma()**5*137
        s_zw_sr = self.sigma_delta_sr()*self.beta_s()
        intensity = self.bunch_intensity*self.beamstrahlung_factor
        out1 = 2/self.tau_z()*(s_zw_sr**2+a_2*self.i_hg(3,self.sigma_x(),p[0],p[0],self.sigma_x(),self.sigma_y(),self.sigma_y(),intensity))-(2/self.tau_z()+self.n_ip*4/3*cst.value('classical electron radius')*self.gamma()**3*self.i_hg(2,self.sigma_x(),p[0],p[0],self.sigma_x(),self.sigma_y(),self.sigma_y(),intensity))*p[0]**2
        return out1
    def eqm_bunch_lengths_no_hg_no_cw(self,p):
        a_2 = 55/(24*np.sqrt(3))*self.beta_s()**2*(self.n_ip*self.tau_z())/4*cst.value('classical electron radius')**2*self.gamma()**5*137
        s_zw_sr = self.sigma_delta_sr()*self.beta_s()
        intensity = self.bunch_intensity*self.beamstrahlung_factor
        out1 = 2/self.tau_z()*(s_zw_sr**2+a_2*self.i_0(3,self.sigma_x(),p[0],p[0],self.sigma_x(),self.sigma_y(),self.sigma_y(),intensity))-(2/self.tau_z()+self.n_ip*4/3*cst.value('classical electron radius')*self.gamma()**3*self.i_0(2,self.sigma_x(),p[0],p[0],self.sigma_x(),self.sigma_y(),self.sigma_y(),intensity))*p[0]**2
        return out1
    #################################################################################

    def beamstrahlung_inverse_radius(self): # https://journals.aps.org/prab/pdf/10.1103/PhysRevSTAB.17.041004
        return np.sqrt(2)*self.bunch_intensity*cst.value('classical electron radius')/self.gamma()/self.sigma_x()/self.sigma_z()

    def beamstrahlung_lifetime(self): # https://journals.aps.org/prab/pdf/10.1103/PhysRevSTAB.17.041004
        momentum_acceptance = np.min([self.momentum_acceptance(),self.lattice_momentum_acceptance])
        re = cst.value('classical electron radius')
        a1 = 1/self.f_rev()*4*np.sqrt(np.pi)/3*np.sqrt(momentum_acceptance/cst.alpha/re)
        a2 = np.exp(np.sqrt(2)/3*momentum_acceptance*cst.alpha/re/self.gamma()*self.sigma_x()*self.sigma_z()/re/self.bunch_intensity)
        a3 = np.sqrt(2)/np.sqrt(np.pi)/self.sigma_z()/self.gamma()**2*(self.gamma()*self.sigma_x()*self.sigma_z()/np.sqrt(2)/re/self.bunch_intensity)**(3/2)

        return a1*a2*a3/self.n_ip

    def sigma_z(self):
        if self._sigma_z == None:
            eq_sol_1=root(self._beamstrahlung_models[self.beamstrahlung_model], [self.sigma_z_sr()])
            sigma_z = eq_sol_1.x[0]
            if eq_sol_1.success == True and sigma_z > self.sigma_z_sr():
                super().__setattr__('_sigma_z',sigma_z)
            else:
                #print("No result with given starting guesses")
                super().__setattr__('_sigma_z',self.sigma_z_sr())
        return self._sigma_z*self.bunch_length_factor

    def xz_parameter(self):
        return self.n_ip*self.xi_x()/self.q_s()

    def tot_sr_power(self):
        return self.n_bunch*self.bunch_intensity*self.energy_loss_per_turn*1E9*self.f_rev()*cst.e

    def _beamstrahlung_u0(self,y):
        return 1.0 / np.sqrt(1.0 + y ** (2.0 / 3.0))

    def _beamstralung_u1(self,y):
        return 1.0 / (1.0 + (1.5 * y) ** (2.0 / 3.0)) ** 2

    def beamstrahlung_parameter(self):
        geom = np.sqrt(1.0 + self.piwinski() ** 2)
        sigma_z_eff = self.sigma_z() / geom
        sigma_x_eff = self.sigma_x() * geom
        denom_size = sigma_x_eff + self.sigma_y()  # m

        return (2.0 * self.bunch_intensity * cst.value('classical electron radius') ** 2 * self.gamma()) / (cst.alpha * sigma_z_eff * denom_size)

    def average_beamstrahlung_parameter(self):
        return (5.0 / 12.0) * self.beamstrahlung_parameter()
        

    def n_beamstrahlung_photon_per_collision(self):
        geom = np.sqrt(1.0 + self.piwinski() ** 2)
        sigma_z_eff = self.sigma_z() / geom
        sigma_x_eff = self.sigma_x() * geom
        denom_size = sigma_x_eff + self.sigma_y()  # m

        upsilon_avg = self.average_beamstrahlung_parameter()

        return 1.06 * cst.alpha * cst.value('classical electron radius') * self.bunch_intensity * (2.0 / denom_size) * self._beamstrahlung_u0(upsilon_avg)

    def relative_beamstrahlung_energy_loss_per_emitted_photon(self):
        geom = np.sqrt(1.0 + self.piwinski() ** 2)
        sigma_z_eff = self.sigma_z() / geom
        sigma_x_eff = self.sigma_x() * geom
        denom_size = sigma_x_eff + self.sigma_y()  # m
        
        upsilon_avg = self.average_beamstrahlung_parameter()
        
        return(
                0.216
                * cst.value('classical electron radius') ** 3
                * self.bunch_intensity ** 2
                * self.gamma()
                / sigma_z_eff
                * (2.0 / denom_size) ** 2
                * self._beamstralung_u1(upsilon_avg)
            )
            
    def relative_beamstrahlung_energy_loss_per_collision(self):
        return self.n_beamstrahlung_photon_per_collision() * self.relative_beamstrahlung_energy_loss_per_emitted_photon()

    def beamstrahlung_power_per_ip(self):
        geom = np.sqrt(1.0 + self.piwinski() ** 2)
        sigma_z_eff = self.sigma_z() / geom
        sigma_x_eff = self.sigma_x() * geom
        denom_size = sigma_x_eff + self.sigma_y()  # m
        
        delta_bs = self.relative_beamstrahlung_energy_loss_per_emitted_photon()
        e_b_j = self.energy * 1e9 * cst.e
        return self.f_rev() * self.n_bunch * self.bunch_intensity * delta_bs * e_b_j     # per beam, per IP
        
    def beta_s(self):
        return (np.abs(self.eta())*self.circumference)/(2*np.pi*self.q_s())

    def adjust_vertical_emittance_to_xi_y_max(self, xi_y_max = 0.1):
        xi_y = self.xi_y()
        if xi_y > xi_y_max:
            self.xy_emittance_ratio = self.xy_emittance_ratio*(xi_y_max/xi_y)**2

    def adjust_hourglass_to_beta_y(self, beta_y = 0.1):
        self.hourglass_factor *= beta_y/self.beta_y()
        
    def adjust_bunch_intensity_to_max_sr_power(self,max_sr_power=50E6):
        self.bunch_intensity = self.bunch_intensity*max_sr_power/self.tot_sr_power()

    def adjust_n_bunch_to_max_sr_power(self,max_sr_power=50E6):
        self.n_bunch = self.n_bunch*max_sr_power/self.tot_sr_power()
        
    def adjust_beta_x_to_beta_y(self, beta_y):
        self.beta_x = (self.crossing_angle*beta_y/(2*self.hourglass_factor))**2/self.emittance_x()
        
    def _penalty_adjust_voltage_for_momentum_acceptance(self,voltage0,momentum_acceptance):
        if voltage0[0] <= self.energy_loss_per_turn*1E9:
            return 10.0
        self.voltage = voltage0[0]
        return np.abs(momentum_acceptance-self.momentum_acceptance())

    def adjust_voltage_for_momentum_acceptance(self,momentum_acceptance=0.02):
        opt_result = minimize(self._penalty_adjust_voltage_for_momentum_acceptance,x0=[self.energy_loss_per_turn*1.2E9],args=(momentum_acceptance),method='Nelder-mead')

        return opt_result.x[0]

    def _penalty_adjust_voltage_for_qs(self,voltage0,qs):
        if voltage0[0] <= self.energy_loss_per_turn*1E9:
            return 10.0
        self.voltage = voltage0[0]
        return np.abs(qs-self.q_s())

    def adjust_voltage_for_qs(self,qs=0.02):
        opt_result = minimize(self._penalty_adjust_voltage_for_qs,x0=[self.energy_loss_per_turn*1.2E9],args=(qs),method='Nelder-mead')

        return opt_result.x[0]

    def _penalty_adjust_momentum_compaction_for_momentum_spread(self,params0,momentum_spread):
        if params0[0] <= 0.0:
            return 10.0
        self.momentum_compaction = params0[0]
        return np.abs(momentum_spread-self.sigma_delta())/momentum_spread

    def adjust_momentum_compaction_for_momentum_spread(self,momentum_spread=1E-3):
        opt_result = minimize(self._penalty_adjust_momentum_compaction_for_momentum_spread,x0=[1E-3],args=(momentum_spread),method='Nelder-mead')

        return opt_result.x[0]

    def _penalty_adjust_voltage_and_momentum_compaction_for_momentum_acceptance_and_momentum_spread(self,params0,momentum_acceptance,momentum_spread):
        if params0[0] <= self.energy_loss_per_turn*1E9:
            return 10.0
        if params0[1] <= 0.0:
            return 10.0
        self.voltage = params0[0]
        self.momentum_compaction = params0[1]
        return np.abs(momentum_acceptance-self.momentum_acceptance())/momentum_acceptance + np.abs(momentum_spread-self.sigma_delta())/momentum_spread

    def adjust_voltage_and_momentum_compaction_for_momentum_acceptance_and_momentum_spread(self,momentum_acceptance=0.02,momentum_spread=1E-3):
        opt_result = minimize(self._penalty_adjust_voltage_and_momentum_compaction_for_momentum_acceptance_and_momentum_spread,x0=[self.energy_loss_per_turn*1.2E9,1E-3],args=(momentum_acceptance,momentum_spread),method='Nelder-mead')

        return opt_result.x[0]

    def _penalty_adjust_betastarx_for_xz_param(self,betax0,xz_param):
        if betax0[0] <= 0.0:
            return 10.0
        self.beta_x = betax0[0]
        return np.abs(xz_param-self.xz_parameter())

    def adjust_betastarx_for_xz_param(self,xz_param=0.25):
        opt_result = minimize(self._penalty_adjust_betastarx_for_xz_param,x0=[self.beta_x],args=(xz_param),method='Nelder-mead')

        return opt_result.x[0]

    def _penalty_adjust_partition_to_emittance_x(self,i4i2,emittance_x):
        self.i4i2 = i4i2[0]
        return np.abs(emittance_x-self.emittance_x())

    def adjust_partition_to_emittance_x(self, emittance_x = 1E-9):
        opt_result = minimize(self._penalty_adjust_partition_to_emittance_x,x0=[0.1],args=(emittance_x),method='Nelder-mead')
        return opt_result.x[0]

    def _penalty_adjust_bunch_intensity_to_xi_y_max(self,intensity0,xi_y_max):
        self.bunch_intensity = intensity0[0]
        return np.abs(xi_y_max-self.xi_y())

    def adjust_bunch_intensity_to_xi_y_max(self, xi_y_max = 0.1):
        opt_result = minimize(self._penalty_adjust_bunch_intensity_to_xi_y_max,x0=[1E11],args=(xi_y_max),method='Nelder-mead')
        return opt_result.x[0]

    def _penalty_adjust_beamstrahlung_factor_to_sigmaz(self,beamstrahlung_factor0,sigmaz):
        self.beamstrahlung_factor = beamstrahlung_factor0[0]
        return np.abs(sigmaz-self.sigma_z())

    def adjust_beamstrahlung_factor_to_sigmaz(self, sigmaz):
        opt_result = minimize(self._penalty_adjust_beamstrahlung_factor_to_sigmaz,x0=[100],args=(sigmaz),method='Nelder-mead')
        return opt_result.x[0]
        
    def print_parameter_list(self):
        print(f"  Momentum compaction: {self.momentum_compaction:.3e}")
        print(f"  Crossing angle: {self.crossing_angle*1e3:.1f} mrad")
        print(f"  Energy loss per turn: {self.energy_loss_per_turn:.3f} GeV")
        print(f"  RF voltage: {self.voltage:.3e}")
        print(f"  xi_x: {self.xi_x():.4f}")
        print(f"  xi_y: {self.xi_y():.4f}")
        print(f"  Qs: {self.q_s():.4f}")
        print(f"  beta s: {self.beta_s():.4f}")
        print(f"  sigma_z: {self.sigma_z()*1e3:.1f} mm")
        print(f"  sigma_z_sr: {self.sigma_z_sr()*1e3:.1f} mm")
        print(f"  sigma_delta: {self.sigma_delta()*1e2:.3f} % ({self.beamstrahlung_model})")
        print(f"  sigma_delta_sr: {self.sigma_delta_sr()*1e2:.3f} %")
        print(f"  SS BS / length factors: {self.beamstrahlung_factor:.3f} / {self.bunch_length_factor:.3f}")
        print(f"  tau_z: {self.tau_z():.1f} turns")
        print(f"  beta_x: {self.beta_x*1e3:.2f} mm")
        print(f"  beta_y: {self.beta_y()*1e3:.3f} mm")
        print(f"  emittance x: {self.emittance_x()*1e9:.3f} nm")
        print(f"  emittance y: {self.emittance_y()*1e12:.3f} pm")
        print(f"  momentum acceptance: {self.momentum_acceptance()*100:.4f} %")
        print(f"  bunch intensity: {self.bunch_intensity:.2e} particles")
        print(f"  Nb. bunches: {self.n_bunch:.2f}")
        print(f"  instantaneous luminosity: {self.luminosity()/1e34:.3f} x 10^34 cm^-2 s^-1")
        print(f"  natural spin tune spread / Qs: {self.natural_spin_tune_spread()/self.q_s():.4f}")
        print(f"  interaction_length: {self.interaction_length()*1e3:.3f} mm (err {self.error_on_interaction_length()*100:.2f}%)")
        print(f"  beta*y/interaction_length: {self.hourglass_factor:.4f}")
        print(f"  Piwinski: {self.piwinski():.4f}")
        print(f"  {self.n_ip}xi_x/Qs: {self.xz_parameter():.4f}")
        print(f"  Sync. / BS rad power: {self.tot_sr_power()*1E-6:.1f} / {self.n_ip*self.beamstrahlung_power_per_ip()*1E-6:.2f} MW")
        print(f"  X-Y emittance ratio: {self.xy_emittance_ratio:.3f}")
        if self.beamstrahlung_lifetime() < 36000:
            print(f"  Beamstrahlung lifetime: {self.beamstrahlung_lifetime():.1f}s")
        if self.i4i2 != 0.0:
            print(f" i4/i2: {self.i4i2}")


class _reference_generator(machine_and_beam_parameters_generator):
    """Use the measured IP optics and tagged RF harmonic in the CERN beam calculator."""

    def beta_y(self):
        """Return the mean vertical beta at the collision points [m]."""
        return self.betastar_y

    def harmonic_number(self):
        """Use the operating point's harmonic for the RF momentum acceptance."""
        return self.rf_harmonic


class _ramp_beam_parameters(machine_and_beam_parameters_generator):
    """Supply the lattice damping, synchrotron motion and IP beam sizes to CERN's equilibrium."""

    def __init__(self, beam, collisions, ip_betas, strength):
        super().__init__()
        self.energy = beam['energy'] * 1e-9  # GeV
        self.crossing_angle = horizontal_crossing_angle(collisions)
        # Twiss supplies the beam sizes. The radiation integrals also need the charge at this step.
        self.bunch_intensity = strength * beam['bunch_population']
        self.beamstrahlung_model = 'nohg_nocw'
        self.bunch_length_factor = beam['beamstrahlung_factor']
        self.n_ip = len(ip_betas)
        self.beam = beam
        beta_x, beta_y = ip_betas.T
        self.ip_sigma_x = np.sqrt(beta_x * beam['emittance_x'])
        self.ip_sigma_y = np.sqrt(beta_y * beam['emittance_y'])

    def sigma_x(self):
        """Horizontal rms size [m] at each collision IP."""
        return self.ip_sigma_x

    def sigma_y(self):
        """Vertical rms size [m] at each collision IP."""
        return self.ip_sigma_y

    def tau_z(self):
        """Longitudinal damping time from the reference lattice [turns]."""
        return self.beam['longitudinal_damping_time']

    def beta_s(self):
        """Longitudinal beta [m] used in the equilibrium, from the reference lattice."""
        beam = self.beam
        return abs(beam['momentum_compaction'] * beam['circumference'] / (2*np.pi*beam['qs']))

    def sigma_delta_sr(self):
        """Natural relative rms energy spread of the reference beam."""
        return self.beam['energy_spread_sr']

    def eqm_bunch_lengths_no_hg_no_cw(self, lengths):
        """Sum beamstrahlung over the IPs and count the ring's synchrotron radiation once."""
        # Each local equation already multiplies its collision terms by n_ip.
        return np.mean(super().eqm_bunch_lengths_no_hg_no_cw(lengths))
