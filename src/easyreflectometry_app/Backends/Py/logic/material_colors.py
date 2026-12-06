"""Material colours, shared by the Structure view and the volume fraction chart."""

from easyreflectometry.model.model import COLORS


class MaterialColors:
    """Material name -> palette color; project materials by table position,
    unknown (ad-hoc) materials by first-seen order. Solvated materials are
    keyed on their inner dry material so the solvent does not change the color."""

    def __init__(self, materials):
        self._by_name = {material.name: COLORS[i % len(COLORS)] for i, material in enumerate(materials)}
        self._next_index = len(materials)

    def get(self, material) -> str:
        name = getattr(material, 'material', material).name
        if name not in self._by_name:
            self._by_name[name] = COLORS[self._next_index % len(COLORS)]
            self._next_index += 1
        return self._by_name[name]


def sample_colors(materials, sample) -> MaterialColors:
    """The colours of `materials` (the project's table), having seen `sample`'s layers top to bottom.

    A material that is not in the table takes the next colour in first-seen
    order, so the order in which a view looks materials up decides their
    colours. Every view that colours a sample's materials starts from this
    one walk, the Structure view's, so a material has one colour in all of them.
    """
    colors = MaterialColors(materials)
    for assembly in sample:
        if assembly.type == 'Gradient-layer':
            colors.get(assembly.front_material)
            colors.get(assembly.back_material)
        else:
            for layer in assembly.layers:
                colors.get(layer.material)
    return colors
