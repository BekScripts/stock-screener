---
type: reference
title: P2-T1 — Set up the operations machine
---

# P2-T1 — Set up the operations machine

| | |
| --- | --- |
| **Phase** | 2 — Install and rehearse |
| **Executor** | owner, with the orchestrator checking each part |
| **Depends on** | — |
| **Due** | 2026-12-13, so the rehearsal can start 2026-12-14 |

**Decided 2026-12-03:** a dedicated mini PC running Linux. It must be up and
online at 09:35, 12:00 and 16:00 ET on every trading day. The development Mac
stays where code is written and reviewed; the mini PC only runs the system.

## Part 1 — The machine

Hardware: any x86-64 mini PC with at least 8 GB of memory (16 GB is
comfortable), at least 256 GB of SSD, and a wired Ethernet port.

1. **Firmware (BIOS/UEFI):** set it to power on after a power loss ("Restore
   on AC power loss: Power On"). This is what brings the machine back by itself
   after an outage.
2. **Install the current Ubuntu Server LTS** with OpenSSH. Create one ordinary
   user for the system. Log in with an SSH key, and turn off password login.
3. **Never sleep:** `sudo systemctl mask sleep.target suspend.target hibernate.target hybrid-sleep.target`.
4. **Wired network**, not Wi-Fi.
5. **Clock:** `timedatectl` must show `System clock synchronized: yes` and
   `NTP service: active`. The scheduler refuses to run on an unsynchronised
   clock.
6. **Updates without surprise reboots:** keep `unattended-upgrades` on for
   security fixes, but set automatic reboots off (or to Sunday night only), so
   the machine never restarts during market hours.
7. **Optional, recommended:** a small UPS. A power blip at 09:35 costs a month.

Send the orchestrator the output of `hostnamectl`, `timedatectl`, `free -h`,
`df -h` and `systemctl is-enabled sleep.target`.

## Part 2 — The software and the data

1. **Install `uv` and `git`, and clone the repository.** Then run `make sync`
   and `make check` once on the mini PC. It should pass with only the
   research-data tests skipped.
2. **Move the data from the Mac,** with the runtime stopped. Nothing is armed
   today, so nothing is running:
   - the score database, `compounder_radar.db`;
   - `.operations/` (the runtime root);
   - `.evidence/`;
   - the research databases, only if you want the frozen backtest tests to run
     there.

   Use `rsync -a` over SSH, and compare a checksum of each file on both sides
   (`shasum -a 256` on the Mac, `sha256sum` on Linux). **Copy, don't move:**
   keep the Mac's copy untouched until the rehearsal has run on the mini PC for
   a week. After that, the mini PC's copy is the real one; never run the
   runtime from both machines.
3. **The `.env` file:** create it on the mini PC by hand, from `.env.example`,
   with the Alpaca **paper** keys and the account id. Do not copy it through a
   chat, a repository or a cloud drive. Then `chmod 600 .env`.
4. **Check the moved runtime reads the same on both machines:**
   `uv run scripts/verify_operator_runtime.py` on each, and send both outputs.
   The binding, its version, every artefact's presence and every fingerprint
   must be identical; only paths may differ.

## Done when

The orchestrator has seen the outputs from parts 1 and 2 and says the machine
is ready. P2-T3 (staging) runs on the mini PC from then on.
