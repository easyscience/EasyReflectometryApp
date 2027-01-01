import pickle
from types import SimpleNamespace

import numpy as np
import pytest

from easyreflectometry_app.Backends.Py.logic import summary as summary_module
from tests.unit.factories import make_assembly
from tests.unit.factories import make_experiment
from tests.unit.factories import make_layer
from tests.unit.factories import make_model
from tests.unit.factories import make_model_collection
from tests.unit.factories import make_project
from tests.unit.factories import make_sample


class FakeSummaryLib:
    """No save_pdf_summary: the app renders the PDF from its own (extended) HTML."""

    def __init__(self, project_lib, software=None):
        self.project_lib = project_lib
        self.software = software
        self.bands = {}

    def compile_html_summary(self, figures=False, interactive=True):
        suffix = ' with figures' if figures else ''
        suffix += '' if interactive else ' (static)'
        return f'<html><body><h1>Base{suffix}</h1></body></html>'


class FakeCalculatorRuntime:
    def reflectity_profile(self, x, unique_name, resolution_function=None):
        return np.asarray(x) * 0 + 0.25


class FakeCalculatorFactory:
    def __call__(self):
        return FakeCalculatorRuntime()


class FakeAxis:
    def __init__(self):
        self.plot_calls = []
        self.errorbar_calls = []
        self.legend_called = False
        self.labels = {}

    def set_xlabel(self, value):
        self.labels['xlabel'] = value

    def set_ylabel(self, value):
        self.labels['ylabel'] = value

    def set_yscale(self, value):
        self.labels['yscale'] = value

    def errorbar(self, *args, **kwargs):
        self.errorbar_calls.append((args, kwargs))

    def plot(self, *args, **kwargs):
        self.plot_calls.append((args, kwargs))

    def has_data(self):
        return bool(self.plot_calls or self.errorbar_calls)

    def legend(self, **kwargs):
        self.legend_called = True


class FakeFigure:
    def __init__(self):
        self.axes = [FakeAxis(), FakeAxis()]
        self.saved = None
        self._index = 0

    def add_subplot(self, *_args, **_kwargs):
        axis = self.axes[self._index]
        self._index += 1
        return axis

    def savefig(self, path, dpi):
        self.saved = (path, dpi)


class FakePyplot:
    def __init__(self):
        self.figure_obj = None
        self.closed = None
        self.show_called = False

    def figure(self, **_kwargs):
        self.figure_obj = FakeFigure()
        return self.figure_obj

    def close(self, figure):
        self.closed = figure

    def show(self):
        self.show_called = True


class FakeGridSpecModule:
    class _GridSpec:
        def __getitem__(self, item):
            return item

    @staticmethod
    def GridSpec(*_args, **_kwargs):
        return FakeGridSpecModule._GridSpec()


def make_summary_project(tmp_path):
    sample = make_sample(
        make_assembly(name='Top', layers=[make_layer(name='Top')]),
        make_assembly(name='Middle', layers=[make_layer(name='Middle')]),
        make_assembly(name='Bottom', layers=[make_layer(name='Bottom')]),
    )
    models = make_model_collection(make_model(name='Model <1>', unique_name='m1', sample=sample, color='#123456'))
    project = make_project(models=models)
    project.path = tmp_path / 'report-dir'
    project._calculator = FakeCalculatorFactory()
    project.experiments = {2: make_experiment('Exp <1>', model=models[0], x=np.array([0.1, 0.2]), y=np.array([1.0, 2.0]), ye=np.array([0.1, 0.2]))}
    project._experiments = project.experiments
    project.sample_data_for_model_at_index = lambda index: SimpleNamespace(x=np.array([0.1]), y=np.array([1.0]))
    project.sld_data_for_model_at_index = lambda index: SimpleNamespace(x=np.array([1.0, 2.0]), y=np.array([3.0, 4.0]))
    return project


def test_summary_html_and_save_operations(tmp_path, monkeypatch):
    monkeypatch.setattr(summary_module, 'SummaryLib', FakeSummaryLib)
    project = make_summary_project(tmp_path)
    logic = summary_module.Summary(project)

    html = logic.as_html
    # assert 'All Samples' in html
    # assert 'All Experiments' in html
    # assert 'Model &lt;1&gt;' in html
    # assert 'Exp &lt;1&gt;' in html

    logic.save_as_html()
    html_path = project.path / 'summary.html'
    assert html_path.exists()
    assert 'Base with figures' in html_path.read_text(encoding='utf-8')

    logic.save_as_pdf()
    assert (project.path / 'summary.pdf').read_bytes().startswith(b'%PDF')


def test_report_bayesian_section(tmp_path, qcore_application):
    """The real report, before a run, after it, and once the run is forgotten."""
    from easyreflectometry import Minimizers
    from easyreflectometry import Project
    from easyreflectometry.data import DataSet1D
    from easyscience import global_object

    global_object.registry.clear()
    project = Project()
    project.default_model()
    project.set_path_project_parent(tmp_path)
    for parameter in project.parameters:
        if parameter.independent:
            parameter.fixed = parameter is not project.models[0].scale
    q = np.linspace(0.01, 0.2, 20)
    y = project.model_data_for_model_at_index(0, q_range=q).y
    project.experiments = {
        0: DataSet1D(name='data', x=q, y=y, ye=(0.05 * y) ** 2, model=project.models[0], auto_background=False)
    }
    project.minimizer = Minimizers.Bumps_simplex
    logic = summary_module.Summary(project)

    def saved():
        logic.save_as_html(str(tmp_path / 'report.html'))
        return (tmp_path / 'report.html').read_text(encoding='utf-8')

    assert 'Bayesian analysis' not in logic.as_html
    assert 'credible band' not in saved()

    fitter = project.prepare_sample()
    fitter.mcmc_sample(samples=300, burn=5, seed=1)
    project.record_sample(fitter)
    logic.bands_provider = lambda: {(0, None): (q, 0.9 * y, 1.1 * y)}
    assert 'Bayesian analysis' in logic.as_html
    assert 'credible band' in saved()
    logic.save_as_pdf(str(tmp_path / 'report.pdf'))
    assert (tmp_path / 'report.pdf').read_bytes().startswith(b'%PDF')

    project.clear_last_sample()
    logic.bands_provider = dict
    assert 'Bayesian analysis' not in logic.as_html and 'credible band' not in saved()


def test_the_report_names_the_app_and_its_version(tmp_path, monkeypatch):
    monkeypatch.setattr(summary_module, 'SummaryLib', FakeSummaryLib)
    logic = summary_module.Summary(make_summary_project(tmp_path))

    assert logic._summary.software == {'EasyReflectometry app': summary_module.PYPROJECT['project']['version']}


def test_summary_make_plot_save_plot_and_show_plot(tmp_path, monkeypatch):
    monkeypatch.setattr(summary_module, 'SummaryLib', FakeSummaryLib)
    project = make_summary_project(tmp_path)
    logic = summary_module.Summary(project)
    fake_pyplot = FakePyplot()
    monkeypatch.setattr(logic, '_plt', lambda: fake_pyplot)
    monkeypatch.setattr(logic, '_gridspec', lambda: FakeGridSpecModule)

    figure = logic.make_plot(10.0, 8.0)

    reflectivity_axis, sld_axis = figure.axes
    assert reflectivity_axis.errorbar_calls
    assert len(reflectivity_axis.plot_calls) == 1
    assert sld_axis.plot_calls
    assert reflectivity_axis.legend_called is True

    target = tmp_path / 'plots' / 'plot.png'
    logic.save_plot(str(target), 10.0, 8.0)
    assert fake_pyplot.figure_obj.saved == (target, 600)
    assert fake_pyplot.closed is fake_pyplot.figure_obj

    logic.show_plot(10.0, 8.0)
    assert fake_pyplot.show_called is True


def test_summary_save_plot_as_pickled_matplotlib_object(tmp_path, monkeypatch):
    monkeypatch.setattr(summary_module, 'SummaryLib', FakeSummaryLib)
    project = make_summary_project(tmp_path)
    logic = summary_module.Summary(project)
    fake_pyplot = FakePyplot()
    monkeypatch.setattr(logic, '_plt', lambda: fake_pyplot)
    monkeypatch.setattr(logic, '_gridspec', lambda: FakeGridSpecModule)

    target = tmp_path / 'plots' / 'plot.pickle'
    logic.save_plot(str(target), 10.0, 8.0)

    # The figure object is written, not rendered, and it survives the round trip.
    assert fake_pyplot.figure_obj.saved is None
    assert fake_pyplot.closed is fake_pyplot.figure_obj
    with open(target, 'rb') as handle:
        reloaded = pickle.load(handle)
    assert len(reloaded.axes) == 2
    assert reloaded.axes[0].errorbar_calls
    assert reloaded.axes[1].plot_calls


def test_summary_ordering_and_empty_sections(tmp_path, monkeypatch):
    monkeypatch.setattr(summary_module, 'SummaryLib', FakeSummaryLib)
    project = make_project(models=make_model_collection())
    project.path = tmp_path / 'empty-report'
    project.experiments = {}
    project._experiments = {}
    logic = summary_module.Summary(project)

    assert logic._all_models_section_html() == '<h3>All Samples</h3><p>No samples available.</p>'


def test_summary_injection_and_explicit_paths(tmp_path, monkeypatch):
    monkeypatch.setattr(summary_module, 'SummaryLib', FakeSummaryLib)
    project = make_summary_project(tmp_path)
    logic = summary_module.Summary(project)
    logic.file_name = 'custom-summary'
    logic.plot_file_name = 'custom-plots'

    assert logic._inject_models_section('<div>base</div>') == '<div>base</div>'  # one model: nothing to add
    project.models.append(make_model(name='Contrast', unique_name='m2', sample=project.models[0].sample))
    project.contrast_reference = lambda index: 0 if index == 1 else None
    injected = logic._inject_models_section('<div>base</div>')

    # Several models: listed, with the model each contrast was derived from
    assert 'All Samples' in injected
    assert 'Contrast of' in injected
    # The models table's column widths, for the PDF, join the report's own style sheet
    styled = logic._inject_models_section('<style>th {}</style><body></body>')
    assert '.models-name' in styled.split('</style>')[0]
    assert 'class="models-name"' in styled.split('</style>')[1]
    assert logic.file_path == project.path / 'custom-summary'
    assert logic.plot_file_path == project.path / 'custom-plots'

    html_target = tmp_path / 'explicit' / 'report.html'
    pdf_target = tmp_path / 'explicit' / 'report.pdf'
    converted = []
    monkeypatch.setattr(summary_module, '_html_to_pdf', lambda html, path: converted.append((html, path)))
    logic.save_as_html(str(html_target))
    logic.save_as_pdf(str(pdf_target))

    assert html_target.exists()
    # The PDF gets the same models table as the HTML report, with static figures.
    [(pdf_html, pdf_path)] = converted
    assert pdf_path == pdf_target
    assert 'All Samples' in pdf_html
    assert 'with figures (static)' in pdf_html


def test_pdf_converter_errors_are_raised(tmp_path, monkeypatch):
    import xhtml2pdf.pisa

    monkeypatch.setattr(xhtml2pdf.pisa, 'CreatePDF', lambda html, dest: type('Status', (), {'err': 2})())
    with pytest.raises(RuntimeError, match='2 error'):
        summary_module._html_to_pdf('<html></html>', tmp_path / 'broken.pdf')


def test_summary_make_plot_uses_plain_plot_without_valid_errors_and_sample_fallback(tmp_path, monkeypatch):
    monkeypatch.setattr(summary_module, 'SummaryLib', FakeSummaryLib)
    project = make_summary_project(tmp_path)
    project.experiments = [
        make_experiment('No Errors', model=project.models[0], x=np.array([0.1, 0.2]), y=np.array([1.0, 2.0]), ye=None),
        make_experiment('Mismatched Errors', model=project.models[0], x=np.array([0.3, 0.4]), y=np.array([3.0, 4.0]), ye=np.array([0.5])),
    ]
    project._experiments = project.experiments
    logic = summary_module.Summary(project)
    fake_pyplot = FakePyplot()
    monkeypatch.setattr(logic, '_plt', lambda: fake_pyplot)
    monkeypatch.setattr(logic, '_gridspec', lambda: FakeGridSpecModule)

    figure = logic.make_plot(10.0, 8.0)
    reflectivity_axis = figure.axes[0]
    assert reflectivity_axis.errorbar_calls == []
    assert len(reflectivity_axis.plot_calls) == 4

    project.experiments = []
    project._experiments = []
    project.sample_data_for_model_at_index = lambda index: SimpleNamespace(x=np.array([0.1, 0.2]), y=np.array([2.0, 3.0]))
    project.sld_data_for_model_at_index = lambda index: SimpleNamespace(x=np.array([]), y=np.array([]))
    figure = logic.make_plot(10.0, 8.0)
    reflectivity_axis = figure.axes[0]
    assert reflectivity_axis.legend_called is True


def test_summary_make_plot_skips_empty_series_and_does_not_add_legend_without_reflectivity(tmp_path, monkeypatch):
    monkeypatch.setattr(summary_module, 'SummaryLib', FakeSummaryLib)
    project = make_project(models=make_model_collection(make_model(name='Model A', color='')))
    project.path = tmp_path / 'empty-plots'
    project.experiments = []
    project._experiments = []
    project.sample_data_for_model_at_index = lambda index: SimpleNamespace(x=np.array([]), y=np.array([]))
    project.sld_data_for_model_at_index = lambda index: SimpleNamespace(x=np.array([]), y=np.array([]))
    logic = summary_module.Summary(project)
    fake_pyplot = FakePyplot()
    monkeypatch.setattr(logic, '_plt', lambda: fake_pyplot)
    monkeypatch.setattr(logic, '_gridspec', lambda: FakeGridSpecModule)

    figure = logic.make_plot(10.0, 8.0)
    reflectivity_axis = figure.axes[0]

    assert reflectivity_axis.plot_calls == []
    assert reflectivity_axis.errorbar_calls == []
    assert reflectivity_axis.legend_called is False


class FakePolarizedCalculatorRuntime(FakeCalculatorRuntime):
    """Calculator with genuinely different spin cross-sections."""

    CHANNEL_LEVEL = {'pp': 0.9, 'pm': 0.3, 'mp': 0.2, 'mm': 0.6}

    def reflectivity_profile_channel(self, x, unique_name, channel, resolution_function=None):
        level = self.CHANNEL_LEVEL.get(getattr(channel, 'value', channel))
        if level is None:
            raise ValueError(f'Unknown channel {channel}')
        return np.asarray(x) * 0 + level


class FakePolarizedCalculatorFactory:
    def __init__(self, runtime_class=FakePolarizedCalculatorRuntime):
        self._runtime_class = runtime_class

    def __call__(self):
        return self._runtime_class()


class FakeChannelKey(str):
    @property
    def value(self):
        return str(self)


class FakePolarizedExperiment:
    def __init__(self, name, model, channels):
        self.name = name
        self.model = model
        self._channels = {FakeChannelKey(key): value for key, value in channels.items()}

    @property
    def available_channels(self):
        return list(self._channels.keys())

    def __getitem__(self, channel):
        return self._channels[FakeChannelKey(channel)]


def _polarized_summary_project(tmp_path, calculator_factory):
    models = make_model_collection(make_model(name='Model <1>', unique_name='m1', color='#123456'))
    project = make_project(models=models)
    project.path = tmp_path / 'polarized-report'
    project._calculator = calculator_factory
    channels = {
        name: make_experiment(
            name, model=models[0], x=np.array([0.1, 0.2]), y=np.array([1.0, 2.0]), ye=np.array([0.1, 0.2])
        )
        for name in ('pp', 'mm')
    }
    project.experiments = {0: FakePolarizedExperiment('Polarized <1>', models[0], channels)}
    project._experiments = project.experiments
    project.sample_data_for_model_at_index = lambda index: SimpleNamespace(x=np.array([0.1]), y=np.array([1.0]))
    project.sld_data_for_model_at_index = lambda index: SimpleNamespace(x=np.array([1.0, 2.0]), y=np.array([3.0, 4.0]))
    return project


def _plot_polarized(tmp_path, monkeypatch, calculator_factory):
    monkeypatch.setattr(summary_module, 'SummaryLib', FakeSummaryLib)
    project = _polarized_summary_project(tmp_path, calculator_factory)
    logic = summary_module.Summary(project)
    monkeypatch.setattr(logic, '_plt', lambda: FakePyplot())
    monkeypatch.setattr(logic, '_gridspec', lambda: FakeGridSpecModule)
    return logic.make_plot(10.0, 8.0)


def test_summary_plots_a_distinct_calculation_per_channel(tmp_path, monkeypatch):
    """Each channel label must carry its own cross-section, not one repeated curve."""
    figure = _plot_polarized(tmp_path, monkeypatch, FakePolarizedCalculatorFactory())
    reflectivity_axis = figure.axes[0]

    labelled = [call for call in reflectivity_axis.plot_calls if call[1].get('label')]
    assert [call[1]['label'] for call in labelled] == ['Polarized <1> (pp)', 'Polarized <1> (mm)']

    # Different y values (pp = 0.9, mm = 0.6) and different channel colors.
    y_values = [float(np.asarray(call[0][1])[0]) for call in labelled]
    assert y_values[0] != y_values[1]
    assert labelled[0][1]['color'] != labelled[1][1]['color']


def test_summary_omits_the_overlay_when_a_channel_cannot_be_calculated(tmp_path, monkeypatch):
    """A non-magnetic model has no spin cross-sections: show data, no wrong curve."""

    class NoChannelSupport(FakeCalculatorRuntime):
        def reflectivity_profile_channel(self, x, unique_name, channel, resolution_function=None):
            raise ValueError('requires magnetism')

    figure = _plot_polarized(tmp_path, monkeypatch, FakePolarizedCalculatorFactory(NoChannelSupport))
    reflectivity_axis = figure.axes[0]

    labelled = [call for call in reflectivity_axis.plot_calls if call[1].get('label')]
    # Both channels still appear in the legend, as measured-only series.
    assert [call[1]['label'] for call in labelled] == ['Polarized <1> (pp)', 'Polarized <1> (mm)']
    assert all(call[1].get('ls') == '' for call in labelled)
