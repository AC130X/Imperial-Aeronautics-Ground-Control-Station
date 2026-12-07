import math
import plotly.graph_objects as go
from pymavlink import mavutil
from bisect import bisect_right
from statistics import median
GPS_GAP_THRESHOLD_S = 5.0


def build_flight_mode_changes(parsed_summary):
    """Return (timeline seconds, mode number, mode name) for each MODE change."""
    time_series = parsed_summary['time_series']
    mode_data = time_series.get('MODE', {})
    mode_codes = mode_data.get('ModeNum', mode_data.get('Mode', ()))

    modes_by_time = {}
    for raw_time, raw_code in zip(mode_data.get('TimeS', ()), mode_codes):
        try:
            time_s = float(raw_time)
            mode_code = float(raw_code)
        except (TypeError, ValueError, OverflowError):
            continue
        if math.isfinite(time_s) and mode_code.is_integer():
            modes_by_time[time_s] = int(mode_code)

    if not modes_by_time:
        return []

    build_to_vehicle = {
        1: mavutil.mavlink.MAV_TYPE_GROUND_ROVER,
        2: mavutil.mavlink.MAV_TYPE_QUADROTOR,
        3: mavutil.mavlink.MAV_TYPE_FIXED_WING,
        4: mavutil.mavlink.MAV_TYPE_ANTENNA_TRACKER,
        7: mavutil.mavlink.MAV_TYPE_SUBMARINE,
        12: mavutil.mavlink.MAV_TYPE_AIRSHIP,
        13: mavutil.mavlink.MAV_TYPE_HELICOPTER,
    }
    build_types = time_series.get('VER', {}).get('BU', ())
    vehicle_type = next(
        (build_to_vehicle[build] for build in build_types if build in build_to_vehicle),
        None,
    )
    mode_names = mavutil.mode_mapping_bynumber(vehicle_type) or {}

    changes = []
    for time_s, code in sorted(modes_by_time.items()):
        if not changes or changes[-1][1] != code:
            name = mode_names.get(code, f'Unknown mode ({code})')
            changes.append((time_s, code, name))
    return changes


def build_3d_trajectory(parsed_summary):
    """Convert GPS samples to local East/North/Up coordinates."""

    time_series = parsed_summary['time_series']
    gps = time_series.get('GPS')
    required = ('TimeS', 'Lat', 'Lng', 'Alt')

    if not gps:
        alternative_sources = [
            name for name in ('GPS2', 'GPSB') if time_series.get(name)
        ]
        if alternative_sources:
            sources = ', '.join(alternative_sources)
            raise ValueError(
                f'Found GPS records in {sources}. '
                '3D playback currently expects the GPS message.'
            )
        raise ValueError('No GPS position records were found in this log.')

    missing_fields = [field for field in required if field not in gps]
    if missing_fields:
        fields = ', '.join(missing_fields)
        raise ValueError(f'GPS records are missing required fields ({fields}).')

    n = len(gps['TimeS'])
    if n == 0:
        raise ValueError('No GPS position records were found in this log.')


    if any(len(gps[field]) != n for field in required):
        raise ValueError('GPS time and position arrays are not aligned')

    # Select the primary GPS instance
    sensor_ids = gps.get('I')

    if sensor_ids is not None and len(sensor_ids) != n:
        raise ValueError('GPS instance data is not aligned')

    primary_id = (
        0 if 0 in sensor_ids else sensor_ids[0]
    ) if sensor_ids else None

    gps_status = gps.get('Status')

    if gps_status is not None and len(gps_status) != n:
        raise ValueError('GPS status data is not aligned')

    records = []
    selected_count = 0
    rejected_fix_count = 0

    for i in range(n):

        if primary_id is not None and sensor_ids[i] != primary_id:
            continue

        selected_count += 1

        # Keep only samples with a valid 3D GPS fix
        if gps_status is not None and gps_status[i] < 3:
            rejected_fix_count += 1
            continue

        t = float(gps['TimeS'][i])
        lat = float(gps['Lat'][i])
        lng = float(gps['Lng'][i])
        alt = float(gps['Alt'][i])

        if not all(math.isfinite(v) for v in (t, lat, lng, alt)):
            continue

        if not (-90 <= lat <= 90 and -180 <= lng <= 180):
            continue

        records.append((t, lat, lng, alt))

    if not records:
        receiver = (
            f'GPS instance {primary_id}'
            if primary_id is not None
            else 'The GPS receiver'
        )

        if selected_count > 0 and rejected_fix_count == selected_count:
            raise ValueError(
                f'{receiver} reported 0 valid 3D fixes across '
                f'{selected_count} GPS records.'
            )

        raise ValueError(f'{receiver} has no usable GPS timestamps and positions.')

    if len(records) == 1:
        raise ValueError(
            'Only 1 usable GPS position was found. '
            'At least 2 are required to draw a flight path.'
        )

    records.sort(key=lambda row: row[0])

    # First valid GPS sample is the local origin
    _, lat0, lng0, alt0 = records[0]

    earth_radius_m = 6371000

    time_s = []
    east_m = []
    north_m = []
    up_m = []

    for t, lat, lng, alt in records:
        east = (
            earth_radius_m
            * math.cos(math.radians(lat0))
            * math.radians(lng - lng0)
        )
        north = earth_radius_m * math.radians(lat - lat0)
        up = alt - alt0

        time_s.append(t)
        east_m.append(east)
        north_m.append(north)
        up_m.append(up)

    return {
        'time_s': time_s,
        'east_m': east_m,
        'north_m': north_m,
        'up_m': up_m,
        'gps_samples': records,
        'gps_instance': primary_id,
    }


def build_geographic_samples(parsed_summary, track):
    """Return samples as (time_s, longitude, latitude, ellipsoid_height_m)."""
    gpa = parsed_summary['time_series'].get('GPA', {})
    if not all(field in gpa for field in ('TimeS', 'I', 'AEl')):
        raise ValueError('The log is missing timestamped GPA.AEl heights or GPS instance IDs.')

    gps_instance = track['gps_instance']
    if gps_instance is None:
        raise ValueError('The GPS instance cannot be matched to GPA.AEl.')

    unknown_height_m = -2_147_483_648 * 0.01
    height_by_time = {}

    for time_s, instance, height_m in zip(
        gpa['TimeS'], gpa['I'], gpa['AEl'], strict=True,
    ):
        valid_height = math.isfinite(height_m) and height_m != unknown_height_m
        if instance == gps_instance and valid_height:
            height_by_time[time_s] = height_m

    samples = []
    for time_s, latitude, longitude, _altitude in track['gps_samples']:
        if time_s not in height_by_time:
            raise ValueError(
                f'No valid GPA.AEl height for GPS instance '
                f'{gps_instance} at {time_s:.3f} s.'
            )

        samples.append((time_s, longitude, latitude, height_by_time[time_s]))

    return samples


def build_estimated_position_samples(parsed_summary, source):
    """Return (time_s, longitude, latitude, raw_altitude_m) for POS or AHR2."""
    data = parsed_summary['time_series'].get(source, {})
    columns = [data.get(field, ()) for field in ('TimeS', 'Lng', 'Lat', 'Alt')]
    if len({len(column) for column in columns}) != 1:
        return []

    samples_by_time = {}
    for time_s, longitude, latitude, altitude in zip(*columns):
        if not all(
            isinstance(value, (int, float)) and math.isfinite(value)
            for value in (time_s, longitude, latitude, altitude)
        ):
            continue
        if not (-180 <= longitude <= 180 and -90 <= latitude <= 90):
            continue
        if longitude == 0 and latitude == 0:
            continue
        samples_by_time[time_s] = (longitude, latitude, altitude)

    return [(time_s, *position) for time_s, position in sorted(samples_by_time.items())]


def build_estimated_trajectory_sources(parsed_summary, track, gps_map_samples):
    """Return usable POS/AHR2 tracks with approximate ellipsoid heights."""
    gps_altitude_by_time = {
        time_s: altitude
        for time_s, _, _, altitude in track['gps_samples']
    }
    height_differences = [
        ellipsoid_height - gps_altitude_by_time[time_s]
        for time_s, _, _, ellipsoid_height in gps_map_samples
        if time_s in gps_altitude_by_time
    ]
    if not height_differences:
        return {}

    height_offset = median(height_differences)
    sources = {}
    for source in ('POS', 'AHR2'):
        samples = build_estimated_position_samples(parsed_summary, source)
        if len(samples) >= 2:
            sources[source] = [
                (time_s, longitude, latitude, altitude + height_offset)
                for time_s, longitude, latitude, altitude in samples
            ]

    return sources



def build_attitude_samples(parsed_summary, source='ATT'):
    """Return (time_s, yaw_deg, pitch_deg, roll_deg) in log time order."""
    att = parsed_summary['time_series'].get(source, {})
    times = att.get('TimeS', ())
    yaws = att.get('Yaw', ())
    pitches = att.get('Pitch', ())
    rolls = att.get('Roll', ())

    if len(times) != len(yaws):
        return []

    if len(pitches) != len(times):
        pitches = [None] * len(times)
    if len(rolls) != len(times):
        rolls = [None] * len(times)

    def is_valid(value):
        return isinstance(value, (int, float)) and math.isfinite(value)

    samples = []
    for time_s, yaw, pitch, roll in zip(times, yaws, pitches, rolls):
        if not is_valid(time_s) or not is_valid(yaw):
            continue

        samples.append((
            time_s,
            yaw,
            pitch if is_valid(pitch) else None,
            roll if is_valid(roll) else None,
        ))

    return sorted(samples, key=lambda sample: sample[0])

def build_map_waypoints(parsed_summary):
    """Return recorded navigation waypoints as (number, latitude, longitude)."""
    commands = parsed_summary['time_series'].get('CMD', {})
    numbers = commands.get('CNum', ())
    command_ids = commands.get('CId', ())
    latitudes = commands.get('Lat', ())
    longitudes = commands.get('Lng', ())
    frames = commands.get('Frame', [0] * len(numbers))

    columns = (numbers, command_ids, latitudes, longitudes, frames)
    if any(len(column) != len(numbers) for column in columns):
        return []

    global_frames = {0, 3, 5, 6, 10, 11}
    waypoints = set()

    for number, command_id, latitude, longitude, frame in zip(*columns):
        if command_id != 16 or frame not in global_frames:
            continue
        if not isinstance(number, int) or number <= 0:
            continue
        if not all(
            isinstance(value, (int, float)) and math.isfinite(value)
            for value in (latitude, longitude)
        ):
            continue
        if not (-90 <= latitude <= 90 and -180 <= longitude <= 180):
            continue
        if latitude == 0 and longitude == 0:
            continue

        waypoints.add((number, latitude, longitude))

    return sorted(waypoints)


def build_map_fences(parsed_summary):
    data = parsed_summary['time_series'].get('FNCE', {})
    fields = ('Tot', 'Seq', 'Type', 'Lat', 'Lng', 'Count', 'Radius')
    columns = [data.get(field, ()) for field in fields]
    if any(len(column) != len(columns[0]) for column in columns):
        return []

    rows = list(zip(*columns))

    # Find the latest complete snapshot, starting at sequence zero.
    for start in range(len(rows) - 1, -1, -1):
        total, sequence = rows[start][:2]
        if sequence != 0 or not isinstance(total, int) or total <= 0:
            continue

        snapshot = rows[start:start + total]
        if len(snapshot) == total and all(
            row[:2] == (total, index) for index, row in enumerate(snapshot)
        ):
            break
    else:
        return []

    def valid_coordinate(latitude, longitude):
        return (
            isinstance(latitude, (int, float))
            and isinstance(longitude, (int, float))
            and -90 <= latitude <= 90
            and -180 <= longitude <= 180
        )

    fences = []
    index = 0
    circle_types = {92, 93, 94, 96}

    while index < len(snapshot):
        _, _, fence_type, latitude, longitude, count, radius = snapshot[index]

        if fence_type in (97, 98):
            if not isinstance(count, int) or count < 3:
                break

            vertices = snapshot[index:index + count]
            if len(vertices) != count or any(
                row[2] != fence_type or row[5] != count for row in vertices
            ):
                break

            coordinates = [(row[3], row[4]) for row in vertices]
            if all(valid_coordinate(lat, lng) for lat, lng in coordinates):
                if len(set(coordinates)) >= 3:
                    fences.append({
                        'kind': 'polygon',
                        'exclusion': fence_type == 97,
                        'coordinates': coordinates,
                    })

            index += count
            continue

        if (
            fence_type in circle_types
            and valid_coordinate(latitude, longitude)
            and isinstance(radius, (int, float))
            and math.isfinite(radius)
            and radius > 0
        ):
            fences.append({
                'kind': 'circle',
                'exclusion': fence_type in (93, 96),
                'coordinates': (latitude, longitude),
                'radius': radius,
            })

        index += 1

    return fences


def make_3d_figure(track):
    """Create a 3D flight path and initial vehicle marker."""

    fig = go.Figure()

    # Complete flight trajectory
    fig.add_trace(
        go.Scatter3d(
            x=track['east_m'],
            y=track['north_m'],
            z=track['up_m'],
            mode='lines',
            name='Flight Trajectory',
            line=dict(width=5)
        )
    )

    # Initial aircraft position
    fig.add_trace(
        go.Scatter3d(
            x=[track['east_m'][0]],
            y=[track['north_m'][0]],
            z=[track['up_m'][0]],
            mode='markers',
            name='Vehicle Position',
            marker=dict(size=7)
        )
    )

    fig.update_layout(
        
        scene=dict(
            xaxis_title='East (m)',
            yaxis_title='North (m)',
            zaxis_title='Relative Altitude (m)',
            aspectmode='data'
        ),
        margin=dict(l=0, r=0, t=16, b=0),
        uirevision='flight_3d'
    )

    return fig


def get_log_time_bounds(parsed_summary):
    end_time = max(
        (
            time_s
            for series in parsed_summary['time_series'].values()
            for time_s in series.get('TimeS', ())
            if math.isfinite(time_s)
        ),
        default=0.0,
    )
    return 0.0, max(0.0, end_time)



def get_position_index(track, time_s, gap_threshold_s=GPS_GAP_THRESHOLD_S):
    """Find the latest recorded GPS position at a given time."""

    times = track['time_s']
    index = max(0, bisect_right(times, time_s) - 1)

    if (
        index + 1 < len(times)
        and times[index] < time_s
        and times[index + 1] - times[index] > gap_threshold_s
    ):
        return None
    return index



def get_playback_position(track, time_s):
    """Return the displayed position and whether it was interpolated."""
    axes = ('east_m', 'north_m', 'up_m')
    index = get_position_index(track, time_s)

    if index is not None:
        position = tuple(track[axis][index] for axis in axes)
        return position, False

    times = track['time_s']
    right_index = bisect_right(times, time_s)
    left_index = right_index - 1

    elapsed = time_s - times[left_index]
    duration = times[right_index] - times[left_index]
    fraction = elapsed / duration

    position = []
    for axis in axes:
        start = track[axis][left_index]
        end = track[axis][right_index]
        position.append(start + fraction * (end - start))

    return tuple(position), True





def next_playback_time(track, current_time, delta_s=1.5):
    """Advance the timeline and clamp it to the flight bounds."""
    times = track['time_s']
    target = current_time + delta_s
    return max(times[0], min(target, times[-1]))