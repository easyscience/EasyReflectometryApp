import logging
import math
import numbers
import re
from typing import Any
from typing import Dict
from typing import Tuple

import numpy as np
from asteval import Interpreter
from easyreflectometry import Project as ProjectLib
from easyreflectometry.constraints import USER_CONSTRAINT_FLAG
from easyreflectometry.constraints import constrain
from easyreflectometry.contrasts import follows
from easyreflectometry.inequality_constraints import InequalitySpec
from easyreflectometry.inequality_constraints import check_units
from easyreflectometry.inequality_constraints import evaluate_spec
from easyscience.variable import Parameter
from easyscience.variable.descriptor_number import DescriptorNumber
from PySide6.QtCore import Property
from PySide6.QtCore import QObject
from PySide6.QtCore import QTimer
from PySide6.QtCore import Signal
from PySide6.QtCore import Slot

from .logic.assemblies import Assemblies as AssembliesLogic
from .logic.calculators import Calculators as CalculatorsLogic
from .logic.helpers import PINNED_FLAG
from .logic.helpers import display_expression
from .logic.helpers import is_independent
from .logic.helpers import set_bound
from .logic.index_selection import IndexSelection
from .logic.layers import Layers as LayersLogic
from .logic.material import Material as MaterialLogic
from .logic.models import Models as ModelsLogic
from .logic.models import fix_freed_scales
from .logic.parameters import Parameters as ParametersLogic
from .logic.physics_constraints import PhysicsConstraints as PhysicsConstraintsLogic
from .logic.project import Project as ProjectLogic
from .logic.structure import flatten as flatten_structure

logger = logging.getLogger(__name__)

_ASTEVAL_CONFIG = {
    'import': False,
    'importfrom': False,
    'assert': False,
    'augassign': False,
    'delete': False,
    'if': True,
    'ifexp': True,
    'for': False,
    'formattedvalue': False,
    'functiondef': False,
    'print': False,
    'raise': False,
    'listcomp': False,
    'dictcomp': False,
    'setcomp': False,
    'try': False,
    'while': False,
    'with': False,
}

_GLOBAL_SYMBOLS: Dict[str, Any] = {
    'np': np,
    'numpy': np,
    'math': math,
    'pi': math.pi,
    'e': math.e,
}

# Key in the project's `info` under which the GUI keeps what the library does not:
# bound rows ("≥ 10"), the pre-constraint state used by Remove, and display texts.
APP_CONSTRAINTS_INFO_KEY = 'app_constraints'

# The actions of a ``Project.plan_link`` row the user may tie or skip; any other action
# ('skip', 'conflict', ...) is decided by the library and only shown.
LINKABLE_ACTIONS = ('tie', 'undecided')


class Sample(QObject):
    materialsTableChanged = Signal()
    materialsIndexChanged = Signal()

    modelsTableChanged = Signal()
    # Experiments removed together with a model: old row -> new row of each remaining one.
    # An object, not a dict: Qt would turn the int keys into strings.
    experimentsRekeyed = Signal(object)
    modelsIndexChanged = Signal()
    # The models selected (Ctrl+Click) and shown on the Sample page's charts: a view
    # setting, not project content.
    modelsSelectionChanged = Signal()

    assembliesTableChanged = Signal()
    assembliesIndexChanged = Signal()

    layersChanged = Signal()
    layersIndexChanged = Signal()

    structureChanged = Signal()
    # Per-layer magnetism (rho_m / theta_m) and calculator capability.
    magnetismChanged = Signal()
    magnetismFailed = Signal(str)
    # Emitted with (layer index, engine name) when making a layer magnetic needs
    # a different calculation engine; the UI asks before anything is changed.
    magnetismNeedsEngine = Signal(int, str)
    # Emitted when the Sample page changed the project's calculation engine, so
    # the Analysis page's selector and the plots follow.
    calculationEngineChanged = Signal()
    # Emitted with the reason when a requested engine switch is refused (e.g.
    # the sample has magnetic layers the engine cannot model). Logs are not
    # visible in the GUI, so the engine selector shows this in a dialog.
    calculationEngineRejected = Signal(str)

    qRangeChanged = Signal()
    constraintsChanged = Signal()

    externalRefreshPlot = Signal()
    externalSampleChanged = Signal()
    # Emitted synchronously, with the reason, just before an action that replaces a lot of
    # content (a calculation engine switch). PyBackend connects it to Project.autosave.
    checkpointRequested = Signal(str)

    def __init__(self, project_lib: ProjectLib, parent=None):
        super().__init__(parent)
        self._project_lib = project_lib
        self._material_logic = MaterialLogic(project_lib)
        self._models_logic = ModelsLogic(project_lib)
        # The engine is a project-wide setting; this logic derives its index
        # from the project, so the Analysis page's selector cannot disagree.
        self._calculators_logic = CalculatorsLogic(project_lib)
        self._assemblies_logic = AssembliesLogic(project_lib)
        self._layers_logic = LayersLogic(project_lib)
        self._project_logic = ProjectLogic(project_lib)
        self._parameters_logic = ParametersLogic(project_lib)

        # Every model is drawn at first; the current model is always one of the selected.
        self._model_selection = IndexSelection(list(range(len(project_lib._models or []))))
        self._cached_layers = None
        self._cached_structure = None
        # Counted changes of the constraint lists, for QML (see constraintsListRevision).
        self._constraints_list_revision = 0
        self._constraint_parameters_revision = 0
        self._constraint_states: Dict[str, dict[str, Any]] = {}
        # Child of self (not QTimer.singleShot) so a pending notification can
        # never outlive this backend or keep it - and the project - alive.
        self._constraints_notify_timer = QTimer(self)
        self._constraints_notify_timer.setSingleShot(True)
        self._constraints_notify_timer.setInterval(0)
        self._constraints_notify_timer.timeout.connect(self.constraintsChanged)
        self._physics_constraints_logic = PhysicsConstraintsLogic(project_lib)

        self.connect_logic()

    def connect_logic(self) -> None:
        self.constraintsChanged.connect(self._countConstraintsListChange)
        self.layersChanged.connect(self._countConstraintParametersChange)
        # The layer table follows the current assembly: this also refreshes it for every
        # selection change made through _refreshCurrentAssemblySelectionState.
        self.assembliesIndexChanged.connect(self.layersConnectChanges)
        # Models are also added and replaced outside this backend (a data load adding a
        # model, an imported sample): the selection keeps to the models that exist.
        self.modelsTableChanged.connect(self._pruneModelSelection)
        # Inequality rows carry a "satisfied" flag evaluated at the current
        # values, so parameter edits must refresh the constraints list too.
        # `constraintsList` is expensive (asteval of every expression, recipe
        # ownership across all assemblies), so bursts of layersChanged within one
        # event-loop turn are coalesced into a single constraintsChanged.
        self.layersChanged.connect(self._scheduleConstraintsChanged)
        # The magnetism table lists the current assembly's layers, and the
        # field controls show the current model's field.
        self.assembliesIndexChanged.connect(self.magnetismChanged)
        self.modelsIndexChanged.connect(self.magnetismChanged)

    def _scheduleConstraintsChanged(self) -> None:
        self._constraints_notify_timer.start()

    def _countConstraintsListChange(self) -> None:
        self._constraints_list_revision += 1

    def _countConstraintParametersChange(self) -> None:
        self._constraint_parameters_revision += 1

    # # #
    # Materials
    # # #
    @Property('QVariantList', notify=materialsTableChanged)
    def materials(self) -> list[dict[str, str]]:
        return self._material_logic.materials

    @Property(int, notify=materialsIndexChanged)
    def currentMaterialIndex(self) -> int:
        return self._material_logic.index

    @Property('QVariantList', notify=materialsTableChanged)
    def materialNames(self) -> list[str]:
        return self._material_logic.material_names

    @Property(str, notify=materialsIndexChanged)
    def currentMaterialName(self) -> str:
        return self._material_logic.name_at_current_index

    # Setters
    @Slot(int)
    def setCurrentMaterialIndex(self, new_value: int) -> None:
        self._material_logic.index = new_value
        self.materialsIndexChanged.emit()

    @Slot(str)
    def setCurrentMaterialName(self, new_value: str) -> None:
        if self._material_logic.set_name_at_current_index(new_value):
            self._emitMaterialRenamed()

    @Slot(int, str)
    def setMaterialNameAtIndex(self, index: int, new_value: str) -> None:
        if self._material_logic.set_name_at_index(index, new_value):
            self._emitMaterialRenamed()

    def _emitMaterialRenamed(self) -> None:
        # The layer table and the Analysis parameter names show the material's name too,
        # and both are cached: refresh them as a layer rename does.
        self.materialsTableChanged.emit()
        self._clearCacheAndEmitLayersChanged()
        self.externalSampleChanged.emit()

    @Slot(float)
    def setCurrentMaterialSld(self, new_value: float) -> None:
        if self._material_logic.set_sld_at_current_index(new_value):
            self.materialsTableChanged.emit()
            self.externalRefreshPlot.emit()
            self.externalSampleChanged.emit()

    @Slot(int, float)
    def setMaterialSldAtIndex(self, index: int, new_value: float) -> None:
        if self._material_logic.set_sld_at_index(index, new_value):
            self.materialsTableChanged.emit()
            self.externalRefreshPlot.emit()
            self.externalSampleChanged.emit()

    @Slot(float)
    def setCurrentMaterialISld(self, new_value: float) -> None:
        if self._material_logic.set_isld_at_current_index(new_value):
            self.materialsTableChanged.emit()
            self.externalRefreshPlot.emit()
            self.externalSampleChanged.emit()

    @Slot(int, float)
    def setMaterialISldAtIndex(self, index: int, new_value: float) -> None:
        if self._material_logic.set_isld_at_index(index, new_value):
            self.materialsTableChanged.emit()
            self.externalRefreshPlot.emit()
            self.externalSampleChanged.emit()

    def _emitDensityMaterialChanged(self, index: int = -1) -> None:
        """Signal fan-out for density-material edits (formula, density, the
        sld_coupled toggle, a magnetic material's moment). Beyond the usual
        material-edit trio, these change which parameters are fittable/inactive
        (rebuilds the Analysis table via the modelsTableChanged wiring in
        py_backend) and can invalidate user constraints referencing the
        material's sld/isld.

        A magnetic material's edits also change the rho_m of every layer
        coupled to it, which the Magnetism table shows: notify it as well
        (the structure view and the curves already follow the signals above).
        """
        self.materialsTableChanged.emit()
        self.externalRefreshPlot.emit()
        self.externalSampleChanged.emit()
        self.modelsTableChanged.emit()
        self._scheduleConstraintsChanged()
        if self._material_is_magnetic(index):
            self.magnetismChanged.emit()

    def _material_is_magnetic(self, index: int) -> bool:
        materials = self._project_lib._materials
        return 0 <= index < len(materials) and getattr(materials[index], 'rho_m', None) is not None

    @Slot(int, bool)
    def setMaterialSldCoupledAtIndex(self, index: int, coupled: bool) -> None:
        if coupled:
            self._drop_stale_sld_constraint_states(index)
        if self._material_logic.set_sld_coupled_at_index(index, coupled):
            self._emitDensityMaterialChanged(index)

    def _drop_stale_sld_constraint_states(self, index: int) -> None:
        """Re-coupling calls MaterialDensity._setup_sld_constraints(), which
        overwrites sld/isld's dependency directly (bypassing addConstraint/
        removeConstraint) and silently discards any user constraint on those
        parameters. Without this, `_constraint_states` keeps the stale entry
        and the constraints table keeps showing an expression that no longer
        reflects the actual (now density-derived) dependency.
        """
        materials = self._material_logic._materials
        if not (0 <= index < len(materials)):
            return
        material = materials[index]
        if getattr(material, 'sld_coupled', True):
            return  # already coupled: no user constraint to have been overwritten
        for parameter in (getattr(material, 'sld', None), getattr(material, 'isld', None)):
            if parameter is not None:
                # The density dependency replacing the user's must not be saved as theirs,
                # and a pin must not outlive it: decoupling again would leave the parameter
                # locked with no row to unlock it by.
                for flag in (USER_CONSTRAINT_FLAG, PINNED_FLAG):
                    if hasattr(parameter, flag):
                        delattr(parameter, flag)
            unique_name = getattr(parameter, 'unique_name', None)
            if unique_name and self._constraint_states.pop(unique_name, None) is not None:
                logger.warning(
                    'Dropped stale user constraint on %s: re-coupling SLD to formula/density overwrites it.',
                    unique_name,
                )

    @Slot(int, str)
    def setMaterialFormulaAtIndex(self, index: int, formula: str) -> None:
        if self._material_logic.set_formula_at_index(index, formula):
            self._emitDensityMaterialChanged(index)

    @Slot(int, str)
    def setMaterialDensityAtIndex(self, index: int, new_value: str) -> None:
        if self._material_logic.set_density_at_index(index, new_value):
            self._emitDensityMaterialChanged(index)

    # Actions
    @Slot(int)
    def removeMaterial(self, index: int) -> None:
        self._material_logic.remove_at_index(index)
        self._detach_unreachable_constraints()
        self.materialsTableChanged.emit()
        self.externalRefreshPlot.emit()
        self.externalSampleChanged.emit()

    @Slot()
    def addNewMaterial(self) -> None:
        self._material_logic.add_new()
        self.materialsTableChanged.emit()
        self.externalSampleChanged.emit()

    @Slot()
    def addNewMagneticMaterial(self) -> None:
        self._material_logic.add_new_magnetic()
        self.materialsTableChanged.emit()
        self.externalSampleChanged.emit()

    @Slot(int, str)
    def setMaterialMagneticMomentAtIndex(self, index: int, new_value: str) -> None:
        # Coupled layers follow the moment: their rho_m, arrows and curves change too.
        if self._material_logic.set_magnetic_moment_at_index(index, new_value):
            self._emitDensityMaterialChanged(index)

    @Slot()
    def duplicateSelectedMaterial(self) -> None:
        self._material_logic.duplicate_selected()
        self.materialsTableChanged.emit()
        self.externalSampleChanged.emit()

    # # #
    # Models
    # # #
    @Property('QVariantList', notify=modelsTableChanged)
    def models(self) -> list[dict[str, str]]:
        return self._models_logic.models

    @Property(int, notify=modelsIndexChanged)
    def currentModelIndex(self) -> int:
        return self._models_logic.index

    @Property('QVariantList', notify=modelsTableChanged)
    def modelsNames(self) -> list[str]:
        return self._models_logic.models_names

    @Property(str, notify=modelsIndexChanged)
    def currentModelName(self) -> str:
        return self._models_logic.name_at_current_index

    # Setters
    @Slot(int)
    def setCurrentModelIndex(self, new_value: int) -> None:
        if self._project_lib.current_model_index != new_value:
            self._project_lib.current_model_index = new_value
            self._announce_current_model()

    def _announce_current_model(self) -> None:
        """Tell the GUI that another model became the current one.

        A selection, not an edit: no externalSampleChanged, whose relay rebuilds the
        Analysis parameter table and the status bar, neither of which depends on the
        current model. Callers that also changed the content (a new model) emit it.
        """
        self.modelsIndexChanged.emit()
        # A model switch starts from the first assembly and layer of the new model
        # (the lib does the same). The layer table is cached, so the assembly/layer
        # side has to be refreshed too, or the layer editor keeps showing the
        # previous model's layers (#407).
        self._project_lib.current_assembly_index = 0
        self._project_lib.current_layer_index = 0
        self._refreshCurrentAssemblySelectionState()
        self.assembliesTableChanged.emit()
        self._keepCurrentModelSelected(reveal=True)
        self.externalRefreshPlot.emit()

    @Slot(str)
    def setCurrentModelName(self, value: str) -> None:
        if self._models_logic.set_name_at_current_index(value):
            self.modelsTableChanged.emit()
            self.modelsIndexChanged.emit()
            self._clearCacheAndEmitLayersChanged()

    @Slot(int, str)
    def setModelNameAtIndex(self, index: int, value: str) -> None:
        if self._models_logic.set_name_at_index(index, value):
            self.modelsTableChanged.emit()
            self.modelsIndexChanged.emit()
            self._clearCacheAndEmitLayersChanged()

    # Actions
    @Slot(int, result='QVariantList')
    def contrastCandidates(self, index: int) -> list[dict]:
        """What a new contrast of the model at `index` can change, one row each."""
        return self._models_logic.contrast_candidates(index)

    @Slot(int, str, 'QVariantList', bool, result='QVariant')
    def addContrast(self, reference_index: int, name: str, choices: list, tie_scale: bool) -> dict:
        """Add a contrast of the model at `reference_index` (see ``Project.add_contrast``):
        its structure is shared, the chosen materials are replaced or re-formulated.
        `choices` refer to the rows of the last :meth:`contrastCandidates` of that model.
        With `tie_scale` its scale follows the reference's; otherwise it is its own, fixed."""
        try:
            new_index = self._models_logic.add_contrast(reference_index, name, list(choices), tie_scale)
        except ValueError as error:
            return {'success': False, 'message': str(error)}
        self._project_logic._update_enablement_of_fixed_layers_for_model(new_index)
        self.modelsTableChanged.emit()
        self.materialsTableChanged.emit()
        self._emit_constraints_changed()
        self.setCurrentModelIndex(new_index)
        self.externalSampleChanged.emit()
        return {'success': True, 'message': ''}

    @Slot(str, int, result='QVariant')
    def detachParameterByAlias(self, alias: str, model_index: int) -> dict:
        """`detachParameter` for a parameter named by its table alias (a tutorial's Show me)."""
        row = next((row for row in self._parameters_logic.all_parameters() if row['alias'] == alias), None)
        if row is None:
            return {'success': False, 'message': self.tr('The parameter no longer exists.')}
        return self.detachParameter(row['unique_name'], model_index)

    @Slot(str, int, result='QVariant')
    def detachParameter(self, unique_name: str, model_index: int) -> dict:
        """Give the model at `model_index` its own copy of a parameter it shares with other
        models: the shared assembly is copied for it, every other parameter of the copy
        still tied to the shared one (``Project.detach``)."""
        parameter = self._find_parameter_object_by_unique_name(unique_name)
        if parameter is None:
            return {'success': False, 'message': self.tr('The parameter no longer exists.')}
        if not is_independent(parameter):
            return {'success': False, 'message': self.tr('Remove its constraint first.')}
        try:
            self._project_lib.detach(parameter, model_index)
        except ValueError as error:
            return {'success': False, 'message': str(error)}
        self.modelsTableChanged.emit()
        self.assembliesTableChanged.emit()
        self._emit_constraints_changed()
        self.externalSampleChanged.emit()
        self.externalRefreshPlot.emit()
        return {'success': True, 'message': ''}

    @Slot(int, result='QVariantList')
    def experimentsUsingModel(self, index: int) -> list[str]:
        """Names of the experiments bound to the model at `index`; removing it needs a decision about them."""
        return self._models_logic.experiments_using(index)

    @Slot(int, int, result='QVariantList')
    def removeModel(self, index: int, rebind_to: int) -> list[int]:
        """Remove the model at `index`. Its experiments are removed, or bound to the model at
        `rebind_to` (an index before the removal) when that is not -1. Returns the
        positions of the experiments removed with it."""
        count_before = len(self._project_lib._models)
        removal = self._models_logic.remove_at_index(index, rebind_to)
        fix_freed_scales(self._project_lib.models, removal.dependents)
        # The selection follows the models: the removed one leaves it, the later ones move up.
        # Before modelsTableChanged, whose handler prunes the selection by the new count.
        keys = {old: old - (old > index) for old in range(count_before) if old != index}
        self._model_selection.remap(keys, len(self._project_lib._models))
        # Ties to this model's parameters were freed by the library; other constraints that
        # lost one end are swept here, see _detach_unreachable_constraints.
        self._detach_unreachable_constraints()
        self._drop_constraint_states_that_no_longer_hold()
        removed = removal.experiments if rebind_to < 0 else []
        if removed:
            self.experimentsRekeyed.emit(removal.remap)
        self.modelsTableChanged.emit()
        # The models after it moved up, so the current one may have a new index
        self.modelsIndexChanged.emit()
        self._keepCurrentModelSelected(changed=True)
        self.externalRefreshPlot.emit()
        return removed

    def _drop_constraint_states_that_no_longer_hold(self) -> None:
        """Forget the rows of constraints the library removed or replaced (a tie freed with
        its model, a pin overwritten by a physics recipe or a coupling), with their pins."""
        objects = {entry.get('unique_name'): entry['object'] for entry in self._parameters_logic.all_parameters()}
        stale = [
            unique_name
            for unique_name, state in self._constraint_states.items()
            if unique_name not in objects or not self._constraint_state_holds(objects[unique_name], state)
        ]
        for unique_name in stale:
            self._forget_constraint_state(unique_name, objects.get(unique_name))
        if stale:
            self._scheduleConstraintsChanged()

    @Slot()
    def addNewModel(self) -> None:
        self._models_logic.add_new()
        self._project_logic._update_enablement_of_fixed_layers_for_model(self._models_logic.index)
        self.modelsTableChanged.emit()
        self.materialsTableChanged.emit()
        self._announce_current_model()  # the new model is the current one
        self.externalSampleChanged.emit()

    @Slot()
    def duplicateSelectedModel(self) -> None:
        self._models_logic.duplicate_selected_model()
        self._project_logic._update_enablement_of_fixed_layers_for_model(self._models_logic.index)
        self.modelsTableChanged.emit()
        self._announce_current_model()  # the copy is the current one
        self.externalSampleChanged.emit()

    @Slot()
    def moveSelectedModelUp(self) -> None:
        self._moveCurrentModel(-1)

    @Slot()
    def moveSelectedModelDown(self) -> None:
        self._moveCurrentModel(+1)

    def _moveCurrentModel(self, step: int) -> None:
        old_index = self._models_logic.index
        if step < 0:
            self._models_logic.move_selected_up()
        else:
            self._models_logic.move_selected_down()
        new_index = self._models_logic.index
        if new_index != old_index:
            # The two models swapped places; the selection swaps with them.
            count = len(self._project_lib._models)
            keys = {i: i for i in range(count)}
            keys[old_index], keys[new_index] = new_index, old_index
            self._model_selection.remap(keys, count)
            self.modelsSelectionChanged.emit()
        self.modelsTableChanged.emit()
        self.modelsIndexChanged.emit()

    # # #
    # Model selection (which models the Sample page's charts draw)
    # # #
    @Property('QVariantList', notify=modelsSelectionChanged)
    def selectedModelIndices(self) -> list[int]:
        """The selected models, in the order they were selected."""
        return self._model_selection.indices

    @Property('QVariantList', notify=modelsSelectionChanged)
    def modelsShown(self) -> list[bool]:
        """Per model, whether the charts draw it when several models are selected."""
        return [self._model_selection.is_shown(index) for index in range(len(self._project_lib._models))]

    @Property('QVariantList', notify=modelsSelectionChanged)
    def drawnModelIndices(self) -> list[int]:
        """The models the Sample page's charts draw: the selected ones that are not hidden."""
        return self._model_selection.drawn_indices

    @Slot(int)
    def selectModel(self, index: int) -> None:
        """Select only the model at `index` (a click) and make it the current one."""
        if not 0 <= index < len(self._project_lib._models):
            return
        changed = self._model_selection.set_indices([index], len(self._project_lib._models))
        self.setCurrentModelIndex(index)
        if changed:
            self.modelsSelectionChanged.emit()

    @Slot(int)
    def toggleModelSelected(self, index: int) -> None:
        """Add the model at `index` to the selection or take it out (Ctrl+Click).

        Adding leaves the current model as it is, so it costs no model switch. The last
        selected model stays selected; taking out the current one makes the first of the
        others current.
        """
        count = len(self._project_lib._models)
        if not 0 <= index < count:
            return
        selected = self._model_selection.indices
        if index not in selected:
            self._model_selection.set_indices(selected + [index], count)
            self.modelsSelectionChanged.emit()
            return
        if len(selected) == 1:
            return
        selected.remove(index)
        self._model_selection.set_indices(selected, count)
        self.modelsSelectionChanged.emit()
        if index == self._models_logic.index:
            self.setCurrentModelIndex(selected[0])

    @Slot()
    def selectAllModels(self) -> None:
        if self._model_selection.select_all(len(self._project_lib._models)):
            self.modelsSelectionChanged.emit()

    @Slot(int, bool)
    def setModelShown(self, index: int, shown: bool) -> None:
        """Show or hide a selected model on the charts, keeping it selected."""
        if not 0 <= index < len(self._project_lib._models):
            return
        if self._model_selection.set_shown(index, shown):
            self.modelsSelectionChanged.emit()

    def _pruneModelSelection(self) -> None:
        changed = self._model_selection.prune(len(self._project_lib._models))
        self._keepCurrentModelSelected(changed=changed)

    def reset_model_selection(self) -> None:
        """Select and show every model: the view of a newly loaded or reset project."""
        self._model_selection.reset(len(self._project_lib._models))
        self._keepCurrentModelSelected(changed=True)

    def _keepCurrentModelSelected(self, changed: bool = False, reveal: bool = False) -> None:
        """Add the current model to the selection when it is not in it (it became current
        elsewhere: a new model, a contrast, an experiment picked on the Analysis page), and
        announce the selection when it, or the caller's change to it, changed.

        With `reveal` (the model has just become current) a hidden current model is shown
        again: the model being edited is drawn. Hiding it afterwards with its Show box stays
        possible.
        """
        count = len(self._project_lib._models)
        current = self._models_logic.index
        if 0 <= current < count:
            selected = self._model_selection.indices
            if current not in selected:
                self._model_selection.set_indices(selected + [current], count)
                changed = True
            if reveal and self._model_selection.set_shown(current, True):
                changed = True
        if changed:
            self.modelsSelectionChanged.emit()

    # # #
    # Assemblies
    # # #
    @Property('QVariantList', notify=assembliesTableChanged)
    def assemblies(self) -> list[dict[str, str | list[str]]]:
        return self._assemblies_logic.assemblies

    @Property(int, notify=assembliesIndexChanged)
    def currentAssemblyIndex(self) -> int:
        return self._assemblies_logic.index

    @Property('QVariantList', notify=assembliesTableChanged)
    def assembliesNames(self) -> list[str]:
        return self._assemblies_logic.assemblies_names

    @Property(str, notify=assembliesTableChanged)
    def currentAssemblyName(self) -> str:
        return self._assemblies_logic.name_at_current_index

    @Property(str, notify=assembliesIndexChanged)
    def currentAssemblyType(self) -> str:
        return self._assemblies_logic.type_at_current_index

    def _refreshCurrentAssemblySelectionState(self) -> None:
        sample = self._project_lib._models[self._project_lib.current_model_index].sample
        assembly_count = len(sample)

        if assembly_count == 0:
            self._project_lib.current_assembly_index = 0
            self._project_lib.current_layer_index = 0
        else:
            self._project_lib.current_assembly_index = max(
                0,
                min(self._project_lib.current_assembly_index, assembly_count - 1),
            )
            layer_count = len(sample[self._project_lib.current_assembly_index].layers)
            self._project_lib.current_layer_index = max(
                0,
                min(self._project_lib.current_layer_index, max(layer_count - 1, 0)),
            )

        # Its first receiver, layersConnectChanges, drops the layer cache and emits
        # layersChanged before any other handler runs: emitting that here as well made
        # every bound layer and constraint list rebuild twice.
        self.assembliesIndexChanged.emit()
        self.layersIndexChanged.emit()

    # Setters
    @Slot(int)
    def setCurrentAssemblyIndex(self, new_value: int) -> None:
        self._project_lib.current_assembly_index = new_value
        self._refreshCurrentAssemblySelectionState()
        self.assembliesTableChanged.emit()

    @Slot(str)
    def setCurrentAssemblyName(self, new_value: str) -> None:
        if self._assemblies_logic.set_name_at_current_index(new_value):
            self.assembliesTableChanged.emit()
            self.materialsTableChanged.emit()
            self.externalSampleChanged.emit()

    @Slot(int, str)
    def setAssemblyNameAtIndex(self, index: int, new_value: str) -> None:
        if self._assemblies_logic.set_name_at_index(index, new_value):
            self.assembliesTableChanged.emit()
            self.materialsTableChanged.emit()
            self.externalSampleChanged.emit()

    @Slot(str)
    def setCurrentAssemblyType(self, new_value: str) -> None:
        if self._assemblies_logic.set_type_at_current_index(new_value):
            self._refreshCurrentAssemblySelectionState()
            self.assembliesTableChanged.emit()
            self.externalRefreshPlot.emit()
            self.externalSampleChanged.emit()

    @Slot(int, str)
    def setAssemblyTypeAtIndex(self, index: int, new_value: str) -> None:
        if self._assemblies_logic.set_type_at_index(index, new_value):
            self._refreshCurrentAssemblySelectionState()
            self.assembliesTableChanged.emit()
            self.externalRefreshPlot.emit()
            self.externalSampleChanged.emit()

    # Assembly specific
    @Property(int, notify=assembliesTableChanged)
    def currentAssemblyRepeatedLayerRepetitions(self) -> int:
        return self._assemblies_logic.repetitions_at_current_index

    @Slot(int)
    def setCurrentAssemblyRepeatedLayerRepetitions(self, new_value: int) -> None:
        try:
            changed = self._assemblies_logic.set_repeated_layer_repetitions(new_value)
        except NotImplementedError as exception:
            # Reported in the Magnetism group; the field goes back to the stored count.
            logger.warning('Cannot change the repetitions: %s', exception)
            self.magnetismFailed.emit(str(exception))
            self.assembliesTableChanged.emit()
            return
        if changed:
            self.assembliesTableChanged.emit()
            self.externalRefreshPlot.emit()

    @Slot(bool)
    def setCurrentAssemblyConstrainAPM(self, new_value: bool) -> None:
        if self._assemblies_logic.set_constrain_apm(new_value):
            self.assembliesTableChanged.emit()
            self.externalRefreshPlot.emit()
            self.externalSampleChanged.emit()

    @Slot(bool)
    def setCurrentAssemblyConformalRoughness(self, new_value: bool) -> None:
        if self._assemblies_logic.set_conformal_roughness(new_value):
            self.assembliesTableChanged.emit()
            self.externalRefreshPlot.emit()
            self.externalSampleChanged.emit()

    # Actions
    @Slot(int)
    def removeAssembly(self, index: int) -> None:
        self._assemblies_logic.remove_at_index(index)
        self._refreshCurrentAssemblySelectionState()
        self._project_logic._update_enablement_of_fixed_layers_for_model(self._models_logic.index)
        self._detach_unreachable_constraints()
        self.assembliesTableChanged.emit()
        self.externalRefreshPlot.emit()
        self.externalSampleChanged.emit()

    @Slot()
    def addNewAssembly(self) -> None:
        if self._assemblies_logic.add_new():
            self.materialsTableChanged.emit()
        self._refreshCurrentAssemblySelectionState()
        self._project_logic._update_enablement_of_fixed_layers_for_model(self._models_logic.index)
        self.assembliesTableChanged.emit()
        self.externalRefreshPlot.emit()
        self.externalSampleChanged.emit()

    @Slot()
    def duplicateSelectedAssembly(self) -> None:
        self._assemblies_logic.duplicate_selected()
        self._refreshCurrentAssemblySelectionState()
        self._project_logic._update_enablement_of_fixed_layers_for_model(self._models_logic.index)
        self.assembliesTableChanged.emit()
        self.externalRefreshPlot.emit()
        self.externalSampleChanged.emit()

    @Slot()
    def moveSelectedAssemblyUp(self) -> None:
        self._assemblies_logic.move_selected_up()
        self._refreshCurrentAssemblySelectionState()
        self._project_logic._update_enablement_of_fixed_layers_for_model(self._models_logic.index)
        self.assembliesTableChanged.emit()
        self.externalRefreshPlot.emit()

    @Slot()
    def moveSelectedAssemblyDown(self) -> None:
        self._assemblies_logic.move_selected_down()
        self._refreshCurrentAssemblySelectionState()
        self._project_logic._update_enablement_of_fixed_layers_for_model(self._models_logic.index)
        self.assembliesTableChanged.emit()
        self.externalRefreshPlot.emit()

    # # #
    # Layers
    # # #
    def layersConnectChanges(self) -> None:
        self._clearCacheAndEmitLayersChanged()

    @Property('QVariantList', notify=layersChanged)
    def layers(self) -> list[dict[str, str | bool]]:
        if self._cached_layers is None:
            self._cached_layers = self._layers_logic.layers
        return self._cached_layers

    @Property(int, notify=layersIndexChanged)
    def currentLayerIndex(self) -> int:
        return self._layers_logic.index

    @Property('QVariantList', notify=layersChanged)
    def layersNames(self) -> list[str]:
        return self._layers_logic.layers_names

    @Property(str, notify=layersChanged)
    def currentLayerName(self) -> str:
        return self._layers_logic.name_at_current_index

    # Setters
    @Slot(int)
    def setCurrentLayerIndex(self, new_value: int) -> None:
        self._project_lib.current_layer_index = new_value
        self.layersIndexChanged.emit()

    # A rename is project content and shows up in the Analysis parameter names, so it emits
    # externalSampleChanged like the assembly rename does; layersChanged alone would only reach
    # dirty tracking through the deferred constraintsChanged relay, by accident.
    @Slot(str)
    def setCurrentLayerName(self, new_value: str) -> None:
        if self._layers_logic.set_name_at_current_index(new_value):
            self._clearCacheAndEmitLayersChanged()
            self.externalSampleChanged.emit()

    @Slot(int, str)
    def setLayerNameAtIndex(self, index: int, new_value: str) -> None:
        if self._layers_logic.set_name_at_index(index, new_value):
            self._clearCacheAndEmitLayersChanged()
            self.externalSampleChanged.emit()

    @Slot(int)
    def setCurrentLayerMaterial(self, new_value: int) -> None:
        if self._layers_logic.set_material_at_current_index(new_value):
            # The previous material may now be used by no model (see _detach_unreachable_constraints).
            self._detach_unreachable_constraints()
            self._clearCacheAndEmitLayersChanged()
            self.externalRefreshPlot.emit()
            self.externalSampleChanged.emit()

    @Slot(int, int)
    def setLayerMaterialAtIndex(self, index: int, new_value: int) -> None:
        if self._layers_logic.set_material_at_index(index, new_value):
            self._detach_unreachable_constraints()
            self._clearCacheAndEmitLayersChanged()
            self.externalRefreshPlot.emit()
            self.externalSampleChanged.emit()

    @Slot(int)
    def setCurrentLayerSolvent(self, new_value: int) -> None:
        if self._layers_logic.set_solvent_at_current_index(new_value):
            self._clearCacheAndEmitLayersChanged()
            self.externalRefreshPlot.emit()
            self.externalSampleChanged.emit()

    @Slot(int, int)
    def setLayerSolventAtIndex(self, index: int, new_value: int) -> None:
        if self._layers_logic.set_solvent_at_index(index, new_value):
            self._clearCacheAndEmitLayersChanged()
            self.externalRefreshPlot.emit()
            self.externalSampleChanged.emit()

    @Slot(float)
    def setCurrentLayerThickness(self, new_value: float) -> None:
        if self._layers_logic.set_thickness_at_current_index(new_value):
            self._clearCacheAndEmitLayersChanged()
            self.externalRefreshPlot.emit()
            self.externalSampleChanged.emit()

    @Slot(int, float)
    def setLayerThicknessAtIndex(self, index: int, new_value: float) -> None:
        if self._layers_logic.set_thickness_at_index(index, new_value):
            self._clearCacheAndEmitLayersChanged()
            self.externalRefreshPlot.emit()
            self.externalSampleChanged.emit()

    @Slot(float)
    def setCurrentLayerRoughness(self, new_value: float) -> None:
        if self._layers_logic.set_roughness_at_current_index(new_value):
            self._clearCacheAndEmitLayersChanged()
            self.externalRefreshPlot.emit()
            self.externalSampleChanged.emit()

    @Slot(int, float)
    def setLayerRoughnessAtIndex(self, index: int, new_value: float) -> None:
        if self._layers_logic.set_roughness_at_index(index, new_value):
            self._clearCacheAndEmitLayersChanged()
            self.externalRefreshPlot.emit()
            self.externalSampleChanged.emit()

    @Slot(str)
    def setCurrentLayerFormula(self, new_value: str) -> None:
        if self._layers_logic.set_formula(new_value):
            self._clearCacheAndEmitLayersChanged()
            self.externalRefreshPlot.emit()
            self.externalSampleChanged.emit()

    @Slot(int, str)
    def setLayerFormulaAtIndex(self, index: int, new_value: str) -> None:
        if self._layers_logic.set_formula_at_index(index, new_value):
            self._clearCacheAndEmitLayersChanged()
            self.externalRefreshPlot.emit()
            self.externalSampleChanged.emit()

    @Slot(float)
    def setCurrentLayerAPM(self, new_value: float) -> None:
        if self._layers_logic.set_apm_at_current_index(new_value):
            self._clearCacheAndEmitLayersChanged()
            self.externalRefreshPlot.emit()
            self.externalSampleChanged.emit()

    @Slot(int, float)
    def setLayerAPMAtIndex(self, index: int, new_value: float) -> None:
        if self._layers_logic.set_apm_at_index(index, new_value):
            self._clearCacheAndEmitLayersChanged()
            self.externalRefreshPlot.emit()
            self.externalSampleChanged.emit()

    @Slot(float)
    def setCurrentLayerSolvation(self, new_value: float) -> None:
        if self._layers_logic.set_solvation_at_current_index(new_value):
            self._clearCacheAndEmitLayersChanged()
            self.externalRefreshPlot.emit()
            self.externalSampleChanged.emit()

    @Slot(int, float)
    def setLayerSolvationAtIndex(self, index: int, new_value: float) -> None:
        if self._layers_logic.set_solvation_at_index(index, new_value):
            self._clearCacheAndEmitLayersChanged()
            self.externalRefreshPlot.emit()
            self.externalSampleChanged.emit()

    # Actions
    @Slot(int)
    def removeLayer(self, index: int) -> None:
        self._layers_logic.remove_at_index(index)
        self._project_logic._update_enablement_of_fixed_layers_for_model(self._models_logic.index)
        self._detach_unreachable_constraints()
        self._clearCacheAndEmitLayersChanged()
        self.externalRefreshPlot.emit()
        self.externalSampleChanged.emit()

    @Slot()
    def addNewLayer(self) -> None:
        if self._layers_logic.add_new():
            self.materialsTableChanged.emit()
        self._project_logic._update_enablement_of_fixed_layers_for_model(self._models_logic.index)
        self._clearCacheAndEmitLayersChanged()
        self.externalRefreshPlot.emit()
        self.externalSampleChanged.emit()

    @Slot()
    def duplicateSelectedLayer(self) -> None:
        self._layers_logic.duplicate_selected()
        self._project_logic._update_enablement_of_fixed_layers_for_model(self._models_logic.index)
        self._clearCacheAndEmitLayersChanged()
        self.externalRefreshPlot.emit()
        self.externalSampleChanged.emit()

    @Slot()
    def moveSelectedLayerUp(self) -> None:
        self._layers_logic.move_selected_up()
        self._project_logic._update_enablement_of_fixed_layers_for_model(self._models_logic.index)
        self._clearCacheAndEmitLayersChanged()
        self.externalRefreshPlot.emit()

    @Slot()
    def moveSelectedLayerDown(self) -> None:
        self._layers_logic.move_selected_down()
        self._project_logic._update_enablement_of_fixed_layers_for_model(self._models_logic.index)
        self._clearCacheAndEmitLayersChanged()
        self.externalRefreshPlot.emit()

    def _clearCacheAndEmitLayersChanged(self):
        self._cached_layers = None
        self.layersChanged.emit()
        # The magnetism table lists the same layers, so it goes stale whenever
        # a layer is added, removed, reordered or renamed.
        self.magnetismChanged.emit()

    # # #
    # Calculation engine (shared project setting, shown here because magnetism
    # depends on it)
    # # #
    @Property('QVariantList', notify=calculationEngineChanged)
    def calculationEngines(self) -> list[str]:
        """Available calculation engines."""
        return self._calculators_logic.available()

    @Property(int, notify=calculationEngineChanged)
    def calculationEngineIndex(self) -> int:
        """The project's active calculation engine."""
        return self._calculators_logic.current_index()

    @Property('QVariantList', notify=calculationEngineChanged)
    def calculationEnginesSupportingMagnetism(self) -> list[str]:
        """Engines that can model magnetic layers."""
        return self._calculators_logic.supporting_magnetism()

    @Slot(int)
    def setCalculationEngineIndex(self, new_value: int) -> None:
        """Switch the project's calculation engine from the Sample page."""
        if new_value != self._calculators_logic.current_index():
            self.checkpointRequested.emit('before switching the calculation engine')
        try:
            changed = self._calculators_logic.set_current_index(new_value)
        except NotImplementedError as exception:
            logger.warning('Cannot change the calculation engine: %s', exception)
            self.calculationEngineRejected.emit(str(exception))
            self.calculationEngineChanged.emit()
            return
        if changed:
            self.calculationEngineChanged.emit()
            self.magnetismChanged.emit()

    # # #
    # Layer magnetism
    # # #
    @Property(bool, notify=magnetismChanged)
    def magnetismSupported(self) -> bool:
        """Whether the active calculator can model magnetic layers (refl1d only)."""
        return self._layers_logic.magnetism_supported

    @Property('QVariantList', notify=magnetismChanged)
    def layersMagnetism(self) -> list[dict[str, str | bool]]:
        """Per-layer magnetism of the current assembly, one row per layer."""
        return self._layers_logic.magnetism

    @Slot(int, bool)
    def setLayerMagneticAtIndex(self, index: int, new_value: bool) -> None:
        """Attach or remove magnetism on one layer.

        Magnetism is only modelled by some calculation engines. Rather than
        refusing and pointing at another page, ask the UI to confirm the switch
        (`magnetismNeedsEngine`); nothing is changed until it comes back through
        `enableMagnetismWithEngineAtIndex`. A calculator that cannot model
        magnetism still reports the reason instead of raising out of a
        QML-invoked slot (which would abort the process).
        """
        if new_value and not self._layers_logic.magnetism_supported:
            engines = self._calculators_logic.supporting_magnetism()
            if engines:
                self.magnetismNeedsEngine.emit(index, engines[0])
                return
        try:
            changed = self._layers_logic.set_magnetic_at_index(index, new_value)
        except NotImplementedError as exception:
            logger.warning('Cannot change layer magnetism: %s', exception)
            self.magnetismFailed.emit(str(exception))
            return
        if changed:
            self._emitMagnetismChanged()

    @Slot(int, str)
    def enableMagnetismWithEngineAtIndex(self, index: int, engine: str) -> None:
        """Switch the calculation engine, then make the layer magnetic.

        The confirmed half of `magnetismNeedsEngine`: the user has been told
        that the engine changes, so both steps happen as one action. If
        attaching magnetism fails after the engine switch, the switch is
        rolled back rather than left half-applied (engine changed, layer
        still non-magnetic, with no indication to the user).
        """
        engine_index = self._calculators_logic.index_of(engine)
        if engine_index < 0:
            self.magnetismFailed.emit(f'The {engine} calculation engine is not available.')
            return
        if engine_index != self._calculators_logic.current_index():
            self.checkpointRequested.emit('before switching the calculation engine')
        previous_calculator = self._project_lib.calculator
        engine_switched = False
        try:
            engine_switched = self._calculators_logic.set_current_index(engine_index)
            changed = self._layers_logic.set_magnetic_at_index(index, True)
        except NotImplementedError as exception:
            if engine_switched:
                self._project_lib.calculator = previous_calculator
            logger.warning('Cannot enable magnetism: %s', exception)
            self.magnetismFailed.emit(str(exception))
            return
        if engine_switched:
            self.calculationEngineChanged.emit()
        if changed:
            self._emitMagnetismChanged()

    @Slot(int, float)
    def setLayerRhoMAtIndex(self, index: int, new_value: float) -> None:
        if self._layers_logic.set_rho_m_at_index(index, new_value):
            self._emitMagnetismChanged()

    @Slot(int, float)
    def setLayerThetaMAtIndex(self, index: int, new_value: float) -> None:
        if self._layers_logic.set_theta_m_at_index(index, new_value):
            self._emitMagnetismChanged()

    @Slot(int, bool)
    def setLayerRhoMCoupledAtIndex(self, index: int, coupled: bool) -> None:
        if self._layers_logic.set_rho_m_coupled_at_index(index, coupled):
            # Coupling makes rho_m follow the material, replacing a pin on it.
            self._drop_constraint_states_that_no_longer_hold()
            self._emitMagnetismChanged()

    @Property('QVariantMap', notify=magnetismChanged)
    def magneticField(self) -> dict:
        """The current model's guide field angle and applied field, and where H points."""
        return self._layers_logic.field

    @Slot(str)
    def setGuideFieldAngle(self, new_value: str) -> None:
        if self._layers_logic.set_field('guide_field_angle', new_value):
            self._emitMagnetismChanged()

    @Slot(str)
    def setAppliedField(self, new_value: str) -> None:
        if self._layers_logic.set_field('applied_field', new_value):
            self._emitMagnetismChanged()

    def _emitMagnetismChanged(self) -> None:
        """Magnetism edits change the model, its parameters and every curve."""
        self._clearCacheAndEmitLayersChanged()
        # The structure boxes carry the moment direction, so a theta_m or rho_m
        # edit changes them without changing their number: without dropping the
        # cache the Structure arrows keep pointing the old way until an
        # unrelated layer edit happens to rebuild it. `externalRefreshPlot` is
        # no substitute - it refreshes the charts, not the structure model.
        self._clearStructureCacheAndEmit()
        self.externalRefreshPlot.emit()
        self.externalSampleChanged.emit()

    # # #
    # Structure view (flattened whole-stack representation)
    # # #
    @Property('QVariantList', notify=structureChanged)
    def structure(self) -> list[dict]:
        return self._structure_parts()[0]

    @Property('QVariantList', notify=structureChanged)
    def structureLegend(self) -> list[dict]:
        return self._structure_parts()[1]

    @Property(float, notify=structureChanged)
    def structureTotalThickness(self) -> float:
        return self._structure_parts()[2]

    def _structure_parts(self) -> tuple[list[dict], list[dict], float]:
        if self._cached_structure is None:
            self._cached_structure = flatten_structure(self._project_lib)
        return self._cached_structure

    def _clearStructureCacheAndEmit(self):
        self._cached_structure = None
        self.structureChanged.emit()

    # # #
    # Constraints
    # # #
    def _build_constraint_context(self) -> Tuple[list[dict[str, Any]], Dict[str, DescriptorNumber], Dict[str, str]]:
        context = self._parameters_logic.constraint_context()
        alias_lookup: Dict[str, DescriptorNumber] = {}
        display_lookup: Dict[str, str] = {}
        for entry in context:
            alias = entry['alias']
            if alias:  # Only add non-empty aliases
                alias_lookup[alias] = entry['object']
                display_lookup[alias] = entry['display_name']
        return context, alias_lookup, display_lookup

    def _extract_dependency_map(
        self,
        expression: str,
        alias_lookup: Dict[str, DescriptorNumber],
    ) -> Dict[str, DescriptorNumber]:
        used_aliases: Dict[str, DescriptorNumber] = {}
        for alias, parameter in alias_lookup.items():
            if not alias:
                continue
            pattern = rf'\b{re.escape(alias)}\b'
            if re.search(pattern, expression):
                used_aliases[alias] = parameter
        return used_aliases

    @staticmethod
    def _make_interpreter(aliases: Dict[str, DescriptorNumber], numeric: bool = False) -> Interpreter:
        """A sandboxed interpreter with the globals and parameter aliases in scope.

        With `numeric`, aliases resolve to plain float values instead of the
        unit-carrying parameter objects.
        """
        interpreter = Interpreter(config=_ASTEVAL_CONFIG)
        for name, value in _GLOBAL_SYMBOLS.items():
            interpreter.symtable[name] = value
            interpreter.readonly_symbols.add(name)
        for alias, dependency in aliases.items():
            interpreter.symtable[alias] = float(dependency.value) if numeric else dependency
            interpreter.readonly_symbols.add(alias)
        return interpreter

    def _evaluate_constraint_expression(
        self,
        expression: str,
        dependency_map: Dict[str, DescriptorNumber],
        all_aliases: Dict[str, DescriptorNumber] | None = None,
    ) -> DescriptorNumber | numbers.Number:
        """Evaluate constraint expression with all available parameter aliases in scope."""
        # Add ALL parameter aliases to the symbol table (not just dependencies)
        # This allows validation to work even if we haven't detected the parameter yet
        aliases_to_add = all_aliases if all_aliases is not None else dependency_map
        interpreter = self._make_interpreter(aliases_to_add)

        try:
            result = interpreter.eval(expression, raise_errors=True)
        except Exception as e:
            # Provide helpful error message showing available aliases
            if 'not defined' in str(e):
                aliases = sorted(aliases_to_add.keys())
                available = ', '.join(aliases[:10])  # Show first 10
                if len(aliases) > 10:
                    available += ', ...'
                raise NameError(f'{str(e)}\nAvailable aliases: {available}') from None
            raise
        return result

    def _evaluate_constraint_expression_numeric(
        self,
        expression: str,
        all_aliases: Dict[str, DescriptorNumber],
    ) -> numbers.Number:
        """Evaluate a constraint expression over plain parameter *values*.

        Fallback for inequality expressions mixing literals with parameters
        ('90 - t_b'), which the unit-carrying evaluation cannot represent.
        """
        interpreter = self._make_interpreter(all_aliases, numeric=True)
        result = interpreter.eval(expression, raise_errors=True)
        if not isinstance(result, numbers.Number):
            raise TypeError('Expression must evaluate to a numeric value.')
        return result

    @staticmethod
    def _to_float(value: DescriptorNumber | numbers.Number) -> float:
        if isinstance(value, DescriptorNumber):
            return float(value.value)
        if isinstance(value, numbers.Number):
            return float(value)
        raise TypeError('Expression must evaluate to a numeric value.')

    @staticmethod
    def _sanitize_relation(operator: str) -> str:
        mapping = {
            '=': '=',
            '==': '=',
            '≡': '=',
            '>': '>',
            '≥': '>',
            '&gt': '>',
            '<': '<',
            '≤': '<',
            '&lt': '<',
        }
        return mapping.get(operator, '=')

    @staticmethod
    def _format_numeric(value: float) -> str:
        return f'{value:.6g}'

    def _constrainable_parameter_entries(self) -> list[dict]:
        """The parameters a new constraint can make dependent: independent and enabled.

        ``constrainableParameterNames`` lists their names, so an index into the
        QML dropdown is an index into this list.
        """
        entries = []
        for parameter in self._parameters_logic.parameters:
            if not parameter['independent']:
                continue
            if hasattr(parameter['object'], 'enabled') and not parameter['object'].enabled:
                continue
            entries.append(parameter)
        return entries

    def _prepare_constraint_instruction(
        self,
        dependent_index: int,
        relation_operator: str,
        expression: str,
    ) -> dict[str, Any]:
        """The instruction for constraining parameter `dependent_index` to ``<relation> <expression>``.

        One of four kinds, by relation and by whether the expression references parameters:

        ========  ==========================  ======================================
        relation  references parameters       instruction
        ========  ==========================  ======================================
        ``=``     yes                         ``dynamic``: the parameter follows it
        ``=``     no                          ``static``: the parameter is pinned
        ``>/<``   yes                         an inequality (a fit penalty)
        ``>/<``   no                          ``lower_bound`` / ``upper_bound``
        ========  ==========================  ======================================

        :raises: ``ValueError``, ``NameError``, ``SyntaxError``, ``TypeError`` or
            ``RuntimeError``, with a message for the user, when it cannot be applied.
        """
        independent_entries = self._constrainable_parameter_entries()
        if not 0 <= dependent_index < len(independent_entries):
            raise ValueError('Select a dependent parameter before defining a constraint.')
        dependent_entry = independent_entries[dependent_index]

        relation = self._sanitize_relation(relation_operator)
        expression_text = expression.strip()
        if not expression_text:
            raise ValueError('Expression cannot be empty.')

        _context, alias_lookup, display_lookup = self._build_constraint_context()
        dependency_map = self._extract_dependency_map(expression_text, alias_lookup)
        evaluation_result = self._evaluate_for_instruction(expression_text, relation, dependency_map, alias_lookup)
        pretty_expression = display_expression(expression_text, display_lookup)

        if relation == '=' and dependency_map:
            return self._dynamic_instruction(
                dependent_entry['object'], evaluation_result, expression_text, dependency_map, pretty_expression
            )
        if relation == '=':
            return self._static_instruction(dependent_entry['object'], evaluation_result)
        if dependency_map:
            # Cross-parameter inequality: a fit penalty (BUMPS engines only),
            # not a bound on the parameter itself.
            return self._prepare_inequality_instruction(
                dependent_entry=dependent_entry,
                relation=relation,
                expression_text=expression_text,
                dependency_map=dependency_map,
                pretty_expression=pretty_expression,
            )
        mode = 'lower_bound' if relation == '>' else 'upper_bound'
        return self._value_instruction(mode, self._to_float(evaluation_result), relation)

    def _evaluate_for_instruction(
        self,
        expression_text: str,
        relation: str,
        dependency_map: Dict[str, Any],
        alias_lookup: Dict[str, DescriptorNumber],
    ) -> DescriptorNumber | numbers.Number:
        """The value of `expression_text`, raising errors whose message is fit to show the user."""
        try:
            # Pass all available aliases so validation can check any parameter reference
            return self._evaluate_constraint_expression(expression_text, dependency_map, all_aliases=alias_lookup)
        except NameError as error:
            raise NameError(str(error).split('\n')[-1]) from None
        except SyntaxError as error:
            raise SyntaxError(str(error).split('\n')[-1]) from None
        except Exception as error:
            # Inequality expressions may mix numeric literals with parameters
            # ('90 - t_b'), which the unit-carrying arithmetic rejects. They are
            # evaluated numerically during the fit anyway (literals read in the
            # unit of the dependent parameter), so always retry any inequality
            # that references parameters with plain values — the numeric path is
            # strictly more permissive and `check_units` still verifies the
            # resulting spec. Equality constraints go through
            # `make_dependent_on`, which needs the unit-carrying form — no
            # fallback there.
            if relation == '=' or not dependency_map:
                raise RuntimeError(str(error)) from None
            try:
                return self._evaluate_constraint_expression_numeric(expression_text, all_aliases=alias_lookup)
            except Exception:
                # Report the original, unit-aware error: it names the actual
                # conflict instead of the fallback's symptom.
                raise RuntimeError(str(error)) from None

    def _dynamic_instruction(
        self,
        dependent: Any,
        evaluation_result: Any,
        expression_text: str,
        dependency_map: Dict[str, Any],
        pretty_expression: str,
    ) -> dict[str, Any]:
        """``= <expression over parameters>``: the dependent follows the expression."""
        if not isinstance(evaluation_result, DescriptorNumber):
            raise TypeError('Expressions referencing parameters must evaluate to a parameter quantity.')
        # The dependent would take the expression's unit (e.g. a thickness in 1/Å^2),
        # which breaks every calculation using it and the project's next load.
        dependent_unit = str(dependent.unit)
        result_unit = str(evaluation_result.unit)
        if result_unit != dependent_unit:
            raise ValueError(
                f"Incompatible units: the parameter is in '{dependent_unit}', the expression in '{result_unit}'."
            )
        return {
            'mode': 'dynamic',
            'expression': expression_text,
            'dependency_map': dependency_map,
            'pretty_expression': pretty_expression,
            'relation': '=',
        }

    def _static_instruction(self, dependent: Any, evaluation_result: Any) -> dict[str, Any]:
        """``= <number>``: the dependent is pinned to the value, which must be within its bounds."""
        numeric_value = self._to_float(evaluation_result)
        # The value setter clamps to the bounds: "= 100" on a parameter with max 50 would
        # report success and pin the parameter at 50, with a row that does not describe it.
        lower = getattr(dependent, 'min', None)
        upper = getattr(dependent, 'max', None)
        if lower is not None and upper is not None and not float(lower) <= numeric_value <= float(upper):
            raise ValueError(
                f'The value {self._format_numeric(numeric_value)} is outside the parameter bounds '
                f'[{self._format_numeric(float(lower))}, {self._format_numeric(float(upper))}]. '
                'Widen the bounds first, or choose a value within them.'
            )
        return self._value_instruction('static', numeric_value, '=')

    def _value_instruction(self, mode: str, numeric_value: float, relation: str) -> dict[str, Any]:
        """An instruction holding a plain number: a pinned value or a bound."""
        return {
            'mode': mode,
            'value': numeric_value,
            'pretty_expression': self._format_numeric(numeric_value),
            'relation': relation,
        }

    # The GUI's '>' / '<' relations read as ≥ / ≤.
    _INEQUALITY_OPS = {'>': '>=', '<': '<='}

    def _prepare_inequality_instruction(
        self,
        dependent_entry: dict[str, Any],
        relation: str,
        expression_text: str,
        dependency_map: Dict[str, DescriptorNumber],
        pretty_expression: str,
    ) -> dict[str, Any]:
        dependent = dependent_entry['object']
        lhs_alias = dependent_entry.get('alias') or 'lhs'
        if dependent in dependency_map.values():
            raise ValueError('The expression cannot reference the constrained parameter itself.')
        lhs_path = self._project_lib.parameter_path(dependent)
        if lhs_path is None:
            raise ValueError('The dependent parameter cannot be addressed in the project.')
        rhs_paths: Dict[str, str] = {}
        for alias, parameter in dependency_map.items():
            path = self._project_lib.parameter_path(parameter)
            if path is None:
                raise ValueError(f"Parameter '{alias}' cannot be addressed in the project.")
            rhs_paths[alias] = path
        spec = InequalitySpec(
            lhs_expression=lhs_alias,
            op=self._INEQUALITY_OPS[relation],
            rhs_expression=expression_text,
            lhs_paths={lhs_alias: lhs_path},
            rhs_paths=rhs_paths,
            name=f"{dependent_entry.get('display_name', lhs_alias)} {self._INEQUALITY_OPS[relation]} {pretty_expression}",
        )
        check_units(spec, self._project_lib.resolve_parameter_path)
        evaluation = evaluate_spec(spec, self._project_lib.resolve_parameter_path)
        return {
            'mode': 'inequality',
            'expression': expression_text,
            'dependency_map': dependency_map,
            'pretty_expression': pretty_expression,
            'relation': relation,
            'spec': spec,
            'satisfied': evaluation.satisfied,
            'warning': (
                ''
                if evaluation.satisfied
                else (
                    f'Current values violate this constraint ({self._format_numeric(evaluation.lhs)} vs '
                    f'{self._format_numeric(evaluation.rhs)}); fits will not start until they do. '
                    'Inequality constraints are enforced by the BUMPS minimizers only.'
                )
            ),
        }

    def _inequality_constraint_rows(self, display_lookup: Dict[str, str]) -> list[dict[str, Any]]:
        """Rows of `constraintsList` describing the project's inequality constraints."""
        rows: list[dict[str, Any]] = []
        context = self._parameters_logic.constraint_context()
        display_by_object = {id(entry['object']): entry['display_name'] for entry in context}
        relation_text = {'<=': '≤', '<': '<', '>=': '≥', '>': '>'}
        for index, spec in enumerate(self._project_lib.inequality_constraints):
            alias_display: Dict[str, str] = {}
            for alias, path in spec.paths.items():
                try:
                    parameter = self._project_lib.resolve_parameter_path(path)
                    alias_display[alias] = display_by_object.get(id(parameter), display_lookup.get(alias, alias))
                except KeyError:
                    # The parameter behind this alias no longer exists (e.g. its
                    # layer was removed); keep the alias so the user can tell
                    # which term broke, but label it clearly.
                    alias_display[alias] = f'{alias} (missing)'
            lhs_display = display_expression(spec.lhs_expression, alias_display)
            rhs_display = display_expression(spec.rhs_expression, alias_display)
            try:
                satisfied = evaluate_spec(spec, self._project_lib.resolve_parameter_path).satisfied
            except Exception:  # noqa: BLE001 - unresolved path: shown, flagged, never crashes the list
                satisfied = False
            rows.append(
                {
                    'dependentName': lhs_display,
                    'uniqueName': f'inequality:{index}',
                    'inequalityIndex': index,
                    'expression': rhs_display,
                    'rawExpression': str(spec),
                    'relation': relation_text.get(spec.op, spec.op),
                    'type': 'inequality',
                    'enabled': bool(spec.enabled),
                    'satisfied': bool(satisfied),
                }
            )
        return rows

    @staticmethod
    def _ensure_parameter_independent(parameter: DescriptorNumber) -> None:
        """Drop any dependency or pin, together with the library's mark that it is a user constraint.

        A mark left on an independent parameter is ignored by the library, but would be picked
        up again (and saved as the user's) if something internal later made it dependent.
        """
        if not getattr(parameter, 'independent', True):
            parameter.make_independent()
        for flag in (USER_CONSTRAINT_FLAG, PINNED_FLAG):
            if hasattr(parameter, flag):
                delattr(parameter, flag)

    @staticmethod
    def _release_pin(parameter: DescriptorNumber | None) -> None:
        """Drop the app's pin mark, which the library does not know about."""
        if parameter is not None and hasattr(parameter, PINNED_FLAG):
            delattr(parameter, PINNED_FLAG)

    def _forget_constraint_state(self, unique_name: str, parameter: DescriptorNumber | None) -> None:
        """Forget a constraint row that no longer holds, releasing its pin.

        A pin is only the app's mark (see `PINNED_FLAG`), so nothing else would ever clear it:
        a parameter whose pinned value or fixed state was changed past the guards, or that the
        library took over, would stay locked with no row left to unlock it by.
        """
        state = self._constraint_states.pop(unique_name, None)
        if state is not None and state.get('mode') == 'static':
            self._release_pin(parameter)

    @staticmethod
    def _apply_static_constraint(parameter: DescriptorNumber, value: float) -> None:
        """Pin `parameter` to `value`: fixed, and flagged so that it reads as constrained."""
        parameter.value = value
        parameter.free = False
        setattr(parameter, PINNED_FLAG, True)

    def _infer_constraint_state(
        self,
        parameter_obj: DescriptorNumber,
        display_lookup: Dict[str, str],
        display_by_object: Dict[int, str] | None = None,
    ) -> dict[str, Any] | None:
        """Describe a constraint from the parameter itself.

        Used when the GUI holds no state for it, notably after a project is loaded. Dependencies
        are named by object identity where possible, since aliases in a saved expression need
        not match the aliases the current project would generate.

        Only the user's constraints are described. The library ties parameters internally too
        (a density material's or an area-per-molecule layer's sld, an assembly's conformal
        roughness), and it marks only the user's with `USER_CONSTRAINT_FLAG`.
        """
        if getattr(parameter_obj, 'independent', True) or not getattr(parameter_obj, USER_CONSTRAINT_FLAG, False):
            return None

        raw_expression = parameter_obj.dependency_expression
        dependency_map = getattr(parameter_obj, 'dependency_map', {}) or {}
        display_by_object = display_by_object or {}
        alias_display_subset = {
            alias: display_by_object.get(id(dependency), display_lookup.get(alias, alias))
            for alias, dependency in dependency_map.items()
        }
        pretty_expression = display_expression(raw_expression, alias_display_subset)
        return {
            'mode': 'dynamic',
            'relation': '=',
            'expression': raw_expression,
            'raw_expression': raw_expression,
            'pretty_expression': pretty_expression,
            'dependency_map': dependency_map,
        }

    def _resolve_constraint_state(
        self,
        parameter_obj: DescriptorNumber,
        display_lookup: Dict[str, str],
        display_by_object: Dict[int, str] | None = None,
    ) -> dict[str, Any] | None:
        unique_name = getattr(parameter_obj, 'unique_name', None)
        if unique_name is not None:
            stored = self._constraint_states.get(unique_name)
            # A stale state (the constraint was replaced or undone elsewhere) must not describe
            # the parameter; it is not saved either (see store_constraint_metadata).
            if stored is not None:
                if self._constraint_state_holds(parameter_obj, stored):
                    return stored
                if stored.get('mode') == 'static':
                    self._forget_constraint_state(unique_name, parameter_obj)
        return self._infer_constraint_state(parameter_obj, display_lookup, display_by_object)

    @staticmethod
    def _capture_parameter_state(parameter: DescriptorNumber) -> dict[str, Any]:
        state: dict[str, Any] = {
            'value': float(parameter.value),
            'unit': str(parameter.unit),
            'free': bool(parameter.free),
            'independent': getattr(parameter, 'independent', True),
        }
        if hasattr(parameter, 'min'):
            try:
                state['min'] = float(parameter.min)
            except Exception:  # noqa: BLE001
                state['min'] = parameter.min
        if hasattr(parameter, 'max'):
            try:
                state['max'] = float(parameter.max)
            except Exception:  # noqa: BLE001
                state['max'] = parameter.max
        return state

    @staticmethod
    def _restore_parameter_state(parameter: DescriptorNumber, state: dict[str, Any]) -> None:
        Sample._ensure_parameter_independent(parameter)

        # A dependency also imposes its source's unit; the restored numbers are in the old one.
        if state.get('unit') and str(parameter.unit) != state['unit']:
            parameter.convert_unit(state['unit'])
        # A dependency imposes its source's bounds, and the value setter clamps to the current
        # bounds; widen them first, or the old value would be clipped before they are restored.
        if hasattr(parameter, 'min') and hasattr(parameter, 'max'):
            parameter.min = -math.inf
            parameter.max = math.inf
        if 'value' in state and state['value'] is not None:
            parameter.value = state['value']
        if 'min' in state and state['min'] is not None:
            parameter.min = state['min']
        if 'max' in state and state['max'] is not None:
            parameter.max = state['max']
        if 'free' in state and state['free'] is not None:
            parameter.free = state['free']

    @Property('QVariantList', notify=layersChanged)
    def parameterNames(self) -> list[str]:
        return [parameter['name'] for parameter in self._parameters_logic.parameters]

    @Property('QVariantList', notify=layersChanged)
    def enabledParameterNames(self) -> list[str]:
        enabled_param_names = []
        for parameter in self._parameters_logic.parameters:
            if hasattr(parameter['object'], 'enabled') and not parameter['object'].enabled:
                continue
            enabled_param_names.append(parameter['name'])
        return enabled_param_names

    @Property('QVariantList', notify=layersChanged)
    def constrainableParameterNames(self) -> list[str]:
        return [parameter['name'] for parameter in self._constrainable_parameter_entries()]

    @Property('QVariantList', notify=layersChanged)
    def constraintParametersMetadata(self) -> list[dict[str, Any]]:
        return self._parameters_logic.constraint_metadata()

    # QML keeps a list property it has read as a reference to the property: every `list[i]`
    # and `list.length` calls the getter again, so a delegate or a loop over N rows rebuilds
    # the list N times (and Array.slice() too). The two constraint lists are built from every
    # parameter of every model, ~20 ms each; read as properties, a model switch rebuilt them
    # some 300 times. BackendWrapper therefore reads them once per change, through a slot
    # (whose result is a copy), and gets the change notification from the revision.
    @Property(int, notify=constraintsChanged)
    def constraintsListRevision(self) -> int:
        return self._constraints_list_revision

    @Slot(result='QVariantList')
    def constraintsListCopy(self) -> list[dict[str, Any]]:
        return self.constraintsList

    @Property(int, notify=layersChanged)
    def constraintParametersMetadataRevision(self) -> int:
        return self._constraint_parameters_revision

    @Slot(result='QVariantList')
    def constraintParametersMetadataCopy(self) -> list[dict[str, Any]]:
        return self.constraintParametersMetadata

    @Property('QVariantList', notify=layersChanged)
    def relationOperators(self) -> list[dict[str, str]]:
        return self._parameters_logic.constraint_relations()

    @Property('QVariantList', notify=layersChanged)
    def arithmeticOperators(self) -> list[str]:
        return self._parameters_logic.constraint_arithmetic()

    @Property('QVariantList', notify=constraintsChanged)
    def constraintsList(self) -> list[dict[str, str]]:
        """Get the list of active constraints with display metadata."""
        constraints: list[dict[str, str]] = []
        context, _, display_lookup = self._build_constraint_context()
        display_by_object = {id(entry['object']): entry['display_name'] for entry in context}
        owned = self._physics_constraints_logic.owned_parameters()
        recipe_rows: dict[tuple, dict[str, Any]] = {}
        linked = self._linked_followers()
        link_rows: dict[int, dict[str, Any]] = {}

        for entry in context:
            parameter_obj = entry['object']
            if entry.get('kind') == 'derived':
                # Model-owned calculations (total thickness) are not user constraints.
                continue
            group = owned.get(getattr(parameter_obj, 'unique_name', None))
            if group is not None:
                # One row per active physics recipe instead of N cryptic ties.
                key = (group['recipeId'], group['assemblyIndex'])
                if key not in recipe_rows:
                    recipe_rows[key] = {
                        'dependentName': group['assemblyName'],
                        'uniqueName': f"recipe:{group['recipeId']}:{group['assemblyIndex']}",
                        'recipeId': group['recipeId'],
                        'assemblyIndex': group['assemblyIndex'],
                        'expression': group['title'],
                        'rawExpression': f"{group['title']} ({group['count']} tied parameter(s))",
                        'relation': '',
                        'type': 'recipe',
                        'enabled': True,
                        # Recipe ties are identities and hold by construction;
                        # this is not a feasibility check like the inequality
                        # rows' flag — do not repurpose it as one.
                        'satisfied': True,
                        'count': group['count'],
                        'members': [],
                    }
                recipe_rows[key]['members'].append(entry['display_name'])
                continue
            link_index = linked.get(id(parameter_obj))
            if link_index is not None:
                # One row per model link instead of one per tied parameter.
                if link_index not in link_rows:
                    record = self._project_lib.links[link_index]
                    link_rows[link_index] = {
                        'dependentName': record.follower.name,
                        'uniqueName': f'link:{link_index}',
                        'linkIndex': link_index,
                        'referenceName': record.reference.name,
                        'expression': '',
                        'rawExpression': '',
                        'relation': '',
                        'type': 'link',
                        'enabled': True,
                        'satisfied': True,
                        'count': 0,
                        'members': [],
                        'pairs': [],
                    }
                link_row = link_rows[link_index]
                link_row['members'].append(entry['display_name'])
                link_row['pairs'].append(
                    {'name': entry['display_name'], 'uniqueName': getattr(parameter_obj, 'unique_name', '') or ''}
                )
                continue
            state = self._resolve_constraint_state(parameter_obj, display_lookup, display_by_object)
            if state is None:
                continue

            relation = state.get('relation', '=')
            mode = state.get('mode', 'static')

            if mode == 'dynamic':
                expression_display = state.get('pretty_expression', state.get('expression', ''))
                raw_expression = state.get('expression', expression_display)
            else:
                value = state.get('value', float(parameter_obj.value))
                expression_display = state.get('pretty_expression', self._format_numeric(float(value)))
                raw_expression = state.get('raw_expression', expression_display)

            # Use model-prefixed display name if available (from constrainModelsParameters)
            dependent_display = state.get('dependent_display', entry['display_name'])

            constraints.append(
                {
                    'dependentName': dependent_display,
                    # Carry the unique_name so removal keys off identity, not the
                    # (possibly duplicated) display name (issue #328).
                    'uniqueName': getattr(parameter_obj, 'unique_name', '') or '',
                    'expression': expression_display,
                    'rawExpression': raw_expression,
                    'relation': relation,
                    'type': mode,
                    'enabled': True,
                    'satisfied': True,
                }
            )

        for link_index in sorted(link_rows):
            link_row = link_rows[link_index]
            count = len(link_row['pairs'])
            link_row['count'] = count
            link_row['expression'] = f"linked to {link_row['referenceName']} ({count} tied parameter(s))"
            link_row['rawExpression'] = link_row['expression']
            constraints.append(link_row)
        constraints.extend(recipe_rows.values())
        constraints.extend(self._inequality_constraint_rows(display_lookup))
        return constraints

    def _linked_followers(self) -> Dict[int, int]:
        """``{id(follower parameter): index in Project.links}`` for the ties model links made
        that still hold; a follower the user constrained otherwise since is listed on its own."""
        linked: Dict[int, int] = {}
        for link_index, record in enumerate(self._project_lib.links):
            for follower, reference, _ in record.pairs:
                if follows(follower, reference):
                    linked[id(follower)] = link_index
        return linked

    # ----- physics-constraint recipes -----

    @Property('QVariantList', notify=constraintsChanged)
    def physicsConstraintRecipes(self) -> list[dict[str, Any]]:
        """Declarative recipe list (per assembly of the current model) for the GUI."""
        try:
            return self._physics_constraints_logic.recipes()
        except Exception:  # noqa: BLE001
            logger.exception('Failed to build the physics-constraint recipes')
            return []

    @Slot(int, str, result='QVariant')
    def applyPhysicsConstraint(self, assembly_index: int, recipe_id: str):
        try:
            changed = self._physics_constraints_logic.apply(int(assembly_index), recipe_id)
        except Exception as error:  # noqa: BLE001
            return {'success': False, 'message': str(error)}
        if changed:
            # A recipe overwrites what its parameters followed, a pin included.
            self._drop_constraint_states_that_no_longer_hold()
            self._emit_constraints_changed()
        return {'success': True, 'message': ''}

    @Slot(int, str, result='QVariant')
    def removePhysicsConstraint(self, assembly_index: int, recipe_id: str):
        try:
            changed = self._physics_constraints_logic.remove(int(assembly_index), recipe_id)
        except Exception as error:  # noqa: BLE001
            return {'success': False, 'message': str(error)}
        if changed:
            self._emit_constraints_changed()
        return {'success': True, 'message': ''}

    def _emit_constraints_changed(self) -> None:
        """Constraints move parameter values, so the curves and tables change too.

        `layersChanged` already forwards (coalesced) to `constraintsChanged`, so
        it is not emitted here as well — that would evaluate the expensive
        constraints list twice per change.
        """
        self.externalRefreshPlot.emit()
        self.externalSampleChanged.emit()
        # The layer table shows constrained values and disables pinned/dependent fields.
        self._cached_layers = None
        self.layersChanged.emit()

    @Property(int, notify=constraintsChanged)
    def inequalityConstraintsCount(self) -> int:
        return len([spec for spec in self._project_lib.inequality_constraints if spec.enabled])

    @Property('QVariantList', notify=constraintsChanged)
    def violatedInequalityConstraints(self) -> list[str]:
        """Names of enabled inequality constraints the current values violate."""
        try:
            return [spec.name or str(spec) for spec in self._project_lib.violated_inequality_constraints()]
        except Exception:  # noqa: BLE001
            return []

    @Slot(int, bool)
    def setInequalityConstraintEnabled(self, index: int, enabled: bool) -> None:
        specs = self._project_lib.inequality_constraints
        if 0 <= index < len(specs):
            specs[index].enabled = bool(enabled)
            self.constraintsChanged.emit()

    @Slot(int)
    def removeConstraintByIndex(self, index: int) -> None:
        """Remove constraint by index by making the parameter independent."""
        constraints_list = self.constraintsList
        if not 0 <= index < len(constraints_list):
            return

        row = constraints_list[index]
        if row.get('type') == 'inequality':
            self._project_lib.remove_inequality_constraint(int(row['inequalityIndex']))
            self.constraintsChanged.emit()
            return
        if row.get('type') == 'recipe':
            result = self.removePhysicsConstraint(int(row['assemblyIndex']), str(row['recipeId']))
            if isinstance(result, dict) and not result.get('success', True):
                logger.warning(
                    'Removing physics constraint %s failed: %s', row.get('recipeId'), result.get('message', '')
                )
            return
        if row.get('type') == 'link':
            links = self._project_lib.links
            link_index = int(row['linkIndex'])
            if 0 <= link_index < len(links):
                for pair in row.get('pairs', []):
                    self._constraint_states.pop(pair.get('uniqueName'), None)
                # Every follower gets back its state from before the link.
                self._project_lib.unlink(links[link_index])
                self._emit_constraints_changed()
            return

        # Resolve by unique_name (parameter identity), not display name, so two
        # parameters sharing a display name don't collide (issue #328).
        unique_name = constraints_list[index].get('uniqueName')
        if not unique_name:
            return
        param_obj = self._find_parameter_object_by_unique_name(unique_name)

        if param_obj is None:
            return

        state = self._constraint_states.pop(unique_name, None)

        if state and 'previous' in state:
            self._restore_parameter_state(param_obj, state['previous'])
        elif any(pair[0] is param_obj for link in self._project_lib.links for pair in link.pairs):
            # A tie made by a model link gets back its state from before the link.
            self._project_lib.detach(param_obj)
        else:
            self._ensure_parameter_independent(param_obj)
            fix_freed_scales(self._project_lib.models, [param_obj])
        self._emit_constraints_changed()

    @Slot(str)
    def removeLinkedParameter(self, unique_name: str) -> None:
        """Remove one tie of a model link (a ``pairs`` entry of a ``'link'`` row); the parameter
        gets back its state from before the link and the rest of the link stays."""
        param_obj = self._find_parameter_object_by_unique_name(unique_name)
        if param_obj is None or id(param_obj) not in self._linked_followers():
            return
        self._constraint_states.pop(unique_name, None)
        self._project_lib.detach(param_obj)
        self._emit_constraints_changed()

    def _find_parameter_object_by_unique_name(self, unique_name: str):
        """Find a parameter object by its unique_name (stable identity).

        Searches every parameter, not the filtered table list: a constrained parameter can be
        disabled (e.g. a layer moved to the superphase) and still owns its constraint.
        """
        for param in self._parameters_logic.all_parameters():
            if param.get('unique_name') == unique_name:
                return param['object']
        return None

    # ----- persistence of the GUI's constraint state -----

    _PERSISTED_STATE_KEYS = (
        'mode',
        'relation',
        'value',
        'expression',
        'raw_expression',
        'pretty_expression',
        'dependent_display',
        'previous',
    )

    def _constraint_candidates(self) -> list:
        """Every parameter the library would try to persist a constraint of: the models'
        parameters plus those of materials no model uses (``Project._constraint_candidates``).
        Empty when the project does not expose them (test fakes)."""
        try:
            candidates = list(self._project_lib.parameters)
        except AttributeError:
            return []
        seen = {id(parameter) for parameter in candidates}
        materials = getattr(self._project_lib, '_materials', None)
        get_all_parameters = getattr(materials, 'get_all_parameters', None)
        if callable(get_all_parameters):
            for parameter in get_all_parameters():
                if id(parameter) not in seen:
                    seen.add(id(parameter))
                    candidates.append(parameter)
        return candidates

    def _detach_unreachable_constraints(self) -> int:
        """Detach the user constraints a structural edit has cut off from the models.

        Policy: an assembly, layer, model or material can always be removed, and a layer's
        material swapped. A constraint whose target, or one of whose dependencies, is no
        longer reachable from the models afterwards is detached, as the library refuses to
        save it (``ValueError`` from ``Project.as_dict``) and the project would otherwise be
        unsavable after an ordinary edit - with, for a material no model uses any more, not
        even a row left to remove it by. The parameter becomes independent and keeps its
        current value; its pre-constraint ``free`` state is restored when known. Returns the
        number of detached constraints; the constraints list is refreshed when any.
        """
        parameter_path = getattr(self._project_lib, 'parameter_path', None)
        if not callable(parameter_path):
            return 0
        detached = 0
        for parameter in self._constraint_candidates():
            if getattr(parameter, 'independent', True) or not getattr(parameter, USER_CONSTRAINT_FLAG, False):
                continue
            unreachable = parameter_path(parameter) is None
            for dependency in (getattr(parameter, 'dependency_map', {}) or {}).values():
                if unreachable:
                    break
                # A constant built for the expression is embedded by value; only parameters need a path.
                if isinstance(dependency, Parameter) and parameter_path(dependency) is None:
                    unreachable = True
            if not unreachable:
                continue
            unique_name = getattr(parameter, 'unique_name', None)
            state = self._constraint_states.pop(unique_name, None) if unique_name else None
            self._ensure_parameter_independent(parameter)
            previous_free = ((state or {}).get('previous') or {}).get('free')
            if previous_free is not None:
                parameter.free = bool(previous_free)
            logger.warning(
                'The constraint on %s was removed: it, or a parameter it depends on, is no longer part of a model.',
                parameter.display_name,
            )
            detached += 1
        if detached:
            self._scheduleConstraintsChanged()
        return detached

    def _dependency_paths(self, parameter) -> Dict[str, str] | None:
        """``{alias: structural path}`` of `parameter`'s live dependencies; None if one has no path."""
        paths = {}
        for alias, dependency in (getattr(parameter, 'dependency_map', {}) or {}).items():
            path = self._project_lib.parameter_path(dependency)
            if path is None:
                return None
            paths[alias] = path
        return paths

    def _same_dependency(self, parameter, state: dict[str, Any]) -> bool:
        """Whether `parameter` still depends on what `state` describes: same expression, and the
        same parameter behind every alias. Expressions alone are not enough ('a' is common)."""
        if getattr(parameter, 'dependency_expression', None) != state.get('expression'):
            return False
        live = getattr(parameter, 'dependency_map', {}) or {}
        if 'dependency_map' in state:  # in-session state holds the objects themselves
            recorded = state['dependency_map']
            return live.keys() == recorded.keys() and all(live[alias] is recorded[alias] for alias in live)
        recorded_paths = state.get('dependency_paths')  # a loaded record holds their paths
        if not isinstance(recorded_paths, dict) or live.keys() != recorded_paths.keys():
            return False
        for alias, path in recorded_paths.items():
            try:
                if self._project_lib.resolve_parameter_path(path) is not live[alias]:
                    return False
            except KeyError:
                return False
        return True

    def _constraint_state_holds(self, parameter, state: dict[str, Any]) -> bool:
        """Whether `state` still describes `parameter`. Edits made elsewhere (the parameter table,
        a physics recipe replacing a tie) can undo or replace a constraint."""
        mode = state.get('mode')
        if mode == 'dynamic':
            return not getattr(parameter, 'independent', True) and self._same_dependency(parameter, state)
        if mode == 'static':
            # A loaded project keeps only the value and the fixed state, not the marker. A pin
            # is not a dependency: one the library has made dependent (a recipe, a coupling)
            # was replaced.
            return (
                state.get('value') is not None
                and getattr(parameter, 'independent', True)
                and not parameter.free
                and float(parameter.value) == float(state['value'])
            )
        if mode == 'lower_bound':
            return state.get('value') is not None and float(parameter.min) == float(state['value'])
        if mode == 'upper_bound':
            return state.get('value') is not None and float(parameter.max) == float(state['value'])
        return False

    def store_constraint_metadata(self) -> None:
        """Write the GUI's constraint state into the project's `info`, just before it is saved.

        Equality constraints themselves are saved by the library and bounds are ordinary
        min/max values. What only the GUI knows is kept here: that a bound is a constraint
        row, the pre-constraint state that Remove restores, and the display texts. Records are
        keyed by structural path, because unique names are regenerated on load; a dynamic
        record also keeps the paths of its dependencies, so that a different tie written with
        the same expression is not mistaken for it on load.
        """
        # Every structural edit detaches what it cuts off; this is the safety net, so that a
        # save never fails on a constraint the edits above missed.
        self._detach_unreachable_constraints()
        # All parameters, not the filtered table list: disabled ones keep their constraints.
        objects = {entry.get('unique_name'): entry['object'] for entry in self._parameters_logic.all_parameters()}
        records = []
        stale_pins = []
        for unique_name, state in self._constraint_states.items():
            parameter = objects.get(unique_name)
            if parameter is None or not self._constraint_state_holds(parameter, state):
                if state.get('mode') == 'static':
                    stale_pins.append(unique_name)
                continue
            path = self._project_lib.parameter_path(parameter)
            if path is None:
                continue
            record = {key: state[key] for key in self._PERSISTED_STATE_KEYS if key in state}
            if state.get('mode') == 'dynamic':
                dependency_paths = self._dependency_paths(parameter)
                if dependency_paths is None:
                    continue  # cannot be matched on load; the row is described from the parameter
                record['dependency_paths'] = dependency_paths
            record['path'] = path
            records.append(record)
        for unique_name in stale_pins:
            self._forget_constraint_state(unique_name, objects.get(unique_name))
        if stale_pins:
            self._scheduleConstraintsChanged()
        info = self._project_lib._info
        if records:
            info[APP_CONSTRAINTS_INFO_KEY] = records
        else:
            info.pop(APP_CONSTRAINTS_INFO_KEY, None)

    def reload_constraint_states(self) -> None:
        """Rebuild the GUI's constraint state for a project that was just loaded or reset.

        The previous state belongs to parameters that no longer exist. Records that no longer
        hold are dropped; an equality constraint without a record is still listed, described
        from the parameter itself.
        """
        self._constraint_states = {}
        for record in self._project_lib._info.get(APP_CONSTRAINTS_INFO_KEY) or []:
            try:
                parameter = self._project_lib.resolve_parameter_path(record['path'])
            except (KeyError, TypeError):
                logger.warning('Cannot restore the constraint row for %r: the parameter no longer exists.', record.get('path'))
                continue
            state = {key: value for key, value in record.items() if key != 'path'}
            if not self._constraint_state_holds(parameter, state):
                if state.get('mode') == 'static':
                    self._release_pin(parameter)
                continue
            if state.get('mode') == 'dynamic':
                state['dependency_map'] = dict(getattr(parameter, 'dependency_map', {}) or {})
                del state['dependency_paths']
            elif state.get('mode') == 'static':
                self._apply_static_constraint(parameter, float(state['value']))
            unique_name = getattr(parameter, 'unique_name', None)
            if unique_name:
                self._constraint_states[unique_name] = state
        # Coalesced (next event-loop turn): this runs inside a load, before the clean state is
        # recorded, and constraintsChanged marks the project dirty.
        self._scheduleConstraintsChanged()

    @Slot(int, str, str, result='QVariant')
    def validateConstraintExpression(self, dependent_index: int, relation: str, expression: str):
        try:
            instruction = self._prepare_constraint_instruction(dependent_index, relation, expression)
        except Exception as error:  # noqa: BLE001
            return {'valid': False, 'message': str(error)}

        return {
            'valid': True,
            'message': '',
            'preview': instruction.get('pretty_expression', ''),
            'relation': instruction.get('relation', '='),
            'type': instruction.get('mode', ''),
            'warning': instruction.get('warning', ''),
        }

    @Slot(int, str, str, result='QVariant')
    def addConstraint(self, dependent_index: int, relation: str, expression: str):
        try:
            instruction = self._prepare_constraint_instruction(dependent_index, relation, expression)
        except Exception as error:  # noqa: BLE001
            return {'success': False, 'message': str(error)}

        mode = instruction['mode']
        if mode == 'inequality':
            try:
                self._project_lib.add_inequality_constraint(instruction['spec'], validate=False)
            except Exception as error:  # noqa: BLE001
                return {'success': False, 'message': str(error)}
            self.constraintsChanged.emit()
            return {
                'success': True,
                'message': '',
                'preview': instruction.get('pretty_expression', ''),
                'relation': instruction.get('relation', '='),
                'type': mode,
                'warning': instruction.get('warning', ''),
            }

        dependent = self._constrainable_parameter_entries()[dependent_index]['object']
        previous_state = self._capture_parameter_state(dependent)
        self._ensure_parameter_independent(dependent)

        try:
            if mode == 'dynamic':
                # Through the library's `constrain`, which marks the dependency as the user's:
                # only marked dependencies are written to the project file.
                constrain(dependent, instruction['expression'], **instruction['dependency_map'])
                if dependent.min == dependent.max:
                    # The dependent took collapsed bounds (e.g. 'x * 0'). The library cannot load a
                    # parameter whose min equals its max: the project would save but never open.
                    # (Rolled back below, with every other failure.)
                    pinned = self._format_numeric(float(dependent.value))
                    raise ValueError(
                        f'The expression pins the parameter to a single value ({pinned}). '
                        'Use a numeric constraint ("= value") instead.'
                    )
            elif mode == 'static':
                # Not a dependency on a constant (see `PINNED_FLAG`). The value and fixed state
                # are saved with the parameter; the row itself is restored from
                # `store_constraint_metadata`.
                self._apply_static_constraint(dependent, instruction['value'])
            elif mode in ('lower_bound', 'upper_bound'):
                # Kept whatever it is: a bound past the value moves the value onto it.
                set_bound(dependent, 'min' if mode == 'lower_bound' else 'max', instruction['value'])
                dependent.free = True
            else:
                raise ValueError(f'Unsupported constraint mode: {mode}')
        except Exception as error:  # noqa: BLE001
            # The parameter may already be half-changed (dependent, or with another unit or
            # bounds); leaving it so would be saved and could make the project unloadable.
            try:
                self._restore_parameter_state(dependent, previous_state)
            except Exception:  # noqa: BLE001
                logger.exception('Could not roll back %s after a failed constraint', dependent.display_name)
            return {'success': False, 'message': str(error)}

        unique_name = getattr(dependent, 'unique_name', None)
        if unique_name is not None:
            state: dict[str, Any] = {
                'mode': mode,
                'relation': instruction.get('relation', '='),
                'previous': previous_state,
            }
            if mode == 'dynamic':
                state.update(
                    {
                        'expression': instruction.get('expression', ''),
                        'raw_expression': instruction.get('expression', ''),
                        'pretty_expression': instruction.get('pretty_expression', ''),
                        'dependency_map': instruction.get('dependency_map', {}),
                    }
                )
            else:
                value = instruction.get('value')
                numeric = self._format_numeric(float(value)) if value is not None else ''
                state.update(
                    {
                        'value': value,
                        'pretty_expression': instruction.get('pretty_expression', numeric),
                        'raw_expression': numeric,
                    }
                )
            self._constraint_states[unique_name] = state

        self._emit_constraints_changed()

        return {
            'success': True,
            'message': '',
            'preview': instruction.get('pretty_expression', ''),
            'relation': instruction.get('relation', '='),
            'type': mode,
        }

    def constrainModelsParameters(self, model_indices: list, tie_materials: bool = False) -> dict:
        """Tie the default rows of :meth:`planModelLink` to the first selected model (the lowest index).

        The one-step form of :meth:`linkModels`, without a reference choice or a deselection.

        :return: ``{'tied': n, 'messages': [...]}`` -- what could not be linked, and why.
        """
        plan = self.planModelLink(model_indices, -1, tie_materials)
        return self.linkModels(model_indices, -1, [row['key'] for row in plan['rows'] if row['selected']])

    def _plan_model_links(self, model_indices: list, reference_index: int) -> Tuple[int, list, list[str]]:
        """``(reference, [(follower, plan), ...], messages)`` for tying the selected models to one.

        A `reference_index` below 0 picks the lowest selected index. Chemistry rows are left
        ``'undecided'``, so the caller decides them; nothing is changed.
        """
        indices = sorted({int(index) for index in model_indices})
        models = self._project_lib.models
        if len(indices) < 2 or not all(0 <= index < len(models) for index in indices):
            return -1, [], [self.tr('Select at least two models.')]
        reference = int(reference_index)
        if reference < 0:
            reference = indices[0]
        if reference not in indices:
            return -1, [], [self.tr('The reference model must be one of the selected models.')]
        plans, messages = [], []
        for follower in indices:
            if follower == reference:
                continue
            try:
                plan = self._project_lib.plan_link(follower, reference)
            except ValueError as error:
                messages.append(str(error))
                continue
            for row in plan.rows:
                # The library sees a pinned parameter as independent and would tie it, leaving
                # it dependent and still marked as pinned. Before pins were app-side it skipped
                # them as derived; keep that.
                if row.action in LINKABLE_ACTIONS and getattr(row.follower, PINNED_FLAG, False):
                    row.action, row.reason = 'skip', self.tr('pinned to a value')
            plans.append((follower, plan))
        return reference, plans, messages

    @staticmethod
    def _link_row_key(follower: int, path: str) -> str:
        return f'{follower}:{path}'

    @Slot('QVariantList', int, bool, result='QVariant')
    def planModelLink(self, model_indices: list, reference_index: int, tie_materials: bool = False) -> dict:
        """What :meth:`linkModels` would tie, row by row, for the GUI to preview; nothing is changed.

        Each row is one parameter of a follower model: ``selectable`` rows can be ticked or
        unticked, ``selected`` is the default (every tieable row; chemistry rows only with
        `tie_materials`), and the others carry the ``reason`` they cannot be tied.
        ``shared`` counts the parameters the models already have in common (one object, e.g.
        a layer kept by Add contrast): they need no tie (#395).

        :return: ``{'reference': index, 'rows': [...], 'messages': [...], 'shared': count}``.
        """
        reference, plans, messages = self._plan_model_links(model_indices, reference_index)
        display = {id(entry['object']): entry['display_name'] for entry in self._parameters_logic.constraint_context()}
        rows = []
        for follower, plan in plans:
            for row in plan.rows:
                selectable = row.action in LINKABLE_ACTIONS
                rows.append(
                    {
                        'key': self._link_row_key(follower, row.path),
                        'path': row.path,
                        'name': display.get(id(row.follower), row.path),
                        'action': row.action,
                        'reason': row.reason,
                        'selectable': selectable,
                        'selected': row.action == 'tie' or (row.action == 'undecided' and bool(tie_materials)),
                    }
                )
        shared = {id(row.follower) for _, plan in plans for row in plan.rows if row.follower is row.reference}
        return {'reference': reference, 'rows': rows, 'messages': messages, 'shared': len(shared)}

    @Slot('QVariantList', int, 'QVariantList', result='QVariant')
    def linkModels(self, model_indices: list, reference_index: int, selected_keys: list) -> dict:
        """Tie the parameters of the selected models to those of the reference model.

        Corresponding parameters are tied by the library (``Project.plan_link``/``apply_link``).
        Exactly the rows listed in `selected_keys` (the ``key`` values of :meth:`planModelLink`
        rows) are tied and every other one is skipped.
        Each link is listed as one constraint row; removing it restores the parameters.

        :return: ``{'tied': n, 'messages': [...]}`` -- what could not be linked, and why.
        """
        reference, plans, messages = self._plan_model_links(model_indices, reference_index)
        if messages:
            # With a valid reference, a follower could not be planned; nothing is linked then.
            if reference >= 0:
                messages.append(self.tr('No model was linked.'))
            return {'tied': 0, 'messages': messages}
        plans = self._select_link_rows(plans, selected_keys)
        if not plans:
            return {'tied': 0, 'messages': [self.tr('No parameter is selected to tie.')]}
        try:
            records = self._apply_link_plans(plans)
        except ValueError as error:
            return {'tied': 0, 'messages': [str(error), self.tr('No model was linked.')]}
        tied = sum(len(record.pairs) for record in records)
        if tied:
            self._emit_constraints_changed()
        return {'tied': tied, 'messages': self._link_conflict_messages(plans)}

    def _select_link_rows(self, plans: list, selected_keys: list) -> list:
        """Tie exactly the linkable rows whose key is in `selected_keys` and skip the others.

        :return: the ``(follower, plan)`` pairs that still tie at least one row.
        """
        selected = {str(key) for key in selected_keys}
        for follower, plan in plans:
            for row in plan.rows:
                self._decide_link_row(row, self._link_row_key(follower, row.path) in selected)
        return [(follower, plan) for follower, plan in plans if any(row.action == 'tie' for row in plan.rows)]

    @staticmethod
    def _decide_link_row(row, selected: bool) -> None:
        """A linkable row becomes ``'tie'`` if selected, ``'skip'`` if not; other rows keep their action."""
        if row.action in LINKABLE_ACTIONS:
            row.action = 'tie' if selected else 'skip'

    def _apply_link_plans(self, plans: list) -> list:
        """Apply every plan as one action: all followers are linked, or none.

        If a plan fails, the links already applied are undone and the ``ValueError`` is raised again.

        :return: the link records, one per plan.
        """
        records = []
        try:
            for _, plan in plans:
                records.append(self._project_lib.apply_link(plan))
        except ValueError:
            for record in records:
                self._project_lib.unlink(record)
            raise
        return records

    def _link_conflict_messages(self, plans: list) -> list[str]:
        """One message per row the library left as a conflict, naming its model and path."""
        models = self._project_lib.models
        return [
            f"'{models[follower].name}' {row.path}: {row.reason}"
            for follower, plan in plans
            for row in plan.rows
            if row.action == 'conflict'
        ]

    @Property(float, notify=qRangeChanged)
    def q_min(self) -> float:
        return self._project_logic.q_min

    @Property(float, notify=qRangeChanged)
    def q_max(self) -> float:
        return self._project_logic.q_max

    @Property(int, notify=qRangeChanged)
    def q_resolution(self) -> int:
        return self._project_logic.q_resolution

    @Property(bool, notify=qRangeChanged)
    def experimentalData(self) -> bool:
        return self._project_logic.experimental_data_at_current_index

    # Setters
    @Slot(int)
    def setModelIndex(self, value: int) -> None:
        self._models_logic.index = value

    @Slot(float)
    def setQMin(self, new_value: float) -> None:
        if self._project_logic.set_q_min(new_value):
            self.qRangeChanged.emit()
            self.externalRefreshPlot.emit()

    @Slot(float)
    def setQMax(self, new_value: float) -> None:
        if self._project_logic.set_q_max(new_value):
            self.qRangeChanged.emit()
            self.externalRefreshPlot.emit()

    @Slot(int)
    def setQElements(self, new_value: int) -> None:
        if self._project_logic.set_q_resolution(new_value):
            self.qRangeChanged.emit()
            self.externalRefreshPlot.emit()
