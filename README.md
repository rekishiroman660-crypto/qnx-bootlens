# BootLens

**See the QNX 8.0 boot path before you build.**

BootLens is a Linux-host preflight tool for a deliberately bounded subset of QNX SDP 8.0 `mkifs` buildfiles. It joins image declarations, native startup commands and an application-owned service contract to expose missing executables, unresolved runtime-linker paths and synchronization mistakes. It does not execute the buildfile, require an SDK license or contact an API.

## Run in one minute

Python 3.10+ is the only runtime requirement. Run commands from this directory; no installation is needed.

```sh
python -m bootlens examples/robot-broken.build --contract examples/robot-contract.json
python -m bootlens examples/robot-fixed.build --contract examples/robot-contract.json
python -m bootlens examples/robot-fixed.build --contract examples/robot-contract.json --json > report.json
python -m unittest discover -s tests -v
```

The first command intentionally exits **1** with eight warnings; the repaired example exits **0** with no findings in the checked scope. The configured wait ceilings change from 8 to 2 seconds. This is **not a measured boot-time improvement**.

| Exit | Meaning |
|---|---|
| 0 | No findings in the implemented static checks |
| 1 | Errors or warnings require review |
| 2 | Incomplete coverage; unsupported constructs encountered |
| 3 | Input/file/contract error |

Use `--brief` for compact diagnostics. JSON includes source SHA-256, line-specific findings, repair guidance, documentation URLs, declared inventory, startup sequence and optional host artifact checks. Output is deterministic for the same text and inputs.

## What connects it to QNX

The analyzer understands inline `virtual=...` bootstrap sections and `+script` startup sections; it distinguishes native `waitfor`, `reopen`, `display_msg` and `procmgr_symlink` from external executables, including `+external` overrides. It resolves explicitly declared paths against a startup PATH and process-manager links at each launch. It checks the QNX 8.0 `/usr/lib/ldqnx-64.so.2` path when `libc.so` is listed. It tracks wait ordering against a user-supplied resource contract.

Relevant implementation: `bootlens/core.py` (`analyze`, `target_path`, `validate_contract`). Examples are original QNX-format fixtures with intentionally illustrative `robot-*` services. Their binaries are **not included** and the examples are **not bootable BSPs**. QNX's documentation is referenced in [docs/SPEC_MAPPING.md](docs/SPEC_MAPPING.md).

## Application service contract

The JSON contract declares `provides`, `requires`, and `long_running` for command names. These are assumptions supplied by the application developer, not inferred device-driver behavior. A waiting point before the declared provider starts does not satisfy the consumer check. A foreground service marked long-running warns because subsequent startup commands may not run. A timeout can still expire: this tool does not prove readiness.

```json
{"services":{"my-service":{"provides":["/dev/my-service"],"long_running":true},"my-client":{"requires":["/dev/my-service"]}},"wait_budget_seconds":5}
```

Without a contract the file/command checks still work; application-specific dependency checks are unavailable.

## Optional local interface

```sh
python -m bootlens --serve --port 8765
```

Open `http://127.0.0.1:8765` on the same Linux host. The interface provides an editable buildfile, findings linked to source lines, sequence/inventory views, editable contract and JSON export. The HTTP API and HTML delivery were tested; browser interaction and visual rendering were **not verified** in the restricted production environment. The submission demo uses the verified CLI. Bind address is loopback only; requests are same-origin and limited to 256 KB. There is no upload to an external service and no command execution endpoint.

## Optional artifact check

```sh
python -m bootlens your.build --host-root /path/to/staged-artifacts --json
```

Provide a staged root where buildfile source paths exist exactly (leading `/` is interpreted relative to that root). This mode checks file existence and ELF64 little-endian machine identity against `x86_64` or `aarch64le`. It does not expand SDK search variables or validate QNX ABI, ELF integrity, shared dependencies or bootstrap binary linkage. Synthetic ELF header fixtures test the architecture guard; these are not QNX binaries. Directory expansion is not implemented. Do not interpret a header match as a runnable artifact.

## Explicit boundaries

Supported: inline bootstrap and startup blocks; file mappings; inline data; file/dir/fifo/link declarations; global and per-file prefix; explicit mount; startup environment assignments; native internal commands; persistent and per-command modifiers; symlink resolution; contract-based ordering; explicit-root ELF machine checks.

Unmodeled includes, variables in path resolution, external script contents, escapes, conditional attributes and unknown attributes produce diagnostics or incomplete status. Bootfiles, SDK search expansion, implicit SONAME/autolink additions, directory recursion, filesystem mounts and runtime working directories are not reconstructed. Metadata attributes may be accepted without verifying their permissions or ownership effects. Inventory means **declared paths**, not the final `mkifs` image. No finding is a safety certification.

Runtime platform: Linux, Python standard library. Supported input target: QNX SDP 8.0 buildfile syntax for x86_64/aarch64le. No target toolchain was used; `qcc`, `mkifs` and QEMU were unavailable. The tool supports QNX build configuration on the host; it has not been executed on QNX or compared against an installed `mkifs` parser.

## Evidence and demonstration

- `evidence/unit-tests.txt`: actual test run.
- `evidence/broken.json`, `evidence/fixed.json`: measured analyzer results.
- `evidence/benchmark.json`: repeated host analysis timings, not boot timings.
- `video/transcript.json`: exact invoked commands, outputs, exit codes and host timings.
- `video/render_demo.py`: reproducible capture/render procedure. Pillow and ffmpeg are only needed to regenerate the video.

The video is explicitly labeled a terminal transcript replay; it is not a physical screen recording or QNX boot recording. No face, voice, music, vendor logo or account screen is used.

## License

BootLens is available under the [MIT License](LICENSE). No QNX proprietary code, SDK binaries or BSP distribution is included. QNX is referenced only to identify the supported platform; this project is not an official QNX product.
