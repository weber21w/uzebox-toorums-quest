# Bundled UzeNet VM compiler

These unmodified compiler/runtime files come from the user's UzeNet vmcc tree,
revision `416e5af8235a4f1bacb4ddc94a41aadc21f93074`, directory
`custom-firmware/tools/vmcc`. The upstream GPLv3 license is in `LICENSE`.
Upstream repository: https://github.com/weber21w/uzenet-main

`../build_coproc.py` uses this Python compiler to build the existing Petri
player and Toorum's existing patch/song assets. No firmware SDK or network
download is required to build the game. Generated VM files are intermediate
build products; only `TOORUMQU.UZE` is deployed.
