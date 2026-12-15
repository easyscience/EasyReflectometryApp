# Loading experimental data

## Load data

EasyReflectometryApp loads experimental data from `.ort` (ORSO), `.dat` and `.txt` files.
A text file needs at least three columns, q, R and the uncertainty of R, and may have a
fourth, the q-resolution of each point. An ORSO file can hold several datasets, for example
one per contrast.

Open the `Experiment` page: press **Continue** on the `Sample` page, or select the page
once a project or an example is loaded. In the `Experimental data` group, press
**Load experiment(s) from file(s)** and pick one or more files.

Here `polymer_film_platypus.ort` from
[`examples/datasets/measured`](https://github.com/easyScience/EasyReflectometryApp/tree/master/examples/datasets/measured)
is loaded:

![The Experiment page with a measured dataset loaded](./_images/exp_load.png)

Each dataset is listed in the `Data Explorer`, with the model it is fitted with in the
`Model` column. The loaded data is drawn in the main window. To read a measured point, move the
cursor near it. The tooltip snaps to the nearest visible point, so you do not have to hit
the marker exactly, and gives its q and R (R(q)×q⁴ in that plot mode); the speech-bubble
button above the chart turns it off. The `Plot control` group of the `Advanced controls` changes the axes (a
linear R(q) axis, a logarithmic q axis, R(q)×q⁴) and the markers, see
[simple fitting](./simple_fitting.md).

## Instrumental parameters

Once data is loaded, the `Instrumental parameters` group shows the scale, background and
resolution that apply to it:

- **Scaling**: scale factor applied to the calculated reflectivity.
- **Background**: level at which the data meets the experimental background.
- **Resolution**: which instrumental resolution smears the calculated curve. *Constant
  dq/q* is the model's resolution, a percentage of q (FWHM), typed in the field next to it.
  *From data* is the resolution column of the data file. See below.

These belong to the model the selected experiment is fitted with. With several contrasts,
each experiment has its own model, so selecting another experiment in the `Data Explorer`
shows that experiment's values. Here the H2O contrast of
*Film in three water contrasts* is selected:

![The instrumental parameters of the selected experiment](./_images/exp_data.png)

The same scale and background, and the constant resolution, are listed in the parameter
table of the `Analysis` page, where they can be fitted.

## Resolution of the data

If a file has a fourth column (`sQz`, the q-resolution of each point), the app keeps that
resolution. The fit, the calculated curve and residuals on the `Analysis` page, the Bayesian
sampling and its band, and the report all smear each dataset with its measured resolution.
This applies to every dataset, including several datasets sharing one model (other angles
or contrasts) and each channel of a polarised experiment.

The **Resolution** selector shows this as *From data*. Choose *Constant dq/q* to smear the
selected experiment with the model's percentage instead, for example when the measured
resolution looks wrong, or to fit the resolution. The measured column is kept, so choosing
*From data* again brings it back. *From data* is disabled for data without a resolution
column; those are always smeared with the model's percentage. For a polarised experiment
the choice applies to every channel, and *From data* needs a resolution column in each.

The percentage belongs to the model: 5 % unless you change it, and the `Sample` page uses
it for simulations. Experiments on *Constant dq/q* that share a model share it, so changing
it for one changes it for the others. Loading data does not change it.

The constant resolution can be fitted like scale and background: tick **Fit** on the
`resolution` row of the parameter table on the `Analysis` page. A measured resolution is
never fitted. While every experiment of a model uses *From data*, the model's `resolution`
row reads *unused (resolution from data)* and cannot be ticked, since the data could not
constrain it, and switching the last experiment to *From data* unticks it.

A project saved by an earlier version may hold a resolution that is neither choice, for
example a fixed percentage of the data's own or polarised channels that differ. The
selector then describes it (`5 % (own)`, `Mixed`) until you pick one of the two.

## Several files of one contrast

A contrast is often measured as several curves, one per incident angle or wavelength band.
Load the first file, keep its experiment selected, and press
**Add file(s) to the selected experiment** to merge the other files into it. The points are
sorted by q and each has its own resolution, so overlapping q ranges measured with
different widths fit correctly.

If you add a file without a resolution column to measured data, its points get the model's
percentage resolution, and the app tells you:

![Adding a file without a resolution column to measured data](./_images/exp_append.png)

The button is disabled until an experiment is loaded, and for polarised experiments,
because their channels are separate datasets.

## Polarised data

To load a measurement with several spin channels, use the third button,
**Load polarized experiment (file per channel)**. It takes one file per channel and asks
how to assign them. See [polarised data](./polarized_data.md).

## Loading a measurement, step by step

```{tutorial} Loading experimental data
:id: load-data
:data: measured/polymer_film_platypus.ort
:minutes: 4
:summary: Load a measured dataset into a new project and look at it on the Experiment page.
```

```{tutorial-step} The measurement
:id: intro
:page: project
:more: load_data.md#load-data

A new, empty project is open. You will load `polymer_film_platypus.ort` into it: a polymer film
on silicon measured against D₂O on Platypus. The file has four columns: q, R, the
uncertainty of R and the q-resolution of each point.
```

```{tutorial-step} Open the Experiment page
:id: open-experiment
:target: appbar.experimentTab
:done: ui.page == 'experiment'
:do: goto experiment
:advance: auto
:more: load_data.md#load-data

Select the `Experiment` page in the bar at the top.
```

```{tutorial-step} Load the file
:id: load-file
:page: experiment
:sidebar-tab: basic
:target: experiment.loadData
:done: experiments.names.count('Example data file from refnx docs') >= 1
:do: call experiment.load "{data}/polymer_film_platypus.ort"
:show-me: from-start
:more: load_data.md#load-data

Press **Load experiment(s) from file(s)** and pick `polymer_film_platypus.ort`. The file
dialog opens in the folder containing the required file.
```

```{tutorial-step} The Data Explorer
:id: explorer
:page: experiment
:sidebar-tab: basic
:target: experiment.dataExplorer
:more: load_data.md#load-data

The dataset is listed under the title from the file, *Example data file from refnx
docs*. The `Model` column names the model it is fitted with: *Model*, the only model of a
new project.
```

```{tutorial-step} The chart
:id: chart
:page: experiment
:target: experiment.reflectivityChart
:more: load_data.md#load-data

The measured points are drawn with their uncertainties. Move the cursor near a point to
read its q and R: the tooltip snaps to the nearest visible point. The speech-bubble button
above the chart turns it off.
```

```{tutorial-step} The instrumental parameters
:id: instrumental
:page: experiment
:sidebar-tab: basic
:target: experiment.instrumentalParameters
:more: load_data.md#instrumental-parameters

These belong to the model the dataset is fitted with. **Background** starts at the lowest
measured reflectivity, `9.27e-8`. **Resolution** shows *From data*: the file has a
resolution column, so each point is smeared with its own measured resolution. *Constant
dq/q* would use the model's percentage instead, which can be fitted.
```

```{tutorial-step} More files of the same contrast
:id: append
:page: experiment
:sidebar-tab: basic
:target: experiment.appendData
:more: load_data.md#several-files-of-one-contrast

Another angle or wavelength band of the same contrast is merged into the selected
experiment with **Add file(s) to the selected experiment**. The points are sorted by q,
and each has its own resolution.
```

```{tutorial-step} Plot R(q)×q⁴
:id: rq4-on
:page: experiment
:sidebar-tab: advanced
:target: experiment.plotControl
:done: plot.rq4
:do: call plotting.togglePlotRQ4
:more: load_data.md#load-data

Open the `Plot control` group and tick **Plot R(q)×q⁴**. Multiplying by q⁴ takes out the
steep fall of the reflectivity, so the fringes stand out over the whole q range. Where the
curve climbs at high q, the data has reached the background.
```

```{tutorial-step} Back to R(q)
:id: rq4-off
:page: experiment
:sidebar-tab: advanced
:target: experiment.plotControl
:done: not plot.rq4
:do: call plotting.togglePlotRQ4
:more: load_data.md#load-data

The setting applies to the charts of every page. Untick **Plot R(q)×q⁴** to go back to
R(q).
```

```{tutorial-step} Open the Analysis page
:id: analysis
:target: appbar.analysisTab
:done: ui.page == 'analysis'
:do: goto analysis
:advance: auto
:more: simple_fitting.md#the-analysis-page

The scale and background are listed in the parameter table of the `Analysis` page, where
they can be fitted, and so is the constant resolution. Select the `Analysis` page to finish.
```
