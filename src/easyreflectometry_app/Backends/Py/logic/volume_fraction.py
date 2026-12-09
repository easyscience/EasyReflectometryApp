"""Volume fraction profile of a model, as the volume fraction chart draws it.

One trace per component (material), in the colour the Structure view gives
that material, evaluated on the z window of the SLD chart beside it.
"""

import math
import warnings

import numpy as np
from easyreflectometry.sample import VolumeFractionWarning
from easyreflectometry.sample import volume_fraction_profile
from easyreflectometry.sample.volume_fraction import NEGATIVE_FRACTION_TOLERANCE

from .material_colors import sample_colors

# The chart reports an inadmissible profile itself (`notice_text`), from the
# returned values. The library's warning holds those values, so the default
# filter would print a new line on every edit and every fit preview.
warnings.filterwarnings('ignore', category=VolumeFractionWarning)

#: Points of a chart grid: one per SPACING Å, but no fewer than MIN_POINTS and no more than MAX_POINTS.
MIN_POINTS = 500
MAX_POINTS = 2000
SPACING = 1.0


def z_window(zmin: float, zmax: float) -> tuple[float, float] | None:
    """(zmin, zmax), or None for a NaN or empty window: the library's default grid."""
    if math.isfinite(zmin) and math.isfinite(zmax) and zmin < zmax:
        return (float(zmin), float(zmax))
    return None


def profile_grid(window: tuple[float, float] | None) -> np.ndarray | None:
    """The grid over a `z_window`, or None (the library's default grid)."""
    if window is None:
        return None
    zmin, zmax = window
    points = min(max(math.ceil((zmax - zmin) / SPACING) + 1, MIN_POINTS), MAX_POINTS)
    return np.linspace(zmin, zmax, points)


def volume_fraction_series(model, materials, grid: np.ndarray | None) -> dict:
    """The volume fraction traces of `model` on `grid` (None: the library's default grid).

    `materials` is the project's materials table, which the colours follow.

    Returns a dict with
        z, fractions   the grid and {component key: phi(z)}, for the series fills
        components     [{key, label, color, dashed}], front to back; `dashed` marks a
                       material that shares its name with another of a different SLD
                       (its label has a " (2)" suffix)
        y_range        [low, high] of the y axis: [0, 1] widened to every value
        notice         why the profile is not physically admissible, or ''
        error          why there is no profile (fewer than two layers, an edited
                       gradient layer, a non-finite value), or ''
    """
    try:
        profile = volume_fraction_profile(model.sample, z=grid)
    except ValueError as error:
        return {
            'z': np.empty(0),
            'fractions': {},
            'components': [],
            'y_range': [-0.02, 1.05],
            'notice': '',
            'error': str(error),
        }
    colors = sample_colors(materials, model.sample)
    components = [
        {
            'key': key,
            'label': label,
            'color': colors.get(profile.materials[key]),
            'dashed': label != profile.materials[key].name,
        }
        for key, label in profile.labels.items()
    ]
    values = np.concatenate(list(profile.fractions.values()))
    spacing = (profile.z[-1] - profile.z[0]) / max(profile.z.size - 1, 1)
    return {
        'z': profile.z,
        'fractions': profile.fractions,
        'components': components,
        'y_range': [min(0.0, float(values.min())) - 0.02, max(1.0, float(values.max())) + 0.05],
        'notice': notice_text(profile.excursions(), spacing),
        'error': '',
    }


def notice_text(excursions: list, spacing: float = SPACING) -> str:
    """One sentence on the components outside [0, 1] (`VolumeFractionProfile.excursions()`), or ''."""
    parts = []
    for excursion in excursions:
        if excursion.phi_min < -NEGATIVE_FRACTION_TOLERANCE:
            parts.append(f"'{excursion.label}' reaches {excursion.phi_min:.2f} at z = {excursion.z_min:.1f} Å")
        if excursion.phi_max > 1.0 + NEGATIVE_FRACTION_TOLERANCE:
            parts.append(f"'{excursion.label}' reaches {excursion.phi_max:.2f} at z = {excursion.z_max:.1f} Å")
    if not parts:
        return ''
    text = (
        f'Volume fraction outside [0, 1]: {"; ".join(parts)}. The roughness around a thin layer is too large '
        'for the slab model there; values are drawn as calculated.'
    )
    if spacing > SPACING:
        text += f' Checked every {spacing:.1f} Å, the displayed resolution.'
    return text
