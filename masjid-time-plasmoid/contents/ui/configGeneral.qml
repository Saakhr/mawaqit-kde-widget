import QtQuick
import QtQuick.Controls as QQC2
import QtQuick.Layouts
import org.kde.kirigami as Kirigami
import org.kde.kcmutils as KCM

KCM.SimpleKCM {
    property alias cfg_mosqueUrl: mosqueUrlField.text
    property alias cfg_scriptPath: scriptPathField.text
    property alias cfg_hijriAtMaghrib: hijriMaghribBox.checked
    property alias cfg_showSeconds: showSecondsBox.checked

    Kirigami.FormLayout {
        QQC2.TextField {
            id: mosqueUrlField
            Kirigami.FormData.label: i18n("Mawaqit Mosque URL:")
            placeholderText: "https://mawaqit.net/en/... or mosque slug"
            Layout.fillWidth: true
        }

        QQC2.TextField {
            id: scriptPathField
            Kirigami.FormData.label: i18n("Fetcher Script Path:")
            placeholderText: i18n("Bundled script (or ~/path/to/fetch_prayer_times.py)")
            Layout.fillWidth: true
        }

        QQC2.CheckBox {
            id: hijriMaghribBox
            Kirigami.FormData.label: i18n("Hijri Day Transition:")
            text: i18n("Advance Hijri date at Maghrib")
        }

        QQC2.CheckBox {
            id: showSecondsBox
            Kirigami.FormData.label: i18n("Countdown Precision:")
            text: i18n("Show seconds during final hour / Iqama")
        }
    }
}
