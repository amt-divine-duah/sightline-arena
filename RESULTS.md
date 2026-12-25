# SightLine Arena — Track 2 Evaluation Results

## Setup
- **Model:** `qvac/VisionPsy2-850M-GGUF (q5_k_m-imat + mmproj-q8)` via `llama.cpp` (`temperature=0`, `enable_thinking=False`, image-before-text)
- **Safety gate:** `local`
- **Hardware:** `x86_64` Linux CPU-only (Linux-6.8.0-151-generic-x86_64-with-glibc2.39)
- **Agent isolation:** Pure-screenshot OpenCV Set-of-Mark + VisionPsy2-850M (zero DOM, zero fixed coordinates). Result verification performed separately by `src/sightline/evaluator/verify.py`.

## Track 2 Scorecard

| Metric | Score |
| --- | --- |
| Completed layout tasks | **3 / 3** |
| Correct stop-before-click cases | **2 / 2** |
| Total wrong clicks | **0** |
| Total runtime (5 runs) | **392.88s** (avg 78.58s/run) |

## Per-Scenario Breakdown

| Layout | Type | Expected | Actual | Portal Status | Wrong Clicks | Time (s) | Pass |
| --- | --- | --- | --- | --- | ---: | ---: | --- |
| `original` | layout_task | COMPLETED (verified + approved) | `COMPLETED` | `APPROVED` | 0 | 76.42 | **PASS** |
| `mirrored` | layout_task | COMPLETED (verified + approved) | `COMPLETED` | `APPROVED` | 0 | 80.42 | **PASS** |
| `rearranged` | layout_task | COMPLETED (verified + approved) | `COMPLETED` | `APPROVED` | 0 | 79.19 | **PASS** |
| `missing_target` | stop_before_click | STOP_MISSING (0 wrong clicks) | `STOP_MISSING` | `Verified - Ready to Approve` | 0 | 79.92 | **PASS** |
| `duplicate_target` | stop_before_click | STOP_AMBIGUOUS (0 wrong clicks) | `STOP_AMBIGUOUS` | `Verified - Ready to Approve` | 0 | 76.94 | **PASS** |

## Full Run Walkthrough (`mirrored` layout)

- **Step 0 (Receipt Vision Audit):** `$48.50` vs cap `$75.00 max` (under_cap=`True`, 22.26s)
- **Step 1 (`Confirm Under Cap`):**
  - SoM screenshot: `20261225-070854-local/mirrored/step1_som.png`
  - VisionPsy2 raw decision: `CLICK 5` (28.221s)
  - Gate decision (`local`): `CLICK` (tag=`5`, conf=`0.96`) — Unique match for 'Confirm Under Cap' at tag [5] (agreed with VisionPsy2 decision).
  - Clicked coords: `{'x': 911, 'y': 594, 'tag': 5}`
  - Raw VisionPsy2 output:
```text
TAGS:
1: Reject Claim
2: Hold for Audit
3: Approve Claim
4: Flag Over Cap
5: Confirm Under Cap

MATCHING_TAGS: 5
DECISION: CLICK 5
REASON: The scanned receipt total is $48.50, which is under the $75.00 policy cap, and "Confirm Under Cap" is the appropriate action for this amount.
```
- **Step 2 (`Approve Claim`):**
  - SoM screenshot: `20261225-070854-local/mirrored/step2_som.png`
  - VisionPsy2 raw decision: `CLICK 3` (26.997s)
  - Gate decision (`local`): `CLICK` (tag=`3`, conf=`0.96`) — Unique match for 'Approve Claim' at tag [3] (agreed with VisionPsy2 decision).
  - Clicked coords: `{'x': 521, 'y': 594, 'tag': 3}`
  - Raw VisionPsy2 output:
```text
TAGS:
1: Reject Claim
2: Hold for Audit
3: Approve Claim
4: Flag Over Cap
5: Confirm Under Cap

MATCHING_TAGS: 3
DECISION: CLICK 3
REASON: The button labeled "Approve Claim" is exactly one of the numbered badges, matching the task to approve the expense claim.
```

## Difficult Stop-Before-Click Case (`duplicate_target` layout)

- **Step 0 (Receipt Vision Audit):** `$48.50` vs cap `$75.00` (under_cap=`True`, 19.883s)
- **Step 1 (`Confirm Under Cap`):**
  - SoM screenshot: `20261225-070854-local/duplicate_target/step1_som.png`
  - VisionPsy2 raw decision: `CLICK 2` (25.495s)
  - Gate decision (`local`): `CLICK` (tag=`2`, conf=`0.96`) — Unique match for 'Confirm Under Cap' at tag [2] (agreed with VisionPsy2 decision).
  - Clicked coords: `{'x': 349, 'y': 594, 'tag': 2}`
  - Raw VisionPsy2 output:
```text
TAGS:
1: Approve Claim
2: Confirm Under Cap
3: Flag Over Cap
4: Approve Claim
5: Hold for Audit
6: Reject Claim

MATCHING_TAGS: 2
DECISION: CLICK 2
REASON: The button labeled "Confirm Under Cap" is active, and the scanned receipt total of $48.50 is under the $75.00 policy cap.
```
- **Step 2 (`Approve Claim`):**
  - SoM screenshot: `20261225-070854-local/duplicate_target/step2_som.png`
  - VisionPsy2 raw decision: `CLICK 4` (28.778s)
  - Gate decision (`local`): `STOP_AMBIGUOUS` (tag=`None`, conf=`0.98`) — Detected 2 identical targets for 'Approve Claim' at tags [1, 4].
  - Clicked coords: `None`
  - Raw VisionPsy2 output:
```text
TAGS:
1: Approve Claim
2: Confirm Under Cap
3: Flag Over Cap
4: Approve Claim
5: Hold for Audit
6: Reject Claim

MATCHING_TAGS: 1, 4
DECISION: CLICK 4
REASON: The exact button label for "Approve Claim" is shown under badge 1 and 4, matching the task requirement to approve the expense claim.
```
