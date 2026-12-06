"""Model and mode select stable local paths for the lattice definitions."""

import ast
import json
from http.client import HTTPResponse, IncompleteRead
from io import BytesIO
from unittest.mock import Mock
from urllib.parse import parse_qs, unquote, urlsplit

import pytest

import lattice_io


@pytest.fixture
def model_root(tmp_path, monkeypatch):
    monkeypatch.setattr(lattice_io, 'MODEL_DEFINITIONS_ROOT', tmp_path)
    return tmp_path


@pytest.mark.parametrize('kind', ['errors', 'knobs'])
@pytest.mark.parametrize('model,mode', [('model-a', 'z'), ('model-a', 'w'), ('model-b', 'z')])
def test_local_definition_path_only_resolves_the_name(model_root, model, mode, kind):
    path = lattice_io.local_definition_path(model, mode, kind)
    assert path == model_root / model / mode / kind / f'fccee_{mode}_{kind}.yaml'
    assert list(model_root.iterdir()) == []


def test_interrupted_lattice_download_can_be_retried(model_root, monkeypatch):
    content = b'{"elements": {}}'
    socket = Mock()
    header = f'HTTP/1.1 200 OK\r\nContent-Length: {len(content)}\r\n\r\n'.encode()
    socket.makefile.return_value = BytesIO(header + content[:6])
    interrupted = HTTPResponse(socket)
    interrupted.begin()
    responses = iter([interrupted, BytesIO(content)])
    monkeypatch.setattr(lattice_io, 'urlopen', lambda url, timeout: next(responses))
    with pytest.raises(IncompleteRead):
        lattice_io.get_model_path('model-a', 'z')

    folder = model_root / 'model-a/z/lattices'
    assert list(folder.glob('*')) == []
    path = lattice_io.get_model_path('model-a', 'z')
    assert path.read_bytes() == content
    assert list(folder.iterdir()) == [path]


@pytest.mark.parametrize('mode', ['z', 'w'])
def test_empty_model_structure_needs_no_definition_files(model_root, mode):
    folder = lattice_io.create_model_folders('model-a', mode)
    assert folder == model_root / 'model-a' / mode
    assert {path.name for path in folder.iterdir()} == {'lattices', 'circuits', 'errors', 'knobs', 'machine_parameters'}
    assert all(path.is_dir() and not list(path.iterdir()) for path in folder.iterdir())


def test_repeated_folder_creation_preserves_all_existing_contents(model_root):
    folder = model_root / 'model-a' / 'z'
    files = {
        'errors/fccee_z_errors.yaml': b'user errors',
        'errors/study_errors.yaml': b'study errors',
        'knobs/fccee_z_knobs.yaml': b'user knobs',
        'other/local_notes.txt': b'other user content',
    }
    for name, content in files.items():
        path = folder / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(content)
    for _ in range(2):
        assert lattice_io.create_model_folders('model-a', 'z') == folder
        assert all((folder / name).read_bytes() == content for name, content in files.items())
    assert (folder / 'lattices').is_dir()
    assert (folder / 'circuits').is_dir()


def test_local_definition_lookup_preserves_existing_recipes(model_root, monkeypatch):
    def no_download(*args, **kwargs):
        pytest.fail('Resolving local destinations must not download definitions')
    monkeypatch.setattr(lattice_io, 'urlopen', no_download)
    for model, tolerance in [('model-a', 1e-5), ('model-b', 2e-5)]:
        path = lattice_io.local_definition_path(model, 'z', 'errors')
        lattice_io.write_yaml(path, dict(tolerance=tolerance))
    for model, tolerance in [('model-a', 1e-5), ('model-b', 2e-5)]:
        path = lattice_io.local_definition_path(model, 'z', 'errors')
        assert lattice_io.read_yaml(path)['tolerance'] == tolerance


def test_write_yaml_creates_the_folder_for_a_custom_definition(model_root):
    path = lattice_io.local_definition_path('model-b', 'w', 'rf')
    assert path == model_root / 'model-b' / 'w' / 'rf' / 'fccee_w_rf.yaml'
    assert not path.parent.exists()
    lattice_io.write_yaml(path, {'frequency_Hz': 400e6})
    assert lattice_io.read_yaml(path) == {'frequency_Hz': 400e6}


def mock_acc_model_lines(monkeypatch, driver, lines):
    """Serve the tagged directory and the requested GitLab line ranges."""
    ranges = []

    def from_tag(url, timeout):
        request = urlsplit(url)
        query = parse_qs(request.query)
        assert query['ref'] == ['lattice-tag']
        if request.path.endswith('/tree'):
            assert query['path'] == ['generate_models']
            names = (driver, 'MachineAndBeamParametersGenerator.py', 'generate_parameter_table_old.py')
            entries = [dict(type='blob', name=name, path=f'generate_models/{name}')
                       for name in names]
            return BytesIO(json.dumps(entries).encode())
        assert unquote(request.path).endswith(f'/files/generate_models/{driver}/blame')
        start = int(query['range[start]'][0])
        end = int(query['range[end]'][0])
        assert 1 <= start <= end
        ranges.append((start, end))
        selected = lines[start - 1:end]
        # GitLab groups consecutive lines by the commit that last changed them.
        groups = [dict(lines=selected[:1]), dict(lines=selected[1:])] if selected else []
        return BytesIO(json.dumps(groups).encode())

    monkeypatch.setattr(lattice_io, 'urlopen', from_tag)
    return ranges


@pytest.mark.parametrize('driver', ['generate_parameter_table.py', '023_generate_parameter_table.py',
                                    '041b_generate_parameter_table.py'])
def test_fetch_only_the_tagged_mode_declarations(monkeypatch, driver):
    lines = ['# Some calculations precede the operating points.'] * 80 + [
        'mode_dict = {}',
        "mode_dict['z'] = {'energy': 45.6}",
        '',
        '# W operating point',
        "mode_dict['w'] = {",
        "    'energy': 80,",
        '}',
        'run_optics_calculation()',
    ] + ['report_result()'] * 500
    ranges = mock_acc_model_lines(monkeypatch, driver, lines)
    source = lattice_io.get_mode_definitions('lattice-tag')
    definitions = ast.parse(source).body
    assert all(isinstance(stmt, ast.Assign) for stmt in definitions)
    assert [ast.literal_eval(stmt.value) for stmt in definitions] == [{}, {'energy': 45.6}, {'energy': 80}]
    assert max(end for _, end in ranges) < len(lines)


def test_missing_mode_declarations_raise(monkeypatch):
    mock_acc_model_lines(monkeypatch, 'generate_parameter_table.py', ['compute_the_table()'])
    with pytest.raises(ValueError, match='mode_dict'):
        lattice_io.get_mode_definitions('lattice-tag')


@pytest.mark.parametrize('matches', [[], ['001_generate_parameter_table.py', '002_generate_parameter_table.py']])
def test_parameter_script_requires_one_match_across_all_pages(monkeypatch, matches):
    names = matches[:1] + ['helper.py'] * (100 - len(matches[:1]))
    pages = [names, matches[1:]]

    def tree_page(url, timeout):
        page = int(parse_qs(urlsplit(url).query)['page'][0])
        entries = [dict(type='blob', name=name, path=f'generate_models/{name}') for name in pages[page - 1]]
        return BytesIO(json.dumps(entries).encode())

    monkeypatch.setattr(lattice_io, 'urlopen', tree_page)
    with pytest.raises(ValueError, match='expected one generate_parameter_table.py'):
        lattice_io.find_parameter_script('lattice-tag')


@pytest.mark.parametrize('mode', ['z', 'w'])
def test_git_download_and_cache_reuse(tmp_path, monkeypatch, mode):
    payload = b'{"elements": {}, "lines": {}}'
    monkeypatch.chdir(tmp_path)
    (tmp_path / 'exact_tag').write_text('Unrelated file with the same name as the tag')
    monkeypatch.setattr(lattice_io, 'MODEL_DEFINITIONS_ROOT', tmp_path / 'model_definitions')
    downloaded = (tmp_path / 'model_definitions' / 'exact_tag'
                  / mode / 'lattices' / f'fccee_{mode}.json')
    calls = []

    def fetch(url, timeout):
        calls.append(url)
        return BytesIO(payload)

    monkeypatch.setattr(lattice_io, 'urlopen', fetch)
    assert not downloaded.parent.parent.exists()
    assert lattice_io.get_model_path('exact_tag', mode) == downloaded
    assert downloaded.read_bytes() == payload
    # Lattice retrieval creates only its parent; full structure creation is separate.
    assert {folder.name for folder in downloaded.parent.parent.iterdir()} == {'lattices'}
    assert 'ref=exact_tag' in calls[0]
    assert f'lattices%2F{mode}%2Ffccee_{mode}.json' in calls[0]
    downloaded.write_bytes(b'local edit')
    assert lattice_io.get_model_path('exact_tag', mode) == downloaded
    assert downloaded.read_bytes() == b'local edit'
    assert len(calls) == 1
