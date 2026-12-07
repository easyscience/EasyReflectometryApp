"""Data, model curves, SLD and volume fraction profiles exported as text, from a real library project."""

import csv

import easyreflectometry
import matplotlib
import numpy as np
import pytest
from easyreflectometry import Project
from easyreflectometry.sample import LayerMagnetism
from easyreflectometry.sample import volume_fraction_profile
from easyscience import global_object

from easyreflectometry_app.Backends.Py.logic.data_export import export_data
from easyreflectometry_app.Backends.Py.logic.summary import Summary


@pytest.fixture(autouse=True)
def clear_global_map():
    global_object.registry.clear()
    yield
    global_object.registry.clear()


def _write(path, q, scale=1.0, sigma_q=True):
    r = scale * np.exp(-40 * q) + 1e-6
    columns = [q, r, 0.05 * r] + ([0.02 * q] if sigma_q else [])
    np.savetxt(path, np.column_stack(columns))
    return str(path)


def _read_dat(path):
    header = [line for line in path.read_text(encoding='utf-8').splitlines() if line.startswith('#')]
    return header, np.loadtxt(path, ndmin=2)


def test_one_file_per_experiment_and_per_model(tmp_path):
    project = Project()
    project.default_model()
    q = np.linspace(0.01, 0.3, 30)
    project.load_new_experiment(_write(tmp_path / 'first.txt', q))
    project.load_new_experiment(_write(tmp_path / 'second.txt', q, scale=0.5, sigma_q=False))
    project.experiments[0].name = 'D2O run'
    project.experiments[1].name = 'H2O'

    written = export_data(project, tmp_path / 'out', 'fit', 'DAT')

    model_name = project.models[0].name
    assert [path.name for path in written] == [
        'fit_D2O_run.dat',
        'fit_H2O.dat',
        f'fit_{model_name}_sld.dat',
        f'fit_{model_name}_volume_fraction.dat',
    ]
    header, table = _read_dat(written[0])
    assert header[0] == '# D2O run'
    assert header[-1] == '# Qz R sR sQz R_model residual'
    experiment = project.experiments[0]
    model = project.model_data_for_experiment_at_index(0).y
    np.testing.assert_allclose(table[:, 0], experiment.x)
    np.testing.assert_allclose(table[:, 1], experiment.y)
    np.testing.assert_allclose(table[:, 2], np.sqrt(experiment.ye))
    np.testing.assert_allclose(table[:, 3], np.sqrt(experiment.xe))
    np.testing.assert_allclose(table[:, 4], model, rtol=1e-9)
    np.testing.assert_allclose(table[:, 5], (experiment.y - model) / np.sqrt(experiment.ye), rtol=1e-6)

    _, sld = _read_dat(written[2])
    profile = project.sld_data_for_model_at_index(0)
    np.testing.assert_allclose(sld[:, 0], profile.x)
    np.testing.assert_allclose(sld[:, 1], profile.y)


def test_csv_has_a_header_row_and_blank_cells_for_missing_values(tmp_path):
    project = Project()
    project.default_model()
    q = np.linspace(0.01, 0.3, 10)
    project.load_new_experiment(_write(tmp_path / 'bare.txt', q, sigma_q=False))
    project.experiments[0].xe = None  # no resolution column at all

    written = export_data(project, tmp_path, '', 'csv')

    with open(written[0], newline='', encoding='utf-8') as file:
        rows = list(csv.reader(file))
    assert rows[0] == ['Qz (1/angstrom)', 'R', 'sR', 'sQz (1/angstrom)', 'R_model', 'residual ((R - R_model) / sR)']
    assert len(rows) == 1 + q.size
    assert rows[1][3] == ''  # sQz unknown
    assert float(rows[1][0]) == pytest.approx(q[0])


def test_polarized_channels_and_magnetic_profiles(tmp_path):
    project = Project()
    project.calculator = 'refl1d'
    project.default_model()
    project.models[0].sample[1].layers[0].magnetism = LayerMagnetism(rho_m=3.0)
    q = np.linspace(0.01, 0.2, 15)
    project.load_polarized_experiment({'pp': _write(tmp_path / 'up.dat', q, 1.2), 'mm': _write(tmp_path / 'down.dat', q, 0.8)})
    project.experiments[0].name = 'Fe'

    written = export_data(project, tmp_path / 'out', 'x', 'DAT')

    names = [path.name for path in written]
    assert names[:2] == ['x_Fe_pp.dat', 'x_Fe_mm.dat']
    _, pp = _read_dat(written[0])
    np.testing.assert_allclose(pp[:, 4], project.model_data_for_experiment_at_index(0, channel='pp').y, rtol=1e-9)
    header, sld = _read_dat(written[2])
    assert header[-1] == '# z SLD rho_M SLD_up SLD_down theta_M'
    profiles = project.magnetic_sld_data_for_model_at_index(0)
    np.testing.assert_allclose(sld[:, 2], profiles['rho_m'].y)
    # θM only where there is a moment; NaN elsewhere.
    assert np.isnan(sld[:, 5]).any() and not np.isnan(sld[:, 5]).all()


def test_names_are_made_safe_and_unique(tmp_path):
    project = Project()
    project.default_model()
    q = np.linspace(0.01, 0.3, 5)
    project.load_new_experiment(_write(tmp_path / 'a.txt', q))
    project.load_new_experiment(_write(tmp_path / 'b.txt', q))
    project.experiments[0].name = 'run/1: D2O'
    project.experiments[1].name = 'run/1: D2O'

    written = export_data(project, tmp_path / 'out', 'p', 'DAT')

    assert [path.name for path in written[:2]] == ['p_run_1_D2O.dat', 'p_run_1_D2O_2.dat']


def test_unknown_format_is_refused(tmp_path):
    project = Project()
    project.default_model()
    with pytest.raises(ValueError, match='Unknown data format'):
        export_data(project, tmp_path, 'p', 'xlsx')


def test_one_volume_fraction_file_per_model_on_a_one_angstrom_grid(tmp_path):
    project = Project()
    project.default_model()

    written = export_data(project, tmp_path, 'p', 'DAT')

    path = written[-1]
    assert path.name == f'p_{project.models[0].name}_volume_fraction.dat'
    header, table = _read_dat(path)
    profile = volume_fraction_profile(project.models[0].sample, max_delta_z=1.0)
    assert header[0] == f'# Volume fraction profile of {project.models[0].name}'
    assert header[1].startswith(f'# {profile.z.size} points, ')
    assert header[2] == f'# easyreflectometry {easyreflectometry.__version__}'
    assert header[-1] == '# z ' + ' '.join(f'phi_{label}' for label in profile.labels.values())
    assert profile.z[1] - profile.z[0] <= 1.0
    np.testing.assert_allclose(table[:, 0], profile.z)
    for column, values in enumerate(profile.fractions.values(), start=1):
        np.testing.assert_allclose(table[:, column], values)


def test_the_volume_fraction_csv_has_named_columns_and_no_notes(tmp_path):
    project = Project()
    project.default_model()

    written = export_data(project, tmp_path, '', 'CSV')

    with open(written[-1], newline='', encoding='utf-8') as file:
        rows = list(csv.reader(file))
    labels = volume_fraction_profile(project.models[0].sample).labels.values()
    assert rows[0] == ['z (angstrom)'] + [f'phi_{label}' for label in labels]
    assert all(row and row[0][0] in '-0123456789' for row in rows[1:])


def test_make_plot_adds_the_current_models_volume_fraction_panel(tmp_path):
    matplotlib.use('Agg')
    project = Project()
    project.default_model()
    logic = Summary(project)

    assert len(logic.make_plot(16.0, 8.0).axes) == 2
    figure = logic.make_plot(16.0, 8.0, include_volume_fraction=True)

    reflectivity, sld, volume_fraction = figure.axes
    profile = volume_fraction_profile(project.models[0].sample)
    assert [line.get_label() for line in volume_fraction.lines] == list(profile.labels.values())
    assert volume_fraction.get_title() == project.models[0].name
    assert volume_fraction.get_ylabel() == 'Volume fraction'


def test_make_plot_stacks_the_panels_one_per_row(tmp_path):
    # Side by side, a long legend squeezed the other panels to slivers; one per row
    # every panel gets the full width, and the two z panels share their axis.
    matplotlib.use('Agg')
    project = Project()
    project.default_model()
    figure = Summary(project).make_plot(16.0, 12.0, include_volume_fraction=True)
    figure.canvas.draw()

    reflectivity, sld, volume_fraction = figure.axes
    boxes = [axis.get_position() for axis in figure.axes]
    assert boxes[0].y0 > boxes[1].y1 and boxes[1].y0 > boxes[2].y1  # top to bottom
    assert all(box.width > 0.6 for box in boxes)
    assert volume_fraction.get_shared_x_axes().joined(volume_fraction, sld)
    # The volume fraction legend sits beside its panel, not over the profiles.
    assert volume_fraction.get_legend().get_window_extent().x0 >= volume_fraction.get_window_extent().x1
