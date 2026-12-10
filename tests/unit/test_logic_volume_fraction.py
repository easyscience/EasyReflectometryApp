"""The volume fraction chart's data, from real library objects (fakes once hid API changes)."""

from types import SimpleNamespace

import numpy as np
import pytest
from easyreflectometry.model import Model
from easyreflectometry.sample import Layer
from easyreflectometry.sample import Material
from easyreflectometry.sample import MaterialSolvated
from easyreflectometry.sample import Multilayer
from easyreflectometry.sample import Sample
from easyreflectometry.sample import volume_fraction_profile
from easyscience import global_object

from easyreflectometry_app.Backends.Py.logic.structure import flatten
from easyreflectometry_app.Backends.Py.logic.volume_fraction import MAX_POINTS
from easyreflectometry_app.Backends.Py.logic.volume_fraction import MIN_POINTS
from easyreflectometry_app.Backends.Py.logic.volume_fraction import notice_text
from easyreflectometry_app.Backends.Py.logic.volume_fraction import profile_grid
from easyreflectometry_app.Backends.Py.logic.volume_fraction import volume_fraction_series
from easyreflectometry_app.Backends.Py.logic.volume_fraction import z_window


@pytest.fixture(autouse=True)
def clear_global_map():
    global_object.registry.clear()
    yield
    global_object.registry.clear()


def _model(*film, front=None, back=None) -> Model:
    front = front or Layer(Material(0.0, 0.0, 'Air'), 0, 0, name='Air')
    back = back or Layer(Material(2.07, 0.0, 'Si'), 0, 3, name='Si')
    assemblies = [Multilayer([front])] + ([Multilayer(list(film))] if film else []) + [Multilayer([back])]
    return Model(sample=Sample(*assemblies))


def _structure_colors(model: Model, materials: list) -> dict:
    """Material name -> colour in the Structure view's legend (solvated boxes read 'dry in solvent')."""
    _, legend, _ = flatten(SimpleNamespace(_models=[model], current_model_index=0, _materials=materials))
    return {entry['label'].split(' in ')[0]: entry['color'] for entry in legend}


@pytest.mark.parametrize(
    ('zmin', 'zmax', 'points'),
    [(0.0, 100.0, MIN_POINTS), (0.0, 1200.0, 1201), (-50.0, 5000.0, MAX_POINTS)],
)
def test_grid_has_one_point_per_angstrom_within_the_point_limits(zmin, zmax, points):
    grid = profile_grid(z_window(zmin, zmax))
    assert grid.size == points
    assert (grid[0], grid[-1]) == (zmin, zmax)


@pytest.mark.parametrize(('zmin', 'zmax'), [(float('nan'), 10.0), (0.0, float('nan')), (5.0, 5.0), (10.0, 0.0)])
def test_no_usable_window_means_the_library_default_grid(zmin, zmax):
    assert z_window(zmin, zmax) is None
    assert profile_grid(None) is None


def test_traces_follow_the_profile_and_the_given_grid():
    model = _model(Layer(Material(4.0, 0.0, 'Film'), 50, 2, name='Film'))
    grid = profile_grid((-20.0, 80.0))

    series = volume_fraction_series(model, [], grid)

    expected = volume_fraction_profile(model.sample, z=grid)
    assert np.array_equal(series['z'], grid)
    assert [component['label'] for component in series['components']] == ['Air', 'Film', 'Si']
    for component in series['components']:
        assert np.array_equal(series['fractions'][component['key']], expected.fractions[component['key']])
    assert series['y_range'] == pytest.approx([-0.02, 1.05])
    assert (series['notice'], series['error']) == ('', '')


def test_colours_are_the_structure_views_by_dry_material():
    d2o = Material(6.36, 0.0, 'D2O')
    tails = Material(-0.4, 0.0, 'C34H70')
    heads = Material(1.9, 0.0, 'C10H18NO8P')
    air = Material(0.0, 0.0, 'Air')
    model = _model(
        Layer(MaterialSolvated(tails, air, 0.1), 16, 3, name='Tails'),
        Layer(MaterialSolvated(heads, d2o, 0.3), 10, 3, name='Heads'),
        front=Layer(air, 0, 0, name='Air'),
        back=Layer(d2o, 0, 3, name='D2O'),
    )
    materials = [air, d2o, tails, heads]

    series = volume_fraction_series(model, materials, None)

    assert {c['label']: c['color'] for c in series['components']} == _structure_colors(model, materials)


def test_a_solvent_outside_the_table_does_not_shift_the_colours_of_later_materials():
    # 'B' is not in the table either; the Structure view never looks up the solvent 'X'.
    air, si = Material(0.0, 0.0, 'Air'), Material(2.07, 0.0, 'Si')
    model = _model(
        Layer(MaterialSolvated(Material(3.0, 0.0, 'A'), Material(1.0, 0.0, 'X'), 0.2), 20, 2, name='a'),
        Layer(Material(4.0, 0.0, 'B'), 20, 2, name='b'),
        front=Layer(air, 0, 0, name='Air'),
        back=Layer(si, 0, 3, name='Si'),
    )

    colors = {c['label']: c['color'] for c in volume_fraction_series(model, [air, si], None)['components']}

    structure = _structure_colors(model, [air, si])
    assert {label: colors[label] for label in structure} == structure
    assert colors['X'] not in structure.values()


def test_a_name_shared_by_two_slds_is_dashed():
    model = _model(Layer(Material(2.0, 0.0, 'poly'), 20, 1, name='a'), Layer(Material(4.0, 0.0, 'poly'), 20, 1, name='b'))

    components = volume_fraction_series(model, [], None)['components']

    assert [(c['label'], c['dashed']) for c in components] == [
        ('Air', False),
        ('poly', False),
        ('poly (2)', True),
        ('Si', False),
    ]


# pytest restores the warning filters per test, so the module's own filter does not apply here.
@pytest.mark.filterwarnings('ignore::easyreflectometry.sample.VolumeFractionWarning')
def test_an_inadmissible_profile_gets_a_notice_and_a_widened_y_range():
    # A thin layer between very unequal roughnesses dips below zero.
    model = _model(Layer(Material(1.0, 0.0, 'A'), 5, 1.0, name='a'), Layer(Material(2.0, 0.0, 'B'), 5, 20.0, name='b'))

    series = volume_fraction_series(model, [], None)

    assert series['notice'].startswith("Volume fraction outside [0, 1]: 'A' reaches -0.35 at z = ")
    assert "'B' reaches" in series['notice']
    assert series['notice'].endswith('values are drawn as calculated.')
    assert series['y_range'][0] < -0.35


def test_notice_says_when_the_grid_is_coarser_than_one_angstrom():
    excursion = SimpleNamespace(label='A', phi_min=-0.1, z_min=1.0, phi_max=0.5, z_max=3.0)
    assert notice_text([]) == ''
    assert 'Checked every' not in notice_text([excursion], spacing=1.0)
    assert notice_text([excursion], spacing=2.5).endswith('Checked every 2.5 Å, the displayed resolution.')


def test_a_model_without_a_profile_gives_the_reason_and_no_traces():
    model = Model(sample=Sample(Multilayer([Layer(Material(0.0, 0.0, 'Air'), 0, 0, name='Air')])))

    series = volume_fraction_series(model, [], None)

    assert 'fewer than two layers' in series['error']
    assert series['components'] == []
    assert series['fractions'] == {}
