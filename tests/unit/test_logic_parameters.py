import pytest
from easyreflectometry import Project
from easyreflectometry.model import Model
from easyreflectometry.model import ModelCollection
from easyreflectometry.sample import Layer
from easyreflectometry.sample import LayerAreaPerMolecule
from easyreflectometry.sample import LayerMagnetism
from easyreflectometry.sample import Material
from easyreflectometry.sample import MaterialSolvated
from easyreflectometry.sample import Multilayer
from easyreflectometry.sample import RepeatingMultilayer
from easyreflectometry.sample import Sample
from easyscience import global_object

from easyreflectometry_app.Backends.Py.logic import helpers as helpers_module
from easyreflectometry_app.Backends.Py.logic import parameters as parameters_module
from tests.unit.factories import FakeParameter
from tests.unit.factories import make_model
from tests.unit.factories import make_model_collection
from tests.unit.factories import make_parameter
from tests.unit.factories import make_project


class FakeNode:
    """Minimal stand-in for an easyscience ModelBase container in the object tree.

    The new core no longer populates the global_object.map graph, so
    ``_from_parameters_to_list_of_dicts`` walks the model object tree
    instead. These nodes let the tests build that tree from named
    containers (assemblies, materials, ...) holding Parameters and
    sub-collections.
    """

    def __init__(self, name, unique_name, **children):
        self.name = name
        self.unique_name = unique_name
        for key, value in children.items():
            setattr(self, key, value)


class FakeLayerNode(FakeNode):
    """Stand-in for a library ``Layer``: its thickness and roughness are per-layer parameters."""


class FakeMagnetismNode(FakeNode):
    """Stand-in for a library ``LayerMagnetism``."""


def _patch_tree_types(monkeypatch):
    # The traversal uses module-level `Parameter`/`ModelBase` for isinstance
    # checks, and `Layer`/`LayerMagnetism` to classify parameters; point them
    # at the test fakes so the fake tree is walkable.
    monkeypatch.setattr(parameters_module, 'Parameter', FakeParameter)
    monkeypatch.setattr(parameters_module, 'ModelBase', FakeNode)
    monkeypatch.setattr(parameters_module, 'Layer', FakeLayerNode)
    monkeypatch.setattr(parameters_module, 'LayerMagnetism', FakeMagnetismNode)


def test_from_parameters_to_list_of_dicts_marks_decoupled_density_knobs_inactive(monkeypatch):
    _patch_tree_types(monkeypatch)

    density = make_parameter(display_name='density', unique_name='density', value=2.33, free=True, enabled=True)
    # molecular_weight is intentionally absent: in the lib it is a
    # DescriptorNumber (a formula constant), so the Parameter tree walk
    # never yields it. The scattering length stands in as the second knob.
    b_real = make_parameter(display_name='scattering_length_real', unique_name='b_real', value=4.15, free=False, enabled=True)
    thickness = make_parameter(display_name='thickness', unique_name='thickness', value=20.0, free=True, enabled=True)

    def build_model(sld_coupled):
        model = make_model(name='M1', unique_name='m1')
        layer = FakeLayerNode('Layer', 'm1_layer', thickness=thickness, roughness=None)
        assembly = FakeNode('LayerA', 'm1_asm', layers=[layer])
        model.sample = [assembly]
        # Density-material knobs live under the material node, which carries
        # the sld_coupled toggle (duck-typed stand-in for MaterialDensity).
        material = FakeNode('SiDensity', 'm1_mat', density=density, scattering_length_real=b_real)
        material.sld_coupled = sld_coupled
        model.material = material
        return model

    decoupled = parameters_module._from_parameters_to_list_of_dicts(
        [density, b_real, thickness], make_model_collection(build_model(sld_coupled=False))
    )
    rows = {entry['display_name']: entry for entry in decoupled}
    for label in ('SiDensity density', 'SiDensity scattering_length_real'):
        assert rows[label]['kind'] == 'inactive'
        assert rows[label]['fit'] is False
        assert rows[label]['readOnly'] is True
        assert rows[label]['enabled'] is True  # greyed, never filtered out
        assert rows[label]['dependency'] == 'unused (SLD is fitted directly)'
    # Non-knob parameters are untouched.
    assert rows['M1 LayerA thickness']['kind'] == 'parameter'
    assert rows['M1 LayerA thickness']['fit'] is True

    coupled = parameters_module._from_parameters_to_list_of_dicts(
        [density, b_real, thickness], make_model_collection(build_model(sld_coupled=True))
    )
    rows = {entry['display_name']: entry for entry in coupled}
    assert rows['SiDensity density']['kind'] == 'parameter'
    assert rows['SiDensity density']['fit'] is True
    assert rows['SiDensity scattering_length_real']['kind'] == 'parameter'


def test_from_parameters_to_list_of_dicts_prefixes_layers_and_deduplicates_shared_params(monkeypatch):
    _patch_tree_types(monkeypatch)

    scale = make_parameter(display_name='scale', unique_name='scale', value=1.5, free=False, enabled=True)
    thickness = make_parameter(display_name='thickness', unique_name='thickness', value=20.0, free=True, enabled=True)
    dependent = make_parameter(
        display_name='background',
        unique_name='dep',
        value=0.2,
        free=False,
        independent=False,
        dependency_expression='2*a',
        dependency_map={'a': scale},
        enabled=False,
    )

    def build_model(unique_name, name, with_background):
        model = make_model(name=name, unique_name=unique_name)
        # Model -> sample -> assembly -> layers -> layer -> thickness (a layer parameter)
        layer = FakeLayerNode('Layer', f'{unique_name}_layer', thickness=thickness, roughness=None)
        assembly = FakeNode('LayerA', f'{unique_name}_asm', layers=[layer])
        model.sample = [assembly]
        # Non-layer params (scale, background) live under a shared 'Instrument' parent
        instrument = FakeNode('Instrument', f'{unique_name}_instr', scale=scale)
        if with_background:
            instrument.background = dependent
        model.instrument = instrument
        return model

    models = make_model_collection(
        build_model('m1', 'M1', with_background=True),
        build_model('m2', 'M2', with_background=False),
    )

    result = parameters_module._from_parameters_to_list_of_dicts([thickness, scale, dependent], models)

    # The thickness is one object in both models: one row, marked shared and named after
    # its layer alone (#394: the owners' names once drowned the layer's)
    assert [entry['display_name'] for entry in result] == [
        'LayerA thickness',
        'Instrument scale',
        'Instrument background',
    ]
    assert result[1]['dependency'] == ''
    assert result[2]['dependency'] == '2*Instrument scale'
    assert result[2]['enabled'] is False
    assert result[0]['alias'] == 'layera_thickness'
    assert result[0]['sharedBy'] == ['M1', 'M2'] and result[0]['sharedByIndices'] == [0, 1]
    assert result[2]['sharedBy'] == [] and result[1]['followedBy'] == 0
    assert result[0]['modelPrefix'] == result[1]['modelPrefix'] == ''


def test_layer_alias_attributes_do_not_shortcut_the_canonical_path(monkeypatch):
    """Real assemblies expose ``front_layer``/``back_layer`` properties that
    alias into ``layers`` and sort *before* it in ``dir()`` order. The canonical
    Model -> sample -> assembly -> layers -> layer chain must win the recorded
    path; otherwise ``path[-4]`` (expected: the assembly) resolves to the wrong
    ancestor and superphase/subphase parameters get mislabelled."""
    _patch_tree_types(monkeypatch)

    thickness = make_parameter(display_name='thickness', unique_name='thickness', value=20.0, free=True, enabled=True)
    roughness = make_parameter(display_name='roughness', unique_name='roughness', value=3.0, free=True, enabled=True)

    model = make_model(name='M1', unique_name='m1')
    layer = FakeLayerNode('Layer', 'layer', thickness=thickness, roughness=roughness)
    assembly = FakeNode(
        'Superphase', 'asm',
        back_layer=layer,   # alias, sorts before 'layers'
        front_layer=layer,  # alias, sorts before 'layers'
        layers=[layer],     # canonical container
    )
    model.sample = [assembly]
    models = make_model_collection(model)

    result = parameters_module._from_parameters_to_list_of_dicts([thickness, roughness], models)

    assert [entry['display_name'] for entry in result] == [
        'M1 Superphase thickness',
        'M1 Superphase roughness',
    ]
    assert all(entry['group'] == 'Superphase' for entry in result)


def test_from_parameters_to_list_of_dicts_classifies_by_owner_not_by_name(monkeypatch):
    _patch_tree_types(monkeypatch)

    scale = make_parameter(display_name='scale', unique_name='scale')
    background = make_parameter(display_name='background', unique_name='background')
    thickness = make_parameter(display_name='thickness', unique_name='thickness')
    rho_m = make_parameter(display_name='rho_m', unique_name='rho_m')
    # Named like experiment and layer parameters, but owned by a material.
    impostor = make_parameter(display_name='thickness', unique_name='impostor')
    scale_named = make_parameter(display_name='scale', unique_name='scale_named')

    model = make_model(name='M1', unique_name='m1')
    model.scale = scale
    model.background = background
    magnetism = FakeMagnetismNode('EasyLayerMagnetism', 'mag', rho_m=rho_m)
    layer = FakeLayerNode('Layer', 'layer', thickness=thickness, roughness=None, magnetism=magnetism)
    model.sample = [FakeNode('Film', 'asm', layers=[layer])]
    model.material = FakeNode('Background Material', 'mat', thickness=impostor, scale=scale_named)

    result = parameters_module._from_parameters_to_list_of_dicts(
        [scale, background, thickness, rho_m, impostor, scale_named], make_model_collection(model)
    )
    rows = {entry['unique_name']: entry for entry in result}

    assert {name for name, row in rows.items() if row['experiment']} == {'scale', 'background'}
    assert rows['thickness']['display_name'] == 'M1 Film thickness'
    assert rows['rho_m']['display_name'] == 'M1 Film rho_m'
    assert rows['impostor']['display_name'] == 'Background Material thickness'
    assert rows['scale_named']['display_name'] == 'Background Material scale'
    # The Name cell leaves out the model name a per-model layer row starts with (#493)
    assert rows['thickness']['modelPrefix'] == rows['rho_m']['modelPrefix'] == 'M1'
    assert rows['impostor']['modelPrefix'] == rows['scale']['modelPrefix'] == ''


def test_layer_rows_are_named_after_their_layer_and_told_apart(monkeypatch):
    """Issue #394: both layers of a multilayer were named after the assembly, alike."""
    _patch_tree_types(monkeypatch)

    def layer(key, name=None, **magnetism):
        thickness = make_parameter(display_name='thickness', unique_name=f'{key}.thickness')
        node = FakeLayerNode(name or key, f'{key}.layer', thickness=thickness, roughness=None)
        if magnetism:
            node.magnetism = FakeMagnetismNode('EasyLayerMagnetism', f'{key}.magnetism', **magnetism)
        return node

    rho_m = make_parameter(display_name='rho_m', unique_name='film.rho_m')
    superphase = layer('Si')
    oxide, film = layer('SiO2'), layer('Film', rho_m=rho_m)
    twin_a, twin_b = layer('twin1', 'Si Layer'), layer('twin2', 'Si Layer')
    dup_a, dup_b = layer('A'), layer('B')
    model = make_model(name='M1', unique_name='m1')
    model.sample = [
        FakeNode('Superphase', 'asm1', layers=[superphase]),
        FakeNode('Oxide and film', 'asm2', layers=[oxide, film]),
        FakeNode('Twins', 'asm3', layers=[twin_a, twin_b]),
        FakeNode('Spare', 'asm4', layers=[dup_a]),
        FakeNode('Spare', 'asm5', layers=[dup_b]),
    ]
    layers = [superphase, oxide, film, twin_a, twin_b, dup_a, dup_b]
    parameters = [node.thickness for node in layers] + [rho_m]

    rows = parameters_module._from_parameters_to_list_of_dicts(parameters, make_model_collection(model))
    by_name = {row['unique_name']: row for row in rows}

    # Alone in its assembly, a layer goes by the assembly's name (renamed with it in the
    # Model Editor); in a multilayer, by its own. The assembly still groups them.
    assert by_name['Si.thickness']['display_name'] == 'M1 Superphase thickness'
    assert by_name['SiO2.thickness']['display_name'] == 'M1 SiO2 thickness'
    assert by_name['Film.thickness']['display_name'] == 'M1 Film thickness'
    assert by_name['film.rho_m']['display_name'] == 'M1 Film rho_m'
    assert {by_name[name]['group'] for name in ('SiO2.thickness', 'Film.thickness', 'film.rho_m')} == {'Oxide and film'}
    # Layers named alike go by position, as the Model Editor numbers them
    assert by_name['twin1.thickness']['display_name'] == 'M1 Twins layer 1 thickness'
    assert by_name['twin2.thickness']['display_name'] == 'M1 Twins layer 2 thickness'
    # Assemblies named alike: numbered, and so are their aliases
    assert [by_name['A.thickness']['display_name'], by_name['B.thickness']['display_name']] == [
        'M1 Spare thickness (1)',
        'M1 Spare thickness (2)',
    ]
    assert [by_name['A.thickness']['alias'], by_name['B.thickness']['alias']] == [
        'm1_spare_thickness_1',
        'm1_spare_thickness_2',
    ]
    assert len({row['display_name'] for row in rows}) == len(rows)


def test_parameters_filtering_metadata_and_current_parameter_updates(monkeypatch):
    monkeypatch.setattr(parameters_module, 'count_free_parameters', lambda project: 2)
    monkeypatch.setattr(parameters_module, 'count_fixed_parameters', lambda project: 1)
    project = make_project()
    logic = parameters_module.Parameters(project)
    free_parameter = make_parameter(display_name='Scale', unique_name='scale', value=1.0, minimum=0.0, maximum=2.0, free=True)
    fixed_parameter = make_parameter(
        display_name='Thickness', unique_name='layer.thickness', value=10.0, minimum=1.0, maximum=50.0
    )
    mocked_parameters = [
        {
            'name': 'Instrument scale',
            'display_name': 'Instrument scale',
            'group': 'Instrument',
            'unique_name': 'scale',
            'fit': True,
            'enabled': True,
            'independent': True,
            'alias': 'instrument_scale',
            'object': free_parameter,
        },
        {
            'name': 'Layer thickness',
            'display_name': 'Layer thickness',
            'group': 'Layer',
            'unique_name': 'layer.thickness',
            'fit': False,
            'enabled': True,
            'independent': False,
            'alias': 'layer_thickness',
            'object': fixed_parameter,
        },
        {
            'name': 'Hidden background',
            'display_name': 'Hidden background',
            'group': 'Experiment',
            'unique_name': 'background',
            'fit': False,
            'enabled': False,
            'independent': True,
            'alias': 'hidden_background',
            'object': make_parameter(display_name='Background', unique_name='background'),
        },
    ]
    monkeypatch.setattr(logic, 'all_parameters', lambda: mocked_parameters)

    assert logic.as_status_string == '3 (2 free, 1 fixed)'
    assert logic.set_name_filter_criteria(' scale ') is True
    assert [entry['display_name'] for entry in logic.parameters] == ['Instrument scale']
    assert logic.set_variability_filter_criteria('fixed') is True
    logic.set_name_filter_criteria('')
    # The only fixed row is constrained (dependent): not active, so 'fixed' hides it
    assert [entry['display_name'] for entry in logic.parameters] == []
    assert logic.set_variability_filter_criteria('all') is True
    assert [entry['display_name'] for entry in logic.parameters] == ['Instrument scale', 'Layer thickness']

    metadata = logic.constraint_metadata()
    assert metadata == [
        {
            'alias': 'hidden_background',
            'displayName': 'Hidden background',
            'group': 'Experiment',
            'independent': True,
            'kind': 'parameter',
        },
        {
            'alias': 'instrument_scale',
            'displayName': 'Instrument scale',
            'group': 'Instrument',
            'independent': True,
            'kind': 'parameter',
        },
        {
            'alias': 'layer_thickness',
            'displayName': 'Layer thickness',
            'group': 'Layer',
            'independent': False,
            'kind': 'parameter',
        },
    ]

    logic.set_variability_filter_criteria('all')
    logic.set_current_index(0)
    assert logic.set_current_parameter_value('1.5') is True
    assert logic.set_current_parameter_min('0.2') is True
    assert logic.set_current_parameter_max('3.2') is True
    assert logic.set_current_parameter_fit(False) is True
    assert free_parameter.value == 1.5
    assert free_parameter.min == 0.2
    assert free_parameter.max == 3.2
    assert free_parameter.free is False


def test_set_current_parameter_fit_refuses_inactive_row(monkeypatch):
    """An inactive density knob must not be tickable into the fit through
    any caller, QML checkbox or not — same class of bug the Select-All skip
    fixed for the fittables table."""
    project = make_project()
    logic = parameters_module.Parameters(project)
    inactive_parameter = make_parameter(display_name='Density', unique_name='density', value=2.33, free=False)
    mocked_parameters = [
        {
            'display_name': 'SiDensity density',
            'unique_name': 'density',
            'kind': 'inactive',
            'enabled': True,
            'object': inactive_parameter,
        },
    ]
    monkeypatch.setattr(logic, 'all_parameters', lambda: mocked_parameters)

    logic.set_current_index(0)
    assert logic.set_current_parameter_fit(True) is False
    assert inactive_parameter.free is False


def test_from_parameters_to_list_of_dicts_handles_alias_edge_cases_and_fallbacks(monkeypatch):
    _patch_tree_types(monkeypatch)

    param1 = make_parameter(display_name='Same Name', unique_name='p1')
    param2 = make_parameter(display_name='Same Name', unique_name='p2')
    reserved = make_parameter(display_name='np', unique_name='reserved')
    numeric = make_parameter(display_name='456', unique_name='numeric')
    empty = make_parameter(display_name='!!!', unique_name='empty')
    dep_other = make_parameter(
        display_name='dep',
        unique_name='dep_other',
        independent=False,
        dependency_expression='a+1',
        dependency_map={'a': 'external'},
    )
    no_enabled = make_parameter(display_name='visible', unique_name='no_enabled', value=2.0)
    del no_enabled.enabled  # exercise the missing-`enabled` fallback (-> True)

    model = make_model(name='M1', unique_name='m1')
    # Each parameter sits under a named container so its display name and
    # alias derive from `<parent name> <parameter name>`.
    model.groups = [
        FakeNode('Same Group', 'sg', p1=param1, p2=param2),
        FakeNode('Reserved', 'res', r=reserved),
        FakeNode('123', 'num', n=numeric),
        FakeNode('', 'empty_parent', e=empty),
        FakeNode('DepGroup', 'depg', d=dep_other),
        FakeNode('Visible', 'vis', v=no_enabled),
    ]
    models = make_model_collection(model)

    result = parameters_module._from_parameters_to_list_of_dicts(
        [param1, param2, reserved, numeric, empty, dep_other, no_enabled],
        models,
    )

    aliases = [entry['alias'] for entry in result]
    assert aliases[0] == 'same_group_same_name'
    assert aliases[1] == 'same_group_same_name_1'
    assert aliases[2] == 'reserved_np'
    assert aliases[3] == 'p_123_456'
    assert result[4]['display_name'].endswith('!!!')
    assert aliases[4] == 'param'
    assert result[5]['dependency'] == 'external+1'
    assert result[6]['enabled'] is True


def _dependency_row(monkeypatch, expression, dependency_map, **sources):
    """The 'dependency' text of a dependent parameter whose variables are the `sources`."""
    _patch_tree_types(monkeypatch)
    dependent = make_parameter(
        display_name='background',
        unique_name='dep',
        independent=False,
        dependency_expression=expression,
        dependency_map=dependency_map,
    )
    model = make_model(name='M1', unique_name='m1')
    model.instrument = FakeNode('Instrument', 'instr', background=dependent, **sources)
    result = parameters_module._from_parameters_to_list_of_dicts([*sources.values(), dependent], make_model_collection(model))
    return result[-1]['dependency']


def test_dependency_text_replaces_the_variable_not_every_letter(monkeypatch):
    """Issue #365: 'max(a, 0)' read 'mInstrument scalex(Instrument scale, 0)'."""
    scale = make_parameter(display_name='scale', unique_name='scale')

    text = _dependency_row(monkeypatch, 'max(a, 0) + abs(a)', {'a': scale}, scale=scale)

    assert text == 'max(Instrument scale, 0) + abs(Instrument scale)'


def test_dependency_text_shows_variables_with_any_name(monkeypatch):
    """Issue #365: keys other than 'a' (aliases, 'rho_m', 't0'...) fell back to '= value'."""
    scale = make_parameter(display_name='scale', unique_name='scale')
    offset = make_parameter(display_name='offset', unique_name='offset')

    text = _dependency_row(monkeypatch, 't0 * rho_m + t0', {'t0': scale, 'rho_m': offset}, scale=scale, offset=offset)

    assert text == 'Instrument scale * Instrument offset + Instrument scale'


def test_dependency_text_names_another_models_parameter_as_the_table_does(monkeypatch):
    """Issue #366: a leader in another model (a linked contrast) read as its bare name, 'thickness'."""
    _patch_tree_types(monkeypatch)
    leader = make_parameter(display_name='thickness', unique_name='t1')
    follower = make_parameter(
        display_name='thickness',
        unique_name='t2',
        independent=False,
        dependency_expression='a + 2 * b',
        dependency_map={'a': leader, 'b': make_parameter(display_name='offset', unique_name='no_row')},
    )

    def build_model(unique_name, name, thickness):
        model = make_model(name=name, unique_name=unique_name)
        layer = FakeLayerNode('Layer', f'{unique_name}_layer', thickness=thickness, roughness=None)
        model.sample = [FakeNode('LayerA', f'{unique_name}_asm', layers=[layer])]
        return model

    models = make_model_collection(build_model('m1', 'M1', leader), build_model('m2', 'M2', follower))

    rows = parameters_module._from_parameters_to_list_of_dicts([leader, follower], models)

    assert [row['display_name'] for row in rows] == ['M1 LayerA thickness', 'M2 LayerA thickness']
    # The leader as the table names it, model prefix included; a parameter with no row by its own name.
    assert rows[1]['dependency'] == 'M1 LayerA thickness + 2 * offset'
    assert rows[0]['dependency'] == ''


def test_display_expression_replaces_each_variable_once():
    # 'a' -> 'b', then 'b' -> 'a' again would be a sequential replacement; one pass swaps them.
    assert helpers_module.display_expression('a - b + ab', {'a': 'b', 'b': 'a', 'ab': 'x y'}) == 'b - a + x y'
    # An empty display name leaves its variable as it is.
    assert helpers_module.display_expression('2*a', {'a': ''}) == '2*a'


def _filter_row(name, display_name, group, unique_name, alias, fit, experiment=False, kind='parameter', independent=True):
    """A parameter row as ``all_parameters`` returns it, with only the keys the filters read."""
    return {
        'name': name,
        'display_name': display_name,
        'group': group,
        'unique_name': unique_name,
        'fit': fit,
        'enabled': True,
        'independent': independent,
        'kind': kind,
        'alias': alias,
        'object': object(),
        'experiment': experiment,
    }


def _mixed_activity_rows():
    return [
        _filter_row('M1 Film thickness', 'M1 Film thickness', 'Film', 'film.t', 'm1_film_thickness', fit=True),
        _filter_row('M1 Film roughness', 'M1 Film roughness', 'Film', 'film.r', 'm1_film_roughness', fit=False),
        # Constrained: takes its value from another parameter
        _filter_row('M1 Cap thickness', 'M1 Cap thickness', 'Cap', 'cap.t', 'm1_cap_thickness', fit=False, independent=False),
        # Derived: computed from the layers
        _filter_row(
            'M1 total_thickness', 'M1 total_thickness', 'M1', 'total', 'm1_total', fit=False, kind='derived', independent=False
        ),
        # A decoupled density material's unused knob
        _filter_row('Si density', 'Si density', 'Si', 'si.density', 'si_density', fit=False, kind='inactive'),
        _filter_row('Scale', 'Scale', 'M1', 'scale', 'scale', fit=True, experiment=True),
    ]


def test_variability_filter_defaults_to_active_and_hides_greyed_rows(monkeypatch):
    logic = parameters_module.Parameters(make_project())
    monkeypatch.setattr(logic, 'all_parameters', _mixed_activity_rows)

    assert logic.variability_filter_criteria == 'active'
    assert [entry['name'] for entry in logic.parameters] == ['M1 Film thickness', 'M1 Film roughness', 'Scale']

    assert logic.set_variability_filter_criteria('all') is True
    assert len(logic.parameters) == 6

    # Free and fixed are subsets of the active rows
    logic.set_variability_filter_criteria('free')
    assert [entry['name'] for entry in logic.parameters] == ['M1 Film thickness', 'Scale']
    logic.set_variability_filter_criteria('fixed')
    assert [entry['name'] for entry in logic.parameters] == ['M1 Film roughness']


def test_variability_counts_ignore_name_filter_and_name_counts_follow_variability(monkeypatch):
    logic = parameters_module.Parameters(make_project())
    monkeypatch.setattr(logic, 'all_parameters', _mixed_activity_rows)
    logic.set_name_filter_criteria('zzz')

    assert logic.variability_counts() == {'active': 3, 'all': 6, 'free': 2, 'fixed': 1}

    model_rows = [row for row in _mixed_activity_rows() if not row['experiment']]
    assert logic.count_rows_matching_variability(model_rows) == 2
    logic.set_variability_filter_criteria('all')
    assert logic.count_rows_matching_variability(model_rows) == 5


def test_parameters_special_filters_and_invalid_variability_normalization(monkeypatch):
    project = make_project()
    logic = parameters_module.Parameters(project)
    mocked_parameters = [
        _filter_row('Cell length a', 'Cell length a', 'cell', 'cell.a', 'cell_a', fit=True),
        _filter_row('Atom site x', 'Atom site x', 'atom_site', 'atom_site.x', 'atom_site_x', fit=False),
        _filter_row('Biso', 'adp b_iso', 'thermal', 'b_iso', 'b_iso', fit=False),
        _filter_row('Instrument scale', 'Instrument scale', 'instrument', 'scale', 'scale', fit=True, experiment=True),
        _filter_row('Layer thickness', 'Layer thickness', 'layer', 'layer.thickness', 'thickness', fit=True),
    ]
    monkeypatch.setattr(logic, 'all_parameters', lambda: mocked_parameters)

    assert logic.set_variability_filter_criteria('INVALID') is False
    assert logic.variability_filter_criteria == 'active'

    logic.set_name_filter_criteria('model')
    assert [entry['display_name'] for entry in logic.parameters] == [
        'Cell length a', 'Atom site x', 'adp b_iso', 'Layer thickness',
    ]

    logic.set_name_filter_criteria('experiment')
    assert [entry['display_name'] for entry in logic.parameters] == ['Instrument scale']

    # Any other word is a plain text match.
    logic.set_name_filter_criteria('atom_site')
    assert [entry['display_name'] for entry in logic.parameters] == ['Atom site x']


def test_parameter_current_selection_edge_cases(monkeypatch):
    project = make_project()
    logic = parameters_module.Parameters(project)
    parameter = make_parameter(display_name='Scale', unique_name='scale', value=1.0, free=True)
    monkeypatch.setattr(
        logic,
        'all_parameters',
        lambda: [
            {
                'name': 'Scale',
                'display_name': 'Scale',
                'group': 'Instrument',
                'unique_name': 'scale',
                'fit': True,
                'enabled': True,
                'independent': True,
                'alias': 'scale',
                'object': parameter,
            }
        ],
    )

    assert logic.set_current_index(0) is False
    assert logic.set_current_index(5) is True
    assert logic.set_current_parameter_value('2.0') is False
    assert logic.set_current_parameter_min('0.2') is False
    assert logic.set_current_parameter_max('4.0') is False

    logic.set_current_index(0)
    assert logic.set_current_parameter_fit(True) is False


@pytest.fixture
def clear_global_map():
    global_object.registry.clear()
    yield
    global_object.registry.clear()


def test_row_category_by_owner(clear_global_map):
    iron = Material(sld=8.0, isld=0.0, name='Fe')
    solvated = MaterialSolvated(
        material=Material(sld=1.0, isld=0.0, name='Polymer'),
        solvent=Material(sld=6.0, isld=0.0, name='D2O'),
        solvent_fraction=0.2,
        name='Wet polymer',
    )
    magnetic_layer = Layer(material=iron, thickness=80, roughness=2, magnetism=LayerMagnetism(rho_m=4.0), name='Fe layer')
    sample = Sample(
        Multilayer([magnetic_layer], name='Magnetic'),
        RepeatingMultilayer([Layer(material=solvated, thickness=20, roughness=3, name='Wet')], repetitions=3, name='Stack'),
        Multilayer([LayerAreaPerMolecule(name='Heads')], name='Lipid'),
    )
    project = Project()
    project.calculator = 'refl1d'  # the default engine has no magnetism
    project.models = ModelCollection(Model(sample=sample, name='M'))

    rows = parameters_module._from_parameters_to_list_of_dicts(project.parameters, project.models)

    model = project.models[0]
    by_parameter = {id(row['object']): row['category'] for row in rows}
    assert by_parameter[id(model.scale)] == by_parameter[id(model.background)] == 'experiment'
    assert by_parameter[id(model.guide_field_angle)] == by_parameter[id(model.applied_field)] == 'experiment'
    assert by_parameter[id(model.total_thickness)] == 'layer'
    categories = {}
    for row in rows:
        categories.setdefault(row['object'].display_name, set()).add(row['category'])
    expected = {
        'scale': 'experiment',
        'background': 'experiment',
        'resolution': 'experiment',
        'guide_field_angle': 'experiment',
        'applied_field': 'experiment',
        'sld': 'material',
        'isld': 'material',
        'solvent_fraction': 'material',
        'thickness': 'layer',
        'roughness': 'layer',
        'rho_m': 'layer',
        'theta_m': 'layer',
        'area_per_molecule': 'layer',
        'repetitions': 'layer',
        'total_thickness': 'layer',
    }
    assert categories == {name: {category} for name, category in expected.items()}
    assert {(row['modelIndex'], row['modelKey'], row['modelName']) for row in rows} == {(0, model.unique_name, 'M')}


def _grouped_row(name, category, model_index=0, shared=False, fit=False, independent=True):
    row = _filter_row(name, name, '', name, name, fit, experiment=category == 'experiment', independent=independent)
    row['object'] = make_parameter(display_name=name, unique_name=name, value=1.0, free=fit)
    row.update(
        category=category,
        modelIndex=model_index,
        modelKey=f'model_{model_index}',
        modelName=f'M{model_index + 1}',
        sharedBy=['M1', 'M2'] if shared else [],
    )
    return row


def _grouped_logic(monkeypatch):
    """`Parameters` over the interleaved rows of two models."""
    logic = parameters_module.Parameters(make_project())
    rows = [
        _grouped_row('scale1', 'experiment', fit=True),
        _grouped_row('sld', 'material', shared=True, fit=True),
        _grouped_row('film', 'layer', shared=True),
        _grouped_row('sub1', 'layer', fit=True),
        _grouped_row('scale2', 'experiment', model_index=1),
        _grouped_row('water2', 'material', model_index=1),
        _grouped_row('sub2', 'layer', model_index=1),
    ]
    monkeypatch.setattr(logic, 'all_parameters', lambda: rows)
    return logic


FLAT = ['scale1', 'sld', 'film', 'sub1', 'scale2', 'water2', 'sub2']
BY_TYPE = ['film', 'sub1', 'sub2', 'sld', 'water2', 'scale1', 'scale2']


def _names(logic):
    return [row['name'] for row in logic.parameters]


def _table(logic):
    """The display rows, a header as (title, count, freeCount, collapsed), a parameter by name."""
    parameters = logic.parameters
    return [
        (row['title'], row['count'], row['freeCount'], row['collapsed'])
        if row['rowType'] == 'section'
        else parameters[row['parameterIndex']]['name']
        for row in logic.table_rows(parameters)
    ]


def test_group_by_type_orders_layers_materials_experiment(monkeypatch):
    logic = _grouped_logic(monkeypatch)
    assert logic.group_by == 'none'
    assert _names(logic) == FLAT

    assert logic.set_group_by('type') is True
    assert _names(logic) == BY_TYPE


def test_group_by_model_puts_shared_rows_first_and_omits_shared_for_one_model(monkeypatch):
    logic = _grouped_logic(monkeypatch)
    logic.set_group_by('model')
    assert _table(logic) == [
        ('Shared', 2, 1, False),
        'sld',
        'film',
        ('M1', 2, 2, False),
        'scale1',
        'sub1',
        ('M2', 3, 0, False),
        'scale2',
        'water2',
        'sub2',
    ]

    monkeypatch.setattr(logic, 'all_parameters', lambda: [_grouped_row('scale', 'experiment'), _grouped_row('film', 'layer')])
    assert _table(logic) == [('M1', 2, 0, False), 'scale', 'film']


def test_group_by_none_keeps_flat_order_and_has_no_sections(monkeypatch):
    logic = _grouped_logic(monkeypatch)
    logic.set_group_by('type')
    logic.toggle_section('type:layer')
    logic.set_group_by('none')
    assert _names(logic) == _table(logic) == FLAT


def test_grouping_does_not_change_all_parameters_or_aliases(clear_global_map):
    project = Project()
    project.default_model()
    logic = parameters_module.Parameters(project)
    before = [(row['unique_name'], row['alias']) for row in logic.all_parameters()]
    assert before
    for group_by in ('type', 'model', 'none'):
        logic.set_group_by(group_by)
        assert [(row['unique_name'], row['alias']) for row in logic.all_parameters()] == before


def test_table_rows_counts_and_skips_filtered_out_sections(monkeypatch):
    logic = _grouped_logic(monkeypatch)
    logic.set_group_by('type')
    assert _table(logic) == [
        ('Layers', 3, 1, False),
        'film',
        'sub1',
        'sub2',
        ('Materials', 2, 1, False),
        'sld',
        'water2',
        ('Experiment', 2, 1, False),
        'scale1',
        'scale2',
    ]
    logic.set_name_filter_criteria('sub')
    assert _table(logic) == [('Layers', 2, 1, False), 'sub1', 'sub2']
    logic.set_name_filter_criteria('nothing')
    assert _table(logic) == []


def test_section_free_count_leaves_out_constrained_rows(monkeypatch):
    # The core leaves a constrained parameter `free`, though it is not fitted
    logic = _grouped_logic(monkeypatch)
    logic.set_group_by('type')
    logic.set_variability_filter_criteria('all')
    rows = logic.parameters
    tied = next(row for row in rows if row['fit'] and row['category'] == 'layer')
    tied['independent'] = False
    assert logic.table_rows(rows)[0]['freeCount'] == 0


def test_set_all_fit_does_not_tick_back_an_exclusive_partner():
    first = make_parameter(display_name='first', unique_name='first', free=True)
    second = make_parameter(display_name='second', unique_name='second', free=False)
    rows = [
        {'object': second, 'fit': False, 'exclusive_with': first},
        {'object': first, 'fit': True, 'exclusive_with': second},
    ]
    logic = parameters_module.Parameters(make_project())
    assert logic.set_all_fit(rows, True) is True
    assert (first.free, second.free) == (False, True)


def test_toggle_section_hides_and_restores_rows(monkeypatch):
    logic = _grouped_logic(monkeypatch)
    logic.set_group_by('type')
    expanded = _table(logic)

    logic.toggle_section('type:layer')
    assert _table(logic) == [('Layers', 3, 1, True)] + expanded[4:]
    assert _names(logic) == BY_TYPE

    logic.toggle_section('type:layer')
    assert _table(logic) == expanded


def test_collapsed_sections_survive_filter_and_grouping_changes(monkeypatch):
    logic = _grouped_logic(monkeypatch)
    logic.set_group_by('type')
    logic.toggle_section('type:layer')
    logic.set_name_filter_criteria('sub')
    assert _table(logic) == [('Layers', 2, 1, True)]
    logic.set_name_filter_criteria('')

    logic.set_group_by('model')
    assert not any(row[3] for row in _table(logic) if isinstance(row, tuple))
    logic.toggle_section('model:model_1')
    assert _table(logic)[-1] == ('M2', 3, 0, True)

    logic.set_group_by('type')
    assert _table(logic)[:2] == [('Layers', 3, 1, True), ('Materials', 2, 1, False)]

    logic.expand_all_sections()


def test_set_group_by_normalises_and_reports_change(monkeypatch):
    logic = _grouped_logic(monkeypatch)
    assert logic.set_group_by(' Model ') is True
    assert logic.group_by == 'model'
    assert logic.set_group_by('model') is False
    assert logic.set_group_by('colour') is True
    assert logic.group_by == 'none'
    assert logic.set_group_by(None) is False

    logic.set_current_index(FLAT.index('sub2'))
    logic.set_group_by('type')
    assert logic.current_index() == BY_TYPE.index('sub2')
    logic.set_group_by('none')
    assert logic.current_index() == FLAT.index('sub2')
    logic.set_current_index(-1)
    logic.set_group_by('type')
    assert logic.current_index() == 0


def test_current_index_leaves_a_collapsed_section(monkeypatch):
    logic = _grouped_logic(monkeypatch)
    logic.set_group_by('type')
    logic.set_current_index(BY_TYPE.index('sub1'))
    assert logic.normalise_current_index(logic.parameters) is False

    logic.toggle_section('type:layer')
    assert logic.normalise_current_index(logic.parameters) is True
    assert logic.current_index() == BY_TYPE.index('sld')

    logic.toggle_section('type:material')
    logic.toggle_section('type:experiment')
    assert logic.normalise_current_index(logic.parameters) is True
    assert logic.current_index() == -1
    assert logic.set_current_parameter_value('2') is False
    assert logic.set_current_parameter_min('0.5') is False
    assert logic.set_current_parameter_max('3') is False
    assert logic.set_current_parameter_fit(True) is False
    assert logic.set_current_parameter_fit(False) is False

    logic.toggle_section('type:experiment')
    assert logic.normalise_current_index(logic.parameters) is True
    assert logic.current_index() == BY_TYPE.index('scale1')

    # Past the end, with that row visible; an empty list
    logic.set_current_index(50)
    assert logic.normalise_current_index(logic.parameters) is True
    assert logic.current_index() == len(BY_TYPE) - 1
    assert logic.normalise_current_index([]) is True
    assert logic.current_index() == 0

    # Without grouping nothing is collapsed
    logic.set_group_by('none')
    logic.set_current_index(FLAT.index('film'))
    assert logic.normalise_current_index(logic.parameters) is False


def test_alias_setters_reach_rows_in_collapsed_sections(monkeypatch):
    logic = _grouped_logic(monkeypatch)
    logic.set_group_by('type')
    logic.toggle_section('type:layer')
    film = next(row['object'] for row in logic.all_parameters() if row['name'] == 'film')

    assert logic.set_parameter_value('film', '2.5') is True
    assert logic.set_parameter_fit('film', True) is True
    assert (film.value, film.free) == (2.5, True)
