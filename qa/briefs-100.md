# 100 design briefs for the next stage (not run yet)

Part 7 of the 6 Dec 2026 instruction: after the seven bug-hunt briefs are green against the live solver, these are
the next briefs to run, in the same format — the exact text is the fixture, and `tools/live_smoke.py --briefs` reads a
file per line as a brief. They are **not run** in this PR; the list is the plan, and each one must be recorded like the
seven (real Claude answer, local worker, every contract item's status).

Format: one brief per line, `id | text`.

## Brackets and plates (01-20)
01 | A flat bracket 120 x 80 x 6 mm in S235 steel, four Ø9 holes 10 mm from each corner.
02 | An L bracket, legs 60 and 40 mm, thickness 3 mm, width 40 mm, two M8 holes in the long leg.
03 | A U-channel 150 mm long, 50 mm wide, 20 mm deep, 2 mm wall, EN AW-6082 T6.
04 | A gusset plate, right triangle 100 x 100 mm, 5 mm thick, one Ø12 hole 20 mm from the right-angle corner.
05 | A cover plate 90 x 90 x 4 mm, R10 corners, four M5 holes on a 70 mm bolt circle.
06 | A shim 50 x 50 x 0.5 mm, 1.4301 stainless, no holes.
07 | A mounting plate 200 x 150 x 8 mm, 6 x M6 clearance holes on a 160 x 110 grid.
08 | A step bracket with a 25 mm step, 4 mm thick, 80 mm wide, two Ø11 holes.
09 | A hinge leaf 80 x 40 x 3 mm with three Ø4 holes 12 mm apart.
10 | A base plate 250 x 250 x 12 mm with a central Ø60 bore and four Ø14 corner holes 20 mm in.
11 | A stiffener rib, 100 mm long, 30 mm tall, 5 mm thick, one 45° chamfer.
12 | A clamp strap 60 mm wide, 3 mm thick, bent 180° around a Ø40 pipe, two M6 holes 45 mm apart.
13 | A spacer plate 40 x 40 x 10 mm, central Ø10 through hole, 1 mm chamfer both sides.
14 | A dial plate 70 mm diameter, 2 mm thick, six Ø3 holes on a Ø55 PCD.
15 | An angle bracket 50 x 50 x 50 mm, 4 mm thick, two Ø8 holes per leg, 10 mm from the edges.
16 | A floor plate 300 x 200 x 10 mm with a 10 mm deep, 100 x 60 mm pocket, R5 internal corners.
17 | A retaining plate 60 x 30 x 6 mm with a 20 mm wide slot 40 mm long.
18 | A wall plate 120 x 120 x 5 mm, four Ø10 holes, one 30 mm central cut-out.
19 | A shim pack: three plates 80 x 50 x 1 mm, stacked, two Ø8 holes.
20 | A corner brace 75 x 75 x 75 mm, 3 mm, one Ø6 hole per face.

## Shafts, hubs and rotating parts (21-40)
21 | A shaft Ø20 x 200 mm with a 6 x 6 mm keyway 40 mm long, 45 steel.
22 | A stepped shaft Ø30 to Ø20, 250 mm long, 50 mm step, C45.
23 | A flange coupling, Ø120 outer, Ø30 bore, 20 mm thick, 6 x M8 on a Ø95 PCD.
24 | A spur gear, module 2, 30 teeth, 20 mm face width, 20° pressure angle, 4140.
25 | A timing pulley 40 teeth, 10 mm pitch, 20 mm wide, Ø12 bore with a keyway.
26 | A bushing Ø25 ID, Ø30 OD, 25 mm long, bronze.
27 | A collar Ø40 OD, Ø20 bore, 12 mm long, two M5 clamp screws.
28 | A hub Ø60 OD, Ø25 bore, 30 mm long, six Ø6 holes on a Ø48 PCD.
29 | A worm wheel blank Ø100, 25 mm thick, Ø30 bore.
30 | A shaft end cap Ø45, 8 mm thick, 4 x M4 on a Ø35 PCD.
31 | A spacer ring Ø50 OD, Ø40 ID, 5 mm thick, aluminium.
32 | A locknut M30 x 1.5, 10 mm tall, 46 A/F, brass.
33 | A pulley guard, 1.5 mm steel, bent U, 120 x 80 x 60 mm.
34 | A bearing housing Ø80 OD, Ø47 bore for a 6209 bearing, 40 mm long, four M8 on a Ø65 PCD.
35 | A crank arm 150 mm long, 20 mm wide, 12 mm thick, Ø20 bore one end, Ø12 the other.
36 | A flywheel Ø200, 20 mm thick, Ø25 bore, six lightening holes Ø25 on a Ø140 PCD.
37 | A gear rack, module 2, 200 mm long, 20 x 20 mm section.
38 | A shaft with two circlip grooves 1.3 mm wide, 20 mm apart, Ø15.
39 | A motor mount plate with a 4 x M6 pattern on a 60 x 60 grid and a Ø38 bore.
40 | An impeller hub Ø55, Ø12 bore, six Ø8 holes on a Ø40 PCD.

## Housings and enclosures (41-60)
41 | An enclosure 80 x 50 x 30 mm, 2 mm wall, R5 corners, Ø15 hole at (20, 25) from the datum, open top.
42 | A two-part enclosure 120 x 80 x 40 mm, 2.5 mm wall, tongue and groove lid, four M3 screws.
43 | A 1U rack panel 483 x 44 x 2 mm, 8 x Ø4 holes, one 30 x 15 mm cut-out.
44 | A junction box 100 x 100 x 50 mm, 3 mm wall, four Ø20 cable entries, IP65 lid groove.
45 | A sensor housing Ø30 x 60 mm, 2 mm wall, M12 thread one end, window slot 15 x 8 mm.
46 | A camera bracket housing 70 x 70 x 45 mm, 3 mm wall, 1/4-20 tripod insert.
47 | A pump housing 150 x 100 x 80 mm, 5 mm wall, Ø40 inlet, Ø25 outlet.
48 | A battery box 200 x 150 x 100 mm, 3 mm wall, lid lip 5 mm, four M5 inserts.
49 | A DIN rail enclosure 90 x 70 x 58 mm, 2 mm wall, DIN clip on the back.
50 | A sealed box 120 x 120 x 60 mm with an O-ring groove 2 x 2 mm on the lid face.
51 | A motor end bell Ø90, 25 mm deep, 4 x M6 on a Ø75 PCD, Ø25 shaft opening.
52 | A gearbox cover 160 x 120 x 20 mm, 4 mm wall, R8 corners.
53 | A control panel 300 x 200 x 3 mm with a 92 x 92 mm cut-out and four M4 inserts.
54 | A light housing 250 x 40 x 25 mm, 1.5 mm wall, end caps both sides.
55 | A ventilated cover 100 x 100 x 2 mm with 5 x 10 mm slots 15 mm apart.
56 | A valve body 60 x 60 x 60 mm, Ø15 through bore, two Ø30 flanges.
57 | A shaft seal housing Ø50 OD, Ø25 ID, 10 mm thick, 4 x M4 on a Ø40 PCD.
58 | A fan shroud Ø200, 40 mm deep, 1.5 mm wall, four mounting tabs.
59 | A PCB standoff 10 mm tall, M3 thread both ends, hex 5.5 A/F.
60 | An enclosure with a 15° slope on the top face, 100 x 80 x 50 mm, 3 mm wall.

## Assemblies and interfaces (61-80)
61 | An assembly: a gearbox housing 120 x 80 x 60 mm and a cover 120 x 80 x 8 mm, 4 x M6 on a 100 x 60 pattern, shaft bore Ø25 shared.
62 | A shaft Ø25 x 150 mm running in two bearing housings 40 x 40 x 20 mm, aligned bores Ø47.
63 | A pulley and a bracket: pulley Ø80 with a Ø20 bore, bracket with a Ø20 shaft boss, 2 mm clearance.
64 | A two-plate clamp: top and bottom plates 100 x 50 x 8 mm, four M6 holes aligned, 6 mm gap for the part.
65 | A motor and a mount: motor face 4 x M6 on 60 x 60, mount with the same pattern, Ø38 shaft opening.
66 | A hinge: two leaves 80 x 40 x 3 mm and a Ø6 pin, knuckles Ø12.
67 | A linear guide block and a carriage plate, 4 x M5 on a 40 x 40 grid.
68 | A lid and a base 150 x 100 x 30/50 mm with a shared 4 x M4 pattern on a 130 x 80 PCD.
69 | A sensor and a bracket: sensor Ø18 body, bracket with an Ø18 clamp bore and one M5 fixing.
70 | A flange pair: two flanges Ø100, Ø50 bore, 6 x M8 on a Ø80 PCD, 2 mm gasket gap.
71 | A wheel and an axle: wheel Ø120 with a Ø20 bore and a keyway, axle Ø20 with a matching keyway.
72 | A pump and a base plate: pump feet 4 x M8 on 80 x 50, plate with the same pattern.
73 | A bracket and a cover: bracket 60 x 40 x 30 mm, cover 60 x 40 x 2 mm, 4 x M3 corners.
74 | A gear and a shaft: gear Ø60, module 2, 28 teeth, Ø15 bore; shaft Ø15 x 80 with a shoulder.
75 | A camera housing and a mount plate with a shared 1/4-20 insert and two M4 holes.
76 | A valve and a pipe flange: valve Ø30 body, flange with an Ø30 bore, 4 x M6.
77 | A drawer slide bracket pair, left and right, mirrored, 4 x Ø5 holes.
78 | A clamp and a base: clamp 40 mm wide, base with a 40 mm slot, one M8 screw.
79 | A heat sink and a PCB: sink 50 x 50 x 20 mm, four Ø3 holes matching the board's 45 x 45 pattern.
80 | A robot wrist plate and a tool flange: 6 x M6 on a Ø63 PCD, Ø30 bore, 3 mm clearance.

## Process and DFM cases (81-100)
81 | A bracket 100 x 60 x 5 mm in 6061-T6, CNC milled, all internal corners R3, 2 x M6.
82 | The same bracket, 3D printed in PA12, 3 mm walls, no sharp internal corners.
83 | A plate 200 x 100 x 3 mm, laser cut, 10 x Ø5 holes, deburred.
84 | A tube frame joint, 25 x 25 x 2 mm square tube, 45° mitre, welded.
85 | A sheet metal box 150 x 100 x 50 mm, 1.5 mm, bend radius 1.5 mm, four bends.
86 | A turned part Ø40 x 60 mm with a Ø20 bore, 0.8 µm surface finish on the bore.
87 | A milled pocket 60 x 40 x 10 mm deep in a 100 x 80 x 20 mm block, R5 corners, 6 mm end mill.
88 | A part with a 1 mm deep, 0.5 mm wide groove around a Ø50 boss.
89 | A threaded insert hole M8 x 1.25, 12 mm deep, in a 10 mm plate.
90 | A part with a 0.2 mm interference fit bore Ø20 in a Ø60 hub.
91 | A bracket in 316L stainless, 4 mm, welded from two laser-cut plates.
92 | A part with 0.05 mm flatness on a 100 x 100 face.
93 | A gearbox housing with a 0.02 mm bore tolerance and a 0.05 mm perpendicularity callout.
94 | A part that must be 5-axis machined: an undercut pocket 20 mm deep with a 3 mm neck.
95 | A casting blank 150 x 100 x 40 mm with 3 mm machining allowance on all faces.
96 | A part with a 2 mm wall and a 40 mm deep pocket, aluminium, asking whether it can be milled.
97 | A part with a Ø200 hole in a 100 x 60 x 5 plate (a stated conflict, to be reported honestly).
98 | A bracket with no dimensions at all, only "make it strong enough for 20 kg".
99 | A part in a material nobody stocks, asking for a substitute with the same strength.
100 | A brief in Indonesian with mixed units: pelat 4 in x 60 mm x 5 mm, dua lubang Ø 3/8 in.
