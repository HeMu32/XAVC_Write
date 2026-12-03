# Licensing and source evidence for the engineering build

The new XAVC-S Writer application and its accompanying build and test code
under `source/gui` are offered under `AGPL-3.0-only`. See
`AGPL-3.0-only.txt` next to this file. This notice does not relicense other
workspace projects or any third-party component. This ZIP is an engineering
build, not a public release. `BUILD-MANIFEST.json` identifies the edition
and declares whether card writing is enabled (`card_write`).

| Component | What this preview provides | Before a public release |
| --- | --- | --- |
| New application | Exact application source, tests, recipes, wheel lock and AGPL text in this ZIP | Confirm the copyright notices and a reproducible corresponding-source publication for the exact distributed package |
| PyQt5 5.15.11 | GPL v3 identified by the installed package; hash-pinned upstream PyQt5 source release with its own license | Confirm the exact Windows wheel configuration and its matching build/source materials. Review the GPLv3/AGPLv3 combination as a whole without relicensing PyQt5 |
| PyQt5-sip 12.17.2 | Wheel notice, version and actual binary listing | Retain the artifact provenance and notice for this exact wheel |
| Qt 5.15.2 and its plugins | Qt wheel's composite license, actual component/plugin filenames and binary hashes | Review each shipped Qt module, plugin and bundled third-party library (including graphics). Resolve exact corresponding sources, build configuration, applicable replacement/relinking rights and notices; do not infer a single license from the wheel's label |
| CPython 3.11.13 and its native dependencies | Build runtime's `LICENSE.txt`, runtime version, archive entries, distinct native files and hashes | Identify the exact python-build-standalone artifact and its upstream build recipe; resolve OpenSSL, libffi and other bundled library notices and source provenance rather than assuming the top-level Python license covers them |
| Pillow, including JPEG | Installed Pillow wheel's upstream composite notice (including the bundled codec notices), wheel lock and frozen extension hashes | Establish components actually shipped inside each extension and preserve the applicable attribution and source/build evidence |
| pywin32 and defusedxml | Installed wheel notice files and versions | Preserve the applicable subcomponent notices, including Win32 COM and Pythonwin when present |
| PyInstaller and hooks | Installed bootloader/exception and hook notices; executable hash, boot archive entries, frozen Python and build lock | Check the bootloader and any collected runtime hook/package versions against their exact source, license and build recipe |
| FFmpeg and x264 | Static media builds, build recipe, checksums, media notices and matching source archives, when media tools are included | Verify the exact distributed media configuration, complete corresponding source and relevant build/toolchain records |
| Microsoft runtime and Direct3D binaries | Actual filenames and digest evidence, kept separate from open-source license claims | Identify each file's origin/version and applicable redistribution terms or omit it if safe; no redistribution grant is asserted here |

The `wheels` section in `BUILD-MANIFEST.json` records installed package
metadata and notice paths, including build-only packages. Their presence in
the wheel lock or notice directory does not prove their code is in the
frozen executable. The manifest's runtime inventory instead enumerates
native binaries (including direct and delayed PE imports), the CPython
base library archive and embedded Python entries actually observed in the
build. Optional Win32 tracing and GUI bindings are excluded, and packaging
rejects the previously observed MFC import. Where present,
`runtime_inventory.native_input_evidence` maps exact native hashes to
installed, lock-version wheel records, the local CPython build tree,
or the sealed media kit. The generated executable records a match of
its PE `.text` section to the local recorded PyInstaller bootloader,
not equality of the complete executable. These local inputs are not
publisher attestations or redistribution permissions. Labels are path-based
groupings, not a complete legal SBOM. PE import tables do not show dynamic
loads or prove that a clean Windows installation can run the application.
Library code embedded in a native extension can require further inventory.
The `corresponding_source` section lists the source ZIP members with their
sizes and SHA-256 hashes. These checks bind the frozen application's source
inputs to the archived snapshot; they are not a signature, a reproducible
build claim or proof of complete third-party corresponding source.

This distribution assessment is an engineering checklist, not legal review.
Primary publisher references: [GNU AGPL v3](https://www.gnu.org/licenses/agpl-3.0.html),
[GPLv3](https://www.gnu.org/licenses/gpl-3.0.html),
[Riverbank license FAQ](https://www.riverbankcomputing.com/commercial/license-faq),
[Qt open-source licensing](https://www.qt.io/licensing/open-source-lgpl-obligations),
[PyInstaller licensing](https://pyinstaller.org/en/stable/license.html),
and [FFmpeg legal guidance](https://ffmpeg.org/legal.html).
