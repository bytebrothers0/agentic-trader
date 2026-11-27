# Agent Drawing Locks and Label Placement Implementation Plan

> **For agentic workers:** This plan is implemented by the primary agent in this session.

**Goal:** Let the chart agent lock/unlock individual or all drawings across timeframes, remove the unreliable agent pin action, and align labels with the requested line/box positions.
**Architecture:** Persist a lock flag on each drawing, expose a chart drawing lock tool, and keep the dashboard's existing global lock control as a bulk operation over drawing flags. Render line labels rotated along the segment midpoint and box labels inside the right edge midpoint.
**Resilience & Lifecycle Strategy:** Lock/unlock operations are idempotent; stale drawing IDs return a clear not-found result; deleting or expiring a drawing naturally removes its lock state; bulk lock changes only currently active drawings.

---

### Task 1: Persist per-drawing lock state

**Files:** `agentic/models.py`, `agentic/store.py`, `server.py`

- [ ] Add the serialized lock flag and store mutation for one/all drawings.
- [ ] Return updated drawing records and emit a UI update event.

### Task 2: Expose lock controls to the agent and dashboard

**Files:** `agentic/tools.py`, `agentic/agent_loop.py`, `agentic/prompts.py`, `web/agenticdashboard.html`, `web/app.js`

- [ ] Add lock/unlock drawing tool with drawing-id or all scope.
- [ ] Remove `add_pin` from the model tool surface and any forced pin workflow.
- [ ] Make the dashboard lock button reflect and control per-drawing/all locks.

### Task 3: Match drawing label placement

**Files:** `web/app.js`

- [ ] Rotate diagonal line labels to the segment angle and center them at the midpoint.
- [ ] Place box labels inside the right edge, vertically centered.

### Task 4: Validate

- [ ] Run syntax checks and inspect changed call paths.
- [ ] Verify lock/unlock events update both agent and human chart states.
- [ ] Verify labels remain clipped to the chart and track pan/zoom.
