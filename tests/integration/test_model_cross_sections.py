"""Model spin cross-sections on the sample page reflectivity chart.

The SLD chart splits a magnetic model into rho-up/rho-down; the reflectivity
chart next to it draws a single curve, the unpolarized reflectivity
(R++ + R+- + R-+ + R--) / 2. It used to be the up-up cross-section alone
(issue #499). These tests pin both halves: the split being available, and the
plain curve being the unpolarized average of the cross-sections.

As in test_magnetic_display.py, the regression that matters most is the first
one: a project without magnetism must behave exactly as it did before.
"""

from pathlib import Path

import numpy as np
from easyscience import global_object

from easyreflectometry_app.Backends.Py.plotting_1d import Plotting1d

ROOT = Path(__file__).resolve().parents[2]


def _plain_project():
    from easyreflectometry import Project as RealProject

    global_object.registry.clear()
    project = RealProject()
    project.calculator = 'refl1d'
    project.default_model()
    return project


def _magnetic_project(rho_m: float = 3.0, theta_m: float = 270.0):
    from easyreflectometry.sample import LayerMagnetism

    project = _plain_project()
    # The middle assembly is the only real layer of the default model.
    project.models[0].sample[1].layers[0].magnetism = LayerMagnetism(rho_m=rho_m, theta_m=theta_m)
    return project


def _y_values(points: list) -> np.ndarray:
    return np.array([point['y'] for point in points])


def _unpolarized_from_channels(up_up: np.ndarray, down_down: np.ndarray) -> np.ndarray:
    """The plain curve of a moment collinear with the field, in chart units (log10 R).

    Without spin-flip both spin-flip channels hold only the background, which
    the unpolarized sum carries once, so it is the mean of R++ and R--."""
    return np.log10(0.5 * (10.0**up_up + 10.0**down_down))


class TestNonMagneticProjectIsUnchanged:
    def test_no_cross_sections_are_drawn(self, qcore_application):
        plotting = Plotting1d(project_lib=_plain_project(), parent=None)

        assert plotting.showModelChannels is False
        assert plotting.getSampleChannelDataPointsForModel(0, 'pp') == []

    def test_asking_for_them_anyway_draws_nothing(self, qcore_application):
        """The control is hidden without magnetism; the backend must agree."""
        plotting = Plotting1d(project_lib=_plain_project(), parent=None)

        plotting.setShowModelChannels(True)

        assert plotting.getSampleChannelDataPointsForModel(0, 'mm') == []

    def test_sample_range_is_the_plain_range(self, qcore_application):
        project = _plain_project()
        plotting = Plotting1d(project_lib=project, parent=None)

        plain = project.sample_data_for_model_at_index(0)
        min_x, max_x, _, max_y = plotting._get_all_models_sample_range()

        assert (min_x, max_x) == (plain.x.min(), plain.x.max())
        assert max_y == np.log10(plain.y[plain.y > 0].max())


class TestCrossSectionsOfAMagneticModel:
    def test_the_plain_curve_is_the_unpolarized_average(self, qcore_application):
        """Issue #499: the single curve was R↑↑, drawn under the R↑↑ curve.

        If this fails the note in the Magnetic profile group is wrong.
        """
        plotting = Plotting1d(project_lib=_magnetic_project(), parent=None)

        plain = _y_values(plotting.getSampleDataPointsForModel(0))
        up_up = _y_values(plotting.getSampleChannelDataPointsForModel(0, 'pp'))
        down_down = _y_values(plotting.getSampleChannelDataPointsForModel(0, 'mm'))

        assert up_up.size == plain.size
        assert not np.allclose(up_up, plain)
        np.testing.assert_allclose(plain, _unpolarized_from_channels(up_up, down_down), rtol=1e-9)

    def test_down_down_departs_from_it(self, qcore_application):
        plotting = Plotting1d(project_lib=_magnetic_project(), parent=None)

        plain = _y_values(plotting.getSampleDataPointsForModel(0))
        down_down = _y_values(plotting.getSampleChannelDataPointsForModel(0, 'mm'))

        assert down_down.size == plain.size
        assert not np.allclose(down_down, plain)

    def test_the_curves_are_drawn_without_resolution_smearing(self, qcore_application):
        """The plain curve is ideal; a smeared cross-section next to it would
        compare the model against itself under two different instruments."""
        from unittest.mock import patch

        from easyreflectometry.model import PercentageFwhm

        project = _magnetic_project()
        project.models[0].resolution_function = PercentageFwhm(5.0)
        model_resolution = project.models[0].resolution_function
        plotting = Plotting1d(project_lib=project, parent=None)
        wrapper = project.models[0].interface()._wrapper

        # The zero width is bound to the calculation: nothing is (re-)registered
        # on the calculator, which a fit in the worker thread reads concurrently.
        with patch.object(wrapper, 'set_resolution_function', wraps=wrapper.set_resolution_function) as registered:
            up_up = _y_values(plotting.getSampleChannelDataPointsForModel(0, 'pp'))
            down_down = _y_values(plotting.getSampleChannelDataPointsForModel(0, 'mm'))
            plain = _y_values(plotting.getSampleDataPointsForModel(0))

        # Smearing only the plain curve would break the average.
        np.testing.assert_allclose(plain, _unpolarized_from_channels(up_up, down_down), rtol=1e-9)
        assert not registered.called
        # ... and the model keeps the resolution it came with.
        assert project.models[0].resolution_function is model_resolution

    def test_points_follow_the_rq4_plot_mode(self, qcore_application):
        plotting = Plotting1d(project_lib=_magnetic_project(), parent=None)

        plain_mode = _y_values(plotting.getSampleChannelDataPointsForModel(0, 'mm'))
        plotting._plot_rq4 = True
        plotting._model_channel_cache = {}
        rq4_mode = _y_values(plotting.getSampleChannelDataPointsForModel(0, 'mm'))

        assert not np.allclose(plain_mode, rq4_mode)

    def test_unknown_channel_is_rejected(self, qcore_application):
        plotting = Plotting1d(project_lib=_magnetic_project(), parent=None)

        assert plotting.getSampleChannelDataPointsForModel(0, 'nonsense') == []

    def test_the_split_is_off_until_asked_for(self, qcore_application):
        """R↓↓ genuinely departs from R↑↑, so the headline chart of an existing
        project is not silently changed."""
        plotting = Plotting1d(project_lib=_magnetic_project(), parent=None)
        emitted = {'count': 0}
        plotting.magneticProfileChanged.connect(lambda: emitted.__setitem__('count', emitted['count'] + 1))

        assert plotting.showModelChannels is False

        plotting.setShowModelChannels(True)
        assert plotting.showModelChannels is True
        assert emitted['count'] == 1

        # A repeated toggle changes nothing, so it must not redraw either.
        plotting.setShowModelChannels(True)
        assert emitted['count'] == 1

    def test_a_parameter_change_recomputes_the_curves(self, qcore_application):
        project = _magnetic_project(rho_m=3.0)
        plotting = Plotting1d(project_lib=project, parent=None)
        plotting.setShowModelChannels(True)

        before = _y_values(plotting.getSampleChannelDataPointsForModel(0, 'mm'))
        project.models[0].sample[1].layers[0].magnetism.rho_m.value = 1.0
        plotting.refreshSamplePage()
        after = _y_values(plotting.getSampleChannelDataPointsForModel(0, 'mm'))

        assert not np.allclose(before, after)


class TestGuiWiring:
    """The control is only useful if it reaches the charts."""

    def test_the_switch_sits_with_the_magnetic_profile_ones(self):
        group = (
            ROOT / 'src' / 'easyreflectometry_app' / 'Gui' / 'Pages' / 'Sample' / 'Sidebar' / 'Basic' / 'Groups'
            / 'MagneticProfile.qml'
        ).read_text(encoding='utf-8')

        assert 'plottingSetShowModelChannels' in group
        # Hidden entirely until a layer is magnetic, like the SLD controls.
        assert 'plottingAnyModelHasMagnetism' in group

    def test_sample_chart_draws_the_cross_sections(self):
        view = (
            ROOT / 'src' / 'easyreflectometry_app' / 'Gui' / 'Pages' / 'Sample' / 'MainContent' / 'CombinedView.qml'
        ).read_text(encoding='utf-8')
        assert 'ChannelCurves.js' in view
        assert 'ChannelCurves.create' in view
        assert 'ChannelCurves.refresh' in view
        # Toggling the split must rebuild the series, not just refill them.
        assert 'function onMagneticProfileChanged' in view
