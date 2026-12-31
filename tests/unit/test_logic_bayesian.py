# SPDX-FileCopyrightText: 2026 EasyReflectometry contributors <support@easyreflectometry.org>
# SPDX-License-Identifier: BSD-3-Clause
"""Unit tests for the Bayesian settings and state (logic/bayesian.py)."""

from types import SimpleNamespace

import pytest
from easyreflectometry.fit_settings import FitSettings
from easyreflectometry.fit_settings import SamplingSettings

from easyreflectometry_app.Backends.Py.logic.bayesian import Bayesian

VALID = {'samples': 500, 'burn': 0, 'population': 4, 'thin': 3, 'initializer': 'lhs', 'seed': 7, 'credible_level': 0.68}
INVALID = {'samples': 0, 'burn': -1, 'population': 0, 'thin': 0, 'initializer': 'best', 'seed': 'x', 'credible_level': 95}


@pytest.fixture
def logic():
    return Bayesian(SimpleNamespace(fit_settings=FitSettings()))


def test_settings_are_the_projects(logic):
    settings = logic._project_lib.fit_settings
    for name, value in VALID.items():
        setattr(logic, name, value)
        assert getattr(logic, name) == value
    assert settings.sampling == SamplingSettings(
        samples=500, burn=0, population=4, thin=3, initializer='lhs', seed=7
    )
    assert settings.credible_level == 0.68

    # A loaded project replaces its settings; nothing is cached here.
    logic._project_lib.fit_settings = FitSettings()
    assert logic.samples == 10000 and logic.seed is None and logic.credible_level == 0.95


@pytest.mark.parametrize('name', INVALID)
def test_an_invalid_value_is_refused_and_changes_nothing(logic, name):
    before = logic._project_lib.fit_settings.to_dict()
    with pytest.raises(ValueError):
        setattr(logic, name, INVALID[name])
    assert logic._project_lib.fit_settings.to_dict() == before


def test_clear_drops_the_run_and_keeps_the_settings(logic):
    logic.samples = 500
    logic.posterior = object()
    logic.fitter = object()
    logic.reflectivity = [1]
    logic.profiles = [1]
    logic.last_stopped = True
    logic.diagnostics = {'run': {}}
    logic.corner_plot_url = logic.trace_plot_url = logic.distribution_plot_url = logic.heatmap_plot_url = 'file:///x'
    logic.heatmap_data = {}
    assert logic.has_result

    logic.clear()

    assert not logic.has_result
    fresh = vars(Bayesian(logic._project_lib))
    assert vars(logic) == fresh
    assert logic.samples == 500
