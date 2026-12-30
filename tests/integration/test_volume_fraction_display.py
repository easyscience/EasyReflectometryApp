"""The volume fraction chart's data for the shipped examples, from the real plotting backend."""

import json

import numpy as np
import pytest
from easyreflectometry import Project
from easyscience import global_object

from easyreflectometry_app.Backends.Py.logic.project import EXAMPLES_DIR
from easyreflectometry_app.Backends.Py.plotting_1d import Plotting1d

#: Component labels of each model of each shipped example, front to back.
COMPONENTS = {
    'PolymerFilm': [['Si', 'SiO2', 'Film', 'D2O']],
    'DspcMonolayer': [['Air', 'C34D70', 'C10H18NO8P', 'D2O']],
    'NiTiMultilayer': [['Air', 'Ti', 'Ni', 'Si']],
    'FilmContrasts': [['Si', 'SiO2', 'Film', water] for water in ('D2O', 'H2O', 'CMSi')],
    'DspcContrasts': [
        ['Air', 'C34H70', 'C10D18NO8P', 'D2O'],
        ['Air', 'C34D70', 'C10H18NO8P', 'D2O'],
        ['Air', 'C34D70', 'C10D18NO8P', 'ACMW'],
    ],
    'LinkedFilmContrasts': [['Si', 'SiO2', 'Polymer', water] for water in ('D2O', 'H2O', 'CMSi')],
    'TwoLayerFilmConstraints': [['Air', 'MatA', 'MatB', 'Si']],
    'FePolarized': [['Vacuum', 'Fe', 'Si']],
    'FilmTemperatureSeries': [['Si', 'SiO2', 'Film', water] for water in ('D2O', 'H2O', 'CMSi')],
}


class Series:
    def __init__(self):
        self.x, self.y = np.empty(0), np.empty(0)

    def clear(self):
        self.x, self.y = np.empty(0), np.empty(0)

    def replaceNp(self, x, y):
        self.x, self.y = np.array(x), np.array(y)


class Area:
    def __init__(self):
        self.upper, self.lower = Series(), Series()

    def upperSeries(self):
        return self.upper

    def lowerSeries(self):
        return self.lower


@pytest.fixture(autouse=True)
def clear_global_map():
    global_object.registry.clear()
    yield
    global_object.registry.clear()


def _example(name: str) -> Project:
    project = Project()
    project.load_from_json(EXAMPLES_DIR / name / 'project.json')
    return project


def _fractions(plotting: Plotting1d, model_index: int, window=(float('nan'), float('nan'))) -> dict:
    """{label: (z, phi)} as the chart's series are filled."""
    info = plotting.volumeFractionProfile('sample', model_index, *window)
    traces = {}
    for component in info['components']:
        line, area = Series(), Area()
        plotting.fillVolumeFractionSeries(line, area, model_index, component['key'], *window)
        assert np.array_equal(area.upper.y, line.y)
        assert np.array_equal(area.lower.y, [0.0, 0.0])
        traces[component['label']] = (line.x, line.y)
    return traces


def test_the_table_covers_every_shipped_example():
    index = json.loads((EXAMPLES_DIR / 'index.json').read_text(encoding='utf-8'))
    assert sorted(entry['path'].split('/')[0] for entry in index) == sorted(COMPONENTS)


@pytest.mark.parametrize('name', list(COMPONENTS))
def test_every_shipped_example_has_admissible_closed_profiles(qcore_application, name):
    project = _example(name)
    plotting = Plotting1d(project_lib=project, parent=None)

    for model_index, labels in enumerate(COMPONENTS[name]):
        info = plotting.volumeFractionProfile('sample', model_index, float('nan'), float('nan'))
        assert [component['label'] for component in info['components']] == labels
        assert (info['notice'], info['error'], info['note']) == ('', '', '')
        traces = _fractions(plotting, model_index)
        total = np.sum([phi for _, phi in traces.values()], axis=0)
        np.testing.assert_allclose(total, 1.0, atol=1e-12)


def test_the_polarized_example_needs_no_sld_evaluation(qcore_application, monkeypatch):
    project = _example('FePolarized')
    assert project.calculator == 'refl1d'
    plotting = Plotting1d(project_lib=project, parent=None)

    def no_sld(*_args, **_kwargs):
        raise AssertionError('the volume fraction profile evaluated an SLD profile')

    monkeypatch.setattr(project, 'sld_data_for_model_at_index', no_sld)
    monkeypatch.setattr(project, 'magnetic_sld_data_for_model_at_index', no_sld)

    traces = _fractions(plotting, 0, (-20.0, 300.0))
    assert list(traces) == ['Vacuum', 'Fe', 'Si']
    z, _ = traces['Fe']
    assert (z[0], z[-1], z.size) == (-20.0, 300.0, 500)


def test_an_edited_solvent_fraction_shows_after_the_refresh(qcore_application):
    project = _example('DspcMonolayer')
    plotting = Plotting1d(project_lib=project, parent=None)
    heads = project.models[0].sample[1].layers[1]
    tails_thickness = project.models[0].sample[1].layers[0].thickness.value
    middle_of_heads = tails_thickness + heads.thickness.value / 2
    window = (middle_of_heads - 1.0, middle_of_heads + 1.0)

    def d2o_in_heads():
        z, phi = _fractions(plotting, 0, window)['D2O']
        return float(np.interp(middle_of_heads, z, phi))

    before = d2o_in_heads()
    heads.solvent_fraction.value = 0.65
    assert d2o_in_heads() == before  # served from the cache until the plots refresh
    plotting.reset_data()  # what every edit's refresh does first

    assert d2o_in_heads() > before + 0.1
