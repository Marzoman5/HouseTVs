#!/bin/bash
# Builds build/today.apk without Gradle and runs the calendar tests first.
set -e
cd "$(dirname "$0")"; . ./env.sh
export JAVA_HOME="$(m "$JDK")"; J="$JAVA_HOME/bin"; T="$(m "$SDK")"; BT="$T/build-tools/$BUILD_TOOLS"; JAR="$T/platforms/android-35/android.jar"
rm -rf build/work; W=build/work; mkdir -p $W/src $W/classes $W/test $W/dex $W/lib
# The source uses the id house.today; APP_ID replaces it so the build can update an app installed under another id.
cp src/house/today/*.java AndroidManifest.xml $W/src/; sed -i "s/house\.today/$APP_ID/g" $W/src/*
S=':'; command -v cygpath >/dev/null && S=';'; L="$(ls libs/*.jar | paste -sd"$S")"
"$J/javac" -nowarn -cp "$L" -d $W/test src/house/today/Events.java test/EventsTest.java
"$J/java" -cp "$W/test$S$L" house.today.EventsTest | grep -E 'FAIL|ALL PASSED'
"$BT/aapt2" link -I "$JAR" --manifest $W/src/AndroidManifest.xml -o $W/raw.apk
"$J/javac" -nowarn -Xlint:-options --release 8 -cp "$JAR$S$L" -d $W/classes $W/src/*.java
"$J/java" -cp "$BT/lib/d8.jar" com.android.tools.r8.D8 --release --min-api 23 --lib "$JAR" --output $W/dex $(find $W/classes -name '*.class') libs/*.jar 2>$W/d8.log || { cat $W/d8.log; exit 1; }
for l in libs/*.jar; do unzip -qo "$l" -d $W/lib; done; rm -rf $W/lib/META-INF; find $W/lib -name '*.class' -delete
"$J/jar" uf $W/raw.apk -C $W/lib .; "$J/jar" uf $W/raw.apk -C $W/dex classes.dex
"$BT/zipalign" -f 4 $W/raw.apk $W/aligned.apk
"$J/java" -jar "$BT/lib/apksigner.jar" sign --ks "$(m "$KEYSTORE")" --ks-pass pass:android --min-sdk-version 23 --out build/today.apk $W/aligned.apk
"$J/java" -jar "$BT/lib/apksigner.jar" verify --min-sdk-version 23 build/today.apk && "$BT/aapt2" dump badging build/today.apk | head -1
