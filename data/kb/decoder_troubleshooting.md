---
id: KB-DECODER-TS
title: Rain Bird Golf Decoder Troubleshooting Guide
source_system: rainbird.com
source_url: https://www.rainbird.com/sites/default/files/media/documents/2020-02/golf-decoder-troubleshooting-guide_1.pdf
web_url: https://www.rainbird.com/troubleshooting-guide/12613
audience: public
format: pdf
pages: 10
doc_type: Troubleshooting guide
owner: Rain Bird Golf (Technical Services)
location: rainbird.com Troubleshooting Center
published: 2020-02
updated: 2020-02
---

## Suspected broken wire path | p. 8
Symptoms: stations in one area, such as all the stations on one hole, do not come on from central control (CirrusPRO) while the rest of the course runs; zeros in the course log; no response on part of a wire path, or a partial connection (bad splice).
1. Compare the stations and areas that pass the ON/OFF test with those that do not.
2. Open Decoder Diagnostics in the central control software (CirrusPRO) and compare the actual "at rest" current draw with the expected current draw for the wire path. If it is normal, a broken wire path is unlikely.
3. Turn off all LDI field wire path switches, then turn on one wire path at a time and compare actual and expected current draw.
4. Run the ON/OFF test in Decoder Diagnostics to locate the last passing decoder and the first failing decoder.
5. In the field, activate 50/60 Hz mode and use a clamp meter to find the break: break any critical path loop, check the RED and BLACK wires halfway out on the wire path, and keep halving the distance until you find the broken wire or bad splice.

## No control over field decoders | p. 6
Symptoms: no control over field decoders and zeros in the course log.
1. Check the switch and incoming 120 VAC power, and confirm the Power LED on the LDI is on.
2. Confirm System Status is OK in the central control software.
3. Check incoming 24 VAC; if it is bad, check the transformer fuse and replace the fuse or the transformer (connect the 24 VAC wires before plugging the transformer in).
4. Turn off the wire path slide switches and cycle power. Check the field LED alternates GREEN and RED every 0.5 seconds; if it stays solid, start the 50/60 Hz test and turn on one wire path at a time to find the shorted path.
5. Verify the output voltage on each wire path is about 33 VAC. If it is low with the field wires disconnected, replace the LDI.
6. Reconnect the field wires, compare expected and actual "at rest" current draw, run the ON/OFF test and proceed to field troubleshooting.

## Shorted wire path | p. 7
Symptoms: no decoder operation on a wire path or LDI; the field LED may be solid or faint.
1. Turn off all LDI field wire path switches and confirm normal LDI operation.
2. Turn the wire path switches on one at a time and watch that current reaches the expected "at rest" draw. A high reading points to the shorted path.
3. Check the RED and BLACK wires on the upstream (EQUIP) side of the MSP-1 surge arrestor; replace the MSP-1 if downstream is less than upstream.
4. Break any critical path loop and measure halfway out on the wire path, then halve the distance repeatedly to narrow down the short. A short can be contact between the RED and BLACK conductors, or inside a decoder or LSP-1.
5. Confirm on the single BLUE communication wire (single address decoder 0.5 mA, multi-address decoder 1.0 mA, LSP-1 0.0 mA), repair or replace components, then run the ON/OFF test to validate.

## Suspected ground fault (leakage to ground) | p. 9
Symptoms: lower run times or zeros in the course log, fluctuating current in Decoder Diagnostics, and no clean alternating colour on the LDI field LED. Severity can vary with soil moisture.
1. Check that the field LED alternates cleanly between RED and GREEN at 0.5 second intervals. If not, turn off the wire path switches and cycle the LDI power.
2. Turn on each wire path one at a time; after 10 seconds check for flicker on the field LED.
3. In Decoder Diagnostics verify the "at rest" current draw; normal systems fluctuate between 2 and 5 mA.
4. If it is high, activate 50/60 Hz mode and compare the mA draw of the RED and BLACK wires on the field side of the MSP-1. The wire with the higher draw has the leakage; halve the distance to locate it.

## Calculating expected current draw | p. 3
Before using a clamp meter, know the static ("at rest") current draw of the wire path. Multiply the number of decoders downstream of the test point by the draw of each decoder (FD-101 and FD-102 0.5 mA; FD-202, FD-401 and FD-601 1.0 mA). Add the wire paths together for the whole LDI or SDI. If the wire path is looped, break the loop before measuring.

## Locating a bad decoder with a clamp meter | p. 5
In the Decoder Diagnostics screen select 60 Hz test mode so the clamp meter can measure current, and expect about 33 V on the wire path. Readings higher than the calculated value point towards the bad decoder; readings lower than calculated are past it. Cancel the 60 Hz test mode when you finish so irrigation can resume.

## Tool list | p. 4
DPU-210, spare decoders, clamp meter, digital multimeter, direct bury wire splice kits, MAXI wire strippers, wire connectors, line surge protector, linesman pliers, extra MAXI wire, and an updated as-built drawing showing wire path colours, decoder locations and expected current draw per wire path and per LDI or SDI.
