# Third-party material

This package is MIT (see [LICENSE](LICENSE)). It also redistributes one offline case-contract check script (fluent-cfd-skill, MIT) and a small
snapshot of the official PyFluent repository inside the bundled skill, kept
byte-for-byte as published upstream together with its license file. Nothing in
this package relicenses those files.

| Upstream | License | Location in package | What is included |
| --- | --- | --- | --- |
| [ansys/pyfluent](https://github.com/ansys/pyfluent) | MIT (Copyright (c) 2021-2026 Synopsys, Inc. and ANSYS, Inc.) | `skills/fluent-pyfluent-ops/absorbed/pyfluent-official/` | The cheat-sheet source, six official examples (`resilient mode`, settings API, parametric mixer, solidification workflow) and the `field_data` service sources, used as a reference for launch/TUI phrasing, reconnect handling and post-processing conventions. |
| [cavoiie/fluent-cfd-skill](https://github.com/cavoiie/fluent-cfd-skill) | MIT (Copyright (c) 2026 cavoiie; license at `skills/fluent-pyfluent-ops/scripts/LICENSE-fluent-cfd-skill.txt`) | `skills/fluent-pyfluent-ops/scripts/validate_case_contract.py` | Offline case-contract validator; never launches Fluent |

`skills/fluent-pyfluent-ops/absorbed-registry.yaml` records, per item, the
upstream repository, license, the form in which it was taken and how it is
meant to be used. The snapshot is reference material: when the snapshot and a
measured result disagree, the measurement wins.

Our own content — the runbook, state-machine pitfalls and the scripts we wrote
— remains MIT. If you redistribute this package, keep the vendored `LICENSE`
intact.

---

# 第三方材料

本包本身是 MIT（见 [LICENSE](LICENSE)）。包内技能附带了官方 PyFluent 仓库的一小份
快照，均为上游原样拷贝并保留其许可证文件，本包不对其重新许可。

| 上游 | 许可证 | 包内位置 | 内容 |
| --- | --- | --- | --- |
| [ansys/pyfluent](https://github.com/ansys/pyfluent) | MIT | `skills/fluent-pyfluent-ops/absorbed/pyfluent-official/` | 官方速查表源文件、六个官方示例（resilient mode、settings API、参数化、凝固流程）与 `field_data` 服务源码，用作 launch/TUI 口径、断线恢复与后处理口径的参照。 |

各技能的 `absorbed-registry.yaml` 逐条记录来源仓库、许可证、搬入形态与用途。
快照是参考实现：快照与本机实测冲突时，以实测为准。