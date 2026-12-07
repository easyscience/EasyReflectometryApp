import logging
import warnings
from contextlib import contextmanager
from datetime import datetime
from typing import Callable

from easyreflectometry import Project as ProjectLib
from easyreflectometry.orso_utils import _load_orso_any as load_orso_file
from easyreflectometry.orso_utils import load_orso_model
from PySide6.QtCore import Property
from PySide6.QtCore import QObject
from PySide6.QtCore import Signal
from PySide6.QtCore import Slot

from .helpers import IO
from .logic.project import Project as ProjectLogic
from .logic.project import available_examples

logger = logging.getLogger(__name__)


class Project(QObject):
    createdChanged = Signal()
    nameChanged = Signal()
    descriptionChanged = Signal()
    locationChanged = Signal()
    lastSavedChanged = Signal()
    hasUnsavedChangesChanged = Signal()

    externalCreatedChanged = Signal()
    externalNameChanged = Signal()
    externalProjectLoaded = Signal()
    externalProjectReset = Signal()
    # The whole session was replaced: a project or an example loaded, or a reset. Unlike
    # externalProjectLoaded, not emitted by a sample import, which replaces only models.
    sessionReplaced = Signal()
    # Emitted after a successful load with what could not be restored as saved.
    projectLoadWarning = Signal(str)
    sampleLoadWarning = Signal(str)
    projectLoadError = Signal(str)
    projectSaved = Signal(str)
    projectSaveError = Signal(str)
    autosaveEnabledChanged = Signal()
    autosaveFailingChanged = Signal()
    # Emitted when an automatic save fails after the last one succeeded; further failures in the
    # same streak only keep `autosaveFailing` set, so a broken destination does not open a
    # dialog on every tab switch.
    autosaveError = Signal(str)

    def __init__(self, project_lib: ProjectLib, parent=None):
        super().__init__(parent)
        self._logic = ProjectLogic(project_lib)
        self._last_saved = ''
        self._last_save_automatic = False
        self._has_unsaved_changes = False
        self._dirty_suspended = 0
        # Fingerprint of the project content as it was last known to match the disk (taken on
        # create, save, load and reset). None means "unknown", in which case a dirtying signal
        # is trusted as is.
        self._clean_fingerprint = None
        # On by default; the GUI restores the user's persisted choice at startup.
        self._autosave_enabled = True
        self._autosave_failing = False
        # Predicates that veto an automatic save while true (e.g. a fit thread writing the models).
        self._autosave_blockers: list[Callable[[], bool]] = []
        # Read once: the examples are part of the installation.
        self._examples = available_examples()
        # Whether the content was loaded from an example and no project has been made of it since.
        self._is_example = False

    def add_pre_save_hook(self, hook: Callable[[], None]) -> None:
        """Run `hook` before the project is serialized (save, create and dirty checks)."""
        self._logic.add_pre_save_hook(hook)

    def add_post_load_hook(self, hook: Callable[[], None]) -> None:
        """Run `hook` right after a project is loaded or reset, before it is fingerprinted."""
        self._logic.add_post_load_hook(hook)

    def record_default_content(self) -> None:
        """Take the current content as a new project's (see `hasCustomContent`)."""
        self._logic.record_default_content()

    def add_autosave_blocker(self, is_blocking: Callable[[], bool]) -> None:
        """Skip automatic saves while `is_blocking()` is true."""
        self._autosave_blockers.append(is_blocking)

    # Properties

    @Property(bool, notify=createdChanged)
    def created(self) -> bool:
        return self._logic.created

    @Property(str, notify=createdChanged)
    def creationDate(self) -> str:
        return self._logic.creation_date

    @Property(str)
    def currentProjectPath(self) -> str:
        return self._logic.path

    @Property(str, notify=lastSavedChanged)
    def lastSaved(self) -> str:
        """ISO-8601 time of the last successful save, with UTC offset, or '' if never saved.

        This is the time of the last save made from this session, which is deliberately not
        the same as `creationDate` (the stamp stored when the project was created). The value is
        left unformatted so that QML can render it with a locale-aware `Qt.formatTime`.
        """
        return self._last_saved

    @Property(bool, notify=lastSavedChanged)
    def lastSaveAutomatic(self) -> bool:
        """Whether the save `lastSaved` refers to was an automatic one."""
        return self._last_save_automatic

    @Property(bool, notify=autosaveEnabledChanged)
    def autosaveEnabled(self) -> bool:
        return self._autosave_enabled

    @Slot(bool)
    def setAutosaveEnabled(self, new_value: bool) -> None:
        # An application preference, not project content: it does not mark the project dirty.
        if self._autosave_enabled != new_value:
            self._autosave_enabled = new_value
            self.autosaveEnabledChanged.emit()
            if not new_value:
                self._set_autosave_failing(False)

    @Property(bool, notify=autosaveFailingChanged)
    def autosaveFailing(self) -> bool:
        """Whether the most recent automatic save failed and no save has succeeded since."""
        return self._autosave_failing

    @Property('QVariant', constant=True)
    def examples(self) -> list[dict]:
        """The example projects for the Project page: `name`, `description` and file `path`."""
        return self._examples

    @Property(bool, notify=createdChanged)
    def isExample(self) -> bool:
        """Whether the session holds an example that has not been created as a project yet."""
        return self._is_example

    @Property(str, notify=createdChanged)
    def backupPath(self) -> str:
        """Where automatic saves keep the version of the project file they replace."""
        return self._logic.path_backup

    @Property(bool, notify=hasUnsavedChangesChanged)
    def hasUnsavedChanges(self) -> bool:
        """Whether the project holds edits that `save()` would write to disk.

        Set from every backend signal that changes what the project file would contain (the
        inventory lives in `py_backend.DIRTYING_SIGNALS`) and from this object's own setters;
        cleared by create, save, load and reset. Always False while no project has been
        created, since there is nothing on disk for the edits to differ from.
        """
        return self._has_unsaved_changes

    # Properties with setters

    @Property(str, notify=nameChanged)
    def name(self) -> str:
        return self._logic.name

    @Slot(str)
    def setName(self, new_value: str) -> None:
        if self._logic.name != new_value:
            self._logic.name = new_value
            self.markDirty()
            self.nameChanged.emit()
            self.externalNameChanged.emit()

    @Property(str, notify=descriptionChanged)
    def description(self) -> str:
        return self._logic.description

    @Slot(str)
    def setDescription(self, new_value: str) -> None:
        if self._logic.description != new_value:
            self._logic.description = new_value
            self.markDirty()
            self.descriptionChanged.emit()

    @Property(str, notify=locationChanged)
    def location(self) -> str:
        return self._logic.root_path

    @Slot(str)
    def setLocation(self, new_value: str) -> None:
        if self._logic.root_path != new_value:
            self._logic.root_path = new_value
            self.markDirty()
            self.locationChanged.emit()

    # Methods

    @Slot(result=bool)
    def hasCustomContent(self) -> bool:
        """Whether creating a new project should first ask to keep or drop the current work."""
        return self._logic.has_custom_content()

    @Slot(result=bool)
    def hasUnsavedWork(self) -> bool:
        """Whether replacing the whole session (e.g. by loading an example) loses work.

        - A created project: whether it has unsaved changes.
        - An example: whether its content has changed since it was loaded. An untouched
          example can be loaded again as it is, so nothing is lost by replacing it.
        - Anything else not created: whether it differs from a new project
          (`hasCustomContent`).

        Unlike `hasCustomContent`, an untouched example does not count: "Create a new project"
        must still offer to keep it, but loading another example over it loses nothing.
        """
        if self._logic.created:
            return self._has_unsaved_changes
        if self._is_example:
            # `_load` records the example as its clean state; markDirty is ignored while nothing
            # is created, so the flag is not kept up to date and the content decides.
            return not self._content_unchanged_since_clean()
        return self._logic.has_custom_content()

    @Slot()
    def markDirty(self) -> None:
        """Record that the project differs from the file on disk.

        Connected to every dirtying backend signal by `py_backend._connect_dirty_tracking`, and
        called directly by this object's setters.

        Ignored while no project has been created (nothing on disk to differ from, and `save()`
        refuses anyway) and while a create/load/reset is fanning out its own signals. The
        signals are a fast, over-approximate trigger: some fire on a mere selection change, and
        the sample's coalesced `constraintsChanged` fires one event-loop turn after the load
        that caused it. So the clean-to-edited transition is confirmed against the content
        fingerprint recorded at the last clean point, which costs one serialization per
        transition rather than one per signal.
        """
        if self._dirty_suspended or self._has_unsaved_changes:
            return
        if not self._logic.created:
            return
        if self._content_unchanged_since_clean():
            return
        self._set_dirty()

    def content_fingerprint(self) -> str:
        """A digest of what `save()` would write; it changes with any edit to the content.

        :raises Exception: whatever serializing the project raises.
        """
        return self._logic.content_fingerprint()

    def _content_unchanged_since_clean(self) -> bool:
        if self._clean_fingerprint is None:
            return False
        try:
            return self._logic.content_fingerprint() == self._clean_fingerprint
        except Exception:
            # A project that cannot be serialized right now cannot be proven unchanged; the
            # save path will report the actual problem.
            logger.debug('Could not fingerprint the project; treating it as changed', exc_info=True)
            return False

    def _record_clean_state(self) -> None:
        """Remember the current content as matching the disk and clear the flag."""
        try:
            self._clean_fingerprint = self._logic.content_fingerprint()
        except Exception:
            logger.debug('Could not fingerprint the project after a clean point', exc_info=True)
            self._clean_fingerprint = None
        self._clear_dirty()

    def _set_dirty(self) -> None:
        if self._has_unsaved_changes:
            return
        self._has_unsaved_changes = True
        self.hasUnsavedChangesChanged.emit()

    def _clear_dirty(self) -> None:
        if not self._has_unsaved_changes:
            return
        self._has_unsaved_changes = False
        self.hasUnsavedChangesChanged.emit()

    @contextmanager
    def _suspended_dirty_tracking(self):
        """Run a create/load/reset without its own relays marking the project dirty.

        Those relays run through the sample, experiment and analysis parts, which emit the very
        signals dirty tracking listens to. Suppressing them during the fan-out keeps the
        fan-out from fingerprinting the project once per signal. (Deferred emissions land after
        the block and are caught by the fingerprint check instead.)

        Suspending is all this does; clearing the flag is left to the callers, because only they
        know whether the change actually reached disk.
        """
        self._dirty_suspended += 1
        try:
            yield
        finally:
            self._dirty_suspended -= 1

    def _clear_last_saved(self) -> None:
        """Drop the save stamp when the project it referred to is gone (reset or load)."""
        # A failure streak belongs to the project that was being saved.
        self._set_autosave_failing(False)
        if self._last_saved:
            self._last_saved = ''
            self._last_save_automatic = False
            self.lastSavedChanged.emit()

    def _mark_saved(self, automatic: bool = False) -> None:
        self._record_clean_state()
        self._set_autosave_failing(False)
        # Aware stamp: unambiguous if it is ever logged or shown outside the local session.
        self._last_saved = datetime.now().astimezone().isoformat(timespec='seconds')
        self._last_save_automatic = automatic
        self.lastSavedChanged.emit()
        self.projectSaved.emit(self._logic.path_json)

    def _set_autosave_failing(self, failing: bool) -> None:
        if self._autosave_failing != failing:
            self._autosave_failing = failing
            self.autosaveFailingChanged.emit()

    def _save_error_message(self, exception: Exception) -> str:
        """Turn a save failure into a sentence a user can act on, keeping the raw text as detail.

        The library raises rather than prints, so these are the failures that actually reach the
        GUI. The previously saved file is always intact.
        """
        path = self._logic.path_json
        if isinstance(exception, FileExistsError):
            # Only create() can raise this (save() overwrites): the project directory is taken.
            explanation = f'A project already exists at "{self._logic.path}".\nChoose a different name or location.'
        elif isinstance(exception, PermissionError):
            explanation = f'No permission to write "{path}".\nThe file may be read-only or open in another program.'
        elif isinstance(exception, (TypeError, ValueError)):
            # Raised while serializing, e.g. a constraint that depends on a parameter which is
            # not reachable from the models.
            explanation = f'The project could not be saved to "{path}" because it cannot be serialized.'
        elif isinstance(exception, OSError):
            explanation = f'The project could not be written to "{path}".'
        else:
            return f'Failed to save the project to "{path}".\n\n{exception}'
        return f'{explanation}\n\nDetails: {exception}'

    @Slot()
    def create(self) -> None:
        # create() writes the project file, so it is a first save and reports through the same
        # signals. It can fail on a colliding path, which the library raises instead of printing.
        error = None
        with self._suspended_dirty_tracking():
            try:
                self._logic.create()
            except Exception as ex:
                error = self._save_error_message(ex)
            if self._logic.created:
                self._is_example = False
            # Emitted either way, so that the UI reflects the real `created` state even when the
            # directories were made but the file was not written.
            self.createdChanged.emit()
            self.externalCreatedChanged.emit()
        if error is not None:
            if self._logic.created:
                # The library makes the directories before writing the file, so a failure of the
                # write alone leaves a project the UI considers created with nothing of it on
                # disk. That state has to be dirty: the Save button, Ctrl+S and the close prompt
                # are all gated on the flag, and without it the only way to retry the write is to
                # make an unrelated edit first — while closing the window discards the work
                # without asking.
                self._clean_fingerprint = None
                self._set_dirty()
            self.projectSaveError.emit(error)
        else:
            self._mark_saved()

    @Slot(str)
    def load(self, path: str) -> None:
        self._load(path, self._logic.load, is_example=False)

    @Slot(str)
    def loadExample(self, path: str) -> None:
        """Load an example as the start of a new project; see `logic.Project.load_example`.

        Nothing is created: the example is listed as not created, so Save is unavailable and
        closing does not ask, until "Create a new project" (keeping the sample and data) gives
        it a location of the user's own.
        """
        self._load(path, self._logic.load_example, is_example=True)

    def _load(self, path: str, load: Callable[[str], None], is_example: bool) -> None:
        path = IO.generalizePath(path)
        try:
            load(path)
        except FileNotFoundError:
            self.projectLoadError.emit(f'The project file "{path}" does not exist.')
            return
        except ValueError as ex:
            # easyreflectometry rejects project files whose file_format predates
            # the current schema. Show a user-facing message for that case and
            # surface any other unreadable-JSON error verbatim, rather than
            # letting it propagate uncaught.
            if 'file_format' in str(ex):
                message = (
                    'This project file uses obsolete and unsupported format.\n'
                    'Please re-create the project from its underlying data and save it again, '
                    'or open it with EasyReflectometry 1.5.'
                )
            else:
                message = str(ex)
            self.projectLoadError.emit(message)
            return
        except OSError as ex:
            self.projectLoadError.emit(f'The project file "{path}" could not be read.\n\nDetails: {ex}')
            return
        self._is_example = is_example
        self._clear_last_saved()
        # The fingerprint is taken before the fan-out: whatever the relays emit, now or on a
        # later event-loop turn, is compared against the state that was just loaded.
        self._record_clean_state()
        with self._suspended_dirty_tracking():
            self.createdChanged.emit()
            self.nameChanged.emit()
            self.descriptionChanged.emit()
            self.locationChanged.emit()
            self.externalProjectLoaded.emit()
        self._clear_dirty()
        self.sessionReplaced.emit()
        if self._logic.load_report:
            self.projectLoadWarning.emit('\n\n'.join(self._logic.load_report))

    @Slot()
    def save(self) -> None:
        if not self._logic.created:
            # Nothing has been created, so there is no project file of our own to update; saving
            # would write the in-memory defaults over whatever sits at the current path.
            self.projectSaveError.emit('No project has been created yet.\nCreate or open a project before saving.')
            return
        # The whole call is guarded: the library's unlink-free atomic save raises, and a locked
        # destination raises out of os.replace, so nothing may escape into this slot uncaught.
        try:
            self._logic.save()
        except Exception as ex:
            self.projectSaveError.emit(self._save_error_message(ex))
            return
        self._mark_saved()

    @Slot(str, result=bool)
    def autosave(self, reason: str = '') -> bool:
        """Save without being asked, if there is anything to save and it is safe to do so now.

        Called at checkpoints: leaving a page, after a successful fit, and just before an action
        that replaces a lot of content (starting a fit, switching the calculation engine,
        replacing the sample from an ORSO file). Does nothing while autosave is off, before a
        project has been created, while the project matches the disk, or while a blocker (a
        running fit) vetoes it; a vetoed checkpoint is not retried, the next one covers it.

        Unlike `save()`, the file being replaced is first kept as `backupPath`, so that one
        unwanted automatic save can be undone by hand, and failures are reported once per
        streak through `autosaveError` instead of `projectSaveError`.

        :param reason: what triggered the save, for the log.
        :return: whether the project was written.
        """
        if not self._autosave_enabled or self._dirty_suspended:
            return False
        if not self._logic.created or not self._has_unsaved_changes:
            return False
        if any(is_blocking() for is_blocking in self._autosave_blockers):
            logger.debug('Automatic save (%s) skipped: blocked', reason)
            return False
        try:
            self._logic.save(backup=True)
        except Exception as ex:
            logger.warning('Automatic save (%s) failed', reason, exc_info=True)
            if not self._autosave_failing:
                self._set_autosave_failing(True)
                self.autosaveError.emit(self._save_error_message(ex))
            return False
        logger.debug('Automatic save (%s) to %s', reason, self._logic.path_json)
        self._mark_saved(automatic=True)
        return True

    @Slot(str)
    def checkpoint(self, reason: str) -> None:
        """`autosave` for signal connections.

        A slot declared with a result must not be the target of a signal: PySide6 then writes the
        return value through a null pointer and the process crashes. QML and direct callers use
        `autosave`, which reports whether it wrote.
        """
        self.autosave(reason)

    @Slot()
    def reset(self) -> None:
        self._logic.reset()
        self._is_example = False
        self._clear_last_saved()
        self._record_clean_state()
        with self._suspended_dirty_tracking():
            self.createdChanged.emit()
            self.nameChanged.emit()
            self.descriptionChanged.emit()
            self.locationChanged.emit()
            self.externalCreatedChanged.emit()
            self.externalNameChanged.emit()
            self.externalProjectReset.emit()
        self._clear_dirty()
        self.sessionReplaced.emit()

    @Slot(str, bool)
    def sampleLoad(self, url: str, append: bool = True) -> None:
        try:
            # Text (.ort) or binary (.orb) ORSO; orsopy's load_orso reads text only.
            orso_data = load_orso_file(IO.generalizePath(url))
        except Exception as ex:
            self.projectLoadError.emit(f'Failed to load ORSO file: {ex}')
            return
        # Load the sample model
        with warnings.catch_warnings(record=True) as caught_warnings:
            warnings.simplefilter('always')
            try:
                sample = load_orso_model(orso_data)
            except Exception as ex:
                self.projectLoadError.emit(f'Failed to read the sample model from the ORSO file: {ex}')
                return
        if sample is None:
            warning_msg = 'The ORSO file does not contain a valid sample model definition. No sample was loaded.'
            for w in caught_warnings:
                warning_msg = str(w.message)
            self.sampleLoadWarning.emit(warning_msg)
            return
        try:
            if append:
                # Add the sample as a new model in the project
                self._logic.add_sample_from_orso(sample)
            else:
                # Replace all existing models with the loaded sample. Checkpoint first, so the
                # models being dropped are on disk (and, after the next automatic save, in the
                # backup).
                self.autosave('before replacing the sample from an ORSO file')
                self._logic.replace_models_from_orso(sample)
        except Exception as ex:
            # The library refuses what it cannot attach (a magnetic sample on an
            # engine without magnetism) before changing the project, so the
            # project is as it was; say why instead of raising out of a slot.
            self.projectLoadError.emit(f'Failed to add the sample from the ORSO file: {ex}')
            return
        # A usable sample can still have lost something on the way in (a
        # skipped moment, an unknown unit, an ignored relative density): the
        # importer warns, and the user must see it, not only a successful load.
        # Only the importer's UserWarnings: deprecation notices of the libraries
        # it calls are not about the file.
        messages = list(dict.fromkeys(str(w.message) for w in caught_warnings if issubclass(w.category, UserWarning)))
        if messages:
            self.sampleLoadWarning.emit('The sample was loaded with warnings:\n' + '\n'.join(messages))
        # An imported sample is project content, unlike the project loads this signal otherwise
        # announces; marked here rather than left to the relay's incidental table signals.
        self.markDirty()
        # notify listeners
        self.externalProjectLoaded.emit()
