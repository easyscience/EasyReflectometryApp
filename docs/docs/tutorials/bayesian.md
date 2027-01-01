# Bayesian analysis

Besides the classical minimisers, the app can sample the posterior distribution of the
fitted parameters with the BUMPS DREAM sampler. For each parameter you then get a
distribution instead of a single best value: a median, a credible interval, and the
correlations between parameters.

This tutorial samples the *Polymer film on silicon* example, the system of
[simple fitting](./simple_fitting.md): a polymer film on oxidised silicon, in D2O. Load it
from the examples on the `Project` page.

## 1. Fit first {#fit-first}

On the `Analysis` page, press **Start fitting** with the default minimiser, `Bumps_lm`.
The fit takes a few seconds.

The sampler's chains start close to the current parameter values (see **Initializer**
below). Starting them at the best fit means less burn-in is spent walking towards it.

## 2. Choose the sampler and its settings {#choose-the-sampler-and-its-settings}

Open `Extra controls` › `Minimization method` and choose **BUMPS-DREAM (Bayesian)**, the
first entry of the **Minimizer** drop-down. **Tolerance** and **Max evaluations** are
replaced by the sampler's settings:

![The Minimization method group with BUMPS-DREAM selected](./_images/anal_bayesian_settings.png)

| Setting | Meaning |
|---|---|
| **Samples** | Number of draws to run over all chains together, before thinning. |
| **Burn-in steps** | Generations run and thrown away before recording starts, while the chains settle into the posterior. |
| **Population** | Chains per sampled parameter. The sampler runs population × parameters chains. |
| **Thinning** | Record every n-th generation, to reduce autocorrelation. |
| **Initializer** | Where the chains start: `eps` and `cov` close to the current values, `lhs` and `random` spread over the parameter ranges. |
| **Seed** | The same seed gives the same draws, as long as the settings and the starting values are the same. Left empty, every run gets a new seed, which **Diagnostics** shows. |

A note under **Population** says how many chains and generations the settings give. The sampler
needs at least 7 chains. The settings are saved with the project.

The parameters sampled are the ones selected for fitting in the parameter table of the
`Basic controls`. Each remains between its **Min** and **Max**. **Zero-variance points**
applies to sampling as it does to a fit; see *Limitations* at the end of this page.

### How long a run takes

Each generation evaluates the model once per chain. A run therefore costs about
*chains × burn-in steps + samples* model evaluations, where *chains* is
*population × sampled parameters*.

The example samples 8 parameters. With the default settings (10000 samples, 2000 burn-in
steps, population 10) that is 80 chains and about 170000 evaluations: around 20 minutes on a
laptop. For this tutorial, set

- **Samples** 60000,
- **Burn-in steps** 500,
- **Population** 5.

That is 40 chains and about 80000 evaluations, which took 8 minutes on a laptop. Fewer
chains with a longer burn-in converge better for the same cost than the reverse.

## 3. Run the sampler {#run-the-sampler}

With the Bayesian minimiser selected, the button below the sidebar (on both the
`Basic controls` and the `Extra controls` tabs) reads **Start sampling** instead of
**Start fitting**. Press it.

While the run is in progress, a progress bar and a line of text under the button show how
far it has got: the phase (**Burn-in**, then **Sampling**), the current generation out of
the total, and the elapsed time.

![Sampling in progress](./_images/anal_bayesian_progress.png)

A thin bar along the top of the status bar shows the same, with a short form such as
`Sampling 42 %`, on every page except `Home`. A classical fit, by comparison, has no known
end: its bar only shows that it is running (see [simple fitting](./simple_fitting.md)).

During the run the button reads **Cancel fitting**, and the parameter table cannot be
edited. After you cancel, the progress bar dims and the table stays locked until the
sampler has stopped, so an old run cannot write into the parameters of the next one.
Nothing from a cancelled run is kept: a dialog titled *Cancelled* says so.

Sampling does not change the parameters. They have the same values after a run, finished or
cancelled, as before it.

While a fit or a run is in progress, everything that would change the models is locked: the
`Project`, `Sample` and `Experiment` sidebars, the reset button, the calculation engine and
the model of an experiment. The exports on the `Summary` page are locked too.

## 4. Read the results {#read-the-results}

When the run finishes, a dialog lists the number of posterior draws and the sampled
parameters. Close it to see the results.

### On the charts

Each experiment that was sampled gets two curves on the reflectivity chart of the
`Analysis` page, with their own legend entries:

- **Posterior median**: the median calculated curve over the retained draws.
- **95% credible interval**: the band containing 95 % of the posterior predictive curves.

With several experiments selected, each band has the colour of its model and moves with its
data in the staggered view. A [polarised](./polarized_data.md) experiment has one band per
measured spin channel.

The SLD chart below shows the same pair for the model of each experiment, and for the
magnetic SLD of a magnetic model while its `ρM` curve is shown. The **Volume fraction** tab
shades a band around each component. These bands appear on the `Analysis` page only.

![Posterior median and 95 % credible interval](./_images/anal_bayesian_reflectivity.png)

### The Bayesian Posterior tab

The `Analysis` page has a second main tab, **Bayesian Posterior**. It can be opened once a
run has finished, and has five views:

| View | Shows |
|---|---|
| **Marginals** | Marginal posterior distribution of each sampled parameter, with its median and credible interval. |
| **Corner Plot** | Pairwise parameter correlations together with the marginals. |
| **Traces** | One line per chain against the generation number, for checking mixing and burn-in by eye. The discarded start is shaded, and chains left out as outliers have another colour. |
| **2D Heatmap** | Joint posterior density of any two parameters, chosen with the **X-axis** and **Y-axis** selectors. |
| **Diagnostics** | Convergence diagnostics, and the controls to view the draws differently or to add more, see below. |

![Marginal posterior distributions](./_images/anal_bayesian_posterior.png)

In this run the film comes out 258.9 Å thick (95 % credible interval 258.4–259.3 Å) with
an SLD of 2.42 (2.39–2.44) and a roughness of 8.4 Å (7.7–9.1 Å).

The corner plot has one panel per pair of parameters; scroll to see them all. A round cloud,
like those of the scale, background and oxide thickness at its top left, means the two
parameters are independent. A tilted one means they trade off against each other: the
data fix a combination of the two better than either alone.

![Corner plot](./_images/anal_bayesian_corner.png)

Each view except **Diagnostics** has a **Save** button that saves the plot to disk.

!!! note

    The **Marginals**, **Corner Plot** and **Traces** views are interactive `plotly` plots.
    `plotly` is installed with the app; if it is missing, these views say so and show the
    install command. The rest of the app works as usual.

### Diagnostics

The **Diagnostics** view helps you judge whether the run can be trusted.

**Sampling Configuration** lists the settings and the seed the run used, the number of
chains, what was discarded, the retained draws and the acceptance rate. Remarks on the run
are listed below them, for example that the chain is too short to judge.

**Convergence** has one row per parameter. If its last column, **Status**, is cut off, make the
window wider:

| Column | Meaning |
|---|---|
| **R̂** | Compares the spread within each chain to the spread between chains. Values close to 1 mean the chains agree on the same distribution. |
| **ESS bulk (est.)**, **ESS tail (est.)** | Effective sample size: how many independent draws the correlated chains are worth, for the median and for the limits of the interval. |
| **MCSE** | How far the mean may be off because the number of draws is finite. |
| **τ (generations)** | Autocorrelation time: about how many generations lie between two independent draws. |
| **Geweke z** | Difference between the start and the end of the chains, in standard errors. A large value means the chains were still drifting. |
| **Status** | Whether these numbers are good enough, by the limits below. |

| Status | When |
|---|---|
| `ok` | R̂ is at most 1.01, both ESS are at least 400, and Geweke z is between −2 and 2. |
| `warn` | Between `ok` and `fail`. The medians are usable; the limits of the intervals may still move. |
| `fail` | R̂ is above 1.1, or an ESS is below 100. Do not use the result. |
| `unknown` | Fewer than 50 draws per chain were kept, which is too few to tell. |

![Diagnostics of the run](./_images/anal_bayesian_diagnostics.png)

In this run every parameter is `warn`: both ESS are well above 400, but R̂ is about 1.02,
just over the limit for `ok`. That is good enough for the values quoted above. To get closer
to `ok`, [continue the chain](#continue-the-chain).

If a parameter is `fail`, continue the chain too, or sample again with more samples. Do not
go by the medians and intervals alone: with 5000 samples and 200 burn-in steps this example
gives nearly the same ones, but every parameter is `fail`, so nothing in that run tells you
that they are right.

### Use other draws {#use-other-draws}

The sampler leaves out the start of the chains by itself, and chains that got stuck. Under
**Posterior view** you can choose differently, without sampling again:

- **Discard first stored generations**: how much of the start to leave out. Empty leaves it
  to the sampler, which always leaves out the burn-in. This counts stored generations, not
  the generation numbers of the trace plot, which include the burn-in and the thinning.
- **Extra thinning**: keep every n-th of the remaining generations.
- **Outlier test**: how stuck chains are recognised; `none` keeps every chain.

**Apply** brings all views, the charts and the report up to date. **Credible level (%)**
takes effect as soon as you leave the field.

### Continue the chain {#continue-the-chain}

**Continue** adds the given number of samples to the chain, with no new burn-in. Each
continuation gets a new seed, which is listed with the settings. If you cancel it, the draws
made until then are kept.

## When results are discarded

Posterior results belong to one run of one model. The app clears them (the chart
overlays, the posterior tab and the results dialog) when:

- a project is created, loaded or reset,
- a classical fit is started,
- a new sampling run is started.

The draws belong to the model and data that were sampled. When you change them (a layer, a constraint, a
parameter that was not sampled, the limits or the **Fit** box of a parameter, the
resolution, or the calculation engine), the bands disappear from the charts and the report, and **Apply** and
**Continue** are disabled with the reason shown. Undo the change to get them back, or sample
again. A new value for a sampled parameter does not matter.

The posterior is not saved with the project.

## In the report

After a run, the [report](./summary.md) has a *Bayesian analysis* section with the settings,
the seed, and the median, interval and status of each parameter. Its reflectivity figure
shows the bands.

## Limitations

- The sampler needs the uncertainty of each point. A plain-text data file must have an
  uncertainty column to be loaded at all. An ORSO file can be loaded without one, but
  sampling it is refused with a message: every point has zero uncertainty, so there is no
  likelihood to sample. To sample such data anyway, set **Zero-variance points** to
  `mighell`. That is a chi-square correction, not a true likelihood, so do not read the
  credible intervals as measurement uncertainties.
- If only some points have zero uncertainty, **Zero-variance points** decides how they are
  handled. The default, `hybrid`, applies the same Mighell correction to those points and
  treats the other points as usual.
