// Prizmathic interface: Visualizer tab, Audio Visualizer Editor tab, Theme tab, and the audio controller.
// All data and actions come from the Python "bridge" object.
import QtQuick
import QtCore
import QtQuick.Controls
import QtQuick.Layouts
import QtQuick.Effects
import QtQuick.Shapes
import QtQuick.Dialogs
import Prismatic.Visuals

ApplicationWindow {
    id: window
    width: 1320
    height: 900
    minimumWidth: 1080
    minimumHeight: 760
    visible: true
    title: "Prizmathic · abs0lute zer0"

    // ---------- Window-wide state ----------
    // Working copy of the theme: edits preview live, the Save button writes it to disk
    property var theme: copyOf(bridge.theme)
    property bool themeHasUnsavedChanges: false
    property int currentTab: 0
    property bool sliderEditMode: false
    property bool routeEditMode: false
    property int selectedSlice: 0
    property string selectedLayer: "VISUALIZER"   // Studio: which layer the properties panel shows
    property int propertiesRevision: 0              // bump to refresh the properties panel (after a color pick)
    property bool exportDialogOpen: false           // the hidden full-size export stage exists while this is true

    // Code sidebar state
    property bool codeSidebarOpen: false
    property string editorSavedText: ""    // the text as it is on disk
    readonly property bool editorDirty: codeArea.text !== editorSavedText   // unsaved code changes
    property bool showSyntaxColors: false
    property var syntaxDraft: copyOf(bridge.syntaxColors)   // highlight colors being edited
    property bool syntaxHasUnsavedChanges: false

    color: theme.gradientBottom
    palette.window: theme.gradientBottom
    palette.base: "#2a1c22"
    palette.alternateBase: "#33232a"
    palette.text: theme.textPrimary
    palette.windowText: theme.textPrimary
    palette.button: "#3a2830"
    palette.buttonText: theme.textPrimary
    palette.highlight: theme.accent
    palette.highlightedText: theme.accentText
    palette.placeholderText: theme.textSecondary

    Component.onCompleted: bridge.restoreSession()

    // ---------- Small helpers ----------
    function copyOf(source) { return JSON.parse(JSON.stringify(source)) }

    function setThemeValue(key, value) {
        const updatedTheme = copyOf(theme)
        updatedTheme[key] = value
        theme = updatedTheme
        themeHasUnsavedChanges = true
    }

    function formatValue(value, isInteger) {
        if (value === undefined || value === null) return "–"
        return isInteger ? Math.round(value).toString() : Number(value).toFixed(2)
    }

    function formatTime(totalSeconds) {
        const wholeSeconds = Math.max(0, Math.floor(totalSeconds))
        const minutes = Math.floor(wholeSeconds / 60)
        const seconds = wholeSeconds % 60
        return minutes + ":" + (seconds < 10 ? "0" : "") + seconds
    }

    function frequencyLabel(frequency) {
        return frequency >= 1000 ? (frequency / 1000).toFixed(frequency >= 10000 ? 0 : 1) + " kHz"
                                 : Math.round(frequency) + " Hz"
    }

    function isValidColor(text) { return /^#([0-9a-fA-F]{6}|[0-9a-fA-F]{8})$/.test(text) }

    // ----- Code sidebar helpers -----
    function loadEditorText(newText) {
        codeArea.text = newText
        editorSavedText = newText
    }

    function openEditorFile(location) {
        const loadedText = bridge.loadEditorFile(location)
        if (!bridge.editorMessage.startsWith("Could not")) loadEditorText(loadedText)
    }

    function saveEditor(runAfterSaving) {
        if (bridge.editorPath === "") {
            // New file: ask where to save it first
            editorSaveAsDialog.runAfterSaving = runAfterSaving
            editorSaveAsDialog.open()
            return
        }
        const saved = runAfterSaving ? bridge.saveAndRunEditorFile(codeArea.text) : bridge.saveEditorFile(codeArea.text)
        if (saved) editorSavedText = codeArea.text
    }

    function setSyntaxColors(colors, markUnsaved) {
        syntaxDraft = colors
        syntaxHasUnsavedChanges = markUnsaved
        bridge.previewSyntaxColors(JSON.stringify(colors))
    }

    function setSyntaxValue(key, value) {
        const updatedColors = copyOf(syntaxDraft)
        updatedColors[key] = value
        setSyntaxColors(updatedColors, true)
    }

    function currentSlice() {
        const slices = bridge.slicesList
        if (slices.length === 0) return null
        return slices[Math.min(selectedSlice, slices.length - 1)]
    }

    // ---------- Background: warm gradient with two soft glows ----------
    Rectangle {
        id: background
        anchors.fill: parent
        gradient: Gradient {
            GradientStop { position: 0; color: window.theme.gradientTop }
            GradientStop { position: 0.48; color: window.theme.gradientMiddle }
            GradientStop { position: 1; color: window.theme.gradientBottom }
        }
        Rectangle {
            width: parent.width * 0.7
            height: width
            radius: width / 2
            x: -width * 0.35
            y: -height * 0.55
            color: window.theme.orbWarm
            opacity: 0.4
        }
        Rectangle {
            width: parent.width * 0.6
            height: width
            radius: width / 2
            x: parent.width - width * 0.7
            y: parent.height - height * 0.5
            color: window.theme.orbCool
            opacity: 0.35
        }
    }

    // ---------- Reusable pieces ----------
    // Frosted glass panel: blurs whatever background sits behind it
    component GlassPanel: Item {
        id: panel
        property real cornerRadius: 20

        ShaderEffectSource {
            id: sampledBackground
            anchors.fill: parent
            sourceItem: background
            sourceRect: {
                // Listed so the blur follows the panel when the window resizes or layouts move
                const followSizes = [panel.x, panel.y, panel.width, panel.height, window.width, window.height]
                const position = panel.mapToItem(background, 0, 0)
                return Qt.rect(position.x, position.y, panel.width, panel.height)
            }
            visible: false
            live: true
        }
        Rectangle {
            id: roundedMask
            anchors.fill: parent
            radius: panel.cornerRadius
            color: "white"
            layer.enabled: true
            visible: false
        }
        MultiEffect {
            anchors.fill: parent
            source: sampledBackground
            blurEnabled: true
            blurMax: 48
            blur: window.theme.blur
            autoPaddingEnabled: false
            maskEnabled: true
            maskSource: roundedMask
        }
        Rectangle {
            anchors.fill: parent
            radius: panel.cornerRadius
            color: window.theme.glassTint
            border.width: 1
            border.color: window.theme.glassBorder
        }
    }

    // Rounded button that matches the theme. "accent" fills it with the accent color.
    component GlassButton: Button {
        id: glassButton
        property bool accent: false
        property int fontSize: 13
        property string tip: ""          // shown when you hover
        ToolTip.visible: hovered && tip !== ""
        ToolTip.text: tip
        ToolTip.delay: 450
        implicitHeight: 34
        leftPadding: 14
        rightPadding: 14
        hoverEnabled: true
        contentItem: Label {
            text: glassButton.text
            font.pixelSize: glassButton.fontSize
            font.weight: Font.DemiBold
            color: (glassButton.accent || glassButton.checked) ? window.theme.accentText : window.theme.textPrimary
            horizontalAlignment: Text.AlignHCenter
            verticalAlignment: Text.AlignVCenter
            elide: Text.ElideRight
        }
        background: Rectangle {
            radius: 10
            opacity: glassButton.enabled ? 1 : 0.4
            color: (glassButton.accent || glassButton.checked) ? window.theme.accent
                   : glassButton.down ? "#40ffffff" : glassButton.hovered ? "#2effffff" : "#18ffffff"
            border.width: 1
            border.color: window.theme.glassBorder
        }
    }

    // Thin slider with an accent-colored fill
    component ThemedSlider: Slider {
        id: themedSlider
        property string tip: ""          // shown when you hover (hidden while dragging)
        hoverEnabled: true
        ToolTip.visible: hovered && tip !== "" && !pressed
        ToolTip.text: tip
        ToolTip.delay: 450
        background: Rectangle {
            x: themedSlider.leftPadding
            y: themedSlider.topPadding + themedSlider.availableHeight / 2 - height / 2
            width: themedSlider.availableWidth
            height: 4
            radius: 2
            color: "#44605058"
            opacity: themedSlider.enabled ? 1 : 0.4
            Rectangle {
                width: themedSlider.visualPosition * parent.width
                height: parent.height
                radius: 2
                color: window.theme.accent
            }
        }
        handle: Rectangle {
            x: themedSlider.leftPadding + themedSlider.visualPosition * (themedSlider.availableWidth - width)
            y: themedSlider.topPadding + themedSlider.availableHeight / 2 - height / 2
            width: 14
            height: 14
            radius: 7
            color: themedSlider.pressed ? window.theme.textPrimary : window.theme.accent
            border.color: window.theme.textPrimary
            visible: themedSlider.enabled
        }
    }

    // Text input that matches the theme
    component ThemedField: TextField {
        property string tip: ""          // shown when you hover
        hoverEnabled: true
        ToolTip.visible: hovered && tip !== "" && !activeFocus
        ToolTip.text: tip
        ToolTip.delay: 450
        color: window.theme.textPrimary
        selectByMouse: true
        font.pixelSize: 13
        background: Rectangle {
            radius: 8
            color: window.theme.fieldBackground
            border.width: 1
            border.color: parent.activeFocus ? window.theme.accent : window.theme.glassBorder
        }
    }

    // Dropdown whose list opens as wide as its longest entry, so names are never cut off
    component ThemedCombo: ComboBox {
        id: themedCombo
        property string tip: ""          // shown when you hover
        hoverEnabled: true
        ToolTip.visible: hovered && tip !== "" && !popup.visible
        ToolTip.text: tip
        ToolTip.delay: 450
        TextMetrics {
            id: entryMetrics
            font: themedCombo.font
        }
        // Width of the longest entry, measured again whenever the list changes
        property real widestEntryWidth: 0
        function measureEntries() {
            let widest = 0
            for (let entryIndex = 0; entryIndex < count; entryIndex++) {
                entryMetrics.text = textAt(entryIndex)
                widest = Math.max(widest, entryMetrics.advanceWidth)
            }
            widestEntryWidth = widest
        }
        onCountChanged: measureEntries()
        onModelChanged: measureEntries()
        Component.onCompleted: measureEntries()
        popup.onAboutToShow: measureEntries()   // labels can change without the count changing
        popup.width: Math.max(width, Math.min(window.width - 32, widestEntryWidth + 56))
        popup.leftMargin: 12      // keep the list inside the window
        popup.rightMargin: 12
    }

    component PanelTitle: Label {
        color: window.theme.textPrimary
        font.pixelSize: 15
        font.weight: Font.DemiBold
    }

    component SoftLabel: Label {
        color: window.theme.textSecondary
        font.pixelSize: 12
        wrapMode: Text.WordWrap
    }


    // Shown whenever the playing song isn't baked: without a bake, the music can't drive anything
    component UnbakedBanner: Rectangle {
        id: unbakedBanner
        readonly property string bakeStatus: bridge.activeSongStatus
        visible: bridge.songName !== "" && bakeStatus !== "Baked"
        implicitHeight: 44
        implicitWidth: bannerRow.implicitWidth + 24
        radius: 12
        color: "#e63a1f1a"
        border.color: "#ffb48a"
        RowLayout {
            id: bannerRow
            anchors.verticalCenter: parent.verticalCenter
            x: 12
            spacing: 10
            Label {
                color: "#ffe3d6"
                font.pixelSize: 13
                text: unbakedBanner.bakeStatus.startsWith("Baking")
                      ? "Baking \"" + bridge.songName + "\": " + unbakedBanner.bakeStatus.replace("Baking ", "") + " - the visuals will follow the music when it's done"
                      : unbakedBanner.bakeStatus.startsWith("Bake failed") || unbakedBanner.bakeStatus.startsWith("Bake unreadable")
                        ? unbakedBanner.bakeStatus
                        : "\"" + bridge.songName + "\" isn't baked yet, so the visuals are NOT following the music."
            }
            GlassButton {
                tip: "Analyse this song so the visuals follow it"
                visible: !unbakedBanner.bakeStatus.startsWith("Baking")
                text: "Bake now"
                accent: true
                fontSize: 12
                onClicked: bridge.bakeActiveSong()
            }
        }
    }



    // Small icon button for the Studio layer list
    component LayerIconButton: Rectangle {
        id: iconButton
        property alias text: iconLabel.text
        property string tip: ""
        signal activated()
        implicitWidth: 24
        implicitHeight: 24
        radius: 6
        color: iconMouse.containsMouse ? "#33ffffff" : "transparent"
        Label {
            id: iconLabel
            anchors.centerIn: parent
            color: window.theme.textPrimary
            font.pixelSize: 12
        }
        MouseArea {
            id: iconMouse
            anchors.fill: parent
            hoverEnabled: true
            onClicked: iconButton.activated()
        }
        ToolTip.visible: iconMouse.containsMouse && tip !== ""
        ToolTip.text: tip
    }

    // ================= Studio stage: the visualizer + every element, each with its GPU effects =================

    // One layer with its effect stack. Settings come from bridge.elementValues using the prefix
    // ("VISUALIZER_" or "RING_1_"). Effects that are at 0 cost nothing (their stage switches off).
    //   inner stage: blur, glow, and the mask (MultiEffect)
    //   outer stage: every distortion + color effect + the blend mode (one shader pass)
    component EffectLayer: Item {
        id: effectLayer
        property string prefix: ""
        property color glowColor: "white"
        property real renderScale: 1.0          // texture detail: below 1 for the preview, 1 for export
        property var maskElementData: null      // show this layer only inside that element's shape
        default property alias content: layerContent.data
        readonly property var values: bridge.elementValues
        function amount(suffix) {
            const value = values[prefix + suffix]
            return value === undefined ? 0 : value
        }
        readonly property real blurAmount: amount("BLUR")
        readonly property real glowAmount: amount("GLOW")
        readonly property real waveAmount: amount("WAVE")
        readonly property real rippleAmount: amount("RIPPLE")
        readonly property real chromaAmount: amount("CHROMA")
        readonly property real kaleidoscopeAmount: amount("KALEIDOSCOPE")
        readonly property real hueShiftAmount: amount("HUE_SHIFT")
        readonly property real pixelateAmount: amount("PIXELATE")
        readonly property int blendMode: Math.round(amount("BLEND"))
        readonly property bool needsShader: waveAmount > 0.001 || rippleAmount > 0.001 || chromaAmount > 0.001
                                            || kaleidoscopeAmount > 0.001 || hueShiftAmount > 0.001 || pixelateAmount > 0.001
                                            || blendMode !== 0
        readonly property bool needsMultiEffect: blurAmount > 0.001 || glowAmount > 0.001 || maskElementData !== null
        readonly property size textureSize: Qt.size(Math.max(1, width * renderScale), Math.max(1, height * renderScale))

        // Outer stage: distortions, color, and blend mode
        layer.enabled: needsShader
        layer.textureSize: textureSize
        layer.effect: ShaderEffect {
            fragmentShader: "shaders/layer_effects.frag.qsb"
            property real kaleidoscope: effectLayer.kaleidoscopeAmount
            property real pixelate: effectLayer.pixelateAmount
            property real wave: effectLayer.waveAmount
            property real ripple: effectLayer.rippleAmount
            property real chroma: effectLayer.chromaAmount
            property real hueShift: effectLayer.hueShiftAmount
            property real time: bridge.motionSeconds
            property size resolution: Qt.size(effectLayer.width, effectLayer.height)
            property real blendMode: effectLayer.blendMode
        }

        // The mask's shape, drawn invisibly so the MultiEffect can use it
        Loader {
            id: maskShapeLoader
            anchors.fill: parent
            active: effectLayer.maskElementData !== null
            visible: false
            layer.enabled: active
            sourceComponent: Component {
                ElementShape { element: effectLayer.maskElementData }
            }
        }

        // Inner stage: blur, glow, and mask
        Item {
            anchors.fill: parent
            layer.enabled: effectLayer.needsMultiEffect
            layer.textureSize: effectLayer.textureSize
            layer.effect: MultiEffect {
                blurEnabled: effectLayer.blurAmount > 0.001
                blur: effectLayer.blurAmount
                blurMax: 64
                shadowEnabled: effectLayer.glowAmount > 0.001
                shadowColor: effectLayer.glowColor
                shadowBlur: 1.0
                shadowOpacity: Math.min(1, effectLayer.glowAmount * 1.6)
                shadowScale: 1.0 + effectLayer.glowAmount * 0.05
                shadowHorizontalOffset: 0
                shadowVerticalOffset: 0
                maskEnabled: effectLayer.maskElementData !== null
                maskSource: maskShapeLoader
            }
            Item {
                id: layerContent
                anchors.fill: parent
            }
        }
    }

    // One Studio element drawn on the GPU, filling the canvas. Same math as the .py's standalone drawing code.
    component ElementShape: Item {
        id: elementShape
        required property var element
        anchors.fill: parent
        readonly property var values: bridge.elementValues
        function setting(suffix, fallback) {
            const value = values[element.id + "_" + suffix]
            return value === undefined ? fallback : value
        }
        function hsvColor(suffixEnd, fallbackHue) {
            return Qt.hsva(((setting("HUE" + suffixEnd, fallbackHue) / 360) % 1 + 1) % 1,
                           setting("SATURATION" + suffixEnd, 0.6), setting("BRIGHTNESS" + suffixEnd, 1), 1)
        }
        // A repeatable 0-1 number for a seed (same formula as the .py's studio_random)
        function seededRandom(seed) {
            const value = Math.sin(seed * 12.9898) * 43758.5453
            return value - Math.floor(value)
        }
        readonly property string shapeType: element.type
        readonly property real centerX: setting("X", 0.5) * width
        readonly property real centerY: setting("Y", 0.5) * height
        readonly property real size: setting("SIZE", 200)
        readonly property real thickness: setting("THICKNESS", 6)
        readonly property real motion: bridge.motionSeconds * setting("ANIMATION_SCALE", 1)
        readonly property real turnDegrees: setting("ROTATION", 0) + motion * setting("SPIN", 0) * 360
        readonly property color shapeColor: hsvColor("", 300)
        readonly property bool filled: setting("FILLED", 0) >= 0.5
        opacity: setting("OPACITY", 1)

        // Outline points for polygon, star, line, and wave line
        function outlinePoints() {
            const turn = turnDegrees * Math.PI / 180
            const points = []
            if (shapeType === "polygon" || shapeType === "star") {
                const isStar = shapeType === "star"
                const count = Math.max(3, Math.round(setting(isStar ? "POINTS" : "SIDES", isStar ? 5 : 6)))
                const corners = isStar ? count * 2 : count
                for (let corner = 0; corner <= corners; corner++) {
                    const radius = (isStar && corner % 2 === 1) ? size * setting("INNER", 0.45) : size
                    const angle = corner * 2 * Math.PI / corners - Math.PI / 2 + turn
                    points.push(Qt.point(centerX + Math.cos(angle) * radius, centerY + Math.sin(angle) * radius))
                }
            } else if (shapeType === "line") {
                points.push(Qt.point(centerX - Math.cos(turn) * size, centerY - Math.sin(turn) * size))
                points.push(Qt.point(centerX + Math.cos(turn) * size, centerY + Math.sin(turn) * size))
            } else if (shapeType === "wave_line") {
                const amplitude = setting("AMPLITUDE", 60)
                const waves = setting("FREQUENCY", 3)
                const phase = motion * setting("WAVE_SPEED", 1) * 2 * Math.PI
                for (let step = 0; step <= 120; step++) {
                    const position = step / 120
                    points.push(Qt.point(centerX - size + position * size * 2,
                                         centerY + Math.sin(position * waves * 2 * Math.PI + phase) * amplitude))
                }
            }
            return points
        }

        // Circle and ring
        Rectangle {
            visible: elementShape.shapeType === "circle" || elementShape.shapeType === "ring"
            x: elementShape.centerX - elementShape.size
            y: elementShape.centerY - elementShape.size
            width: elementShape.size * 2
            height: width
            radius: width / 2
            antialiasing: true
            color: elementShape.shapeType === "circle" ? elementShape.shapeColor : "transparent"
            border.width: elementShape.shapeType === "ring" ? elementShape.thickness : 0
            border.color: elementShape.shapeColor
        }

        // Polygon, star, line, wave line
        Shape {
            visible: ["polygon", "star", "line", "wave_line"].includes(elementShape.shapeType)
            anchors.fill: parent
            preferredRendererType: Shape.CurveRenderer
            ShapePath {
                strokeColor: elementShape.shapeColor
                strokeWidth: elementShape.thickness
                fillColor: elementShape.filled && elementShape.shapeType !== "line" && elementShape.shapeType !== "wave_line" ? elementShape.shapeColor : "transparent"
                joinStyle: ShapePath.RoundJoin
                capStyle: ShapePath.RoundCap
                PathPolyline { path: elementShape.visible && ["polygon", "star", "line", "wave_line"].includes(elementShape.shapeType) ? elementShape.outlinePoints() : [] }
            }
        }

        // Spectrum bars (follow the playing song's frequencies inside your wheel slices)
        Item {
            visible: elementShape.shapeType === "spectrum_bars"
            x: elementShape.centerX
            y: elementShape.centerY
            rotation: elementShape.setting("ROTATION", 0)
            Repeater {
                model: elementShape.shapeType === "spectrum_bars" ? Math.max(1, Math.round(elementShape.setting("BAR_COUNT", 32))) : 0
                delegate: Rectangle {
                    required property int index
                    readonly property int barCount: Math.max(1, Math.round(elementShape.setting("BAR_COUNT", 32)))
                    readonly property var spectrum: bridge.studioSpectrum
                    readonly property real level: spectrum.length > 0
                        ? spectrum[Math.floor(index / barCount * spectrum.length)]
                        : 0.3 + 0.25 * Math.sin(elementShape.motion * 2 + index * 0.5)
                    readonly property real slotWidth: elementShape.size * 2 / barCount
                    x: -elementShape.size + index * slotWidth + slotWidth * 0.15
                    width: slotWidth * 0.7
                    height: Math.max(2, level * elementShape.setting("BAR_HEIGHT", 240))
                    y: -height
                    color: elementShape.shapeColor
                }
            }
        }

        // Text
        Text {
            visible: elementShape.shapeType === "text"
            text: elementShape.element.text || ""
            font.family: elementShape.element.font || "Sans Serif"
            font.pixelSize: Math.max(1, elementShape.size)
            font.letterSpacing: elementShape.setting("LETTER_SPACING", 0)
            color: elementShape.shapeColor
            x: elementShape.centerX - width / 2
            y: elementShape.centerY - height / 2
            rotation: elementShape.turnDegrees
        }

        // Image (logo, cover art)
        Image {
            visible: elementShape.shapeType === "image" && source != ""
            source: elementShape.shapeType === "image" && elementShape.element.source ? "file://" + elementShape.element.source : ""
            width: elementShape.size
            height: implicitWidth > 0 ? width * implicitHeight / implicitWidth : 0
            fillMode: Image.PreserveAspectFit
            smooth: true
            mipmap: true
            x: elementShape.centerX - width / 2
            y: elementShape.centerY - height / 2
            rotation: elementShape.turnDegrees
        }

        // Gradient
        Rectangle {
            visible: elementShape.shapeType === "gradient"
            width: elementShape.size
            height: elementShape.setting("HEIGHT", 1080)
            x: elementShape.centerX - width / 2
            y: elementShape.centerY - height / 2
            rotation: elementShape.setting("ROTATION", 0)
            gradient: Gradient {
                orientation: Gradient.Horizontal
                GradientStop { position: 0; color: elementShape.shapeColor }
                GradientStop { position: 1; color: elementShape.hsvColor("_2", 200) }
            }
        }

        // Particles: each one's path is worked out from time alone, so export and live always match
        Repeater {
            model: elementShape.shapeType === "particles" ? Math.max(1, Math.round(elementShape.setting("COUNT", 120))) : 0
            delegate: Rectangle {
                required property int index
                readonly property int count: Math.max(1, Math.round(elementShape.setting("COUNT", 120)))
                readonly property real lifetime: Math.max(0.05, elementShape.setting("LIFETIME", 2))
                readonly property real cyclePosition: elementShape.motion / lifetime + index / count
                readonly property real cycle: Math.floor(cyclePosition)
                readonly property real age: (cyclePosition - cycle) * lifetime
                readonly property real seed: index * 7 + cycle * 131
                readonly property real angle: elementShape.setting("ROTATION", 0) * Math.PI / 180 - Math.PI / 2
                                              + (elementShape.seededRandom(seed) - 0.5) * elementShape.setting("SPREAD", 0.4) * Math.PI
                readonly property real speed: elementShape.setting("SPEED", 300) * (0.6 + 0.6 * elementShape.seededRandom(seed + 3))
                readonly property real lifeLeft: 1 - age / lifetime
                readonly property real particleSize: Math.max(1, elementShape.setting("PARTICLE_SIZE", 6) * lifeLeft)
                width: particleSize * 2
                height: width
                radius: width / 2
                x: elementShape.centerX + Math.cos(angle) * speed * age - particleSize
                y: elementShape.centerY + Math.sin(angle) * speed * age + 0.5 * elementShape.setting("GRAVITY", 200) * age * age - particleSize
                color: elementShape.shapeColor
                opacity: lifeLeft
            }
        }
    }

    // The canvas (1920x1080, 1080x1920, or 1080x1080): layers behind the visualizer, the visualizer,
    // layers in front, then the stage effects (shake, zoom punch, flash) over everything.
    // Scaled to fit wherever it's shown. Export renders it at full size.
    component StageComposite: Item {
        id: stageComposite
        property alias canvas: canvasItem
        property bool exportMode: false
        readonly property real fitScale: Math.min(width / bridge.canvasWidth, height / bridge.canvasHeight)
        readonly property var values: bridge.elementValues
        function stageAmount(suffix) {
            const value = values["STAGE_" + suffix]
            return value === undefined ? 0 : value
        }
        Item {
            id: canvasItem
            width: bridge.canvasWidth
            height: bridge.canvasHeight
            anchors.centerIn: parent
            scale: stageComposite.exportMode ? 1 : stageComposite.fitScale
            clip: true
            readonly property real renderScale: stageComposite.exportMode ? 1 : Math.min(1, Math.max(0.25, stageComposite.fitScale))

            // Everything that the stage effects move
            Item {
                id: stageContent
                anchors.fill: parent
                // Zoom punch and camera shake (the shake follows the motion clock, so export matches live)
                readonly property real shakeAmount: stageComposite.stageAmount("SHAKE")
                readonly property real shakeTime: bridge.motionSeconds
                transform: [
                    Scale {
                        origin.x: stageContent.width / 2
                        origin.y: stageContent.height / 2
                        xScale: 1 + stageComposite.stageAmount("ZOOM") * 0.15
                        yScale: xScale
                    },
                    Translate {
                        x: stageContent.shakeAmount * 40 * (Math.sin(stageContent.shakeTime * 71.3) * 0.6 + Math.sin(stageContent.shakeTime * 113.7) * 0.4)
                        y: stageContent.shakeAmount * 40 * (Math.sin(stageContent.shakeTime * 83.9 + 1.7) * 0.6 + Math.sin(stageContent.shakeTime * 127.1) * 0.4)
                    }
                ]

                // Layers marked "Behind the visualizer"
                Repeater {
                    model: bridge.studioElements
                    delegate: EffectLayer {
                        id: behindLayer
                        required property var modelData
                        anchors.fill: parent
                        prefix: modelData.id + "_"
                        visible: modelData.visible && (bridge.elementValues[modelData.id + "_BEHIND"] || 0) >= 0.5
                        renderScale: canvasItem.renderScale
                        glowColor: behindDrawing.shapeColor
                        maskElementData: modelData.mask ? (bridge.studioElements.find(element => element.id === modelData.mask) || null) : null
                        ElementShape {
                            id: behindDrawing
                            element: behindLayer.modelData
                        }
                    }
                }

                // The visualizer's own picture
                EffectLayer {
                    anchors.fill: parent
                    prefix: "VISUALIZER_"
                    glowColor: window.theme.accent
                    renderScale: canvasItem.renderScale
                    opacity: bridge.elementValues["VISUALIZER_OPACITY"] ?? 1
                    FrameView {
                        id: compositeFrameView
                        anchors.fill: parent
                        visible: bridge.shaderSource === ""
                        fillMode: bridge.canvasFit
                        Component.onCompleted: bridge.attachFrameView(compositeFrameView)
                    }
                    // GPU visualizers: the file's shader draws straight onto the canvas, at its exact size
                    Loader {
                        anchors.fill: parent
                        active: bridge.shaderSource !== ""
                        sourceComponent: Component {
                            ShaderEffect {
                                // Four values per vec4 uniform, in the order the shader's settings were listed
                                function packed(values, group) {
                                    return Qt.vector4d(values[group * 4] ?? 0, values[group * 4 + 1] ?? 0,
                                                       values[group * 4 + 2] ?? 0, values[group * 4 + 3] ?? 0)
                                }
                                readonly property var settingValues: bridge.shaderParameters
                                readonly property var spectrumValues: bridge.shaderSpectrum
                                fragmentShader: bridge.shaderSource
                                property real time: bridge.motionSeconds
                                property size resolution: Qt.size(width, height)
                                property vector4d p0: packed(settingValues, 0)
                                property vector4d p1: packed(settingValues, 1)
                                property vector4d p2: packed(settingValues, 2)
                                property vector4d p3: packed(settingValues, 3)
                                property vector4d p4: packed(settingValues, 4)
                                property vector4d p5: packed(settingValues, 5)
                                property vector4d p6: packed(settingValues, 6)
                                property vector4d p7: packed(settingValues, 7)
                                property vector4d s0: packed(spectrumValues, 0)
                                property vector4d s1: packed(spectrumValues, 1)
                                property vector4d s2: packed(spectrumValues, 2)
                                property vector4d s3: packed(spectrumValues, 3)
                                property vector4d s4: packed(spectrumValues, 4)
                                property vector4d s5: packed(spectrumValues, 5)
                                property vector4d s6: packed(spectrumValues, 6)
                                property vector4d s7: packed(spectrumValues, 7)
                            }
                        }
                    }
                }

                // Layers in front of the visualizer
                Repeater {
                    model: bridge.studioElements
                    delegate: EffectLayer {
                        id: frontLayer
                        required property var modelData
                        anchors.fill: parent
                        prefix: modelData.id + "_"
                        visible: modelData.visible && (bridge.elementValues[modelData.id + "_BEHIND"] || 0) < 0.5
                        renderScale: canvasItem.renderScale
                        glowColor: frontDrawing.shapeColor
                        maskElementData: modelData.mask ? (bridge.studioElements.find(element => element.id === modelData.mask) || null) : null
                        ElementShape {
                            id: frontDrawing
                            element: frontLayer.modelData
                        }
                    }
                }
            }

            // Flash: white over everything
            Rectangle {
                anchors.fill: parent
                color: "white"
                opacity: Math.min(1, stageComposite.stageAmount("FLASH"))
                visible: opacity > 0.001
            }
        }
    }


    // Looks (named snapshots) and the timeline that switches between them at moments of the song
    component LooksTimeline: GlassPanel {
        id: looksTimeline
        readonly property real songLength: Math.max(1, bridge.songDuration)
        property int selectedMarker: -1
        ColumnLayout {
            anchors.fill: parent
            anchors.margins: 12
            spacing: 8
            // Looks row: click a chip to load it, + saves the current sliders as a new look
            RowLayout {
                Layout.fillWidth: true
                spacing: 6
                PanelTitle { text: "Looks" }
                ThemedField {
                    tip: "Name for the look you're about to save (same name = update it)"
                    id: lookNameField
                    Layout.preferredWidth: 130
                    placeholderText: "Name (e.g. Drop)"
                    onAccepted: saveLookButton.clicked()
                }
                GlassButton {
                    id: saveLookButton
                    text: "+ Save look"
                    enabled: bridge.visualizerName !== ""
                    ToolTip.visible: hovered
                    ToolTip.text: "Saves every live slider (layers, effects, and the visualizer's own live settings) under this name. Same name = update it."
                    onClicked: { bridge.saveLook(lookNameField.text); lookNameField.text = "" }
                }
                ListView {
                    Layout.fillWidth: true
                    Layout.preferredHeight: 34
                    orientation: ListView.Horizontal
                    spacing: 6
                    clip: true
                    model: bridge.looksList
                    delegate: Rectangle {
                        required property var modelData
                        height: 32
                        width: lookChipText.implicitWidth + 44
                        radius: 16
                        color: "#1affffff"
                        border.color: window.theme.glassBorder
                        Label {
                            id: lookChipText
                            anchors.verticalCenter: parent.verticalCenter
                            x: 12
                            text: parent.modelData.name
                            color: window.theme.textPrimary
                            font.pixelSize: 13
                        }
                        MouseArea {
                            anchors.fill: parent
                            anchors.rightMargin: 24
                            ToolTip.visible: containsMouse
                            ToolTip.text: "Load this look onto the sliders"
                            hoverEnabled: true
                            onClicked: bridge.applyLook(parent.modelData.name)
                        }
                        ToolButton {
                            ToolTip.visible: hovered
                            ToolTip.text: "Delete this look (markers that use it go too)"
                            ToolTip.delay: 450
                            anchors.right: parent.right
                            anchors.verticalCenter: parent.verticalCenter
                            width: 26
                            height: 26
                            text: "×"
                            onClicked: bridge.deleteLook(parent.modelData.name)
                        }
                    }
                }
            }
            // Timeline controls
            RowLayout {
                Layout.fillWidth: true
                spacing: 6
                PanelTitle { text: "Timeline" }
                Switch {
                    checked: bridge.timelineEnabled
                    onToggled: bridge.setTimelineEnabled(checked)
                    ToolTip.visible: hovered
                    ToolTip.text: "On: during playback and export, each marker switches to its look."
                }
                GlassButton {
                    text: "+ Marker here"
                    enabled: bridge.looksList.length > 0
                    ToolTip.visible: hovered
                    ToolTip.text: "Adds a marker at the playhead (snapped to the beat) using the last look."
                    onClicked: bridge.addMarker(bridge.songPosition, "")
                }
                GlassButton {
                    text: "Find drops"
                    enabled: bridge.activeSongStatus === "Baked"
                    ToolTip.visible: hovered
                    ToolTip.text: "Finds the drops in the song and puts a flash marker on each one (using your look named Drop, or saving one)."
                    onClicked: dropResult.text = "+" + bridge.addDropMarkers() + " drop markers"
                }
                SoftLabel { id: dropResult; text: "" }
                Item { Layout.fillWidth: true }
                // The selected marker: its look, transition, and length
                ThemedCombo {
                    tip: "Which look this marker switches to"
                    visible: looksTimeline.selectedMarker >= 0 && looksTimeline.selectedMarker < bridge.timelineMarkers.length
                    Layout.preferredWidth: 120
                    model: bridge.looksList.map(look => look.name)
                    currentIndex: visible ? model.indexOf(bridge.timelineMarkers[looksTimeline.selectedMarker].look) : -1
                    onActivated: (choiceIndex) => bridge.setMarkerLook(looksTimeline.selectedMarker, model[choiceIndex])
                }
                GlassButton {
                    visible: looksTimeline.selectedMarker >= 0 && looksTimeline.selectedMarker < bridge.timelineMarkers.length
                    text: visible ? bridge.timelineMarkers[looksTimeline.selectedMarker].transition : ""
                    ToolTip.visible: hovered
                    ToolTip.text: "Cut: switch instantly. Fade: glide into the look. Flash: white flash, then the look. Click to change."
                    onClicked: bridge.cycleMarkerTransition(looksTimeline.selectedMarker)
                }
                SpinBox {
                    ToolTip.visible: hovered
                    ToolTip.text: "How long the transition into this look takes"
                    ToolTip.delay: 450
                    visible: looksTimeline.selectedMarker >= 0 && looksTimeline.selectedMarker < bridge.timelineMarkers.length
                    from: 5
                    to: 800
                    stepSize: 5
                    value: visible ? Math.round(bridge.timelineMarkers[looksTimeline.selectedMarker].length * 100) : 50
                    textFromValue: (value) => (value / 100).toFixed(2) + " s"
                    valueFromText: (text) => Math.round(parseFloat(text) * 100)
                    onValueModified: bridge.setMarkerLength(looksTimeline.selectedMarker, value / 100)
                }
                ToolButton {
                    ToolTip.visible: hovered
                    ToolTip.text: "Delete this marker"
                    ToolTip.delay: 450
                    visible: looksTimeline.selectedMarker >= 0 && looksTimeline.selectedMarker < bridge.timelineMarkers.length
                    text: "×"
                    onClicked: { bridge.removeMarker(looksTimeline.selectedMarker); looksTimeline.selectedMarker = -1 }
                }
            }
            // The track: the song from start to end, markers on it, the playhead
            Rectangle {
                id: timelineTrack
                Layout.fillWidth: true
                Layout.fillHeight: true
                radius: 8
                color: "#14ffffff"
                border.color: window.theme.glassBorder
                // Click empty track to move the playhead there
                MouseArea {
                    hoverEnabled: true
                    ToolTip.visible: containsMouse
                    ToolTip.text: "Click to move the playhead here"
                    ToolTip.delay: 450
                    anchors.fill: parent
                    onClicked: (mouse) => bridge.seek(mouse.x / width * looksTimeline.songLength)
                }
                // Marker sections shaded in turn so you can see where each look plays
                Repeater {
                    model: bridge.timelineMarkers
                    delegate: Rectangle {
                        required property var modelData
                        required property int index
                        readonly property real nextTime: index + 1 < bridge.timelineMarkers.length ? bridge.timelineMarkers[index + 1].time : looksTimeline.songLength
                        x: modelData.time / looksTimeline.songLength * timelineTrack.width
                        width: Math.max(2, (nextTime - modelData.time) / looksTimeline.songLength * timelineTrack.width)
                        height: timelineTrack.height
                        radius: 8
                        color: window.theme.accent
                        opacity: bridge.timelineIndex === index ? 0.32 : 0.12
                    }
                }
                // Markers: click to select, drag to move
                Repeater {
                    model: bridge.timelineMarkers
                    delegate: Item {
                        id: markerItem
                        required property var modelData
                        required property int index
                        x: modelData.time / looksTimeline.songLength * timelineTrack.width - 8
                        width: 16
                        height: timelineTrack.height
                        Rectangle {
                            anchors.horizontalCenter: parent.horizontalCenter
                            width: 3
                            height: parent.height
                            color: looksTimeline.selectedMarker === markerItem.index ? window.theme.textPrimary : window.theme.accent
                        }
                        Label {
                            x: 10
                            y: 4
                            text: markerItem.modelData.look + (markerItem.modelData.transition === "flash" ? " ⚡" : markerItem.modelData.transition === "fade" ? " ◐" : "")
                            color: window.theme.textPrimary
                            font.pixelSize: 11
                        }
                        MouseArea {
                            hoverEnabled: true
                            ToolTip.visible: containsMouse
                            ToolTip.text: "Click to edit this marker, drag to move it (snaps to the beat)"
                            ToolTip.delay: 450
                            anchors.fill: parent
                            drag.target: markerItem
                            drag.axis: Drag.XAxis
                            drag.minimumX: -8
                            drag.maximumX: timelineTrack.width - 8
                            onPressed: looksTimeline.selectedMarker = markerItem.index
                            onReleased: if (drag.active || markerItem.x !== markerItem.modelData.time / looksTimeline.songLength * timelineTrack.width - 8)
                                            bridge.moveMarker(markerItem.index, (markerItem.x + 8) / timelineTrack.width * looksTimeline.songLength)
                        }
                    }
                }
                // Playhead
                Rectangle {
                    x: bridge.songPosition / looksTimeline.songLength * timelineTrack.width
                    width: 2
                    height: parent.height
                    color: "white"
                    opacity: 0.8
                }
                SoftLabel {
                    anchors.centerIn: parent
                    visible: bridge.timelineMarkers.length === 0
                    text: bridge.looksList.length === 0 ? "Save a look first, then add markers (or press Find drops)." : "No markers yet. Move the playhead and press + Marker here."
                }
            }
        }
    }


    // Hover help for Studio settings, by setting name
    readonly property var settingHelp: ({
        X: "Left / right position", Y: "Up / down position", SIZE: "How big it is", THICKNESS: "Line thickness",
        ROTATION: "Turn it", SPIN: "Keeps it spinning (negative spins the other way)", ANIMATION_SCALE: "Speeds up or slows down this layer's own motion",
        HUE: "Color", SATURATION: "How colorful (0 is gray)", BRIGHTNESS: "How bright",
        HUE_2: "End color of the fade", SATURATION_2: "How colorful the end color is", BRIGHTNESS_2: "How bright the end color is",
        OPACITY: "How see-through (0 is invisible)", SIDES: "Number of sides", POINTS: "Number of points", INNER: "How deep the star's points cut in",
        AMPLITUDE: "How tall the waves are", FREQUENCY: "How many waves fit across", WAVE_SPEED: "How fast the waves travel",
        BAR_COUNT: "How many bars", BAR_HEIGHT: "How tall the bars can get", LETTER_SPACING: "Space between letters", HEIGHT: "How tall it is",
        COUNT: "How many particles", SPEED: "How fast particles shoot out", SPREAD: "How wide the fountain fans out",
        GRAVITY: "Pulls particles down (negative floats them up)", PARTICLE_SIZE: "Size of each particle", LIFETIME: "How long each particle lives",
        BLUR: "Soft blur", GLOW: "Glow around it", WAVE: "Wavy distortion", RIPPLE: "Ripples from the middle", CHROMA: "Splits the colors apart",
        KALEIDOSCOPE: "Mirrors it into a six-way kaleidoscope", HUE_SHIFT: "Cycles the colors", PIXELATE: "Chunky pixels",
        SHAKE: "Camera shake on the whole picture", ZOOM: "Zoom punch on the whole picture", FLASH: "White flash over everything"
    })

    // ---------- File browsers and the color picker ----------
    FileDialog {
        id: visualizerDialog
        title: "Choose a Python visualizer"
        nameFilters: ["Python visualizers (*.py)"]
        onAccepted: {
            bridge.openVisualizer(selectedFile.toString())
            window.currentTab = 0
        }
    }

    FileDialog {
        id: songDialog
        title: "Add songs"
        fileMode: FileDialog.OpenFiles
        nameFilters: ["Audio files (*.wav *.mp3 *.WAV *.MP3)"]
        onAccepted: {
            const chosenFiles = []
            for (let fileIndex = 0; fileIndex < selectedFiles.length; fileIndex++)
                chosenFiles.push(selectedFiles[fileIndex].toString())
            bridge.addSongs(chosenFiles)
        }
    }

    ColorDialog {
        id: colorPicker
        property string themeKey: ""       // set when picking a theme color
        property int sliceIndex: -1        // set when picking a slice color
        property string syntaxKey: ""      // set when picking a code highlight color
        options: ColorDialog.ShowAlphaChannel
        onAccepted: {
            const chosen = selectedColor.toString()
            if (themeKey !== "") window.setThemeValue(themeKey, chosen)
            else if (sliceIndex >= 0) bridge.setSliceColor(sliceIndex, chosen)
            else if (syntaxKey !== "") window.setSyntaxValue(syntaxKey, chosen)
            else if (elementId !== "") {
                // A color becomes the element's hue (degrees), saturation, and brightness settings
                bridge.setStudioValue(elementId + "_HUE", Math.max(0, selectedColor.hsvHue) * 360)
                bridge.setStudioValue(elementId + "_SATURATION", selectedColor.hsvSaturation)
                bridge.setStudioValue(elementId + "_BRIGHTNESS", selectedColor.hsvValue)
                bridge.commitStudio()
                window.propertiesRevision += 1
            }
        }
        function pickThemeColor(key) {
            themeKey = key
            sliceIndex = -1
            syntaxKey = ""
            elementId = ""
            selectedColor = window.theme[key]
            open()
        }
        function pickSliceColor(index, currentColor) {
            themeKey = ""
            sliceIndex = index
            syntaxKey = ""
            elementId = ""
            selectedColor = currentColor
            open()
        }
        property string elementId: ""     // set when picking a Studio element's color
        function pickElementColor(element, currentColor) {
            themeKey = ""
            sliceIndex = -1
            syntaxKey = ""
            elementId = element
            selectedColor = currentColor
            open()
        }
        function pickSyntaxColor(key) {
            themeKey = ""
            sliceIndex = -1
            syntaxKey = key
            elementId = ""
            selectedColor = window.syntaxDraft[key]
            open()
        }
    }


    // ---------- MP4 export ----------
    // The full-size stage that export renders, kept just outside the window (only while exporting is possible)
    Loader {
        x: window.width + 200
        y: 0
        active: window.exportDialogOpen || bridge.exporting
        sourceComponent: Component {
            StageComposite {
                id: exportStageItem
                width: bridge.canvasWidth
                height: bridge.canvasHeight
                exportMode: true
                Component.onCompleted: bridge.attachExportStage(exportStageItem)
            }
        }
    }

    FileDialog {
        id: exportSaveDialog
        title: "Save the video as"
        fileMode: FileDialog.SaveFile
        defaultSuffix: "mp4"
        nameFilters: ["MP4 video (*.mp4)"]
        onAccepted: exportPathField.text = selectedFile.toString()
    }

    Popup {
        id: exportPopup
        modal: true
        anchors.centerIn: Overlay.overlay
        width: 480
        padding: 22
        closePolicy: bridge.exporting ? Popup.NoAutoClose : (Popup.CloseOnEscape | Popup.CloseOnPressOutside)
        onOpened: {
            window.exportDialogOpen = true
            if (exportPathField.text === "")
                exportPathField.text = StandardPaths.writableLocation(StandardPaths.MoviesLocation) + "/" + (bridge.visualizerName || "prismatic").replace(/ /g, "_") + ".mp4"
            exportLengthField.text = bridge.songDuration > 0 ? bridge.songDuration.toFixed(1) : "15"
        }
        onClosed: window.exportDialogOpen = false
        background: Rectangle {
            radius: 16
            color: "#f22a1c22"
            border.color: window.theme.glassBorder
        }
        ColumnLayout {
            anchors.fill: parent
            spacing: 12
            PanelTitle { text: "Export MP4" }
            SoftLabel {
                Layout.fillWidth: true
                text: bridge.songName !== ""
                      ? "Song: " + bridge.songName + (bridge.songBaked ? "" : "  (not baked: the music won't drive the visuals)") + ". The video has the original audio, without the EQ."
                      : "No song loaded: the video will be silent and nothing will follow music."
            }
            GridLayout {
                columns: 2
                columnSpacing: 12
                rowSpacing: 8
                Layout.fillWidth: true
                // The video is always the canvas's own size (set the shape in the Studio tab)
                SoftLabel { text: "Size" }
                SoftLabel {
                    Layout.fillWidth: true
                    text: bridge.canvasWidth + " × " + bridge.canvasHeight + " (" + bridge.canvasAspect + ", your Studio canvas)"
                }
                SoftLabel { text: "Frame rate" }
                ThemedCombo {
                    tip: "60 fps is smoother; 30 fps exports faster and smaller"
                    id: exportRateChoice
                    Layout.fillWidth: true
                    enabled: !bridge.exporting
                    model: ["60 fps", "30 fps"]
                }
                SoftLabel { text: "Length (seconds)" }
                ThemedField {
                    tip: "How many seconds to export, from the start of the song"
                    id: exportLengthField
                    Layout.fillWidth: true
                    enabled: !bridge.exporting
                    validator: DoubleValidator { bottom: 0.5; top: 7200 }
                }
                SoftLabel { text: "Save to" }
                RowLayout {
                    Layout.fillWidth: true
                    ThemedField {
                        tip: "Where the video gets saved"
                        id: exportPathField
                        Layout.fillWidth: true
                        enabled: !bridge.exporting
                        font.pixelSize: 11
                    }
                    GlassButton {
                        tip: "Pick where to save the video"
                        text: "Choose…"
                        enabled: !bridge.exporting
                        onClicked: exportSaveDialog.open()
                    }
                }
            }
            ProgressBar {
                Layout.fillWidth: true
                visible: bridge.exporting || bridge.exportProgress > 0
                value: bridge.exportProgress
            }
            SoftLabel {
                Layout.fillWidth: true
                text: bridge.exportMessage
                visible: text !== ""
            }
            RowLayout {
                Layout.fillWidth: true
                Item { Layout.fillWidth: true }
                GlassButton {
                    tip: bridge.exporting ? "Stop the export (the unfinished video is thrown away)" : "Close this window"
                    text: bridge.exporting ? "Cancel export" : "Close"
                    onClicked: bridge.exporting ? bridge.cancelExport() : exportPopup.close()
                }
                GlassButton {
                    tip: "Start rendering. Keep your computer awake until it says Saved"
                    text: "Export"
                    accent: true
                    enabled: !bridge.exporting && exportPathField.text !== "" && bridge.visualizerName !== ""
                    onClicked: {
                        bridge.startExport(exportPathField.text, bridge.canvasWidth, bridge.canvasHeight,
                                           exportRateChoice.currentIndex === 0 ? 60 : 30, Number(exportLengthField.text))
                    }
                }
            }
        }
    }

    // Picture for a Studio image element
    FileDialog {
        id: imageChooser
        title: "Choose an image"
        nameFilters: ["Images (*.png *.jpg *.jpeg *.webp *.svg *.gif)"]
        onAccepted: bridge.setElementSource(window.selectedLayer, selectedFile.toString())
    }

    // Code sidebar file browsers
    FileDialog {
        id: editorOpenDialog
        title: "Open a Python file"
        nameFilters: ["Python files (*.py)"]
        onAccepted: window.openEditorFile(selectedFile.toString())
    }

    FileDialog {
        id: editorSaveAsDialog
        property bool runAfterSaving: false
        title: "Save visualizer as"
        fileMode: FileDialog.SaveFile
        defaultSuffix: "py"
        nameFilters: ["Python files (*.py)"]
        onAccepted: {
            if (bridge.saveEditorFileAs(selectedFile.toString(), codeArea.text)) {
                window.editorSavedText = codeArea.text
                if (runAfterSaving) bridge.openVisualizer(bridge.editorPath)
            }
        }
    }

    // Ctrl+S saves the code while the sidebar is open
    // Studio undo / redo
    Shortcut {
        sequences: [StandardKey.Undo]
        enabled: window.currentTab === 1
        onActivated: bridge.undoStudio()
    }
    Shortcut {
        sequences: [StandardKey.Redo, "Ctrl+Shift+Z"]
        enabled: window.currentTab === 1
        onActivated: bridge.redoStudio()
    }
    Shortcut {
        sequences: [StandardKey.Save]
        enabled: window.codeSidebarOpen
        onActivated: window.saveEditor(false)
    }

    // When a new visualizer starts and the editor has no unsaved work, show its code
    Connections {
        target: bridge
        // Undo / redo and loading a look change values behind the sliders: refresh the properties panel
        function onStudioValuesReplaced() {
            if (window.selectedLayer !== "VISUALIZER" && window.selectedLayer !== "STAGE"
                    && !bridge.studioElements.some(element => element.id === window.selectedLayer))
                window.selectedLayer = "VISUALIZER"
            window.propertiesRevision += 1
        }
        function onEditorFileChanged() {
            if (!window.editorDirty) window.openEditorFile(bridge.editorPath)
        }
        function onVisualizerChanged() {
            if (!window.editorDirty && bridge.visualizerPath !== "" && bridge.visualizerPath !== bridge.editorPath)
                window.openEditorFile(bridge.visualizerPath)
        }
    }

    // ================= Page layout =================
    ColumnLayout {
        anchors.fill: parent
        anchors.margins: 22
        spacing: 14

        // ---------- Header: title, tabs ----------
        RowLayout {
            Layout.fillWidth: true
            spacing: 18
            ColumnLayout {
                spacing: 2
                Label {
                    text: "abs0lute zer0 / generative collection"
                    color: window.theme.textSecondary
                    font.pixelSize: 12
                }
                Label {
                    text: "Prizmathic"
                    color: window.theme.textPrimary
                    font.pixelSize: 30
                    font.weight: Font.DemiBold
                }
            }
            Item { Layout.fillWidth: true }
            Repeater {
                model: ["Visualizer", "Studio", "Audio Visualizer Editor", "Theme"]
                delegate: GlassButton {
                    tip: ({ "Visualizer": "Run visualizers and adjust their sliders", "Studio": "Add shapes, text, images, effects, looks, and the timeline", "Audio Visualizer Editor": "Songs, baking, the frequency wheel, and routing the music to settings", "Theme": "Recolor the app" })[modelData] || ""
                    required property string modelData
                    required property int index
                    text: modelData
                    checkable: true
                    checked: window.currentTab === index
                    onClicked: window.currentTab = index
                }
            }
            // Opens and closes the code sidebar
            GlassButton {
                tip: "Show or hide the code editor"
                Layout.leftMargin: 10
                text: window.codeSidebarOpen ? "Close code" : "</> Code"
                checkable: true
                checked: window.codeSidebarOpen
                onClicked: window.codeSidebarOpen = !window.codeSidebarOpen
            }
        }

        // ---------- Tabs on the left, code sidebar on the right ----------
        RowLayout {
            Layout.fillWidth: true
            Layout.fillHeight: true
            spacing: 14

            // ---------- The three tabs ----------
            StackLayout {
                Layout.fillWidth: true
                Layout.fillHeight: true
                currentIndex: window.currentTab

                // ===== Tab 1: Visualizer =====
                RowLayout {
                    spacing: 14

                    // Library list with the + button
                    GlassPanel {
                        Layout.preferredWidth: 240
                        Layout.fillHeight: true
                        ColumnLayout {
                            anchors.fill: parent
                            anchors.margins: 16
                            spacing: 10
                            RowLayout {
                                PanelTitle { text: "Visualizers" }
                                Item { Layout.fillWidth: true }
                                GlassButton {
                                    text: "+"
                                    fontSize: 18
                                    accent: true
                                    implicitWidth: 38
                                    ToolTip.visible: hovered
                                    ToolTip.text: "Open your own .py visualizer"
                                    onClicked: visualizerDialog.open()
                                }
                            }
                            ListView {
                                id: libraryList
                                Layout.fillWidth: true
                                Layout.fillHeight: true
                                clip: true
                                spacing: 6
                                model: bridge.library
                                delegate: Rectangle {
                                    id: libraryEntry
                                    required property var modelData
                                    width: libraryList.width
                                    height: 40
                                    radius: 10
                                    readonly property bool isActive: modelData.path === bridge.visualizerPath
                                    color: isActive ? window.theme.accent : entryMouse.containsMouse ? "#22ffffff" : "transparent"
                                    border.width: isActive ? 0 : 1
                                    border.color: "#22ffffff"
                                    Label {
                                        anchors.verticalCenter: parent.verticalCenter
                                        anchors.left: parent.left
                                        anchors.right: forgetButton.left
                                        anchors.leftMargin: 12
                                        text: libraryEntry.modelData.name + (libraryEntry.modelData.isLibrary ? "" : "   · yours")
                                        elide: Text.ElideRight
                                        color: libraryEntry.isActive ? window.theme.accentText : window.theme.textPrimary
                                        font.pixelSize: 13
                                    }
                                    MouseArea {
                                        ToolTip.visible: containsMouse
                                        ToolTip.text: "Run this visualizer"
                                        ToolTip.delay: 450
                                        id: entryMouse
                                        anchors.fill: parent
                                        hoverEnabled: true
                                        onClicked: bridge.openVisualizer(libraryEntry.modelData.path)
                                    }
                                    // Your own files can be removed from the list (the file stays on disk)
                                    ToolButton {
                                        ToolTip.visible: hovered
                                        ToolTip.text: "Remove from your list (the file isn't deleted)"
                                        ToolTip.delay: 450
                                        id: forgetButton
                                        anchors.right: parent.right
                                        anchors.verticalCenter: parent.verticalCenter
                                        visible: !libraryEntry.modelData.isLibrary
                                        width: visible ? 30 : 0
                                        text: "×"
                                        onClicked: bridge.forgetVisualizer(libraryEntry.modelData.path)
                                    }
                                }
                            }
                            SoftLabel {
                                Layout.fillWidth: true
                                text: "Click one to run it. · GPU ones run on the graphics card. + opens any pygame, matplotlib, turtle, Pillow, or GPU .py file and starts it right away."
                            }
                        }
                    }

                    ColumnLayout {
                        Layout.fillWidth: true
                        Layout.fillHeight: true
                        spacing: 14

                        // The stage where the visualizer's frames appear
                        GlassPanel {
                            Layout.fillWidth: true
                            Layout.fillHeight: true
                            Layout.minimumHeight: 260
                            Rectangle {
                                anchors.fill: parent
                                anchors.margins: 12
                                radius: 14
                                color: window.theme.stageBackground
                                clip: true
                                StageComposite {
                                    anchors.fill: parent
                                }
                                UnbakedBanner {
                                    anchors.top: parent.top
                                    anchors.topMargin: 12
                                    anchors.horizontalCenter: parent.horizontalCenter
                                    width: Math.min(implicitWidth, parent.width - 24)
                                }
                                Label {
                                    anchors.centerIn: parent
                                    visible: bridge.visualizerName === ""
                                    text: "The artwork begins here.\nPick a visualizer on the left, or press +."
                                    horizontalAlignment: Text.AlignHCenter
                                    color: window.theme.textSecondary
                                    font.pixelSize: 16
                                }
                                // Crash details, shown only when something went wrong
                                Rectangle {
                                    anchors.fill: parent
                                    anchors.margins: 16
                                    visible: bridge.errorText !== ""
                                    radius: 10
                                    color: "#e01a0f14"
                                    border.color: "#ff8a80"
                                    ScrollView {
                                        anchors.fill: parent
                                        anchors.margins: 12
                                        TextArea {
                                            readOnly: true
                                            wrapMode: Text.WrapAnywhere
                                            text: bridge.statusText + "\n\n" + bridge.errorText
                                            color: "#ffd9d4"
                                            font.family: "monospace"
                                            font.pixelSize: 12
                                            background: null
                                        }
                                    }
                                }
                            }
                        }

                        // Play / pause / slow / fast
                        GlassPanel {
                            Layout.fillWidth: true
                            Layout.preferredHeight: 58
                            RowLayout {
                                anchors.fill: parent
                                anchors.leftMargin: 14
                                anchors.rightMargin: 16
                                spacing: 8
                                GlassButton { tip: "Slow the motion down (the music keeps its speed)"; text: "Slower"; onClicked: bridge.slower() }
                                GlassButton {
                                    tip: "Pause or play the visualizer's motion"
                                    text: bridge.isPaused ? "Play" : "Pause"
                                    accent: true
                                    implicitWidth: 90
                                    onClicked: bridge.togglePause()
                                }
                                GlassButton { tip: "Speed the motion up (the music keeps its speed)"; text: "Faster"; onClicked: bridge.faster() }
                                GlassButton {
                                    text: Number(bridge.speedValue).toString() + "×"
                                    implicitWidth: 70
                                    ToolTip.visible: hovered
                                    ToolTip.text: "Motion speed. Click to go back to 1×. Music always plays at normal speed."
                                    onClicked: bridge.resetSpeed()
                                }
                                GlassButton { tip: "Start the visualizer over"; text: "Restart"; onClicked: bridge.restartVisualizer() }
                                GlassButton { tip: "Render a video of the visuals with the song"; text: "Export MP4"; onClicked: exportPopup.open() }
                                Label {
                                    Layout.fillWidth: true
                                    Layout.minimumWidth: 0
                                    horizontalAlignment: Text.AlignRight
                                    text: (bridge.visualizerName ? bridge.visualizerName + "  ·  " : "") + bridge.statusText
                                    color: bridge.errorText !== "" ? "#ffb4a8" : window.theme.textSecondary
                                    font.pixelSize: 12
                                    elide: Text.ElideRight
                                }
                            }
                        }

                        // Sliders, with edit mode for choosing what each one controls
                        GlassPanel {
                            Layout.fillWidth: true
                            Layout.preferredHeight: 236
                            ColumnLayout {
                                anchors.fill: parent
                                anchors.margins: 16
                                spacing: 10
                                RowLayout {
                                    PanelTitle { text: window.sliderEditMode ? "Edit sliders" : "Sliders" }
                                    SoftLabel {
                                        text: window.sliderEditMode
                                              ? "Choose what each slider controls. Only settings this file really uses are listed."
                                              : "live = changes instantly · restart = reloads the visualizer"
                                        Layout.leftMargin: 10
                                    }
                                    Item { Layout.fillWidth: true }
                                    GlassButton {
                                        tip: "Add another slider"
                                        text: "+ Slider"
                                        visible: window.sliderEditMode
                                        onClicked: bridge.addSlot()
                                    }
                                    GlassButton {
                                        tip: "Go back to this file's starting sliders"
                                        text: "Reset layout"
                                        visible: window.sliderEditMode
                                        onClicked: bridge.resetLayout()
                                    }
                                    GlassButton {
                                        tip: window.sliderEditMode ? "Finish editing the sliders" : "Choose what each slider controls, set ranges, add or remove sliders"
                                        text: window.sliderEditMode ? "Done" : "Edit"
                                        accent: window.sliderEditMode
                                        enabled: bridge.tunableOptions.length > 0
                                        onClicked: {
                                            window.sliderEditMode = !window.sliderEditMode
                                            if (!window.sliderEditMode) bridge.saveLayout()
                                        }
                                    }
                                }
                                ScrollView {
                                    Layout.fillWidth: true
                                    Layout.fillHeight: true
                                    clip: true
                                    contentWidth: availableWidth
                                    GridLayout {
                                        width: parent.width
                                        columns: 2
                                        columnSpacing: 28
                                        rowSpacing: 10
                                        Repeater {
                                            model: bridge.sliderSlots
                                            delegate: Item {
                                                id: slotDelegate
                                                required property var modelData
                                                required property int index
                                                Layout.fillWidth: true
                                                implicitHeight: window.sliderEditMode ? 82 : 48

                                                // Normal mode: name, live/restart badge, value, slider
                                                ColumnLayout {
                                                    anchors.fill: parent
                                                    visible: !window.sliderEditMode
                                                    spacing: 0
                                                    RowLayout {
                                                        Label {
                                                            text: slotDelegate.modelData.label
                                                            color: slotDelegate.modelData.tunable ? window.theme.textPrimary : window.theme.textSecondary
                                                            font.pixelSize: 13
                                                        }
                                                        Rectangle {
                                                            visible: slotDelegate.modelData.tunable !== ""
                                                            radius: 6
                                                            implicitWidth: badgeLabel.implicitWidth + 12
                                                            implicitHeight: 18
                                                            color: slotDelegate.modelData.isLive ? "#335fd38a" : "#33ffb86b"
                                                            Label {
                                                                id: badgeLabel
                                                                anchors.centerIn: parent
                                                                text: slotDelegate.modelData.isLive ? "live" : "restart"
                                                                color: window.theme.textPrimary
                                                                font.pixelSize: 10
                                                            }
                                                        }
                                                        Item { Layout.fillWidth: true }
                                                        Label {
                                                            // Shows the final value, including what the music adds
                                                            text: slotDelegate.modelData.tunable
                                                                  ? window.formatValue(bridge.liveValues[slotDelegate.modelData.tunable] ?? parameterSlider.value, slotDelegate.modelData.isInteger)
                                                                  : ""
                                                            color: window.theme.textPrimary
                                                            font.pixelSize: 13
                                                        }
                                                    }
                                                    ThemedSlider {
                                                        tip: slotDelegate.modelData.tunable ? slotDelegate.modelData.label + (slotDelegate.modelData.isLive ? ": changes instantly" : ": the visualizer restarts with the new value when you let go") : "Empty slider: press Edit to pick a setting"
                                                        id: parameterSlider
                                                        Layout.fillWidth: true
                                                        enabled: slotDelegate.modelData.tunable !== ""
                                                        from: slotDelegate.modelData.minimum
                                                        to: slotDelegate.modelData.maximum
                                                        value: slotDelegate.modelData.value
                                                        stepSize: slotDelegate.modelData.isInteger ? 1 : 0
                                                        onMoved: bridge.setSlotValue(slotDelegate.index, value)
                                                        onPressedChanged: if (!pressed) bridge.saveLayout()
                                                    }
                                                }

                                                // Edit mode: pick the setting, set the range, remove
                                                ColumnLayout {
                                                    anchors.fill: parent
                                                    visible: window.sliderEditMode
                                                    spacing: 6
                                                    RowLayout {
                                                        Label {
                                                            text: "Slider " + (slotDelegate.index + 1)
                                                            color: window.theme.textSecondary
                                                            font.pixelSize: 12
                                                        }
                                                        ThemedCombo {
                                                            tip: "The setting this slider controls (live = instant, restart = reloads the visualizer)"
                                                            id: tunablePicker
                                                            Layout.fillWidth: true
                                                            textRole: "label"
                                                            model: [{ name: "", label: "— Unassigned —" }].concat(
                                                                bridge.tunableOptions.map(option => ({
                                                                    name: option.name,
                                                                    label: option.label + (option.isLive ? "   · live" : "   · restart")
                                                                })))
                                                            currentIndex: Math.max(0, model.findIndex(option => option.name === slotDelegate.modelData.tunable))
                                                            onActivated: (choiceIndex) => bridge.setSlotTunable(slotDelegate.index, model[choiceIndex].name)
                                                        }
                                                        GlassButton {
                                                            tip: "Remove this slider"
                                                            text: "×"
                                                            implicitWidth: 34
                                                            onClicked: bridge.removeSlot(slotDelegate.index)
                                                        }
                                                    }
                                                    RowLayout {
                                                        enabled: slotDelegate.modelData.tunable !== ""
                                                        SoftLabel { text: "Min" }
                                                        ThemedField {
                                                            tip: "Lowest value this slider can reach"
                                                            id: minimumField
                                                            Layout.preferredWidth: 80
                                                            text: window.formatValue(slotDelegate.modelData.minimum, slotDelegate.modelData.isInteger)
                                                            validator: DoubleValidator {}
                                                            onEditingFinished: bridge.setSlotRange(slotDelegate.index, Number(text), Number(maximumField.text))
                                                        }
                                                        SoftLabel { text: "Max" }
                                                        ThemedField {
                                                            tip: "Highest value this slider can reach"
                                                            id: maximumField
                                                            Layout.preferredWidth: 80
                                                            text: window.formatValue(slotDelegate.modelData.maximum, slotDelegate.modelData.isInteger)
                                                            validator: DoubleValidator {}
                                                            onEditingFinished: bridge.setSlotRange(slotDelegate.index, Number(minimumField.text), Number(text))
                                                        }
                                                        Item { Layout.fillWidth: true }
                                                        GlassButton {
                                                            tip: "Put this slider back to its original range"
                                                            text: "Default"
                                                            onClicked: bridge.resetSlot(slotDelegate.index)
                                                        }
                                                    }
                                                }
                                            }
                                        }
                                    }
                                }
                            }
                        }
                    }
                }

                // ===== Tab 2: Studio (add shapes and effects with no code) =====
                RowLayout {
                    spacing: 14

                    // Layers: top of the list = drawn on top
                    GlassPanel {
                        Layout.preferredWidth: 260
                        Layout.fillHeight: true
                        ColumnLayout {
                            anchors.fill: parent
                            anchors.margins: 14
                            spacing: 8
                            RowLayout {
                                PanelTitle { text: "Layers" }
                                Item { Layout.fillWidth: true }
                                // Undo / redo every Studio change (also Ctrl+Z / Ctrl+Shift+Z)
                                GlassButton {
                                    text: "↶"
                                    implicitWidth: 34
                                    enabled: bridge.canUndo
                                    ToolTip.visible: hovered
                                    ToolTip.text: "Undo (Ctrl+Z)"
                                    onClicked: bridge.undoStudio()
                                }
                                GlassButton {
                                    text: "↷"
                                    implicitWidth: 34
                                    enabled: bridge.canRedo
                                    ToolTip.visible: hovered
                                    ToolTip.text: "Redo (Ctrl+Shift+Z)"
                                    onClicked: bridge.redoStudio()
                                }
                                GlassButton {
                                    tip: "Add a shape, text, image, gradient, or particles"
                                    id: addElementButton
                                    text: "+ Add"
                                    accent: true
                                    enabled: bridge.visualizerName !== ""
                                    onClicked: addElementMenu.open()
                                    Menu {
                                        id: addElementMenu
                                        y: addElementButton.height + 4
                                        Repeater {
                                            model: bridge.elementTypes
                                            delegate: MenuItem {
                                                ToolTip.visible: hovered
                                                ToolTip.text: ({ circle: "A filled circle", ring: "An outlined circle", polygon: "A shape with 3 to 12 sides", star: "A star with 3 to 12 points", line: "A straight line", wave_line: "A wavy line that moves", spectrum_bars: "Bars that follow the song's frequencies", text: "Words in any font", image: "A picture: logo, cover art, or a PNG with see-through spots", gradient: "A two-color fade (covers the canvas)", particles: "A fountain of particles" })[modelData.type] || ""
                                                ToolTip.delay: 450
                                                required property var modelData
                                                text: modelData.label
                                                onTriggered: {
                                                    const newId = bridge.addElement(modelData.type)
                                                    if (newId !== "") window.selectedLayer = newId
                                                }
                                            }
                                        }
                                    }
                                }
                            }
                            ListView {
                                id: layerList
                                Layout.fillWidth: true
                                Layout.fillHeight: true
                                clip: true
                                spacing: 6
                                // Show the top layer first
                                model: bridge.studioElements.slice().reverse()
                                // The stage effects act on the whole picture, so they sit above every layer
                                header: Rectangle {
                                    width: layerList.width
                                    height: 50
                                    color: "transparent"
                                    Rectangle {
                                        anchors.fill: parent
                                        anchors.bottomMargin: 6
                                        radius: 10
                                        readonly property bool isSelected: window.selectedLayer === "STAGE"
                                        color: isSelected ? window.theme.accent : "#14ffffff"
                                        border.color: window.theme.glassBorder
                                        Label {
                                            anchors.verticalCenter: parent.verticalCenter
                                            x: 10
                                            text: "Stage  · shake, zoom, flash"
                                            color: parent.isSelected ? window.theme.accentText : window.theme.textPrimary
                                            font.pixelSize: 13
                                        }
                                        MouseArea {
                                            hoverEnabled: true
                                            ToolTip.visible: containsMouse
                                            ToolTip.text: "Select this layer to edit it"
                                            ToolTip.delay: 450
                                            anchors.fill: parent
                                            onClicked: window.selectedLayer = "STAGE"
                                        }
                                    }
                                }
                                delegate: Rectangle {
                                    id: layerEntry
                                    required property var modelData
                                    width: layerList.width
                                    height: 44
                                    radius: 10
                                    readonly property bool isSelected: window.selectedLayer === modelData.id
                                    color: isSelected ? window.theme.accent : "#14ffffff"
                                    MouseArea {
                                        hoverEnabled: true
                                        ToolTip.visible: containsMouse
                                        ToolTip.text: "Your visualizer's own picture: opacity, blend mode, and effects"
                                        ToolTip.delay: 450
                                        anchors.fill: parent
                                        onClicked: window.selectedLayer = layerEntry.modelData.id
                                    }
                                    RowLayout {
                                        anchors.fill: parent
                                        anchors.leftMargin: 10
                                        anchors.rightMargin: 4
                                        spacing: 2
                                        ColumnLayout {
                                            Layout.fillWidth: true
                                            spacing: 0
                                            Label {
                                                Layout.fillWidth: true
                                                text: layerEntry.modelData.name
                                                elide: Text.ElideRight
                                                color: layerEntry.isSelected ? window.theme.accentText : window.theme.textPrimary
                                                font.pixelSize: 13
                                                opacity: layerEntry.modelData.visible ? 1 : 0.45
                                            }
                                            Label {
                                                text: layerEntry.modelData.typeLabel + (layerEntry.modelData.visible ? "" : " · hidden")
                                                color: layerEntry.isSelected ? window.theme.accentText : window.theme.textSecondary
                                                font.pixelSize: 10
                                            }
                                        }
                                        LayerIconButton {
                                            text: layerEntry.modelData.visible ? "◉" : "○"
                                            tip: layerEntry.modelData.visible ? "Hide" : "Show"
                                            onActivated: bridge.setElementVisible(layerEntry.modelData.id, !layerEntry.modelData.visible)
                                        }
                                        LayerIconButton { text: "▲"; tip: "Move up (draw on top)"; onActivated: bridge.moveElement(layerEntry.modelData.id, 1) }
                                        LayerIconButton { text: "▼"; tip: "Move down"; onActivated: bridge.moveElement(layerEntry.modelData.id, -1) }
                                        LayerIconButton {
                                            text: "×"
                                            tip: "Delete"
                                            onActivated: {
                                                if (window.selectedLayer === layerEntry.modelData.id) window.selectedLayer = "VISUALIZER"
                                                bridge.removeElement(layerEntry.modelData.id)
                                            }
                                        }
                                    }
                                }
                                // The visualizer's own picture is always the bottom layer
                                footer: Rectangle {
                                    width: layerList.width
                                    height: 50
                                    color: "transparent"
                                    Rectangle {
                                        anchors.fill: parent
                                        anchors.topMargin: 6
                                        radius: 10
                                        readonly property bool isSelected: window.selectedLayer === "VISUALIZER"
                                        color: isSelected ? window.theme.accent : "#14ffffff"
                                        border.color: window.theme.glassBorder
                                        Label {
                                            anchors.verticalCenter: parent.verticalCenter
                                            x: 10
                                            text: (bridge.visualizerName || "No visualizer") + "  · your .py"
                                            color: parent.isSelected ? window.theme.accentText : window.theme.textPrimary
                                            font.pixelSize: 13
                                        }
                                        MouseArea {
                                            hoverEnabled: true
                                            ToolTip.visible: containsMouse
                                            ToolTip.text: "Whole-picture effects: camera shake, zoom punch, flash"
                                            ToolTip.delay: 450
                                            anchors.fill: parent
                                            onClicked: window.selectedLayer = "VISUALIZER"
                                        }
                                    }
                                }
                            }
                            SoftLabel {
                                Layout.fillWidth: true
                                text: "Everything you add is written into your .py as settings, so every slider can also follow the music (Audio Visualizer Editor → Routing)."
                            }
                        }
                    }

                    // The live stage, with the looks + timeline strip under it
                    ColumnLayout {
                        Layout.fillWidth: true
                        Layout.fillHeight: true
                        spacing: 12
                    GlassPanel {
                        Layout.fillWidth: true
                        Layout.fillHeight: true
                        Rectangle {
                            anchors.fill: parent
                            anchors.margins: 12
                            radius: 14
                            color: window.theme.stageBackground
                            clip: true
                            StageComposite {
                                id: studioStage
                                anchors.fill: parent
                            }
                            // Canvas shape (16:9, vertical 9:16, square 1:1) and how the visualizer fills it
                            RowLayout {
                                anchors.left: parent.left
                                anchors.bottom: parent.bottom
                                anchors.margins: 12
                                spacing: 6
                                ThemedCombo {
                                    tip: "Canvas shape: wide for YouTube, vertical for Shorts / Reels / TikTok, square for posts"
                                    model: ["16:9 wide", "9:16 vertical", "1:1 square"]
                                    currentIndex: Math.max(0, ["16:9", "9:16", "1:1"].indexOf(bridge.canvasAspect))
                                    enabled: bridge.visualizerName !== ""
                                    onActivated: (choiceIndex) => bridge.setCanvasAspect(["16:9", "9:16", "1:1"][choiceIndex])
                                }
                                GlassButton {
                                    text: bridge.canvasFit === "fill" ? "Visualizer: fill" : "Visualizer: fit"
                                    enabled: bridge.visualizerName !== ""
                                    ToolTip.visible: hovered
                                    ToolTip.text: "Fill covers the canvas (edges cropped). Fit shows the whole visualizer."
                                    onClicked: bridge.setCanvasFit(bridge.canvasFit === "fill" ? "fit" : "fill")
                                }
                            }
                            GlassButton {
                                tip: "Render a video of the canvas with the song"
                                anchors.right: parent.right
                                anchors.bottom: parent.bottom
                                anchors.margins: 12
                                text: "Export MP4"
                                accent: true
                                onClicked: exportPopup.open()
                            }
                            UnbakedBanner {
                                anchors.top: parent.top
                                anchors.topMargin: 12
                                anchors.horizontalCenter: parent.horizontalCenter
                                width: Math.min(implicitWidth, parent.width - 24)
                            }
                        }
                    }
                    LooksTimeline {
                        Layout.fillWidth: true
                        Layout.preferredHeight: 150
                    }
                    }

                    // Properties of the selected layer
                    GlassPanel {
                        Layout.fillWidth: false
                        Layout.preferredWidth: 360
                        Layout.maximumWidth: 360
                        Layout.fillHeight: true
                        ColumnLayout {
                            anchors.fill: parent
                            anchors.margins: 14
                            spacing: 8
                            readonly property var selectedElement: bridge.studioElements.find(element => element.id === window.selectedLayer) || null
                            RowLayout {
                                Layout.fillWidth: true
                                PanelTitle {
                                    visible: window.selectedLayer === "VISUALIZER" || window.selectedLayer === "STAGE"
                                    text: window.selectedLayer === "STAGE" ? "Stage effects" : "Visualizer layer"
                                }
                                ThemedField {
                                    tip: "Rename this layer"
                                    visible: window.selectedLayer !== "VISUALIZER" && window.selectedLayer !== "STAGE"
                                    Layout.fillWidth: true
                                    text: parent.parent.selectedElement ? parent.parent.selectedElement.name : ""
                                    onEditingFinished: bridge.renameElement(window.selectedLayer, text)
                                }
                                // Color picker for the element (sets its hue, saturation, and brightness)
                                Rectangle {
                                    visible: parent.parent.selectedElement !== null && parent.parent.selectedElement.type !== "image"
                                    width: 30
                                    height: 30
                                    radius: 8
                                    border.color: window.theme.glassBorder
                                    color: Qt.hsva((bridge.baseValueOf(window.selectedLayer + "_HUE") / 360) % 1,
                                                   bridge.baseValueOf(window.selectedLayer + "_SATURATION"),
                                                   bridge.baseValueOf(window.selectedLayer + "_BRIGHTNESS") + 0 * window.propertiesRevision, 1)
                                    MouseArea {
                                        hoverEnabled: true
                                        ToolTip.visible: containsMouse
                                        ToolTip.text: "Pick this layer's color"
                                        ToolTip.delay: 450
                                        anchors.fill: parent
                                        onClicked: colorPicker.pickElementColor(window.selectedLayer, parent.color)
                                    }
                                }
                            }
                            SoftLabel {
                                Layout.fillWidth: true
                                text: window.selectedLayer === "VISUALIZER"
                                      ? "Your visualizer's own picture. Set its blend mode to Add or Screen (or lower its opacity) to see layers placed behind it."
                                      : window.selectedLayer === "STAGE"
                                        ? "Effects on the whole finished picture. Route Kick hits to Zoom punch or Flash for impact."
                                        : "Drag a slider to change it live. It's saved into the .py when you let go."
                            }

                            // Text, font, image, and mask for the selected element
                            ColumnLayout {
                                Layout.fillWidth: true
                                spacing: 6
                                readonly property var selected: parent.selectedElement
                                visible: selected !== null
                                ThemedField {
                                    tip: "The words this text layer shows (press Enter)"
                                    visible: parent.selected !== null && parent.selected.type === "text"
                                    Layout.fillWidth: true
                                    placeholderText: "Text to show"
                                    text: parent.selected ? (parent.selected.text || "") : ""
                                    onEditingFinished: bridge.setElementText(window.selectedLayer, text)
                                }
                                ThemedCombo {
                                    tip: "Font for this text layer"
                                    visible: parent.selected !== null && parent.selected.type === "text"
                                    Layout.fillWidth: true
                                    model: Qt.fontFamilies()
                                    currentIndex: parent.selected ? Math.max(0, model.indexOf(parent.selected.font)) : 0
                                    onActivated: (choiceIndex) => bridge.setElementFont(window.selectedLayer, model[choiceIndex])
                                }
                                RowLayout {
                                    visible: parent.selected !== null && parent.selected.type === "image"
                                    Layout.fillWidth: true
                                    SoftLabel {
                                        Layout.fillWidth: true
                                        text: parent.parent.selected && parent.parent.selected.source ? parent.parent.selected.source.split("/").pop() : "No image chosen"
                                        elide: Text.ElideMiddle
                                        wrapMode: Text.NoWrap
                                    }
                                    GlassButton { tip: "Pick a PNG or JPG (PNGs with see-through spots work great)"; text: "Choose image…"; onClicked: imageChooser.open() }
                                }
                                RowLayout {
                                    Layout.fillWidth: true
                                    SoftLabel { text: "Mask" }
                                    ThemedCombo {
                                        id: maskChoice
                                        Layout.fillWidth: true
                                        readonly property var options: [{ id: "", name: "No mask" }].concat(
                                            bridge.studioElements.filter(element => parent.parent.selected && element.id !== parent.parent.selected.id))
                                        model: options.map(option => option.id === "" ? option.name : "Inside " + option.name)
                                        currentIndex: parent.parent.selected ? Math.max(0, options.findIndex(option => option.id === (parent.parent.selected.mask || ""))) : 0
                                        onActivated: (choiceIndex) => bridge.setElementMask(window.selectedLayer, options[choiceIndex].id)
                                        ToolTip.visible: hovered
                                        ToolTip.text: "Show this layer only inside another layer's shape (hide that layer if you only want it as a mask)."
                                    }
                                }
                            }
                            ScrollView {
                                Layout.fillWidth: true
                                Layout.fillHeight: true
                                clip: true
                                contentWidth: availableWidth
                                ColumnLayout {
                                    width: parent.width
                                    spacing: 4
                                    Repeater {
                                        // Rebuilt only when the selection changes (or after a color pick), never mid-drag
                                        model: window.propertiesRevision >= 0 ? bridge.settingsForLayer(window.selectedLayer) : []
                                        delegate: ColumnLayout {
                                            id: settingRow
                                            required property var modelData
                                            required property int index
                                            readonly property var allSettings: bridge.settingsForLayer(window.selectedLayer)
                                            readonly property bool startsGroup: index === 0 || allSettings[index - 1].group !== modelData.group
                                            Layout.fillWidth: true
                                            spacing: 0
                                            Label {
                                                visible: settingRow.startsGroup
                                                Layout.topMargin: settingRow.index === 0 ? 0 : 10
                                                text: ({ shape: "Shape", color: "Color", animation: "Animation", layer: "Layer", effect: "Effects", stage: "Whole picture" })[settingRow.modelData.group] || ""
                                                color: window.theme.textPrimary
                                                font.pixelSize: 13
                                                font.weight: Font.DemiBold
                                            }
                                            RowLayout {
                                                Layout.fillWidth: true
                                                Label {
                                                    text: settingRow.modelData.label
                                                    color: window.theme.textSecondary
                                                    font.pixelSize: 12
                                                }
                                                Item { Layout.fillWidth: true }
                                                Label {
                                                    // The live value, including what the music adds
                                                    visible: !settingRow.isBlend && !settingRow.isSwitch
                                                    text: window.formatValue(bridge.elementValues[settingRow.modelData.name] ?? settingSlider.value, settingRow.modelData.isInteger)
                                                    color: window.theme.textPrimary
                                                    font.pixelSize: 12
                                                }
                                            }
                                            readonly property bool isBlend: modelData.suffix === "BLEND"
                                            readonly property bool isSwitch: modelData.suffix === "BEHIND" || modelData.suffix === "FILLED"
                                            ThemedSlider {
                                                tip: (window.settingHelp[settingRow.modelData.suffix] || settingRow.modelData.label) + ". Route it to the music in the Audio Visualizer Editor"
                                                id: settingSlider
                                                visible: !settingRow.isBlend && !settingRow.isSwitch
                                                Layout.fillWidth: true
                                                from: settingRow.modelData.minimum
                                                to: settingRow.modelData.maximum
                                                stepSize: settingRow.modelData.isInteger ? 1 : 0
                                                value: bridge.baseValueOf(settingRow.modelData.name)
                                                onMoved: bridge.setStudioValue(settingRow.modelData.name, value)
                                                onPressedChanged: if (!pressed) bridge.commitStudio()
                                            }
                                            // Blend mode: how this layer mixes with the layers under it
                                            ThemedCombo {
                                                tip: "How this layer mixes with what's under it: Add and Screen brighten, Multiply darkens"
                                                visible: settingRow.isBlend
                                                Layout.fillWidth: true
                                                model: bridge.blendModes
                                                currentIndex: Math.round(bridge.baseValueOf(settingRow.modelData.name))
                                                onActivated: (choiceIndex) => {
                                                    bridge.setStudioValue(settingRow.modelData.name, choiceIndex)
                                                    bridge.commitStudio()
                                                }
                                            }
                                            // On/off settings
                                            Switch {
                                                ToolTip.visible: hovered
                                                ToolTip.text: settingRow.modelData.suffix === "BEHIND" ? "Put this layer behind the visualizer (set the visualizer's blend to Add or Screen to see it)" : "Fill the shape instead of just its outline"
                                                ToolTip.delay: 450
                                                visible: settingRow.isSwitch
                                                checked: bridge.baseValueOf(settingRow.modelData.name) >= 0.5
                                                onToggled: {
                                                    bridge.setStudioValue(settingRow.modelData.name, checked ? 1 : 0)
                                                    bridge.commitStudio()
                                                }
                                            }
                                        }
                                    }
                                }
                            }
                        }
                    }
                }

                // ===== Tab 3: Audio Visualizer Editor =====
                RowLayout {
                    spacing: 14

                    // Songs: + to add WAV/MP3, bake each one
                    GlassPanel {
                        Layout.preferredWidth: 280
                        Layout.fillHeight: true
                        ColumnLayout {
                            anchors.fill: parent
                            anchors.margins: 16
                            spacing: 10
                            RowLayout {
                                PanelTitle { text: "Songs" }
                                Item { Layout.fillWidth: true }
                                GlassButton {
                                    text: "+"
                                    fontSize: 18
                                    accent: true
                                    implicitWidth: 38
                                    ToolTip.visible: hovered
                                    ToolTip.text: "Add WAV or MP3 files"
                                    onClicked: songDialog.open()
                                }
                            }
                            ListView {
                                id: songListView
                                Layout.fillWidth: true
                                Layout.fillHeight: true
                                clip: true
                                spacing: 8
                                model: bridge.songList
                                delegate: Rectangle {
                                    id: songEntry
                                    required property var modelData
                                    width: songListView.width
                                    height: 64
                                    radius: 10
                                    color: modelData.isActive ? "#40ffffff" : songMouse.containsMouse ? "#22ffffff" : "#10ffffff"
                                    border.width: modelData.isActive ? 1 : 0
                                    border.color: window.theme.accent
                                    MouseArea {
                                        ToolTip.visible: containsMouse
                                        ToolTip.text: "Make this the song that plays"
                                        ToolTip.delay: 450
                                        id: songMouse
                                        anchors.fill: parent
                                        hoverEnabled: true
                                        onClicked: bridge.selectSong(songEntry.modelData.path)
                                    }
                                    ColumnLayout {
                                        anchors.left: parent.left
                                        anchors.right: songButtons.left
                                        anchors.verticalCenter: parent.verticalCenter
                                        anchors.leftMargin: 12
                                        anchors.rightMargin: 6
                                        spacing: 2
                                        Label {
                                            Layout.fillWidth: true
                                            text: songEntry.modelData.name
                                            elide: Text.ElideRight
                                            color: window.theme.textPrimary
                                            font.pixelSize: 13
                                            font.weight: songEntry.modelData.isActive ? Font.DemiBold : Font.Normal
                                        }
                                        Label {
                                            Layout.fillWidth: true
                                            text: songEntry.modelData.status
                                                  + (songEntry.modelData.stems === "Ready" ? "  ·  stems ready" : songEntry.modelData.stems ? "  ·  " + songEntry.modelData.stems : "")
                                                  + (songEntry.modelData.isActive ? "  ·  playing song" : "")
                                            elide: Text.ElideRight
                                            color: songEntry.modelData.status === "Baked" ? "#9fe6bf"
                                                   : songEntry.modelData.status.startsWith("Bake") ? "#ffb4a8" : window.theme.textSecondary
                                            font.pixelSize: 11
                                        }
                                    }
                                    RowLayout {
                                        id: songButtons
                                        anchors.right: parent.right
                                        anchors.rightMargin: 8
                                        anchors.verticalCenter: parent.verticalCenter
                                        spacing: 4
                                        GlassButton {
                                            tip: "Analyse the song so the visuals lock to it exactly"
                                            text: songEntry.modelData.status === "Baked" ? "Re-bake" : "Bake"
                                            accent: songEntry.modelData.status !== "Baked"
                                            enabled: !songEntry.modelData.status.startsWith("Baking")
                                            fontSize: 12
                                            onClicked: bridge.bakeSong(songEntry.modelData.path)
                                        }
                                        // Split into drums / bass / vocals / other so routes can follow one part of the mix
                                        GlassButton {
                                            readonly property string stemState: songEntry.modelData.stems
                                            readonly property bool working: stemState.startsWith("Splitting") || stemState.startsWith("Baking stems") || stemState.startsWith("Setting up")
                                            tip: stemState === "Ready" ? "Stems are split: pick Drums, Bass, Vocals, or Other stem as a route source"
                                                 : stemState.startsWith("Stem split failed") ? stemState + " (click to try again)"
                                                 : "Split this song into drums, bass, vocals, and other so routes can react to just one part. The first split downloads about 1 GB"
                                            text: working ? "Splitting…" : stemState === "Ready" ? "Stems ✓" : "Stems"
                                            enabled: !working && stemState !== "Ready"
                                            fontSize: 12
                                            onClicked: bridge.splitStems(songEntry.modelData.path)
                                        }
                                        ToolButton {
                                            ToolTip.visible: hovered
                                            ToolTip.text: "Remove this song from the list (the file isn't deleted)"
                                            ToolTip.delay: 450
                                            text: "×"
                                            onClicked: bridge.removeSong(songEntry.modelData.path)
                                        }
                                    }
                                }
                            }
                            SoftLabel {
                                Layout.fillWidth: true
                                text: "Baking analyses the song's frequencies once, so the visuals stay locked to the beat. Click a song to make it the one that plays."
                            }
                        }
                    }

                    // The frequency wheel
                    GlassPanel {
                        Layout.fillWidth: true
                        Layout.fillHeight: true
                        ColumnLayout {
                            anchors.fill: parent
                            anchors.margins: 16
                            spacing: 6
                            RowLayout {
                                PanelTitle { text: "Frequency wheel" }
                                Item { Layout.fillWidth: true }
                                // Sync offset: line the visuals up with what you hear on your speakers
                                SoftLabel { text: "Sync" }
                                ThemedSlider {
                                    id: syncSlider
                                    Layout.preferredWidth: 140
                                    from: -250
                                    to: 250
                                    stepSize: 5
                                    value: bridge.syncOffset
                                    onMoved: bridge.setSyncOffset(value)
                                    ToolTip.visible: hovered || pressed
                                    ToolTip.text: "If the visuals land late compared to the sound, slide right (+). If early, slide left (-). Double-click to reset."
                                    TapHandler { onDoubleTapped: { syncSlider.value = 0; bridge.setSyncOffset(0) } }
                                }
                                Label {
                                    text: (syncSlider.value > 0 ? "+" : "") + Math.round(syncSlider.value) + " ms"
                                    color: window.theme.textPrimary
                                    font.pixelSize: 12
                                    Layout.preferredWidth: 54
                                }
                            }
                            UnbakedBanner { Layout.fillWidth: true }
                            SoftLabel {
                                Layout.fillWidth: true
                                text: "Slices pick which frequencies the visualizer uses. Drag on an empty part of the ring to add a slice; drag a slice's edge to resize it; click a slice to select it."
                            }
                            Canvas {
                                id: frequencyWheel
                                Layout.fillWidth: true
                                Layout.fillHeight: true
                                property var slices: bridge.slicesList
                                property var spectrum: bridge.spectrumRing
                                property var levels: bridge.sliceLevels
                                property int selected: window.selectedSlice
                                property real previewLow: -1     // while drawing a new slice
                                property real previewHigh: -1
                                readonly property real gapDegrees: 16
                                readonly property real outerRadius: Math.max(40, Math.min(width, height) / 2 - 42)
                                readonly property real innerRadius: outerRadius * 0.64
                                onSlicesChanged: requestPaint()
                                onSpectrumChanged: requestPaint()
                                onLevelsChanged: requestPaint()
                                onSelectedChanged: requestPaint()
                                onWidthChanged: requestPaint()
                                onHeightChanged: requestPaint()

                                // Frequencies sit around the circle on a log scale: 20 Hz near the top, clockwise to 20 kHz
                                function frequencyToAngle(frequency) {
                                    const fraction = Math.log(Math.max(20, frequency) / 20) / Math.log(1000)
                                    return (-90 + gapDegrees / 2 + fraction * (360 - gapDegrees)) * Math.PI / 180
                                }
                                function angleToFrequency(angleRadians) {
                                    let degrees = angleRadians * 180 / Math.PI + 90 - gapDegrees / 2
                                    degrees = ((degrees % 360) + 360) % 360
                                    const fraction = Math.min(1, Math.max(0, degrees / (360 - gapDegrees)))
                                    return 20 * Math.pow(1000, fraction)
                                }
                                function angleGap(firstAngle, secondAngle) {
                                    let difference = firstAngle - secondAngle
                                    while (difference > Math.PI) difference -= 2 * Math.PI
                                    while (difference < -Math.PI) difference += 2 * Math.PI
                                    return Math.abs(difference)
                                }
                                function drawRingSegment(context, lowFrequency, highFrequency, fillColor) {
                                    const startAngle = frequencyToAngle(lowFrequency)
                                    const endAngle = frequencyToAngle(highFrequency)
                                    context.beginPath()
                                    context.arc(width / 2, height / 2, outerRadius, startAngle, endAngle, false)
                                    context.arc(width / 2, height / 2, innerRadius, endAngle, startAngle, true)
                                    context.closePath()
                                    context.fillStyle = fillColor
                                    context.fill()
                                }

                                onPaint: {
                                    const context = getContext("2d")
                                    context.reset()
                                    const centerX = width / 2
                                    const centerY = height / 2

                                    // Base ring
                                    drawRingSegment(context, 20, 20000, "rgba(255,255,255,0.07)")

                                    // Live spectrum bars outside the ring
                                    const binCount = spectrum.length
                                    context.lineWidth = 2
                                    for (let binIndex = 0; binIndex < binCount; binIndex++) {
                                        const binFrequency = 20 * Math.pow(1000, (binIndex + 0.5) / binCount)
                                        const angle = frequencyToAngle(binFrequency)
                                        const barLength = 4 + spectrum[binIndex] * 34
                                        context.strokeStyle = Qt.rgba(1, 0.93, 0.88, 0.25 + spectrum[binIndex] * 0.6)
                                        context.beginPath()
                                        context.moveTo(centerX + Math.cos(angle) * (outerRadius + 4), centerY + Math.sin(angle) * (outerRadius + 4))
                                        context.lineTo(centerX + Math.cos(angle) * (outerRadius + 4 + barLength), centerY + Math.sin(angle) * (outerRadius + 4 + barLength))
                                        context.stroke()
                                    }

                                    // Slices: brighter while their frequencies are loud
                                    for (let sliceIndex = 0; sliceIndex < slices.length; sliceIndex++) {
                                        const audioSlice = slices[sliceIndex]
                                        const level = levels[audioSlice.name] || 0
                                        const sliceColor = Qt.color(audioSlice.color)
                                        drawRingSegment(context, audioSlice.low, audioSlice.high,
                                                        Qt.rgba(sliceColor.r, sliceColor.g, sliceColor.b, 0.35 + level * 0.55))
                                        if (sliceIndex === selected) {
                                            context.lineWidth = 2
                                            context.strokeStyle = "white"
                                            context.stroke()
                                            // Drag handles at both edges
                                            for (const edgeFrequency of [audioSlice.low, audioSlice.high]) {
                                                const edgeAngle = frequencyToAngle(edgeFrequency)
                                                const handleRadius = (outerRadius + innerRadius) / 2
                                                context.beginPath()
                                                context.arc(centerX + Math.cos(edgeAngle) * handleRadius, centerY + Math.sin(edgeAngle) * handleRadius, 7, 0, 2 * Math.PI)
                                                context.fillStyle = "white"
                                                context.fill()
                                            }
                                        }
                                    }

                                    // Preview of a slice being drawn
                                    if (previewLow > 0 && previewHigh > 0)
                                        drawRingSegment(context, Math.min(previewLow, previewHigh), Math.max(previewLow, previewHigh), "rgba(255,255,255,0.35)")

                                    // Frequency labels just inside the ring
                                    context.fillStyle = window.theme.textSecondary
                                    context.font = "11px sans-serif"
                                    context.textAlign = "center"
                                    context.textBaseline = "middle"
                                    for (const labelFrequency of [20, 50, 100, 200, 500, 1000, 2000, 5000, 10000]) {
                                        const labelAngle = frequencyToAngle(labelFrequency)
                                        const labelRadius = innerRadius - 16
                                        context.fillText(window.frequencyLabel(labelFrequency),
                                                         centerX + Math.cos(labelAngle) * labelRadius, centerY + Math.sin(labelAngle) * labelRadius)
                                    }

                                    // Middle: the selected slice
                                    const chosenSlice = slices.length > 0 ? slices[Math.min(selected, slices.length - 1)] : null
                                    context.fillStyle = window.theme.textPrimary
                                    context.font = "bold 18px sans-serif"
                                    context.fillText(chosenSlice ? chosenSlice.name : "No slices", centerX, centerY - 12)
                                    if (chosenSlice) {
                                        context.font = "13px sans-serif"
                                        context.fillStyle = window.theme.textSecondary
                                        context.fillText(window.frequencyLabel(chosenSlice.low) + " – " + window.frequencyLabel(chosenSlice.high), centerX, centerY + 12)
                                    }
                                }

                                MouseArea {
                                    hoverEnabled: true
                                    ToolTip.visible: containsMouse
                                    ToolTip.text: "Drag on an empty part of the ring to draw a slice, drag a slice's white handles to resize it, click a slice to select it"
                                    ToolTip.delay: 450
                                    anchors.fill: parent
                                    property string dragMode: ""   // "low", "high", "new", or ""
                                    property int dragSliceIndex: -1
                                    property real newSliceStart: 0

                                    function pointerInfo(pointerX, pointerY) {
                                        const offsetX = pointerX - frequencyWheel.width / 2
                                        const offsetY = pointerY - frequencyWheel.height / 2
                                        const angle = Math.atan2(offsetY, offsetX)
                                        return {
                                            angle: angle,
                                            distance: Math.sqrt(offsetX * offsetX + offsetY * offsetY),
                                            frequency: frequencyWheel.angleToFrequency(angle)
                                        }
                                    }

                                    onPressed: (mouse) => {
                                        const pointer = pointerInfo(mouse.x, mouse.y)
                                        dragMode = ""
                                        if (pointer.distance < frequencyWheel.innerRadius - 24 || pointer.distance > frequencyWheel.outerRadius + 24) return
                                        const slices = frequencyWheel.slices
                                        // 1. Grab an edge (the selected slice wins ties)
                                        const searchOrder = [window.selectedSlice].concat(slices.map((unused, sliceIndex) => sliceIndex))
                                        for (const sliceIndex of searchOrder) {
                                            if (sliceIndex >= slices.length) continue
                                            for (const edge of ["low", "high"]) {
                                                if (frequencyWheel.angleGap(pointer.angle, frequencyWheel.frequencyToAngle(slices[sliceIndex][edge])) < 0.07) {
                                                    dragMode = edge
                                                    dragSliceIndex = sliceIndex
                                                    window.selectedSlice = sliceIndex
                                                    return
                                                }
                                            }
                                        }
                                        // 2. Click inside a slice selects it
                                        for (let sliceIndex = slices.length - 1; sliceIndex >= 0; sliceIndex--) {
                                            if (pointer.frequency >= slices[sliceIndex].low && pointer.frequency <= slices[sliceIndex].high) {
                                                window.selectedSlice = sliceIndex
                                                return
                                            }
                                        }
                                        // 3. Empty ring: start drawing a new slice
                                        dragMode = "new"
                                        newSliceStart = pointer.frequency
                                        frequencyWheel.previewLow = pointer.frequency
                                        frequencyWheel.previewHigh = pointer.frequency
                                        frequencyWheel.requestPaint()
                                    }

                                    onPositionChanged: (mouse) => {
                                        if (dragMode === "") return
                                        const pointer = pointerInfo(mouse.x, mouse.y)
                                        if (dragMode === "new") {
                                            frequencyWheel.previewHigh = pointer.frequency
                                            frequencyWheel.requestPaint()
                                            return
                                        }
                                        const draggedSlice = frequencyWheel.slices[dragSliceIndex]
                                        if (dragMode === "low")
                                            bridge.updateSliceRange(dragSliceIndex, Math.min(pointer.frequency, draggedSlice.high / 1.03), draggedSlice.high)
                                        else
                                            bridge.updateSliceRange(dragSliceIndex, draggedSlice.low, Math.max(pointer.frequency, draggedSlice.low * 1.03))
                                    }

                                    onReleased: {
                                        if (dragMode === "new") {
                                            const lowFrequency = Math.min(frequencyWheel.previewLow, frequencyWheel.previewHigh)
                                            const highFrequency = Math.max(frequencyWheel.previewLow, frequencyWheel.previewHigh)
                                            if (highFrequency / lowFrequency > 1.08)
                                                window.selectedSlice = bridge.addSlice(lowFrequency, highFrequency)
                                            frequencyWheel.previewLow = -1
                                            frequencyWheel.previewHigh = -1
                                            frequencyWheel.requestPaint()
                                        } else if (dragMode !== "") {
                                            bridge.commitSlices()
                                        }
                                        dragMode = ""
                                    }
                                }
                            }
                        }
                    }

                    // Right column: slice details, routing, live preview
                    ColumnLayout {
                        // Fixed width, otherwise its stretchy children make it swallow the wheel
                        Layout.fillWidth: false
                        Layout.preferredWidth: 420
                        Layout.maximumWidth: 420
                        Layout.fillHeight: true
                        spacing: 14

                        // Selected slice: name, Hz range, color
                        GlassPanel {
                            Layout.fillWidth: true
                            Layout.preferredHeight: 176
                            ColumnLayout {
                                anchors.fill: parent
                                anchors.margins: 16
                                spacing: 8
                                PanelTitle { text: "Slices" }
                                Flow {
                                    Layout.fillWidth: true
                                    spacing: 6
                                    Repeater {
                                        model: bridge.slicesList
                                        delegate: Rectangle {
                                            id: sliceChip
                                            required property var modelData
                                            required property int index
                                            width: chipLabel.implicitWidth + 30
                                            height: 26
                                            radius: 13
                                            color: index === window.selectedSlice ? "#40ffffff" : "#14ffffff"
                                            border.color: modelData.color
                                            Rectangle {
                                                // Level meter dot: grows with the slice's loudness
                                                x: 8
                                                anchors.verticalCenter: parent.verticalCenter
                                                width: 8 + (bridge.sliceLevels[sliceChip.modelData.name] || 0) * 4
                                                height: width
                                                radius: width / 2
                                                color: sliceChip.modelData.color
                                            }
                                            Label {
                                                id: chipLabel
                                                anchors.verticalCenter: parent.verticalCenter
                                                x: 22
                                                text: sliceChip.modelData.name
                                                color: window.theme.textPrimary
                                                font.pixelSize: 12
                                            }
                                            MouseArea {
                                                hoverEnabled: true
                                                ToolTip.visible: containsMouse
                                                ToolTip.text: "Select this slice"
                                                ToolTip.delay: 450
                                                anchors.fill: parent
                                                onClicked: window.selectedSlice = sliceChip.index
                                            }
                                        }
                                    }
                                }
                                RowLayout {
                                    visible: window.currentSlice() !== null
                                    spacing: 6
                                    Rectangle {
                                        width: 26
                                        height: 26
                                        radius: 6
                                        color: window.currentSlice() ? window.currentSlice().color : "transparent"
                                        border.color: window.theme.glassBorder
                                        MouseArea {
                                            hoverEnabled: true
                                            ToolTip.visible: containsMouse
                                            ToolTip.text: "Change this slice's color"
                                            ToolTip.delay: 450
                                            anchors.fill: parent
                                            onClicked: colorPicker.pickSliceColor(window.selectedSlice, window.currentSlice().color)
                                        }
                                    }
                                    ThemedField {
                                        tip: "Rename this slice"
                                        Layout.fillWidth: true
                                        text: window.currentSlice() ? window.currentSlice().name : ""
                                        onEditingFinished: bridge.renameSlice(window.selectedSlice, text)
                                    }
                                    ThemedField {
                                        tip: "Lowest frequency in this slice (Hz)"
                                        id: sliceLowField
                                        Layout.preferredWidth: 70
                                        text: window.currentSlice() ? Math.round(window.currentSlice().low) : ""
                                        validator: DoubleValidator { bottom: 20; top: 20000 }
                                        onEditingFinished: {
                                            bridge.updateSliceRange(window.selectedSlice, Number(text), Number(sliceHighField.text))
                                            bridge.commitSlices()
                                        }
                                    }
                                    SoftLabel { text: "–" }
                                    ThemedField {
                                        tip: "Highest frequency in this slice (Hz)"
                                        id: sliceHighField
                                        Layout.preferredWidth: 70
                                        text: window.currentSlice() ? Math.round(window.currentSlice().high) : ""
                                        validator: DoubleValidator { bottom: 20; top: 20000 }
                                        onEditingFinished: {
                                            bridge.updateSliceRange(window.selectedSlice, Number(sliceLowField.text), Number(text))
                                            bridge.commitSlices()
                                        }
                                    }
                                    SoftLabel { text: "Hz" }
                                    GlassButton {
                                        tip: "Delete this slice (routes that use it stop)"
                                        text: "Delete"
                                        onClicked: {
                                            bridge.removeSlice(window.selectedSlice)
                                            window.selectedSlice = Math.max(0, window.selectedSlice - 1)
                                        }
                                    }
                                }
                            }
                        }

                        // Routing: which slice drives which setting
                        GlassPanel {
                            Layout.fillWidth: true
                            Layout.fillHeight: true
                            ColumnLayout {
                                anchors.fill: parent
                                anchors.margins: 16
                                spacing: 8
                                RowLayout {
                                    PanelTitle { text: window.routeEditMode ? "Edit routing" : "Routing" }
                                    // Tempo found in the bake (powers the Beat / Every 2 beats / Bar sources)
                                    SoftLabel {
                                        visible: bridge.beatInfo.bpm !== undefined
                                        text: "♩ " + (bridge.beatInfo.bpm || 0).toFixed(1) + " BPM"
                                    }
                                    Item { Layout.fillWidth: true }
                                    GlassButton {
                                        tip: "Connect a slice or the beat to a setting"
                                        text: "+ Route"
                                        visible: window.routeEditMode
                                        enabled: bridge.routeTargets.length > 0 && bridge.slicesList.length > 0
                                        onClicked: bridge.addRoute()
                                    }
                                    GlassButton {
                                        tip: window.routeEditMode ? "Finish editing routes" : "Change what each route listens to and what it moves"
                                        text: window.routeEditMode ? "Done" : "Edit"
                                        accent: window.routeEditMode
                                        onClicked: window.routeEditMode = !window.routeEditMode
                                    }
                                }
                                SoftLabel {
                                    Layout.fillWidth: true
                                    visible: bridge.routesList.length === 0
                                    text: bridge.visualizerName === ""
                                          ? "Open a visualizer first. Its live settings become the things a slice can drive."
                                          : "No routes yet. Press Edit, then + Route, to let a slice push one of " + bridge.visualizerName + "'s live settings."
                                }
                                ListView {
                                    id: routeListView
                                    Layout.fillWidth: true
                                    Layout.fillHeight: true
                                    clip: true
                                    spacing: 8
                                    model: bridge.routesList
                                    delegate: Rectangle {
                                        id: routeEntry
                                        required property var modelData
                                        required property int index
                                        readonly property var routeSlice: bridge.routeSources.find(source => source.name === modelData.slice)
                                        readonly property string modeLabel: modelData.mode === "level" ? "level" : modelData.mode === "steps" ? "steps" : "hits"
                                        // "every 2nd" for hits, "4 steps" for steps
                                        readonly property string countLabel: modelData.mode === "steps" ? (modelData.steps || 4) + " steps"
                                                                            : (modelData.every || 1) > 1 ? "every " + (modelData.every === 2 ? "2nd" : modelData.every + "th") : ""
                                        readonly property var nextMode: ({ hits: "level", level: "steps", steps: "hits" })
                                        width: routeListView.width
                                        height: window.routeEditMode ? 82 : 40
                                        radius: 10
                                        color: "#12ffffff"
                                        ColumnLayout {
                                            anchors.fill: parent
                                            anchors.margins: 8
                                            spacing: 4
                                            RowLayout {
                                                spacing: 6
                                                // Meter: the signal driving this route right now (hits or level, after smoothing)
                                                Rectangle {
                                                    width: 40
                                                    height: 6
                                                    radius: 3
                                                    color: "#22ffffff"
                                                    Rectangle {
                                                        width: parent.width * Math.min(1, bridge.routeLevels[routeEntry.index] || 0)
                                                        height: parent.height
                                                        radius: 3
                                                        color: routeEntry.routeSlice ? routeEntry.routeSlice.color : window.theme.accent
                                                    }
                                                }
                                                Label {
                                                    visible: !window.routeEditMode
                                                    Layout.fillWidth: true
                                                    elide: Text.ElideRight
                                                    color: window.theme.textPrimary
                                                    font.pixelSize: 13
                                                    text: routeEntry.modelData.slice + " " + routeEntry.modeLabel + (routeEntry.countLabel ? " (" + routeEntry.countLabel + ")" : "")
                                                          + "  →  " + routeEntry.modelData.target.split("_").map(word => word.charAt(0) + word.slice(1).toLowerCase()).join(" ")
                                                          + "   ·  " + Math.round(routeEntry.modelData.amount * 100) + "%"
                                                }
                                                ThemedCombo {
                                                    tip: "What this route listens to: a wheel slice, or the beat grid (Beat, Every 2 beats, Bar)"
                                                    visible: window.routeEditMode
                                                    Layout.preferredWidth: 96
                                                    // Wheel slices, then the beat grid (Beat, Every 2 beats, Bar)
                                                    model: bridge.routeSources
                                                    textRole: "name"
                                                    currentIndex: bridge.routeSources.findIndex(source => source.name === routeEntry.modelData.slice)
                                                    onActivated: (choiceIndex) => bridge.setRouteSlice(routeEntry.index, bridge.routeSources[choiceIndex].name)
                                                }
                                                SoftLabel { visible: window.routeEditMode; text: "→" }
                                                ThemedCombo {
                                                    tip: "The setting this route moves"
                                                    visible: window.routeEditMode
                                                    Layout.fillWidth: true
                                                    model: bridge.routeTargets
                                                    textRole: "label"
                                                    currentIndex: bridge.routeTargets.findIndex(option => option.name === routeEntry.modelData.target)
                                                    onActivated: (choiceIndex) => bridge.setRouteTarget(routeEntry.index, bridge.routeTargets[choiceIndex].name)
                                                }
                                                ToolButton {
                                                    ToolTip.visible: hovered
                                                    ToolTip.text: "Remove this route"
                                                    ToolTip.delay: 450
                                                    visible: window.routeEditMode
                                                    text: "×"
                                                    onClicked: bridge.removeRoute(routeEntry.index)
                                                }
                                            }
                                            RowLayout {
                                                visible: window.routeEditMode
                                                spacing: 6
                                                // Hits = sudden rises (kicks, snares, hats); Level = how loud right now
                                                GlassButton {
                                                    visible: window.routeEditMode
                                                    implicitWidth: 66
                                                    fontSize: 12
                                                    text: routeEntry.modeLabel.charAt(0).toUpperCase() + routeEntry.modeLabel.slice(1)
                                                    ToolTip.visible: hovered
                                                    ToolTip.text: "Hits: reacts to sudden rises like kicks, snares and hats, and ignores held sounds like 808 tails.\nLevel: follows how loud the slice is.\nSteps: jumps to the next value on every hit (color swaps on the beat).\nClick to switch."
                                                    onClicked: bridge.setRouteMode(routeEntry.index, routeEntry.nextMode[routeEntry.modeLabel])
                                                }
                                                // Counting: every Nth hit (hits mode) or how many steps to cycle (steps mode)
                                                GlassButton {
                                                    visible: window.routeEditMode && routeEntry.modeLabel !== "level"
                                                    implicitWidth: 92
                                                    fontSize: 12
                                                    text: routeEntry.countLabel || "every hit"
                                                    ToolTip.visible: hovered
                                                    ToolTip.text: routeEntry.modeLabel === "steps" ? "How many values to cycle through. Click to change."
                                                                                                    : "React to every hit, every 2nd, or every 4th. Click to change."
                                                    onClicked: bridge.cycleRouteCount(routeEntry.index)
                                                }
                                                SoftLabel { text: "Amount" }
                                                ThemedSlider {
                                                    Layout.fillWidth: true
                                                    from: -1
                                                    to: 1
                                                    value: routeEntry.modelData.amount
                                                    onMoved: bridge.setRouteAmount(routeEntry.index, value)
                                                    ToolTip.visible: pressed
                                                    ToolTip.text: Math.round(value * 100) + "% (negative pushes the other way)"
                                                }
                                                SoftLabel { text: "Smooth" }
                                                ThemedSlider {
                                                    Layout.fillWidth: true
                                                    from: 0
                                                    to: 1
                                                    value: routeEntry.modelData.smoothing
                                                    onMoved: bridge.setRouteSmoothing(routeEntry.index, value)
                                                    ToolTip.visible: pressed
                                                    ToolTip.text: value < 0.2 ? "Snappy" : value < 0.6 ? "Smooth" : "Slow swell"
                                                }
                                            }
                                        }
                                    }
                                }
                            }
                        }

                        // Live preview of the visualizer while editing
                        GlassPanel {
                            Layout.fillWidth: true
                            Layout.preferredHeight: 200
                            Rectangle {
                                anchors.fill: parent
                                anchors.margins: 10
                                radius: 12
                                color: window.theme.stageBackground
                                clip: true
                                StageComposite {
                                    anchors.fill: parent
                                }
                                Label {
                                    anchors.centerIn: parent
                                    visible: bridge.visualizerName === ""
                                    text: "Preview appears here"
                                    color: window.theme.textSecondary
                                }
                            }
                        }
                    }
                }

                // ===== Tab 4: Theme editor =====
                GlassPanel {
                    ColumnLayout {
                        anchors.fill: parent
                        anchors.margins: 22
                        spacing: 14
                        RowLayout {
                            PanelTitle { text: "Interface theme" }
                            SoftLabel {
                                Layout.leftMargin: 12
                                text: window.themeHasUnsavedChanges ? "Unsaved changes: they preview live, Save keeps them." : "Click a swatch or type a hex color. Changes preview live."
                            }
                            Item { Layout.fillWidth: true }
                            GlassButton {
                                tip: "Reset every color to the original look"
                                text: "Defaults"
                                onClicked: {
                                    window.theme = window.copyOf(bridge.defaultTheme)
                                    window.themeHasUnsavedChanges = true
                                }
                            }
                            GlassButton {
                                tip: "Undo theme changes you haven't saved"
                                text: "Revert"
                                enabled: window.themeHasUnsavedChanges
                                onClicked: {
                                    window.theme = window.copyOf(bridge.theme)
                                    window.themeHasUnsavedChanges = false
                                }
                            }
                            GlassButton {
                                tip: "Keep this theme"
                                text: "Save"
                                accent: true
                                enabled: window.themeHasUnsavedChanges
                                onClicked: {
                                    bridge.saveTheme(JSON.stringify(window.theme))
                                    window.themeHasUnsavedChanges = false
                                }
                            }
                        }
                        GridLayout {
                            Layout.fillWidth: true
                            columns: 2
                            columnSpacing: 40
                            rowSpacing: 12
                            Repeater {
                                model: [
                                    { key: "gradientTop", label: "Background top" },
                                    { key: "gradientMiddle", label: "Background middle" },
                                    { key: "gradientBottom", label: "Background bottom" },
                                    { key: "orbWarm", label: "Warm glow" },
                                    { key: "orbCool", label: "Cool glow" },
                                    { key: "glassTint", label: "Glass tint" },
                                    { key: "glassBorder", label: "Glass edge" },
                                    { key: "textPrimary", label: "Main text" },
                                    { key: "textSecondary", label: "Soft text" },
                                    { key: "accent", label: "Accent" },
                                    { key: "accentText", label: "Text on accent" },
                                    { key: "fieldBackground", label: "Input fields" },
                                    { key: "stageBackground", label: "Stage backdrop" }
                                ]
                                delegate: RowLayout {
                                    id: themeRow
                                    required property var modelData
                                    Layout.fillWidth: true
                                    spacing: 12
                                    Rectangle {
                                        width: 34
                                        height: 34
                                        radius: 8
                                        color: window.theme[themeRow.modelData.key]
                                        border.color: window.theme.glassBorder
                                        MouseArea {
                                            hoverEnabled: true
                                            ToolTip.visible: containsMouse
                                            ToolTip.text: "Pick a color"
                                            ToolTip.delay: 450
                                            anchors.fill: parent
                                            onClicked: colorPicker.pickThemeColor(themeRow.modelData.key)
                                        }
                                    }
                                    Label {
                                        text: themeRow.modelData.label
                                        color: window.theme.textPrimary
                                        font.pixelSize: 13
                                        Layout.preferredWidth: 150
                                    }
                                    ThemedField {
                                        tip: "Type a hex color, like #ff2244"
                                        Layout.preferredWidth: 120
                                        text: window.theme[themeRow.modelData.key]
                                        onEditingFinished: {
                                            if (window.isValidColor(text)) window.setThemeValue(themeRow.modelData.key, text)
                                            else text = window.theme[themeRow.modelData.key]
                                        }
                                    }
                                    Item { Layout.fillWidth: true }
                                }
                            }
                        }
                        RowLayout {
                            spacing: 12
                            Label {
                                text: "Glass blur"
                                color: window.theme.textPrimary
                                font.pixelSize: 13
                                Layout.preferredWidth: 196
                            }
                            ThemedSlider {
                                tip: "How strongly the glass panels blur what's behind them"
                                Layout.preferredWidth: 300
                                from: 0
                                to: 1
                                value: window.theme.blur
                                onMoved: window.setThemeValue("blur", value)
                            }
                        }
                        Item { Layout.fillHeight: true }
                    }
                }
            }

            // ===== Code sidebar: hidden until the </> Code button opens it =====
            GlassPanel {
                id: codeSidebar
                Layout.fillHeight: true
                Layout.fillWidth: false
                Layout.preferredWidth: window.codeSidebarOpen ? Math.min(620, window.width * 0.42) : 0
                visible: Layout.preferredWidth > 1
                clip: true
                Behavior on Layout.preferredWidth {
                    NumberAnimation { duration: 220; easing.type: Easing.OutCubic }
                }

                // Qt doesn't draw text that was loaded while the sidebar had zero width,
                // so once the slide-open finishes, put the text back in to make it draw (cursor is kept)
                Timer {
                    id: editorRefreshTimer
                    interval: 260
                    onTriggered: {
                        const cursorPosition = codeArea.cursorPosition
                        const currentText = codeArea.text
                        codeArea.text = ""
                        codeArea.text = currentText
                        codeArea.cursorPosition = Math.min(cursorPosition, currentText.length)
                    }
                }
                Connections {
                    target: window
                    function onCodeSidebarOpenChanged() {
                        if (window.codeSidebarOpen) editorRefreshTimer.restart()
                    }
                }

                ColumnLayout {
                    anchors.fill: parent
                    anchors.margins: 14
                    spacing: 8

                    // File name (• = unsaved changes) and close button
                    RowLayout {
                        PanelTitle {
                            Layout.fillWidth: true
                            text: bridge.editorName + (window.editorDirty ? "  •" : "")
                            elide: Text.ElideMiddle
                        }
                        GlassButton {
                            tip: "Close the code editor"
                            text: "×"
                            implicitWidth: 34
                            onClicked: window.codeSidebarOpen = false
                        }
                    }

                    // File actions
                    RowLayout {
                        spacing: 6
                        GlassButton {
                            text: "+ Open"
                            ToolTip.visible: hovered
                            ToolTip.text: "Open any .py file"
                            onClicked: editorOpenDialog.open()
                        }
                        GlassButton {
                            text: "New"
                            ToolTip.visible: hovered
                            ToolTip.text: "Start a new pygame visualizer from a template"
                            onClicked: window.loadEditorText(bridge.newEditorFile())
                        }
                        GlassButton {
                            text: "New GPU"
                            tip: "Start a new GPU (shader) visualizer from a template: fastest, and sharp at any canvas size"
                            onClicked: window.loadEditorText(bridge.newGpuEditorFile())
                        }
                        GlassButton {
                            text: "Running file"
                            enabled: bridge.visualizerPath !== ""
                            ToolTip.visible: hovered
                            ToolTip.text: "Open the visualizer that's on stage"
                            onClicked: window.openEditorFile(bridge.visualizerPath)
                        }
                        Item { Layout.fillWidth: true }
                        GlassButton {
                            text: "↶"
                            enabled: codeArea.canUndo
                            ToolTip.visible: hovered
                            ToolTip.text: "Undo (Ctrl+Z)"
                            onClicked: codeArea.undo()
                        }
                        GlassButton {
                            text: "↷"
                            enabled: codeArea.canRedo
                            ToolTip.visible: hovered
                            ToolTip.text: "Redo (Ctrl+Shift+Z)"
                            onClicked: codeArea.redo()
                        }
                        GlassButton {
                            tip: "Edit the code highlight colors"
                            text: "Colors"
                            checkable: true
                            checked: window.showSyntaxColors
                            onClicked: window.showSyntaxColors = !window.showSyntaxColors
                        }
                        GlassButton {
                            tip: "Save the file (Ctrl+S)"
                            text: "Save"
                            onClicked: window.saveEditor(false)
                        }
                        GlassButton {
                            text: "Save & Run"
                            accent: true
                            ToolTip.visible: hovered
                            ToolTip.text: "Save, then run this file on the stage (Ctrl+S just saves)"
                            onClicked: window.saveEditor(true)
                        }
                    }

                    SoftLabel {
                        Layout.fillWidth: true
                        text: bridge.editorMessage || bridge.editorPath
                        elide: Text.ElideMiddle
                        wrapMode: Text.NoWrap
                    }

                    // Editable highlight colors
                    Rectangle {
                        Layout.fillWidth: true
                        Layout.preferredHeight: 230
                        visible: window.showSyntaxColors
                        radius: 10
                        color: "#14ffffff"
                        border.color: window.theme.glassBorder
                        ColumnLayout {
                            anchors.fill: parent
                            anchors.margins: 10
                            spacing: 6
                            RowLayout {
                                SoftLabel {
                                    Layout.fillWidth: true
                                    text: window.syntaxHasUnsavedChanges ? "Unsaved colors: they preview live, Save keeps them." : "Highlight colors"
                                }
                                GlassButton {
                                    tip: "Original highlight colors"
                                    text: "Defaults"
                                    onClicked: window.setSyntaxColors(window.copyOf(bridge.defaultSyntaxColors), true)
                                }
                                GlassButton {
                                    tip: "Undo highlight color changes you haven't saved"
                                    text: "Revert"
                                    enabled: window.syntaxHasUnsavedChanges
                                    onClicked: window.setSyntaxColors(window.copyOf(bridge.syntaxColors), false)
                                }
                                GlassButton {
                                    tip: "Keep these highlight colors"
                                    text: "Save"
                                    accent: true
                                    enabled: window.syntaxHasUnsavedChanges
                                    onClicked: {
                                        bridge.saveSyntaxColors(JSON.stringify(window.syntaxDraft))
                                        window.syntaxHasUnsavedChanges = false
                                    }
                                }
                            }
                            ScrollView {
                                Layout.fillWidth: true
                                Layout.fillHeight: true
                                clip: true
                                contentWidth: availableWidth
                                GridLayout {
                                    width: parent.width
                                    columns: 2
                                    columnSpacing: 14
                                    rowSpacing: 6
                                    Repeater {
                                        model: bridge.syntaxColorLabels
                                        delegate: RowLayout {
                                            id: syntaxRow
                                            required property var modelData
                                            Layout.fillWidth: true
                                            spacing: 6
                                            Rectangle {
                                                width: 22
                                                height: 22
                                                radius: 5
                                                color: window.syntaxDraft[syntaxRow.modelData.key]
                                                border.color: window.theme.glassBorder
                                                MouseArea {
                                                    hoverEnabled: true
                                                    ToolTip.visible: containsMouse
                                                    ToolTip.text: "Pick a color"
                                                    ToolTip.delay: 450
                                                    anchors.fill: parent
                                                    onClicked: colorPicker.pickSyntaxColor(syntaxRow.modelData.key)
                                                }
                                            }
                                            Label {
                                                Layout.fillWidth: true
                                                text: syntaxRow.modelData.label
                                                color: window.theme.textPrimary
                                                font.pixelSize: 12
                                                elide: Text.ElideRight
                                            }
                                            ThemedField {
                                                tip: "Type a hex color, like #ff2244"
                                                Layout.preferredWidth: 84
                                                font.pixelSize: 12
                                                text: window.syntaxDraft[syntaxRow.modelData.key]
                                                onEditingFinished: {
                                                    if (window.isValidColor(text)) window.setSyntaxValue(syntaxRow.modelData.key, text)
                                                    else text = window.syntaxDraft[syntaxRow.modelData.key]
                                                }
                                            }
                                        }
                                    }
                                }
                            }
                        }
                    }

                    // The editor: line numbers on the left, highlighted code on the right
                    Rectangle {
                        Layout.fillWidth: true
                        Layout.fillHeight: true
                        radius: 10
                        color: window.syntaxDraft.background
                        border.color: window.theme.glassBorder
                        clip: true

                        Label {
                            id: lineNumbers
                            x: 6
                            width: 40
                            // Scrolls together with the code
                            y: 6 + codeArea.topPadding - (editorScroll.contentItem ? editorScroll.contentItem.contentY : 0)
                            horizontalAlignment: Text.AlignRight
                            font: codeArea.font
                            color: window.syntaxDraft.lineNumbers
                            text: Array.from({ length: Math.max(1, codeArea.lineCount) }, (unused, lineIndex) => lineIndex + 1).join("\n")
                        }

                        ScrollView {
                            id: editorScroll
                            anchors.fill: parent
                            anchors.leftMargin: 52
                            anchors.topMargin: 6
                            anchors.bottomMargin: 6
                            anchors.rightMargin: 6
                            clip: true

                            TextArea {
                                id: codeArea
                                font.family: "monospace"
                                font.pixelSize: 13
                                color: window.syntaxDraft.text
                                selectionColor: window.theme.accent
                                selectedTextColor: window.theme.accentText
                                selectByMouse: true
                                persistentSelection: true
                                wrapMode: TextEdit.NoWrap
                                textFormat: TextEdit.PlainText
                                leftPadding: 6
                                background: null
                                placeholderText: "Open a .py file, or press New."
                                Component.onCompleted: bridge.attachCodeEditor(codeArea.textDocument)

                                // Tab inserts 4 spaces
                                Keys.onTabPressed: (event) => {
                                    codeArea.insert(codeArea.cursorPosition, "    ")
                                    event.accepted = true
                                }
                                // Enter keeps the indentation, and indents one more step after a ':'
                                Keys.onReturnPressed: (event) => {
                                    const textBefore = codeArea.text.substring(0, codeArea.cursorPosition)
                                    const currentLine = textBefore.substring(textBefore.lastIndexOf("\n") + 1)
                                    let indentation = currentLine.match(/^[ \t]*/)[0]
                                    if (currentLine.trimEnd().endsWith(":")) indentation += "    "
                                    codeArea.insert(codeArea.cursorPosition, "\n" + indentation)
                                    event.accepted = true
                                }
                            }
                        }
                    }
                }
            }
        }

        // ---------- Audio controller: always visible ----------
        GlassPanel {
            Layout.fillWidth: true
            Layout.preferredHeight: 66
            RowLayout {
                anchors.fill: parent
                anchors.leftMargin: 14
                anchors.rightMargin: 14
                spacing: 10
                GlassButton {
                    text: "+ Song"
                    ToolTip.visible: hovered
                    ToolTip.text: "Add WAV or MP3 music"
                    onClicked: songDialog.open()
                }
                ColumnLayout {
                    spacing: 0
                    Layout.fillWidth: false
                    Layout.preferredWidth: 230
                    Layout.maximumWidth: 230
                    Label {
                        Layout.fillWidth: true
                        text: bridge.songName || "No song loaded"
                        elide: Text.ElideRight
                        color: window.theme.textPrimary
                        font.pixelSize: 13
                        font.weight: Font.DemiBold
                    }
                    Label {
                        Layout.fillWidth: true
                        text: bridge.audioMessage || (bridge.songName === "" ? "Press + Song to add music" : bridge.songBaked ? "Baked · driving the visuals" : "Not baked yet (Audio Visualizer Editor tab)")
                        elide: Text.ElideRight
                        color: window.theme.textSecondary
                        font.pixelSize: 11
                    }
                }
                GlassButton {
                    tip: "Play or pause the song"
                    text: bridge.songPlaying ? "Pause" : "Play"
                    accent: true
                    implicitWidth: 80
                    enabled: bridge.songName !== ""
                    onClicked: bridge.togglePlay()
                }
                Label {
                    text: window.formatTime(bridge.songPosition)
                    color: window.theme.textSecondary
                    font.pixelSize: 12
                }
                ThemedSlider {
                    tip: "Drag to jump anywhere in the song"
                    id: seekSlider
                    Layout.fillWidth: true
                    Layout.minimumWidth: 160
                    enabled: bridge.songName !== ""
                    from: 0
                    to: Math.max(0.1, bridge.songDuration)
                    // Follows the song, except while you drag it
                    Binding on value {
                        value: bridge.songPosition
                        when: !seekSlider.pressed
                    }
                    onPressedChanged: if (!pressed) bridge.seek(value)
                }
                Label {
                    text: window.formatTime(bridge.songDuration)
                    color: window.theme.textSecondary
                    font.pixelSize: 12
                }
                SoftLabel { text: "Volume" }
                ThemedSlider {
                    tip: "Playback volume (doesn't change the visuals or the export)"
                    Layout.preferredWidth: 100
                    from: 0
                    to: 1
                    value: bridge.volume
                    onMoved: bridge.setVolume(value)
                }
                SoftLabel { text: "Balance" }
                ThemedSlider {
                    Layout.preferredWidth: 80
                    from: -1
                    to: 1
                    value: bridge.balance
                    onMoved: bridge.setBalance(value)
                    ToolTip.visible: hovered
                    ToolTip.text: "Left ↔ right. Double-click to center."
                    TapHandler {
                        onDoubleTapped: bridge.setBalance(0)
                    }
                }
                GlassButton {
                    tip: "5-band equalizer: changes what you hear only, not the visuals or the export"
                    id: equalizerButton
                    text: "EQ"
                    checkable: true
                    checked: equalizerPopup.visible
                    onClicked: equalizerPopup.visible ? equalizerPopup.close() : equalizerPopup.open()

                    // 5-band equalizer: changes what you hear, never the visuals
                    Popup {
                        id: equalizerPopup
                        x: equalizerButton.width - width
                        y: -height - 12
                        padding: 16
                        background: Rectangle {
                            radius: 14
                            color: "#f22a1c22"
                            border.color: window.theme.glassBorder
                        }
                        ColumnLayout {
                            spacing: 10
                            RowLayout {
                                PanelTitle { text: "Equalizer" }
                                Item { Layout.fillWidth: true }
                                GlassButton { tip: "Set every EQ band back to 0 dB"; text: "Flat"; onClicked: bridge.resetEq() }
                            }
                            RowLayout {
                                spacing: 14
                                Repeater {
                                    model: bridge.eqLabels
                                    delegate: ColumnLayout {
                                        id: equalizerBand
                                        required property string modelData
                                        required property int index
                                        spacing: 4
                                        Label {
                                            Layout.alignment: Qt.AlignHCenter
                                            text: (bandSlider.value > 0 ? "+" : "") + bandSlider.value.toFixed(1) + " dB"
                                            color: window.theme.textPrimary
                                            font.pixelSize: 11
                                        }
                                        Slider {
                                            ToolTip.visible: hovered
                                            ToolTip.text: "Boost or cut " + equalizerBand.modelData + " (what you hear only)"
                                            ToolTip.delay: 450
                                            id: bandSlider
                                            Layout.alignment: Qt.AlignHCenter
                                            Layout.preferredHeight: 150
                                            orientation: Qt.Vertical
                                            from: -12
                                            to: 12
                                            stepSize: 0.5
                                            value: bridge.eqGains[equalizerBand.index]
                                            onMoved: bridge.setEqGain(equalizerBand.index, value)
                                        }
                                        Label {
                                            Layout.alignment: Qt.AlignHCenter
                                            text: equalizerBand.modelData
                                            color: window.theme.textSecondary
                                            font.pixelSize: 11
                                        }
                                    }
                                }
                            }
                            SoftLabel { text: "Shapes what you hear. The visuals keep using the full song." }
                        }
                    }
                }
            }
        }
    }
}
