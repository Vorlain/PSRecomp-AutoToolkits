## PSRecomp-AutoToolkits v1.1.5 — PS3 Online Play (`re-psn`), Unified Netplay Bridge & CI Fixes

### What's New in v1.1.5
* **PS3 Online Play via `re-psn` (`--online psnr`) — Contributed by [@undecuple](https://github.com/undecuple) ([#4](https://github.com/Vorlain/PSRecomp-AutoToolkits/pull/4)):**
  * Added `ps3-autotoolkit/scripts/13_np_online.py` to configure `PS3_NET_ONLINE`, `PSNR_SERVER`, and `PS3_NP_ONLINE_ID` in generated `ps3recomp` projects for online sign-in, `Matching2` rooms, and signaling.
* **PS3 Pipeline Bug Fixes — Contributed by [@undecuple](https://github.com/undecuple) ([#4](https://github.com/Vorlain/PSRecomp-AutoToolkits/pull/4)):**
  * Fixed `TypeError` when sorting mixed hex-string and integer function addresses in `04_lift_and_patch.py`.
  * Fixed `NameError` in `05_scaffold_build.py` by defining `_inject_common_input()` prior to `main()`.
* **Unified PlayStation Netplay Bridge (`common/recomp_netplay.hpp`):**
  * Added cross-platform non-blocking UDP netplay support across **PSP & PS Vita (`sceNetAdhoc*`)**, **PS3 (`RPCN` / `re-psn`)**, and **PS4 & PS5 (`libSceNpMatching2` / `libSceNet`)**.
* **Cross-Platform CI & Launcher Polish:**
  * Added macOS (`Launch_RecompStudio.command`) and Linux (`launch_recomp_studio.sh`) launchers, fixed a Python literal syntax bug in `05_vita_hd_scale_suprx.py`, and switched CI syntax checks to cross-platform `python -m compileall`.
