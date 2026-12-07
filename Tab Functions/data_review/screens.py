import json
from pathlib import Path
from nicegui import app, ui
from .plot_export import EXPORT_FORMATS
import plotly.graph_objects as go

MAP_STATIC_DIR = Path(__file__).resolve().parent / 'static'
CESIUM_TOKEN_FILE = MAP_STATIC_DIR.parent / 'tokens' / 'cesium_token.txt'
MAP_AVAILABLE = (
    (MAP_STATIC_DIR / 'cesium_map.html').is_file()
    and (MAP_STATIC_DIR / 'cesium' / 'Cesium.js').is_file()
)

if MAP_AVAILABLE:
    app.add_static_files('/data-review-map', MAP_STATIC_DIR)

def read_cesium_ion_token():
    try:
        return CESIUM_TOKEN_FILE.read_text(encoding='utf-8-sig').strip()
    except (OSError, UnicodeError):
        return ''


# 1. Upload Screen

def render_upload_screen(on_upload):
    with ui.column().classes('w-full gap-4 p-4') as screen:
        ui.label('Flight Data Review').classes('text-2xl font-bold')
        ui.separator()

        with ui.column().classes(
            'relative w-full items-center justify-center gap-3 p-6 rounded-xl'
        ).style(
            'border: 2px dashed #dddddd; '
            'max-width: 860px; '
            'min-height: 280px; '
            'margin-inline: auto; '
            'margin-top: clamp(24px, calc(30vh - 115px), 200px);'
        ):
            # Invisible upload component covering the drop zone
            uploader = ui.upload(
                on_upload=on_upload,
                on_rejected=lambda: ui.notify(
                    'File rejected by uploader',
                    type='warning',
                ),
                auto_upload=True,
            ).style(
                'position: absolute; inset: 0; '
                'width: 100%; height: 100%; '
                'opacity: 0; z-index: 1;'
            )

            ui.icon('cloud_upload', size='3rem').classes(
                'relative z-10 pointer-events-none'
            )

            ui.label('Drag & Drop Flight Log').classes(
                'text-lg font-semibold relative z-10 pointer-events-none'
            )

            ui.label('or select a .BIN file from your computer').classes(
                'text-sm font-medium relative z-10 pointer-events-none'
            )

            ui.button(
                'Select File',
                icon='folder_open',
                on_click=lambda: uploader.run_method('pickFiles'),
            ).classes(
                'relative z-20 bg-blue-500 text-white px-4 py-2 rounded-lg'
            )


        with ui.dialog().props('persistent') as upload_dialog:
            with ui.card().classes('items-center gap-3 px-8 py-6'):
                ui.spinner(size='2rem')
                upload_status_label = ui.label('Reading flight log…').classes(
                    'text-base font-medium'
                )

    return screen, uploader, upload_dialog, upload_status_label

    




# 2. Review Workspace
def render_review_workspace(on_close, get_series, on_plot, on_3d):

    with ui.column().classes('w-full gap-4 p-4') as screen:

        # Header: title + current log file + close button
        with ui.row().classes('w-full items-center justify-between'):
            ui.label('Flight Data Review').classes('text-2xl font-bold')

            with ui.row().classes('items-center gap-2'):
                ui.icon('description').classes('text-green-700')

                filename_label = ui.label('FlightLog.BIN').classes('text-base font-medium max-w-48 truncate')

                ui.button(icon='close',on_click=on_close).props('flat round dense').tooltip('Close file')

        
        ui.separator()

        # Main workspace: Data Fields + Visualisation Cards
        with ui.row().classes('w-full flex-nowrap items-start gap-8'):

            # Left side: Data Fields
            with ui.column().classes('w-56 shrink-0 gap-2'):

                with ui.row().classes('items-center gap-2'):
                    ui.icon('list_tree')
                    ui.label('Data Fields').classes('text-lg font-semibold')

                ui.separator()


                # Dynamic Data Fields Container
                with ui.column().classes(
                    'w-full overflow-y-auto gap-1'
                ).style(
                    'max-height: max(180px, calc(100dvh - 240px));'
                ) as fields_container:
                    ui.label('No flight log loaded').classes('text-sm text-gray-500')
                

                

            # Right side: Plots + 3D Flight Recreation
            with ui.element('div').classes(
                'flex-1 min-w-0 grid grid-rows-2 gap-4'
            ).style('height: max(420px, calc(100dvh - 220px));'):
                for title, icon, image, fit, on_open in (
                    ('Plots', 'show_chart', 'plot.png', 'contain', on_plot),
                    ('3D Flight Recreation', 'public', '3D.png', 'cover', on_3d),
                ):
                    with ui.card().classes(
                        'w-full min-h-0 gap-3 border border-gray-200 rounded-xl p-4 '
                        'cursor-pointer hover:border-blue-400 hover:shadow-md transition-all'
                    ).style(
                        'display: grid; '
                        'grid-template-rows: auto minmax(0, 1fr);'
                    ).on('click', on_open):
                        with ui.row().classes('w-full items-center justify-between'):
                            with ui.row().classes('items-center gap-2'):
                                ui.icon(icon)
                                ui.label(title).classes('text-lg font-semibold')

                            ui.icon('chevron_right')

                        ui.image(f'/data_review_graphs/{image}').classes(
                            'w-full h-full min-h-0 rounded-lg'
                        ).props(f'fit={fit}')

    return screen, filename_label, fields_container




# Plot Workspace
def render_plot_workspace(on_back, on_save_plot, *, on_open_3d, on_play_toggle):

    with ui.column().classes('w-full gap-4 p-4') as screen:

        # Header
        with ui.row().classes('w-full items-center justify-between'):

            with ui.row().classes('items-center gap-2'):
                ui.button(
                    icon='arrow_back',
                    on_click=on_back
                ).props('flat round dense')

                ui.label('Plot Workspace').classes(
                    'text-2xl font-bold'
                )

            plot_filename = ui.label('').classes(
                'text-base font-medium'
            )

            with ui.row().classes('items-center gap-2'):
                ui.button(
                    'Open 3D',
                    icon='flight',
                    on_click=on_open_3d,
                ).props('outline')

                export_format = ui.select(
                    options={
                        key: label for key, (label, _) in EXPORT_FORMATS.items()
                    },
                    value='png',
                    label='Format',
                ).props('dense outlined').classes('w-28')

                async def save_selected_format():
                    await on_save_plot(export_format.value)

                ui.button('Save Plot', icon='save', on_click=save_selected_format)

        ui.separator()


        # Main plotting area
        with ui.row().classes(
            'w-full flex-nowrap items-start gap-6'
        ):

            # Left side: Dynamic Field Selection
            with ui.column().classes('w-56 shrink-0 gap-3'):

                # Plots Setup
                with ui.expansion('Plots Setup', value=True).classes('w-full'):
                    plot_setup_container = ui.column().classes(
                        'w-full max-h-48 overflow-y-auto gap-1'
                    )

                # Presets               
                with ui.expansion('Presets').classes('w-full'):
                    plot_presets_container = ui.column().classes('w-full gap-1')

                # Plot Individual Field
                with ui.expansion('Plot Individual Field', value=True).classes('w-full'):
                    plot_field_search = ui.input(
                        placeholder='Type here to filter...',
                    ).props('dense outlined clearable').classes('w-full')
                    plot_field_search.props['debounce'] = 200

                    with ui.column().classes(
                        'w-full max-h-[520px] overflow-y-auto gap-1'
                    ) as plot_fields_container:
                        ui.label('No fields available')


            # Right side: Interactive Plot
            with ui.column().classes('flex-1 min-w-0 gap-3'):
                with ui.card().classes('relative w-full p-3'):
                    plot_chart = ui.plotly(
                        go.Figure()
                    ).classes('w-full h-[520px]')

                    legend_hint = ui.label(
                        'Click a legend item to show or hide its curve.'
                    ).classes('self-end text-xs text-gray-500 pointer-events-none')
                    legend_hint.style('display: none')

                    plot_chart.on(
                        'plotly_afterplot',
                        js_handler=f'''
                            () => {{
                                const plot = document.getElementById('{plot_chart.html_id}');
                                const hint = document.getElementById('{legend_hint.html_id}');
                                if (!plot || !hint) return;

                                const legend = plot.querySelector('.infolayer .legend');
                                if (!legend) {{
                                    hint.style.display = 'none';
                                    return;
                                }}

                                const legendBox = legend.getBoundingClientRect();
                                const left = legendBox.right + 16;
                                hint.style.display = 'block';
                                hint.style.whiteSpace = 'nowrap';

                                if (left + hint.offsetWidth > plot.getBoundingClientRect().right) {{
                                    hint.style.position = 'static';
                                    hint.style.whiteSpace = 'normal';
                                    return;
                                }}

                                hint.style.position = 'absolute';
                                const cardBox = hint.offsetParent.getBoundingClientRect();
                                const firstItem = legend.querySelector('g.traces') || legend;
                                const itemBox = firstItem.getBoundingClientRect();
                                const top = itemBox.top + (itemBox.height - hint.offsetHeight) / 2;
                                hint.style.left = (left - cardBox.left) + 'px';
                                hint.style.top = (top - cardBox.top) + 'px';
                            }}
                        ''',
                    )

                with ui.column().classes('w-full items-center gap-2 py-2'):
                    with ui.row().classes('items-center justify-center gap-3'):
                        plot_play_button = ui.button(
                            'Play',
                            on_click=on_play_toggle,
                        ).props('outline dense')

                        plot_time_label = ui.label(
                            'Current time: --:--.--'
                        ).classes('text-sm font-medium tabular-nums')

                    ui.label(
                        'Click Open 3D, then Open Plots to enable playback here.'
                    ).classes(
                        'text-sm text-slate-600 text-center'
                    ).bind_visibility_from(
                        plot_play_button, 'enabled', backward=lambda enabled: not enabled,
                    )

    return (
        screen, 
        plot_chart, 
        plot_filename, 
        plot_fields_container, 
        plot_setup_container, 
        plot_field_search,
        plot_presets_container,
        plot_play_button,
        plot_time_label,
    )

class FlightViewToggle(ui.toggle):
    def _update_options(self) -> None:
        super()._update_options()
        for option, slot_name in zip(self.props['options'], self.options):
            option['slot'] = slot_name



def render_3d_workspace(
        on_back, on_seek, on_play_toggle, on_pause, *, 
        playback_speed, on_speed_change, on_jump, on_open_plots,
        get_map_data, on_save_3d_view,
    ):

    with ui.column().classes('w-full gap-4 p-4') as screen:

        # Header
        with ui.row().classes(
            'w-full items-center justify-between'
        ):

            with ui.row().classes('items-center gap-2'):

                ui.button(
                    icon='arrow_back',
                    on_click=on_back
                ).props('flat round dense')

                ui.label('3D Flight Recreation').classes(
                    'text-2xl font-bold'
                )

            filename_label = ui.label('').classes(
                'text-base font-medium'
            )

            with ui.row().classes('items-center gap-2'):
                ui.button(
                    'Open Plots',
                    icon='show_chart',
                    on_click=on_open_plots,
                ).props('outline')

                with ui.row().classes('items-center gap-2') as export_controls:
                    export_format = ui.select(
                        options={
                            key: label for key, (label, _) in EXPORT_FORMATS.items()
                        },
                        value='png',
                        label='Format',
                    ).props('dense outlined').classes('w-28')

                    async def save_selected_3d_format():
                        await on_save_3d_view(export_format.value)

                    with ui.element('div').classes('inline-flex'):
                        save_3d_button = ui.button(
                            'Save 3D View',
                            icon='save',
                            on_click=save_selected_3d_format,
                        ).props('color=grey-6')
                        save_3d_button.disable()
                        ui.tooltip('Pause playback to save the 3D view.').bind_visibility_from(
                            save_3d_button, 'enabled', backward=lambda enabled: not enabled,
                        )

        ui.separator()

        # 3D Flight Viewer
        with ui.card().classes('w-full p-3'):
            view_mode = FlightViewToggle(
                {'plotly': 'Plotly 3D', 'map': 'Real Map'},
                value='plotly',
            )
            view_mode.add_slot(
                'plotly',
                '<q-tooltip>View local displacement and altitude relative to '
                'the first valid GPS fix, in metres.</q-tooltip>',
            )
            view_mode.add_slot(
                'map',
                '<q-tooltip>Replay the flight over satellite imagery and '
                'terrain with a 3D aircraft model.</q-tooltip>',
            )
            view_mode.set_visibility(MAP_AVAILABLE)
            export_controls.bind_visibility_from(
                view_mode, 'value', backward=lambda value: value == 'plotly',
            )

            flight_chart = ui.plotly(
                go.Figure(layout={'modebar': {'remove': ['toImage']}})
            ).classes('w-full h-[560px]')

            map_slot = ui.column().classes('w-full gap-0')
            map_slot.set_visibility(False)

            map_frame = None

            def update_map_time(time_s):
                if map_frame is None:
                    return

                payload = json.dumps(
                    {'type': 'icav-flight-time', 'timeS': time_s},
                    allow_nan=False,
                )

                ui.run_javascript(f"""
                    (() => {{
                        const frame = document.getElementById('{map_frame.html_id}');
                        if (!frame) return;

                        const message = {payload};
                        frame.dataset.flightTime = String(message.timeS);
                        frame.contentWindow.postMessage(message, window.location.origin);
                    }})()
                """)

            def change_3d_view(e):
                nonlocal map_frame
                show_map = e.value == 'map'

                if show_map:
                    try:
                        map_data = get_map_data()
                        payload = json.dumps(
                            {
                                'type': 'icav-flight-track',
                                **map_data,
                                'ionToken': read_cesium_ion_token(),
                            },
                            allow_nan=False,
                        )
                    except ValueError as error:
                        ui.notify(f'Real Map unavailable: {error}', type='warning')
                        view_mode.set_value('plotly')
                        return

                flight_chart.set_visibility(not show_map)
                gps_gap_row.set_visibility(not show_map)
                map_slot.clear()
                map_frame = None
                map_slot.set_visibility(show_map)

                if show_map:
                    with map_slot:
                        map_frame = ui.element('iframe').classes(
                            'w-full h-[560px] border-0'
                        )
                        map_frame.on(
                            'load',
                            js_handler=f"""
                                (event) => {{
                                    const frame = event.currentTarget;
                                    const message = {payload};
                                    const latestTime = Number(frame.dataset.flightTime);

                                    if (Number.isFinite(latestTime)) {{
                                        message.timeS = latestTime;
                                    }}

                                    frame.contentWindow.postMessage(
                                        message, window.location.origin
                                    );
                                }}
                            """,
                        )
                        map_frame.props(
                            'src="/data-review-map/cesium_map.html" title="Real Map"'
                        )

            view_mode.on_value_change(change_3d_view)


        # Timeline and playback controls
        with ui.row().classes('w-full items-center gap-4'):

            ui.button(
                icon='skip_previous',
                on_click=lambda: on_jump(False),
            ).props('flat round dense aria-label="Jump to start"').tooltip('Jump to start')

            play_button = ui.button(
                'Play',
                on_click=on_play_toggle,
            )

            ui.button(
                icon='skip_next',
                on_click=lambda: on_jump(True),
            ).props('flat round dense aria-label="Jump to end"').tooltip('Jump to end')

            speeds = (
                [step / 100 for step in range(-1500, -1)]
                + [step / 100 for step in range(2, 1501)]
            )
            applied_index = speeds.index(playback_speed)

            

            with ui.column().classes('w-48 shrink-0 gap-1'):
                speed_label = ui.label(f'Playback speed {playback_speed:+.2f}×')
                speed_slider = ui.slider(
                    min=0,
                    max=len(speeds) - 1,
                    step=1,
                    value=applied_index,
                ).classes('w-full').props('aria-label="Playback speed"')


            speed_input = ui.input(
                'Exact speed',
                value=f'{playback_speed:.2f}',
                suffix='×',
            ).props('inputmode=decimal dense').classes('w-28 shrink-0')


            def apply_speed(index):
                nonlocal applied_index
                speed = speeds[index]
                speed_slider.set_value(index)
                speed_input.set_value(f'{speed:.2f}')

                if index != applied_index:
                    applied_index = index
                    speed_label.set_text(f'Playback speed {speed:+.2f}×')
                    on_speed_change(speed)


            def commit_speed_input(e):
                try:
                    index = speeds.index(float(e.args))
                except (TypeError, ValueError):
                    speed_input.set_value(f'{speeds[applied_index]:.2f}')
                    ui.notify(
                        'Enter a speed from -15 to -0.02 or 0.02 to 15, in steps of 0.01.',
                        type='warning',
                    )
                    return

                apply_speed(index)


            speed_slider.on('change', lambda e: apply_speed(int(e.args)))

            for event in ('keydown.enter', 'blur'):
                speed_input.on(
                    event,
                    commit_speed_input,
                    js_handler='event => emit(event.target.value)',
                )




            time_slider = ui.slider(
                min=0,
                max=1,
                step=0.1,
                value=0,
            ).classes('flex-1')

            time_slider.on('pan', lambda e: on_pause() if e.args == 'start' else None)

            time_slider.on('change', lambda e: on_seek(e.args))

            time_label = ui.label('00:00 / 00:00').classes(
                'text-sm font-medium'
            )

            with ui.row().classes('w-full min-h-6 items-center justify-center') as gps_gap_row:
                gps_gap_label = ui.label(
                    'GPS data gap. Aircraft position is estimated by linear interpolation.'
                ).classes('text-center text-sm font-medium text-amber-800')
                gps_gap_label.set_visibility(False)

    return (
        screen,
        flight_chart,
        filename_label,
        play_button,
        time_slider,
        time_label,
        gps_gap_label,
        view_mode,
        update_map_time,
        save_3d_button,
    )
