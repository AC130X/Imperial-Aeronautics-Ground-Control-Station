function enableMinimapLayout(panel, canvas) {
    const edge = 8;
    const bottomSpace = 36;
    const clamp = (value, min, max) => Math.max(min, Math.min(value, max));

    function placePanel(left, top) {
        const box = panel.getBoundingClientRect();
        panel.style.right = 'auto';
        panel.style.bottom = 'auto';
        panel.style.left = `${clamp(left, edge, innerWidth - box.width - edge)}px`;
        panel.style.top = `${clamp(top, edge, innerHeight - box.height - bottomSpace)}px`;
    }

    function bindDrag(handle, adjust) {
        let drag = null;

        handle.addEventListener('pointerdown', (event) => {
            if (!event.isPrimary || event.button !== 0) return;

            event.preventDefault();
            const box = panel.getBoundingClientRect();
            drag = {
                id: event.pointerId,
                x: event.clientX,
                y: event.clientY,
                box,
                canvasHeight: canvas.getBoundingClientRect().height,
            };

            placePanel(box.left, box.top);
            handle.setPointerCapture(event.pointerId);
        });

        handle.addEventListener('pointermove', (event) => {
            if (drag?.id !== event.pointerId) return;

            adjust(drag, event.clientX - drag.x, event.clientY - drag.y);
        });

        handle.addEventListener('lostpointercapture', () => {
            drag = null;
        });
    }

    bindDrag(document.getElementById('flight-minimap-move'), (drag, dx, dy) => {
        placePanel(drag.box.left + dx, drag.box.top + dy);
    });

    bindDrag(document.getElementById('flight-minimap-resize'), (drag, dx, dy) => {
        const controlsHeight = drag.box.height - drag.canvasHeight;
        const maxWidth = Math.max(1, innerWidth - 2 * edge);
        const maxHeight = Math.max(1, innerHeight - edge - bottomSpace - controlsHeight);

        panel.style.width = `${clamp(drag.box.width + dx, Math.min(240, maxWidth), maxWidth)}px`;
        canvas.style.height = `${clamp(drag.canvasHeight + dy, Math.min(120, maxHeight), maxHeight)}px`;

        placePanel(drag.box.left, drag.box.top);
    });

    return () => {
        if (panel.hidden || !panel.style.left) return;

        const box = panel.getBoundingClientRect();
        placePanel(box.left, box.top);
    };
}



export function createFlightMinimap(samples, waypoints, fences) {
    if (typeof L === 'undefined') {
        console.warn('Leaflet could not be loaded.');
        return null;
    }

    const panel = document.getElementById('flight-minimap');
    panel.hidden = false;

    const toCoordinates = trackSamples => trackSamples.map(([, longitude, latitude]) => [
        latitude, longitude,
    ]);
    const coordinates = toCoordinates(samples);

    const map = L.map('flight-minimap-canvas', { maxZoom: 21 });

    L.tileLayer('https://tile.openstreetmap.org/{z}/{x}/{y}.png', {
        maxZoom: 21,
        maxNativeZoom: 19,
        attribution: '&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors',
    }).addTo(map);

    const track = L.polyline(coordinates, {
        color: '#1d4ed8',
        weight: 3,
    }).addTo(map);

    for (const fence of fences) {
        const style = {
            color: fence.exclusion ? '#b91c1c' : '#15803d',
            weight: 2,
            fillOpacity: 0.12,
        };

        const layer = fence.kind === 'circle'
            ? L.circle(fence.coordinates, { ...style, radius: fence.radius })
            : L.polygon(fence.coordinates, style);

        layer.bindTooltip(
            fence.exclusion ? 'Exclusion fence' : 'Inclusion fence'
        ).addTo(map);
    }

    for (const [number, latitude, longitude] of waypoints) {
        L.circleMarker([latitude, longitude], {
            radius: 5,
            color: '#fff',
            weight: 2,
            fillColor: '#7c3aed',
            fillOpacity: 1,
        }).bindTooltip(`WP ${number}`).addTo(map);
    }


    const marker = L.marker(coordinates[0], {
        interactive: false,
        keyboard: false,
        icon: L.divIcon({
            className: 'minimap-aircraft-icon',
            html: '<span class="minimap-aircraft-symbol"></span>',
            iconSize: [22, 22],
            iconAnchor: [11, 11],
        }),
    }).addTo(map);

    function fitTrack() {
        map.fitBounds(track.getBounds(), { padding: [16, 16] });
    }

    fitTrack();

    const followButton = document.getElementById('flight-minimap-follow');
    let following = false;

    function centerOnAircraft() {
        if (following && panel.open && !panel.hidden) {
            map.panTo(marker.getLatLng(), { animate: false });
        }
    }

    function setFollowing(enabled) {
        following = enabled;
        followButton.setAttribute('aria-pressed', String(enabled));
        centerOnAircraft();
    }

    followButton.addEventListener('click', () => setFollowing(!following));
    document.getElementById('flight-minimap-fit-track')
        .addEventListener('click', () => {
            setFollowing(false);
            fitTrack();
        });
    map.on('dragstart', () => setFollowing(false));

    const toggleButton = document.getElementById('flight-minimap-toggle');
    toggleButton.hidden = false;

    toggleButton.addEventListener('click', () => {
        const show = panel.hidden;
        panel.hidden = !show;
        toggleButton.textContent = show ? 'Hide flight map' : 'Show flight map';
        toggleButton.setAttribute('aria-expanded', String(show));

        if (show && panel.open) {
            requestAnimationFrame(() => {
                map.invalidateSize({ pan: false });
                centerOnAircraft();
            });
        }
    });

    panel.addEventListener('toggle', () => {
        if (panel.open) {
            requestAnimationFrame(() => {
                map.invalidateSize({ pan: false });
                centerOnAircraft();
            });
        }
    });

    const canvas = document.getElementById('flight-minimap-canvas');
    const keepMinimapInView = enableMinimapLayout(panel, canvas);

    new ResizeObserver(([entry]) => {
        if (!entry.contentRect.width || !entry.contentRect.height) return;

        keepMinimapInView();
        map.invalidateSize({ pan: false });
        centerOnAircraft();
    }).observe(canvas);



    function updateAircraft(position, yawDeg) {
        const point = Cesium.Cartographic.fromCartesian(position);
        marker.setLatLng([
            Cesium.Math.toDegrees(point.latitude),
            Cesium.Math.toDegrees(point.longitude),
        ]);

        const icon = marker.getElement();
        if (icon) {
            const hasHeading = Number.isFinite(yawDeg);
            icon.classList.toggle('has-heading', hasHeading);
            if (hasHeading) {
                icon.style.setProperty('--flight-yaw', `${yawDeg}deg`);
            }
        }

        centerOnAircraft();
    }

    return {
        updateAircraft,
        setTrack(nextSamples) {
            track.setLatLngs(toCoordinates(nextSamples));
        },
    };
}