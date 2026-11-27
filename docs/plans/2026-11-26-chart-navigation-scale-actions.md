# Chart Navigation Scale Actions Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use subagent-driven-development to implement this plan task-by-task.

**Goal:** Replace agent pixel-drag axis scaling with anchored zoom, region framing, and reset actions that return a refreshed screenshot and quantitative scale.
**Architecture:** Extend the existing `chart_control` tool and broker with data-coordinate viewport operations, implement those operations in the browser chart, report x/y scale in the coordinate map, and update model instructions to use the new actions.
**Resilience & Lifecycle Strategy:** Reject stale views and invalid ranges, clamp zoom to loaded-data bounds, preserve viewport operations as serialized actions, keep reset deterministic per timeframe, and return the resulting scale/screenshot after each successful action.

---

### Task 1: Define the new chart-control contract

**Files:**
- Modify: `agentic/tools.py`
- Modify: `agentic/chart_control.py`
- Modify: `agentic/prompts.py`

- [ ] Replace `drag_time_axis` and `drag_price_axis` in the tool schema, operation allowlist, and model guidance with `zoom_at_point`, `fit_region`, and `reset_view`.
- [ ] Add validated fields for candle/price anchors, x/y zoom factors, region bounds, context bars, and price padding.
- [ ] Keep `move` and `move_to` for cursor positioning; reserve pixel paths for cursor motion only.

### Task 2: Implement scale-aware browser actions

**Files:**
- Modify: `web/app.js`
- Modify: `web/agenticdashboard.html` (cache-bust)

- [ ] Add chart helpers to compute logical candle ranges and price ranges from index/price inputs.
- [ ] Implement anchored x/y zoom, fit-region framing with context and padding, and reset to the timeframe-specific default.
- [ ] Animate range transitions and move the crosshair to the data anchor when it is in view.
- [ ] Return visible candle count, pixels per candle, visible price bounds, pixels per price unit, coordinate map, screenshot, and new view ID.
- [ ] Remove the old agent axis-drag branches and helper code.

### Task 3: Verify the live chart workflow

**Files:**
- No additional files.

- [ ] Use the live browser dashboard to verify anchored zoom preserves its candle/price anchor.
- [ ] Verify fit-region includes the requested bounds and context, and reset restores the timeframe default.
- [ ] Check returned scale metadata matches the visible chart and that each operation returns a fresh screenshot/view ID.
- [ ] Check browser console for errors and restore the dashboard to its original timeframe/default view.

Automated tests are omitted per the current workspace instruction; validation is through syntax checks and live browser interaction.
