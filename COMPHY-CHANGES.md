# CoMPhy changes

This file tracks the maintained difference from upstream. It contains no
private simulation records. Full history and authorship remain in Git.

| Change | Purpose | Evidence | Upstream status |
| --- | --- | --- | --- |
| Fork maintenance | Pristine mirrors, explicit integration candidates, bounded checks and reproducible releases. | Offline Git integration tests and CoMPhy maintenance run artifacts. | Fork-specific; no upstream submission requested. |
| Maintenance sync token | Authenticate reviewed workflow-file mirror publication with an environment-scoped PAT; default pushes use `github.token`, skip unreviewed `.github/workflows/` updates, isolate credentials, and record redacted git stderr. | `comphy/test_sync.py` | Fork-specific; no upstream submission requested. |
| Release publishing | Prepare a versioned proposal from tested assets; publish after explicit approval with immutable tags and assets. | Offline release guard/recovery tests and the CoMPhy release preparation workflow. | Fork-specific; no upstream submission requested. |
| Scale-safe line normals | Preserve unit normals and analytic coordinate derivatives for physical interface scales below `1e-10`; report genuinely collapsed or non-finite tangents through the collective inverted-element path. | `tests/test_normal_derivatives.py`, including current/history positions, Q2 bulk boundaries, coordinate Jacobians and degenerate tangents down to `1e-18`. | CoMPhy fix; no upstream submission requested. |
| Restarted nodal histories | Preserve loaded nodal value and position histories when boundary-condition lifecycle hooks rebuild interfaces and reapply slot-zero conditions. | `tests/test_state_file_restart.py::test_pinned_nodal_histories_survive_state_roundtrip`. | CoMPhy fix; no upstream submission requested. |
| Catmull-Rom spline inversion | Stop the Gauss-Newton projection in `CurvedEntityCatmullRomSpline::position_to_parametric` when the step along the curve is at coordinate roundoff, not only when the parameter step is; interfaces graded over many decades (coalescence necks) otherwise fail every remesh with `Cannot invert spline`. The error now reports the offending position and step. | `tests/test_curved_boundaries.py::test_catmull_rom_inversion_survives_eleven_decades_of_grading`; branch `fix/spline-inversion-position-tolerance`. | Generally useful; upstream submission to be requested after CoMPhy review. |
| ODE temporal-error weight gate | Release verification asserts that a `TemporalErrorEstimator` weighting only a later-declared ODE variable still controls it (comphy-lab/pyoomph#24). The solver fix itself is upstream `42ca8a90`, merged into `comphy` with upstream 0.2.2. | `comphy/tests/test_ode_temporal_error_weights.py`, selected by `comphy/verify.py`; fails on `comphy-2026.09.21.1` and passes from `comphy-2026.11.30.1`. | Upstream fix already present; the release gate is fork-specific. |
| Stokes pressure test scaling | Apply the dimensional continuity test scale to the configured pressure field. This sets the continuity row weight for custom names, overriding an earlier test scale on that field. | `comphy/tests/test_stokes_pressure_test_scaling.py` | Backport of upstream `8fc27f7d`. |
| Gmsh compatibility bound | Depend on `gmsh<5` because Gmsh 5 writes MSH 4.2 by default and meshio 5.3.5 reads it as MSH 4.1. | Local installed-wheel verification passed all eight regressions with Gmsh 4.15.2. | CoMPhy fix, currently fork-local. |

Bootstrap base: upstream `main` at
`4f286f7317b06a6e8bf5b068532300d5790d5968` (1 September 2026).
No solver modifications or backports are introduced by the maintenance setup.
Future integrations record their exact upstream parent in the merge commit and
sync receipt. Add each CoMPhy solver change here with its focused commit,
regression test and contribution status; distinguish a submitted PR from an
accepted upstream fix.
