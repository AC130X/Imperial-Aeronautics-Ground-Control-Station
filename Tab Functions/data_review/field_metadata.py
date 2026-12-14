from .plotting import get_plot_unit


FIELD_METADATA = {
    ('ATT', 'Roll'): ('Roll angle', 'Estimated roll attitude of the aircraft.'),
    ('ATT', 'Pitch'): ('Pitch angle', 'Estimated pitch attitude of the aircraft.'),
    ('ATT', 'Yaw'): ('Yaw angle', 'Estimated yaw heading of the aircraft.'),
    ('ATT', 'DesRoll'): ('Desired roll angle', 'Roll attitude target.'),
    ('ATT', 'DesPitch'): ('Desired pitch angle', 'Pitch attitude target.'),
    ('ATT', 'DesYaw'): ('Desired yaw angle', 'Yaw heading target.'),

    ('GPS', 'Status'): ('GPS fix status', 'Receiver fix type, such as 2D, 3D or RTK.'),
    ('GPS', 'I'): ('GPS instance', 'Index of the GPS receiver that produced this record.'),
    ('GPS', 'GMS'): ('GPS time of week', 'Time elapsed since the start of the GPS week.'),
    ('GPS', 'GWk'): ('GPS week number', 'Week number reported by the GPS receiver.'),
    ('GPS', 'NSats'): ('Visible satellites', 'Number of satellites visible to the receiver.'),
    ('GPS', 'HDop'): ('Horizontal dilution of precision', 'Effect of satellite geometry on horizontal positioning precision.'),
    ('GPS', 'Lat'): ('GPS latitude', 'Latitude reported by the GNSS receiver.'),
    ('GPS', 'Lng'): ('GPS longitude', 'Longitude reported by the GNSS receiver.'),
    ('GPS', 'Alt'): ('GPS altitude', 'Altitude reported by the GNSS receiver.'),
    ('GPS', 'Spd'): ('Ground speed', 'Horizontal speed over the ground.'),
    ('GPS', 'GCrs'): ('Ground course', 'Direction of travel over the ground.'),
    ('GPS', 'VZ'): ('GPS vertical speed', 'Vertical speed reported by the GNSS receiver.'),
    ('IMU', 'I'): ('IMU instance', 'Index of the inertial measurement unit.'),
    ('IMU', 'GyrX'): ('X-axis angular rate', 'Rotation rate measured by the gyroscope about the X axis.'),
    ('IMU', 'GyrY'): ('Y-axis angular rate', 'Rotation rate measured by the gyroscope about the Y axis.'),
    ('IMU', 'GyrZ'): ('Z-axis angular rate', 'Rotation rate measured by the gyroscope about the Z axis.'),
    ('IMU', 'AccX'): ('X-axis acceleration', 'Acceleration measured by the accelerometer along the X axis.'),
    ('IMU', 'AccY'): ('Y-axis acceleration', 'Acceleration measured by the accelerometer along the Y axis.'),
    ('IMU', 'AccZ'): ('Z-axis acceleration', 'Acceleration measured by the accelerometer along the Z axis.'),
    ('IMU', 'T'): ('IMU temperature', 'Temperature reported by the inertial measurement unit.'),

    ('BARO', 'I'): ('Barometer instance', 'Index of the barometer sensor.'),
    ('BARO', 'Alt'): ('Barometric altitude', 'Altitude calculated from barometer readings.'),
    ('BARO', 'AltAMSL'): ('Barometric altitude above mean sea level', 'Barometer-derived altitude referenced to mean sea level.'),
    ('BARO', 'Press'): ('Atmospheric pressure', 'Pressure measured by the barometer.'),
    ('BARO', 'CPress'): ('Compensated atmospheric pressure', 'Barometric pressure after compensation.'),
    ('BARO', 'Temp'): ('Barometer temperature', 'Temperature reported by the barometer.'),
    ('BARO', 'CRt'): ('Barometric climb rate', 'Climb rate derived from the primary barometer.'),
    ('BAT', 'Inst'): ('Battery instance', 'Index of the battery monitor.'),
    ('BAT', 'Volt'): ('Battery voltage', 'Voltage measured by the battery monitor.'),
    ('BAT', 'VoltR'): ('Estimated resting voltage', 'Estimated battery voltage at rest.'),
    ('BAT', 'Curr'): ('Battery current', 'Current measured by the battery monitor.'),
    ('BAT', 'CurrTot'): ('Consumed battery charge', 'Charge accumulated from battery current over time.'),
    ('BAT', 'EnrgTot'): ('Consumed battery energy', 'Total energy expended by the battery.'),
    ('BAT', 'Temp'): ('Battery temperature', 'Temperature reported by the battery monitor.'),
    ('BAT', 'RemPct'): ('Remaining battery percentage', 'Estimated percentage of battery capacity remaining.'),

    ('RATE', 'RDes'): ('Desired roll rate', 'Roll rotation-rate target.'),
    ('RATE', 'R'): ('Achieved roll rate', 'Actual roll rotation rate.'),
    ('RATE', 'PDes'): ('Desired pitch rate', 'Pitch rotation-rate target.'),
    ('RATE', 'P'): ('Achieved pitch rate', 'Actual pitch rotation rate.'),
    ('RATE', 'YDes'): ('Desired yaw rate', 'Yaw rotation-rate target.'),
    ('RATE', 'Y'): ('Achieved yaw rate', 'Actual yaw rotation rate.'),
}

_ADDITIONAL_UNITS = {
    ('GPS', 'GMS'): 'ms',
    ('GPS', 'GWk'): 'weeks',
    ('GPS', 'NSats'): 'satellites',
}


def get_field_tooltip(msg_type: str, field: str) -> str | None:
    metadata = FIELD_METADATA.get((msg_type, field))
    if metadata is None:
        return None

    name, description = metadata
    text = f'{name} — {description}'

    unit = get_plot_unit(msg_type, field) or _ADDITIONAL_UNITS.get((msg_type, field))
    if unit:
        text += f' Unit: {unit}.'

    return text