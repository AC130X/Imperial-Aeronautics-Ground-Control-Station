from nicegui import ui, run
from copy import deepcopy
from pathlib import Path


# Log Parsing
from data_review.LogParser import parse_bin_bytes, get_field_series

# Plotting
from data_review.plotting import build_plot_figure, prepare_plot_points

from data_review.plot_export import EXPORT_FORMATS, request_save_path

# 3D Flight Recreation
from data_review.flight_3d import (
    build_3d_trajectory,
    make_3d_figure,
    get_playback_position,
    get_log_time_bounds,
    next_playback_time,
    build_geographic_samples,
    build_estimated_trajectory_sources,
    GPS_GAP_THRESHOLD_S,
    build_attitude_samples,
    build_flight_mode_changes,
    build_map_waypoints,
    build_map_fences,
)


# UI Screens
from data_review.screens import (
    render_upload_screen,
    render_review_workspace,
    render_plot_workspace,
    render_3d_workspace,
)

# Dynamic Data Fields
from data_review.fields_ui import (
    populate_data_fields,
    populate_plot_fields,
    populate_plot_setup,
    iter_plot_field_groups,
    populate_plot_presets,
)

from xml.etree.ElementTree import ParseError

from data_review.plot_presets import load_plot_presets, resolve_plot_presets




# Main Entry Point

def render():

    # Current UI state
    state = {'screen': 'upload',
             'filename': None, 
             'raw_data': None, 
             'file_size': 0,
             'parsed_summary': None,
            }

    selected_fields = set()
    plot_field_checkboxes = {}

    # 3D playback state
    playback_interval_s = 0.3
    playback = {
        'current_time': None,
        'playing': False,
        'speed': 5.0,
    }


    # Switch between the two screens
    def switch_screen(target):
        state['screen'] = target
        upload_screen.set_visibility(target == 'upload')
        review_screen.set_visibility(target == 'review')
        plot_screen.set_visibility(target == 'plot')
        three_d_screen.set_visibility(target == '3d')

        if target not in ('3d', 'plot'):
            pause_3d()
        else:
            update_3d_save_button()


    # Called after a file has been uploaded
    async def handle_upload(e):
        filename = e.file.name

        # Check file extension
        if not filename.lower().endswith('.bin'):
            ui.notify('Please select a .BIN file', type='warning')
            return

        # Read raw binary data
        try:
            raw_data = await e.file.read()
        except Exception as error:
            ui.notify(f'File reading failed: {error}', type='negative')
            return

        if len(raw_data) == 0:
            ui.notify('The file is empty', type='warning')
            return

        # Parse uploaded binary data
        try:
            parsed_summary = await run.io_bound(parse_bin_bytes, raw_data)
        except Exception as error:
            ui.notify(f'Parsing failed : {error}', type='negative')
            return
        
        # Store uploaded data in memory
        state['filename'] = filename
        state['raw_data'] = raw_data
        state['file_size'] = len(raw_data)
        state['parsed_summary'] = parsed_summary

        # Reset plot selections for the new file
        selected_fields.clear()

        # Default plot selection: ATT Roll and Pitch
        att_data = parsed_summary['time_series'].get('ATT',{})

        for field in ('Roll', 'Pitch'):
            if field in att_data and att_data[field]:
                selected_fields.add(('ATT',field,None))

        # Update the UI
        filename_label.set_text(filename)

        # Generate Dynamic Data Fields
        populate_data_fields(fields_container, parsed_summary)

        # Switch to Review Workspace
        switch_screen('review')





    # Access parsed data from the current state
    def get_series_from_state(msg_type, field, instance=None):

        parsed_data = state['parsed_summary']

        if parsed_data is None:
            raise ValueError('No flight log loaded')

        return get_field_series(parsed_data, msg_type, field, instance)


    def refresh_plot():

        fig = build_plot_figure(
            selected_fields,
            get_series_from_state
        )
        fig.update_layout(modebar_remove=['toImage'])
        state['plot_revision'] = state.get('plot_revision', 0) + 1
        state['plot_time_range'] = None
        fig.update_layout(meta=state['plot_revision'])

        if fig.data:
            time_s = playback['current_time']
            cursor_x = 0.0 if time_s is None else time_s

            fig.add_shape(
                type='line',
                xref='x',
                yref='paper',
                x0=cursor_x,
                x1=cursor_x,
                y0=0,
                y1=1,
                visible=time_s is not None,
                line=dict(color='#334155', width=1.5, dash='dot'),
            )
        plot_chart.update_figure(fig)
        populate_plot_setup(
            plot_setup_container, 
            selected_fields,
            lambda key: toggle_plot_field(key, False),
            clear_plot_fields,
        )


    def update_plot_cursor(time_s):
        update_plot_time_label(time_s)
        fig = plot_chart.figure
        if not fig.data or not fig.layout.shapes:
            return

        cursor_index = len(fig.layout.shapes) - 1
        cursor = fig.layout.shapes[cursor_index]
        cursor.update(x0=time_s, x1=time_s, visible=True)

        plot_chart.run_plot_method(
            'relayout',
            {
                f'shapes[{cursor_index}].x0': time_s,
                f'shapes[{cursor_index}].x1': time_s,
                f'shapes[{cursor_index}].visible': True,
            },
        )


    def update_zoomed_plot(e):
        view = e.args
        if (
            state['screen'] != 'plot'
            or view['revision'] != state.get('plot_revision')
        ):
            return

        bounds = view['time_range']
        time_range = tuple(sorted(bounds)) if bounds is not None else None
        figure = plot_chart.figure

        if not figure.data or time_range == state.get('plot_time_range'):
            return

        x_arrays = []
        y_arrays = []

        for trace in figure.data:
            times, values = get_series_from_state(*trace.meta['field_key'])
            x, y = prepare_plot_points(times, values, time_range=time_range)

            # An off-screen sample keeps the axes usable inside an empty gap.
            if not x and len(times) > 0:
                x, y = [times[0]], [values[0]]

            x_arrays.append(x)
            y_arrays.append(y)

        for trace, x, y in zip(figure.data, x_arrays, y_arrays):
            trace.x = x
            trace.y = y

        state['plot_time_range'] = time_range
        plot_chart.run_plot_method(
            'restyle',
            {'x': x_arrays, 'y': y_arrays},
        )

        

    def toggle_plot_field(key, checked):
        if checked == (key in selected_fields):
            return

        if checked:
            selected_fields.add(key)
        else:
            selected_fields.discard(key)

        checkbox = plot_field_checkboxes.get(key)
        if checkbox is not None and checkbox.value != checked:
            checkbox.set_value(checked)

        refresh_plot()


    def clear_plot_fields():
        if not selected_fields:
            return

        selected_fields.clear()
        for checkbox in plot_field_checkboxes.values():
            if checkbox.value:
                checkbox.set_value(False)

        refresh_plot()


    async def capture_plot_view():
        return await ui.run_javascript(
            f'''
            const graph = document.getElementById('{plot_chart.html_id}');
            if (!graph || !graph.layout || !Array.isArray(graph.data)) {{
                return null;
            }}

            const axes = {{}};
            for (const [name, axis] of Object.entries(graph.layout)) {{
                if (!/^[xy]axis[0-9]*$/.test(name) || !axis) continue;

                const settings = {{}};
                if (Array.isArray(axis.range)) {{
                    settings.range = axis.range;
                }}
                if (axis.autorange !== undefined) {{
                    settings.autorange = axis.autorange;
                }}
                axes[name] = settings;
            }}

            const traces = graph.data.map(trace => ({{
                name: trace.name ?? null,
                visible: trace.visible ?? true,
            }}));

            return {{ axes, traces }};
            ''',
            timeout=3.0,
        )


    async def save_plot(image_format: str):
        if state.get('saving_plot'):
            return

        if not plot_chart.figure.data:
            ui.notify('Select at least one field before saving a plot.', type='warning')
            return

        state['saving_plot'] = True
        try:
            figure = deepcopy(plot_chart.figure)
            log_name = Path(state['filename'] or 'flight_log').stem
            view = await capture_plot_view()
            if view is None or [trace.name for trace in figure.data] != [
                trace['name'] for trace in view['traces']
            ]:
                ui.notify('Wait for the plot to finish updating, then try again.', type='warning')
                return

            figure.update_layout(view['axes'])
            for trace, current in zip(figure.data, view['traces']):
                trace.visible = current['visible']
            _, suffixes = EXPORT_FORMATS[image_format]
            path = await run.io_bound(
                request_save_path,
                f'{log_name}_plot{suffixes[0]}',
                image_format,
            )

            if not path:
                return

            if Path(path).suffix.lower() not in suffixes:
                allowed = ' or '.join(suffixes)
                ui.notify(f'Choose a filename ending in {allowed} !', type='warning')
                return

            await run.io_bound(figure.write_image, path, format=image_format)
        except (OSError, ValueError, RuntimeError) as error:
            ui.notify(f'Save Plot failed. {error}', type='negative')
        else:
            ui.notify(f'Plot saved to {path}', type='positive')
        finally:
            state['saving_plot'] = False



    def can_save_3d_view():
        return (
            state['screen'] == '3d'
            and three_d_view_mode.value == 'plotly'
            and state.get('figure_3d') is not None
            and not playback['playing']
        )


    def update_3d_save_button():
        enabled = can_save_3d_view() and not state.get('saving_3d_view')
        three_d_save_button.set_enabled(enabled)
        color = 'primary' if enabled else 'grey-6'
        three_d_save_button.props(f'color={color}')


    async def capture_3d_view():
        return await ui.run_javascript(
            f'''
            const graph = document.getElementById('{three_d_chart.html_id}');
            const layout = graph?._fullLayout;
            const scene = layout?.scene;
            if (!scene?.camera || !Array.isArray(graph.data) || graph.clientWidth === 0) {{
                return null;
            }}

            const currentScene = {{
                camera: scene._scene?.getCamera?.() ?? scene.camera,
                aspectmode: 'manual',
                aspectratio: scene.aspectratio,
            }};
            for (const axisName of ['xaxis', 'yaxis', 'zaxis']) {{
                const range = scene[axisName]?.range;
                if (Array.isArray(range)) {{
                    currentScene[axisName] = {{range: range.slice(), autorange: false}};
                }}
            }}

            return {{
                scene: currentScene,
                width: layout.width,
                height: layout.height,
                traces: graph.data.map(trace => ({{
                    name: trace.name ?? null,
                    visible: trace.visible ?? true,
                }})),
            }};
            ''',
            timeout=3.0,
        )


    async def save_3d_view(image_format: str):
        if state.get('saving_3d_view'):
            return
        if not can_save_3d_view():
            ui.notify('Pause playback to save the 3D view.', type='warning')
            return
        if image_format not in EXPORT_FORMATS:
            ui.notify('Choose a supported image format.', type='warning')
            return

        state['saving_3d_view'] = True
        update_3d_save_button()
        try:
            source = state['figure_3d']
            time_s = playback['current_time']
            log_name = Path(state['filename'] or 'flight_log').stem
            view = await capture_3d_view()
            if (
                view is None
                or not can_save_3d_view()
                or state.get('figure_3d') is not source
                or playback['current_time'] != time_s
                or [trace.name for trace in source.data] != [trace['name'] for trace in view['traces']]
            ):
                ui.notify('Wait for the paused 3D view to finish updating, then try again.', type='warning')
                return

            figure = deepcopy(source)
            figure.update_layout(scene=view['scene'], width=view['width'], height=view['height'])
            for trace, current in zip(figure.data, view['traces']):
                trace.visible = current['visible']

            _, suffixes = EXPORT_FORMATS[image_format]
            path = await run.io_bound(
                request_save_path,
                f'{log_name}_3d_view{suffixes[0]}',
                image_format,
                'Save 3D View',
            )
            if not path:
                return
            if not can_save_3d_view() or state.get('figure_3d') is not source:
                ui.notify('Pause playback in Plotly 3D, then try saving again.', type='warning')
                return
            if Path(path).suffix.lower() not in suffixes:
                allowed = ' or '.join(suffixes)
                ui.notify(f'Choose a filename ending in {allowed} !', type='warning')
                return

            await run.io_bound(figure.write_image, path, format=image_format)
        except (OSError, ValueError, RuntimeError) as error:
            ui.notify(f'Save 3D View failed. {error}', type='negative')
        else:
            ui.notify(f'3D view saved to {path}', type='positive')
        finally:
            state['saving_3d_view'] = False
            update_3d_save_button()


    def refresh_plot_fields(search=''):
        parsed_summary = state.get('parsed_summary')
        if parsed_summary is None:
            return

        plot_field_checkboxes.clear()
        plot_field_checkboxes.update(
            populate_plot_fields(
                plot_fields_container,
                parsed_summary,
                selected_fields,
                toggle_plot_field,
                search=search,
            )
        )

    def apply_plot_preset(fields):
        selected_fields.clear()
        selected_fields.update(fields)

        for key, checkbox in plot_field_checkboxes.items():
            checked = key in selected_fields
            if checkbox.value != checked:
                checkbox.set_value(checked)

        refresh_plot()


    def refresh_plot_presets():
        try:
            catalog = load_plot_presets()
        except (OSError, ParseError):
            plot_presets_container.clear()
            with plot_presets_container:
                ui.label('Could not load the preset catalog.').classes(
                    'text-sm text-gray-500'
                )
            return

        field_groups = iter_plot_field_groups(
            state['parsed_summary'],
            include_single_instance=True,
        )
        presets = resolve_plot_presets(catalog, field_groups)
        populate_plot_presets(
            plot_presets_container,
            presets,
            apply_plot_preset,
        )



    


    
    # Open Plot Workspace and draw real flight data
    def open_plots():

        parsed_summary = state['parsed_summary']

        if parsed_summary is None:
            ui.notify('No flight log loaded', type='warning')
            return

        refresh_plot_fields(plot_field_search.value)
        refresh_plot_presets()

        plot_filename.set_text(f"Current file: {state['filename']}")

        refresh_plot()

        plot_play_button.set_enabled(state.get('trajectory_3d') is not None)
        update_plot_time_label(playback['current_time'])

        switch_screen('plot')


    def format_flight_time(seconds):
        minutes = int(seconds) // 60
        remaining = seconds % 60

        return f'{minutes:02d}:{remaining:05.2f}'
    

    def update_plot_time_label(time_s):
        time_text = '--:--.--' if time_s is None else format_flight_time(time_s)
        plot_time_label.set_text(f'Current time: {time_text}')


    def set_current_time(time_s):
        time_s = float(time_s)
        bounds = state.get('log_time_bounds')

        if bounds is not None:
            start_time, end_time = bounds
            time_s = max(start_time, min(time_s, end_time))

        playback['current_time'] = time_s

        if state['screen'] == '3d' and bounds is not None:
            show_3d_time(time_s)
        elif state['screen'] == 'plot':
            update_plot_cursor(time_s)


    def show_3d_time(time_s, *, initialize_chart=False):
        track = state['trajectory_3d']

        position, is_interpolated = get_playback_position(track, time_s)
        east, north, up = position

        # Keep the server_side figure consistent
        fig = state['figure_3d']

        fig.data[1].x = [east]
        fig.data[1].y = [north]
        fig.data[1].z = [up]

        if initialize_chart:
            three_d_chart.update_figure(fig)
        else:
            three_d_chart.run_plot_method(
                'restyle',
                {
                    'x': [[east]],
                    'y': [[north]],
                    'z': [[up]],
                },
                [1],
            )

        
        
        three_d_slider.set_value(time_s)

        # Display the selected playback time
        end_time = state['log_time_bounds'][1]
        label = (
            f'{format_flight_time(time_s)} / '
            f'{format_flight_time(end_time)}'
        )
        three_d_time_label.set_text(label)


        gps_times = track['time_s']
        message = ''
        if time_s < gps_times[0]:
            message = 'Before the first GPS fix. Showing the first recorded position.'
        elif time_s > gps_times[-1]:
            message = 'After the last GPS fix. Showing the last recorded position.'
        elif is_interpolated:
            message = 'GPS data gap. Aircraft position is estimated by linear interpolation.'

        three_d_gps_gap_label.set_text(message)
        three_d_gps_gap_label.set_visibility(bool(message))
        update_real_map_time(time_s)
            
        


    def seek_3d(time_value):
        """Update aircraft position when slider moves."""
        pause_3d()
        set_current_time(time_value)


    def seek_from_plot(e):
        if state['screen'] == 'plot':
            seek_3d(e.args)


    def jump_3d(to_end: bool):
        track = state.get('trajectory_3d')
        if track is None:
            return

        start_time, end_time = state['log_time_bounds']
        seek_3d(end_time if to_end else start_time)


    def pause_3d():
        playback['playing'] = False
        playback_timer.deactivate()
        three_d_play_button.set_text('Play')
        plot_play_button.set_text('Play')
        update_3d_save_button()


    def toggle_3d_playback():
        if playback['playing']:
            pause_3d()
            return

        bounds = state.get('log_time_bounds')
        speed = playback['speed']
        if bounds is None or speed == 0:
            return

        start_time, end_time = bounds
        current_time = playback['current_time']

        if speed > 0 and current_time >= end_time:
            set_current_time(start_time)
        elif speed < 0 and current_time <= start_time:
            set_current_time(end_time)

        playback['playing'] = True
        three_d_play_button.set_text('Pause')
        plot_play_button.set_text('Pause')
        playback_timer.activate()
        update_3d_save_button()


    def set_3d_speed(speed):
        playback['speed'] = float(speed)
        if playback['speed'] == 0:
            pause_3d()


    def advance_3d_playback():
        bounds = state.get('log_time_bounds')
        if not playback['playing'] or bounds is None:
            return

        if state['screen'] not in ('3d', 'plot'):
            pause_3d()
            return

        speed = playback['speed']
        next_time = playback['current_time'] + playback_interval_s * speed
        set_current_time(next_time)

        start_time, end_time = bounds
        stop_time = end_time if speed > 0 else start_time
        if playback['current_time'] == stop_time:
            pause_3d()


    def get_map_data():
        mode_changes = build_flight_mode_changes(state['parsed_summary'])
        gps_map_samples = build_geographic_samples(
            state['parsed_summary'], state['trajectory_3d']
        )
        
        return {
            'samples': gps_map_samples,
            'trajectorySources': build_estimated_trajectory_sources(
                state['parsed_summary'], state['trajectory_3d'], gps_map_samples
            ),
            'timeS': playback['current_time'],
            'gapThresholdS': GPS_GAP_THRESHOLD_S,
            'modeChanges': mode_changes,
            'attitudeSources': {
                source: samples
                for source in ('ATT', 'AHR2')
                if (samples := build_attitude_samples(state['parsed_summary'], source))
            },
            'waypoints': build_map_waypoints(state['parsed_summary']),
            'fences': build_map_fences(state['parsed_summary']),
        }
        



    def open_3d():

        parsed_summary = state['parsed_summary']

        if parsed_summary is None:
            ui.notify('No flight log loaded', type='warning')
            return

        if state.get('trajectory_3d') is not None:
            switch_screen('3d')
            show_3d_time(playback['current_time'])
            return

        try:
            track = build_3d_trajectory(parsed_summary)
            fig = make_3d_figure(track)
            fig.update_layout(modebar_remove=['toImage'])

        except (ValueError, TypeError, KeyError) as error:
            ui.notify(
                f'3D data unavailable: {error} '
                'You can still review this log and plot its available data in Plots.',
                type='warning'
            )
            return

        # Keep the trajectory for future playback controls
        state['trajectory_3d'] = track
        state['figure_3d'] = fig

        start_time, end_time = get_log_time_bounds(parsed_summary)
        state['log_time_bounds'] = (start_time, end_time)
        

        pause_3d()
        three_d_slider.props.update(min=start_time, max=end_time, step=0.1)
        three_d_filename.set_text(f"Current file: {state['filename']}")

        time_s = playback['current_time']
        if time_s is None:
            time_s = start_time

        set_current_time(time_s)
        show_3d_time(playback['current_time'], initialize_chart=True)
        switch_screen('3d')




    # Close the current file and return to Upload Screen
    def close_file():
        pause_3d()
        three_d_view_mode.set_value('plotly')
        playback['current_time'] = None
        state.pop('figure_3d', None)
        state['filename'] = None
        state['raw_data'] = None
        state['file_size'] = 0
        state['parsed_summary'] = None
        state.pop('trajectory_3d', None)
        state.pop('log_time_bounds', None)
        selected_fields.clear()
        fields_container.clear()


        
        uploader.reset()
        switch_screen('upload')

    def show_upload_status(message):
        upload_status_label.set_text(message)
        upload_dialog.open()


    async def handle_upload_with_feedback(e):
        show_upload_status('Reading flight log…')
        try:
            await handle_upload(e)
        finally:
            upload_dialog.close()
            if state['screen'] == 'upload':
                uploader.reset()


    def handle_upload_failed():
        upload_dialog.close()
        uploader.reset()
        ui.notify('Upload failed. Please try again.', type='negative')

    # Build screens
    (
        upload_screen,
        uploader,
        upload_dialog,
        upload_status_label,
    ) = render_upload_screen(handle_upload_with_feedback)

    uploader.on_begin_upload(lambda: show_upload_status('Reading flight log…'))
    uploader.on('failed', handle_upload_failed, args=[])


    review_screen, filename_label, fields_container = render_review_workspace(
        close_file, 
        get_series_from_state,
        open_plots,
        open_3d
        )

    (
        plot_screen,
        plot_chart,
        plot_filename,
        plot_fields_container,
        plot_setup_container,
        plot_field_search,
        plot_presets_container,
        plot_play_button,
        plot_time_label,
    ) = render_plot_workspace(
        lambda: switch_screen('review'),
        save_plot,
        on_open_3d=open_3d,
        on_play_toggle=toggle_3d_playback,
    )

    plot_field_search.on_value_change(lambda e: refresh_plot_fields(e.value))
    plot_chart.on(
        'plotly_click',
        seek_from_plot,
        js_handler='''
            (event) => {
                const time_s = event?.points?.[0]?.x;
                if (Number.isFinite(time_s)) {
                    emit(time_s);
                }
            }
        ''',
    )
    plot_chart.on(
        'plotly_relayout',
        update_zoomed_plot,
        throttle=0.15,
        leading_events=False,
        trailing_events=True,
        js_handler=f'''
            (event) => {{
                const graph = document.getElementById('{plot_chart.html_id}');
                if (!graph || !graph.layout) return;

                if (event['xaxis.autorange'] === true) {{
                    emit({{revision: graph.layout.meta, time_range: null}});
                    return;
                }}

                if (
                    !('xaxis.range' in event)
                    && !('xaxis.range[0]' in event)
                    && !('xaxis.range[1]' in event)
                ) return;

                const range = event['xaxis.range'] ?? graph.layout.xaxis?.range;
                if (
                    Array.isArray(range)
                    && range.length === 2
                    && range.every(Number.isFinite)
                ) {{
                    emit({{revision: graph.layout.meta, time_range: range.slice()}});
                }}
            }}
        ''',
    )

    (
        three_d_screen, 
        three_d_chart, 
        three_d_filename,
        three_d_play_button,
        three_d_slider,
        three_d_time_label,
        three_d_gps_gap_label,
        three_d_view_mode,
        update_real_map_time,
        three_d_save_button,
    ) = render_3d_workspace(
        lambda: switch_screen('review'),
        seek_3d,
        toggle_3d_playback,
        pause_3d,
        playback_speed=playback['speed'],
        on_speed_change=set_3d_speed,
        on_jump=jump_3d,
        on_open_plots=open_plots,
        get_map_data=get_map_data,
        on_save_3d_view=save_3d_view,
    )
    three_d_view_mode.on_value_change(lambda _: update_3d_save_button())


    # Initial visibility
    review_screen.set_visibility(False)
    plot_screen.set_visibility(False)
    three_d_screen.set_visibility(False)

    # Playback timer: 0.3 seconds per update
    playback_timer = ui.timer(
        playback_interval_s,
        advance_3d_playback,
        active=False
    )

