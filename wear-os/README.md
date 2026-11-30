# Suraksha watch app

A Wear OS app (Wear OS 2 and later, tried on a Fossil Gen 5E). It has a mic button to talk to Suraksha and a Help button. It detects falls, asks the wearer aloud if she is alright, and reports the first movement of the day.

## Setup

Copy `local.properties.example` to `local.properties` and set:

```
ally.api=http://<your computer's LAN IP>:8002
ally.deviceKey=<the server's ALLY_DEVICE_KEY>
```

`start.sh` listens only on your own computer. For a real watch, run the server on your LAN address and use a device key of your own.

Build and install (JDK 17 and the Android SDK):

```bash
./gradlew :app:assembleDebug
adb install -r app/build/outputs/apk/debug/app-debug.apk
```
