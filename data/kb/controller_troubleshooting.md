---
id: KB-CONTROLLER-TS
title: Rain Bird Golf Controllers Troubleshooting Guide (PAR+ES)
source_system: rainbird.com
source_url: https://www.rainbird.com/media/2478
web_url: https://www.rainbird.com/troubleshooting-guide/12417
audience: public
format: pdf
pages: 12
doc_type: Troubleshooting guide
owner: Rain Bird Golf (Technical Services)
location: rainbird.com Troubleshooting Center
published: 2019
updated: 2019
---

## Controller does not power up | p. 4
Applies to Two-Wire PAR+ES field controllers.
1. Verify the voltage selector switch matches the power line voltage and the power switch is ON.
2. Check whether the left LED on the power interconnect board (PIB) is on. If it is, go to "Front panel does not power up".
3. Check the transformer output at the PIB connection: orange wires about 26.5 VAC, blue wires about 8.5 VAC. With no voltage, check the incoming voltage to the transformer and to the surge arrestor or lightning protection device.
4. If the fuse blows again, disconnect the output station modules (OSMs), fit a temporary fuse holder and reconnect one OSM at a time to find the bad one.

## Front panel does not power up | p. 6
1. Check the ribbon cable to the PIB at P4 and the ribbon cable to the main logic board (MLB) at P2, and reconnect or replace them.
2. Check the transformer output at the PIB (orange 26.5 V, blue 8.5 V) and the incoming voltage.
3. If the front panel LEDs are on but there is no display, check the display wire connection to the MLB and adjust the display potentiometer; replace the MLB if needed.

## Tripping circuit breaker | p. 7
1. Reset the circuit breaker and see if the problem is resolved.
2. Disconnect the 26.5 VAC black wire to the top OSM and reset again; check the transformer connection on P1 at the PIB for a bent pin.
3. Disconnect all OSM black wires and green station connectors, then reconnect one OSM at a time until the breaker trips, and replace that OSM.
4. In system information check the number of valves per station (maximum 4), then activate stations one by one to find the one that trips the breaker.

## All or some stations not working | p. 8
Symptom (satellite field controller): the PAR+ES front panel shows stations running but there is no irrigation. This assumes water and pressure are OK.
1. Reset the circuit breaker, verify the right LED on the PIB is on, and set the station switches to AUTO.
2. Verify the number of valves per station is between 1 and 4, and that the 26.5 VAC black OSM wires are connected and clean.
3. Turn on one station at a time and measure the output voltage at the OSM (26.5 VAC). If the output is correct, it is not a controller problem: check the field wires.

## Keypad not responding | p. 9
1. Verify the power switch is on, then turn power off, wait five seconds and turn it back on (warm boot).
2. If the keypad still does not respond, perform a cold boot: turn power off, hold COPY PASTE and SYSTEM INFORMATION, turn power on and hold until NEW SYSTEM SETUP appears. A cold boot clears the controller memory and resets all programs to factory defaults.
3. If it still does not respond, replace the front panel.
