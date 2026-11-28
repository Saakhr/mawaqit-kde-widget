pragma ComponentBehavior: Bound

import QtCore
import QtQuick
import QtQuick.Layouts
import org.kde.kirigami as Kirigami
import org.kde.plasma.components as PlasmaComponents3
import org.kde.plasma.plasma5support as Plasma5Support
import org.kde.plasma.plasmoid

PlasmoidItem {
    id: root

    property bool ready: false
    property bool editingUrl: false
    property var scheduleData: null
    property string errorText: ""
    property bool loading: false
    property string lastFetchedDate: ""

    property string hijriDateText: ""
    property string gregorianDateText: ""
    property string compactLabelText: i18n("Prayer Times")
    property string bannerTitle: i18n("Loading…")
    property string bannerCountdown: ""
    property string bannerSubtext: ""
    property bool inIqamaWindow: false
    property real iqamaProgress: 0.0
    property string activePrayerKey: ""

    readonly property string configuredUrl: Plasmoid.configuration.mosqueUrl
    readonly property string configuredScript: Plasmoid.configuration.scriptPath
    readonly property bool configuredHijriAtMaghrib: Plasmoid.configuration.hijriAtMaghrib
    readonly property bool configuredShowSeconds: Plasmoid.configuration.showSeconds

    onConfiguredUrlChanged: {
        if (ready) {
            fetchSchedule(false);
        }
    }
    onConfiguredScriptChanged: {
        if (ready) {
            fetchSchedule(false);
        }
    }
    onConfiguredHijriAtMaghribChanged: updateCountdown()
    onConfiguredShowSecondsChanged: updateCountdown()

    readonly property var prayerRows: [
        { key: "fajr", label: i18n("Fajr"), hasIqama: true },
        { key: "shuruq", label: i18n("Shuruq"), hasIqama: false },
        { key: "dhuhr", label: i18n("Dhuhr"), hasIqama: true },
        { key: "asr", label: i18n("Asr"), hasIqama: true },
        { key: "maghrib", label: i18n("Maghrib"), hasIqama: true },
        { key: "isha", label: i18n("Isha"), hasIqama: true }
    ]

    function shellQuote(value) {
        return "'" + String(value).replace(/'/g, "'\\''") + "'";
    }

    function resolveScriptPath(rawPath) {
        const trimmed = (rawPath || "").trim();
        if (!trimmed) {
            return decodeURIComponent(
                Qt.resolvedUrl("../scripts/fetch_prayer_times.py").toString().replace(/^file:\/\//, "")
            );
        }
        const homeDir = decodeURIComponent(
            StandardPaths.writableLocation(StandardPaths.HomeLocation).toString().replace(/^file:\/\//, "")
        );
        if (trimmed === "~") {
            return homeDir;
        }
        if (trimmed.indexOf("~/") === 0) {
            return homeDir + trimmed.slice(1);
        }
        if (trimmed.indexOf("$HOME/") === 0) {
            return homeDir + trimmed.slice(5);
        }
        if (trimmed.indexOf("${HOME}/") === 0) {
            return homeDir + trimmed.slice(7);
        }
        return trimmed;
    }

    function parseHHMMToSeconds(hhmm) {
        if (!hhmm || hhmm.indexOf(":") === -1) {
            return -1;
        }
        const parts = hhmm.split(":");
        return parseInt(parts[0], 10) * 3600 + parseInt(parts[1], 10) * 60;
    }

    function formatDuration(totalSeconds, includeSeconds) {
        const secs = Math.max(0, Math.floor(totalSeconds));
        const hours = Math.floor(secs / 3600);
        const mins = Math.floor((secs % 3600) / 60);
        const remSecs = secs % 60;

        if (hours > 0) {
            return hours + "h " + (mins < 10 ? "0" : "") + mins + "m";
        }
        if (includeSeconds) {
            return (mins < 10 ? "0" : "") + mins + ":" + (remSecs < 10 ? "0" : "") + remSecs;
        }
        return mins + "m";
    }

    function mosqueClockParts(now, utcOffsetSeconds) {
        let shifted = now;
        if (typeof utcOffsetSeconds === "number") {
            shifted = new Date(
                now.getTime() + (now.getTimezoneOffset() * 60 + utcOffsetSeconds) * 1000
            );
            return {
                iso: shifted.getUTCFullYear() + "-"
                    + String(shifted.getUTCMonth() + 1).padStart(2, "0") + "-"
                    + String(shifted.getUTCDate()).padStart(2, "0"),
                year: shifted.getUTCFullYear(),
                monthIndex: shifted.getUTCMonth(),
                day: shifted.getUTCDate(),
                secondsInDay: shifted.getUTCHours() * 3600
                    + shifted.getUTCMinutes() * 60
                    + shifted.getUTCSeconds()
            };
        }
        return {
            iso: now.getFullYear() + "-"
                + String(now.getMonth() + 1).padStart(2, "0") + "-"
                + String(now.getDate()).padStart(2, "0"),
            year: now.getFullYear(),
            monthIndex: now.getMonth(),
            day: now.getDate(),
            secondsInDay: now.getHours() * 3600 + now.getMinutes() * 60 + now.getSeconds()
        };
    }

    function prayerDisplayName(key) {
        for (let i = 0; i < prayerRows.length; ++i) {
            if (prayerRows[i].key === key) {
                return prayerRows[i].label;
            }
        }
        return key;
    }

    function updateCountdown() {
        const now = new Date();
        const utcOffset = scheduleData ? scheduleData.utc_offset_seconds : undefined;
        const clock = mosqueClockParts(now, utcOffset);

        gregorianDateText = new Date(clock.year, clock.monthIndex, clock.day)
            .toLocaleDateString(Qt.locale(), Locale.LongFormat);

        if (!scheduleData || !scheduleData.today) {
            hijriDateText = "";
            return;
        }

        if (lastFetchedDate !== "" && lastFetchedDate !== clock.iso && !loading) {
            fetchSchedule(false);
        }

        const today = scheduleData.today;
        const tomorrow = scheduleData.tomorrow;
        const nowSec = clock.secondsInDay;
        const maghribSec = parseHHMMToSeconds(today.maghrib);

        hijriDateText = (configuredHijriAtMaghrib && maghribSec >= 0 && nowSec >= maghribSec)
            ? (today.hijri_after_maghrib || today.hijri || "")
            : (today.hijri || "");

        const iqamaPrayers = ["fajr", "dhuhr", "asr", "maghrib", "isha"];
        let foundState = false;
        const useSeconds = configuredShowSeconds;

        for (let i = 0; i < iqamaPrayers.length; ++i) {
            const key = iqamaPrayers[i];
            const adhanStr = today[key];
            const iqamaStr = today[key + "_iqama"];
            const adhanSec = parseHHMMToSeconds(adhanStr);
            let iqamaSec = parseHHMMToSeconds(iqamaStr);
            if (iqamaSec >= 0 && iqamaSec < adhanSec) {
                iqamaSec += 86400;
            }

            if (adhanSec >= 0 && nowSec < adhanSec) {
                const waitToAdhan = adhanSec - nowSec;
                const countdownStr = formatDuration(waitToAdhan, useSeconds && waitToAdhan < 3600);
                const waitMin = today.iqama_wait_minutes ? today.iqama_wait_minutes[key] : null;

                activePrayerKey = key;
                inIqamaWindow = false;
                iqamaProgress = 0.0;
                bannerTitle = i18n("Next: %1 (%2)", prayerDisplayName(key), adhanStr);
                bannerCountdown = countdownStr;
                bannerSubtext = waitMin !== null && waitMin !== undefined
                    ? i18n("Iqama at %1 (+%2 min)", iqamaStr, waitMin)
                    : (iqamaStr ? i18n("Iqama at %1", iqamaStr) : "");
                compactLabelText = prayerDisplayName(key) + " " + adhanStr + " · " + countdownStr;
                foundState = true;
                break;
            }

            if (adhanSec >= 0 && iqamaSec > adhanSec && nowSec < iqamaSec) {
                const remainingIqama = iqamaSec - nowSec;
                const totalWindow = iqamaSec - adhanSec;
                const iqamaCountStr = formatDuration(remainingIqama, useSeconds);

                activePrayerKey = key;
                inIqamaWindow = true;
                iqamaProgress = totalWindow > 0 ? (nowSec - adhanSec) / totalWindow : 0.0;
                bannerTitle = i18n("%1 Iqama in", prayerDisplayName(key));
                bannerCountdown = iqamaCountStr;
                bannerSubtext = i18n("Adhan was %1 · Iqama at %2", adhanStr, iqamaStr);
                compactLabelText = prayerDisplayName(key) + " Iqama · " + iqamaCountStr;
                foundState = true;
                break;
            }
        }

        if (!foundState && tomorrow && tomorrow.fajr) {
            const nextFajrSec = parseHHMMToSeconds(tomorrow.fajr) + 86400;
            const remNext = nextFajrSec - nowSec;
            const nextStr = formatDuration(remNext, useSeconds && remNext < 3600);
            const nextWait = tomorrow.iqama_wait_minutes ? tomorrow.iqama_wait_minutes.fajr : null;

            activePrayerKey = "fajr";
            inIqamaWindow = false;
            iqamaProgress = 0.0;
            bannerTitle = i18n("Next: Fajr tomorrow (%1)", tomorrow.fajr);
            bannerCountdown = nextStr;
            bannerSubtext = nextWait !== null && nextWait !== undefined
                ? i18n("Iqama at %1 (+%2 min)", tomorrow.fajr_iqama, nextWait)
                : "";
            compactLabelText = i18n("Fajr ") + tomorrow.fajr + " · " + nextStr;
        }
    }

    function fetchSchedule(forceRefresh) {
        const script = resolveScriptPath(configuredScript);
        const url = configuredUrl;
        if (!script || !url) {
            errorText = i18n("Configure script path and mosque URL in widget settings.");
            return;
        }

        loading = true;
        errorText = "";
        const cmd = "python3 " + shellQuote(script)
            + " --format json --use-cache"
            + (forceRefresh ? " --refresh" : "")
            + " --url " + shellQuote(url);
        executable.connectSource(cmd);
    }

    Plasma5Support.DataSource {
        id: executable
        engine: "executable"
        connectedSources: []

        onNewData: function(source, data) {
            const exitCode = data["exit code"];
            const stdout = data["stdout"] || "";
            const stderr = data["stderr"] || "";
            disconnectSource(source);
            root.loading = false;

            if (exitCode !== 0) {
                root.errorText = stderr.trim() || i18n("Failed to fetch prayer times (exit %1)", exitCode);
                return;
            }

            try {
                const parsed = JSON.parse(stdout);
                root.scheduleData = parsed;
                root.lastFetchedDate = parsed.today ? parsed.today.date : "";
                root.errorText = parsed.stale_cache
                    ? i18n("Offline: showing cached annual schedule")
                    : "";
                root.updateCountdown();
            } catch (e) {
                root.errorText = i18n("Invalid JSON from fetcher script");
            }
        }
    }

    Timer {
        interval: 1000
        running: true
        repeat: true
        onTriggered: root.updateCountdown()
    }

    Component.onCompleted: {
        ready = true;
        updateCountdown();
        fetchSchedule(false);
    }

    compactRepresentation: MouseArea {
        Layout.minimumWidth: compactRow.implicitWidth + Kirigami.Units.smallSpacing * 2
        Layout.preferredWidth: Layout.minimumWidth
        Layout.minimumHeight: Kirigami.Units.iconSizes.small
        onClicked: root.expanded = !root.expanded

        RowLayout {
            id: compactRow
            anchors.centerIn: parent
            spacing: Kirigami.Units.smallSpacing

            Kirigami.Icon {
                source: root.inIqamaWindow ? "chronometer" : "clock"
                Layout.preferredWidth: Kirigami.Units.iconSizes.small
                Layout.preferredHeight: Kirigami.Units.iconSizes.small
            }

            PlasmaComponents3.Label {
                text: root.compactLabelText
                font.bold: root.inIqamaWindow
                color: root.inIqamaWindow ? Kirigami.Theme.positiveTextColor : Kirigami.Theme.textColor
            }
        }
    }

    fullRepresentation: Item {
        Layout.preferredWidth: Kirigami.Units.gridUnit * 20
        Layout.preferredHeight: mainLayout.implicitHeight + Kirigami.Units.largeSpacing * 2
        Layout.minimumWidth: Kirigami.Units.gridUnit * 16
        Layout.minimumHeight: Layout.preferredHeight

        ColumnLayout {
            id: mainLayout
            anchors.fill: parent
            anchors.margins: Kirigami.Units.largeSpacing
            spacing: Kirigami.Units.mediumSpacing

            RowLayout {
                Layout.fillWidth: true

                ColumnLayout {
                    Layout.fillWidth: true
                    spacing: 2

                    PlasmaComponents3.Label {
                        text: root.scheduleData ? root.scheduleData.mosque : i18n("Masjid Prayer Times")
                        font.bold: true
                        elide: Text.ElideRight
                        Layout.fillWidth: true
                    }

                    PlasmaComponents3.Label {
                        text: root.hijriDateText
                        color: Kirigami.Theme.highlightColor
                        font.bold: true
                        Layout.fillWidth: true
                    }

                    PlasmaComponents3.Label {
                        text: root.gregorianDateText
                        opacity: 0.75
                        font.pointSize: Kirigami.Theme.smallFont.pointSize
                        Layout.fillWidth: true
                    }
                }

                PlasmaComponents3.ToolButton {
                    icon.name: "document-edit"
                    checked: root.editingUrl
                    onClicked: {
                        root.editingUrl = !root.editingUrl;
                        if (root.editingUrl) {
                            inlineUrlField.text = root.configuredUrl;
                            inlineUrlField.forceActiveFocus();
                        }
                    }
                    PlasmaComponents3.ToolTip.text: i18n("Change mosque URL")
                    PlasmaComponents3.ToolTip.visible: hovered
                }

                PlasmaComponents3.ToolButton {
                    icon.name: "view-refresh"
                    enabled: !root.loading
                    onClicked: root.fetchSchedule(true)
                    PlasmaComponents3.ToolTip.text: i18n("Refresh from Mawaqit")
                    PlasmaComponents3.ToolTip.visible: hovered
                }
            }

            RowLayout {
                id: urlEditorRow
                visible: root.editingUrl
                Layout.fillWidth: true
                spacing: Kirigami.Units.smallSpacing

                function applyInlineUrl() {
                    const trimmed = inlineUrlField.text.trim();
                    if (!trimmed) {
                        return;
                    }
                    Plasmoid.configuration.mosqueUrl = trimmed;
                    root.editingUrl = false;
                }

                PlasmaComponents3.TextField {
                    id: inlineUrlField
                    Layout.fillWidth: true
                    placeholderText: i18n("https://mawaqit.net/en/... or mosque slug")
                    onAccepted: urlEditorRow.applyInlineUrl()
                }

                PlasmaComponents3.Button {
                    text: i18n("Apply")
                    enabled: inlineUrlField.text.trim() !== ""
                    onClicked: urlEditorRow.applyInlineUrl()
                }
            }

            Rectangle {
                Layout.fillWidth: true
                radius: Kirigami.Units.cornerRadius
                color: root.inIqamaWindow
                    ? Qt.alpha(Kirigami.Theme.positiveTextColor, 0.14)
                    : Qt.alpha(Kirigami.Theme.highlightColor, 0.12)
                border.width: 1
                border.color: root.inIqamaWindow
                    ? Qt.alpha(Kirigami.Theme.positiveTextColor, 0.45)
                    : Qt.alpha(Kirigami.Theme.highlightColor, 0.35)
                implicitHeight: bannerCol.implicitHeight + Kirigami.Units.mediumSpacing * 2

                ColumnLayout {
                    id: bannerCol
                    anchors.fill: parent
                    anchors.margins: Kirigami.Units.mediumSpacing
                    spacing: Kirigami.Units.smallSpacing

                    RowLayout {
                        Layout.fillWidth: true
                        PlasmaComponents3.Label {
                            text: root.bannerTitle
                            font.bold: true
                            Layout.fillWidth: true
                        }
                        PlasmaComponents3.Label {
                            text: root.bannerCountdown
                            font.bold: true
                            font.pointSize: Kirigami.Theme.defaultFont.pointSize * 1.25
                        }
                    }

                    PlasmaComponents3.Label {
                        visible: root.bannerSubtext !== ""
                        text: root.bannerSubtext
                        opacity: 0.8
                        font.pointSize: Kirigami.Theme.smallFont.pointSize
                    }

                    PlasmaComponents3.ProgressBar {
                        visible: root.inIqamaWindow
                        Layout.fillWidth: true
                        from: 0.0
                        to: 1.0
                        value: root.iqamaProgress
                    }
                }
            }

            PlasmaComponents3.Label {
                visible: root.errorText !== ""
                text: root.errorText
                color: Kirigami.Theme.neutralTextColor
                wrapMode: Text.WordWrap
                font.pointSize: Kirigami.Theme.smallFont.pointSize
                Layout.fillWidth: true
            }

            GridLayout {
                Layout.fillWidth: true
                columns: 4
                columnSpacing: Kirigami.Units.mediumSpacing
                rowSpacing: Kirigami.Units.smallSpacing

                PlasmaComponents3.Label { text: i18n("Prayer"); opacity: 0.65; font.bold: true; Layout.fillWidth: true }
                PlasmaComponents3.Label { text: i18n("Adhan"); opacity: 0.65; font.bold: true; horizontalAlignment: Text.AlignRight }
                PlasmaComponents3.Label { text: i18n("Iqama"); opacity: 0.65; font.bold: true; horizontalAlignment: Text.AlignRight }
                PlasmaComponents3.Label { text: i18n("Wait"); opacity: 0.65; font.bold: true; horizontalAlignment: Text.AlignRight }

                Repeater {
                    model: root.prayerRows

                    delegate: Item {
                        id: prayerRow
                        required property var modelData
                        readonly property bool isActive: root.activePrayerKey === modelData.key
                        readonly property var todayObj: root.scheduleData ? root.scheduleData.today : null
                        readonly property string adhanVal: todayObj ? (todayObj[modelData.key] || "—") : "—"
                        readonly property string iqamaVal: (modelData.hasIqama && todayObj)
                            ? (todayObj[modelData.key + "_iqama"] || "—")
                            : "—"
                        readonly property var waitVal: (modelData.hasIqama && todayObj && todayObj.iqama_wait_minutes)
                            ? todayObj.iqama_wait_minutes[modelData.key]
                            : null

                        Layout.columnSpan: 4
                        Layout.fillWidth: true
                        implicitHeight: rowLayout.implicitHeight + 4

                        Rectangle {
                            anchors.fill: parent
                            radius: 4
                            visible: prayerRow.isActive
                            color: Qt.alpha(Kirigami.Theme.highlightColor, 0.10)
                        }

                        RowLayout {
                            id: rowLayout
                            anchors.fill: parent
                            anchors.leftMargin: 4
                            anchors.rightMargin: 4
                            spacing: Kirigami.Units.mediumSpacing

                            PlasmaComponents3.Label {
                                text: prayerRow.modelData.label
                                font.bold: prayerRow.isActive
                                Layout.fillWidth: true
                            }
                            PlasmaComponents3.Label {
                                text: prayerRow.adhanVal
                                font.bold: prayerRow.isActive
                                Layout.preferredWidth: Kirigami.Units.gridUnit * 3
                                horizontalAlignment: Text.AlignRight
                            }
                            PlasmaComponents3.Label {
                                text: prayerRow.iqamaVal
                                font.bold: prayerRow.isActive
                                Layout.preferredWidth: Kirigami.Units.gridUnit * 3
                                horizontalAlignment: Text.AlignRight
                            }
                            PlasmaComponents3.Label {
                                text: prayerRow.waitVal !== null && prayerRow.waitVal !== undefined
                                    ? ("+" + prayerRow.waitVal + "m")
                                    : "—"
                                opacity: 0.75
                                Layout.preferredWidth: Kirigami.Units.gridUnit * 2.5
                                horizontalAlignment: Text.AlignRight
                            }
                        }
                    }
                }
            }
        }
    }
}
