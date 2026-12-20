"""Multi-contrast workflow against the real library: pairing, fit scope, contrasts, links, removal."""

import warnings

import numpy as np
import pytest
from easyreflectometry import Project
from easyreflectometry.data import DataSet1D
from easyscience import global_object

from easyreflectometry_app.Backends.Py.experiment import Experiment
from easyreflectometry_app.Backends.Py.logic.experiments import Experiments
from easyreflectometry_app.Backends.Py.logic.fitting import Fitting
from easyreflectometry_app.Backends.Py.logic.minimizers import Minimizers
from easyreflectometry_app.Backends.Py.logic.parameters import Parameters
from easyreflectometry_app.Backends.Py.sample import Sample

Q = np.linspace(0.01, 0.25, 30)


@pytest.fixture(autouse=True)
def clear_global_map():
    global_object.registry.clear()
    yield
    global_object.registry.clear()


@pytest.fixture
def project_and_sample(qcore_application):
    project = Project()
    sample = Sample(project)  # installs the default model: Air | D2O film | Si
    return project, sample


def _contrast(project, sample, tie_scale=False) -> None:
    """A second model of the same structure with the D2O replaced by H2O (a new palette material)."""
    from easyreflectometry.sample import Material

    project.add_material(Material(sld=-0.56, isld=0.0, name='H2O'))
    rows = sample.contrastCandidates(0)
    d2o = next(index for index, row in enumerate(rows) if row['label'] == 'D2O')
    result = sample.addContrast(0, 'H2O', [{'candidate': d2o, 'material': sample.materialNames.index('H2O')}], tie_scale)
    assert result == {'success': True, 'message': ''}


def _data(project, index, noise=0.01) -> DataSet1D:
    y = project.model_data_for_model_at_index(index, q_range=Q).y
    y = y * (1 + noise * np.random.default_rng(index).standard_normal(Q.size))
    return DataSet1D(name=f'data {index}', x=Q, y=y, ye=(0.02 * y) ** 2, model=project.models[index], auto_background=False)


def _default_keys(sample, indices, reference=-1) -> list:
    """The keys of the rows the link preview ticks by default."""
    return [row['key'] for row in sample.planModelLink(indices, reference, False)['rows'] if row['selected']]


def _link_rows(sample) -> list:
    return [row for row in sample.constraintsList if row['type'] == 'link']


class TestContrast:
    def test_add_contrast_shares_the_untouched_structure(self, project_and_sample):
        project, sample = project_and_sample
        _contrast(project, sample)
        reference, contrast = project.models
        assert contrast.name == 'H2O'
        assert contrast.sample[0] is reference.sample[0]  # superphase: no D2O in it
        assert contrast.sample[1].layers[0].material.name == 'H2O'
        assert project.current_model_index == 1
        sample.setCurrentModelIndex(1)
        assert sample.assemblies[0]['sharedWith'] == [reference.name]
        assert sample.assemblies[1]['sharedWith'] == []

    def test_the_new_contrast_becomes_the_edited_model(self, project_and_sample):
        project, sample = project_and_sample
        changed = []
        sample.assembliesTableChanged.connect(lambda: changed.append('assemblies'))
        _contrast(project, sample)
        assert sample.currentModelIndex == 1 and 'assemblies' in changed
        assert sample.assemblies[1]['label'] == project.models[1].sample[1].name

    def test_a_tied_shared_parameter_is_not_detached(self, project_and_sample):
        from easyreflectometry.constraints import constrain_equal

        project, sample = project_and_sample
        _contrast(project, sample)
        roughness = project.models[0].sample[2].layers[0].roughness  # substrate, shared
        constrain_equal(roughness, project.models[1].sample[1].layers[0].roughness)
        table = Parameters(project)
        table.set_variability_filter_criteria('all')  # a tied row is not active: hidden by default
        row = next(row for row in table.parameters if row['unique_name'] == roughness.unique_name)
        assert not row['detachable']
        assert sample.detachParameter(roughness.unique_name, 1)['success'] is False
        assert not roughness.independent

    def test_an_empty_formula_keeps_the_reference_formula(self, project_and_sample):
        from easyreflectometry.sample import SurfactantLayer

        project, sample = project_and_sample
        project.models[0].add_assemblies(SurfactantLayer())
        rows = sample.contrastCandidates(0)
        tail = next(index for index, row in enumerate(rows) if row['kind'] == 'formula')
        assert sample.addContrast(0, 'same', [{'candidate': tail, 'formula': ''}], False)['success']
        assert sample.addContrast(0, 'bad', [{'candidate': tail, 'formula': 'C10H(('}], False)['success'] is False

    def test_unknown_substitution_is_reported(self, project_and_sample):
        project, sample = project_and_sample
        sample.contrastCandidates(0)
        result = sample.addContrast(0, 'x', [{'candidate': 0, 'formula': 'H2O'}], False)  # Air is not formula-based
        assert result['success'] is False

    def test_parameters_table_lists_a_shared_parameter_once(self, project_and_sample):
        project, sample = project_and_sample
        _contrast(project, sample)
        rows = Parameters(project).parameters
        names = [row['name'] for row in rows]
        shared = [row for row in rows if row['sharedBy']]
        assert shared and all(row['sharedBy'] == [project.models[0].name, 'H2O'] for row in shared)
        assert len(names) == len(set(names))
        # Only layer parameters can be given to one model alone; materials belong to the palette
        assert {row['detachable'] for row in shared} == {True, False}
        assert not any(row['detachable'] for row in shared if row['name'].endswith('sld'))

    def test_candidates_listed_for_another_model_are_refused(self, project_and_sample):
        project, sample = project_and_sample
        rows = sample.contrastCandidates(0)
        project.models.duplicate_model(0)
        sample.contrastCandidates(1)  # the dialog was opened again, for another model
        result = sample.addContrast(0, 'x', [{'candidate': 0, 'material': 0}], False)
        assert result['success'] is False and 'open it again' in result['message']
        assert len(project.models) == 2 and rows

    def test_detach_gives_one_model_its_own_copy(self, project_and_sample):
        project, sample = project_and_sample
        _contrast(project, sample)
        roughness = project.models[0].sample[0].layers[0].roughness  # superphase, shared
        assert sample.detachParameter(roughness.unique_name, 1)['success']
        assert project.models[1].sample[0] is not project.models[0].sample[0]
        assert project.models[1].sample[0].layers[0].roughness.independent


def _free_reference_scale(project):
    scale = project.models[0].scale
    scale.min, scale.max, scale.value = 0.5, 1.5, 0.9
    scale.fixed = False
    return scale


def _scale_row_index(sample, scale) -> int:
    return next(i for i, row in enumerate(sample.constraintsList) if row.get('uniqueName') == scale.unique_name)


class TestContrastScale:
    """reflectometry-lib#493: a new contrast's scale follows the reference's, or is its own and fixed."""

    def test_a_tied_scale_follows_the_reference(self, project_and_sample):
        project, sample = project_and_sample
        reference = _free_reference_scale(project)
        _contrast(project, sample, tie_scale=True)
        scale = project.models[1].scale
        sample.contrastCandidates(1)
        assert sample.addContrast(1, 'H2O again', [], True)['success']  # a contrast of the contrast
        second = project.models[2].scale

        reference.value = 1.2

        assert not scale.independent and not second.independent
        assert scale.value == second.value == pytest.approx(1.2)

    def test_a_tied_scale_is_listed_and_cannot_be_fitted(self, project_and_sample):
        project, sample = project_and_sample
        _contrast(project, sample, tie_scale=True)
        scale = project.models[1].scale

        row = sample.constraintsList[_scale_row_index(sample, scale)]
        table = Parameters(project)
        table.set_variability_filter_criteria('all')
        parameter = next(row for row in table.parameters if row['unique_name'] == scale.unique_name)

        assert row['type'] == 'dynamic' and project.models[0].name in row['expression']
        assert parameter['independent'] is False
        assert table.set_parameter_fit(parameter['alias'], True) is False

    def test_an_own_scale_is_a_fixed_copy(self, project_and_sample):
        project, sample = project_and_sample
        _free_reference_scale(project)
        _contrast(project, sample, tie_scale=False)
        scale = project.models[1].scale

        assert scale.independent and scale.fixed
        assert (scale.value, scale.min, scale.max) == pytest.approx((0.9, 0.5, 1.5))

    def test_removing_the_tie_leaves_the_scale_fixed(self, project_and_sample):
        project, sample = project_and_sample
        reference = _free_reference_scale(project)
        _contrast(project, sample, tie_scale=True)
        scale = project.models[1].scale
        reference.value = 1.1

        sample.removeConstraintByIndex(_scale_row_index(sample, scale))

        assert scale.independent and scale.fixed and scale.value == pytest.approx(1.1)
        assert [row['type'] for row in sample.constraintsList] == ['dynamic', 'dynamic']  # the subphase ties

    def test_removing_a_tie_loaded_from_a_project_leaves_the_scale_fixed(self, qcore_application):
        from easyreflectometry_app.Backends.Py.logic.project import EXAMPLES_DIR
        from easyreflectometry_app.Backends.Py.py_backend import PyBackend

        backend = PyBackend()
        backend._project.loadExample(str(EXAMPLES_DIR / 'LinkedFilmContrasts' / 'project.json'))
        sample, scale = backend._sample, backend._project_lib.models[1].scale
        value = scale.value
        index = next(i for i, row in enumerate(sample.constraintsList) if row['dependentName'] == 'Film in H2O scale')

        sample.removeConstraintByIndex(index)

        assert scale.independent and scale.fixed and scale.value == pytest.approx(value)

    def _constrain_to_twice_the_reference(self, project, sample, scale):
        entries = sample._constrainable_parameter_entries()
        index = next(i for i, entry in enumerate(entries) if entry['object'] is scale)
        alias = next(e['alias'] for e in sample._parameters_logic.all_parameters() if e['object'] is project.models[0].scale)
        assert sample.addConstraint(index, '=', f'2 * {alias}')['success']

    def test_removing_a_constraint_on_an_own_scale_gives_back_its_fit_tick(self, project_and_sample):
        project, sample = project_and_sample
        _free_reference_scale(project)
        _contrast(project, sample, tie_scale=False)
        scale = project.models[1].scale
        scale.fixed = False
        self._constrain_to_twice_the_reference(project, sample, scale)

        sample.removeConstraintByIndex(_scale_row_index(sample, scale))

        assert scale.independent and scale.free

    def test_removing_the_reference_model_leaves_the_scales_fixed(self, project_and_sample):
        project, sample = project_and_sample
        reference = _free_reference_scale(project)
        _contrast(project, sample, tie_scale=True)
        sample.setCurrentModelIndex(0)
        sample.contrastCandidates(0)
        assert sample.addContrast(0, 'D2O again', [], True)['success']
        reference.value = 1.1

        sample.removeModel(0, -1)

        for model in project.models:
            assert model.scale.independent and model.scale.fixed
            assert model.scale.value == pytest.approx(1.1)

    def test_a_tied_scale_survives_saving_and_loading(self, project_and_sample, tmp_path):
        from easyreflectometry_app.Backends.Py.logic.project import Project as ProjectLogic

        project, sample = project_and_sample
        _contrast(project, sample, tie_scale=True)
        project.set_path_project_parent(tmp_path)
        project._info['name'] = 'tied scale'
        sample._project_logic.save()

        global_object.registry.clear()
        reloaded = Project()
        ProjectLogic(project_lib=reloaded).load(str(project.path_json))
        reference, contrast = (model.scale for model in reloaded.models)
        reference.value = 1.3

        assert not contrast.independent and contrast.value == pytest.approx(1.3)


class TestLinkModels:
    def test_ties_geometry_but_not_material_slds(self, project_and_sample):
        project, sample = project_and_sample
        project.models.duplicate_model(0)
        result = sample.constrainModelsParameters([0, 1], False)
        assert result['tied'] > 0 and result['messages'] == []
        follower, reference = project.models[1], project.models[0]
        film = follower.sample[1].layers[0]
        assert list(film.thickness.dependency_map.values()) == [reference.sample[1].layers[0].thickness]
        assert film.material.sld.independent

    def test_a_link_is_listed_as_one_row(self, project_and_sample):
        project, sample = project_and_sample
        project.models.duplicate_model(0)
        result = sample.constrainModelsParameters([0, 1], False)

        rows = sample.constraintsList
        links = [row for row in rows if row['type'] == 'link']
        assert len(links) == 1
        assert links[0]['count'] == result['tied'] == len(links[0]['pairs'])
        assert links[0]['dependentName'] == project.models[1].name
        assert links[0]['referenceName'] == project.models[0].name
        tied = {pair['uniqueName'] for pair in links[0]['pairs']}
        assert not any(row.get('uniqueName') in tied for row in rows if row['type'] != 'link')

    def test_removing_the_link_row_restores_every_parameter(self, project_and_sample):
        project, sample = project_and_sample
        project.models.duplicate_model(0)
        film = project.models[1].sample[1].layers[0]
        film.thickness.value = 120.0
        film.roughness.value = 4.5
        sample.constrainModelsParameters([0, 1], False)
        index = next(i for i, row in enumerate(sample.constraintsList) if row['type'] == 'link')

        sample.removeConstraintByIndex(index)

        assert film.thickness.independent and film.roughness.independent
        assert film.thickness.value == pytest.approx(120.0)
        assert film.roughness.value == pytest.approx(4.5)
        assert project.links == []

    def test_removing_one_tie_of_a_link_keeps_the_others(self, project_and_sample):
        project, sample = project_and_sample
        project.models.duplicate_model(0)
        film = project.models[1].sample[1].layers[0]
        film.thickness.value = 120.0
        sample.constrainModelsParameters([0, 1], False)

        sample.removeLinkedParameter(film.thickness.unique_name)

        assert film.thickness.independent
        assert film.thickness.value == pytest.approx(120.0)
        assert not film.roughness.independent
        (link,) = [row for row in sample.constraintsList if row['type'] == 'link']
        assert film.thickness.unique_name not in {pair['uniqueName'] for pair in link['pairs']}

    def test_the_plan_lists_every_row_with_its_default(self, project_and_sample):
        project, sample = project_and_sample
        project.models.duplicate_model(0)
        film = project.models[1].sample[1].layers[0]

        plan = sample.planModelLink([0, 1], -1, False)

        assert plan['reference'] == 0 and plan['messages'] == []
        rows = {row['path']: row for row in plan['rows']}
        thickness = rows['sample/1/layers/0/thickness']
        assert thickness['selectable'] and thickness['selected'] and thickness['key'].startswith('1:')
        sld = rows['sample/1/layers/0/material/sld']
        assert sld['action'] == 'undecided' and sld['selectable'] and not sld['selected']
        assert not rows['scale']['selectable'] and rows['scale']['reason'] == 'per contrast'
        assert {row['path']: row['selected'] for row in sample.planModelLink([0, 1], -1, True)['rows']}[
            'sample/1/layers/0/material/sld'
        ]
        assert film.thickness.independent  # planning changes nothing
        assert project.links == []

    def test_the_plan_counts_parameters_the_contrasts_already_share(self, project_and_sample):
        project, sample = project_and_sample
        _contrast(project, sample)
        reference, contrast = project.models
        # The superphase and the substrate are kept by Add contrast: one object in both models
        contrast_ids = {id(parameter) for parameter in contrast.sample.get_all_parameters()}
        shared = {id(p) for p in reference.sample.get_all_parameters() if id(p) in contrast_ids}
        assert sample.planModelLink([0, 1], -1, False)['shared'] == len(shared) > 0

    def test_a_pinned_follower_is_not_tied(self, project_and_sample):
        """The library cannot see a pin (it is the app's mark) and would tie the parameter,
        leaving it dependent and still marked as pinned."""
        from easyreflectometry_app.Backends.Py.logic.helpers import is_independent

        project, sample = project_and_sample
        project.models.duplicate_model(0)
        film = project.models[1].sample[1].layers[0]
        index = next(i for i, e in enumerate(sample._constrainable_parameter_entries()) if e['object'] is film.thickness)
        assert sample.addConstraint(index, '=', '120')['success']

        rows = {row['path']: row for row in sample.planModelLink([0, 1], -1, False)['rows']}
        thickness = rows['sample/1/layers/0/thickness']
        assert not thickness['selectable'] and thickness['reason'] == 'pinned to a value'

        assert sample.constrainModelsParameters([0, 1], False)['tied'] > 0
        assert film.thickness.independent and film.thickness.value == 120.0
        assert not is_independent(film.thickness)  # still pinned
        assert not film.roughness.independent

    def test_unticked_rows_stay_free(self, project_and_sample):
        project, sample = project_and_sample
        project.models.duplicate_model(0)
        film = project.models[1].sample[1].layers[0]
        plan = sample.planModelLink([0, 1], -1, False)
        keys = [row['key'] for row in plan['rows'] if row['selected'] and not row['path'].endswith('/thickness')]

        result = sample.linkModels([0, 1], -1, keys)

        assert result['tied'] == len(keys)
        assert film.thickness.independent
        assert not film.roughness.independent

    def test_a_ticked_material_row_is_tied_without_tie_materials(self, project_and_sample):
        project, sample = project_and_sample
        project.models.duplicate_model(0)
        film = project.models[1].sample[1].layers[0]
        plan = sample.planModelLink([0, 1], -1, False)
        key = next(row['key'] for row in plan['rows'] if row['path'] == 'sample/1/layers/0/material/sld')

        sample.linkModels([0, 1], -1, [key])

        assert list(film.material.sld.dependency_map.values()) == [project.models[0].sample[1].layers[0].material.sld]
        assert film.thickness.independent

    def test_the_reference_model_can_be_chosen(self, project_and_sample):
        project, sample = project_and_sample
        project.models.duplicate_model(0)
        first, second = (model.sample[1].layers[0] for model in project.models)

        assert sample.linkModels([0, 1], 1, _default_keys(sample, [0, 1], 1))['tied'] > 0

        assert list(first.thickness.dependency_map.values()) == [second.thickness]
        assert second.thickness.independent

    def test_the_reference_must_be_selected(self, project_and_sample):
        project, sample = project_and_sample
        project.models.duplicate_model(0)
        project.models.duplicate_model(0)
        result = sample.linkModels([0, 1], 2, [])
        assert result['tied'] == 0 and 'reference' in result['messages'][0]
        assert project.links == []

    def test_nothing_ticked_links_nothing(self, project_and_sample):
        project, sample = project_and_sample
        project.models.duplicate_model(0)
        result = sample.linkModels([0, 1], -1, [])
        assert result['tied'] == 0 and result['messages']
        assert project.links == []

    def test_different_layouts_are_reported(self, project_and_sample):
        project, sample = project_and_sample
        sample.addNewModel()  # Air | SiO2 | Si, one layer fewer than the default
        project.models[1].add_assemblies()
        result = sample.constrainModelsParameters([0, 1], False)
        assert result['tied'] == 0 and 'layout' in result['messages'][0]

    def test_linking_several_models_is_all_or_nothing(self, project_and_sample):
        project, sample = project_and_sample
        project.models.duplicate_model(0)  # links cleanly
        sample.addNewModel()  # does not
        project.models[2].add_assemblies()
        result = sample.constrainModelsParameters([0, 1, 2], False)
        assert result['tied'] == 0 and 'No model was linked.' in result['messages']
        assert project.links == []
        assert project.models[1].sample[1].layers[0].thickness.independent

    def test_removing_the_last_tie_removes_the_link(self, project_and_sample):
        project, sample = project_and_sample
        project.models.duplicate_model(0)
        film = project.models[1].sample[1].layers[0]
        key = next(key for key in _default_keys(sample, [0, 1]) if key.endswith('sample/1/layers/0/roughness'))
        assert sample.linkModels([0, 1], -1, [key])['tied'] == 1

        sample.removeLinkedParameter(film.roughness.unique_name)

        assert film.roughness.independent
        assert _link_rows(sample) == []
        assert project.links == []

    def test_three_models_with_partial_ticks(self, project_and_sample):
        project, sample = project_and_sample
        project.models.duplicate_model(0)
        project.models.duplicate_model(0)
        reference, second, third = (model.sample[1].layers[0] for model in project.models)
        keys = [key for key in _default_keys(sample, [0, 1, 2]) if key != '2:sample/1/layers/0/thickness']

        result = sample.linkModels([0, 1, 2], -1, keys)

        assert result['tied'] == len(keys) and result['messages'] == []
        assert [link.follower for link in project.links] == [project.models[1], project.models[2]]
        assert list(second.thickness.dependency_map.values()) == [reference.thickness]
        assert third.thickness.independent
        assert list(third.roughness.dependency_map.values()) == [reference.roughness]
        first, second_link = (row['count'] for row in _link_rows(sample))
        assert first == second_link + 1 and first + second_link == len(keys)

    def test_removing_the_second_of_two_links(self, project_and_sample):
        project, sample = project_and_sample
        project.models.duplicate_model(0)
        project.models.duplicate_model(0)
        assert sample.constrainModelsParameters([0, 1])['tied']
        assert sample.constrainModelsParameters([0, 2])['tied']
        index = [i for i, row in enumerate(sample.constraintsList) if row['type'] == 'link'][1]

        sample.removeConstraintByIndex(index)

        assert [link.follower for link in project.links] == [project.models[1]]
        assert project.models[2].sample[1].layers[0].thickness.independent
        assert not project.models[1].sample[1].layers[0].thickness.independent
        (link,) = _link_rows(sample)
        assert link['linkIndex'] == 0

    def test_a_tie_constrained_otherwise_leaves_the_link(self, project_and_sample):
        from easyreflectometry.constraints import constrain_equal

        project, sample = project_and_sample
        project.models.duplicate_model(0)
        film = project.models[1].sample[1].layers[0]
        key = next(key for key in _default_keys(sample, [0, 1]) if key.endswith('sample/1/layers/0/thickness'))
        sample.linkModels([0, 1], -1, [key])

        constrain_equal(film.thickness, project.models[0].sample[1].layers[0].roughness)

        assert _link_rows(sample) == []
        assert any(row.get('uniqueName') == film.thickness.unique_name for row in sample.constraintsList)

    @pytest.mark.xfail(strict=True, reason='a link none of whose ties hold stays in Project.links (PR #363 review, finding B)')
    def test_a_link_without_ties_is_dropped(self, project_and_sample):
        from easyreflectometry.constraints import constrain_equal

        project, sample = project_and_sample
        project.models.duplicate_model(0)
        film = project.models[1].sample[1].layers[0]
        key = next(key for key in _default_keys(sample, [0, 1]) if key.endswith('sample/1/layers/0/thickness'))
        sample.linkModels([0, 1], -1, [key])

        constrain_equal(film.thickness, project.models[0].sample[1].layers[0].roughness)

        assert _link_rows(sample) == []  # listing the constraints is where a dead link could be dropped
        assert project.links == []


class TestExperiments:
    def test_pairing_inclusion_and_removal(self, project_and_sample):
        project, sample = project_and_sample
        project.models.duplicate_model(0)
        project.experiments = {0: _data(project, 0), 1: _data(project, 0)}
        logic = Experiments(project)

        assert logic.set_model_on_experiment(1, 1)
        assert logic.model_indices() == [0, 1]
        assert logic.set_included_in_fit(0, False)
        assert logic.included_in_fit() == [False, True]

        assert sample.removeModel(1, 0) == []  # its experiment moves to the remaining model
        assert logic.model_indices() == [0, 0]
        logic.remove_experiment(0)
        assert [experiment.name for experiment in project.experiments.values()] == ['data 0']

    def test_removing_a_model_with_its_experiments_moves_the_selection(self, qcore_application):
        from easyreflectometry_app.Backends.Py.py_backend import PyBackend

        backend = PyBackend()
        project = backend._project_lib
        project.models.duplicate_model(0)
        project.experiments = {0: _data(project, 1), 1: _data(project, 0), 2: _data(project, 0)}
        backend.analysis.setSelectedExperimentIndices([1, 2])

        assert backend.sample.removeModel(1, -1) == [0]

        # The two remaining experiments are still the selected ones, now at 0 and 1
        assert backend.analysis.selectedExperimentIndices == [0, 1]
        assert [experiment.name for experiment in project.experiments.values()] == ['data 0', 'data 0']

    def test_several_experiments_removed_with_a_model_keep_a_later_selection(self, qcore_application):
        from easyreflectometry_app.Backends.Py.py_backend import PyBackend

        backend = PyBackend()
        project = backend._project_lib
        project.models.duplicate_model(0)
        project.experiments = {
            0: _data(project, 1),
            1: _data(project, 1),
            2: _data(project, 0),
            3: _data(project, 0),
            4: _data(project, 0),
        }
        project.experiments[4].name = 'selected'
        backend.analysis.setSelectedExperimentIndices([4])

        assert backend.sample.removeModel(1, -1) == [0, 1]

        assert backend.analysis.selectedExperimentIndices == [2]
        assert project.experiments[2].name == 'selected'

    def test_rebinding_uses_the_index_from_before_the_removal(self, project_and_sample):
        project, sample = project_and_sample
        project.models.duplicate_model(0)
        project.models.duplicate_model(0)
        last = project.models[2]
        project.experiments = {0: _data(project, 0)}

        sample.removeModel(0, 2)  # the dialog lists the models as they are before the removal

        assert project.experiments[0].model is last

    def test_a_file_that_cannot_be_read_is_reported(self, project_and_sample, tmp_path):
        project, _ = project_and_sample
        broken = tmp_path / 'broken.ort'
        broken.write_text('# ORSO reflectivity data file | not really\nnonsense')
        backend = Experiment(project)
        failures = []
        backend.loadFailed.connect(failures.append)
        backend.load(str(broken))
        assert failures and 'broken.ort' in failures[0]
        assert project.experiments == {}


@pytest.mark.parametrize(('start', 'step'), [(1, 'up'), (0, 'down'), (1, 'down')])
def test_moving_the_selected_model_keeps_it_selected(project_and_sample, start, step):
    project, sample = project_and_sample
    project.models.duplicate_model(0)
    project.models.duplicate_model(0)
    project.current_model_index = start
    moved = project.models[start]
    changed = []
    sample.modelsIndexChanged.connect(lambda: changed.append(True))

    (sample.moveSelectedModelUp if step == 'up' else sample.moveSelectedModelDown)()

    assert project.models[project.current_model_index] is moved
    assert project.current_model_index == start + (-1 if step == 'up' else 1)
    assert changed


@pytest.mark.parametrize('add', ['addNewModel', 'duplicateSelectedModel'])
def test_a_new_model_is_announced_as_the_current_one(project_and_sample, add):
    # The GUI reads the current model from currentModelIndex (the Sample charts draw only it
    # when not showing all models); a stale value would point at the previous model.
    project, sample = project_and_sample
    changed = []
    sample.modelsIndexChanged.connect(lambda: changed.append(sample.currentModelIndex))

    getattr(sample, add)()

    assert changed == [1] and project.current_model_index == 1


def test_a_model_left_out_of_the_fit_does_not_block_it(project_and_sample):
    from easyreflectometry_app.Backends.Py.analysis import Analysis

    project, _ = project_and_sample
    project.models.duplicate_model(0)
    project.experiments = {0: _data(project, 0), 1: _data(project, 1)}
    project.experiments[1].include_in_fit = False
    analysis = Analysis(project)
    included_scale, excluded_film = project.models[0].scale, project.models[1].sample[1].layers[0].thickness
    included_scale.fixed = False
    included_scale.min, included_scale.max = 0.5, 1.5
    excluded_film.fixed = False
    excluded_film.max = np.inf
    names = analysis._minimizers_logic.minimizers_available()
    analysis.setMinimizerCurrentIndex(names.index('LMFit_differential_evolution'))
    analysis._cached_enabled_parameters = None

    assert analysis._prefit_errors() == []
    assert analysis.unboundedFreeParametersCount == 0
    project.experiments[1].include_in_fit = True
    assert any('does not allow' in error for error in analysis._prefit_errors())


def test_the_film_demo_sets_up_three_paired_contrasts(qcore_application):
    """The README's film_contrasts.ort workflow, through the backend."""
    from pathlib import Path

    from easyreflectometry.sample import Material

    from easyreflectometry_app.Backends.Py.py_backend import PyBackend

    url = (Path(__file__).parents[2] / 'examples' / 'datasets' / 'film_contrasts.ort').resolve().as_uri()
    backend = PyBackend()
    project, sample = backend._project_lib, backend._sample
    backend._project.sampleLoad(url, False)
    for name, sld in (('H2O', -0.56), ('CMSi', 2.07)):
        project.add_material(Material(sld=sld, isld=0.0, name=name))
    for name in ('H2O', 'CMSi'):
        sample.setCurrentModelIndex(0)  # a new contrast is selected: back to the reference
        rows = sample.contrastCandidates(0)
        d2o = next(index for index, row in enumerate(rows) if row['label'] == 'D2O')
        choice = {'candidate': d2o, 'material': sample.materialNames.index(name)}
        assert sample.addContrast(0, name, [choice], False)['success']
    backend._experiment.load([url])
    for row in range(3):
        backend.analysis.setModelOnExperiment(row, row)

    assert [model.sample[-1].layers[0].material.name for model in project.models] == ['D2O', 'H2O', 'CMSi']
    assert [project.model_index_for_experiment(key) for key in sorted(project.experiments)] == [0, 1, 2]
    assert [experiment.name for experiment in project.experiments.values()] == [
        'Film on silicon in D2O',
        'Film on silicon in H2O',
        'Film on silicon in CMSi',
    ]


def test_a_two_contrast_fit_is_recorded_per_dataset(project_and_sample):
    project, sample = project_and_sample
    _contrast(project, sample)
    for model in project.models:
        model.scale.fixed = False
    project.experiments = {0: _data(project, 0), 1: _data(project, 1)}
    logic = Fitting(project)

    prepared = logic.prepare_threaded_fit(Minimizers(project))
    with warnings.catch_warnings():
        warnings.simplefilter('ignore')
        results = prepared.execute()
    logic.on_fit_finished(results)
    logic.record_on_project(results)

    assert logic.fit_n_pars == 2
    assert [row['name'] for row in logic.fit_dataset_rows] == ['data 0', 'data 1']
    assert sum(row['share'] for row in logic.fit_dataset_rows) == pytest.approx(1.0)
