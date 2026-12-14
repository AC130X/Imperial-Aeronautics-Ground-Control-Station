import { createFlightCamera } from './camera.js';
import { createFlightMinimap } from './minimap.js';

const AIRCRAFT_DISPLAY_DEFAULTS = {
    scale: 0.10,
    minimumPixelSize: 32,
    maximumScale: 0.25,
};

function readCesiumAirWingspan(gltf) {
    const sceneId = gltf.scene ?? Object.keys(gltf.scenes ?? {})[0];
    const horizontalAxes = [0, 2];

    for (const nodeId of gltf.scenes?.[sceneId]?.nodes ?? []) {
        const node = gltf.nodes?.[nodeId];
        const meshIds = node?.meshes ?? [node?.mesh];
        const airframe = meshIds.map(id => gltf.meshes?.[id])
            .find(mesh => mesh?.name === 'Cesium_Air');
        if (!airframe) continue;

        const bounds = (airframe.primitives ?? []).map(
            primitive => gltf.accessors?.[primitive.attributes?.POSITION]
        );
        const usableBounds = bounds.length > 0 && bounds.every(bound =>
            horizontalAxes.every(axis =>
                Number.isFinite(bound?.min?.[axis])
                && Number.isFinite(bound?.max?.[axis])
                && bound.max[axis] >= bound.min[axis]
            )
        );
        if (!usableBounds) return null;

        // The two published Cesium Air versions have the wing on local X or Z.
        const widths = horizontalAxes.map(axis => {
            const min = Math.min(...bounds.map(bound => bound.min[axis]));
            const max = Math.max(...bounds.map(bound => bound.max[axis]));
            const axisScale = node.matrix
                ? Math.hypot(...node.matrix.slice(4 * axis, 4 * axis + 3))
                : Math.abs(node.scale?.[axis] ?? 1);
            return (max - min) * axisScale;
        });

        const wingspan = Math.max(...widths);
        return wingspan > 0 && Number.isFinite(wingspan) ? wingspan : null;
    }
    return null;
}

function bindWingspanControl(input, model, scene, originalWingspan) {
    if (originalWingspan === null) {
        input.title = 'Wingspan calibration is unavailable for this model.';
        return;
    }

    input.disabled = false;
    input.title = 'Clear the field to restore Auto size.';
    input.addEventListener('input', () => input.setCustomValidity(''));
    input.addEventListener('change', () => {
        const useAuto = input.value === '' && !input.validity.badInput;
        const scale = useAuto
            ? AIRCRAFT_DISPLAY_DEFAULTS.scale
            : input.valueAsNumber / originalWingspan;

        if (!Number.isFinite(scale) || scale <= 0) {
            input.setCustomValidity('Enter a positive wingspan in metres.');
            input.reportValidity();
            return;
        }

        input.setCustomValidity('');
        model.scale = scale;
        model.minimumPixelSize = useAuto ? AIRCRAFT_DISPLAY_DEFAULTS.minimumPixelSize : 0;
        model.maximumScale = useAuto ? AIRCRAFT_DISPLAY_DEFAULTS.maximumScale : undefined;
        scene.requestRender();
    });
}

const loading = document.getElementById('map-loading');

function showError(error) {
    loading.textContent = 'Could not start Cesium: ' + error.message;
}

async function loadMapLayers(viewer, token) {
    const status = document.getElementById('map-layer-status');

    if (!token) {
        status.textContent = 'Cesium access token not configured. Please contact the ICAV team to obtain access.';
        return;
    }

    status.textContent = 'Loading satellite imagery and terrain…';
    const failures = new Map();

    function getStatusCode(error) {
        const code = error?.statusCode ?? error?.error?.statusCode;
        const reportedCode = String(error?.message ?? '').match(/\bStatus Code:\s*(401|403)\b/i);
        return Number(code ?? reportedCode?.[1]);
    }

    function showLayerFailure(name, code) {
        let detail = 'Could not load this layer. Check your connection or contact the ICAV team.';
        if (code === 401) {
            detail = 'Cesium access token rejected (HTTP 401). Contact the ICAV team.';
        } else if (code === 403) {
            detail = 'Cesium access denied (HTTP 403). Check asset permissions and allowed URLs.';
        }
        failures.set(name, `${name}: ${detail}`);
        status.textContent = [...failures.values()].join(' · ');
    }

    async function loadLayer(name, createProvider, installProvider) {
        try {
            const provider = await createProvider();
            provider.errorEvent.addEventListener(error => {
                const code = getStatusCode(error);
                if (code === 401 || code === 403) {
                    showLayerFailure(name, code);
                }
            });
            installProvider(provider);
            viewer.scene.requestRender();
        } catch (error) {
            showLayerFailure(name, getStatusCode(error));
        }
    }

    await Promise.all([
        loadLayer(
            'Satellite imagery',
            () => Cesium.IonImageryProvider.fromAssetId(2, { accessToken: token }),
            provider => viewer.imageryLayers.addImageryProvider(provider)
        ),
        loadLayer(
            'World Terrain',
            async () => {
                const resource = await Cesium.IonResource.fromAssetId(1, { accessToken: token });
                return Cesium.CesiumTerrainProvider.fromUrl(resource);
            },
            provider => { viewer.terrainProvider = provider; }
        ),
    ]);

    if (failures.size === 0) {
        status.textContent = 'Satellite imagery · World Terrain';
    }
}

let latestTime = null;
let updateAircraft = null;
let trackReceived = false;

function firstSampleAfter(samples, timeS) {
    let lower = 0;
    let upper = samples.length;

    while (lower < upper) {
        const middle = Math.floor((lower + upper) / 2);
        if (samples[middle][0] <= timeS) {
            lower = middle + 1;
        } else {
            upper = middle;
        }
    }

    return lower;
}

function getAircraftModelMatrix(position, attitude) {
    if (!attitude) {
        return Cesium.Transforms.eastNorthUpToFixedFrame(position);
    }

    const [, yawDeg, pitchDeg, rollDeg] = attitude;

    return Cesium.Transforms.headingPitchRollToFixedFrame(
        position,
        new Cesium.HeadingPitchRoll(
            Cesium.Math.toRadians(yawDeg - 90),
            Cesium.Math.toRadians(pitchDeg ?? 0),
            Cesium.Math.toRadians(rollDeg ?? 0)
        )
    );
}

function findAircraftPosition(samples, positions, timeS, gapThresholdS) {
    const lower = firstSampleAfter(samples, timeS);
    const index = Math.max(0, lower - 1);
    const startTime = samples[index][0];

    if (timeS <= startTime || lower === samples.length) {
        return { position: positions[index], inGpsGap: false };
    }

    const interval = samples[lower][0] - startTime;
    if (interval <= gapThresholdS) {
        return { position: positions[index], inGpsGap: false };
    }

    const position = Cesium.Cartesian3.lerp(
        positions[index],
        positions[lower],
        (timeS - startTime) / interval,
        new Cesium.Cartesian3()
    );
    return { position, inGpsGap: true };
}

function getFlightModeColors(modeChanges) {
    const codes = [...new Set(modeChanges.map(([, code]) => code))];
    const colorCount = Math.max(11, codes.length);
    return new Map(codes.map((code, index) => [
        code,
        Cesium.Color.fromHsl(index / colorCount, 1, 0.5).toCssColorString(),
    ]));
}

function buildModeTrackSegments(samples, positions, modeChanges, gapThresholdS) {
    const segments = [];
    let nextChange = 0;
    let modeCode = null;

    function appendPart(start, end, code, isGap) {
        const last = segments[segments.length - 1];
        if (last && last.modeCode === code && last.isGap === isGap) {
            last.positions.push(end);
        } else {
            segments.push({ modeCode: code, isGap, positions: [start, end] });
        }
    }

    for (let i = 1; i < samples.length; i++) {
        const startTime = samples[i - 1][0];
        const endTime = samples[i][0];
        const start = positions[i - 1];
        const end = positions[i];

        while (nextChange < modeChanges.length && modeChanges[nextChange][0] <= startTime) {
            modeCode = modeChanges[nextChange][1];
            nextChange++;
        }

        if (endTime - startTime > gapThresholdS) {
            appendPart(start, end, null, true);
            continue;
        }

        let partStart = start;
        while (nextChange < modeChanges.length && modeChanges[nextChange][0] < endTime) {
            const [changeTime, newModeCode] = modeChanges[nextChange];
            const fraction = (changeTime - startTime) / (endTime - startTime);
            const boundary = Cesium.Cartesian3.lerp(
                start, end, fraction, new Cesium.Cartesian3()
            );

            appendPart(partStart, boundary, modeCode, false);
            partStart = boundary;
            modeCode = newModeCode;
            nextChange++;
        }

        appendPart(partStart, end, modeCode, false);
    }

    return segments;
}

function bindSourceTooltip(select, tooltipId, descriptions, fallback) {
    const tooltip = document.getElementById(tooltipId);
    if (!tooltip) return;

    const help = tooltip.parentElement;
    function updateText() {
        tooltip.textContent = descriptions.get(select.value) ?? fallback;
    }

    function allowTooltip() {
        help.removeAttribute('data-dismissed');
    }

    select.addEventListener('change', updateText);
    help.addEventListener('pointerenter', allowTooltip);
    help.addEventListener('focusin', allowTooltip);
    help.addEventListener('click', allowTooltip);
    document.addEventListener('keydown', event => {
        if (event.key === 'Escape' && help.matches(':hover, :focus-within')) {
            help.setAttribute('data-dismissed', '');
        }
    });

    updateText();
}

function renderFlightModeLegend(modeChanges, modeColors, trackSegments) {
    if (modeColors.size === 0) return;

    const legend = document.getElementById('flight-mode-legend');
    const items = document.getElementById('flight-mode-legend-items');
    items.replaceChildren();
    const currentMode = document.getElementById('flight-current-mode');
    const namesByCode = new Map(modeChanges.map(([, code, name]) => [code, name]));
    const rowsByCode = new Map();
    const descriptions = new Map([
        ['QSTABILIZE',
            'Stabilised VTOL flight. The pilot commands lean angle and manages altitude with throttle.'],
        ['FBWA',
            'Fly By Wire A. Holds the commanded roll and pitch within configured limits. The pilot controls throttle.'],
        ['MANUAL',
            'Direct RC control of the flight surfaces and throttle.'],
    ]);

    function addItem(name, color, description) {
        const row = document.createElement('li');
        const swatch = document.createElement('span');
        swatch.className = 'flight-mode-legend-swatch';
        swatch.setAttribute('aria-hidden', 'true');
        swatch.style.backgroundColor = color;

        if (description) row.title = description;
        row.append(swatch, name);
        items.append(row);
        return row;
    }

    for (const [code, color] of modeColors) {
        const name = namesByCode.get(code);
        rowsByCode.set(code, addItem(name, color, descriptions.get(name)));
    }

    const gap = trackSegments.find(segment => segment.isGap);
    const gapRow = gap ? addItem(
        'Position data gap (interpolated)',
        gap.color,
        'The line connects recorded positions across a gap in the selected source.'
    ) : null;

    legend.hidden = false;
    let activeRow = null;

    return (timeS, inGpsGap) => {
        const modeIndex = firstSampleAfter(modeChanges, timeS) - 1;
        const mode = modeChanges[modeIndex];
        const modeRow = mode ? rowsByCode.get(mode[1]) : null;
        const nextRow = inGpsGap ? gapRow : modeRow;

        const label = inGpsGap && mode ? 'Last recorded mode' : 'Current mode';
        const statusText = `${label}: ${mode?.[2] ?? 'No mode data'}`;
        if (currentMode.textContent !== statusText) {
            currentMode.textContent = statusText;
        }

        if (nextRow === activeRow) return;
        activeRow?.removeAttribute('aria-current');
        nextRow?.setAttribute('aria-current', 'true');
        activeRow = nextRow;
    };
}


function startMap(
    gpsSamples, token, gapThresholdS,
    attitudeSources = {}, waypoints = [], fences = [], modeChanges = [],
    estimatedSources = {},
) {
    try {
        const viewer = new Cesium.Viewer('map', {
            baseLayer: false,
            baseLayerPicker: false,
            geocoder: false,
            animation: false,
            timeline: false,
            fullscreenButton: false,
            requestRenderMode: true,
            terrainProvider: new Cesium.EllipsoidTerrainProvider(),
        });

        viewer.scene.globe.baseColor = Cesium.Color.STEELBLUE;

        const trajectorySources = new Map([['GPS', gpsSamples]]);
        for (const source of ['POS', 'AHR2']) {
            const rows = estimatedSources?.[source];
            if (Array.isArray(rows) && rows.length >= 2) {
                trajectorySources.set(source, rows);
            }
        }

        const trajectorySourceSelect = document.getElementById('flight-trajectory-source');
        const trajectoryStatus = document.getElementById('flight-trajectory-status');
        trajectorySourceSelect.replaceChildren(
            ...Array.from(trajectorySources.keys(), name => new Option(name, name))
        );
        trajectorySourceSelect.value = 'GPS';
        trajectorySourceSelect.disabled = trajectorySources.size === 1;
        bindSourceTooltip(
            trajectorySourceSelect,
            'flight-trajectory-source-tooltip',
            new Map([
                ['GPS', 'Global Positioning System. Position reported by the GPS receiver.'],
                ['POS', 'Position estimated by the autopilot.'],
                ['AHR2', 'Backup Attitude and Heading Reference System data. Uses the backup position estimate.'],
            ]),
            'The selected source supplies the aircraft position.'
        );

        let samples = gpsSamples;
        const buildPositions = (trackSamples, offsetM) =>
            trackSamples.map(([, longitude, latitude, height]) =>
                Cesium.Cartesian3.fromDegrees(longitude, latitude, height + offsetM)
            );
        let originalPositions = buildPositions(samples, 0);
        let positions = originalPositions;
        let altitudeOffsetM = 0;

        const modeColors = getFlightModeColors(modeChanges);
        const makeSegments = (trackSamples, trackPositions) => buildModeTrackSegments(
            trackSamples, trackPositions, modeChanges, gapThresholdS
        ).map(segment => ({
            ...segment,
            color: segment.isGap
                ? '#94a3b8'
                : (modeColors.get(segment.modeCode) ?? '#cbd5e1'),
        }));

        const trackCollection = viewer.scene.primitives.add(new Cesium.PolylineCollection());
        const addTrackPolylines = segments => segments.map(segment => trackCollection.add({
            positions: segment.positions,
            width: 4,
            material: Cesium.Material.fromType('Color', {
                color: Cesium.Color.fromCssColorString(segment.color),
            }),
        }));

        const trackSegments = makeSegments(samples, positions);
        let trackPolylines = addTrackPolylines(trackSegments);
        let updateFlightMode = renderFlightModeLegend(
            modeChanges, modeColors, trackSegments
        );

        const aircraft = viewer.entities.add({
            position: new Cesium.ConstantPositionProperty(positions[0]),
            point: {
                pixelSize: 13,
                color: Cesium.Color.ORANGERED,
                outlineColor: Cesium.Color.WHITE,
                outlineWidth: 2,
            },
        });

        const minimap = createFlightMinimap(samples, waypoints, fences);
        const updateCamera = createFlightCamera(viewer);

        const attitudeSourceSelect = document.getElementById('flight-attitude-source');
        const attitudeStatus = document.getElementById('flight-attitude-status');
        const availableAttitudes = Object.entries(attitudeSources)
            .filter(([, rows]) => Array.isArray(rows) && rows.length > 0);

        if (availableAttitudes.length > 0) {
            attitudeSourceSelect.replaceChildren(
                ...availableAttitudes.map(([name]) => new Option(name, name))
            );
            attitudeSourceSelect.value = availableAttitudes[0][0];
            attitudeSourceSelect.disabled = false;
        }

        let attitudeSamples = attitudeSources[attitudeSourceSelect.value] ?? [];
        bindSourceTooltip(
            attitudeSourceSelect,
            'flight-attitude-source-tooltip',
            new Map([
                ['ATT', 'Attitude. Uses the roll, pitch and yaw recorded by the autopilot.'],
                ['AHR2', 'Backup Attitude and Heading Reference System data. Uses the backup attitude estimate.'],
            ]),
            'No attitude data is available in this log.'
        );

        let aircraftModel = null;
        let aircraftMatrix;

        updateAircraft = (timeS) => {
            const { position, inGpsGap } = findAircraftPosition(
                samples, positions, timeS, gapThresholdS
            );
            aircraft.position.setValue(position);

            let positionNote = '';
            if (timeS < samples[0][0]) {
                positionNote = ' · Showing first recorded position';
            } else if (timeS > samples[samples.length - 1][0]) {
                positionNote = ' · Showing last recorded position';
            } else if (inGpsGap) {
                positionNote = ' · Position interpolated across data gap';
            }

            const pointCount = samples.length.toLocaleString('en-GB');
            const trajectoryText =
                `${trajectorySourceSelect.value} · ${pointCount} points${positionNote}`;
            if (trajectoryStatus.textContent !== trajectoryText) {
                trajectoryStatus.textContent = trajectoryText;
            }

            const attitudeIndex = firstSampleAfter(attitudeSamples, timeS) - 1;
            const attitude = attitudeSamples[attitudeIndex];
            const hasRecentHeading = Boolean(attitude && timeS - attitude[0] <= 5);

            let statusText = '';
            if (attitudeSamples.length === 0) {
                statusText = 'No attitude data in this log.';
            } else if (!attitude) {
                statusText = 'No attitude recorded yet. Showing default orientation.';
            } else if (!hasRecentHeading) {
                statusText = 'No recent attitude data. Holding the last recorded orientation.';
            }

            if (attitudeStatus.textContent !== statusText) {
                attitudeStatus.textContent = statusText;
            }
            attitudeStatus.hidden = statusText === '';

            const minimapPosition = altitudeOffsetM === 0
                ? position
                : findAircraftPosition(samples, originalPositions, timeS, gapThresholdS).position;
            minimap?.updateAircraft(minimapPosition, attitude?.[1]);
            aircraftMatrix = getAircraftModelMatrix(position, attitude);


            if (aircraftModel) {
                aircraftModel.modelMatrix = aircraftMatrix;
            }

            updateCamera(position, hasRecentHeading ? attitude[1] : undefined);
            updateFlightMode?.(timeS, inGpsGap);
            viewer.scene.requestRender();
        };

        attitudeSourceSelect.addEventListener('change', () => {
            attitudeSamples = attitudeSources[attitudeSourceSelect.value] ?? [];
            updateAircraft(latestTime ?? samples[0][0]);
        });
        
        trajectorySourceSelect.addEventListener('change', () => {
            const nextSamples = trajectorySources.get(trajectorySourceSelect.value);
            if (!nextSamples || nextSamples === samples) return;

            const nextOriginalPositions = buildPositions(nextSamples, 0);
            const nextPositions = altitudeOffsetM === 0
                ? nextOriginalPositions
                : buildPositions(nextSamples, altitudeOffsetM);
            const nextSegments = makeSegments(nextSamples, nextPositions);
            const nextTrackPolylines = addTrackPolylines(nextSegments);
            trackPolylines.forEach(polyline => trackCollection.remove(polyline));

            samples = nextSamples;
            originalPositions = nextOriginalPositions;
            positions = nextPositions;
            trackPolylines = nextTrackPolylines;
            updateFlightMode = renderFlightModeLegend(modeChanges, modeColors, nextSegments);
            minimap?.setTrack(samples);
            updateAircraft(latestTime ?? gpsSamples[0][0]);
        });

        const altitudeOffsetInput = document.getElementById('flight-altitude-offset');
        altitudeOffsetInput.addEventListener('input', () => {
            altitudeOffsetInput.setCustomValidity('');
        });

        altitudeOffsetInput.addEventListener('change', () => {
            const offsetM = altitudeOffsetInput.value === '' && !altitudeOffsetInput.validity.badInput
                ? 0
                : altitudeOffsetInput.valueAsNumber;
            if (!Number.isFinite(offsetM)) {
                altitudeOffsetInput.setCustomValidity('Enter a valid altitude offset in metres.');
                altitudeOffsetInput.reportValidity();
                return;
            }

            altitudeOffsetInput.setCustomValidity('');
            altitudeOffsetInput.value = String(offsetM);
            if (offsetM === altitudeOffsetM) return;

            const nextPositions = offsetM === 0
                ? originalPositions
                : buildPositions(samples, offsetM);
            const nextSegments = makeSegments(samples, nextPositions);

            nextSegments.forEach((segment, index) => {
                trackPolylines[index].positions = segment.positions;
            });
            positions = nextPositions;
            altitudeOffsetM = offsetM;
            updateAircraft(latestTime ?? samples[0][0]);
        });

        updateAircraft(latestTime ?? samples[0][0]);

        const wingspanInput = document.getElementById('flight-wingspan');
        let originalWingspan = null;

        Cesium.Model.fromGltfAsync({
            url: new URL('./models/Cesium_Air.glb', window.location.href).href,
            modelMatrix: aircraftMatrix,
            ...AIRCRAFT_DISPLAY_DEFAULTS,
            gltfCallback: gltf => {
                originalWingspan = readCesiumAirWingspan(gltf);
            },
        }).then(model => {
            aircraftModel = model;
            model.modelMatrix = aircraftMatrix;
            bindWingspanControl(wingspanInput, model, viewer.scene, originalWingspan);

            model.readyEvent.addEventListener(() => {
                aircraft.point.show = !model.show;
                viewer.scene.requestRender();
            });

            model.errorEvent.addEventListener(error => {
                model.show = false;
                aircraft.point.show = true;
                viewer.scene.requestRender();
                console.warn('Aircraft model failed to render:', error);
            });

            viewer.scene.primitives.add(model);
            viewer.scene.requestRender();
        }).catch(error => {
            wingspanInput.title = 'The aircraft model could not be loaded.';
            console.warn('Aircraft model failed to load:', error);
        });

        const bounds = Cesium.BoundingSphere.fromPoints(positions);
        viewer.camera.viewBoundingSphere(
            bounds,
            new Cesium.HeadingPitchRange(
                0,
                -1.15,
                Math.max(100, bounds.radius * 3)
            )
        );
        viewer.camera.lookAtTransform(Cesium.Matrix4.IDENTITY);

        const removeRenderListener = viewer.scene.postRender.addEventListener(() => {
            removeRenderListener();
            removeErrorListener();
            loading.remove();
            document.getElementById('flight-camera-controls').hidden = false;
            document.getElementById('flight-map-settings').hidden = false;
        });

        const removeErrorListener = viewer.scene.renderError.addEventListener(
            (_scene, error) => {
                removeRenderListener();
                removeErrorListener();
                showError(error);
            }
        );

        viewer.scene.requestRender();
        void loadMapLayers(viewer, token);
    } catch (error) {
        showError(error);
    }
}

window.addEventListener('message', (event) => {
    if (
        event.origin !== window.location.origin
        || event.source !== window.parent
    ) {
        return;
    }

    const message = event.data;
    if (message?.type === 'icav-flight-time') {
        if (Number.isFinite(message.timeS)) {
            latestTime = message.timeS;
            updateAircraft?.(latestTime);
        }
        return;
    }

    if (message?.type !== 'icav-flight-track' || trackReceived) {
        return;
    }

    const samples = message.samples;
    if (!Array.isArray(samples) || samples.length < 2) {
        showError(new Error('A GPS trajectory requires at least two points.'));
        return;
    }

    trackReceived = true;
    if (Number.isFinite(message.timeS)) {
        latestTime = message.timeS;
    }

    requestAnimationFrame(() => {
        startMap(
            samples, 
            message.ionToken, 
            message.gapThresholdS,
            message.attitudeSources ?? { ATT: message.attitudeSamples ?? [] },
            message.waypoints,
            message.fences,
            Array.isArray(message.modeChanges) ? message.modeChanges : [],
            message.trajectorySources,
        );
    });
});
