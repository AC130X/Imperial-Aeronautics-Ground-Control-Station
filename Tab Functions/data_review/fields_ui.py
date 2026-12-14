from nicegui import ui
from .field_metadata import get_field_tooltip
from .plotting import get_plot_unit


def populate_data_fields(container, parsed_summary):
    """Populate Data Fields from the uploaded flight log."""

    # Remove existing field components
    container.clear()

    time_series = parsed_summary['time_series']
    message_counts = parsed_summary['message_counts']

    # Show frequently used message types first
    priority = ['ATT', 'GPS', 'BARO', 'MODE',
                'BAT', 'POS', 'IMU', 'RATE']

    # Only include messages with a usable time series
    available = [
        msg_type for msg_type, data in time_series.items()
        if 'TimeS' in data and data['TimeS']
    ]

    ordered = (
        [name for name in priority if name in available]
        + sorted(name for name in available if name not in priority)
    )

    # Generate UI components dynamically
    with container:
        for msg_type in ordered:

            count = message_counts[msg_type]

            with ui.expansion(
                f'{msg_type} ({count:,})'
            ).classes('w-full'):

                for field in time_series[msg_type]:

                    if field in ('TimeUS', 'TimeS'):
                        continue

                    field_label = ui.label(field).classes(
                        'text-sm text-gray-600'
                    )

                    tooltip = get_field_tooltip(msg_type, field)
                    if tooltip is not None:
                        field_label.tooltip(tooltip)





def iter_plot_field_groups(parsed_summary, *, include_single_instance=False):
    """Yield the plottable fields for each message type and sensor instance."""
    time_series = parsed_summary['time_series']
    priority = ['ATT', 'GPS', 'BARO', 'MODE', 'BAT', 'POS', 'IMU', 'RATE']

    available = [
        name for name, data in time_series.items()
        if 'TimeS' in data and data['TimeS']
    ]
    ordered = (
        [name for name in priority if name in available]
        + sorted(name for name in available if name not in priority)
    )

    sensor_types = {'IMU', 'GPS', 'BARO', 'MAG', 'BAT'}

    for msg_type in ordered:
        data = time_series[msg_type]
        times = data['TimeS']
        instances = [None]
        is_sensor_instance = False

        if (
            msg_type in sensor_types
            and 'I' in data
            and len(data['I']) == len(times)
        ):
            unique_ids = set(data['I'])
            if (
                1 <= len(unique_ids) <= 4
                and all(
                    isinstance(i, (int, float))
                    and not isinstance(i, bool)
                    and float(i).is_integer()
                    and i >= 0
                    for i in unique_ids
                )
            ):
                is_sensor_instance = True
                if len(unique_ids) > 1 or include_single_instance:
                    instances = sorted(int(i) for i in unique_ids)

        fields = [
            field for field, values in data.items()
            if field not in ('TimeUS', 'TimeS')
            and not (field == 'I' and is_sensor_instance)
            and len(values) == len(times)
            and values
            and isinstance(values[0], (int, float))
            and not isinstance(values[0], bool)
        ]

        if fields:
            for instance in instances:
                yield msg_type, instance, fields



def populate_plot_fields(
    container, parsed_summary, selected_fields, on_toggle, search='',
):
    container.clear()
    checkboxes = {}
    query = (search or '').strip().casefold()

    with container:
        for msg_type, instance, fields in iter_plot_field_groups(parsed_summary):
            matching_fields = [
                field for field in fields
                if query in f'{msg_type}.{field}'.casefold()
            ]
            if not matching_fields:
                continue

            label = f'{msg_type} (I={instance})' if instance is not None else msg_type
            with ui.expansion(label, value=bool(query)).classes('w-full'):
                for field in matching_fields:
                    key = (msg_type, field, instance)
                    checkbox = ui.checkbox(
                        field,
                        value=key in selected_fields,
                        on_change=lambda e, k=key: on_toggle(k, e.value),
                    ).classes('w-full text-sm')
                    checkboxes[key] = checkbox

                    tooltip = get_field_tooltip(msg_type, field)
                    if tooltip is not None:
                        checkbox.tooltip(tooltip)

        if query and not checkboxes:
            ui.label('No matching fields.').classes('text-sm text-gray-500')

    return checkboxes



def populate_plot_setup(container, selected_fields, on_remove, on_clear):
    container.clear()

    with container:
        if not selected_fields:
            ui.label('Select a field or preset to start plotting.').classes(
                'text-sm text-gray-500'
            )
            return

        ui.button('Clear all', on_click=on_clear).props(
            'flat dense no-caps'
        ).classes('self-end')

        ordered_fields = sorted(
            selected_fields,
            key=lambda key: (key[0], key[1], -1 if key[2] is None else key[2]),
        )

        for key in ordered_fields:
            msg_type, field, instance = key
            label = f'{msg_type}.{field}'
            if instance is not None:
                label += f'[{instance}]'

            unit = get_plot_unit(msg_type, field)
            if unit:
                label += f' [{unit}]'

            with ui.row().classes('w-full items-center flex-nowrap gap-1'):
                field_label = ui.label(label).classes(
                    'flex-1 min-w-0 break-words text-sm'
                )
                tooltip = get_field_tooltip(msg_type, field)
                if tooltip is not None:
                    field_label.tooltip(tooltip)

                ui.button(
                    icon='delete',
                    on_click=lambda _, field_key=key: on_remove(field_key),
                ).props('flat round dense aria-label="Remove field"').tooltip('Remove field')



PRESET_TOOLTIPS = {
    ('PM', 'Perf'): 'Shows the maximum loop time and the number of long loops.',
    ('Copter', 'Controller RMS'): (
        'Compares root mean square (RMS) values for the roll, pitch and yaw controllers.'
    ),
}


def populate_plot_presets(container, presets, on_apply):
    def render_level(entries, parent_path=()):
        groups = {}
        for path, fields in entries.items():
            name, *rest = path
            groups.setdefault(name, {})[tuple(rest)] = fields

        for name, children in groups.items():
            full_path = (*parent_path, name)

            if () in children:
                fields = children[()]
                preset_button = ui.button(
                    name,
                    on_click=lambda _, keys=fields: on_apply(keys),
                ).props('flat dense no-caps align=left').classes('w-full')

                tooltip = PRESET_TOOLTIPS.get(full_path)
                if tooltip is not None:
                    preset_button.tooltip(tooltip)

            subfolders = {
                path: fields for path, fields in children.items() if path
            }
            if subfolders:
                with ui.expansion(name).classes('w-full'):
                    render_level(subfolders, full_path)

    container.clear()
    with container:
        if presets:
            render_level(presets)
        else:
            ui.label('No matching presets for this log.').classes(
                'text-sm text-gray-500'
            )