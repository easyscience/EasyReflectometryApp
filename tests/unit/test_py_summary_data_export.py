"""The Summary page's data export reports what it wrote, or why it failed, instead of raising."""

import numpy as np
import pytest
from easyreflectometry import Project
from easyscience import global_object

from easyreflectometry_app.Backends.Py.summary import Summary


@pytest.fixture(autouse=True)
def clear_global_map():
    global_object.registry.clear()
    yield
    global_object.registry.clear()


@pytest.fixture
def summary(tmp_path, qcore_application):
    project = Project()
    project.set_path_project_parent(tmp_path)
    project.default_model()
    q = np.linspace(0.01, 0.3, 10)
    path = tmp_path / 'run.txt'
    np.savetxt(path, np.column_stack([q, np.exp(-40 * q), 0.01 * np.ones_like(q)]))
    project.load_new_experiment(str(path))
    return Summary(project)


def _finished(summary):
    received = []
    summary.dataExportingFinished.connect(lambda *args: received.append(args))
    return received


def test_saving_reports_the_folder_and_the_files(summary, tmp_path):
    received = _finished(summary)
    summary.setDataFileName('fit')

    summary.saveData(str(tmp_path / 'out'), 'CSV')

    [(success, folder, message)] = received
    assert (success, folder) == (True, str(tmp_path / 'out'))
    # the experiment, and the model's SLD and volume fraction profiles: one name per line,
    # so long names do not make the confirmation dialog too wide
    written = sorted(path.name for path in (tmp_path / 'out').iterdir())
    assert sorted(message.split('\n')) == written
    assert [name[-4:] for name in written] == ['.csv', '.csv', '.csv']
    assert all(name.startswith('fit_') for name in written)


def test_a_long_list_names_the_first_files_and_counts_the_rest(summary, tmp_path, monkeypatch):
    import easyreflectometry_app.Backends.Py.summary as summary_module

    monkeypatch.setattr(summary_module, 'MAX_LISTED_DATA_FILES', 2)
    received = _finished(summary)

    summary.saveData(str(tmp_path / 'out'), 'DAT')

    [(_, _, message)] = received
    lines = message.split('\n')
    assert len(lines) == 3
    assert lines[2] == '... and 1 more'


def test_without_a_folder_the_project_folder_is_used(summary):
    received = _finished(summary)

    summary.saveData('', 'DAT')

    [(success, folder, _)] = received
    assert success is True
    assert folder == summary.dataFolderPath


def test_a_failure_is_reported_not_raised(summary, tmp_path):
    received = _finished(summary)

    summary.saveData(str(tmp_path), 'xlsx')

    [(success, _, message)] = received
    assert success is False
    assert 'Unknown data format' in message
