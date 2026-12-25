# SPDX-FileCopyrightText: 2026 EasyReflectometry contributors <support@easyreflectometry.org>
# SPDX-License-Identifier: BSD-3-Clause
"""Generate the demo datasets for the constraints and multiple-contrast functionality.

Each ``.ort`` file in this directory is simulated from a *known* structure
(documented in the file header and in ``README.md``) with reproducible 4 %
noise, so every constraint demo has a ground truth to compare against:

- ``two_layer_film.ort``        inequality budget + derived total thickness
- ``swapped_layers.ort``        layer-ordering inequality (t_top < t_bottom)
- ``ni_ti_multilayer.ort``      constant-period recipe on a repeating multilayer
- ``dppc_monolayer.ort``        surfactant recipes (equal APM, conformal / solvent roughness)
- ``dppc_contrasts.ort``        three contrasts of one monolayer in one file (joint fit)
- ``film_contrasts.ort``        three water contrasts of a film on silicon, slab model in each header
- ``linked_film_contrasts.ort`` three water contrasts with one scale and partly exchanged D2O (links)
- ``polarized/fe_on_si_*.dat``  four spin channels of a magnetic Fe film (one file per channel)
- ``film_temperature_series/``  three water contrasts of a film at twelve temperatures (36 files)

Re-run from the repository root to regenerate::

    python examples/datasets/generate_datasets.py
"""

import datetime
from pathlib import Path

import numpy as np
from easyreflectometry.calculators import CalculatorFactory
from easyreflectometry.contrasts import ReplaceFormula
from easyreflectometry.contrasts import ReplaceMaterial
from easyreflectometry.contrasts import derive_contrast
from easyreflectometry.model import Model
from easyreflectometry.model import PercentageFwhm
from easyreflectometry.sample import Layer
from easyreflectometry.sample import LayerMagnetism
from easyreflectometry.sample import Material
from easyreflectometry.sample import Multilayer
from easyreflectometry.sample import RepeatingMultilayer
from easyreflectometry.sample import Sample
from easyreflectometry.sample import SurfactantLayer
from orsopy import fileio
from orsopy.fileio import model_language

OUTPUT_DIR = Path(__file__).parent
RESOLUTION_PERCENT = 5.0
NOISE_RELATIVE = 0.04
BACKGROUND = 1e-7


def simulate(model: Model, q: np.ndarray, seed: int) -> tuple[np.ndarray, np.ndarray]:
    """Reflectivity of `model` at `q` with reproducible multiplicative noise."""
    interface = CalculatorFactory()
    model.interface = interface
    reflectivity = interface.fit_func(q, model.unique_name)
    rng = np.random.default_rng(seed)
    sigma = NOISE_RELATIVE * reflectivity + 0.2 * BACKGROUND
    measured = np.clip(reflectivity + rng.normal(0.0, sigma), 0.1 * BACKGROUND, None)
    return measured, sigma


def orso_sample_model(stack: str, layer_definitions: dict, material_slds: dict) -> model_language.SampleModel:
    """ORSO model-language description of the simulated structure.

    This is what the application's *Sample > Load a sample* import parses to
    rebuild the layer stack (``load_orso_model``), so the demo files are
    self-describing: importing one also sets up the matching sample.

    ``layer_definitions``: name -> (material name, thickness / angstrom, roughness / angstrom)
    ``material_slds``: material name -> SLD in 1e-6 / angstrom^2 (written in absolute units)
    """
    materials = {
        name: model_language.Material(sld=fileio.Value(sld * 1e-6, '1/angstrom^2')) for name, sld in material_slds.items()
    }
    layers = {
        name: model_language.Layer(
            thickness=fileio.Value(thickness, 'angstrom'),
            roughness=fileio.Value(roughness, 'angstrom'),
            material=material,
        )
        for name, (material, thickness, roughness) in layer_definitions.items()
    }
    return model_language.SampleModel(
        stack=stack,
        layers=layers,
        materials=materials,
        globals=model_language.ModelParameters(length_unit='angstrom'),
        origin='simulated ground truth',
    )


def ort_dataset(
    title: str, sample_name: str, description: str, q, r, sr, sample_model=None, data_set=0, sample_parameters=None
):
    """One ORSO dataset with the ground truth recorded in its header."""
    header = fileio.Orso(
        data_source=fileio.DataSource(
            owner=fileio.Person(name='EasyReflectometry', affiliation='EasyScience'),
            experiment=fileio.Experiment(
                title=title,
                instrument='simulation',
                start_date=datetime.datetime(2026, 8, 24, 0, 0, 0),
                probe='neutron',
            ),
            sample=fileio.Sample(
                name=sample_name, description=description, model=sample_model, sample_parameters=sample_parameters
            ),
            measurement=fileio.Measurement(
                instrument_settings=fileio.InstrumentSettings(
                    incident_angle=fileio.ValueRange(0.1, 3.0, 'deg'),
                    wavelength=fileio.Value(6.0, 'angstrom'),
                ),
                data_files=[],
            ),
        ),
        reduction=fileio.Reduction(software=fileio.Software(name='easyreflectometry (simulated)')),
        columns=[
            fileio.Column('Qz', '1/angstrom', 'normal wavevector transfer'),
            fileio.Column('R', None, 'reflectivity'),
            fileio.ErrorColumn('R', 'uncertainty', 'sigma'),
            fileio.ErrorColumn('Qz', 'resolution', 'sigma'),
        ],
        data_set=data_set,
    )
    # Gaussian sigma of the dQ/Q resolution (FWHM -> sigma).
    sq = (RESOLUTION_PERCENT / 100.0) * q / 2.355
    return fileio.OrsoDataset(header, np.array([q, r, sr, sq]).T)


def save(filename: str, datasets: list) -> Path:
    path = OUTPUT_DIR / filename
    fileio.save_orso(datasets, str(path))
    print(f'wrote {path.name}: {len(datasets)} dataset(s), {sum(len(d.data) for d in datasets)} points')
    return path


def write_ort(
    filename: str, title: str, sample_name: str, description: str, q, r, sr, sample_model=None, sample_parameters=None
) -> Path:
    """Write one ORSO file with the ground truth recorded in the header."""
    dataset = ort_dataset(title, sample_name, description, q, r, sr, sample_model, sample_parameters=sample_parameters)
    return save(filename, [dataset])


def main() -> None:
    q = np.linspace(0.008, 0.30, 180)

    # ------------------------------------------------------------------ 1
    # Two-layer film: budget + derived total thickness.
    # Truth: t_A = 35 A (SLD 3.0) on t_B = 55 A (SLD 5.0), total exactly 90 A.
    film_a = Multilayer(Layer(Material(3.0, 0.0, 'MatA'), thickness=35.0, roughness=3.0, name='A'), name='Film A')
    film_b = Multilayer(Layer(Material(5.0, 0.0, 'MatB'), thickness=55.0, roughness=3.0, name='B'), name='Film B')
    model = Model(
        sample=Sample(
            Multilayer(Layer(Material(0.0, 0.0, 'Air'), thickness=0.0, roughness=0.0, name='Air'), name='Superphase'),
            film_a,
            film_b,
            Multilayer(Layer(Material(2.07, 0.0, 'Si'), thickness=0.0, roughness=2.0, name='Si'), name='Subphase'),
            populate_if_none=False,
        ),
        scale=1.0,
        background=BACKGROUND,
        resolution_function=PercentageFwhm(RESOLUTION_PERCENT),
    )
    r, sr = simulate(model, q, seed=1)
    write_ort(
        'two_layer_film.ort',
        'Two-layer film with a 90 A thickness budget',
        'air / MatA / MatB / Si',
        'TRUTH: t_A = 35 A (SLD 3.0), t_B = 55 A (SLD 5.0), roughness 3 A, '
        'total film thickness exactly 90 A. Demo: derived total_thickness, '
        'inequality constraints t_A < t_B and t_A + t_B <= 90 (BUMPS only).',
        q,
        r,
        sr,
        sample_model=orso_sample_model(
            stack='ambient | filmA | filmB | substrate',
            layer_definitions={
                'ambient': ('air', 0.0, 0.0),
                'filmA': ('MatA', 35.0, 3.0),
                'filmB': ('MatB', 55.0, 3.0),
                'substrate': ('Si', 0.0, 2.0),
            },
            material_slds={'air': 0.0, 'MatA': 3.0, 'MatB': 5.0, 'Si': 2.07},
        ),
    )

    # ------------------------------------------------------------------ 2
    # Ordering: a thin low-SLD layer on a thick high-SLD layer.
    # Truth: t_top = 20 A (SLD 2.5) above t_bottom = 60 A (SLD 4.2).
    top = Multilayer(Layer(Material(2.5, 0.0, 'TopMat'), thickness=20.0, roughness=3.0, name='Top'), name='Top layer')
    bottom = Multilayer(
        Layer(Material(4.2, 0.0, 'BottomMat'), thickness=60.0, roughness=3.0, name='Bottom'), name='Bottom layer'
    )
    model = Model(
        sample=Sample(
            Multilayer(Layer(Material(0.0, 0.0, 'Air'), thickness=0.0, roughness=0.0, name='Air'), name='Superphase'),
            top,
            bottom,
            Multilayer(Layer(Material(2.07, 0.0, 'Si'), thickness=0.0, roughness=2.0, name='Si'), name='Subphase'),
            populate_if_none=False,
        ),
        scale=1.0,
        background=BACKGROUND,
        resolution_function=PercentageFwhm(RESOLUTION_PERCENT),
    )
    r, sr = simulate(model, q, seed=2)
    write_ort(
        'swapped_layers.ort',
        'Layer ordering: thin capping layer on a thick layer',
        'air / thin TopMat / thick BottomMat / Si',
        'TRUTH: t_top = 20 A (SLD 2.5), t_bottom = 60 A (SLD 4.2), roughness 3 A. '
        'Demo: start the fit from swapped thicknesses (60 / 20) and use the '
        'inequality t_top < t_bottom to keep the physical assignment.',
        q,
        r,
        sr,
        sample_model=orso_sample_model(
            stack='ambient | top | bottom | substrate',
            layer_definitions={
                'ambient': ('air', 0.0, 0.0),
                'top': ('TopMat', 20.0, 3.0),
                'bottom': ('BottomMat', 60.0, 3.0),
                'substrate': ('Si', 0.0, 2.0),
            },
            material_slds={'air': 0.0, 'TopMat': 2.5, 'BottomMat': 4.2, 'Si': 2.07},
        ),
    )

    # ------------------------------------------------------------------ 3
    # Repeating multilayer with a fixed period.
    # Truth: [Ti 30 A / Ni 70 A] x 8, period exactly 100 A, conformal roughness 4 A.
    ti = Layer(Material(-1.95, 0.0, 'Ti'), thickness=30.0, roughness=4.0, name='Ti')
    ni = Layer(Material(9.41, 0.0, 'Ni'), thickness=70.0, roughness=4.0, name='Ni')
    stack = RepeatingMultilayer([ti, ni], repetitions=8, name='Ti/Ni stack')
    model = Model(
        sample=Sample(
            Multilayer(Layer(Material(0.0, 0.0, 'Air'), thickness=0.0, roughness=0.0, name='Air'), name='Superphase'),
            stack,
            Multilayer(Layer(Material(2.07, 0.0, 'Si'), thickness=0.0, roughness=4.0, name='Si'), name='Subphase'),
            populate_if_none=False,
        ),
        scale=1.0,
        background=BACKGROUND,
        resolution_function=PercentageFwhm(RESOLUTION_PERCENT),
    )
    r, sr = simulate(model, np.linspace(0.008, 0.35, 220), seed=3)
    write_ort(
        'ni_ti_multilayer.ort',
        'Ti/Ni repeating multilayer with a 100 A period',
        'air / [Ti 30 / Ni 70] x8 / Si',
        'TRUTH: period exactly 100 A (Ti 30 A, SLD -1.95; Ni 70 A, SLD 9.41), 8 repetitions, '
        'conformal roughness 4 A. Demo: physics recipes "Constant period" and '
        '"Conformal roughness" on the repeating multilayer; the Bragg peak position '
        'pins the period while the Ti/Ni split is fitted.',
        np.linspace(0.008, 0.35, 220),
        r,
        sr,
        sample_model=orso_sample_model(
            # The repetitions are resolved to 16 individual layers on import;
            # rebuild a RepeatingMultilayer by hand for the constant-period demo.
            stack='ambient | 8 ( layerTi | layerNi ) | substrate',
            layer_definitions={
                'ambient': ('air', 0.0, 0.0),
                'layerTi': ('Ti', 30.0, 4.0),
                'layerNi': ('Ni', 70.0, 4.0),
                'substrate': ('Si', 0.0, 4.0),
            },
            material_slds={'air': 0.0, 'Ti': -1.95, 'Ni': 9.41, 'Si': 2.07},
        ),
    )

    # ------------------------------------------------------------------ 4
    # DPPC monolayer at the air/D2O interface.
    # Truth: default DPPC surfactant layer, equal head/tail APM (48 A^2),
    # conformal roughness 3 A shared with the D2O subphase.
    surfactant = SurfactantLayer(name='DPPC')
    surfactant.tail_layer.area_per_molecule_parameter.value = 48.0
    surfactant.constrain_area_per_molecule = True
    surfactant.conformal_roughness = True
    d2o_layer = Layer(Material(6.36, 0.0, 'D2O'), thickness=0.0, roughness=3.0, name='D2O')
    model = Model(
        sample=Sample(
            Multilayer(Layer(Material(0.0, 0.0, 'Air'), thickness=0.0, roughness=0.0, name='Air'), name='Superphase'),
            surfactant,
            Multilayer(d2o_layer, name='Subphase'),
            populate_if_none=False,
        ),
        scale=1.0,
        background=5e-7,
        resolution_function=PercentageFwhm(RESOLUTION_PERCENT),
    )
    surfactant.layers[0].roughness.value = 3.0
    surfactant.constrain_solvent_roughness(d2o_layer.roughness)
    q_surf = np.linspace(0.01, 0.30, 160)
    r, sr = simulate(model, q_surf, seed=4)
    tail, head = surfactant.tail_layer, surfactant.head_layer
    write_ort(
        'dppc_monolayer.ort',
        'DPPC monolayer at the air/D2O interface',
        'air / DPPC tail / DPPC head / D2O',
        'TRUTH: default DPPC surfactant layer, area per molecule 48 A^2 shared by head '
        'and tail, conformal roughness 3 A extended to the D2O subphase. Demo: physics '
        'recipes "Equal head/tail area per molecule", "Conformal roughness" and '
        '"Solvent roughness follows the surfactant".',
        q_surf,
        r,
        sr,
        # Slab-equivalent of the surfactant (effective solvated SLDs); replace it
        # with a SurfactantLayer assembly for the physics-recipe demo.
        sample_model=orso_sample_model(
            stack='ambient | tails | heads | subphase',
            layer_definitions={
                'ambient': ('air', 0.0, 0.0),
                'tails': ('TailMat', float(tail.thickness.value), float(tail.roughness.value)),
                'heads': ('HeadMat', float(head.thickness.value), float(head.roughness.value)),
                'subphase': ('D2O', 0.0, float(d2o_layer.roughness.value)),
            },
            material_slds={
                'air': 0.0,
                'TailMat': float(getattr(tail.material.sld, 'value', tail.material.sld)),
                'HeadMat': float(getattr(head.material.sld, 'value', head.material.sld)),
                'D2O': 6.36,
            },
        ),
    )

    # ------------------------------------------------------------------ 5
    # Three contrasts of one d-DPPC monolayer, one dataset each in a single file:
    # d-DPPC on D2O (the reference), d-DPPC on air-contrast-matched water (ACMW;
    # the subphase and the head-group solvent are the same material, so both
    # change) and h-DPPC on D2O (tail formula C32H64). The structure is shared;
    # scale and background are each contrast's own.
    d2o = Material(6.36, 0.0, 'D2O')
    surfactant = SurfactantLayer(name='DPPC')
    surfactant.head_layer.solvent = d2o
    surfactant.tail_layer.thickness.value = 15.0
    surfactant.head_layer.thickness.value = 9.5
    surfactant.head_layer.solvent_fraction = 0.3
    surfactant.tail_layer.area_per_molecule_parameter.value = 52.0
    surfactant.constrain_area_per_molecule = True
    surfactant.conformal_roughness = True
    surfactant.layers[0].roughness.value = 3.5
    reference = Model(
        sample=Sample(
            Multilayer(Layer(Material(0.0, 0.0, 'Air'), thickness=0.0, roughness=0.0, name='Air'), name='Superphase'),
            surfactant,
            Multilayer(Layer(d2o, thickness=0.0, roughness=3.5, name='Water'), name='Subphase'),
            populate_if_none=False,
        ),
        name='d-DPPC / D2O',
        background=3e-7,
        resolution_function=PercentageFwhm(RESOLUTION_PERCENT),
    )
    on_acmw = derive_contrast(
        reference, name='d-DPPC / ACMW', substitutions=[ReplaceMaterial(d2o, Material(0.0, 0.0, 'ACMW'))]
    )
    on_acmw.background.value = 1e-6
    hydrogenous = derive_contrast(
        reference, name='h-DPPC / D2O', substitutions=[ReplaceFormula(surfactant.tail_layer, 'C32H64')]
    )
    hydrogenous.background.value = 6e-7
    hydrogenous.scale.value = 0.95
    truth = (
        'TRUTH (all contrasts): DPPC monolayer, area per molecule 52 A^2 shared by head and tail, '
        'tail 15.0 A, head 9.5 A with head solvent fraction 0.30, conformal roughness 3.5 A '
        '(the subphase too). Per contrast: '
        'd-DPPC/D2O scale 1.00, background 3e-7; '
        'd-DPPC/ACMW scale 1.00, background 1e-6; '
        'h-DPPC/D2O scale 0.95, background 6e-7. '
        'Demo: Add contrast (replace D2O by ACMW; replace the tail formula by C32H64), '
        'pair each dataset with its contrast and fit them jointly.'
    )
    datasets = []
    for seed, (label, model, tails, subphase) in enumerate(
        (
            ('1_dDPPC_D2O', reference, 'C32D64', 'D2O'),
            ('2_dDPPC_ACMW', on_acmw, 'C32D64', 'ACMW'),
            ('3_hDPPC_D2O', hydrogenous, 'C32H64', 'D2O'),
        ),
        start=5,
    ):
        r, sr = simulate(model, q_surf, seed=seed)
        datasets.append(
            ort_dataset(
                f'DPPC monolayer: {model.name}',
                f'air / DPPC ({tails} tails) / {subphase}',
                truth,
                q_surf,
                r,
                sr,
                data_set=label,
            )
        )
    save('dppc_contrasts.ort', datasets)

    # ------------------------------------------------------------------ 6
    # A dense (non-swelling) film on silicon under three waters, one dataset
    # each in a single file. Only the water changes, so the structure is plain
    # slabs: each dataset's header carries its own exact stack, and loading the
    # sample from the file builds the D2O one (the first dataset's).
    # Truth: Si | SiO2 15 A (SLD 3.47, roughness 3) | film 80 A (SLD 2.0,
    # roughness 5) | water (roughness 4).
    water = Material(6.36, 0.0, 'D2O')
    reference = Model(
        sample=Sample(
            Multilayer(Layer(Material(2.07, 0.0, 'Si'), thickness=0.0, roughness=0.0, name='Si'), name='Superphase'),
            Multilayer(
                [
                    Layer(Material(3.47, 0.0, 'SiO2'), thickness=15.0, roughness=3.0, name='SiO2'),
                    Layer(Material(2.0, 0.0, 'Film'), thickness=80.0, roughness=5.0, name='Film'),
                ],
                name='Loaded layer',
            ),
            Multilayer(Layer(water, thickness=0.0, roughness=4.0, name='Water'), name='Subphase'),
            populate_if_none=False,
        ),
        name='D2O',
        background=2e-7,
        resolution_function=PercentageFwhm(RESOLUTION_PERCENT),
    )
    # One scale for all three, as after data reduction: only D2O has a critical edge (its SLD is
    # above that of Si), so the H2O and CMSi data cannot fix a scale of their own (reflectometry-lib#494).
    waters = (('D2O', 6.36, 1.0, 2e-7), ('H2O', -0.56, 1.0, 5e-6), ('CMSi', 2.07, 1.0, 1e-6))
    truth = (
        'TRUTH (all contrasts): Si | SiO2 15 A (SLD 3.47, roughness 3 A) | film 80 A (SLD 2.0, '
        'roughness 5 A) | water (roughness 4 A). Per contrast: '
        + '; '.join(f'{name} (SLD {sld}) scale {scale:.2f}, background {bkg:.0e}' for name, sld, scale, bkg in waters)
        + '. Demo: load the sample from this file (the D2O stack), Add contrast replacing D2O by H2O '
        'and by CMSi, pair each dataset with its contrast and fit them jointly.'
    )
    datasets = []
    for seed, (name, sld, scale, bkg) in enumerate(waters, start=10):
        if name == 'D2O':
            model = reference
        else:
            model = derive_contrast(reference, name=name, substitutions=[ReplaceMaterial(water, Material(sld, 0.0, name))])
        model.scale.value = scale
        model.background.value = bkg
        r, sr = simulate(model, q, seed=seed)
        datasets.append(
            ort_dataset(
                f'Film on silicon in {name}',
                f'Si / SiO2 / film / {name}',
                truth,
                q,
                r,
                sr,
                # The layer keys name the materials on import; the material keys
                # must differ from them (lower case).
                sample_model=orso_sample_model(
                    stack=f'Si | SiO2 | Film | {name}',
                    layer_definitions={
                        'Si': ('si', 0.0, 0.0),
                        'SiO2': ('sio2', 15.0, 3.0),
                        'Film': ('film', 80.0, 5.0),
                        name: (name.lower(), 0.0, 4.0),
                    },
                    material_slds={'si': 2.07, 'sio2': 3.47, 'film': 2.0, name.lower(): sld},
                ),
                data_set=f'{seed - 9}_{name}',
            )
        )
    save('film_contrasts.ort', datasets)

    linked_film_contrasts(q)
    fe_on_si_polarized()
    film_temperature_series(q)


#: Volume fraction of D2O in the silicon-matched water (the rest is H2O): 0.38 * 6.36 + 0.62 * -0.56 = 2.07.
CMSI_D2O_FRACTION = 0.38


def linked_film_contrasts(q: np.ndarray) -> None:
    """Three water contrasts of a polymer film, for tying separately built models together.

    What the contrasts share is what the demo's constraints express: one structure (Link
    models), one scale (the sample and its alignment did not change between the
    measurements) and one D2O. The D2O took up some H2O from the air, so its SLD is below the
    nominal 6.36; the silicon-matched water was mixed from it, so its SLD follows.
    """
    d2o_sld = 6.20
    h2o_sld = -0.56
    cmsi_sld = CMSI_D2O_FRACTION * d2o_sld + (1 - CMSI_D2O_FRACTION) * h2o_sld
    scale = 0.95
    waters = (('D2O', d2o_sld, 2e-7), ('H2O', h2o_sld, 5e-6), ('CMSi', cmsi_sld, 1e-6))
    truth = (
        'TRUTH (all contrasts): Si | SiO2 12 A (SLD 3.47, roughness 3 A) | polymer 120 A (SLD 1.0, '
        f'roughness 6 A) | water (roughness 4 A); scale {scale} in every contrast. '
        f'D2O SLD {d2o_sld} (partly exchanged with H2O), H2O SLD {h2o_sld}, CMSi = {CMSI_D2O_FRACTION:.2f} D2O + '
        f'{1 - CMSI_D2O_FRACTION:.2f} H2O by volume, SLD {cmsi_sld:.4f}. Backgrounds: '
        + ', '.join(f'{name} {background:.0e}' for name, _, background in waters)
        + '. Demo: one model per contrast, tied with Link models (structure), equal scales and '
        'the CMSi SLD as an expression of the D2O and H2O SLDs.'
    )
    datasets = []
    for number, (name, sld, background) in enumerate(waters, start=1):
        seed = 29 + number
        model = Model(
            sample=Sample(
                Multilayer(Layer(Material(2.07, 0.0, 'Si'), thickness=0.0, roughness=0.0, name='Si'), name='Superphase'),
                Multilayer(
                    [
                        Layer(Material(3.47, 0.0, 'SiO2'), thickness=12.0, roughness=3.0, name='SiO2'),
                        Layer(Material(1.0, 0.0, 'Polymer'), thickness=120.0, roughness=6.0, name='Polymer'),
                    ],
                    name='Oxide and polymer',
                ),
                Multilayer(Layer(Material(sld, 0.0, name), thickness=0.0, roughness=4.0, name='Water'), name='Subphase'),
                populate_if_none=False,
            ),
            name=name,
            scale=scale,
            background=background,
            resolution_function=PercentageFwhm(RESOLUTION_PERCENT),
        )
        r, sr = simulate(model, q, seed=seed)
        datasets.append(
            ort_dataset(
                f'Polymer film on silicon in {name}',
                f'Si / SiO2 / polymer / {name}',
                truth,
                q,
                r,
                sr,
                data_set=f'{number}_{name}',
            )
        )
    save('linked_film_contrasts.ort', datasets)


#: The temperatures of `film_temperature_series`, in degrees Celsius.
SERIES_TEMPERATURES = tuple(range(20, 80, 5))


def series_film_thickness(temperature: float) -> float:
    """Film thickness of `film_temperature_series` in angstrom: 80 below and 100 above a transition at 45 C."""
    return 80.0 + 20.0 / (1.0 + np.exp(-(temperature - 45.0) / 4.0))


def film_temperature_series(q: np.ndarray) -> None:
    """The film of `film_contrasts.ort` in its three waters at twelve temperatures, one file each.

    A few contrasts measured at many temperatures: many experiments on few models, for the
    Data Explorer, the limit on what the charts draw and the import of many files at once
    (MANY_EXPERIMENTS_DESIGN.md). Only the film thickness changes with temperature, so the
    three files of one temperature are fitted jointly like `film_contrasts.ort`, and the
    fitted thickness against temperature gives the curve of `series_film_thickness`.
    """
    directory = OUTPUT_DIR / 'film_temperature_series'
    directory.mkdir(exist_ok=True)
    waters = (('D2O', 6.36, 1.0, 2e-7), ('H2O', -0.56, 0.95, 5e-6), ('CMSi', 2.07, 1.0, 1e-6))
    seed = 100
    for name, sld, scale, background in waters:
        for temperature in SERIES_TEMPERATURES:
            thickness = round(float(series_film_thickness(temperature)), 2)
            model = Model(
                sample=Sample(
                    Multilayer(Layer(Material(2.07, 0.0, 'Si'), thickness=0.0, roughness=0.0, name='Si'), name='Superphase'),
                    Multilayer(
                        [
                            Layer(Material(3.47, 0.0, 'SiO2'), thickness=15.0, roughness=3.0, name='SiO2'),
                            Layer(Material(2.0, 0.0, 'Film'), thickness=thickness, roughness=5.0, name='Film'),
                        ],
                        name='Loaded layer',
                    ),
                    Multilayer(Layer(Material(sld, 0.0, name), thickness=0.0, roughness=4.0, name='Water'), name='Subphase'),
                    populate_if_none=False,
                ),
                name=name,
                scale=scale,
                background=background,
                resolution_function=PercentageFwhm(RESOLUTION_PERCENT),
            )
            r, sr = simulate(model, q, seed=seed)
            seed += 1
            truth = (
                f'TRUTH: Si | SiO2 15 A (SLD 3.47, roughness 3 A) | film {thickness} A (SLD 2.0, roughness 5 A) | '
                f'{name} (SLD {sld}, roughness 4 A); scale {scale:.2f}, background {background:.0e}. '
                'Only the film thickness depends on the temperature: 80 + 20 / (1 + exp(-(T - 45) / 4)) A, T in C. '
                'Scale and background belong to the water contrast.'
            )
            write_ort(
                f'film_temperature_series/film_{name}_{temperature}C.ort',
                f'Film in {name} at {temperature} C',
                f'Si / SiO2 / film / {name}',
                truth,
                q,
                r,
                sr,
                sample_model=orso_sample_model(
                    stack=f'Si | SiO2 | Film | {name}',
                    layer_definitions={
                        'Si': ('si', 0.0, 0.0),
                        'SiO2': ('sio2', 15.0, 3.0),
                        'Film': ('film', thickness, 5.0),
                        name: (name.lower(), 0.0, 4.0),
                    },
                    material_slds={'si': 2.07, 'sio2': 3.47, 'film': 2.0, name.lower(): sld},
                ),
                sample_parameters={'temperature': fileio.Value(float(temperature), 'degC')},
            )


def fe_on_si_polarized() -> None:
    """Four spin channels of a magnetic Fe film, one plain-text file per channel.

    Written as a polarized measurement typically arrives: one file per channel, the channel in
    the conventional suffix (``_uu``, ``_ud``, ``_du``, ``_dd``) that the import dialog detects.
    The fourth column is the Gaussian sigma of the 5 % dQ/Q resolution, as in the ORSO files.
    """
    film = Layer(
        Material(8.02, 0.0, 'Fe'),
        thickness=200.0,
        roughness=5.0,
        magnetism=LayerMagnetism(rho_m=5.0, theta_m=40.0, name='Fe moment'),
        name='Fe film',
    )
    model = Model(
        Sample(
            Multilayer(Layer(Material(0.0, 0.0, 'Vacuum'), thickness=0.0, roughness=0.0, name='Vacuum'), name='Superphase'),
            Multilayer(film, name='Fe film'),
            Multilayer(Layer(Material(2.07, 0.0, 'Si'), thickness=0.0, roughness=3.0, name='Si'), name='Subphase'),
        ),
        scale=1.0,
        background=BACKGROUND,
        resolution_function=PercentageFwhm(RESOLUTION_PERCENT),
    )
    interface = CalculatorFactory()
    interface.switch('refl1d')  # the calculator with magnetism
    model.interface = interface
    q = np.linspace(0.008, 0.22, 160)
    channels = interface.polarized_reflectivity_profiles(q, model.unique_name)
    sq = (RESOLUTION_PERCENT / 100.0) * q / 2.355
    directory = OUTPUT_DIR / 'polarized'
    directory.mkdir(exist_ok=True)
    header = (
        'Simulated polarized neutron reflectivity, channel {channel}.\n'
        'TRUTH: Vacuum | Fe 200 A (SLD 8.02, roughness 5 A, magnetic SLD 5.0, moment angle 40 deg) | '
        f'Si (SLD 2.07, roughness 3 A); scale 1, background {BACKGROUND:.0e}, dQ/Q {RESOLUTION_PERCENT:g} % FWHM.\n'
        'Qz (1/angstrom)  R  sR  sQz (1/angstrom)'
    )
    for seed, (channel, suffix) in enumerate((('pp', 'uu'), ('pm', 'ud'), ('mp', 'du'), ('mm', 'dd')), start=20):
        reflectivity = np.asarray(channels[channel])
        rng = np.random.default_rng(seed)
        sigma = NOISE_RELATIVE * reflectivity + 0.2 * BACKGROUND
        measured = np.clip(reflectivity + rng.normal(0.0, sigma), 0.1 * BACKGROUND, None)
        np.savetxt(
            directory / f'fe_on_si_{suffix}.dat',
            np.column_stack([q, measured, sigma, sq]),
            header=header.format(channel=channel),
        )


if __name__ == '__main__':
    main()
