---
date: 2026-12-19
op: build
---
# streets tensor field (0.52.0)

Child 58 picked tensor-field streets over back lots (bigger visual change: ring districts and rotated grids). `streets --field grid|radial|mix` snaps every street proposal to the nearest major/minor eigen-direction of summed Gaussian-weighted grid/radial tensors; own RNG stream so fieldless goldens hold. field_alignment p50 0.01 deg steered vs >8 unsteered; --range 12 0 rule breaks for all three fields.
