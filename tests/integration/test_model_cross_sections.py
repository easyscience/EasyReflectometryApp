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

        assert plotting.shownModelChannels == []
        assert plotting.getSampleChannelDataPointsForModel(0, 'pp') == []

    def test_asking_for_them_anyway_draws_nothing(self, qcore_application):
        """The control is hidden without magnetism; the backend must agree."""
        plotting = Plotting1d(project_lib=_plain_project(), parent=None)

        for channel in Plotting1d.MODEL_SPIN_CHANNELS:
            plotting.setModelChannelShown(channel, True)

        for channel in Plotting1d.MODEL_SPIN_CHANNELS:
            assert plotting.getSampleChannelDataPointsForModel(0, channel) == []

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

    def test_the_cross_sections_are_off_until_asked_for(self, qcore_application):
        """A cross-section genuinely departs from the model curve, so the
        headline chart of an existing project is not silently changed."""
        plotting = Plotting1d(project_lib=_magnetic_project(), parent=None)
        emitted = {'count': 0}
        plotting.magneticProfileChanged.connect(lambda: emitted.__setitem__('count', emitted['count'] + 1))

        assert plotting.shownModelChannels == []

        plotting.setModelChannelShown('mm', True)
        assert plotting.shownModelChannels == ['mm']
        assert emitted['count'] == 1

        # A repeated toggle changes nothing, so it must not redraw either.
        plotting.setModelChannelShown('mm', True)
        assert emitted['count'] == 1

    def test_each_cross_section_is_switched_on_its_own(self, qcore_application):
        """Issue #501: the spin-flip pair too, reported in channel order."""
        plotting = Plotting1d(project_lib=_magnetic_project(), parent=None)

        plotting.setModelChannelShown('mp', True)
        plotting.setModelChannelShown('pp', True)
        plotting.setModelChannelShown('pm', True)
        assert plotting.shownModelChannels == ['pp', 'pm', 'mp']

        plotting.setModelChannelShown('pp', False)
        assert plotting.shownModelChannels == ['pm', 'mp']

    def test_an_unknown_channel_cannot_be_shown(self, qcore_application):
        plotting = Plotting1d(project_lib=_magnetic_project(), parent=None)
        emitted = {'count': 0}
        plotting.magneticProfileChanged.connect(lambda: emitted.__setitem__('count', emitted['count'] + 1))

        plotting.setModelChannelShown('uu', True)

        assert plotting.shownModelChannels == []
        assert emitted['count'] == 0

    def test_a_parameter_change_recomputes_the_curves(self, qcore_application):
        project = _magnetic_project(rho_m=3.0)
        plotting = Plotting1d(project_lib=project, parent=None)
        plotting.setModelChannelShown('mm', True)

        before = _y_values(plotting.getSampleChannelDataPointsForModel(0, 'mm'))
        project.models[0].sample[1].layers[0].magnetism.rho_m.value = 1.0
        plotting.refreshSamplePage()
        after = _y_values(plotting.getSampleChannelDataPointsForModel(0, 'mm'))

        assert not np.allclose(before, after)


class TestGuiWiring:
    """The control is only useful if it reaches the charts."""

    def test_the_switch_sits_with_the_magnetic_profile_ones(self):
        group = (
            ROOT
            / 'src'
            / 'easyreflectometry_app'
            / 'Gui'
            / 'Pages'
            / 'Sample'
            / 'Sidebar'
            / 'Advanced'
            / 'Groups'
            / 'MagneticProfile.qml'
        ).read_text(encoding='utf-8')

        assert 'plottingSetModelChannelShown' in group
        # One checkbox per cross-section, the spin-flip pair included (issue #501).
        for channel in ('pp', 'pm', 'mp', 'mm'):
            assert f"channel: '{channel}'" in group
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


class TestSpinFlipCrossSections:
    """Issue #501: R↑↓ and R↓↑ on the sample chart, next to R↑↑ and R↓↓."""

    def test_a_canted_moment_has_spin_flip_curves(self, qcore_application):
        plotting = Plotting1d(project_lib=_magnetic_project(theta_m=225.0), parent=None)

        up_down = _y_values(plotting.getSampleChannelDataPointsForModel(0, 'pm'))
        down_up = _y_values(plotting.getSampleChannelDataPointsForModel(0, 'mp'))
        up_up = _y_values(plotting.getSampleChannelDataPointsForModel(0, 'pp'))

        assert up_down.size == up_up.size and down_up.size == up_up.size
        assert np.all(np.isfinite(up_down)) and np.all(np.isfinite(down_up))
        assert not np.allclose(up_down, up_up)

    def test_the_model_curve_is_half_the_sum_of_all_four(self, qcore_application):
        """With spin-flip, the unpolarized curve needs the spin-flip pair too:
        each cross-section carries the background, the sum carries it once."""
        project = _magnetic_project(theta_m=225.0)
        plotting = Plotting1d(project_lib=project, parent=None)
        background = project.models[0].background.value

        plain = _y_values(plotting.getSampleDataPointsForModel(0))
        channels = {
            channel: 10.0 ** _y_values(plotting.getSampleChannelDataPointsForModel(0, channel))
            for channel in Plotting1d.MODEL_SPIN_CHANNELS
        }

        expected = np.log10(0.5 * sum(channels.values()) - background)
        # atol: below the critical edge R is 1, so log10 R is 0 and rtol alone is unmeetable.
        np.testing.assert_allclose(plain, expected, rtol=1e-9, atol=1e-12)

    def test_a_shown_cross_section_extends_the_y_range(self, qcore_application):
        project = _magnetic_project(theta_m=225.0)
        project.models[0].background.value = 0.0
        plotting = Plotting1d(project_lib=project, parent=None)
        _, _, plain_min, plain_max = plotting._get_all_models_sample_range()
        lowest_spin_flip = _y_values(plotting.getSampleChannelDataPointsForModel(0, 'pm')).min()
        assert lowest_spin_flip < plain_min  # otherwise this test proves nothing

        plotting.setModelChannelShown('pm', True)
        _, _, min_y, max_y = plotting._get_all_models_sample_range()

        assert min_y == lowest_spin_flip
        assert max_y >= plain_max

    def test_spin_flip_rounding_noise_leaves_the_y_range_alone(self, qcore_application):
        """A moment along the field has no spin-flip: refl1d's ~1e-16 must not
        stretch the axis over a dozen empty decades."""
        project = _magnetic_project(theta_m=270.0)
        project.models[0].background.value = 0.0
        plotting = Plotting1d(project_lib=project, parent=None)
        before = plotting._get_all_models_sample_range()

        plotting.setModelChannelShown('pm', True)
        plotting.setModelChannelShown('mp', True)

        assert plotting._get_all_models_sample_range() == before

    def test_switching_a_cross_section_announces_a_new_range(self, qcore_application):
        plotting = Plotting1d(project_lib=_magnetic_project(), parent=None)
        emitted = {'count': 0}
        plotting.sampleChartRangesChanged.connect(lambda: emitted.__setitem__('count', emitted['count'] + 1))

        plotting.setModelChannelShown('pm', True)

        assert emitted['count'] == 1

    def test_a_running_fit_is_not_read_for_a_new_cross_section(self, qcore_application):
        """The fit writes the parameters meanwhile; a cross-section switched on
        mid-fit is calculated after it, not from a half-written model."""
        plotting = Plotting1d(project_lib=_magnetic_project(theta_m=225.0), parent=None)
        plotting.set_fit_running(True)

        assert plotting.getSampleChannelDataPointsForModel(0, 'pm') == []

        plotting.set_fit_running(False)
        assert plotting.getSampleChannelDataPointsForModel(0, 'pm') != []
