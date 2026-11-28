# Masjid Prayer Times (KDE Plasma 6 Widget)

Fetches prayer times from [mawaqit.net](https://mawaqit.net) (e.g. `https://mawaqit.net/en/mushalla-annajah-depok-kota-depok-16434-indonesia`). You can set or change the Mawaqit link in the widget's Edit Mode / **Configure…** settings (or via the edit icon in the popup).

## Install

Requirements: Python 3 (`requests`, `beautifulsoup4`) and KDE Plasma 6 (`kpackagetool6`).

```bash
pip install requests beautifulsoup4
kpackagetool6 --type Plasma/Applet --install ./masjid-time-plasmoid
```

Then right-click your panel or desktop → **Add Widgets…** → **Masjid Prayer Times**.

## Update

```bash
git pull
kpackagetool6 --type Plasma/Applet --upgrade ./masjid-time-plasmoid
```
