# Settings
The cog button in the top right corner opens the **Preferences** dialog from any page. Its
settings apply to the whole application rather than to one project. A change takes effect
as soon as you make it, and **OK** closes the dialog.

![The Prompts tab of the Preferences dialog](./_images/setting_overview.png)

The dialog has five tabs.

## Prompts
**Enable tool tips** shows the short explanations that appear when you hover over a
button, a field or a table cell. Untick it to turn most of them off; a few fields, such as
the minimiser settings on the `Analysis` page, keep theirs. **Enable user guides** is
greyed out: the app has no user guides yet.

## Updates
**Check now**, like **Check for updates** on the `Home` page, asks GitHub for the latest
released version. When it is newer than the running one, a dialog shows both versions and
what changed since the running one (the changelog of every newer version). Otherwise the
dialog says that the app is up to date, or that the check failed (for example, without an
internet connection).

In the installed app, **Download and Install** downloads the new installer for your system
(a few hundred MB), with its progress in the dialog: **Hide** lets it go on while you work,
and the dialog comes back when it is done. **Close and Install** then closes the app (asking
first about unsaved changes) and starts the installer. On its **Installation Folder** page,
choose **Remove the earlier version** to replace the running version. **Later** keeps the
downloaded installer while the app stays open: the next check offers it again.

Run from the Python package (`pip install`), or when a release has no installer for your
system, the dialog offers **Open Release Page** instead, to download it from the browser.

With **Check on application start** ticked, the installed app makes the same check a few
seconds after it starts, and only says something when there is a newer version. A run from
the Python package checks only when asked.

New versions are also listed on the [installation](../installation.md) page and on the
[releases page](https://github.com/EasyScience/EasyReflectometryApp/releases).

## Appearance

![The Appearance tab of the Preferences dialog](./_images/setting_appearance.png)

- **Theme**: `Light`, `Dark`, or `System` to follow the operating system.
- **1D plotting** is greyed out. The charts are always drawn with `QtCharts`.
- **Auto collapse**: when you expand a group in a sidebar, the other groups on that page
  collapse, so only one is open at a time. Untick it to keep several groups open.

## Experimental
- **Zoom** scales the whole interface from 100 % to 150 %. The app starts at 100 % again
  the next time you open it.
- **Language** is empty: the app is available in English only.

## Develop
**Logging level** chooses how much the app reports in the terminal it was started from:
`Debug`, `Info`, `Error` or `Disabled`. It is meant for developers. In this version the
choice is saved but does not change what the terminal shows.
**Logging to** is greyed out.

The app remembers the tool tips, update, theme, auto collapse and logging choices for the
next session. The **Save automatically** preference is not in this dialog; it is in the
`Advanced controls` of the `Project` page (see [getting started](../tutorial.md)).
