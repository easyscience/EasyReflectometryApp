import hashlib
import json
import logging
import os
import shutil
import tempfile
from copy import copy
from pathlib import Path
from typing import Callable

import numpy as np
from easyreflectometry import Project as ProjectLib

from .experiments import ordered_experiment_items
from .minimizers import apply_app_defaults

logger = logging.getLogger(__name__)

#: The example projects shipped with the app, built by `examples/make_example_projects.py`.
EXAMPLES_DIR = Path(__file__).resolve().parents[3] / 'Examples'


def available_examples(directory: Path = EXAMPLES_DIR) -> list[dict]:
    """The example projects, in the order of the directory's `index.json`.

    Each entry has the `name` and `description` the Project page lists, and the absolute `path`
    of the project file. An entry whose file is missing is left out, and an unreadable index
    lists nothing: either is a packaging fault, which must not stop the app from starting.
    """
    try:
        index = json.loads((directory / 'index.json').read_text(encoding='utf-8'))
    except (OSError, ValueError):
        logger.warning('Cannot read the index of the example projects in %s', directory, exc_info=True)
        return []
    examples = []
    for entry in index:
        try:
            path = directory / entry['path']
            example = {'name': str(entry['name']), 'description': str(entry.get('description', '')), 'path': path.as_posix()}
        except (KeyError, TypeError):
            logger.warning('Skipping a malformed entry of the example index: %r', entry)
            continue
        if not path.is_file():
            logger.warning('Skipping the example %r: %s does not exist', example['name'], path)
            continue
        examples.append(example)
    return examples


class Project:
    def __init__(self, project_lib: ProjectLib):
        self._project_lib = project_lib
        self._last_q_range_changed = False
        # Called before the project is serialized, so state kept outside the library (e.g. the
        # GUI's constraint rows) can be written into it first.
        self._pre_save_hooks: list[Callable[[], None]] = []
        # Called once a project has been loaded or reset, before anything reads or fingerprints
        # it, so such state can be rebuilt from the new project.
        self._post_load_hooks: list[Callable[[], None]] = []
        self._project_lib.default_model()
        apply_app_defaults(self._project_lib)
        self._update_enablement_of_fixed_layers_for_model(0)
        # Set by `record_default_content` once the backend is wired; until then all content
        # counts as custom.
        self._default_content_fingerprint = None

    @property
    def created(self) -> bool:
        return self._project_lib.created

    @property
    def path(self) -> str:
        return str(self._project_lib.path)

    @property
    def path_json(self) -> str:
        """Path of the project file itself, as named in save feedback and error messages."""
        return str(self._project_lib.path_json)

    @property
    def root_path(self) -> str:
        return str(self._project_lib.path.parent)

    @root_path.setter
    def root_path(self, new_value: str) -> None:
        self._project_lib.set_path_project_parent(Path(new_value).parent)

    @property
    def name(self) -> str:
        return self._project_lib._info['name']

    @name.setter
    def name(self, new_value: str) -> None:
        self._project_lib._info['name'] = new_value

    @property
    def description(self) -> str:
        return self._project_lib._info['short_description']

    @description.setter
    def description(self, new_value: str) -> None:
        self._project_lib._info['short_description'] = new_value

    @property
    def creation_date(self) -> str:
        # Despite its key, the library stamps 'modified' only in `Project.create()`
        # (saving leaves it alone), so it holds the creation time.
        return self._project_lib._info['modified']

    @property
    def q_min(self) -> float:
        return self._project_lib.q_min

    def set_q_min(self, new_value: float) -> bool:
        if new_value != self._project_lib.q_min:
            self._project_lib.q_min = new_value
            return True
        return False

    @property
    def q_max(self) -> float:
        return self._project_lib.q_max

    def set_q_max(self, new_value: float) -> bool:
        if new_value != self._project_lib.q_max:
            self._project_lib.q_max = new_value
            return True
        return False

    @property
    def q_resolution(self) -> int:
        return self._project_lib.q_resolution

    def set_q_resolution(self, new_value: int) -> bool:
        if new_value != self._project_lib.q_resolution:
            self._project_lib.q_resolution = new_value
            return True
        return False

    @property
    def experimental_data_at_current_index(self) -> bool:
        experimental_data = False
        try:
            self._project_lib.experimental_data_for_model_at_index(self._project_lib._current_model_index)
            experimental_data = True
        except IndexError:
            pass
        return experimental_data

    def _update_enablement_of_fixed_layers_for_model(self, index: int) -> None:
        """Re-derive superphase/subphase layer enablement from assembly position.

        Enablement is position-based (superphase = first layer of the first
        assembly, subphase = last layer of the last assembly), so it must be
        recomputed whenever assemblies, or the layers inside them, are added,
        removed, duplicated or reordered. The layer table reads the resulting
        flags. This method is idempotent: it first re-enables every layer,
        then disables the fixed superphase/subphase parameters. A full reset is
        safe because this is the only code path that disables layer enablement
        (issue #329).
        """
        sample = self._project_lib.models[index].sample
        for assembly in sample:
            for layer in assembly.layers:
                layer.thickness.enabled = True
                layer.roughness.enabled = True
        if len(sample) == 0:
            return
        # Superphase (first assembly, first layer): thickness and roughness fixed.
        if len(sample[0].layers) > 0:
            sample[0].layers[0].thickness.enabled = False
            sample[0].layers[0].roughness.enabled = False
        # Subphase (last assembly, last layer): thickness fixed.
        if len(sample[-1].layers) > 0:
            sample[-1].layers[-1].thickness.enabled = False

    def info(self) -> dict:
        info = copy(self._project_lib._info)
        info['location'] = self._project_lib.path
        return info

    def add_pre_save_hook(self, hook: Callable[[], None]) -> None:
        self._pre_save_hooks.append(hook)

    def _run_pre_save_hooks(self) -> None:
        for hook in self._pre_save_hooks:
            hook()

    def add_post_load_hook(self, hook: Callable[[], None]) -> None:
        self._post_load_hooks.append(hook)

    def _run_post_load_hooks(self) -> None:
        for hook in self._post_load_hooks:
            hook()

    def content_fingerprint(self) -> str:
        """A digest of exactly what `save()` would write.

        Used to tell a real edit from a signal that merely looks like one: selecting another
        model or assembly emits the same signals as editing them, but does not change this.
        Costs one serialization (under 10 ms with an experiment loaded), so callers keep it to
        the moment a project might turn from clean to edited, not to every signal.

        :raises Exception: whatever `as_dict` raises; a caller that cannot fingerprint the
            project must treat it as changed.
        """
        return self._fingerprint(with_info=True)

    def has_custom_content(self) -> bool:
        """Whether the samples, data or fit settings differ from those of a new project.

        The project's name, description and location are left out: they are what a new
        project replaces anyway. A project that cannot be fingerprinted counts as changed.
        """
        try:
            return self._fingerprint(with_info=False) != self._default_content_fingerprint
        except Exception:
            return True

    def record_default_content(self) -> None:
        """Take the current content as what a new project holds.

        Done after a reset and once the backend is wired at startup: every part that wraps the
        library project sets up its default model again (advancing the model colour counter),
        and the save hooks are only registered then. Content that cannot be fingerprinted leaves
        nothing to compare with, so all content then counts as custom.
        """
        try:
            self._default_content_fingerprint = self._fingerprint(with_info=False)
        except Exception:
            self._default_content_fingerprint = None

    def _fingerprint(self, with_info: bool) -> str:
        self._run_pre_save_hooks()
        content = self._project_lib.as_dict()
        if not with_info:
            content.pop('info', None)
        return hashlib.sha256(json.dumps(content, sort_keys=True).encode('utf-8')).hexdigest()

    def create(self) -> None:
        self._project_lib.create()
        self._run_pre_save_hooks()
        self._project_lib.save_as_json()

    @property
    def path_backup(self) -> str:
        """Where an automatic save keeps the project file it replaces."""
        return str(self._backup_path())

    def _backup_path(self) -> Path:
        path_json = Path(self._project_lib.path_json)
        return path_json.with_name(path_json.name + '.bak')

    def save(self, backup: bool = False) -> None:
        """Write the project file.

        :param backup: first keep the file being replaced as `path_backup`, so that the save can
            be undone by hand. Automatic saves ask for this; they write without the user deciding
            that the state on screen is worth keeping.
        """
        self._run_pre_save_hooks()
        if backup:
            self._rotate_backup()
        self._project_lib.save_as_json(overwrite=True)

    def _rotate_backup(self) -> None:
        """Copy the current project file over the backup, atomically.

        A failure is logged and swallowed: the backup is a convenience, and the save itself is
        atomic, so refusing to save over a missing backup would only lose the newer work.
        """
        source = Path(self._project_lib.path_json)
        if not source.is_file():
            return
        destination = self._backup_path()
        temporary = None
        try:
            # Same directory as the destination, so that the replace is atomic.
            file_descriptor, temporary_name = tempfile.mkstemp(
                dir=destination.parent, prefix=f'{destination.name}.', suffix='.tmp'
            )
            os.close(file_descriptor)
            temporary = Path(temporary_name)
            shutil.copy2(source, temporary)
            os.replace(temporary, destination)
        except OSError:
            logger.warning('Could not back up %s before an automatic save', source, exc_info=True)
            if temporary is not None:
                temporary.unlink(missing_ok=True)

    def load(self, path: str) -> None:
        self._project_lib.load_from_json(path)
        self._run_post_load_hooks()

    def load_example(self, path: str) -> None:
        """Load an example's content as the start of a project that is not created yet.

        Loading binds a project to the file's directory, which for an example is inside the
        app's installation. The example is detached from it, as if its content had been built
        in this session: there is nothing to save until the user creates a project from it, so
        neither a save nor an automatic save can write over the shipped example.
        """
        self._project_lib.load_from_json(path)
        self._project_lib._created = False
        self._project_lib.set_path_project_parent(Path.home())
        self._run_post_load_hooks()

    def load_experiment(self, path: str) -> bool:
        self._project_lib.load_experiment_for_model_at_index(path, self._project_lib._current_model_index)
        return self._sync_q_max_with_loaded_experiments()

    def load_new_experiment(self, path: str) -> bool:
        self._project_lib.load_new_experiment(path)
        return self._sync_q_max_with_loaded_experiments()

    def append_to_current_experiment(self, path: str) -> bool:
        """Merge another measured curve of the same contrast into the current experiment.

        Every point keeps the resolution it was measured with, see
        ``Project.append_to_experiment_at_index``; a polarized experiment and a
        file holding several datasets are refused there with ``ValueError``.

        :return: True if q_max was changed, False otherwise.
        """
        keys = [key for key, _ in ordered_experiment_items(self._project_lib)]
        position = self._project_lib._current_experiment_index
        if not 0 <= position < len(keys):
            raise IndexError('Select the experiment to add the file(s) to.')
        self._project_lib.append_to_experiment_at_index(keys[position], path)
        return self._sync_q_max_with_loaded_experiments()

    def count_datasets_in_file(self, path: str) -> int:
        return self._project_lib.count_datasets_in_file(path)

    def load_all_experiments_from_file(self, path: str) -> tuple[int, bool]:
        loaded_count = self._project_lib.load_all_experiments_from_file(path)
        q_max_changed = self._sync_q_max_with_loaded_experiments()
        return loaded_count, q_max_changed

    def suggest_polarized_channel_assignment(self, paths: list[str]) -> dict[str, str]:
        """Suggested spin channel per file, as channel-value strings ('' when undetected)."""
        suggestion = self._project_lib.suggest_polarized_channel_assignment(paths)
        return {path: (channel.value if channel is not None else '') for path, channel in suggestion.items()}

    def load_polarized_experiment(self, channel_to_path: dict[str, str]) -> tuple[int, bool]:
        """Load one polarized experiment from a channel → file mapping.

        :return: (list position of the new experiment, whether q_max changed).
        """
        key = self._project_lib.load_polarized_experiment(channel_to_path)
        q_max_changed = self._sync_q_max_with_loaded_experiments()
        return self._position_of_experiment(key), q_max_changed

    def experiment_count(self) -> int:
        return len(ordered_experiment_items(self._project_lib))

    def _position_of_experiment(self, key) -> int:
        """Position of an experiment key in the ordered experiment list (-1 if unknown).

        The UI addresses experiments by list position, which only matches the
        storage key while the keys are contiguous.
        """
        try:
            return [k for k, _ in ordered_experiment_items(self._project_lib)].index(key)
        except ValueError:
            return -1

    def _sync_q_max_with_loaded_experiments(self) -> bool:
        """Set model q_max to the largest q value found in loaded experiments.

        :return: True if q_max was changed, False otherwise.
        :rtype: bool
        """
        experiments = self._project_lib._experiments
        if not experiments:
            return False

        if hasattr(experiments, 'values'):
            experiment_iterable = experiments.values()
        else:
            experiment_iterable = experiments

        q_max_candidates = []
        datasets = []
        for experiment in experiment_iterable:
            channels = getattr(experiment, 'channels', None)
            if channels is not None:
                # A polarized experiment: one dataset per spin channel.
                datasets.extend(channels.values())
            else:
                datasets.append(experiment)
        for experiment in datasets:
            x_values = getattr(experiment, 'x', None)
            if x_values is None:
                continue

            q_values = np.asarray(x_values, dtype=float)
            if q_values.size == 0:
                continue

            finite_q_values = q_values[np.isfinite(q_values)]
            if finite_q_values.size == 0:
                continue

            q_max_candidates.append(float(np.max(finite_q_values)))

        if not q_max_candidates:
            return False

        new_q_max = max(q_max_candidates)
        if new_q_max != self._project_lib.q_max:
            self._project_lib.q_max = new_q_max
            return True
        return False

    def set_sample_from_orso(self, sample) -> None:
        self._project_lib.set_sample_from_orso(sample)

    def add_sample_from_orso(self, sample) -> None:
        """Add a new model with the given sample to the existing model collection."""
        self._project_lib.add_sample_from_orso(sample)
        new_model_index = len(self._project_lib.models) - 1
        self._update_enablement_of_fixed_layers_for_model(new_model_index)

    def replace_models_from_orso(self, sample) -> None:
        """Replace all existing models with a single model built from the loaded sample."""
        self._project_lib.replace_models_from_orso(sample)
        self._update_enablement_of_fixed_layers_for_model(0)

    def reset(self) -> None:
        self._project_lib.reset()
        self._project_lib.default_model()
        # A loaded project keeps its own minimizer; only a new one gets the app's.
        apply_app_defaults(self._project_lib)
        self._run_post_load_hooks()
        self.record_default_content()

    @property
    def load_report(self) -> list[str]:
        """Warnings about the last loaded project file, e.g. an unavailable minimizer."""
        return list(self._project_lib.load_report)
