"""Data, model curves, SLD and volume fraction profiles of a project as text files (.dat or .csv).

One file per experiment (per spin channel for a polarized one): the measured
points with the model curve at the same q, smeared with the dataset's own
resolution, as the Analysis page draws it. Two files per model: its SLD
profile, with the magnetic columns when the model is magnetic, and its volume
fraction profile, one column per component.
"""

import csv
import logging
import re
from dataclasses import dataclass
from dataclasses import field
from pathlib import Path

import easyreflectometry
import numpy as np
from easyreflectometry import Project as ProjectLib
from easyreflectometry.sample import volume_fraction_profile

from .experiments import ordered_experiment_items

logger = logging.getLogger(__name__)

FORMATS = ('DAT', 'CSV')

#: Largest spacing (Å) of an exported volume fraction profile, over the library's default extent.
VOLUME_FRACTION_SPACING = 1.0


@dataclass
class _Table:
    """One file's content: a title, named columns and their unit, rows of numbers.

    `notes` are further header lines after the title; a CSV file, which has no
    comment lines, leaves them out.
    """

    title: str
    columns: list[tuple[str, str]]
    values: np.ndarray  # (n_rows, n_columns)
    notes: list[str] = field(default_factory=list)


def export_data(project_lib: ProjectLib, folder: Path, prefix: str, fmt: str) -> list[Path]:
    """Write every experiment and every model's SLD and volume fraction profiles into *folder*; returns the files.

    Files are named ``<prefix>_<experiment>[_<channel>].<ext>``,
    ``<prefix>_<model>_sld.<ext>`` and ``<prefix>_<model>_volume_fraction.<ext>``;
    an existing file of that name is replaced.

    Raises
    ------
    ValueError
        An unknown format, or nothing to export.
    """
    fmt = fmt.upper()
    if fmt not in FORMATS:
        raise ValueError(f'Unknown data format {fmt!r}; one of {FORMATS}.')
    tables = [*_experiment_tables(project_lib), *_sld_tables(project_lib), *_volume_fraction_tables(project_lib)]
    if not tables:
        raise ValueError('There is nothing to export: no experiment and no model.')
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    written, used = [], set()
    for name, table in tables:
        path = folder / _unique(f'{_safe(prefix)}_{_safe(name)}' if prefix else _safe(name), used, fmt.lower())
        _write(table, path, fmt)
        written.append(path)
    return written


def _experiment_tables(project_lib: ProjectLib):
    for key, experiment in ordered_experiment_items(project_lib):
        channels = getattr(experiment, 'available_channels', None)
        if channels is None:
            yield experiment.name, _experiment_table(project_lib, key, experiment, experiment.name, None)
            continue
        for channel in channels:
            title = f'{experiment.name} ({channel.value})'
            yield (
                f'{experiment.name}_{channel.value}',
                _experiment_table(project_lib, key, experiment[channel], title, channel),
            )


def _experiment_table(project_lib: ProjectLib, key, dataset, title: str, channel) -> _Table:
    q = np.asarray(dataset.x, dtype=float)
    r = np.asarray(dataset.y, dtype=float)
    sigma_r = _sigma(getattr(dataset, 'ye', None), q.size)
    sigma_q = _sigma(getattr(dataset, 'xe', None), q.size)
    columns = [('Qz', '1/angstrom'), ('R', ''), ('sR', ''), ('sQz', '1/angstrom')]
    values = [q, r, sigma_r, sigma_q]
    try:
        model = np.asarray(project_lib.model_data_for_experiment_at_index(key, channel=channel).y, dtype=float)
    except (ValueError, NotImplementedError) as error:  # no model, or the engine cannot compute this channel
        logger.info('No model curve for %s: %s', title, error)
        model = None
    if model is not None and model.size == q.size:
        with np.errstate(divide='ignore', invalid='ignore'):
            residual = np.where(sigma_r > 0, (r - model) / sigma_r, np.nan)
        columns += [('R_model', ''), ('residual', '(R - R_model) / sR')]
        values += [model, residual]
    return _Table(title=title, columns=columns, values=np.column_stack(values))


def _sld_tables(project_lib: ProjectLib):
    for index, model in enumerate(project_lib.models):
        try:
            sld = project_lib.sld_data_for_model_at_index(index)
        except Exception as error:  # noqa: BLE001 - one model's profile must not stop the export
            logger.warning('No SLD profile for model %s: %s', model.name, error)
            continue
        columns = [('z', 'angstrom'), ('SLD', '1e-6/angstrom^2')]
        values = [np.asarray(sld.x, dtype=float), np.asarray(sld.y, dtype=float)]
        if project_lib.model_has_magnetism_at_index(index):
            try:
                profiles = project_lib.magnetic_sld_data_for_model_at_index(index)
            except (ValueError, NotImplementedError) as error:
                logger.info('No magnetic profile for model %s: %s', model.name, error)
            else:
                values, columns = _with_magnetic_columns(values, columns, profiles)
        yield (
            f'{model.name}_sld',
            _Table(title=f'SLD profile of {model.name}', columns=columns, values=np.column_stack(values)),
        )


def _volume_fraction_tables(project_lib: ProjectLib):
    """Each model's volume fraction profile, one `phi_<component>` column per component.

    Over the library's default extent, at most VOLUME_FRACTION_SPACING apart:
    the file does not depend on the chart's zoom.
    """
    for model in project_lib.models:
        try:
            profile = volume_fraction_profile(model.sample, max_delta_z=VOLUME_FRACTION_SPACING)
        except ValueError as error:  # e.g. fewer than two layers: the other models are still written
            logger.warning('No volume fraction profile for model %s: %s', model.name, error)
            continue
        z = profile.z
        columns = [('z', 'angstrom')] + [('phi_' + re.sub(r'\s+', '_', label), '') for label in profile.labels.values()]
        notes = [
            f'{z.size} points, {(z[-1] - z[0]) / (z.size - 1):.4g} angstrom apart',
            f'easyreflectometry {easyreflectometry.__version__}',
        ]
        table = _Table(
            title=f'Volume fraction profile of {model.name}',
            columns=columns,
            values=np.column_stack([z, *profile.fractions.values()]),
            notes=notes,
        )
        yield f'{model.name}_volume_fraction', table


def _with_magnetic_columns(values, columns, profiles):
    """Add the magnetic profiles that share the nuclear profile's z (θM is left out where there is no moment)."""
    z = values[0]
    for key, name, unit in (
        ('rho_m', 'rho_M', '1e-6/angstrom^2'),
        ('spin_up', 'SLD_up', '1e-6/angstrom^2'),
        ('spin_down', 'SLD_down', '1e-6/angstrom^2'),
        ('theta_m', 'theta_M', 'deg'),
    ):
        profile = profiles.get(key)
        if profile is None:
            continue
        x, y = np.asarray(profile.x, dtype=float), np.asarray(profile.y, dtype=float)
        if x.size == z.size and np.allclose(x, z):
            column = y
        else:
            # Only where the profile is defined (θM where there is a moment); NaN elsewhere.
            column = np.full(z.size, np.nan)
            positions = np.searchsorted(z, x)
            inside = (positions < z.size) & np.isclose(z[np.minimum(positions, z.size - 1)], x)
            column[positions[inside]] = y[inside]
        values = values + [column]
        columns = columns + [(name, unit)]
    return values, columns


def _sigma(variances, size: int) -> np.ndarray:
    """Standard deviations from variances; NaN when there are none."""
    if variances is None or len(variances) != size:
        return np.full(size, np.nan)
    variances = np.asarray(variances, dtype=float)
    return np.sqrt(np.where(variances >= 0, variances, np.nan))


def _write(table: _Table, path: Path, fmt: str) -> None:
    names = [name for name, _ in table.columns]
    if fmt == 'CSV':
        with open(path, 'w', newline='', encoding='utf-8') as file:
            writer = csv.writer(file)
            writer.writerow([f'{name} ({unit})' if unit else name for name, unit in table.columns])
            writer.writerows([[_number(value) for value in row] for row in table.values])
        return
    units = ', '.join(f'{name}: {unit}' for name, unit in table.columns if unit)
    header = '\n'.join([table.title, *table.notes, units, ' '.join(names)])
    np.savetxt(path, table.values, fmt='%.10g', header=header, comments='# ', encoding='utf-8')


def _number(value: float) -> str:
    return '' if np.isnan(value) else f'{value:.10g}'


def _safe(name: str) -> str:
    """A file-name part from a user-given name."""
    return re.sub(r'[^\w.-]+', '_', str(name)).strip('._') or 'unnamed'


def _unique(stem: str, used: set, extension: str) -> str:
    """``stem.extension``, numbered when two items would get the same name."""
    name, number = f'{stem}.{extension}', 2
    while name.lower() in used:
        name, number = f'{stem}_{number}.{extension}', number + 1
    used.add(name.lower())
    return name
