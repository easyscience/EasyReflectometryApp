"""The example projects on the Project page: the shipped files, loading one, and keeping it.

An example is loaded as the content of a project that is not created yet. These tests pin what
that guarantees: every shipped example loads with its models and data, nothing can be written
back into the installation, and "Create a new project" turns it into a project of the user's.
"""

import json
from pathlib import Path

import pytest
from easyreflectometry import Project as ProjectLib
from easyscience import global_object

from easyreflectometry_app.Backends.Py import py_backend as backend_module
from easyreflectometry_app.Backends.Py.logic.project import EXAMPLES_DIR
from easyreflectometry_app.Backends.Py.logic.project import available_examples

ROOT = Path(__file__).resolve().parents[2]
GUI = ROOT / 'src' / 'easyreflectometry_app' / 'Gui'

#: index path -> (models, experiments, calculator) each example must load with.
EXPECTED = {
    'PolymerFilm/project.json': (1, 1, 'refnx'),
    'DspcMonolayer/project.json': (1, 1, 'refnx'),
    'NiTiMultilayer/project.json': (1, 1, 'refnx'),
    'FilmContrasts/project.json': (3, 3, 'refnx'),
    'DspcContrasts/project.json': (3, 3, 'refnx'),
    'LinkedFilmContrasts/project.json': (3, 3, 'refnx'),
    'TwoLayerFilmConstraints/project.json': (1, 1, 'refnx'),
    'FePolarized/project.json': (1, 1, 'refl1d'),
    'FilmTemperatureSeries/project.json': (3, 36, 'refnx'),
}


@pytest.fixture(autouse=True)
def clear_global_map():
    global_object.registry.clear()
    yield
    global_object.registry.clear()


def _index() -> list[dict]:
    return json.loads((EXAMPLES_DIR / 'index.json').read_text(encoding='utf-8'))


def test_every_shipped_example_is_listed_in_index_order():
    examples = available_examples()

    assert [entry['path'] for entry in _index()] == list(EXPECTED)
    assert [Path(example['path']) for example in examples] == [EXAMPLES_DIR / path for path in EXPECTED]
    assert all(example['name'] and example['description'] for example in examples)


def test_shipped_examples_are_in_the_current_file_format():
    """A format bump must come with regenerated examples (examples/make_example_projects.py)."""
    for path in EXPECTED:
        project_dict = json.loads((EXAMPLES_DIR / path).read_text(encoding='utf-8'))
        assert project_dict['file_format'] == ProjectLib.FILE_FORMAT, path


def test_a_broken_installation_lists_what_it_can(tmp_path):
    assert available_examples(tmp_path) == []

    (tmp_path / 'index.json').write_text('not json', encoding='utf-8')
    assert available_examples(tmp_path) == []

    (tmp_path / 'Present').mkdir()
    (tmp_path / 'Present' / 'project.json').write_text('{}', encoding='utf-8')
    index = [
        {'path': 'Missing/project.json', 'name': 'Missing', 'description': ''},
        {'name': 'No path'},
        {'path': 'Present/project.json', 'name': 'Present', 'description': 'here'},
    ]
    (tmp_path / 'index.json').write_text(json.dumps(index), encoding='utf-8')
    assert [example['name'] for example in available_examples(tmp_path)] == ['Present']


@pytest.mark.parametrize('relative_path', list(EXPECTED))
def test_each_example_loads_as_a_project_not_created_yet(qcore_application, relative_path):
    backend = backend_module.PyBackend()
    project = backend._project
    errors, saved = [], []
    project.projectLoadError.connect(errors.append)
    project.projectSaveError.connect(errors.append)
    project.projectSaved.connect(saved.append)
    path = EXAMPLES_DIR / relative_path
    shipped = path.read_bytes()

    project.loadExample(str(path))

    assert errors == []
    models, experiments, calculator = EXPECTED[relative_path]
    assert len(backend._project_lib.models) == models
    assert len(backend._project_lib.experiments) == experiments
    assert backend._project_lib.calculator == calculator
    assert project.isExample is True
    assert project.created is False
    assert project.hasUnsavedChanges is False
    assert project.name == next(entry['name'] for entry in _index() if entry['path'] == relative_path)
    # The content is the user's to keep: "Create a new project" asks whether to keep it.
    assert project.hasCustomContent() is True

    # Nothing is written back into the installation, by hand or automatically.
    project.markDirty()
    assert project.autosave('test') is False
    project.save()
    assert saved == []
    assert len(errors) == 1 and 'No project has been created yet' in errors[0]
    assert path.read_bytes() == shipped
    assert not (EXAMPLES_DIR / relative_path).with_name('project.json.bak').exists()


@pytest.mark.parametrize('relative_path', list(EXPECTED))
def test_every_page_can_show_each_example(qcore_application, relative_path):
    """Read every property the pages bind to. A getter that raises shows in QML only as
    "Error: <NULL>" and leaves the page broken (DSPC once put its solvated materials
    into the materials palette, whose rows need Parameter SLDs)."""
    backend = backend_module.PyBackend()
    backend._project.loadExample(str(EXAMPLES_DIR / relative_path))

    failures = []
    for part in ('_project', '_sample', '_experiment', '_analysis', '_summary', '_status'):
        page = getattr(backend, part)
        meta = page.metaObject()
        # From 1, after QObject's objectName: Sample and Analysis declare their
        # properties in mixins, which propertyOffset() does not count as their own.
        for i in range(1, meta.propertyCount()):
            name = meta.property(i).name()
            try:
                getattr(page, name)
            except Exception as error:  # noqa: BLE001 - every failure is reported
                failures.append(f'{part}.{name}: {error!r}')
    assert failures == []
    materials = backend._project_lib._materials
    assert all(hasattr(material.sld, 'value') for material in materials), [m.name for m in materials]


def test_the_linked_contrasts_example_lists_its_links_and_constraints(qcore_application):
    """The Constraints list shows what a user would have made with Link models and Add constraint."""
    backend = backend_module.PyBackend()
    backend._project.loadExample(str(EXAMPLES_DIR / 'LinkedFilmContrasts' / 'project.json'))

    rows = {(row['type'], row['dependentName'], row['expression']) for row in backend._sample.constraintsList}

    assert rows == {
        ('link', 'Film in H2O', 'linked to Film in D2O (5 tied parameter(s))'),
        ('link', 'Film in CMSi', 'linked to Film in D2O (5 tied parameter(s))'),
        ('dynamic', 'Film in H2O scale', 'Film in D2O scale'),
        ('dynamic', 'Film in CMSi scale', 'Film in D2O scale'),
        ('dynamic', 'CMSi sld', '0.38 * D2O sld + 0.62 * H2O sld'),
    }
    d2o, h2o, cmsi = (backend._project_lib._materials[i].sld for i in (3, 4, 5))
    d2o.value = 6.2
    assert cmsi.value == pytest.approx(0.38 * 6.2 + 0.62 * h2o.value)


def test_the_film_contrasts_table_names_each_layer(qcore_application):
    """Issue #394: the shared oxide and film layers were both 'Film in D2O+Film in H2O+Film in
    CMSi Oxide and film thickness', which the table elided to 'Film in … thickness'."""
    backend = backend_module.PyBackend()
    backend._project.loadExample(str(EXAMPLES_DIR / 'FilmContrasts' / 'project.json'))
    logic = backend._analysis._parameters_logic

    names = [row['display_name'] for row in logic.all_parameters() if row['display_name'].endswith(' thickness')]

    assert names == [
        'Superphase thickness',
        'Film thickness',
        'SiO2 thickness',
        'Film in D2O Subphase thickness',
        'Film in H2O Subphase thickness',
        'Film in CMSi Subphase thickness',
    ]
    # A shared layer no longer carries the models' names, but filtering by one still finds it.
    logic.set_name_filter_criteria('Film in H2O')
    assert 'SiO2 thickness' in [row['display_name'] for row in logic.parameters]


def test_the_film_contrasts_share_the_scale_of_the_contrast_with_a_critical_edge(qcore_application):
    """reflectometry-lib#493, #494: only D2O has a critical edge; the H2O and CMSi scales follow its scale."""
    backend = backend_module.PyBackend()
    backend._project.loadExample(str(EXAMPLES_DIR / 'FilmContrasts' / 'project.json'))
    reference, *others = (model.scale for model in backend._project_lib.models)

    reference.value = 1.1

    assert reference.independent and reference.free
    assert all(not scale.independent and scale.value == reference.value for scale in others)


def test_the_temperature_series_example_arrives_with_one_scan_point_in_the_fit(qcore_application):
    """Twelve temperatures cannot share one film thickness, so the example fits one at a time."""
    backend = backend_module.PyBackend()
    backend._project.loadExample(str(EXAMPLES_DIR / 'FilmTemperatureSeries' / 'project.json'))
    project = backend._project_lib
    experiments = [project.experiments[key] for key in sorted(project.experiments)]

    assert [experiment.name for experiment in experiments[:4]] == [
        'Film in D2O at 20 C',
        'Film in H2O at 20 C',
        'Film in CMSi at 20 C',
        'Film in D2O at 25 C',
    ]
    # Each contrast's twelve datasets are its model's; a scan point is three adjacent rows.
    assert [project.models.index(experiment.model) for experiment in experiments] == [0, 1, 2] * 12
    assert [experiment.include_in_fit for experiment in experiments] == [True] * 3 + [False] * 33


def test_the_temperature_series_example_fits_to_the_simulated_structure(qcore_application):
    """The example is fittable as it opens: the film is 80.04 A at 20 C, the oxide 15 A."""
    backend = backend_module.PyBackend()
    backend._project.loadExample(str(EXAMPLES_DIR / 'FilmTemperatureSeries' / 'project.json'))
    project = backend._project_lib
    oxide, film = project.models[0].sample[1].layers

    prepared = project.prepare_fit()
    run = project.record_fit(prepared, prepared.execute())

    assert run.status == 'completed'
    assert run.pooled['classical_reduced_chi2'] == pytest.approx(1.0, abs=0.3)
    assert film.thickness.value == pytest.approx(80.04, abs=1.0)
    assert oxide.thickness.value == pytest.approx(15.0, abs=1.0)
    assert film.material.sld.value == pytest.approx(2.0, abs=0.1)
    # Each contrast is normalised by its own scale, 1.0 / 0.95 / 1.0 as simulated.
    assert [model.scale.value for model in project.models] == pytest.approx([1.0, 0.95, 1.0], abs=0.05)


def test_creating_a_project_from_an_example_keeps_its_content(qcore_application, tmp_path):
    backend = backend_module.PyBackend()
    project = backend._project
    project.loadExample(str(EXAMPLES_DIR / 'FilmContrasts' / 'project.json'))

    # What the description dialog does on OK after "Keep sample and data".
    project.setName('My film')
    project.setLocation(str(tmp_path / 'My film'))
    project.create()

    assert project.created is True
    assert project.isExample is False
    saved = json.loads((tmp_path / 'My film' / 'project.json').read_text(encoding='utf-8'))
    assert saved['info']['name'] == 'My film'
    assert len(saved['experiments']) == 3
    assert len(saved['models']['data']) == 3


@pytest.mark.parametrize('relative_path', list(EXPECTED))
def test_an_untouched_example_is_not_unsaved_work(qcore_application, relative_path):
    """Loading another example over an untouched one does not ask (issue #397).

    The deferred relays of the load (e.g. the coalesced constraintsChanged) land one event-loop
    turn later; they must not make the example look changed.
    """
    backend = backend_module.PyBackend()
    project = backend._project
    project.loadExample(str(EXAMPLES_DIR / relative_path))
    qcore_application.processEvents()

    assert project.hasUnsavedWork() is False
    # "Create a new project" still offers to keep the example's sample and data.
    assert project.hasCustomContent() is True


def test_an_edited_example_is_unsaved_work_until_another_one_replaces_it(qcore_application):
    backend = backend_module.PyBackend()
    project = backend._project
    project.loadExample(str(EXAMPLES_DIR / 'DspcContrasts' / 'project.json'))
    qcore_application.processEvents()

    backend._analysis.setMinimizerCurrentIndex(backend._analysis.minimizerCurrentIndex + 1)
    assert project.hasUnsavedWork() is True

    project.loadExample(str(EXAMPLES_DIR / 'FilmContrasts' / 'project.json'))
    qcore_application.processEvents()
    assert project.hasUnsavedWork() is False


def test_unsaved_work_outside_examples(qcore_application, tmp_path):
    """Outside an example, unsaved work is what it was before: own content, or unsaved changes."""
    backend = backend_module.PyBackend()
    project = backend._project
    assert project.hasUnsavedWork() is False

    backend._analysis.setMinimizerCurrentIndex(backend._analysis.minimizerCurrentIndex + 1)
    assert project.hasUnsavedWork() is True

    project.setName('Saved')
    project.setLocation(str(tmp_path / 'Saved'))
    project.create()
    assert project.hasUnsavedWork() is False

    project.setDescription('Edited')
    assert project.hasUnsavedWork() is True


def test_loading_a_project_or_resetting_ends_the_example(qcore_application, tmp_path):
    backend = backend_module.PyBackend()
    project = backend._project
    example = str(EXAMPLES_DIR / 'PolymerFilm' / 'project.json')

    project.loadExample(example)
    project.reset()
    assert project.isExample is False

    project.loadExample(example)
    project.setLocation(str(tmp_path / 'Saved'))
    project.setName('Saved')
    project.create()
    project.loadExample(example)
    project.load(str(tmp_path / 'Saved' / 'project.json'))
    assert project.isExample is False
    assert project.created is True


def test_qml_lists_the_examples_and_loads_them_as_examples():
    wrapper_qml = (GUI / 'Globals' / 'BackendWrapper.qml').read_text(encoding='utf-8')
    mock_qml = (ROOT / 'src' / 'easyreflectometry_app' / 'Backends' / 'Mock' / 'Project.qml').read_text(encoding='utf-8')
    sidebar_qml = (GUI / 'Pages' / 'Project' / 'Sidebar' / 'Basic' / 'Layout.qml').read_text(encoding='utf-8')
    examples_qml = (GUI / 'Pages' / 'Project' / 'Sidebar' / 'Basic' / 'Groups' / 'Examples.qml').read_text(encoding='utf-8')
    page_qml = (GUI / 'Pages' / 'Project' / 'Layout.qml').read_text(encoding='utf-8')

    assert 'readonly property var projectExamples: activeBackend.project.examples' in wrapper_qml
    assert 'readonly property bool projectIsExample: activeBackend.project.isExample' in wrapper_qml
    assert 'activeBackend.project.loadExample(path)' in wrapper_qml
    for member in ('readonly property var examples', 'property bool isExample', 'function loadExample(path)'):
        assert member in mock_qml
    assert "title: qsTr('Examples')" in sidebar_qml
    assert "Loader { source: 'Groups/Examples.qml' }" in sidebar_qml
    assert 'model: Globals.BackendWrapper.projectExamples' in examples_qml
    # One path replaces the session with an example, shared with the tutorials (which start on
    # the Home page, before the Project page exists): Gui/LoadExampleDialog.qml.
    assert 'Globals.References.applicationWindow.replaceSessionWithExample(example)' in examples_qml
    dialog_qml = (GUI / 'LoadExampleDialog.qml').read_text(encoding='utf-8')
    assert 'Globals.BackendWrapper.projectLoadExample(example.path)' in dialog_qml
    # Unsaved work is not discarded without asking, and an untouched example is not such work.
    assert 'replaceDialog.open()' in dialog_qml
    assert 'Globals.BackendWrapper.projectHasUnsavedWork()' in dialog_qml
    assert 'projectHasCustomContent' not in dialog_qml
    assert 'activeBackend.project.hasUnsavedWork()' in wrapper_qml
    assert 'function hasUnsavedWork()' in mock_qml
    # A loaded example shows its description instead of "No project defined".
    assert 'projectIsExample' in page_qml
