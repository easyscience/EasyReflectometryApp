pragma Singleton

import QtQuick

QtObject {

    // Calculation engine (project-wide setting, also shown on the Sample page)
    property var calculationEngines: ['refnx', 'refl1d']
    property int calculationEngineIndex: 0
    property var calculationEnginesSupportingMagnetism: ['refl1d']
    signal calculationEngineChanged()
    signal magnetismNeedsEngine(int index, string engine)
    function setCalculationEngineIndex(value) {
        console.debug(`setCalculationEngineIndex ${value}`)
    }
    function enableMagnetismWithEngineAtIndex(index, engine) {
        console.debug(`enableMagnetismWithEngineAtIndex ${index} ${engine}`)
    }

    // Signals to match the Python backend
    signal constraintsChanged
    // MATERIALS
    readonly property int currentMaterialIndex: -1

    // Getters
    readonly property var materials: [
        {
            'label': 'label 1',
            'sld': '1.23456',
            'isld': '-1.23456',
            'kind': 'sld',
            'formula': '',
            'density': '',
            'sld_coupled': true
        },
        {
            'label': 'label 2',
            'sld': '2.34567',
            'isld': '-2.34567',
            'kind': 'sld',
            'formula': '',
            'density': '',
            'sld_coupled': true
        },
        {
            'label': 'SiO2 density',
            'sld': '3.45678',
            'isld': '-3.45678',
            'kind': 'density',
            'formula': 'SiO2',
            'density': '2.196',
            'sld_coupled': true
        },
    ]
    readonly property var materialNames: materials.map(function (item) { return item.label })

    // Setters
    function setCurrentMaterialIndex(value) {
        console.debug(`setCurrentMaterialIndex ${value}`)
    }
    function setCurrentMaterialName(value) {
        console.debug(`setCurrentMaterialName ${value}`)
    }
    function setCurrentMaterialSld(value) {
        console.debug(`setCurrentMaterialSld ${value}`)
    }
    function setCurrentMaterialISld(value) {
        console.debug(`setCurrentMaterialISld ${value}`)
    }
    function setMaterialSldCoupledAtIndex(index, value) {
        console.debug(`setMaterialSldCoupledAtIndex ${index} ${value}`)
    }
    function setMaterialFormulaAtIndex(index, value) {
        console.debug(`setMaterialFormulaAtIndex ${index} ${value}`)
    }
    function setMaterialDensityAtIndex(index, value) {
        console.debug(`setMaterialDensityAtIndex ${index} ${value}`)
    }


    // Table functions
    function removeMaterial(value) {
        console.debug(`removeMaterial ${value}`)
    }
    function addNewMaterial() {
        console.debug(`addNewMaterial`)
    }
    function duplicateSelectedMaterial() {
        console.debug(`duplicateSelectedMaterial ${currentMaterialIndex}`)
    }
    // MODELS
    property int currentModelIndex: -1
    property string currentModelName: 'currentModelName'

    // Getters
    readonly property var models: [
        {
            'label': 'label 1',
            'color': 'red',
        },
        {
            'label': 'label 2',
            'color': 'green'
        },
        {
            'label': 'label 3',
            'color': 'blue'
        },
    ]

    // Selection for the charts (Ctrl+Click)
    property var selectedModelIndices: [0, 1, 2]
    property var modelsShown: [true, true, true]
    readonly property var drawnModelIndices: selectedModelIndices.length > 1
                                             ? selectedModelIndices.filter(index => modelsShown[index])
                                             : selectedModelIndices
    function selectModel(index) {
        selectedModelIndices = [index]
        currentModelIndex = index
    }
    function toggleModelSelected(index) {
        const selected = selectedModelIndices.slice()
        const position = selected.indexOf(index)
        if (position === -1) {
            selected.push(index)
        } else if (selected.length > 1) {
            selected.splice(position, 1)
        }
        selectedModelIndices = selected
    }
    function selectAllModels() { selectedModelIndices = models.map((model, index) => index) }
    function setModelShown(index, shown) {
        const flags = modelsShown.slice()
        flags[index] = shown
        modelsShown = flags
    }

    // Setters
    function setCurrentModelIndex(value){
        console.debug(`setCurrentModelIndex ${value}`)
    }
    function setCurrentModelName(value) {
        console.debug(`setCurrentModelName ${value}`)
    }

    // Table functions
    function removeModel(value) {
        console.debug(`removeModel ${value}`)
    }
    function addNewModel() {
        console.debug(`addNewModel`)
    }
    function duplicateSelectedModel() {
        console.debug(`duplicateSelectedModel ${currentModelIndex}`)
    }
    function moveSelectedModelUp() {
        console.debug(`moveSelectedModelUp ${currentModelIndex}`)
    }
    function moveSelectedModelDown() {
        console.debug(`moveSelectedModelDown ${currentModelIndex}`)
    }

    // ASSEMBLIES
    property int currentAssemblyIndex: -1
    property bool constrainAPM: false
    property bool conformalRoughness: false
    property int repeatedLayerRepetitions: 1

    property string currentAssemblyName: 'currentAssemblyName'
    property string currentAssemblyType: 'Surfactant Layer'


    // Getters
    readonly property var assemblies: [
        {
            'label': 'label 1',
            'type': 'Multi-layer'
        },
        {
            'label': 'label 2',
            'type': 'Multi-layer'
        },
        {
            'label': 'label 3',
            'type': 'Repeating Multi-layer'

        },
        {
            'label': 'label 4',
            'type': 'Surfactant Layer'
        },
    ]

    // Setters
    function setCurrentAssemblyName(value) {
        console.debug(`setCurrentAssemblyName ${value}`)
    }
    function setCurrentAssemblyType(value) {
        console.debug(`setCurrentAssemblyType ${value}`)
    }
    function setCurrentAssemblyIndex(value) {
        currentAssemblyType = assemblies[value].type
        console.debug(`setCurrentAssemblyIndex ${value}`)
    }

    // Table functions
    function removeAssembly(value) {
        console.debug(`removeAssembly ${value}`)
    }
    function addNewAssembly() {
        console.debug(`addNewAssembly`)
    }
    function duplicateSelectedAssembly() {
        console.debug(`duplicateSelectedAssembly ${currentAssemblyIndex}`)
    }
    function moveSelectedAssemblyUp() {
        console.debug(`moveSelectedAssemblyUp ${currentAssemblyIndex}`)
    }
    function moveSelectedAssemblyDown() {
        console.debug(`moveSelectedAssemblyDown ${currentAssemblyIndex}`)
    }

    // Assembly specific
    property int currentAssemblyRepeatedLayerRepetitions: 3

    function setCurrentAssemblyRepeatedLayerRepetitions(value) {
        console.debug(`setCurrentAssemblyRepeatedLayerRepetitions ${value}`)
    }

    function setCurrentAssemblyConstrainAPM(value) {
        console.debug(`setCurrentAssemblyConstrainAPM ${value}`)
    }

    function setCurrentAssemblyConformalRoughness(value) {
        console.debug(`setCurrentAssemblyConformalRoughness ${value}`)
    }

    // LAYERS
    property int currentLayerIndex: -1

    property string currentLayerName: 'currentLayerName'

    // Getters
    readonly property var layers: [
        {
            'formula': 'formula 1',
            'material': 'label 1',
            'solvent': 'label 1',
            'thickness': '1',
            'thickness_enabled': true,
            'roughness': '1',
            'roughness_enabled': true,
            'solvation': '1',
            'apm': '1',
        },
        {
            'formula': 'formula 2',
            'material': 'label 2',
            'solvent': 'label 2',
            'thickness': ' 2',
            'thickness_enabled': false,
            'roughness': '2',
            'roughness_enabled': false,
            'solvation': '2',
            'apm': '2',
        },
        {
            'formula': 'formula 3',
            'material': 'label 3',
            'solvent': 'label 3',
            'thickness': '3',
            'thickness_enabled': false,
            'roughness': '3',
            'roughness_enabled': false,
            'solvation': '3',
            'apm': '3',
        },
    ]

    // Structure view: same contract and value types as Backends/Py/logic/structure.py —
    // thickness/indices/repetitions are numbers, everything else strings
    readonly property var structure: [
        { 'label': 'Air', 'material': 'Air', 'color': '#0173B2', 'color_end': '', 'sld': '0.00', 'isld': '0.00', 'thickness': 0.0, 'roughness': '0.0', 'assembly': 'Superphase', 'assembly_index': 0, 'layer_index': 0, 'kind': 'superphase', 'repetitions': 1 },
        { 'label': 'TypeA', 'material': 'TypeA', 'color': '#DE8F05', 'color_end': '', 'sld': '1.00', 'isld': '0.01', 'thickness': 2.5, 'roughness': '1.0', 'assembly': 'Multi-layer', 'assembly_index': 1, 'layer_index': 0, 'kind': 'layer', 'repetitions': 1,
          'magnetic': true, 'has_moment': true, 'rho_m': 2.0, 'theta_m': 40.0, 'phi_param': 130.0, 'phi': 130.0, 'm': 2.0, 'm_par': -1.286, 'm_perp': 1.532 },
        { 'label': 'TypeB', 'material': 'TypeB', 'color': '#029E73', 'color_end': '', 'sld': '2.07', 'isld': '0.00', 'thickness': 5.0, 'roughness': '1.0', 'assembly': 'Multi-layer', 'assembly_index': 1, 'layer_index': 1, 'kind': 'layer', 'repetitions': 1 },
        { 'label': 'TypeA', 'material': 'TypeA', 'color': '#DE8F05', 'color_end': '', 'sld': '1.00', 'isld': '0.01', 'thickness': 2.5, 'roughness': '1.0', 'assembly': 'Multi-layer', 'assembly_index': 1, 'layer_index': 0, 'kind': 'layer', 'repetitions': 1 },
        { 'label': 'TypeB', 'material': 'TypeB', 'color': '#029E73', 'color_end': '', 'sld': '2.07', 'isld': '0.00', 'thickness': 5.0, 'roughness': '1.0', 'assembly': 'Multi-layer', 'assembly_index': 1, 'layer_index': 1, 'kind': 'layer', 'repetitions': 1 },
        { 'label': 'Substrate', 'material': 'Si', 'color': '#D55E00', 'color_end': '', 'sld': '2.07', 'isld': '0.00', 'thickness': 0.0, 'roughness': '1.0', 'assembly': 'Substrate', 'assembly_index': 2, 'layer_index': 0, 'kind': 'subphase', 'repetitions': 1 },
    ]
    readonly property var structureLegend: [
        { 'label': 'Air', 'color': '#0173B2' },
        { 'label': 'TypeA', 'color': '#DE8F05' },
        { 'label': 'TypeB', 'color': '#029E73' },
        { 'label': 'Si', 'color': '#D55E00' },
    ]
    readonly property real structureTotalThickness: 15.0

    // Setters
    function setCurrentLayerIndex(value){
        console.debug(`setCurrentLayerIndex ${value}`)
    }
    function setCurrentLayerFormula(value) {
        console.debug(`setCurrentLayerFormula ${value}`)
    }
    function setCurrentLayerMaterial(value) {
        console.debug(`setCurrentLayerMaterialIndex ${value}`)
    }
    function setCurrentLayerSolvent(value) {
        console.debug(`setCurrentLayerSolvent ${value}`)
    }
    function setCurrentLayerThickness(value) {
        console.debug(`setCurrentLayerThickness ${value}`)
    }
    function setCurrentLayerRoughness(value) {
        console.debug(`setCurrentLayerRoughness ${value}`)
    }
    function setCurrentLayerAPM(value) {
        console.debug(`setCurrentLayerAPM ${value}`)
    }
    function setCurrentLayerSolvation(value) {
        console.debug(`setCurrentLayerSolvation ${value}`)
    }

    // Layer magnetism (polarized analysis)
    readonly property bool magnetismSupported: true
    readonly property var layersMagnetism: [
        { 'label': 'label 1', 'magnetic': true, 'rho_m': '5.0', 'theta_m': '40.0', 'phi': '130.0', 'editable': true,
          'material_magnetic': false, 'rho_m_coupled': false },
        { 'label': 'label 2', 'magnetic': false, 'rho_m': '0.0', 'theta_m': '270.0', 'phi': '', 'editable': false,
          'material_magnetic': false, 'rho_m_coupled': false },
        { 'label': 'label 3', 'magnetic': false, 'rho_m': '0.0', 'theta_m': '270.0', 'phi': '', 'editable': false,
          'material_magnetic': false, 'rho_m_coupled': false },
    ]
    function setLayerMagneticAtIndex(index, value) {
        console.debug(`setLayerMagneticAtIndex ${index} ${value}`)
    }
    function setLayerRhoMAtIndex(index, value) {
        console.debug(`setLayerRhoMAtIndex ${index} ${value}`)
    }
    function setLayerThetaMAtIndex(index, value) {
        console.debug(`setLayerThetaMAtIndex ${index} ${value}`)
    }
    function setLayerRhoMCoupledAtIndex(index, value) {
        console.debug(`setLayerRhoMCoupledAtIndex ${index} ${value}`)
    }
    readonly property var magneticField: ({ guide_field_angle: 270, applied_field: 0, model_magnetic: true, in_plane: true, phi: 0 })
    function setGuideFieldAngle(value) {
        console.debug(`setGuideFieldAngle ${value}`)
    }
    function setAppliedField(value) {
        console.debug(`setAppliedField ${value}`)
    }
    function addNewMagneticMaterial() {
        console.debug(`addNewMagneticMaterial`)
    }
    function setMaterialMagneticMomentAtIndex(index, value) {
        console.debug(`setMaterialMagneticMomentAtIndex ${index} ${value}`)
    }

    // Table functions
    function removeLayer(value) {
        console.debug(`removeLayer ${value}`)
    }
    function addNewLayer() {
        console.debug(`addNewLayer`)
    }
    function duplicateSelectedLayer() {
        console.debug(`duplicateSelectedLayer ${currentLayerIndex}`)
    }
    function moveSelectedLayerUp() {
        console.debug(`moveSelectedLayerUp ${currentLayerIndex}`)
    }
    function moveSelectedLayerDown() {
        console.debug(`moveSelectedLayerDown ${currentLayerIndex}`)
    }

    // Constraints
    readonly property var parameterNames: [
        'parameter 1',
        'parameter 2',
        'parameter 3'
    ]
    readonly property var relationOperators: [
        { value: '=', text: '=' },
        { value: '>', text: '≥' },
        { value: '<', text: '≤' }
    ]
    readonly property var arithmeticOperators: ['', '*', '/', '+', '-']
    readonly property var constraintParametersMetadata: [
        { alias: 'parameter_1', displayName: 'parameter 1', independent: true },
        { alias: 'parameter_2', displayName: 'parameter 2', independent: true },
        { alias: 'parameter_3', displayName: 'parameter 3', independent: true }
    ]

    // Mock constraints data - matches the structured format expected by the UI
    property var constraintsList: [
        {
            dependentName: 'Thickness Layer 1',
            expression: 'parameter 2 * 0.5 + 1.5',
            rawExpression: 'parameter_2 * 0.5 + 1.5',
            relation: '=',
            type: 'expression'
        },
        {
            dependentName: 'Roughness Layer 2',
            expression: 'parameter 1 / 3.14',
            rawExpression: 'parameter_1 / 3.14',
            relation: '=',
            type: 'expression'
        },
        {
            dependentName: 'SLD Layer 3',
            expression: '5.0',
            rawExpression: '5.0',
            relation: '=',
            type: 'static'
        }
    ]

    // BackendWrapper reads the two lists through these (see Py/sample.py); here the lists
    // themselves are the bindings' dependencies, so the revisions never change.
    readonly property int constraintsListRevision: 0
    readonly property int constraintParametersMetadataRevision: 0
    function constraintsListCopy() { return constraintsList }
    function constraintParametersMetadataCopy() { return constraintParametersMetadata }

    function validateConstraintExpression(dependentIndex, relation, expression) {
        if (dependentIndex < 0 || dependentIndex >= parameterNames.length) {
            return { valid: false, message: 'Select a dependent parameter first.' }
        }
        const expr = expression !== undefined && expression !== null ? String(expression).trim() : ''
        if (expr.length === 0) {
            return { valid: false, message: 'Expression cannot be empty.' }
        }
        return {
            valid: true,
            message: '',
            preview: expr,
            relation: relation,
            type: relation === '=' ? 'expression' : (relation === '>' ? 'lower_bound' : 'upper_bound')
        }
    }

    function addConstraint(dependentIndex, relation, expression) {
        const validation = validateConstraintExpression(dependentIndex, relation, expression)
        if (!validation.valid) {
            return { success: false, message: validation.message }
        }

        const constraint = {
            dependentName: parameterNames[dependentIndex] || 'Unknown parameter',
            expression: validation.preview,
            rawExpression: expression,
            relation: relation,
            type: validation.type
        }

        var newConstraints = constraintsList.slice()
        newConstraints.push(constraint)
        constraintsList = newConstraints
        constraintsChanged()

        return {
            success: true,
            message: '',
            preview: validation.preview,
            relation: relation,
            type: validation.type
        }
    }

    function removeConstraintByIndex(index) {
        console.debug(`removeConstraintByIndex ${index}`)
        if (index >= 0 && index < constraintsList.length) {
            var newConstraints = constraintsList.slice() // Create a copy
            newConstraints.splice(index, 1)
            constraintsList = newConstraints
            constraintsChanged()
        }
    }

    // Model links (contrasts tied to a reference model)
    function planModelLink(modelIndices, referenceIndex, tieMaterials) {
        console.debug(`planModelLink ${modelIndices} ${referenceIndex} ${tieMaterials}`)
        const reference = referenceIndex >= 0 ? referenceIndex : Math.min.apply(null, modelIndices)
        var rows = []
        for (const follower of modelIndices) {
            if (follower === reference) continue
            rows.push({ key: `${follower}:sample/1/layers/0/thickness`, path: 'sample/1/layers/0/thickness',
                        name: 'Film thickness', action: 'tie', reason: '', selectable: true, selected: true })
            rows.push({ key: `${follower}:sample/1/layers/0/material/sld`, path: 'sample/1/layers/0/material/sld',
                        name: 'Film sld', action: 'undecided', reason: 'material chemistry', selectable: true, selected: tieMaterials })
            rows.push({ key: `${follower}:scale`, path: 'scale',
                        name: 'scale', action: 'skip', reason: 'per contrast', selectable: false, selected: false })
        }
        return { reference: reference, rows: rows, messages: [], shared: 0 }
    }
    function linkModels(modelIndices, referenceIndex, selectedKeys) {
        console.debug(`linkModels ${modelIndices} ${referenceIndex} ${selectedKeys}`)
        return { tied: selectedKeys.length, messages: [] }
    }
    function removeLinkedParameter(uniqueName) { console.debug(`removeLinkedParameter ${uniqueName}`) }

    // Inequality constraints (BUMPS-only fit penalties)
    readonly property int inequalityConstraintsCount: 0
    readonly property var violatedInequalityConstraints: []
    function setInequalityConstraintEnabled(index, enabled) { console.debug(`setInequalityConstraintEnabled ${index} ${enabled}`) }

    // Physics-constraint recipes
    property var physicsConstraintRecipes: [
        { id: 'conformal_roughness', assemblyIndex: 1, assemblyName: 'Multi-layer 1', assemblyType: 'Multi-layer',
          title: 'Conformal roughness', description: 'Every interface of the assembly shares the roughness of its first layer.',
          available: true, active: false, toggleable: true, reason: '', requires: [] },
        { id: 'constant_period', assemblyIndex: 1, assemblyName: 'Multi-layer 1', assemblyType: 'Multi-layer',
          title: 'Constant period Λ', description: 'The summed thickness of the layers stays constant.',
          available: true, active: true, toggleable: true, reason: '', requires: [] },
        { id: 'equal_apm', assemblyIndex: 2, assemblyName: 'Surfactant', assemblyType: 'Surfactant Layer',
          title: 'Equal head/tail area per molecule', description: 'The head layer takes the area per molecule of the tail layer.',
          available: true, active: false, toggleable: true, reason: '', requires: [] },
        { id: 'solvent_roughness', assemblyIndex: 2, assemblyName: 'Surfactant', assemblyType: 'Surfactant Layer',
          title: 'Solvent roughness follows the surfactant', description: 'The roughness of the layer below follows the tail roughness.',
          available: false, active: false, toggleable: false, reason: 'Requires conformal roughness on the surfactant layer.', requires: ['conformal_roughness'] }
    ]
    function _setRecipeActive(assemblyIndex, recipeId, active) {
        var recipes = physicsConstraintRecipes.slice()
        for (let i = 0; i < recipes.length; i++) {
            if (recipes[i].assemblyIndex !== assemblyIndex) {
                continue
            }
            if (recipes[i].id === recipeId) {
                recipes[i] = Object.assign({}, recipes[i], { active: active })
            } else if (!active && recipes[i].requires.indexOf(recipeId) !== -1) {
                // Mirror the Py backend's cascade: removing a recipe also
                // removes the recipes that require it (e.g. solvent roughness
                // needs conformal roughness).
                recipes[i] = Object.assign({}, recipes[i], { active: false })
            }
        }
        physicsConstraintRecipes = recipes
        constraintsChanged()
        return { success: true, message: '' }
    }
    function applyPhysicsConstraint(assemblyIndex, recipeId) { return _setRecipeActive(assemblyIndex, recipeId, true) }
    function removePhysicsConstraint(assemblyIndex, recipeId) { return _setRecipeActive(assemblyIndex, recipeId, false) }

    // Q Range
    property double q_min: 4.
    property double q_max: 5.
    property int q_resolution: 6

    // Setters
    function setQMin(value) {
        console.debug(`setQMin ${value}`)
    }
    function setQMax(value) {
        console.debug(`setQMax ${value}`)
    }
    function setQElements(value) {
        console.debug(`setQElements ${value}`)
    }
}
