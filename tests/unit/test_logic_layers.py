from easyreflectometry_app.Backends.Py.logic import layers as layers_module
from tests.unit.factories import FakeLayerAreaPerMolecule
from tests.unit.factories import FakeLayerMagnetism
from tests.unit.factories import make_assembly
from tests.unit.factories import make_layer
from tests.unit.factories import make_layer_collection
from tests.unit.factories import make_material
from tests.unit.factories import make_material_collection
from tests.unit.factories import make_model
from tests.unit.factories import make_model_collection
from tests.unit.factories import make_project
from tests.unit.factories import make_sample


def test_from_layers_collection_to_list_of_dicts_mirrors_parameter_enablement(monkeypatch):
    monkeypatch.setattr(layers_module, 'LayerAreaPerMolecule', FakeLayerAreaPerMolecule)
    layer = FakeLayerAreaPerMolecule(
        name='Headgroup',
        material=make_material('Tail Material'),
        thickness=12.0,
        roughness=3.0,
        solvent=make_material('Water'),
        area_per_molecule=44.0,
        solvent_fraction=0.35,
        molecular_formula='C12H25',
    )

    regular = layers_module._from_layers_collection_to_list_of_dicts(make_layer_collection(layer))
    assert regular[0]['thickness_enabled'] is True
    assert regular[0]['roughness_enabled'] is True
    assert regular[0]['formula'] == 'C12H25'
    assert regular[0]['apm'] == '44.0'
    assert regular[0]['solvent'] == 'Water'
    assert regular[0]['solvation'] == '0.35'

    layer.thickness.enabled = False
    layer.roughness.enabled = False
    superphase = layers_module._from_layers_collection_to_list_of_dicts(make_layer_collection(layer))
    assert superphase[0]['thickness_enabled'] is False
    assert superphase[0]['roughness_enabled'] is False

    layer.roughness.enabled = True
    subphase = layers_module._from_layers_collection_to_list_of_dicts(make_layer_collection(layer))
    assert subphase[0]['thickness_enabled'] is False
    assert subphase[0]['roughness_enabled'] is True


def test_surfactant_rows_of_a_real_layer_show_numbers():
    """The fakes above mirror the library; this pins the library itself. Since Core 3.0
    area_per_molecule and solvent_fraction are Parameters, and a row holding their repr
    showed "--" in the Surfactant table."""
    from easyreflectometry.sample import SurfactantLayer

    surfactant = SurfactantLayer()
    surfactant.head_layer.area_per_molecule = 52.5
    surfactant.head_layer.solvent_fraction = 0.3

    head = layers_module._from_layers_collection_to_list_of_dicts(surfactant.layers)[1]

    assert float(head['apm']) == 52.5
    assert float(head['solvation']) == 0.3


def test_from_layers_collection_to_list_of_dicts_gives_plain_layers_no_apm_placeholders():
    layer = make_layer(name='Film', material=make_material('Si'))

    row = layers_module._from_layers_collection_to_list_of_dicts(make_layer_collection(layer))[0]

    assert set(row) == {'label', 'roughness', 'thickness', 'material', 'thickness_enabled', 'roughness_enabled'}


def test_layers_add_new_creates_si_material_when_missing():
    materials = make_material_collection(make_material('Air'), make_material('D2O'))
    sample = make_sample(
        make_assembly(name='Top'),
        make_assembly(name='Middle'),
        make_assembly(name='Bottom'),
    )
    model = make_model(sample=sample)
    project = make_project(materials=materials, models=make_model_collection(model))
    project.current_assembly_index = 1
    logic = layers_module.Layers(project)

    assert logic.add_new() is True

    assert [material.name for material in project._materials] == ['Air', 'D2O', 'Si']
    assert logic._layers[-1].material.name == 'Si'
    assert logic._layers[-1].name == 'Si Layer'

    assert logic.add_new() is False  # Si exists now and is reused
    assert [material.name for material in project._materials] == ['Air', 'D2O', 'Si']


def test_layers_move_duplicate_and_setters_update_current_layer():
    materials = make_material_collection(make_material('Air'), make_material('Si'))
    sample = make_sample(
        make_assembly(name='Top', layers=[make_layer(name='Top Layer', material=materials[0])]),
        make_assembly(
            name='Middle',
            layers=[
                make_layer(name='Layer A', material=materials[0], thickness=10.0, roughness=2.0),
                make_layer(name='Layer B', material=materials[1], thickness=20.0, roughness=4.0),
            ],
        ),
        make_assembly(name='Bottom', layers=[make_layer(name='Bottom Layer', material=materials[1])]),
    )
    model = make_model(sample=sample)
    project = make_project(materials=materials, models=make_model_collection(model))
    project.current_assembly_index = 1
    project.current_layer_index = 1
    logic = layers_module.Layers(project)

    assert logic.set_name_at_current_index('Renamed') is True
    assert logic.set_thickness_at_current_index(25.0) is True
    assert logic.set_roughness_at_current_index(5.0) is True
    assert logic.set_material_at_current_index(0) is True
    assert logic._layers[1].name == 'Air Layer'
    assert logic.set_material_at_current_index(0) is False

    logic.duplicate_selected()
    assert len(logic._layers) == 3

    logic.move_selected_up()
    assert project.current_layer_index == 0

    logic.move_selected_down()
    assert project.current_layer_index == 1

    logic.remove_at_index(2)
    assert len(logic._layers) == 2


def test_layers_index_based_setters_update_target_row_even_when_current_index_differs(monkeypatch):
    monkeypatch.setattr(layers_module, 'LayerAreaPerMolecule', FakeLayerAreaPerMolecule)

    air = make_material('Air')
    si = make_material('Si')
    d2o = make_material('D2O')
    materials = make_material_collection(air, si, d2o)

    surfactant_layer = FakeLayerAreaPerMolecule(
        name='Headgroup',
        material=air,
        thickness=11.0,
        roughness=2.0,
        solvent=d2o,
        area_per_molecule=44.0,
        solvent_fraction=0.35,
        molecular_formula='C12H25',
    )

    sample = make_sample(
        make_assembly(name='Top', layers=[make_layer(name='Top Layer', material=air)]),
        make_assembly(
            name='Middle',
            layers=[
                make_layer(name='Layer A', material=air, thickness=10.0, roughness=1.0),
                surfactant_layer,
            ],
        ),
        make_assembly(name='Bottom', layers=[make_layer(name='Bottom Layer', material=si)]),
    )
    model = make_model(sample=sample)
    project = make_project(materials=materials, models=make_model_collection(model))
    project.current_assembly_index = 1
    project.current_layer_index = 1
    logic = layers_module.Layers(project)

    assert logic.set_thickness_at_index(0, 15.0) is True
    assert logic._layers[0].thickness.value == 15.0
    assert logic._layers[1].thickness.value == 11.0

    assert logic.set_roughness_at_index(0, 3.5) is True
    assert logic._layers[0].roughness.value == 3.5
    assert logic._layers[1].roughness.value == 2.0

    assert logic.set_material_at_index(0, 1) is True
    assert logic._layers[0].material.name == 'Si'
    assert logic._layers[0].name == 'Si Layer'
    assert logic._layers[1].material.name == 'Air'

    assert logic.set_formula_at_index(1, 'C10H21') is True
    assert logic._layers[1].molecular_formula == 'C10H21'

    assert logic.set_solvation_at_index(1, 0.5) is True
    assert logic._layers[1].solvent_fraction.value == 0.5

    assert logic.set_apm_at_index(1, 55.0) is True
    assert logic._layers[1].area_per_molecule.value == 55.0

    assert logic.set_solvent_at_index(1, 0) is True
    assert logic._layers[1].solvent.name == 'Air'


def test_layers_index_based_setters_ignore_invalid_indices():
    air = make_material('Air')
    si = make_material('Si')
    materials = make_material_collection(air, si)
    sample = make_sample(
        make_assembly(name='Top', layers=[make_layer(name='Top Layer', material=air)]),
        make_assembly(name='Middle', layers=[make_layer(name='Layer A', material=air, thickness=10.0, roughness=1.0)]),
        make_assembly(name='Bottom', layers=[make_layer(name='Bottom Layer', material=si)]),
    )
    model = make_model(sample=sample)
    project = make_project(materials=materials, models=make_model_collection(model))
    project.current_assembly_index = 1
    logic = layers_module.Layers(project)

    assert logic.set_material_at_index(3, 1) is False
    assert logic.set_material_at_index(0, 5) is False
    assert logic.set_solvent_at_index(2, 0) is False
    assert logic.set_thickness_at_index(4, 12.0) is False

    assert logic._layers[0].material.name == 'Air'
    assert logic._layers[0].thickness.value == 10.0


# The moment compass (spin-direction design A5/A6): phi is reported per row and
# set back through the guide-field convention, which never appears in QML.


def _magnetism_logic(rho_m=3.0, theta_m=40.0, independent=True):
    magnetism = FakeLayerMagnetism(rho_m=rho_m, theta_m=theta_m)
    magnetism.theta_m.independent = independent
    materials = make_material_collection(make_material('Air'), make_material('Fe'))
    sample = make_sample(
        make_assembly(
            name='Fe',
            layers=[
                make_layer(name='Plain Layer', material=materials[0]),
                make_layer(name='Fe Layer', material=materials[1], magnetism=magnetism),
            ],
        )
    )
    project = make_project(materials=materials, models=make_model_collection(make_model(sample=sample)))
    return layers_module.Layers(project), magnetism


def test_magnetism_rows_report_the_drawn_direction():
    logic, _ = _magnetism_logic(theta_m=40.0)

    plain, magnetic = logic.magnetism

    assert magnetic['phi'] == '130.0'  # 40 deg is 130 deg from the guide field
    assert magnetic['editable'] is True
    # A non-magnetic layer has no direction and nothing to drag.
    assert (plain['phi'], plain['editable']) == ('', False)


def test_a_constrained_theta_m_is_reported_as_not_editable():
    logic, _ = _magnetism_logic(theta_m=40.0, independent=False)

    # The slider reads this to go read-only rather than to write a refused value.
    assert logic.magnetism[1]['editable'] is False


def test_a_negative_moment_points_the_arrow_the_other_way():
    logic, _ = _magnetism_logic(rho_m=-3.0, theta_m=270.0)

    # theta_m is along the guide field, so the moment itself points against it.
    assert logic.magnetism[1]['phi'] == '180.0'


def _real_theta_m_logic(fit_max: float):
    """A layer with a real LayerMagnetism whose theta_m fit window is 0-`fit_max`.

    Real, not a fake: the clamping to the fit window that issue #499 hit lives
    in the core Parameter, which the fakes do not reproduce."""
    from easyreflectometry.sample import LayerMagnetism

    magnetism = LayerMagnetism(rho_m=3.0, theta_m=60.0)
    magnetism.theta_m.max = fit_max
    logic, _ = _magnetism_logic()
    logic._layers[1].magnetism = magnetism
    return logic, magnetism


def test_theta_m_past_its_fit_window_widens_it_rather_than_clamping():
    # Issue #499: the FePolarized example fits theta_m within 0-90; typing 270
    # (aligned with the default guide field) gave 90.
    logic, magnetism = _real_theta_m_logic(fit_max=90.0)

    assert logic.set_theta_m_at_index(1, 270.0) is True

    assert magnetism.theta_m.value == 270.0
    assert (magnetism.theta_m.min, magnetism.theta_m.max) == (0.0, 270.0)


def test_theta_m_is_taken_modulo_360():
    logic, magnetism = _real_theta_m_logic(fit_max=360.0)

    assert logic.set_theta_m_at_index(1, -90.0) is True
    assert magnetism.theta_m.value == 270.0
    assert logic.set_theta_m_at_index(1, 400.0) is True
    assert magnetism.theta_m.value == 40.0
    assert (magnetism.theta_m.min, magnetism.theta_m.max) == (0.0, 360.0)


def test_theta_m_keeps_the_360_end_of_its_domain():
    # The slider reaches 360; taking it modulo 360 stored 0 and widened the window to 0-360.
    logic, magnetism = _real_theta_m_logic(fit_max=360.0)
    magnetism.theta_m.value = 355.0
    magnetism.theta_m.min = 300.0

    assert logic.set_theta_m_at_index(1, 360.0) is True

    assert magnetism.theta_m.value == 360.0
    assert (magnetism.theta_m.min, magnetism.theta_m.max) == (300.0, 360.0)


def test_a_negative_guide_field_angle_inside_its_window_is_kept():
    # -90 lies in the guide field's -360-360 domain: no wrapping to 270, which
    # widened a -100 to -80 fit window to -100 to 270.
    from easyreflectometry.model import Model

    logic, _ = _magnetism_logic()
    guide_field = Model().guide_field_angle
    guide_field.value = -95.0
    guide_field.min, guide_field.max = -100.0, -80.0
    logic._project_lib._models[0].guide_field_angle = guide_field

    assert logic.set_field('guide_field_angle', -90.0) is True

    assert guide_field.value == -90.0
    assert (guide_field.min, guide_field.max) == (-100.0, -80.0)


def test_a_guide_field_angle_outside_its_domain_is_wrapped_and_widens_the_window():
    from easyreflectometry.model import Model

    logic, _ = _magnetism_logic()
    guide_field = Model().guide_field_angle
    guide_field.min, guide_field.max = 260.0, 280.0
    logic._project_lib._models[0].guide_field_angle = guide_field

    assert logic.set_field('guide_field_angle', 450.0) is True

    assert guide_field.value == 90.0
    assert (guide_field.min, guide_field.max) == (90.0, 280.0)


def test_theta_m_rejects_input_that_is_not_an_angle():
    logic, magnetism = _real_theta_m_logic(fit_max=360.0)

    for bad in ('abc', float('nan'), float('inf')):
        assert logic.set_theta_m_at_index(1, bad) is False
    assert magnetism.theta_m.value == 60.0
