import contextlib
import io
import logging
import pickle
from html import escape
from pathlib import Path

import numpy as np
from easyreflectometry import Project as ProjectLib
from easyreflectometry.sample import volume_fraction_profile
from easyreflectometry.summary import Summary as SummaryLib

from ..home import PYPROJECT
from .data_export import export_data
from .experiment_selection import MAX_DRAWN
from .experiments import CHANNEL_COLORS
from .experiments import ordered_experiment_items
from .material_colors import sample_colors

logger = logging.getLogger(__name__)


class Summary:
    # Written as a pickled matplotlib Figure instead of a rendered image.
    PICKLE_SUFFIXES = ('.pickle', '.pkl')

    def __init__(self, project_lib: ProjectLib):
        self._created = True

        self._project_lib = project_lib
        # The report lists the app's own version with the library's.
        self._summary = SummaryLib(project_lib, software={'EasyReflectometry app': PYPROJECT['project']['version']})
        self._file_name = 'summary'
        self._plot_file_name = 'plots'
        self._data_file_name = 'data'

    @property
    def created(self) -> bool:
        return self._created

    @property
    def file_name(self) -> str:
        return self._file_name

    @file_name.setter
    def file_name(self, value: str) -> None:
        self._file_name = value

    @property
    def file_path(self) -> Path:
        return self._project_lib.path / self._file_name

    @property
    def plot_file_name(self) -> str:
        return self._plot_file_name

    @plot_file_name.setter
    def plot_file_name(self, value: str) -> None:
        self._plot_file_name = value

    @property
    def plot_file_path(self) -> Path:
        return self._project_lib.path / self._plot_file_name

    @property
    def data_file_name(self) -> str:
        """Prefix of the exported data file names."""
        return self._data_file_name

    @data_file_name.setter
    def data_file_name(self, value: str) -> None:
        self._data_file_name = value

    def save_data(self, folder: str | None, fmt: str) -> list[Path]:
        """Write the data, model curves and SLD profiles as text files; see `data_export.export_data`."""
        target = Path(folder) if folder else self._project_lib.path
        return export_data(self._project_lib, target, self._data_file_name, fmt)

    @property
    def as_html(self) -> str:
        return self._inject_models_section(self._summary.compile_html_summary())

    def save_as_html(self, file_path: str | None = None) -> None:
        if not self._project_lib.path.exists():
            self._project_lib.path.mkdir(parents=True, exist_ok=True)

        target_path = Path(file_path) if file_path else self.file_path.with_suffix('.html')
        target_path.parent.mkdir(parents=True, exist_ok=True)
        html_content = self._inject_models_section(self._summary.compile_html_summary(figures=True))

        with open(target_path, 'w', encoding='utf-8') as report_file:
            report_file.write(html_content)

    def save_as_pdf(self, file_path: str | None = None) -> None:
        if not self._project_lib.path.exists():
            self._project_lib.path.mkdir(parents=True, exist_ok=True)

        target_path = Path(file_path) if file_path else self.file_path.with_suffix('.pdf')
        target_path.parent.mkdir(parents=True, exist_ok=True)
        # Not the library's save_pdf_summary: that renders its own page, without
        # the models table this report adds. Static figures, since the PDF
        # converter cannot run plotly's JavaScript.
        html = self._inject_models_section(self._summary.compile_html_summary(figures=True, interactive=False))
        _html_to_pdf(html, target_path)

    def save_plot(self, file_path: str, width_cm: float, height_cm: float, include_volume_fraction: bool = False) -> None:
        target_path = Path(file_path)
        target_path.parent.mkdir(parents=True, exist_ok=True)
        figure = self.make_plot(width_cm, height_cm, include_volume_fraction)
        try:
            if target_path.suffix.lower() in self.PICKLE_SUFFIXES:
                self._dump_figure(figure, target_path)
            else:
                figure.savefig(target_path, dpi=600)
        finally:
            self._plt().close(figure)

    @staticmethod
    def _dump_figure(figure, target_path: Path) -> None:
        """Write the live matplotlib Figure itself, not a rendered image.

        Reload it in any Python session to keep working with the plot::

            import pickle
            import matplotlib.pyplot as plt

            figure = pickle.load(open('plots.pickle', 'rb'))
            plt.show()

        The axes, artists and data survive the round trip, so the chart can be
        restyled, re-scaled or combined with other data afterwards - none of
        which a PNG, SVG or PDF export allows. The figure is dumped before it
        is closed so that matplotlib records it as pyplot-managed and hands it
        back to pyplot on load.
        """
        with open(target_path, 'wb') as handle:
            pickle.dump(figure, handle, protocol=pickle.HIGHEST_PROTOCOL)

    def show_plot(self, width_cm: float, height_cm: float, include_volume_fraction: bool = False) -> None:
        self.make_plot(width_cm, height_cm, include_volume_fraction)
        self._plt().show()

    def _plt(self):
        # Prevent noisy matplotlib debug logs like "findfont: score(...)" in app console.
        logging.getLogger('matplotlib').setLevel(logging.WARNING)
        logging.getLogger('matplotlib.font_manager').setLevel(logging.WARNING)
        import matplotlib.pyplot as plt

        return plt

    def _gridspec(self):
        import matplotlib.gridspec as gridspec

        return gridspec

    @staticmethod
    def _calculated_curve(model, x, channel=None, resolution_function=None):
        """Calculated reflectivity for one model, per spin channel when given.

        `resolution_function` is the dataset's own (``None``: the model's), so
        the report shows the curve the fit compared that dataset to.

        Returns None when the channel cannot be calculated (a spin-flip channel
        of a non-magnetic model, or a calculator without magnetism support): no
        overlay is better than the wrong one.
        """
        calculator = model.interface()
        if channel is None:
            # `reflectity_profile` (sic) is the calculator's own method name.
            return np.asarray(
                calculator.reflectity_profile(x, model.unique_name, resolution_function=resolution_function)
            )
        try:
            return np.asarray(
                calculator.reflectivity_profile_channel(
                    x, model.unique_name, channel, resolution_function=resolution_function
                )
            )
        except (ValueError, NotImplementedError, AttributeError) as exception:
            logger.warning('No calculated curve for channel %s: %s', channel.value, exception)
            return None

    def make_plot(self, width_cm: float, height_cm: float, include_volume_fraction: bool = False):
        """Reflectivity, the SLD profiles and, when asked, the current model's volume fraction, one per row.

        Stacked rather than side by side: each panel gets the full width, so a long
        legend (experiment names) cannot squeeze the others. The reflectivity row is
        taller, and the SLD and volume fraction rows share their z axis.
        """
        plt = self._plt()
        gridspec = self._gridspec()

        rows = 3 if include_volume_fraction else 2
        fig = plt.figure(figsize=(width_cm / 2.54, height_cm / 2.54), constrained_layout=True)
        gs = gridspec.GridSpec(rows, 1, figure=fig, height_ratios=[1.5] + [1.0] * (rows - 1))
        ax_reflectivity = fig.add_subplot(gs[0])
        ax_sld = fig.add_subplot(gs[1])

        ax_reflectivity.set_xlabel('$q$/A$^{-1}$')
        ax_reflectivity.set_ylabel('$R(q)$')
        ax_reflectivity.set_yscale('log')
        ax_sld.set_xlabel('$z$/A')
        ax_sld.set_ylabel('SLD($z$)/$10^{-6}$A$^{-2}$')

        experiments = ordered_experiment_items(self._project_lib)
        if experiments:
            # As many as the charts draw: more curves, each a decade above the last, cannot be read.
            self._plot_experiments(ax_reflectivity, experiments[:MAX_DRAWN])
            if len(experiments) > MAX_DRAWN:
                ax_reflectivity.set_title(f'First {MAX_DRAWN} of {len(experiments)} experiments', fontsize='small')
        else:
            self._plot_sample_curves(ax_reflectivity)
        self._plot_sld_profiles(ax_sld)

        if ax_reflectivity.has_data():
            ax_reflectivity.legend(loc='best', fontsize='small')

        if include_volume_fraction:
            self._plot_volume_fraction(fig.add_subplot(gs[2], sharex=ax_sld))

        return fig

    def _plot_volume_fraction(self, ax) -> None:
        """The current model's volume fraction profile, in the Structure view's material colours."""
        from easyreflectometry.plot import plot_volume_fraction

        model = self._project_lib.models[self._project_lib.current_model_index]
        ax.set_title(model.name)
        try:
            profile = volume_fraction_profile(model.sample)
        except ValueError as error:  # e.g. fewer than two layers
            message = f'No volume fraction profile:\n{error}'
            ax.text(0.5, 0.5, message, ha='center', va='center', transform=ax.transAxes, wrap=True)
            return
        colors = sample_colors(self._project_lib._materials, model.sample)
        plot_volume_fraction(profile, ax, colors={key: colors.get(material) for key, material in profile.materials.items()})
        if ax.get_legend() is not None:
            # The filled profiles cover the whole plot area, so any legend inside hides
            # some of them: put it beside the panel.
            ax.legend(loc='upper left', bbox_to_anchor=(1.01, 1.0), fontsize='small')

    def _plot_experiments(self, ax, experiments) -> None:
        """Measured data with its calculated curve, each experiment a decade above the last."""
        for offset, (experiment_index, experiment) in enumerate(experiments):
            for label_name, dataset, channel in self._experiment_datasets(experiment_index, experiment):
                self._plot_dataset(ax, experiment.model, label_name, dataset, channel, 10**offset)

    @staticmethod
    def _experiment_datasets(experiment_index: int, experiment) -> list:
        """``(label, dataset, channel)`` of each series an experiment plots; channel None when unpolarized."""
        experiment_name = experiment.name or f'Experiment {experiment_index + 1}'
        channels = getattr(experiment, 'available_channels', None)
        if channels is None:
            return [(experiment_name, experiment, None)]
        # Polarized experiment: one series per measured spin channel.
        return [(f'{experiment_name} ({channel.value})', experiment[channel], channel) for channel in channels]

    def _plot_dataset(self, ax, model, label_name: str, dataset, channel, scale_factor: float) -> None:
        x = np.asarray(dataset.x)
        y = np.asarray(dataset.y)
        if x.size == 0 or y.size == 0:
            return

        model.interface = self._project_lib._calculator
        # Each channel needs its own spin cross-section; the
        # channel-agnostic call would repeat one curve under four
        # channel labels. None means "cannot be calculated" (e.g. a
        # spin-flip channel of a non-magnetic model) — then the
        # measured data is shown without a calculated overlay.
        y_calc = self._calculated_curve(model, x, channel, resolution_function=getattr(dataset, 'resolution_function', None))
        color = CHANNEL_COLORS[channel.value] if channel is not None else _model_color(model)
        # Without a calculated curve the measured series carries the
        # legend entry, so the channel is still identifiable.
        measured_label = label_name if y_calc is None else None
        _plot_measured(ax, x, y * scale_factor, _sigma(dataset, y.size), scale_factor, color, measured_label)

        if y_calc is not None:
            ax.plot(x, y_calc * scale_factor, ls='-', color=color, zorder=10, label=label_name)

    def _plot_sample_curves(self, ax) -> None:
        """Without experiments, each model's calculated reflectivity, a decade above the last."""
        for model_index, model, sample_data in self._nonempty_model_data(self._project_lib.sample_data_for_model_at_index):
            ax.plot(
                sample_data.x,
                sample_data.y * (10**model_index),
                ls='-',
                color=_model_color(model),
                zorder=10,
                label=model.name,
            )

    def _plot_sld_profiles(self, ax) -> None:
        for model_index, model, sld_data in self._nonempty_model_data(self._project_lib.sld_data_for_model_at_index):
            ax.plot(sld_data.x, sld_data.y + (10 * model_index), color=_model_color(model), ls='-', label=model.name)

    def _nonempty_model_data(self, data_at_index):
        """Yield ``(index, model, data)`` for each model whose ``data_at_index(index)`` has points."""
        for model_index, model in enumerate(self._project_lib.models):
            data = data_at_index(model_index)
            if data.x.size and data.y.size:
                yield model_index, model, data

    def _inject_models_section(self, html: str) -> str:
        """Add the table of models when there are several (contrasts); the library's
        summary already lists every experiment and every model's parameters."""
        if len(self._project_lib.models) < 2:
            return html
        section = self._all_models_section_html()
        if '</style>' in html:
            html = html.replace('</style>', f'{_MODELS_TABLE_CSS}</style>', 1)
        if '</body>' in html:
            return html.replace('</body>', f'{section}</body>', 1)
        return f'{html}\n{section}'

    def _all_models_section_html(self) -> str:
        models = self._project_lib.models
        rows = []
        for model_index, model in enumerate(models):
            assemblies = len(model.sample)
            layers = sum(len(assembly.layers) for assembly in model.sample)
            reference = self._project_lib.contrast_reference(model_index)
            derived_from = escape(models[reference].name) if reference is not None else ''
            rows.append(
                (
                    f'<tr><td>{model_index}</td><td>{escape(model.name)}</td>'
                    f'<td>{assemblies}</td><td>{layers}</td><td class="models-contrast">{derived_from}</td></tr>'
                )
            )

        if not rows:
            return '<h3>All Samples</h3><p>No samples available.</p>'

        table_rows = ''.join(rows)
        return (
            '<h3>All Samples</h3>'
            '<table>'
            '<tr><th class="models-index">Index</th><th class="models-name">Name</th>'
            '<th class="models-count">Assemblies</th><th class="models-count">Layers</th>'
            '<th class="models-contrast">Contrast of</th></tr>'
            f'{table_rows}'
            '</table>'
        )


# Column widths of the models table for the PDF converter, which otherwise shares
# the page's width out evenly. The app's rich-text view ignores widths set by
# class and sizes the columns to fit. The report pads every cell on the right;
# on the last column the converter takes that padding out of the text's width
# and wraps it a word a line, so the last column has none.
_MODELS_TABLE_CSS = """    .models-index { width: 8%; }
        .models-name { width: 40%; }
        .models-count { width: 13%; }
        .models-contrast { width: 26%; padding-right: 0; }
    """


def _html_to_pdf(html: str, target_path: Path) -> None:
    """Render *html* into a PDF at *target_path* with xhtml2pdf.

    xhtml2pdf logs every tag it parses at DEBUG level and prints a few stray
    lines; both are muted for the conversion. Imported here, not at module
    level, to keep it off the start-up path.

    Raises
    ------
    RuntimeError
        The converter reported errors.
    """
    from xhtml2pdf import pisa

    xhtml2pdf_logger = logging.getLogger('xhtml2pdf')
    previous_level = xhtml2pdf_logger.level
    xhtml2pdf_logger.setLevel(logging.WARNING)
    try:
        with open(target_path, 'w+b') as pdf_file, contextlib.redirect_stdout(io.StringIO()):
            status = pisa.CreatePDF(html, dest=pdf_file)
    finally:
        xhtml2pdf_logger.setLevel(previous_level)
    if status.err:
        raise RuntimeError(f'The PDF converter reported {status.err} error(s) writing {target_path}.')


_DEFAULT_COLOR = '#1f77b4'


def _model_color(model) -> str:
    return getattr(model, 'color', None) or _DEFAULT_COLOR


def _sigma(dataset, size: int):
    """One standard deviation per point, or None when the dataset has no usable errors.

    ye holds variances (sigma**2); errorbar() needs one standard deviation, same
    convention as the fitter weights and the analysis-chart residuals.
    """
    if getattr(dataset, 'ye', None) is None:
        return None
    ye = np.asarray(dataset.ye)
    if ye.size != size:
        return None
    return np.sqrt(np.clip(ye, 0.0, None))


def _plot_measured(ax, x, y_scaled, sigma, scale_factor: float, color: str, label: str | None) -> None:
    """The measured points: error bars when there are errors, markers when there are none or a label to carry."""
    if sigma is not None:
        ax.errorbar(x, y_scaled, sigma * scale_factor, marker='', ls='', color=color, alpha=0.45)
        if label is None:
            return
    ax.plot(x, y_scaled, ls='', marker='.', color=color, alpha=0.45, label=label)
