"""Execute individual VS Code cells from the constructor in an interactive namespace."""

from pathlib import Path

script = Path(__file__).resolve().parents[1] / 'lattice_preparation' / '000_construct_lattice.py'


def cell_source(label):
    """Return a numbered cell, or the part of the circuits cell that uses the local catalogue."""
    if label == 'local circuits':
        source = cell_source(5)
        return source[source.index('catalogue = inputs.read_yaml'):]
    for cell in script.read_text().split('# %% ')[1:]:
        title, _, source = cell.partition('\n')
        if title.partition('. ')[0] == str(label):
            return source
    raise AssertionError(f'Missing constructor cell {label!r}')


def run_cells(namespace, *labels):
    for label in labels:
        exec(compile(cell_source(label), str(script), 'exec'), namespace)
    return namespace


def settings_namespace():
    namespace = dict(__file__=str(script), __name__='interactive_constructor_test',
                     beam='p', line_name='test_ring', opposing_beam_line=None, opposing_beam_line_name=None,
                     opposing_beam_input_files=None, opposing_beam_parameters=None,
                     magnet_bore_definitions=None)
    run_cells(namespace, 1, 2)
    namespace['beam_selection'] = 'p'  # The default test fixture contains a single positron line.
    return namespace


def run_loading_cells(**settings):
    """Run the constructor loader with the supplied settings."""
    namespace = settings_namespace()
    namespace.update(**settings)
    return run_cells(namespace, 3)


def run_preparation_cells(**settings):
    namespace = run_loading_cells(**settings)
    return run_cells(namespace, 4, 'local circuits', 6, 8, 9, 10)


def run_optics_cells(line, ips):
    namespace = settings_namespace()
    namespace['line'] = line
    namespace['beam_beam_settings']['ips'] = ips
    return run_cells(namespace, 7)


def run_radiation_cells(line):
    namespace = settings_namespace()
    namespace['line'] = line
    return run_cells(namespace, 11)


def run_beam_cells(line, twiss, **settings):
    namespace = settings_namespace()
    namespace.update(line=line, tw6d=twiss, **settings)
    return run_cells(namespace, 6, 12)
