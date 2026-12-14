
from collections import Counter
from pathlib import Path
from tempfile import TemporaryDirectory
from pymavlink import mavutil


def parse_bin_bytes(raw_data: bytes) -> dict:
    """Parse a DataFlash BIN log and return a summary."""

    if not raw_data:
        raise ValueError('The log file is empty')

    message_counts = Counter()
    fields = {}
    samples = {}
    time_series = {}

    # pymavlink expects a file path for DataFlash BIN logs
    with TemporaryDirectory() as folder:
        path = Path(folder) / 'uploaded.bin'
        path.write_bytes(raw_data)

        with mavutil.mavlink_connection(str(path)) as reader:

            while True:
                msg = reader.recv_match()

                if msg is None:
                    break

                msg_type = msg.get_type()

                if msg_type == 'BAD_DATA':
                    continue

                message_counts[msg_type] += 1

                # Convert message to dictionary
                message = msg.to_dict()

                # Store one sample and identify fields
                if msg_type not in fields:
                    fields[msg_type] = [
                        key for key in message
                        if key != 'mavpackettype'
                    ]

                    samples[msg_type] = message

                # Store complete time series
                time_series.setdefault(msg_type, {})

                for field, value in message.items():
                    if field == 'mavpackettype':
                        continue

                    time_series[msg_type].setdefault(field, [])
                    time_series[msg_type][field].append(value)

    if not message_counts:
        raise ValueError('No valid log messages found')

    # Convert timestamps to seconds using a common time origin

    # Find the earliest timestamp across all message types
    t0_us = min(
        min(data['TimeUS'])
        for data in time_series.values()
        if 'TimeUS' in data and data['TimeUS']
    )

    # Create TimeS for each message type
    for msg_type, data in time_series.items():
        if 'TimeUS' in data:
            data['TimeS'] = [(t - t0_us) / 1e6 for t in data['TimeUS']]
    

    return {
        'message_counts': dict(message_counts),
        'fields': fields,
        'samples': samples,
        'total_messages': sum(message_counts.values()),
        'time_series': time_series,
        't0_us':t0_us,
    }




def get_field_series(parsed_summary, msg_type, field, instance=None):
    """Get time and values for a selected message field."""

    time_series = parsed_summary['time_series']

    # Access selected message type
    if msg_type not in time_series:
        raise KeyError(f'Message type {msg_type} not found')

    data = time_series[msg_type]

    # Check requested field and timestamp
    if field not in data or 'TimeS' not in data:
        raise KeyError(f'{msg_type}.{field} is unavailable')

    times = data['TimeS']
    values = data[field]

    if len(times) != len(values):
        raise ValueError('Time and field lengths do not match')

    # No instance filtering
    if instance is None:
        return times, values

    # Filter by sensor instance
    if 'I' not in data:
        raise ValueError(f'{msg_type} has no instance field')

    ids = data['I']

    if len(ids) != len(times):
        raise ValueError('Instance and time lengths do not match')

    filtered_times = []
    filtered_values = []

    for t, value, sensor_id in zip(times, values, ids):
        if sensor_id == instance:
            filtered_times.append(t)
            filtered_values.append(value)

    return filtered_times, filtered_values
