# Getting started
This tutorial explains how to use EasyReflectometryApp.
Version: 1.8.0

## Home page
EasyReflectometryApp opens on the **Home** page.

![Home page](./tutorials/_images/home.png)

- **A**: Starts your project.
- **B**: Pop-up window with source information.
- **C**: Link to developer documentation.

Below them, **Tutorials** lists the tutorials that can be followed step by step in the app.
The list is folded away when the app starts; click its title to open it. Clicking a tutorial
loads its example project, or starts a new project for those that need none
(asking first if that would discard unsaved work), and opens a panel on the left of the pages.
*Getting started*, the first in the list, is a tour of the pages; its steps are at the end of
this page. For each step the panel gives the instructions, frames
the control to use, and ticks the step off once it is done. **Show me** performs the step,
**Skip step** moves on without it, and **Stop** closes the panel and leaves the project as it
is. A tutorial finished without skipping a step is marked with a tick in the list. The
[model setup](./tutorials/model_def.md), [loading data](./tutorials/load_data.md),
[simple fitting](./tutorials/simple_fitting.md), [several contrasts](./tutorials/multi_contrast.md),
[magnetic layers](./tutorials/magnetism.md) and [polarised data](./tutorials/polarized_data.md)
tutorials show their steps on their pages as well.

## Initialise project

Pressing **A** takes you to the **Project** page.

![Project overview](./tutorials/_images/project.png)

- **1**: Creates a new project: a folder containing experiments and a JSON settings file.
    - A new project needs a name, a description and a save location.
- **2**: Opens an existing project from its JSON file.
- **3**: Continues to the next page, which here is **Sample**.
    - This button appears throughout the app and always takes you to the next page.


If you do not create or select a project, the app starts a default project.
The rest of this tutorial uses that default project.

### Creating a new project
**Create a new project** opens a dialog for the project's name, description and location.
**OK** creates the project; **Cancel** closes the dialog without creating anything.

If the session already contains your own sample, data or fit settings, either built before
any project existed or belonging to the open project, the app first asks what the new
project should start with:

- **Keep sample and data**: the new project starts with what is on screen.
- **Start from scratch**: the new project starts with the default sample and no data.
- **Cancel**: no new project is created.

The dialog also tells you whether the current work has been saved. Starting from scratch
discards any work that was never saved to a project. Nothing is reset until you confirm the
new project's details with **OK**, so cancelling at that point keeps everything as it was.

!!! note

    Later versions cannot open projects saved by EasyReflectometry 1.5 or earlier.
    Re-create them, or open them with EasyReflectometry 1.5.

## Save and settings
Once a project is started, two more buttons appear, with the settings button in the
opposite corner.

![Save Settings](./tutorials/_images/save_setting.png)

- **A**: Save project.
- **B**: Reset to start.
- **C**: Settings, explained in the settings section.

### Automatic saving
Once you have created a project, the app also saves it automatically if it has unsaved
changes at any of these moments:

- when you leave a page;
- after a successful fit, and after a Bayesian sampling run;
- just before a fit starts, before the calculation engine is switched, and before the
  sample is replaced by one loaded from an ORSO file.

The app never saves automatically while a fit is running.

Before each automatic save, the app copies the project file it is about to replace to
`project.json.bak` in the project folder, so you can undo one unwanted automatic save by
hand. Saving with the save button (**A**) does not create a backup.

The **Saved** item in the status bar shows the time of the last save, followed by `(auto)`
if that save was automatic. In that case its tooltip shows the path of the backup. If an
automatic save fails, a dialog tells you once, and the status bar shows **Autosave failed**
until a save succeeds. Your work is still in memory, so use the save button to try again.

To turn off automatic saving, untick **Save automatically** in the **Saving** group of the
`Advanced controls` on the `Project` page. This is an application preference: it is
remembered between sessions and applies to every project.

## Sample structure view
The **Sample** page has a **Structure** tab next to **Reflectivity**. It shows a diagram of
the current model's layer stack, with one coloured box per layer, the ambient medium at the
top and the substrate at the bottom. Layers of the same material share a colour (see the
legend), box heights follow layer thickness, and multilayers with many repetitions are
drawn once with a "× N" badge.

Hover over a box to see its material, SLD, thickness and roughness, and click it to select
that layer in the sidebar editor. The view updates as soon as the model changes, including
after a fit.

The view is a diagram and not drawn to scale. Box heights are limited so that very thin
layers stay visible and very thick ones do not push the others out of view.

## Volume fraction profile
The SLD profile shows the whole sample as one curve. The volume fraction profile splits it
into its materials: for each depth, how much of the volume the lipid heads, the tails, the
solvent, the substrate and so on take up. Use it to check a model while you build it ("is
my solvent fraction what I think?") and to read a fitted result.

![The Volume fraction tab of the Sample page, for the DSPC monolayer example](./tutorials/_images/sample_volume_fraction.png)

On the **Sample** page, the chart under the reflectivity has two tabs, **SLD** and
**Volume fraction**. On the **Analysis** page, **Volume fraction** is the tab next to
**SLD**. The chart draws one model:

- on the **Sample** page, the current model, also when several models are selected in the
  **Models selector**;
- on the **Analysis** page, the model of the current experiment. When several experiments
  are selected and the current one is hidden from the charts, it draws the model of the
  first one that is shown.

Its header names the model. Hover over the header to see what the profile represents.

Each material has one line, filled down to zero, in the colour that the **Structure** view
and its legend give that material. A solvated material is split into the material and
its solvent. Materials with the same name and SLD are drawn as one line, so the solvent of
a surfactant layer and the water below it share the same line. If two materials have the
same name but different SLDs, the second one is drawn dashed and darker, with "(2)" after
its name.

The chart shows the same depths as the SLD chart beside it: the automatic range of the
models the SLD chart shows, or the range you set in **SLD z range**. Zooming or panning
one chart does not change the other.

At each depth, the fractions add up to 1. If the roughness on the two sides of a thin
layer is very different, a fraction can go below 0 or above 1. The slab model is not
physically admissible there. The chart draws the values as calculated, says which material
goes out of range and where, and adds ⚠ to the tab title so you see it from the **SLD**
tab as well.

In the **Plot control** group of `Advanced controls`, on the **Sample** and **Analysis**
pages:

- **Fill volume fraction areas** switches between filled areas and lines only for volume fraction plots;
- **Reverse depth (z) axis** reverses the z axis of the SLD and volume fraction charts on
  both pages.

The profile is also exported:

- **Include volume fraction** in the **Export plots** group of the **Summary** page adds a
  third panel with the current model's profile to the saved figure;
- **Save data, model curves and depth profiles** in the **Export data** group writes one
  `<prefix>_<model>_volume_fraction` file per model, with z and one `phi_<material>` column
  per material, at most 1 Å apart;
- the HTML and PDF reports have a volume fraction figure, with one panel per model.

## A tour of the app, step by step

```{tutorial} Getting started
:id: getting-started
:minutes: 4
:summary: A tour of the pages, from the project to the summary, in a new project.
```

```{tutorial-step} Welcome
:id: welcome
:page: project
:more: tutorial.md#getting-started

EasyReflectometryApp fits models of layered samples to reflectivity data. The pages in the
bar at the top follow the work: `Project`, `Sample`, `Experiment`, `Analysis` and
`Summary`. This panel guides you through them. Controls currently described are framed in red, and
**Show me** does a step for you. **Read more** opens the documentation, the double arrow
folds the panel away, and **Stop** closes it.
```

```{tutorial-step} Projects
:id: get-started
:page: project
:sidebar-tab: basic
:target: project.getStarted
:more: tutorial.md#initialise-project

**Create a new project** asks for a name, a description and a folder. The project is then
saved there, and saves itself as you work. **Open an existing project** opens one saved
before. Until you create one, as now, the app works in a default project that is not saved.
```

```{tutorial-step} Examples
:id: examples
:page: project
:sidebar-tab: basic
:target: project.examples
:more: tutorial.md#initialise-project

Each example is a complete project, with a model and measured data, ready to fit. Most of
the other tutorials load one of these projects.
```

```{tutorial-step} Continue to the Sample page
:id: to-sample
:page: project
:target: project.continue
:done: ui.page == 'sample'
:do: click project.continue
:advance: auto
:more: tutorial.md#initialise-project

Press **Continue** at the bottom of the sidebar. Every page has one, and it takes you to the
next page.
```

```{tutorial-step} The sample
:id: sample
:page: sample
:sidebar-tab: basic
:target: sample.models
:more: tutorials/model_def.md#model-creation-and-editing

The `Sample` page describes the sample as a model. A new project has a default sample, *Model*: air, a
100 Å layer of D₂O and a silicon substrate. The chart shows the reflectivity of that model. The sidebar's groups open and close with a click on their title: open `Models
selector` to see the model.
```

```{tutorial-step} The structure
:id: structure
:page: sample
:target: sample.structureTab
:done: ui.sample_view == 'structure'
:do: click sample.structureTab
:more: tutorial.md#sample-structure-view

Open the **Structure** tab above the chart. It draws the model's layers as a stack, from
the air at the top to the substrate at the bottom.
```

```{tutorial-step} Continue to the Experiment page
:id: to-experiment
:page: sample
:target: sample.continue
:done: ui.page == 'experiment'
:do: click sample.continue
:advance: auto
:more: tutorials/load_data.md#load-data

Press **Continue**.
```

```{tutorial-step} The data
:id: experiment
:page: experiment
:sidebar-tab: basic
:target: experiment.loadData
:more: tutorials/load_data.md#load-data

The `Experiment` page holds the measured data. It is loaded here, from `.ort`, `.dat` or
`.txt` files. The *Loading experimental data* tutorial shows it.
```

```{tutorial-step} Continue to the Analysis page
:id: to-analysis
:page: experiment
:target: experiment.continue
:done: ui.page == 'analysis'
:do: click experiment.continue
:advance: auto
:more: tutorials/simple_fitting.md#the-analysis-page

Press **Continue**.
```

```{tutorial-step} The parameters
:id: analysis
:page: analysis
:sidebar-tab: basic
:target: analysis.parameterTable
:more: tutorials/simple_fitting.md#the-parameter-table

The `Analysis` page fits the model to the data. The table lists the parameters of the
model and of the instrument; ticking **Fit** frees the selected parameter for the fit. **Start fitting**
below needs data, so the *Simple fitting* tutorial uses an example.
```

```{tutorial-step} Continue to the Summary page
:id: to-summary
:page: analysis
:target: analysis.continue
:done: ui.page == 'summary'
:do: click analysis.continue
:advance: auto
:more: tutorials/summary.md

Press **Continue**.
```

```{tutorial-step} The report
:id: summary
:page: summary
:sidebar-tab: basic
:target: summary.export
:more: tutorials/summary.md

The `Summary` page reports the project: the model, the data and the fit. The sidebar
exports it, as HTML or PDF, and its plots.
```

```{tutorial-step} Around the pages
:id: app-bar
:target: appbar.preferences
:more: tutorial.md#save-and-settings

The cog opens the application preferences. Next to it are the online help and the bug
report. On the left of the bar, the first button saves the project and the second starts
again from nothing. The status bar at the bottom shows the project, the number of models
and experiments, the calculation engine, the minimiser and the parameters.
```

```{tutorial-step} Where next
:id: home
:target: appbar.homeTab
:done: ui.page == 'home'
:do: goto home
:advance: auto
:more: tutorial.md#home-page

Open the `Home` page. Its **Tutorials** list, opened with a click on its title, goes on from
here: *Building a model*, then
*Loading experimental data* and *Simple fitting*.
```
