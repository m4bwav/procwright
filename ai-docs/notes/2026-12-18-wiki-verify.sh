#!/bin/sh
# procwright wiki verification: runs every page example against pcg.py from tag v0.2.0.
P="python pcg.py"
run(){ echo "== $1"; shift; "$@" 2>&1; echo; }
run version $P --version
run seed $P seed 42 world chunk 3 7
run cave $P cave --seed 7 --width 40 --height 12 --out cave.txt
run cave-print cat cave.txt
run connect $P connect cave.txt
run bsp $P bsp --seed 4 --width 40 --height 14
run walk $P walk --seed 1 --width 30 --height 10
run noise $P noise --seed a --warp 3 --width 128 --height 128 --out terrain.png
run noise-simplex $P noise --seed a --kind simplex --ridged --width 64 --height 64 --out ridged.png
run poisson $P poisson --seed 3 --width 50 --height 50 --radius 8 --out pts.json
run wfc $P wfc pipes.json --seed 2 --width 12 --height 6
run lsys $P lsys --axiom F --rules '{"F":"F[+F]F[-F]F"}' -n 2
run grammar $P grammar tale.json -n 3 --seed 1
run grammar-lint $P grammar tale.json --lint
run markov $P markov names.txt -n 8 --seed 1
run range $P range cave --seeds 50 --csv range.csv
run range-div $P range bsp --seeds 30 --diversity
run sheet $P sheet bsp --seeds 16 --out sheet.png
run chunks $P chunks --seed 9 --kind simplex
run rooms $P rooms --seed 5 --width 60 --height 40 --radius 9
run keylock-grid cat lock.txt
run keylock $P keylock lock.txt
run erode $P erode --seed 2 --size 128 --drops 20000 --out eroded.png
run determinism $P determinism bsp --seed 4
run keylock2-grid cat lock2.txt
run keylock2 $P keylock lock2.txt
