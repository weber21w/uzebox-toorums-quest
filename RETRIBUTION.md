# TOORUMS RETRIBUTION - generated quest

This is the third fixed episode. It is deliberately longer than MAHARADJA'S
REVENGE so there is more content available for hardware testing while the level
editor and packed-UZE data path are being exercised.

The main route contains 24 rooms in a four-row serpent:

```
0 -> 1 -> 2 -> 3 -> 4 -> 5
                         |
6 <- 7 <- 8 <- 9 <- 10 <- 11
|
12 -> 13 -> 14 -> 15 -> 16 -> 17
                              |
18 <- 19 <- 20 <- 21 <- 22 <- 23
```

Actual progression is:

```
0,1,2,3,4,5,11,10,9,8,7,6,12,13,14,15,16,17,23,22,21,20,19,18
```

Rooms 4, 8, 16, and 20 contain local key/door puzzles. Rooms 5/11, 6/12,
and 17/23 are continuous vertical ladder shafts. Other rooms mix platforms,
ghosts, wyverns, spike trenches, hearts, and gold while keeping the main route
open. The princess is on the main floor in room 18.

`tools/build_quests.py` generates the quest reproducibly and
`tools/verify_quests.py` verifies reciprocal links, graph reachability, ladder
geometry, local key/door structure, object limits, and the unique reachable
princess.
