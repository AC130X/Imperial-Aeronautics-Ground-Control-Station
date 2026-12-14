import re
from pathlib import Path
from xml.etree import ElementTree


PRESET_FILES = (
    'mavgraphs.xml',
    'mavgraphs2.xml',
    'ekfGraphs.xml',
    'ekf3Graphs.xml',
)

FIELD_PATTERN = re.compile(
    r'([A-Za-z][A-Za-z0-9_]*)(?:\[(\d+)\])?\.([A-Za-z0-9_]+)(?::2)?'
)


def _parse_preset_fields(expression):
    fields = []

    for token in expression.split():
        match = FIELD_PATTERN.fullmatch(token)
        if match is None:
            return ()

        msg_type, instance, field = match.groups()
        fields.append((msg_type, field, int(instance) if instance is not None else None))

    return tuple(fields)


def load_plot_presets():
    catalog = Path(__file__).with_name('preset_catalog')
    presets = {}

    for filename in PRESET_FILES:
        root = ElementTree.parse(catalog / filename).getroot()

        for graph in root.findall('graph'):
            name = graph.get('name', '').strip()
            if not name:
                continue

            path = tuple(part.strip() for part in name.split('/'))
            for expression in graph.findall('expression'):
                fields = _parse_preset_fields(expression.text or '')
                if fields:
                    presets.setdefault(path, []).append(fields)

    return presets



def resolve_plot_presets(catalog, field_groups):
    available = {}
    for msg_type, instance, fields in field_groups:
        for field in fields:
            available.setdefault((msg_type, field), []).append(instance)

    resolved_presets = {}
    for path, variants in catalog.items():
        for variant in reversed(variants):
            resolved = []

            for msg_type, field, instance in variant:
                instances = available.get((msg_type, field))
                if not instances or (
                    instance is not None and instance not in instances
                ):
                    break

                if len(instances) == 1:
                    selected_instance = None
                elif instance is None:
                    selected_instance = instances[0]
                else:
                    selected_instance = instance

                resolved.append((msg_type, field, selected_instance))
            else:
                resolved_presets[path] = tuple(resolved)
                break

    return resolved_presets