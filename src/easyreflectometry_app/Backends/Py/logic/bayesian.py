"""Bayesian (DREAM) settings of the project, and the state of the latest sampling run."""

import dataclasses

from easyreflectometry import Project as ProjectLib
from easyreflectometry.fit_settings import INITIALIZERS as VALID_INITIALIZERS
from easyreflectometry.fit_settings import check_credible_level

__all__ = ['VALID_INITIALIZERS', 'Bayesian']


def _sampling_setting(name: str) -> property:
    """A setting kept in the project's fit settings; an invalid value raises ValueError and changes nothing."""

    def get(self):
        return getattr(self._project_lib.fit_settings.sampling, name)

    def set_(self, value) -> None:
        settings = dataclasses.replace(self._project_lib.fit_settings.sampling, **{name: value})
        settings.validate()
        self._project_lib.fit_settings.sampling = settings

    return property(get, set_)


class Bayesian:
    """The sampling settings, which live on the project, and the last posterior result.

    This holds state only: the worker executes the sampling.
    """

    samples = _sampling_setting('samples')
    burn = _sampling_setting('burn')
    population = _sampling_setting('population')
    thin = _sampling_setting('thin')
    initializer = _sampling_setting('initializer')
    seed = _sampling_setting('seed')

    def __init__(self, project_lib: ProjectLib):
        self._project_lib = project_lib
        self.clear()

    @property
    def credible_level(self) -> float:
        return self._project_lib.fit_settings.credible_level

    @credible_level.setter
    def credible_level(self, value: float) -> None:
        self._project_lib.fit_settings.credible_level = check_credible_level(value)

    @property
    def has_result(self) -> bool:
        return self.posterior is not None

    def clear(self) -> None:
        """Discard the latest run and everything computed from it."""
        #: The library fitter that holds the chain, and the draws in use (a ``PosteriorResults``).
        self.fitter = None
        self.posterior = None
        #: ``(experiment, spin channel value or '', PredictiveSamples)`` per sampled dataset.
        self.reflectivity: list[tuple] = []
        #: ``(model, 'sld' | 'rho_m' | 'volume_fraction', component key or '', PredictiveSamples)``.
        self.profiles: list[tuple] = []
        #: What has no band because it could not be calculated.
        self.missing_bands: list[str] = []
        self.last_stopped = False
        self.diagnostics: dict = {}
        self.corner_plot_url = ''
        self.distribution_plot_url = ''
        self.trace_plot_url = ''
        self.clear_heatmap()

    def clear_heatmap(self) -> None:
        self.heatmap_plot_url = ''
        self.heatmap_data: dict | None = None
