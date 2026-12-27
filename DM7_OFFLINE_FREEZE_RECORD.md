# DM-7 Windows synthetic offline freeze

The owner accepted and froze DM-7 at
`daccf9420ab73fee18692cb8f49f971ed1cf6db3`. Its qualified source checkpoint is
`409f184`. The prior DM-1 through DM-6 freezes remain ancestors.

The freeze covers the unified authenticated loopback HTTPS workspace,
read-only synthetic Monitoring, scoped Management, and inert Launcher
controls on Windows. The [qualification report](DM7_QUALIFICATION_REPORT.md)
records 716 source and 718 installed-wheel cases on CPython 3.14.11,
strict mypy, Ruff, locked dependencies and installed Chromium.

The original review ZIP remains under `.foundation/dm7-implementation-review/`.
Its outer SHA-256 and all 72 internal manifest entries were reverified.
The archive SHA-256 is
`532491875e394e059187fe87a4d1cd1f2ce903a2d16de3289260fb090e6dd3a9`.
DM-8 independently reruns the accepted cases in a separate qualification
workspace and adds unified composition tests.

Operational hosting, Linux and production process containment, protective
runtime shutdown, and remaining DM-6 writes remain outside the freeze.
The Launcher controls only its owned inert child.
