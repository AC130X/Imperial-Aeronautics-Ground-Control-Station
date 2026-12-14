from bisect import bisect_left, bisect_right
import plotly.graph_objects as go


# Units for commonly used ArduPilot log fields
# Key: (Message Type, Field Name)
PLOT_FIELD_UNITS = {
    # Aircraft attitude
    ('ATT', 'Roll'): 'deg',
    ('ATT', 'Pitch'): 'deg',
    ('ATT', 'Yaw'): 'deg',
    ('ATT', 'DesRoll'): 'deg',
    ('ATT', 'DesPitch'): 'deg',
    ('ATT', 'DesYaw'): 'deg',

    # GPS
    ('GPS', 'Alt'): 'm',
    ('GPS', 'Spd'): 'm/s',
    ('GPS', 'VZ'): 'm/s',
    ('GPS', 'Lat'): 'deg',
    ('GPS', 'Lng'): 'deg',
    ('GPS', 'GCrs'): 'deg',

    # Barometer
    ('BARO', 'Alt'): 'm',
    ('BARO', 'AltAMSL'): 'm',
    ('BARO', 'Press'): 'Pa',
    ('BARO', 'CPress'): 'Pa',
    ('BARO', 'Temp'): '°C',
    ('BARO', 'CRt'): 'm/s',

    # Inertial Measurement Unit
    ('IMU', 'AccX'): 'm/s²',
    ('IMU', 'AccY'): 'm/s²',
    ('IMU', 'AccZ'): 'm/s²',
    ('IMU', 'GyrX'): 'rad/s',
    ('IMU', 'GyrY'): 'rad/s',
    ('IMU', 'GyrZ'): 'rad/s',
    ('IMU', 'T'): '°C',

    # Battery
    ('BAT', 'Volt'): 'V',
    ('BAT', 'VoltR'): 'V',
    ('BAT', 'Curr'): 'A',
    ('BAT', 'CurrTot'): 'mAh',
    ('BAT', 'EnrgTot'): 'Wh',
    ('BAT', 'Temp'): '°C',
    ('BAT', 'RemPct'): '%',

    # Angular rates
    ('RATE', 'RDes'): 'deg/s',
    ('RATE', 'R'): 'deg/s',
    ('RATE', 'PDes'): 'deg/s',
    ('RATE', 'P'): 'deg/s',
    ('RATE', 'YDes'): 'deg/s',
    ('RATE', 'Y'): 'deg/s',
}



def get_plot_unit(msg_type, field):
    """Return the unit of a known log field."""
    return PLOT_FIELD_UNITS.get((msg_type, field))



def prepare_plot_points(
    times,
    values,
    max_points=10000,
    gap_threshold_s=5.0,
    *,
    time_range=None,
):
    """Select real samples from the full flight or a visible time window."""
    if len(times) != len(values):
        raise ValueError('Time and value lengths do not match')

    n = len(times)
    if n == 0 or max_points <= 0:
        return [], []

    if any(times[i] < times[i - 1] for i in range(1, n)):
        samples = sorted(zip(times, values), key=lambda pair: pair[0])
        times, values = zip(*samples)

    start, stop = 0, n
    if time_range is not None:
        left, right = sorted(time_range)
        start = bisect_left(times, left)
        stop = bisect_right(times, right)

        if start == stop and (start == 0 or start == n):
            return [], []

        start = max(0, start - 1)
        stop = min(n, stop + 1)

        # Keep a real neighbour at each edge when the segment is continuous.
        if start > 0 and times[start] - times[start - 1] <= gap_threshold_s:
            start -= 1
        if stop < n and times[stop] - times[stop - 1] <= gap_threshold_s:
            stop += 1

    if max_points == 1:
        return [times[start]], [values[start]]

    gap_indices = [
        i for i in range(start + 1, stop)
        if times[i] - times[i - 1] > gap_threshold_s
    ]

    if stop - start <= max_points:
        kept_indices = range(start, stop)
    else:
        keep = {start, stop - 1}
        gap_endpoints = keep | {
            i for gap in gap_indices for i in (gap - 1, gap)
        }
        if len(gap_endpoints) <= max_points:
            keep = gap_endpoints

        bucket_count = (max_points - len(keep)) // 2
        for bucket in range(bucket_count):
            bucket_start = start + (stop - start) * bucket // bucket_count
            bucket_stop = start + (stop - start) * (bucket + 1) // bucket_count
            indices = range(bucket_start, bucket_stop)
            keep.add(min(indices, key=values.__getitem__))
            keep.add(max(indices, key=values.__getitem__))

        kept_indices = sorted(keep)

    plot_times = []
    plot_values = []
    previous_index = None

    for i in kept_indices:
        if previous_index is not None:
            gap = bisect_right(gap_indices, previous_index)
            if gap < len(gap_indices) and gap_indices[gap] <= i:
                plot_times.append(None)
                plot_values.append(None)

        plot_times.append(times[i])
        plot_values.append(values[i])
        previous_index = i

    return plot_times, plot_values




def build_plot_figure(selected_fields, get_series):

    fig = go.Figure()

    # Handle empty selection immediately
    if not selected_fields:

        fig.update_layout(
            title='Flight Telemetry',
            xaxis_title='Time (s)',
            yaxis_title='Value',
            template='plotly_white'
        )

        return fig

    # Assign one Y-axis to each physical unit
    axis_for_unit = {}
    axis_titles = {}

    # Keep trace order consistent
    ordered_fields = sorted(
        selected_fields,
        key=lambda item: (
            item[0],
            item[1],
            -1 if item[2] is None else item[2]
        )
    )

    for msg_type, field, instance in ordered_fields:

        # Retrieve the selected time series
        times, values = get_series(
            msg_type, field, instance
        )

        # Get the field's physical unit
        unit = get_plot_unit(msg_type, field)

        # Unknown units must not be grouped together
        if unit is None:
            unit_key = ('unknown', msg_type, field)
            axis_title = (
                f'{msg_type}.{field} (unit unspecified)'
            )
        else:
            unit_key = ('unit', unit)
            axis_title = f'Value ({unit})'

        # Create a new axis when encountering a new unit
        if unit_key not in axis_for_unit:

            axis_number = len(axis_for_unit) + 1

            axis_for_unit[unit_key] = (
                'y' if axis_number == 1
                else f'y{axis_number}'
            )

            axis_titles[unit_key] = axis_title

        # Determine which axis this trace uses
        y_axis = axis_for_unit[unit_key]

        # Build trace label
        label = f'{msg_type}.{field}'

        if instance is not None:
            label += f'[{instance}]'

        if unit is not None:
            label += f' [{unit}]'
        else:
            label += '(unit unspecified)'

        # Format numerical values for hover display
        if msg_type == 'GPS' and field in ('Lat', 'Lng'):
            value_format = '%{y:.6f}'
        elif msg_type == 'IMU':
            value_format = '%{y:.4f}'
        else:
            value_format = '%{y:.2f}'

        unit_text = unit if unit is not None else 'unit unspecified'

        # Custom hover information
        hover_template = (
            '<b>%{fullData.name}</b><br>'
            'Sample time: %{x:.4f} s<br>'
            f'Value: {value_format} {unit_text}'
            '<extra></extra>'
        )

        # Smart Downsampling + Data Gap Handling
        plot_times, plot_values = prepare_plot_points(
            times,
            values,
            max_points=10000,
            gap_threshold_s=5.0
        )

        # Add selected data to the plot
        fig.add_trace(
            go.Scattergl(
                x=plot_times,
                y=plot_values,
                mode='lines',
                name=label,
                meta={'field_key': [msg_type, field, instance]},
                yaxis=y_axis,
                connectgaps=True,
                hovertemplate=hover_template
            )
        )

    # Configure the generated Y-axes
    axis_settings = {}

    for index, unit_key in enumerate(axis_for_unit, start=1):

        axis_name = (
            'yaxis' if index == 1
            else f'yaxis{index}'
        )

        config = {
            'title': axis_titles[unit_key],
            'showgrid': index == 1,
        }

        if index == 1:
            # Primary Y-axis on the left
            config['side'] = 'left'

        else:
            # Additional Y-axes on the right
            config['overlaying'] = 'y'
            config['side'] = 'right'

            if index >= 3:
                # Avoid overlapping additional axes
                config['anchor'] = 'free'
                config['autoshift'] = True

        axis_settings[axis_name] = config

    # Calculate X-axis domain outside the loop
    axis_count = len(axis_for_unit)

    if axis_count >= 3:
        x_domain = [0.12, 0.72]
    elif axis_count == 2:
        x_domain = [0.04, 0.87]
    else:
        x_domain = [0, 1]

    # Final plot layout
    fig.update_layout(
        title='Flight Telemetry',
        xaxis=dict(
            title='Time (s)',
            domain=x_domain,
            hoverformat='.2f'
        ),
        template='plotly_white',
        hovermode='x unified',
        hoverlabel=dict(
            namelength=-1,
            align='left'
        ),
        legend=dict(
            orientation='h',
            y=-0.3,
            x=0
        ),
        margin=dict(
            l=75,
            r=90,
            t=65,
            b=115
        ),
        **axis_settings
    )

    return fig
