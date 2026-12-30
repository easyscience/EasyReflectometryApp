import logging
import math
import re
from collections.abc import MutableSequence
from itertools import groupby
from typing import Any
from typing import List
from typing import NamedTuple
from typing import Tuple

from easyreflectometry import Project as ProjectLib
from easyreflectometry.limits import SCALE_LIMITS
from easyreflectometry.limits import SLD_LIMITS
from easyreflectometry.model.resolution_functions import RESOLUTION_PERCENTAGE_MAX
from easyreflectometry.sample import Layer
from easyreflectometry.sample import LayerMagnetism
from easyreflectometry.sample import Material
from easyreflectometry.sample import MaterialMixture
from easyreflectometry.sample.labels import layer_labels
from easyreflectometry.utils import count_fixed_parameters
from easyreflectometry.utils import count_free_parameters
from easyscience.base_classes import ModelBase
from easyscience.variable import Parameter

from .helpers import display_expression
from .helpers import is_independent
from .helpers import set_bound
from .material import coupled_material_ids
from .material import inactive_density_knobs

logger = logging.getLogger(__name__)

RESERVED_ALIAS_NAMES = {'np', 'numpy', 'math', 'pi', 'e'}

# Choices of the table's variability filter. 'active' (the default) hides the
# rows that cannot be edited or fitted; only 'all' shows them.
VARIABILITY_FILTERS = ('active', 'all', 'free', 'fixed')
DEFAULT_VARIABILITY_FILTER = 'active'

# How the table's rows are put in sections. The default is the flat list, which the
# Sample page's constraint dialog reads too; the Analysis page switches its own to 'type'.
GROUP_BY_CHOICES = ('type', 'model', 'none')
DEFAULT_GROUP_BY = 'none'

# {row category: (rank, title)} of the sections when grouped by type.
_TYPE_SECTIONS = {'layer': (0, 'Layers'), 'material': (1, 'Materials'), 'experiment': (2, 'Experiment')}


def is_active_row(parameter: dict[str, Any]) -> bool:
    """True for a row the user can edit and fit (shown greyed otherwise).

    Constrained (dependent) and derived parameters take their value from
    others, and an inactive knob no longer affects the reflectivity. Mirrors
    ``isEditable`` in the Analysis page's Fittables.qml.
    """
    return parameter.get('kind', 'parameter') == 'parameter' and parameter.get('independent', True)


class Parameters:
    def __init__(self, project_lib: ProjectLib):
        self._project_lib = project_lib
        self._current_index = 0
        self._name_filter_criteria = ''
        self._variability_filter_criteria = DEFAULT_VARIABILITY_FILTER
        self._group_by = DEFAULT_GROUP_BY
        self._collapsed: set[str] = set()  # section keys

    @property
    def as_status_string(self) -> str:
        return f'{self.count_free_parameters() + self.count_fixed_parameters()} ({self.count_free_parameters()} free, {self.count_fixed_parameters()} fixed)'  # noqa: E501

    @property
    def parameters(self) -> list[dict[str, Any]]:
        """The rows the filters keep, section by section (see `group_by`)."""
        parameters = [parameter for parameter in self.all_parameters() if self._parameter_matches_filters(parameter)]
        if self._group_by == 'none':
            return parameters
        return sorted(parameters, key=lambda parameter: _section_of(parameter, self._group_by)[0])

    def all_parameters(self) -> list[dict[str, Any]]:
        models = self._project_lib._models
        # A model's resolution percentage no dataset follows (each uses its measured one).
        # Without any data the percentage is what simulations use, so it stays editable.
        unused_resolutions = {
            id(model.resolution)
            for index, model in enumerate(models)
            if getattr(model, 'resolution', None) is not None
            and self._project_lib.experiments_for_model(index)
            and not self._project_lib.model_resolution_in_use(index)
        }
        return _from_parameters_to_list_of_dicts(self._project_lib.parameters, models, unused_resolutions)

    @property
    def name_filter_criteria(self) -> str:
        return self._name_filter_criteria

    @property
    def variability_filter_criteria(self) -> str:
        return self._variability_filter_criteria

    def set_name_filter_criteria(self, criteria: str) -> bool:
        normalized = (criteria or '').strip()
        if normalized == self._name_filter_criteria:
            return False
        self._name_filter_criteria = normalized
        self._current_index = 0
        return True

    def set_variability_filter_criteria(self, criteria: str) -> bool:
        normalized = (criteria or DEFAULT_VARIABILITY_FILTER).strip().lower()
        if normalized not in VARIABILITY_FILTERS:
            normalized = DEFAULT_VARIABILITY_FILTER
        if normalized == self._variability_filter_criteria:
            return False
        self._variability_filter_criteria = normalized
        self._current_index = 0
        return True

    @property
    def group_by(self) -> str:
        """How the rows are put in sections: 'type', 'model' or 'none'."""
        return self._group_by

    def set_group_by(self, value: str) -> bool:
        """Group the rows by 'type', 'model' or 'none'; the current row stays on its parameter."""
        normalized = (value or DEFAULT_GROUP_BY).strip().lower()
        if normalized not in GROUP_BY_CHOICES:
            normalized = DEFAULT_GROUP_BY
        if normalized == self._group_by:
            return False
        current = self._get_current_parameter_entry()
        self._group_by = normalized
        self._current_index = 0
        if current is not None:
            names = [parameter.get('unique_name') for parameter in self.parameters]
            if current.get('unique_name') in names:
                self._current_index = names.index(current.get('unique_name'))
        return True

    def toggle_section(self, key: str) -> None:
        """Collapse the section with this key, or expand it when it is collapsed."""
        self._collapsed ^= {key}

    def expand_all_sections(self) -> None:
        """Expand every section."""
        self._collapsed.clear()

    def table_rows(self, parameters: list[dict[str, Any]]) -> list[dict[str, Any]]:
        """The table's display rows for `parameters` (the list the `parameters` property returned).

        A 'parameter' row points into `parameters`; a 'section' row heads the rows of its
        section, which are left out while it is collapsed.
        """
        if self._group_by == 'none':
            return [{'rowType': 'parameter', 'parameterIndex': index} for index in range(len(parameters))]
        table_rows = []
        sections = groupby(enumerate(parameters), key=lambda item: _section_of(item[1], self._group_by))
        for (_, key, title), members in sections:
            members = list(members)
            collapsed = key in self._collapsed
            table_rows.append(
                {
                    'rowType': 'section',
                    'key': key,
                    'title': title,
                    'count': len(members),
                    'freeCount': sum(1 for _, parameter in members if _matches_variability(parameter, 'free')),
                    'collapsed': collapsed,
                }
            )
            if not collapsed:
                table_rows.extend({'rowType': 'parameter', 'parameterIndex': index} for index, _ in members)
        return table_rows

    def normalise_current_index(self, parameters: list[dict[str, Any]]) -> bool:
        """Put the current index on a visible row of `parameters`; True when it changed.

        -1, no current row, when every section is collapsed.
        """
        index = max(0, min(self._current_index, len(parameters) - 1))
        if parameters and self._is_collapsed(parameters[index]):
            index = next((i for i, parameter in enumerate(parameters) if not self._is_collapsed(parameter)), -1)
        return self.set_current_index(index)

    def _is_collapsed(self, parameter: dict[str, Any]) -> bool:
        """True for a row the table hides, its section being collapsed."""
        return self._group_by != 'none' and _section_of(parameter, self._group_by)[1] in self._collapsed

    def variability_counts(self) -> dict[str, int]:
        """Rows each variability choice shows, whatever the name filter."""
        rows = [parameter for parameter in self.all_parameters() if parameter.get('enabled', True)]
        return {
            criteria: sum(1 for parameter in rows if _matches_variability(parameter, criteria))
            for criteria in VARIABILITY_FILTERS
        }

    def count_rows_matching_variability(self, rows: list[dict[str, Any]]) -> int:
        """How many of ``rows`` the current variability filter keeps."""
        return sum(
            1
            for parameter in rows
            if parameter.get('enabled', True) and _matches_variability(parameter, self._variability_filter_criteria)
        )

    def _parameter_matches_filters(self, parameter: dict[str, Any]) -> bool:
        if not parameter.get('enabled', True):
            return False

        if not _matches_variability(parameter, self._variability_filter_criteria):
            return False

        criteria = self._name_filter_criteria
        if not criteria:
            return True

        normalized = criteria.lower()
        # A shared layer's name leaves out the models holding it; they still find it.
        searchable_text = ' '.join(
            [str(parameter.get(key, '')) for key in ('name', 'display_name', 'group', 'unique_name')]
            + [str(model_name) for model_name in parameter.get('sharedBy', [])]
        ).lower()

        if normalized == 'model':
            return not parameter['experiment']
        if normalized == 'experiment':
            return parameter['experiment']
        if normalized in {'magnetic', 'magnetism'}:
            # The magnetic parameters are named after the physics, so the word
            # rarely appears in their text; match them explicitly.
            return any(name in searchable_text for name in MAGNETIC_PARAMETER_NAMES)

        return normalized in searchable_text

    def constraint_context(self) -> list[dict[str, Any]]:
        parameter_snapshot = self.all_parameters()
        context: list[dict[str, Any]] = []
        for parameter in parameter_snapshot:
            context.append(
                {
                    'alias': parameter['alias'],
                    'display_name': parameter['display_name'],
                    'group': parameter.get('group', ''),
                    'independent': parameter['independent'],
                    'kind': parameter.get('kind', 'parameter'),
                    'object': parameter['object'],
                }
            )
        return context

    def constraint_metadata(self) -> list[dict[str, Any]]:
        context = self.constraint_context()
        metadata: list[dict[str, Any]] = []
        for entry in context:
            # Include ALL parameters (both independent and dependent) for constraint expressions
            # if not entry['independent']:
            #     continue
            metadata.append(
                {
                    'alias': entry['alias'],
                    'displayName': entry['display_name'],
                    'group': entry.get('group', ''),
                    'independent': entry['independent'],
                    'kind': entry.get('kind', 'parameter'),
                }
            )
        metadata.sort(key=lambda item: item['displayName'])
        return metadata

    def current_index(self) -> int:
        return self._current_index

    def set_current_index(self, new_value: int) -> bool:
        if new_value != self._current_index:
            self._current_index = new_value
            return True
        return False

    def count_free_parameters(self) -> int:
        return count_free_parameters(self._project_lib)

    def count_fixed_parameters(self) -> int:
        return count_fixed_parameters(self._project_lib)

    def _get_enabled_parameters(self) -> List[Parameter]:
        """Return only enabled parameters from the project, filtered the same way as the parameters property."""
        # Use the parameters property which already filters by model path, then filter by enabled
        return [p['object'] for p in self.parameters if p.get('enabled', True)]

    def _get_current_parameter(self) -> Parameter:
        """Get the current parameter from enabled parameters list."""
        enabled_params = self._get_enabled_parameters()
        if 0 <= self._current_index < len(enabled_params):
            return enabled_params[self._current_index]
        return None

    def _get_current_parameter_entry(self) -> dict[str, Any] | None:
        """Get the current row (with 'kind'/'object') from the enabled rows."""
        enabled_entries = [p for p in self.parameters if p.get('enabled', True)]
        if 0 <= self._current_index < len(enabled_entries):
            return enabled_entries[self._current_index]
        return None

    def set_current_parameter_value(self, new_value: str) -> bool:
        return self._set_current_parameter('value', new_value)

    def set_current_parameter_min(self, new_value: str) -> bool:
        return self._set_current_parameter('min', new_value)

    def set_current_parameter_max(self, new_value: str) -> bool:
        return self._set_current_parameter('max', new_value)

    def set_parameter_value(self, alias: str, new_value: str) -> bool:
        """Set the value of the row with this alias, whatever the table filters show."""
        row = next((row for row in self.all_parameters() if row['alias'] == alias), None)
        return row is not None and self._set_parameter(row['object'], 'value', new_value)

    def _set_current_parameter(self, attribute: str, new_value: str) -> bool:
        return self._set_parameter(self._get_current_parameter(), attribute, new_value)

    def _set_parameter(self, parameter: Parameter | None, attribute: str, new_value: str) -> bool:
        """Set a value or bound as entered; False for no change or bad input.

        A bound is kept whatever it is, moving the value onto it when it lies past
        it (`set_bound`). A value is clamped to the bounds next to it in the table.
        """
        if parameter is None or not is_independent(parameter):
            return False
        try:
            float_value = float(new_value)
        except ValueError:
            return False
        if float_value == getattr(parameter, attribute):
            return False
        try:
            if attribute == 'value':
                parameter.value = float_value
            else:
                set_bound(parameter, attribute, float_value)
        except (ValueError, TypeError):
            logger.exception('Failed to set parameter %s to %s', attribute, float_value)
            return False
        return True

    def set_current_parameter_fit(self, new_value: bool) -> bool:
        return self._set_fit(self._get_current_parameter_entry(), new_value)

    def set_parameter_fit(self, alias: str, new_value: bool) -> bool:
        """Tick or untick Fit for the row with this alias, whatever the table filters show."""
        return self._set_fit(next((row for row in self.all_parameters() if row['alias'] == alias), None), new_value)

    def set_all_fit(self, rows: list[dict[str, Any]], new_value: bool) -> bool:
        """Tick or untick Fit for each of `rows` that can be fitted; True when any changed."""
        # Only the rows that differ now: ticking one can untick its partner (see `_set_fit`),
        # which is not to be ticked back.
        return any([self._set_fit(row, new_value) for row in rows if row['fit'] != new_value])

    def _set_fit(self, entry: dict[str, Any] | None, new_value: bool) -> bool:
        if entry is None:
            return False
        if entry.get('kind') == 'inactive':
            # Same class of bug the Select-All skip fixed: an inactive
            # density knob no longer affects the reflectivity and must not
            # be tickable into the fit through any caller, QML or not.
            return False
        parameter = entry['object']
        if not is_independent(parameter):
            # A pin is the value and `free = False`: freeing it would undo the pin while
            # leaving the parameter locked. A dependent parameter is never fitted.
            return False
        if bool(new_value) != parameter.free:
            parameter.free = bool(new_value)
            # The data only constrain the product of these two: freeing one
            # fixes the other (see `_exclusive_partner`).
            partner = entry.get('exclusive_with')
            if parameter.free and partner is not None:
                partner.free = False
            return True
        return False

    ### Constraints
    def constraint_relations(self) -> List[dict[str, str]]:
        return [
            {'value': '=', 'text': '='},
            {'value': '>', 'text': '≥'},
            {'value': '<', 'text': '≤'},
        ]

    def constraint_arithmetic(self) -> List[str]:
        return ['', '*', '/', '+', '-']


def _matches_variability(parameter: dict[str, Any], criteria: str) -> bool:
    if criteria == 'all':
        return True
    if not is_active_row(parameter):
        return False
    if criteria == 'free':
        return bool(parameter.get('fit', False))
    if criteria == 'fixed':
        return not parameter.get('fit', False)
    return True  # 'active'


def _section_of(row: dict[str, Any], group_by: str) -> tuple[int, str, str]:
    """(rank, key, title) of the section a row belongs to; group_by is 'type' or 'model'."""
    if group_by == 'type':
        category = row.get('category', 'layer')
        rank, title = _TYPE_SECTIONS[category]
        return rank, f'type:{category}', title
    if row.get('sharedBy', []):
        return -1, 'model:shared', 'Shared'
    return row.get('modelIndex', 0), f'model:{row.get("modelKey", "0")}', row.get('modelName', '')


def _from_parameters_to_list_of_dicts(
    parameters: List[Parameter], models, unused_resolutions: frozenset[int] | set[int] = frozenset()
) -> list[dict[str, Any]]:
    """Convert parameters to list of dictionaries with simplified logic.

    `unused_resolutions` holds the ids of models' resolution percentages that no dataset
    follows; their rows are inactive.

    Layer parameters (thickness, roughness, magnetism) are named after their layer and, when
    one model alone holds them, prefixed with that model's name (e.g. ``M1 Film thickness``);
    a layer shared by several models is marked shared instead. Material parameters and model
    parameters (scale, background) are not prefixed to avoid duplication.
    """
    # The models each parameter belongs to (several when contrasts share an object), and
    # how many parameters of other models follow it (equality ties between contrasts).
    # The core keeps no parent->child graph; the paths are walked here.
    model_paths = [_build_param_object_paths(model) for model in models]
    owners = _parameter_owners(model_paths)
    context = _RowContext(
        models=models,
        owners=owners,
        followed_by=_count_followers(parameters, owners),
        # Materials some layer takes its rho_m from: only their moment acts.
        coupled_materials=coupled_material_ids(models),
        layer_labels=layer_labels(models),
        unused_resolutions=unused_resolutions,
    )

    parameter_list = []
    layer_rows = []
    for model_idx, parameter, path in _rows_in_table_order(parameters, model_paths):
        row = _build_row(parameter, path, model_idx, context)
        parameter_list.append(row)
        if _is_per_layer_parameter(parameter, path):
            layer_rows.append(row)
    # Layer rows still named alike (e.g. two assemblies given one name) are told apart
    # by number; the aliases follow the final names.
    _number_repeated_names(layer_rows)
    aliases = _AliasRegistry()
    for row in parameter_list:
        row['alias'] = aliases.make(row['display_name'] or row['object'].display_name)

    # A constrained row names the parameters it depends on as the table does, model
    # prefix included, whichever model they belong to (a linked contrast follows
    # another model's parameters): known only once every row is built.
    display_names = {row['unique_name']: row['display_name'] for row in parameter_list}
    for row in parameter_list:
        if row['kind'] == 'parameter':
            row['dependency'] = _dependency_expression(row['object'], display_names)

    return parameter_list


class _AliasRegistry:
    """Hands out identifier-safe aliases, each one once per table."""

    def __init__(self) -> None:
        self._taken: set[str] = set()

    def make(self, name: str) -> str:
        base = re.sub(r'[^0-9A-Za-z]+', '_', name).strip('_').lower() or 'param'
        if base[0].isdigit():
            base = f'p_{base}'
        alias = base
        counter = 1
        while alias in self._taken or alias in RESERVED_ALIAS_NAMES:
            alias = f'{base}_{counter}'
            counter += 1
        self._taken.add(alias)
        return alias


class _RowContext(NamedTuple):
    """What every row of one table build needs to know beyond its own parameter."""

    models: Any
    owners: dict[str, list[int]]
    followed_by: dict[str, int]
    coupled_materials: set[int]
    #: ``{id(layer): what its parameters are called}``: the library's ``layer_labels``
    #: (#394), so renaming an assembly in the Model Editor renames its rows.
    layer_labels: dict[int, str]
    #: Ids of the models' resolution percentages that no dataset follows.
    unused_resolutions: frozenset[int] | set[int] = frozenset()


def _number_repeated_names(rows: list[dict[str, Any]]) -> None:
    """Number the ``rows`` that share a display name: ``X thickness (1)``, ``X thickness (2)``."""
    counts: dict[str, int] = {}
    for row in rows:
        counts[row['display_name']] = counts.get(row['display_name'], 0) + 1
    seen: dict[str, int] = {}
    for row in rows:
        name = row['display_name']
        if counts[name] > 1:
            seen[name] = seen.get(name, 0) + 1
            row['display_name'] = row['name'] = f'{name} ({seen[name]})'


def _parameter_owners(model_paths: list[dict]) -> dict[str, list[int]]:
    """``{unique_name: [indices of the models whose tree holds it]}``."""
    owners: dict[str, list[int]] = {}
    for model_idx, paths in enumerate(model_paths):
        for unique_name in paths:
            owners.setdefault(unique_name, []).append(model_idx)
    return owners


def _count_followers(parameters: List[Parameter], owners: dict[str, list[int]]) -> dict[str, int]:
    """How many parameters of other models depend on each parameter."""
    followed_by: dict[str, int] = {}
    for parameter in parameters:
        dependency_map = getattr(parameter, 'dependency_map', None)
        if not dependency_map:
            continue
        follower_models = set(owners.get(parameter.unique_name, []))
        for leader in dependency_map.values():
            leader_name = getattr(leader, 'unique_name', None)
            if follower_models.isdisjoint(owners.get(leader_name, [])):
                followed_by[leader_name] = followed_by.get(leader_name, 0) + 1
    return followed_by


def _rows_in_table_order(parameters: List[Parameter], model_paths: list[dict]):
    """Yield ``(model_idx, parameter, path)`` once per parameter, under the first model owning it.

    Model by model, in the order of ``parameters`` within each: the table's row order.
    """
    seen: set[str] = set()
    for model_idx, paths in enumerate(model_paths):
        for parameter in parameters:
            path = paths.get(parameter.unique_name)
            if path is None or parameter.unique_name in seen:
                continue
            seen.add(parameter.unique_name)
            yield model_idx, parameter, path


def _build_row(parameter: Parameter, path: list, model_idx: int, context: _RowContext) -> dict[str, Any]:
    """One table row; its ``dependency`` expression is filled in once every row exists."""
    models = context.models
    model = models[model_idx]
    shared_by = context.owners[parameter.unique_name]
    is_shared = len(shared_by) > 1
    is_layer_param = _is_per_layer_parameter(parameter, path)
    independent = is_independent(parameter)

    display_name, group_name = _parameter_display_data(parameter, path, context.layer_labels)
    # Add model prefix only to layer parameters (thickness, roughness): each model has its
    # own. A layer shared by several models has no one model to name; the table marks it
    # shared and its tooltip names them (#394: all their names drowned the layer's).
    if is_layer_param and not is_shared:
        display_name = f'{model.name} {display_name}'

    is_derived = _is_derived_parameter(parameter, model)
    physical_min, physical_max = physical_range(parameter, path, model)
    # A density material's input knobs (density, mw, scattering
    # lengths) stop affecting the reflectivity once the material's
    # sld/isld are decoupled, and a material's moment does nothing
    # while no layer is coupled to it — hidden by the default 'active'
    # filter, shown greyed with a note under 'all' (enabled must stay
    # True: _parameter_matches_filters drops enabled=False rows always).
    inactive_note = _UNUSED_RESOLUTION_NOTE if id(parameter) in context.unused_resolutions else None
    inactive_note = inactive_note or _inactive_note(parameter, path, context.coupled_materials)
    is_inactive = inactive_note is not None
    read_only = is_derived or is_inactive

    return {
        'name': display_name,
        'display_name': display_name,
        # The model name `display_name` starts with, '' for none: the table's Name cell
        # leaves it out (the column is too narrow for model and layer) and the tooltip shows it.
        'modelPrefix': model.name if is_layer_param and not is_shared else '',
        'group': group_name,
        'alias': '',  # given once every row's name is final
        'unique_name': parameter.unique_name,
        'value': float(parameter.value),
        # None means the minimizer produced no error bars (e.g. lmfit's
        # gradient-free methods); the GUI renders it as 'n/a', distinct
        # from a numeric zero which is shown as an empty cell.
        'error': float(parameter.error) if parameter.error is not None else None,
        'max': float(parameter.max),
        'min': float(parameter.min),
        # A bound the user set outside what is physically sensible: kept and
        # used by the fit, shown red so it is not mistaken for a sensible one.
        'minUnphysical': _is_unphysical(parameter.min, physical_min, physical_max),
        'maxUnphysical': _is_unphysical(parameter.max, physical_min, physical_max),
        # For the table's explanation of a red bound
        'physicalRange': [physical_min, physical_max],
        'units': parameter.unit,
        'fit': False if read_only else parameter.free,
        'independent': independent,
        'dependency': _row_note(parameter, is_derived, inactive_note),
        # Derived "calculation" parameters (e.g. the model's total film
        # thickness) are computed from the layers: shown read-only, never
        # fitted, but usable as aliases in constraint expressions.
        'kind': 'derived' if is_derived else 'inactive' if is_inactive else 'parameter',
        'readOnly': read_only,
        'enabled': getattr(parameter, 'enabled', True),
        # Models it belongs to when several (one object shared), and how many
        # parameters of other models follow it
        'sharedBy': [models[index].name for index in shared_by] if is_shared else [],
        'sharedByIndices': shared_by if is_shared else [],
        # A shared layer parameter can be given to one model alone (its assembly is
        # copied); a material's cannot: materials belong to the project's palette.
        'detachable': is_shared and is_layer_param and independent,
        'followedBy': context.followed_by.get(parameter.unique_name, 0),
        'object': parameter,  # Direct reference to the Parameter object
        # Decided under the first model that owns the parameter. That is
        # enough while each model has its own scale and background objects
        # (linked contrasts tie them with dependencies, not by sharing);
        # if they are ever shared, test against every model in shared_by.
        'experiment': _is_experiment_parameter(parameter, model),
        # What the table's sections go by (see `_section_of`)
        'category': _row_category(parameter, path, model),
        'modelIndex': model_idx,
        'modelKey': getattr(model, 'unique_name', None) or str(model_idx),
        'modelName': model.name,
        'exclusive_with': _exclusive_partner(parameter, path),
    }


def _row_category(parameter: Parameter, path: list, model) -> str:
    """'experiment', 'material' or 'layer': the section a row is in when grouped by type."""
    if _is_experiment_parameter(parameter, model):
        return 'experiment'
    if any(isinstance(owner, (Material, MaterialMixture)) for owner in path[1:-1]):
        return 'material'
    # Held by something in the sample, or computed from it (the total thickness)
    if len(path) > 2 or _is_derived_parameter(parameter, model):
        return 'layer'
    return 'experiment'  # the model's own guide field angle and applied field


def _row_note(parameter: Parameter, is_derived: bool, inactive_note: str | None) -> str:
    """The dependency column of a read-only row; '' for an ordinary one (filled in later)."""
    if inactive_note is not None:
        return inactive_note
    if is_derived:
        return _DERIVED_DESCRIPTIONS.get(parameter.display_name, 'derived')
    return ''


def _parameter_display_data(param: Parameter, path: list, layer_labels: dict[int, str] | None = None) -> Tuple[str, str]:
    """Extract display name and group from the object path.

    Layer parameters are grouped under their assembly and named after their layer as
    ``layer_labels`` has it (the assembly's name, for a layer alone in it); others are
    named and grouped after the object that holds them.
    """
    if path is None or len(path) < 2:
        return param.display_name, ''  # Fallback to the parameter's own name, without group
    param_name = _DISPLAY_NAMES.get(path[-1].display_name, path[-1].display_name)
    parent_name = _group_owner(param, path).name
    subject = parent_name
    layer = _owning_layer(param, path)
    if layer is not None and layer_labels:
        subject = layer_labels.get(id(layer), parent_name)
    return f'{subject} {param_name}', parent_name


def _owning_layer(param: Parameter, path: list):
    """The layer a per-layer parameter belongs to, else None."""
    if _is_layer_parameter(param, path):
        return path[-2]
    if _is_magnetism_parameter(path) and len(path) >= 3:
        return path[-3]
    return None


def _group_owner(param: Parameter, path: list):
    """The object a parameter's row is grouped under."""
    # For layer parameters the path is:
    # Model -> Sample -> Assembly -> LayerCollection -> Layer -> param
    # Use the assembly (path[-4]) instead of the layer (path[-2])
    if _is_layer_parameter(param, path) and len(path) >= 4:
        return path[-4]
    # ... -> Assembly -> LayerCollection -> Layer -> LayerMagnetism -> param:
    # one level deeper, so the assembly is path[-5]. Without this the
    # group would read 'EasyLayerMagnetism', which names nothing.
    if _is_magnetism_parameter(path) and len(path) >= 5:
        return path[-5]
    return path[-2]


def _dependency_expression(param: Parameter, display_names: dict) -> str:
    """The dependency expression with each variable shown by its display name,
    e.g. ``max(M1 scale, 0)``; ``= <value>`` when there is none to show.

    :param display_names: ``{unique_name: display_name}`` of every row of the table.
    """
    if is_independent(param):
        return ''

    # Whatever the variables are called: 'a', a constraint's aliases (Sample),
    # the library's own keys ('rho_m' in Layer, 't0' ... 'tn' for the total thickness).
    expression = getattr(param, 'dependency_expression', None)
    dependency_map = getattr(param, 'dependency_map', None)
    if not (expression and dependency_map):
        # Simple numerical dependency
        return f'= {param.value}'

    names = {variable: _dependency_display_name(dependency, display_names) for variable, dependency in dependency_map.items()}
    return display_expression(expression, names)


def _dependency_display_name(dependency, display_names: dict) -> str:
    unique_name = getattr(dependency, 'unique_name', None)
    if unique_name is None:
        return str(dependency)
    # A parameter with no row of its own keeps its library name.
    return display_names.get(unique_name) or dependency.display_name


def _is_layer_parameter(param: Parameter, path: list) -> bool:
    """Check if parameter is a layer's own thickness or roughness."""
    if len(path) < 2:
        return False
    owner = path[-2]
    return isinstance(owner, Layer) and (param is owner.thickness or param is owner.roughness)


def _is_magnetism_parameter(path: list) -> bool:
    """Check if parameter belongs to a layer's magnetism (rho_m or theta_m).

    Magnetism sits one level below the layer (Layer -> LayerMagnetism -> param),
    but belongs to the layer just as much, so it is named the same way.
    """
    return len(path) >= 2 and isinstance(path[-2], LayerMagnetism)


def _is_per_layer_parameter(param: Parameter, path: list) -> bool:
    """Per-layer parameters exist once per model and carry the model prefix."""
    return _is_layer_parameter(param, path) or _is_magnetism_parameter(path)


_DERIVED_DESCRIPTIONS = {
    'total_thickness': 'Σ film layer thicknesses',
}

# Table names for parameters whose library name says something else. A
# MaterialMagnetic's rho_m Parameter is named 'magnetic_sld' by the library;
# the table calls it what it is.
_DISPLAY_NAMES = {'magnetic_sld': 'material rho_m'}

# What the 'magnetic' name filter shows.
MAGNETIC_PARAMETER_NAMES = ('rho_m', 'theta_m', 'magnetic_moment', 'magnetic_sld', 'guide_field_angle', 'applied_field')

#: A resolution percentage (FWHM of q) beyond 100 % smears more than the curve spans.
RESOLUTION_LIMITS = (0.0, RESOLUTION_PERCENTAGE_MAX)

#: Parameters whose physical scale is an SLD's, by library name: the window the
#: library opens around a new one is the same.
_SLD_PARAMETER_NAMES = ('sld', 'isld', 'rho_m', 'magnetic_sld')


def physical_range(parameter: Parameter, path, model) -> Tuple[float, float]:
    """The values a parameter can physically take, (-inf, inf) when no rule applies.

    The SLD and scale windows are the library's default limits. Thickness and
    roughness only have to be non-negative: the library's window around them
    (50 % to 200 % of the starting value) is a search range, not physics.
    """
    if parameter is model.scale:
        return SCALE_LIMITS
    if parameter is getattr(model, 'resolution', None):
        return RESOLUTION_LIMITS
    owner = path[-2] if path is not None and len(path) >= 2 else None
    if isinstance(owner, Layer) and (parameter is owner.thickness or parameter is owner.roughness):
        return 0.0, math.inf
    if parameter.display_name in _SLD_PARAMETER_NAMES:
        return SLD_LIMITS
    return -math.inf, math.inf


def _is_unphysical(bound: float, low: float, high: float) -> bool:
    """A finite bound outside [low, high]. An infinite one sets no limit, so it has no value to judge."""
    return math.isfinite(bound) and not low <= bound <= high


_INACTIVE_KNOB_NOTE = 'unused (SLD is fitted directly)'
_UNUSED_MOMENT_NOTE = 'unused (no layer takes ρM from this material)'
_UNUSED_RESOLUTION_NOTE = 'unused (resolution from data)'


def _inactive_note(parameter: Parameter, path, coupled_materials: set[int]):
    """Why a parameter has no effect, or None when it has.

    A density material's knob is unused once its sld/isld are decoupled
    (duck-typed on the owner's ``sld_coupled``: only ``MaterialDensity``
    carries it); a magnetic material's moment is unused while no layer takes
    its rho_m. molecular_weight never appears here: it is a DescriptorNumber,
    so the Parameter tree walk never yields it.
    """
    if path is None or len(path) < 2:
        return None
    owner = path[-2]
    drives_magnetism = id(owner) in coupled_materials
    knobs = inactive_density_knobs(owner, drives_magnetism)
    if getattr(owner, 'sld_coupled', True) is False and parameter.display_name in knobs:
        return _INACTIVE_KNOB_NOTE
    if parameter.display_name == 'magnetic_moment' and id(owner) not in coupled_materials:
        return _UNUSED_MOMENT_NOTE
    return None


def _exclusive_partner(parameter: Parameter, path):
    """The parameter that must not be free together with this one, or None.

    With its nuclear SLD decoupled, a magnetic material's density enters only
    its rho_m, together with the moment: the data constrain their product,
    so fitting both is degenerate.
    """
    if path is None or len(path) < 2:
        return None
    owner = path[-2]
    if getattr(owner, 'magnetic_moment', None) is None or owner.sld_coupled:
        return None
    partners = {'density': owner.magnetic_moment, 'magnetic_moment': owner.density}
    return partners.get(parameter.display_name)


def _is_derived_parameter(parameter: Parameter, model) -> bool:
    """True for the model-owned computed parameters (currently ``Model.total_thickness``)."""
    derived = getattr(type(model), 'total_thickness', None)
    if derived is None:
        return False
    try:
        return model.total_thickness is parameter
    except Exception:  # noqa: BLE001
        return False


def _build_param_object_paths(model) -> dict:
    """Map each parameter's ``unique_name`` to its object chain ``[model, ..., parameter]``.

    The easyscience core keeps no parent->child graph to look this up in. The
    chain reads, e.g.
    ``Model -> Sample -> Assembly -> LayerCollection -> Layer -> [Material ->] Parameter``,
    so the existing index logic (``path[-4]`` for the assembly, ``path[-2]``
    for the immediate parent) keeps working.
    """
    paths: dict[str, list] = {}
    visited: set[int] = {id(model)}

    def _children(obj) -> list:
        # Collections expose their members by iteration, not as attributes.
        if isinstance(obj, MutableSequence):
            return list(obj)
        collections = []
        others = []
        for attr_name in dir(obj):
            if attr_name.startswith('_'):
                continue
            try:
                value = getattr(obj, attr_name)
            except Exception:
                continue
            if isinstance(value, MutableSequence):
                collections.append(value)
            elif isinstance(value, (Parameter, ModelBase)):
                others.append(value)
        # Canonical containers first. Assemblies expose alias properties
        # (``front_layer``/``back_layer`` point into ``layers``) that sort
        # before 'layers' alphabetically; if an alias won the first-found
        # path, the chain would skip the LayerCollection level and the
        # positional lookups (``path[-4]`` = assembly) would resolve to the
        # wrong ancestor, mislabelling superphase/subphase parameters.
        return collections + others

    def _visit(obj, chain: list) -> None:
        for child in _children(obj):
            if isinstance(child, Parameter):
                paths.setdefault(child.unique_name, chain + [child])
            elif isinstance(child, (ModelBase, MutableSequence)) and id(child) not in visited:
                visited.add(id(child))
                _visit(child, chain + [child])

    _visit(model, [model])
    return paths


def _is_experiment_parameter(parameter: Parameter, model) -> bool:
    """True for the model's instrument-side parameters (scale, background, the resolution
    percentage), as opposed to the sample's. ``model.resolution`` is None for a measured
    model resolution, which no parameter is."""
    return parameter is model.scale or parameter is model.background or parameter is getattr(model, 'resolution', None)
