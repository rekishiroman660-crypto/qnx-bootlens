# QNX 8.0 evidence map

Primary references checked 2026-11-15:

- [mkifs utility reference](https://www.qnx.com/developers/docs/8.0/com.qnx.doc.neutrino.utilities/topic/m/mkifs.html)
- [Startup script guide](https://www.qnx.com/developers/docs/8.0/com.qnx.doc.neutrino.building/topic/buildfiles/nto_script.html)
- [OS image buildfiles](https://www.qnx.com/developers/docs/8.0/com.qnx.doc.neutrino.building/topic/buildfiles/buildfile.html)

| Connection | Implementation / evidence | Qualification |
|---|---|---|
| Image declarations and attributes | `attrs`, `target_path`; prefix/mapping tests | Declared subset, not the vendor parser |
| Bootstrap startup and procnto | Q101, Q102 | Name checks, not binary validation |
| Native startup language | Q201; internal/external command tests | Shell operators are flagged; full grammar not implemented |
| Executable availability | Q202; exact-path and symlink tests | Runtime-mounted filesystems can explain warnings |
| QNX runtime linker | Q203, Q206; link-order test | Conditional warning when libc.so is declared; does not infer static linkage |
| Wait / reopen timeout | Default-timeout and argument tests | Sum of configured ceilings; excludes execution and parallelism |
| Foreground process behavior | Q303 | Long-running status comes from developer contract |
| Resource synchronization | Q301, Q302, Q304 | Application policy built on native wait semantics |
| Wait budget | Q305 | User-defined policy, not an official QNX limit |
| Unsupported syntax | C001 | Incomplete verdict; does not silently treat it as supported |
| Source architecture | H003, H004 | Generic ELF header guard tied to buildfile architecture; not QNX ABI proof |

The original fixtures exercise native QNX-format input and QNX-specific analysis output without distributing proprietary artifacts. All verdicts in evidence were obtained by executing this host tool. No vendor build output or successful target boot is claimed.
