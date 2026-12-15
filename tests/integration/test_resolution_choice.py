"""The Experiment page's resolution selector and the resolution row of the Analysis table (#272).

Run against the real library: which resolution smears an experiment, and
whether the model's percentage acts, are the library's answers.
"""

import numpy as np
import pytest
from easyreflectometry import Project
from easyreflectometry.model import PercentageFwhm
from easyscience import global_object

from easyreflectometry_app.Backends.Py.experiment import Experiment
from easyreflectometry_app.Backends.Py.logic.models import Models
from easyreflectometry_app.Backends.Py.logic.parameters import Parameters


@pytest.fixture(autouse=True)
def clear_global_map():
    global_object.registry.clear()
    yield
    global_object.registry.clear()


def _write_file(path, relative_sigma_q=None):
    q = np.linspace(0.01, 0.3, 40)
    r = np.exp(-40 * q) + 1e-6
    columns = [q, r, 0.05 * r] + ([] if relative_sigma_q is None else [relative_sigma_q * q])
    np.savetxt(path, np.column_stack(columns))
    return path


def _project(tmp_path, relative_sigma_q=0.01) -> Project:
    project = Project()
    project.default_model()
    project.load_new_experiment(_write_file(tmp_path / 'data.txt', relative_sigma_q))
    project.current_experiment_index = 0
    return project


def _resolution_row(project):
    return next(row for row in Parameters(project).all_parameters() if row['object'] is project.models[0].resolution)


class TestSelector:
    def test_measured_data_switch_both_ways(self, tmp_path):
        project = _project(tmp_path)
        logic = Models(project)
        assert (logic.resolution_kind, logic.has_measured_resolution, logic.resolution_description) == ('data', True, '')

        assert logic.set_resolution_from_data(False) is True
        assert logic.resolution_kind == 'constant'
        assert logic.resolution_at(0) == '5.0'
        assert logic.set_resolution_from_data(False) is False  # no change

        assert logic.set_resolution_from_data(True) is True
        assert logic.resolution_kind == 'data'

    def test_from_data_is_refused_without_a_resolution_column(self, tmp_path):
        project = _project(tmp_path, relative_sigma_q=None)
        logic = Models(project)

        assert logic.has_measured_resolution is False
        assert logic.set_resolution_from_data(True) is False
        assert logic.resolution_kind == 'constant'

    def test_a_typed_percentage_widens_the_bound_and_bad_values_are_refused(self, tmp_path):
        project = _project(tmp_path)
        logic = Models(project)
        logic.set_resolution_from_data(False)

        assert logic.set_resolution_at(0, '150') is True
        assert (project.models[0].resolution.value, project.models[0].resolution.max) == (150.0, 150.0)
        assert logic.set_resolution_at(0, '-1') is False
        assert logic.set_resolution_at(0, 'nan') is False
        assert project.models[0].resolution.value == 150.0

    def test_a_resolution_of_the_data_own_is_described(self, tmp_path):
        project = _project(tmp_path)
        project.experiments[0].resolution_function = PercentageFwhm(2.0)  # as an older project has it
        logic = Models(project)

        assert (logic.resolution_kind, logic.resolution_description) == ('other', '2 % (own)')
        assert logic.set_resolution_from_data(False) is True
        assert logic.resolution_kind == 'constant'

    def test_polarized_channels_that_differ_are_mixed(self, tmp_path):
        project = Project()
        project.default_model()
        channels = {'pp': _write_file(tmp_path / 'pp.txt', 0.01), 'mm': _write_file(tmp_path / 'mm.txt')}
        project.load_polarized_experiment(channels)
        project.current_experiment_index = 0
        logic = Models(project)

        assert (logic.resolution_kind, logic.resolution_description) == ('other', 'Mixed')
        assert logic.has_measured_resolution is False

    def test_the_backend_signals_a_change_only(self, tmp_path, qcore_application):
        experiment = Experiment(_project(tmp_path))
        changes = []
        experiment.externalExperimentChanged.connect(lambda: changes.append(experiment.resolutionKind))

        experiment.setResolutionFromData(True)  # already from data
        experiment.setResolutionFromData(False)

        assert changes == ['constant']
        assert experiment.resolutionFromDataAvailable is True


class TestParameterTable:
    def test_the_resolution_row_is_an_experiment_parameter_in_percent_bounds(self, tmp_path):
        project = _project(tmp_path)
        Models(project).set_resolution_from_data(False)

        row = _resolution_row(project)

        assert row['experiment'] is True
        assert row['kind'] == 'parameter'
        assert row['physicalRange'] == [0.0, 100.0]

    def test_unused_while_every_dataset_uses_its_measured_resolution(self, tmp_path):
        project = _project(tmp_path)
        parameters = Parameters(project)

        row = _resolution_row(project)

        assert (row['kind'], row['dependency'], row['fit']) == ('inactive', 'unused (resolution from data)', False)
        assert parameters.set_parameter_fit(row['alias'], True) is False
        assert project.models[0].resolution.fixed

    def test_active_without_data(self):
        project = Project()
        project.default_model()

        assert _resolution_row(project)['kind'] == 'parameter'
