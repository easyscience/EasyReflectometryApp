import pytest

from easyreflectometry_app.Backends.Py import experiment as experiment_module


class StubModelsLogic:
    def __init__(self, _project_lib):
        # Model 0 is the current one (Sample page), model 1 the selected experiment's.
        self.scalings = [1.5, 0.9]
        self.backgrounds = [0.02, 5e-6]
        self.resolutions = ['2%', '-']
        self.index = 0
        self.current_experiment_model_index = 1
        self.set_scaling_result = True
        self.set_background_result = True
        self.set_resolution_result = True
        self.last_scaling = None
        self.last_background = None
        self.last_resolution = None

    def scaling_at(self, index):
        return self.scalings[index]

    def background_at(self, index):
        return self.backgrounds[index]

    def resolution_at(self, index):
        return self.resolutions[index]

    def set_scaling_at(self, index, value):
        self.last_scaling = (index, value)
        return self.set_scaling_result

    def set_background_at(self, index, value):
        self.last_background = (index, value)
        return self.set_background_result

    def set_resolution_at(self, index, value):
        self.last_resolution = (index, value)
        return self.set_resolution_result


class StubProjectLogic:
    def __init__(self, _project_lib):
        self.dataset_counts = {}
        self.loaded = []
        self.q_syncs = 0
        self.loaded_polarized = []
        # (list position of the new experiment, whether q_max changed)
        self.load_polarized_result = (0, True)

    def load_experiments_from_file(self, path, model_index):
        if path not in self.dataset_counts:
            raise ValueError('not a data file')
        self.loaded.append((path, model_index))

    def sync_q_max_with_loaded_experiments(self):
        self.q_syncs += 1
        return True

    def experiment_count(self):
        return sum(self.dataset_counts[path] for path, _model_index in self.loaded)

    def suggest_polarized_channel_assignment(self, paths):
        return {path: ('pp' if '_uu' in path else 'mm' if '_dd' in path else '') for path in paths}

    def load_polarized_experiment(self, channel_to_path):
        self.loaded_polarized.append(dict(channel_to_path))
        return self.load_polarized_result


def _build_experiment(monkeypatch):
    monkeypatch.setattr(experiment_module, 'ModelsLogic', StubModelsLogic)
    monkeypatch.setattr(experiment_module, 'ProjectLogic', StubProjectLogic)
    return experiment_module.Experiment(project_lib=object())


def test_experiment_properties_and_set_model_index(monkeypatch, qcore_application):
    experiment = _build_experiment(monkeypatch)

    # The selected experiment's model, not the current one: each contrast shows its own.
    assert experiment.scaling == 0.9
    assert experiment.background == 5e-6
    assert experiment.resolution == '-'
    assert experiment.experimentalData is True

    # Without a selected experiment (or one without a model): the current model, no data.
    experiment._model_logic.current_experiment_model_index = None
    assert experiment.scaling == 1.5
    assert experiment.background == 0.02
    assert experiment.resolution == '2%'
    assert experiment.experimentalData is False

    experiment.setModelIndex(3)
    assert experiment._model_logic.index == 3


def test_setters_emit_signals_only_when_logic_accepts_change(monkeypatch, qcore_application):
    experiment = _build_experiment(monkeypatch)
    changed = {'experiment': 0, 'external': 0}
    experiment.experimentChanged.connect(lambda: changed.__setitem__('experiment', changed['experiment'] + 1))
    experiment.externalExperimentChanged.connect(lambda: changed.__setitem__('external', changed['external'] + 1))

    experiment.setScaling(2.5)
    experiment.setBackground(0.1)
    experiment.setResolution('3.3')

    assert experiment._model_logic.last_scaling == (1, 2.5)
    assert experiment._model_logic.last_background == (1, 0.1)
    assert experiment._model_logic.last_resolution == (1, '3.3')
    assert changed == {'experiment': 3, 'external': 3}

    experiment._model_logic.set_scaling_result = False
    experiment._model_logic.set_background_result = False
    experiment._model_logic.set_resolution_result = False
    experiment.setScaling(7.0)
    experiment.setBackground(5.0)
    experiment.setResolution('4.4')

    assert changed == {'experiment': 3, 'external': 3}


def _count_load_signals(experiment) -> dict:
    counts = {'experiment': 0, 'loaded': [], 'q_range': 0, 'failed': []}
    experiment.experimentChanged.connect(lambda: counts.__setitem__('experiment', counts['experiment'] + 1))
    experiment.qRangeUpdated.connect(lambda: counts.__setitem__('q_range', counts['q_range'] + 1))
    experiment.experimentLoaded.connect(counts['loaded'].append)
    experiment.loadFailed.connect(counts['failed'].append)
    return counts


def test_load_adds_a_batch_of_files_to_the_current_model_and_announces_it_once(monkeypatch, qcore_application):
    experiment = _build_experiment(monkeypatch)
    experiment._project_logic.dataset_counts = {'A': 2, 'B': 1}
    experiment._model_logic.index = 1
    monkeypatch.setattr(experiment_module.IO, 'generalizePath', lambda path: path)
    counts = _count_load_signals(experiment)

    experiment.load(['A', 'bad, name', 'B'])  # a list keeps a comma in a file name

    # Every file goes to the model that was current, whatever the number of its datasets
    assert experiment._project_logic.loaded == [('A', 1), ('B', 1)]
    # One q-range pass and one announcement for the batch; the charts are told to show
    # what was loaded, the last new experiment current
    assert experiment._project_logic.q_syncs == 1
    assert counts == {'experiment': 1, 'loaded': [2], 'q_range': 1, 'failed': ['bad, name: not a data file']}


def test_load_without_a_readable_file_changes_nothing(monkeypatch, qcore_application):
    experiment = _build_experiment(monkeypatch)
    monkeypatch.setattr(experiment_module.IO, 'generalizePath', lambda path: path)
    counts = _count_load_signals(experiment)

    experiment.load('A,B')

    assert experiment._project_logic.q_syncs == 0
    assert counts == {'experiment': 0, 'loaded': [], 'q_range': 0, 'failed': ['A: not a data file\nB: not a data file']}


def test_suggest_polarized_channels_returns_editable_rows(monkeypatch, qcore_application):
    experiment = _build_experiment(monkeypatch)
    monkeypatch.setattr(experiment_module.IO, 'generalizePath', lambda path: path)

    rows = experiment.suggestPolarizedChannels('data/run_uu.dat,data/run_dd.dat,data/run_x.dat')

    assert rows == [
        {'path': 'data/run_uu.dat', 'name': 'run_uu.dat', 'channel': 'pp'},
        {'path': 'data/run_dd.dat', 'name': 'run_dd.dat', 'channel': 'mm'},
        {'path': 'data/run_x.dat', 'name': 'run_x.dat', 'channel': ''},
    ]


def _channel_files(tmp_path) -> tuple:
    """Two real files: the loader only accepts paths that exist."""
    pp_path = tmp_path / 'run_uu.dat'
    mm_path = tmp_path / 'run_dd.dat'
    for path in (pp_path, mm_path):
        path.write_text('0.1 1.0 0.01\n')
    return str(pp_path), str(mm_path)


def test_load_polarized_builds_channel_mapping_and_emits(monkeypatch, qcore_application, tmp_path):
    experiment = _build_experiment(monkeypatch)
    pp_path, mm_path = _channel_files(tmp_path)
    counts = _count_load_signals(experiment)

    experiment.loadPolarized(
        [
            {'path': pp_path, 'channel': 'pp'},
            {'path': mm_path, 'channel': 'mm'},
            {'path': str(tmp_path / 'run_x.dat'), 'channel': ''},  # 'not used' rows are excluded
        ]
    )

    assert experiment._project_logic.loaded_polarized == [{'pp': pp_path, 'mm': mm_path}]
    # The new experiment is announced once: experimentLoaded has the Analysis backend tell the charts
    assert counts == {'experiment': 1, 'loaded': [0], 'q_range': 1, 'failed': []}


def test_polarized_slots_accept_qjsvalues_from_qml(monkeypatch, qcore_application, tmp_path):
    # QML hands over JS arrays/objects as QJSValue, not Python lists/dicts.
    from PySide6.QtQml import QJSEngine

    experiment = _build_experiment(monkeypatch)
    pp_path, mm_path = _channel_files(tmp_path)
    monkeypatch.setattr(experiment_module.IO, 'generalizePath', lambda path: path)
    engine = QJSEngine()

    paths = engine.evaluate(f"(['{pp_path}', '{mm_path}'])".replace('\\', '/'))
    rows = experiment.suggestPolarizedChannels(paths)
    assert [row['channel'] for row in rows] == ['pp', 'mm']

    assignments = engine.evaluate(
        f"([{{path: '{pp_path}', channel: 'pp'}}, {{path: '{mm_path}', channel: 'mm'}}])".replace('\\', '/')
    )
    experiment.loadPolarized(assignments)
    assert experiment._project_logic.loaded_polarized == [{'pp': pp_path.replace('\\', '/'), 'mm': mm_path.replace('\\', '/')}]


@pytest.mark.parametrize(
    'rows, message',
    [
        ([{'path': 'run_x.dat', 'channel': ''}], 'at least one file'),
        ([], 'at least one file'),
        ('run_uu.dat', 'Expected a list'),
        ([{'channel': 'pp'}], 'Malformed'),
        ([{'path': 'PP_FILE', 'channel': 'up'}], 'Unknown spin channel'),
        ([{'path': 'PP_FILE', 'channel': 'pp'}, {'path': 'MM_FILE', 'channel': 'pp'}], 'more than one file'),
        ([{'path': 'missing.dat', 'channel': 'pp'}], 'No such file'),
    ],
)
def test_load_polarized_rejects_invalid_assignments(monkeypatch, qcore_application, tmp_path, rows, message):
    """QML is not a trust boundary: the slot validates its own input."""
    experiment = _build_experiment(monkeypatch)
    pp_path, mm_path = _channel_files(tmp_path)
    substitutes = {'PP_FILE': pp_path, 'MM_FILE': mm_path}
    if isinstance(rows, list):
        rows = [
            {**row, 'path': substitutes[row['path']]} if row.get('path') in substitutes else row for row in rows
        ]

    failures = []
    experiment.loadFailed.connect(failures.append)

    with pytest.raises(ValueError, match=message):
        experiment.loadPolarized(rows)

    assert experiment._project_logic.loaded_polarized == []
    assert len(failures) == 1 and message.lower() in failures[0].lower()
