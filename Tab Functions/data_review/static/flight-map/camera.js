export function createFlightCamera(viewer) {
    const modeSelect = document.getElementById('flight-camera-mode');
    const trackingOptions = modeSelect.querySelectorAll(
        'option[value="follow"], option[value="chase"]'
    );
    const settings = document.getElementById('flight-follow-settings');
    const distance = document.getElementById('flight-follow-distance');
    const pitch = document.getElementById('flight-follow-pitch');
    const distanceValue = document.getElementById('flight-follow-distance-value');
    const pitchValue = document.getElementById('flight-follow-pitch-value');

    const { camera, scene } = viewer;
    const controller = scene.screenSpaceCameraController;
    const cameraOffset = new Cesium.HeadingPitchRange();
    let aircraftPosition;
    let aircraftYaw;
    let tracking = false;
    let transitioning = false;

    function stopTransition() {
        if (!transitioning) return;

        transitioning = false;
        camera.cancelFlight();
    }

    function getCameraHeading(yawDeg) {
        if (modeSelect.value === 'chase' && Number.isFinite(yawDeg)) {
            return Cesium.Math.zeroToTwoPi(Cesium.Math.toRadians(yawDeg));
        }
        return 0;
    }

    function updateCamera(position, yawDeg) {
        const heading = getCameraHeading(yawDeg);
        const changed = !Cesium.Cartesian3.equals(aircraftPosition, position)
            || cameraOffset.heading !== heading;
        aircraftPosition = position;
        aircraftYaw = yawDeg;
        cameraOffset.heading = heading;

        if (!tracking || scene.mode !== Cesium.SceneMode.SCENE3D) return;
        if (transitioning && !changed) return;

        stopTransition();
        controller.enableInputs = false;
        camera.lookAt(position, cameraOffset);
        camera.lookAtTransform(Cesium.Matrix4.IDENTITY);
    }

    function updateSettings() {
        cameraOffset.range = distance.valueAsNumber;
        cameraOffset.pitch = Cesium.Math.toRadians(-pitch.valueAsNumber);
        distanceValue.textContent = `${distance.value} m`;
        pitchValue.textContent = `${pitch.value}°`;

        if (tracking) {
            stopTransition();
            updateCamera(aircraftPosition, aircraftYaw);
            scene.requestRender();
        }
    }

    function enterFree() {
        modeSelect.value = 'free';
        settings.hidden = true;
        if (!tracking) return;

        tracking = false;
        stopTransition();
        controller.enableInputs = true;
    }

    function enterTracking() {
        camera.cancelFlight();
        viewer.trackedEntity = undefined;
        tracking = true;
        settings.hidden = false;
        controller.enableInputs = false;
        transitioning = true;
        cameraOffset.heading = getCameraHeading(aircraftYaw);

        const targetHeight = Cesium.Cartographic.fromCartesian(aircraftPosition).height;
        camera.flyToBoundingSphere(new Cesium.BoundingSphere(aircraftPosition, 0), {
            offset: cameraOffset,
            duration: 0.35,
            maximumHeight: Math.max(
                camera.positionCartographic.height,
                targetHeight + cameraOffset.range
            ),
            complete: () => {
                transitioning = false;
                queueMicrotask(() => {
                    if (!tracking || transitioning) return;
                    updateCamera(aircraftPosition, aircraftYaw);
                    scene.requestRender();
                });
            },
            cancel: () => {
                transitioning = false;
            },
        });
    }

    modeSelect.addEventListener('change', () => {
        if (modeSelect.value !== 'free' && scene.mode === Cesium.SceneMode.SCENE3D) {
            enterTracking();
        } else {
            enterFree();
        }
    });

    distance.addEventListener('input', updateSettings);
    pitch.addEventListener('input', updateSettings);
    updateSettings();

    viewer.homeButton.viewModel.command.beforeExecute.addEventListener(enterFree);
    scene.morphStart.addEventListener(() => {
        enterFree();
        trackingOptions.forEach(option => { option.disabled = true; });
    });
    scene.morphComplete.addEventListener(() => {
        const disabled = scene.mode !== Cesium.SceneMode.SCENE3D;
        trackingOptions.forEach(option => { option.disabled = disabled; });
    });

    const handler = viewer.screenSpaceEventHandler;
    const doubleClick = Cesium.ScreenSpaceEventType.LEFT_DOUBLE_CLICK;
    const defaultDoubleClick = handler.getInputAction(doubleClick);
    handler.setInputAction((event) => {
        if (!tracking) defaultDoubleClick?.(event);
    }, doubleClick);

    return updateCamera;
}
