"""Time the Experiment and Analysis pages with many experiments loaded (MANY_EXPERIMENTS_DESIGN.md, stage 0).

    python tools/time_many_experiments.py [--app DIR] [--sizes 1 10 11 100] [--json FILE]

Starts the real application window with the real backend and, for each number of experiments,
loads that many reflectivity files and times what a user does next: a row click, selecting
every row, a Fit tick and one fit preview. A last case loads ten four-channel (polarized)
experiments, the most curves the charts draw at once.

A time is the time the GUI thread was busy, from the action until the window is quiet: the
backend call, the QML handlers and the deferred work of the charts. This is how long the
window does not answer. With `QT_QPA_PLATFORM=offscreen` and `QT_QUICK_BACKEND=software` the
drawing is on the GUI thread and is included; on a real screen Qt draws on another thread and
only the scene update is.

`--app` is the `easyreflectometry_app` folder to run, by default the one of this checkout.
To time an older commit with the same script:

    git archive <commit> src pyproject.toml | tar -x -C <empty folder>
    python tools/time_many_experiments.py --app <empty folder>/src/easyreflectometry_app
"""

import argparse
import inspect
import json
import platform
import statistics
import sys
import tempfile
import time
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
#: A stretch of the event loop shorter than this is idling, not work.
WORK_S = 0.002
#: The window is quiet when it has done no work for this long. Longer than any deferred
#: work of the charts (their 75 ms axis fit, the 200 ms filter debounce).
QUIET_S = 0.4
#: Stop waiting for quiet after this long; a time that reaches it is reported as it is.
LIMIT_S = 60
REPEATS = 3
POINTS = 200
CHANNELS = {'pp': 'uu', 'pm': 'ud', 'mp': 'du', 'mm': 'dd'}


def write_files(folder: Path, count: int) -> list[str]:
    """`count` four-column files of a film on a substrate, each with its own q grid and fringes."""
    urls = []
    for index in range(count):
        q = np.linspace(0.008 + 0.0001 * index, 0.3, POINTS)
        fringes = 1 + 0.5 * np.cos(q * (150 + index))
        r = np.minimum(1.0, (0.012 / q) ** 4) * fringes + 1e-7
        path = folder / f'run_{index:03d}.txt'
        np.savetxt(path, np.column_stack([q, r, 0.05 * r, 0.02 * q]), header='Qz R sR sQz')
        urls.append(path.as_uri())
    return urls


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument('--app', type=Path, default=ROOT / 'src' / 'easyreflectometry_app')
    parser.add_argument('--sizes', type=int, nargs='+', default=[1, 10, 11, 100])
    parser.add_argument('--json', type=Path, help='also write the times to this file')
    arguments = parser.parse_args()
    app_dir = arguments.app.resolve()
    sys.path.insert(0, str(app_dir))

    import EasyApplication
    from Backends.Py import PyBackend
    from PySide6.QtCore import QMetaObject
    from PySide6.QtCore import QObject
    from PySide6.QtCore import QTimer
    from PySide6.QtCore import QUrl
    from PySide6.QtQml import QQmlApplicationEngine
    from PySide6.QtQml import qmlRegisterSingletonType
    from Startup import Application

    app = Application(sys.argv[:1])
    backends = []
    # Before any engine exists (see main.py).
    qmlRegisterSingletonType(QObject, 'Backends', 1, 0, 'PyBackend', lambda engine: backends.append(PyBackend()) or backends[0])
    engine = QQmlApplicationEngine()
    settings = Path(tempfile.mkdtemp()) / 'settings.ini'
    engine.rootContext().setContextProperty('isTestMode', False)
    engine.rootContext().setContextProperty('pySettingsPath', QUrl.fromLocalFile(str(settings)).toString())
    engine.addImportPath(str(app_dir))
    engine.addImportPath(str(Path(EasyApplication.__path__[0]).parent))
    engine.load(QUrl.fromLocalFile(str(app_dir / 'Gui' / 'ApplicationWindow.qml')))
    if not engine.rootObjects():
        sys.exit('The window failed to load')
    window = engine.rootObjects()[0]
    window.setProperty('width', 1600)
    window.setProperty('height', 1000)

    def busy_ms(action=lambda: None) -> float:
        """The GUI thread's working time, from `action` until the window is quiet."""
        start = time.perf_counter()
        action()
        quiet_since = time.perf_counter()
        busy = quiet_since - start
        while QUIET_S > time.perf_counter() - quiet_since and time.perf_counter() - start < LIMIT_S:
            before = time.perf_counter()
            app.processEvents()
            spent = time.perf_counter() - before
            if spent > WORK_S:
                busy += spent
                quiet_since = time.perf_counter()
            time.sleep(0.001)
        return busy * 1000

    def median_ms(actions) -> float:
        return statistics.median(busy_ms(action) for action in actions)

    def open_page(name: str) -> None:
        tab = window.findChild(QObject, f'appbar.{name}Tab')
        tab.setProperty('enabled', True)  # as a loaded project does
        QMetaObject.invokeMethod(tab, 'toggle')
        busy_ms()

    def time_actions(count: int) -> dict:
        """The actions on the Analysis page, with `count` experiments loaded."""
        backend = backends[0]
        analysis = backend.analysis
        everything = list(range(count))
        some = everything[:: max(1, count // REPEATS)][:REPEATS]
        open_page('analysis')
        times = {'row click': median_ms([lambda row=row: backend.analysisSelectExperiments([row]) for row in some])}
        times['select all'] = busy_ms(lambda: backend.analysisSelectExperiments(everything))
        # With every row selected, the most the charts are asked to draw
        ticks = [False, True] * REPEATS
        times['Fit tick'] = median_ms([lambda on=on: analysis.setExperimentIncludedInFit(0, on) for on in ticks])
        times['fit preview'] = median_ms([analysis.fitPreviewReady.emit] * REPEATS)
        return times

    def start_case() -> None:
        QMetaObject.invokeMethod(window, 'resetToInitialState')
        busy_ms()
        open_page('experiment')

    def run() -> None:
        experiment = backends[0]._experiment
        # Before the batch import, the slot took the paths joined by commas.
        joined = inspect.signature(experiment.load).parameters['paths'].annotation is str
        results = {}
        with tempfile.TemporaryDirectory() as folder:
            for count in arguments.sizes:
                start_case()
                urls = write_files(Path(folder), count)
                load = busy_ms(lambda urls=urls: experiment.load(','.join(urls) if joined else urls))
                print(f'{count} loaded in {load:.0f} ms', file=sys.stderr, flush=True)
                results[f'{count}'] = {'load': load, **time_actions(count)}
                print(f'{count} done: {results[str(count)]}', file=sys.stderr, flush=True)

        start_case()
        data = app_dir / 'Tutorials' / 'data'
        rows = [{'path': str(data / f'fe_on_si_{name}.dat'), 'channel': channel} for channel, name in CHANNELS.items()]
        load = busy_ms(lambda: [experiment.loadPolarized(rows) for _ in range(10)])
        results['10 x 4 channels'] = {'load': load, **time_actions(10)}

        report(results)
        app.quit()

    def report(results: dict) -> None:
        machine = f'{platform.processor()}, {platform.platform()}, Python {platform.python_version()}'
        print(f'{app_dir}\n{machine}, Qt platform {app.platformName()}\n')
        print('GUI thread busy time in ms (median of repeated actions)\n')
        actions = list(next(iter(results.values())))
        print(f'{"experiments":<16}' + ''.join(f'{action:>13}' for action in actions))
        for case, times in results.items():
            print(f'{case:<16}' + ''.join(f'{times[action]:>13.0f}' for action in actions))
        if arguments.json:
            arguments.json.write_text(json.dumps({'app': str(app_dir), 'machine': machine, 'ms': results}, indent=2))

    QTimer.singleShot(1000, run)
    sys.exit(app.exec())


if __name__ == '__main__':
    main()
