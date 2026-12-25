# Demo datasets for the constraints and multiple-contrast functionality

These datasets, together with the measured ones in `measured/` and the polarized set in
`polarized/` (see the end of this file), are also the source of the example projects on the
Project page, built by `python examples/make_example_projects.py`.

Six simulated neutron reflectometry files (ORSO `.ort`, 4 % noise, 5 % dQ/Q
resolution) for demonstrating the constraint features in the application:
inequality constraints, the derived total film thickness, and the physics-constraint
recipes; and fitting several contrasts of one sample jointly (datasets 5 and 6). Every file was simulated from a **known structure**: the actual values are
recorded in each file's header (`sample.description`) and in the tables below — so
each demo has correct answers to compare against.

Regenerate with `python examples/datasets/generate_datasets.py`.

The files are **self-describing**: each header also contains the sample structure in
the ORSO model language, so there are two ways to load them:

- **Sample › Load a sample › Load sample from file** builds the layer stack for you
  (superphase / one "Loaded layer" assembly with the film layers / subphase), with
  the correct thicknesses, roughnesses and SLDs as starting values. Change the starting
  values before fitting so there is something to find.
- **Experiment › Import experiment data** loads the reflectivity curve (works with a
  hand-built sample too).

For dataset 3 the loaded stack are flattened (8 × [Ti | Ni] becomes 16 layers in
one assembly); rebuild it as a `RepeatingMultilayer` by hand for the constant-period
recipe demo. For dataset 4 the loaded stack is the slab-equivalent of the surfactant;
replace it with a Surfactant Layer assembly for the recipe demo. Datasets 5 and 6
hold three datasets each; the sample is loaded from the first one's header (dataset 6
has none, see there).

---

## 1. `two_layer_film.ort` — thickness + derived total thickness

| layer | material (SLD / 10⁻⁶ Å⁻²) | value |
|---|---|---|
| superphase | air (0.0) | ∞ |
| Film A | MatA (3.0) | **35 Å**, roughness 3 Å |
| Film B | MatB (5.0) | **55 Å**, roughness 3 Å |
| subphase | Si (2.07) | ∞, roughness 2 Å |

The total film thickness is **exactly 90 Å** — think of it as known from
ellipsometry or a QCM measurement.

**Demo script**
1. Load the sample from the file (or build it by hand); set both thicknesses to a
   deliberately wrong 50 / 50 (fit only the two thicknesses, fix everything else;
   scale 1, background 1e-7).
2. *Sample › Advanced › Single constraints*: note the read-only **total_thickness**
   parameter (ƒ badge in the Analysis table) and the "Insert total film thickness"
   button in the expression editor.
3. Add two inequality constraints:
   - ordering: dependent `Film A thickness`, relation **≤**, expression
     `model_film_b_thickness`;
   - budget (`t_A + t_B ≤ 90` rearranged for the editor): dependent
     `Film A thickness`, relation **≤**, expression `90 - model_film_b_thickness`
     (the literal `90` is read in Å, the unit of the dependent parameter).
4. The feasibility warning appears while 50 + 50 > 90 — the fit refuses to start.
   Set the thicknesses to 30 / 50 to make the start point feasible.
5. Select a **Bumps** minimizer (with LMFit the warning badge shows and the fit is
   refused) and fit: the result lands on the 90 Å boundary at the true 35 / 55 split.

Verified: starting from 30 / 50 under both constraints, the
BUMPS fit returns t_A = 35.0, t_B = 55.0 (sum 90.0).

## 2. `swapped_layers.ort` — layer-ordering inequality

| layer | material (SLD) | value |
|---|---|---|
| superphase | air (0.0) | ∞ |
| Top | TopMat (2.5) | **20 Å**, roughness 3 Å |
| Bottom | BottomMat (4.2) | **60 Å**, roughness 3 Å |
| subphase | Si (2.07) | ∞, roughness 2 Å |

**Demo script**: start the fit from the *swapped* guess (60 / 20). Without
constraints the optimizer can wander into an unphysical local minimum; with
`Top thickness ≤ Bottom thickness` the feasibility check first makes you swap the
start values back, and the fit then converges to 20 / 60. Good for showing that
inequalities encode prior knowledge ("the capping layer is thin").

## 3. `ni_ti_multilayer.ort` — physics recipes on a repeating multilayer

| layer | material (SLD) | value |
|---|---|---|
| superphase | air (0.0) | ∞ |
| [Ti / Ni] × 8 | Ti (−1.95), Ni (9.41) | Ti **30 Å**, Ni **70 Å**, period **Λ = 100 Å**, conformal roughness 4 Å |
| subphase | Si (2.07) | ∞, roughness 4 Å |

The first-order Bragg peak at q ≈ 2π/Λ ≈ 0.063 Å⁻¹ pins the period.

**Demo script**: build a `RepeatingMultilayer` (2 layers, 8 repetitions). In
*Sample › Advanced › Physics constraints* toggle **Constant period Λ** (the Ni
thickness becomes dependent and absorbs whatever Ti changes by — one grouped row in
the constraints table) and **Conformal roughness**. Fit only the Ti thickness and
the roughness: the period stays at its set 100 Å while the Ti/Ni split refines to
30 / 70. Also a good dataset for showing `total_thickness` (800 Å of film).

## 4. `dppc_monolayer.ort` — surfactant recipes

| layer | value |
|---|---|
| superphase | air, ∞ |
| DPPC tails (C₃₂D₆₄) | default surfactant-layer geometry |
| DPPC heads (C₁₀H₁₈NO₈P) | — |
| subphase | D2O (6.36), roughness 3 Å |

Simulated from the default `SurfactantLayer` (DPPC) with **area per molecule
48 Å² shared by head and tail**, conformal roughness 3 Å extended to the D2O
subphase.

**Demo script**: build a Surfactant Layer assembly between air and D2O. In
*Physics constraints* toggle **Equal head/tail area per molecule**, **Conformal
roughness**, then **Solvent roughness follows the surfactant** (note it is
unavailable until conformal roughness is on). Fit the tail APM and roughness:
they refine to 48 Å² / 3 Å, and the constraints table shows three grouped recipe
rows instead of many individual ties. The "Mixture fractions sum to 1" card shows
as always-on because the solvated head material normalises internally.

## 5. `film_contrasts.ort` — multiple contrasts

One file, **three datasets**: a dense (non-swelling) film on silicon, measured
under three waters. Only the water changes, so the structure is plain slabs. Each
dataset's header carries its own exact stack. **Load sample from file** builds the
first one, the D2O stack.

| layer | material (SLD / 10⁻⁶ Å⁻²) | value |
|---|---|---|
| superphase (beam side) | Si (2.07) | ∞ |
| oxide | SiO2 (3.47) | **15 Å**, roughness 3 Å |
| film | Film (**2.0**) | **80 Å**, roughness **5 Å** |
| subphase | water | ∞, roughness 4 Å |

| dataset (`data_set`) | water (SLD) | scale | background |
|---|---|---|---|
| `1_D2O` (reference) | D2O (6.36) | 1.00 | 2e-7 |
| `2_H2O` | H2O (−0.56) | 1.00 | 5e-6 |
| `3_CMSi` | CMSi, water contrast-matched to Si (2.07) | 1.00 | 1e-6 |

The scales are equal, as after data reduction. Only D2O has a critical edge (its SLD is
above that of Si), so only the D2O data can fix a scale. The H2O and CMSi scales follow
the D2O scale, as **Add contrast** ties them by default; the example project
*Film in three water contrasts* has the same ties.

**Demo script**
1. *Sample* › **Load sample from file** with `film_contrasts.ort`. This builds
   Si | SiO2 | Film | D2O; the palette is Si, SiO2, Film, D2O. Add two
   materials: `H2O` (−0.56) and `CMSi` (2.07).
2. **Add contrast of the selected model…** with the D2O model selected: replace
   D2O with H2O. The new contrast becomes the selected model, so **select the D2O
   model again** and add the second contrast: replace D2O with CMSi. The new
   models share the D2O model's oxide and film, which are one object in all
   three: editing the film thickness in any model changes all three. Each
   contrast has its own subphase, whose roughness is tied to the D2O one, and its
   scale follows the D2O scale (**Scale** left at `follow reference`): edit both in
   the D2O model.
3. *Experiment* › **Load experiment(s) from file(s)** with the same file. This
   creates three experiments ("Film on silicon in D2O / H2O / CMSi"), all bound
   to the model selected at the time. Pair **each** of the three with its model
   (D2O, H2O, CMSi) in the experiments table.
4. *Analysis*: set each model's background to its value in the table above and
   keep it fixed. Free the oxide thickness, the film thickness, SLD and
   roughness, and the D2O scale. Untick the `sld` and `isld` of `H2O` and
   `CMSi`: a material added with **Add material** starts with them free. Start from a wrong guess, e.g. oxide 25 Å,
   film 70 Å, SLD 1.0, roughness 3 Å. Fit all three: oxide 15.1 Å, film 80.0 Å,
   SLD 2.00, roughness 5.1 Å, D2O scale 0.99. The pooled reduced χ² is about 0.9
   and each dataset's χ²/point is about 0.9 too. The same result came from
   oxide 10 / film 90 / SLD 3.0 and from 20 / 75 / 1.5.
   - **Backgrounds.** Freeing all three, from their values or from a common
     1e-6, gives the same structure and backgrounds within 5 %.
   - **Untick Fit** on two experiments to fit one contrast alone. D2O alone and
     CMSi alone land near the original values; CMSi gives the film thickness
     to ±1.3 Å instead of ±0.05 Å, because the substrate is invisible in that
     contrast. H2O alone, from the guess above, ends in a local minimum
     (reduced χ² about 17).
5. Save and reload the project. The contrasts still share the structure, and
   each experiment keeps its model pairing.

**Variant: linking a contrast built separately.** **Link contrasts** ties models
that already exist, e.g. built by hand or kept from an older project. Here the
CMSi contrast is built as a copy of the D2O model and linked to it, instead of
being added with **Add contrast**.

<!-- DRAFT, not yet followable in the app (2026-10-11): steps 2-4 of this variant
     hit two defects: re-picking a layer's material does not reach the calculator
     until the project is reloaded; and linking needs the waters to be the same kind
     of material. (A third, Add contrast ignoring a replacement that is a density
     material, was fixed in the library on 2026-11-26.) The verified numbers below
     were obtained through the app backend with the calculation refreshed. -->

1. As in step 1, but create the CMSi material by **duplicating D2O** in the
   *Material editor* and setting the copy's name to `CMSi` and its SLD to 2.07.
   Linking matches the two models layer by layer, so the two waters must be the
   same kind of material: D2O from the file is a plain-SLD material, and so is
   its duplicate, while a material added with **+** is a density material.
2. **Add contrast of the selected model…** for H2O only, as in step 2.
3. Select the D2O model and duplicate it in the *Models selector*; rename the
   copy `Film in CMSi`. The copy has its own copies of the materials, under the
   same names. In the *Layer editor*, pick each of its layers' materials again:
   `Si`, `SiO2` and `Film`, so that it shares them with the D2O model, and `CMSi`
   for the subphase.
4. *Sample › Advanced › Link contrasts*: tick the D2O model and `Film in CMSi`,
   keep the D2O model as **Reference model**, and leave **Also tie material SLDs
   and densities** unticked. The preview ticks the oxide and film thicknesses and
   roughnesses, and the subphase roughness; the water SLD is listed unticked. The
   shared materials need no tie, and the CMSi SLD stays its own. Press **Link
   selected models**: "5 parameter(s) tied." The link is one row of the *Model
   links* table, and its five ties are listed below it.
5. Continue with steps 3 and 4 above, pairing the CMSi experiment with
   `Film in CMSi`. The fit is the same as with **Add contrast**: oxide 15.2 Å,
   film 80.0 Å, SLD 2.00, roughness 5.1 Å, D2O scale 0.99, pooled
   reduced χ² 0.89.
6. Select the link in *Model links* and remove one parameter from *Tied
   parameters of link 1*: it is free again in `Film in CMSi`, with the value and
   bounds it had before the link, and the other ties stay. (The oxide and film
   rows read alike, since a layer parameter is named after its assembly,
   `Loaded layer`.)


## 6. `dppc_contrasts.ort` — multiple contrasts of a monolayer (advanced)

One file, **three datasets**: the same DPPC monolayer measured in three contrasts.
The structure is the same in all three; only the deuteration of the tails and the
water differ. Each contrast has its own scale and background.

| dataset (`data_set`) | tails | subphase and head solvent | scale | background |
|---|---|---|---|---|
| `1_dDPPC_D2O` (reference) | C₃₂D₆₄ | D2O (6.36) | 1.00 | 3e-7 |
| `2_dDPPC_ACMW` | C₃₂D₆₄ | ACMW, air-contrast-matched water (0.0) | 1.00 | 1e-6 |
| `3_hDPPC_D2O` | C₃₂H₆₄ | D2O (6.36) | 0.95 | 6e-7 |

Shared structure: area per molecule **52 Å²** (head and tail), tail
**15.0 Å**, head **9.5 Å** with head solvent fraction **0.30**, conformal roughness
**3.5 Å**, which the subphase follows. The water is one material used twice, as
the subphase and as the head-group solvent, so changing the contrast changes both.

The header has no sample model. The ORSO import builds plain slabs only, so it
cannot describe a solvated monolayer. Build the sample by hand. This demo also
exercises the formula substitution and a solvent shared by two layers.

**Demo script**
1. *Sample*: build air | Surfactant Layer | D2O. Use the **same** D2O material for
   the subphase and the head-group solvent. Turn on the **Equal head/tail area per
   molecule**, **Conformal roughness** and **Solvent roughness follows the
   surfactant** recipes. Start from a wrong guess, e.g. tail 20 Å, head 12 Å, APM
   45 Å², solvent fraction 0.1. Add an `ACMW` material with SLD 0.
2. **Add contrast of the selected model…** twice, each time with the **d-DPPC /
   D2O model selected** (a new contrast becomes the selected model, so select the
   reference again before the second one):
   - `d-DPPC / ACMW`: replace D2O with ACMW. This one change swaps both the
     subphase and the head solvent.
   - `h-DPPC / D2O`: give the tail layer the formula `C32H64`.

   Set **Scale** to `own` both times: each contrast gets its own scale.

   Each contrast has its own copy of the surfactant layer, with its parameters
   tied to the reference's: edit the tail thickness, APM, solvation and
   roughness in the d-DPPC / D2O model, and all three follow.
3. *Experiment* › **Load experiment(s) from file(s)** with `dppc_contrasts.ort`.
   This creates three experiments, named after the dataset titles and all bound to
   the model selected at the time. Pair **each** of the three with its model in
   the experiments table.
4. *Analysis*: free the tail and head thicknesses, the APM, the head solvent
   fraction, the roughness, and each model's scale and background. The own
   scales of the two new contrasts start fixed: tick them. Fit.
   - **D2O contrast alone** (untick **Fit** on the other two): the head solvation
     runs to its bound of 0, the head thickness drops to about 8.4 Å, and no
     uncertainties come out. A single contrast cannot tell head hydration from
     head thickness.
   - **All three jointly**: tail 14.1 Å, head 9.25 Å, APM 51.7 Å², solvent
     fraction 0.21, roughness 3.9 Å, with finite uncertainties. Scales and
     backgrounds come back per contrast (h-DPPC scale 0.94). The pooled reduced
     χ² and each dataset's χ²/point are about 1. Verified through the library
     API, starting from the wrong guess above.
5. Save and reload the project. The contrasts still share their structure, and
   each experiment keeps its model pairing.

## 7. `linked_film_contrasts.ort` — linked models and constraints across contrasts

One file, **three datasets** of a polymer film on silicon under three waters,
for the other ways of tying contrasts together. **Add contrast** (dataset 5)
derives a contrast from a model; here each contrast is a model of its own, built
from the same palette materials, and what the contrasts have in common is
expressed afterwards:

- **one structure**: *Sample › Advanced › Link contrasts* ties the layer geometry;
- **one scale**: the sample and its alignment did not change between the
  measurements, so the H2O and CMSi scales equal the D2O scale;
- **one D2O**: the D2O took up some H2O from the air, so its SLD is below the
  nominal 6.36. The silicon-matched water (CMSi) was mixed from it, 38 % D2O and
  62 % H2O by volume, so its SLD is `0.38 * D2O sld + 0.62 * H2O sld` and follows
  the fitted D2O SLD.

| layer | material (SLD / 10⁻⁶ Å⁻²) | value |
|---|---|---|
| superphase (beam side) | Si (2.07) | ∞ |
| oxide | SiO2 (3.47) | **12 Å**, roughness 3 Å |
| film | Polymer (**1.0**) | **120 Å**, roughness **6 Å** |
| subphase | water | ∞, roughness **4 Å** |

| dataset (`data_set`) | water (SLD) | scale | background |
|---|---|---|---|
| `1_D2O` (reference) | D2O (**6.20**) | **0.95** | 2e-7 |
| `2_H2O` | H2O (−0.56) | 0.95 | 5e-6 |
| `3_CMSi` | CMSi = 0.38 D2O + 0.62 H2O (2.0088) | 0.95 | 1e-6 |

The example project **Polymer film, linked contrasts** (Project page › Examples)
is this set-up, ready to fit; its *Single constraints* list shows the two links
and the three expressions. Fitting it (Bumps_lm, from polymer 100 Å / SLD 1.5,
oxide 20 Å, D2O 6.36, scale 1, backgrounds 1e-6) returns polymer 119.9 Å, SLD
1.00, roughness 5.9 Å, oxide 12.0 Å, D2O SLD 6.19 (so CMSi 2.006), scale 0.951
and backgrounds 2.0e-7 / 5.0e-6 / 1.0e-6. To build it by hand:

1. In the *Material editor*, make Si, SiO2, Polymer, D2O, H2O and CMSi
   (duplicate an existing material for each, so that all are plain-SLD materials).
2. Build the D2O model Si | SiO2 | Polymer | D2O, one assembly per layer (the
   parameter lists name a parameter by its model and assembly, so the oxide and
   the polymer stay distinguishable). Duplicate it twice, and in each
   copy pick the palette materials again: Si, SiO2, Polymer, and H2O or CMSi for
   the subphase. Name the models `Film in D2O / H2O / CMSi`.
3. *Experiment* › **Load experiment(s) from file(s)** with this file and pair
   each experiment with its model.
4. *Sample › Advanced › Link contrasts*: tick all three models, keep `Film in D2O`
   as **Reference model** and leave **Also tie material SLDs and densities**
   unticked. The oxide and film thicknesses and roughnesses and the subphase
   roughness are tied; the shared materials need no tie.
5. *Single constraints* › **Add constraint**: `Film in H2O scale` = `Film in D2O
   scale`, the same for CMSi, and `CMSi sld` = `0.38 * D2O sld + 0.62 * H2O sld`.
6. *Analysis*: free the oxide thickness, the film thickness, roughness and SLD,
   the subphase roughness, the D2O SLD (bounds 5.8–6.36), the D2O scale and the
   three backgrounds, and fit.

---

## 8. `film_temperature_series/` — a few contrasts at many temperatures

**36 files**, one dataset each: the film of dataset 5 in its three waters, each
measured at twelve temperatures (`film_D2O_20C.ort` … `film_CMSi_75C.ort`). The
experiments are named "Film in D2O at 20 C" and so on, and each header carries the
temperature (`sample.sample_parameters.temperature`) and that file's exact stack.

Only the **film thickness** changes with temperature, through a transition at
45 °C: 80 + 20 / (1 + exp(−(T − 45) / 4)) Å. Oxide, film SLD and roughnesses are
those of dataset 5, and so are the scale and background of each water.

| T / °C | 20 | 25 | 30 | 35 | 40 | 45 | 50 | 55 | 60 | 65 | 70 | 75 |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| film / Å | 80.0 | 80.1 | 80.5 | 81.5 | 84.5 | 90.0 | 95.5 | 98.5 | 99.5 | 99.9 | 100.0 | 100.0 |

This is the set for the work on many experiments (`MANY_EXPERIMENTS_DESIGN.md`):
more experiments than the charts draw, on three models.

The example project *Film temperature series* on the `Project` page is this set
already loaded: three contrast models, all 36 datasets paired with them, and the
three datasets of 20 °C in the fit. The demo script below builds the same thing
by hand; steps 3 to 5 apply to the example as it opens.

**Demo script**
1. Set up the three models as in steps 1 and 2 of dataset 5, loading the sample
   from `film_D2O_20C.ort`.
2. *Experiment*: select the D2O model, **Import experiment data**, and pick the
   twelve `film_D2O_*.ort` files in one go. The dialog's title names the model
   they go to. All twelve become experiments of the D2O model in one step, and
   the last one is shown alone, since twelve are more than the charts draw.
   Repeat with the H2O model and the CMSi model for 36 experiments.
3. **Select all**: the Data Explorer reads *10 plotted · 36 selected · 36 in
   fit*. The first ten rows have a coloured name, each the colour of its curve.
   Hide one of them: nine are plotted and the others keep their colours.
4. Ctrl+click the twelve D2O rows, or any ten of them, and switch on the
   staggered view: the fringes move to lower q as the film thickens.
5. One temperature: untick **Fit** on every row but the three of, say, 60 °C
   (the charts are not redrawn by the ticks), free the film thickness and fit.
   The value it was simulated with is 99.5 Å. The curve of an experiment at another temperature
   stays visibly off, which is the reason the design fits each temperature on
   its own.

---

## Other things to show with any of the datasets

- **Persistence**: save the project after setting up constraints, reload — the
  inequality rows, recipe toggles and the derived parameter all come back.
- **Engine screening**: with any inequality active, selecting an LMFit/DFO
  minimizer shows the warning message and the fit is refused with a clear message;
  `Bumps_lm` warns that enforcement is weak.
- **Infeasible progress**: force a start just inside the boundary and watch the
  progress line switch to "outside the inequality constraints" when the optimizer
  probes the forbidden region (the meaningless penalty χ² is not displayed).
- **Bayesian**: the DREAM sampler honours the same constraints — the posterior is
  cut off at the constraint boundary (visible in the marginal of t_A + t_B).

---

## Measured data (`measured/`)

Copied from the easyreflectometry library's tutorials, where they are fitted step by step.

| file | sample | instrument | library tutorial |
|---|---|---|---|
| `polymer_film_platypus.ort` | polymer film on Si / SiO2, against D2O | Platypus (ANSTO), from the refnx docs | `fitting/simple_fitting` |
| `dspc_d70_d2o_surf.ort` | tail-deuterated DSPC monolayer on D2O | SURF (ISIS) | `fitting/monolayer` |
| `dspc_contrasts_surf.ort` | DSPC monolayer, three datasets: d13 / D2O, d70 / D2O, d83 / ACMW | SURF (ISIS) | `advancedfitting/multi_contrast` |

## Polarized data (`polarized/`)

`fe_on_si_{uu,ud,du,dd}.dat`: the four spin channels of a magnetic Fe film, simulated by
`generate_datasets.py` (4 % noise, 5 % dQ/Q, as above) and written one file per channel, as a
polarized measurement usually arrives. The suffix is the channel the import dialog detects
(`uu` = R++, `ud` = R+-, `du` = R-+, `dd` = R--).

| layer | value |
|---|---|
| superphase | vacuum |
| Fe film | **200 Å**, SLD 8.02, roughness 5 Å, magnetic SLD **5.0**, moment angle **40°** |
| subphase | Si (2.07), roughness 3 Å |

Load them with **Experiment › Load polarized experiment (file per channel)** on a model with a magnetic Fe layer
(Refl1D calculator). Starting from 180 Å / 3.0 / 60° and fitting the thickness and both magnetic
parameters gives 200 Å / 5.0 / 41°.
