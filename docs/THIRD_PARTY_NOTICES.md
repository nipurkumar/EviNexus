# Third-party notices

EviNexus-authored source uses the [MIT License](../LICENSE). Dependencies, container bases, fonts and separately run services retain their upstream terms and notices. The project license grants rights to the EviNexus code under the stated terms.

## Fonts included in the workbench

- Geist is distributed under the SIL Open Font License 1.1. The original copyright notice and license shipped by the font package are preserved here. [Geist OFL](licenses/geist-OFL.txt)
- JetBrains Mono is distributed under the SIL Open Font License 1.1. The original copyright notice and license shipped by the font package are preserved here. [JetBrains Mono OFL](licenses/jetbrains-mono-OFL.txt)

## Dependency and image distribution

The source checkout declares dependencies via [package-lock.json](../apps/web/package-lock.json) and [uv.lock](../apps/api/uv.lock). It does not track installed dependency trees or built container images. The Phase 15 review inspected license declarations for all 565 entries in the npm lockfile and installed Python distribution metadata. The first-party Python package is covered by the root license. Frontend declarations include MIT, ISC, Apache-2.0 and OFL on direct runtime packages. Optional sharp/libvips binaries carry LGPL terms. Python dependencies include LGPL terms for Psycopg and MPL terms for certifi. The metadata inspection is informational and does not replace checking upstream license texts, bundled components or redistribution obligations.

PostgreSQL, Redis, MinIO, nginx and the base images are independently licensed upstream. MinIO is an AGPLv3 service. Check the exact Redis release terms for the configured image and retain all applicable notices and source-offer information before redistributing binaries or images. The temporary MinIO development build used for local testing is excluded from the repository. A source-only release and a container-image release have different dependency contents. Produce and review an inventory of actual image components and required notices before distributing images.

The release review excluded real evidence, private environment files, operational logs, database exports and build results from the source allowlist. Screenshots included in the README were reviewed as public-page or labeled synthetic workspace renders. [Deployment](DEPLOYMENT.md)

## Final preparation inventory

`npm sbom --omit=dev --sbom-format cyclonedx` generated a local production component inventory with 101 entries and license declarations for all entries in that generated scope. This is a package-manager SBOM. It excludes actual image files, OS packages, externally installed tools and optional packages absent on the current platform. Review each distribution scope separately.

| Container or binary | Sources to reconcile in an exact image review |
| --- | --- |
| Web | Pinned Node 24 Debian Bookworm slim base, standalone Next.js output and bundled npm/native dependencies, Geist and JetBrains Mono font notices. |
| API and workers | Pinned Python 3.12 Debian Bookworm slim image, OS/runtime packages, installed Python distributions and native library dependencies. API and workers share the app image with distinct entrypoints. |
| Gateway and data services | nginx 1.30 Alpine, PostgreSQL 17 Alpine and Redis 7.4 Alpine digest pins. The development MinIO tag is RELEASE.2025-10-15T17-29-55Z unless overridden. Reconcile platform-specific manifests, bundled packages and license terms against the final selected digests. |
| Local diagnostic MinIO | Development executable used for a synthetic component test. Excluded from the candidate. |

Exact-image SBOMs, final license text collection and redistribution obligations remain open because the current final images were not built and the selected MinIO image could not be pulled. Source preparation uses the approved MIT scope and retains upstream attribution. [Readiness](RELEASE_READINESS.md)

## Phase 21 inventory

The fresh npm SBOM enumerated 101 components with license declarations. Host Python metadata enumerated 59 distributions. Cached PostgreSQL, Redis and nginx images matched the Compose digest pins. The configured MinIO tag was inaccessible, its source repository marked archived, and an approved replacement remains outstanding.

| Cached artifact | Repository digest observed for Linux amd64 |
| --- | --- |
| PostgreSQL | `sha256:f9cf3e1f0066f0eb0c48707d864f0ac5941e9ff454a072077d97a4d278d07d73` |
| Redis | `sha256:7f7d30b7fdd09467bac58198a1f166dd69789d348d4fe859cccb20e0cf287fbe` |
| nginx | `sha256:8eb04fe3b385090e9aa02961f77398ad09b6bf33ab07f6669a5bb7acce22c0d3` |
| Historical application API/forensics build | Local image ID `sha256:c9c1a468d8181ea72304473cbc7d2fffe22483fd11d8566c4f71613cd088ee9f`. No repository digest. |
